use super::{oidc, Account, AUTHORITY, CALLBACK_PATH};
use axum::{
    extract::{RawQuery, State},
    http::{header, HeaderMap, Method, StatusCode},
    response::{IntoResponse, Response},
    routing::get,
    Router,
};
use std::{sync::Arc, time::Duration};
use tokio::{net::TcpListener, sync::Notify};

#[cfg(windows)]
pub(super) fn open(url: &str) -> bool {
    use std::{os::windows::ffi::OsStrExt, ptr::null};
    use windows_sys::Win32::UI::{Shell::ShellExecuteW, WindowsAndMessaging::SW_SHOWNORMAL};
    let argument = std::ffi::OsStr::new(url)
        .encode_wide()
        .chain(Some(0))
        .collect::<Vec<_>>();
    // ShellExecute opens the fixed issuer URL using the configured browser, without shell parsing.
    unsafe {
        ShellExecuteW(
            std::ptr::null_mut(),
            null(),
            argument.as_ptr(),
            null(),
            null(),
            SW_SHOWNORMAL,
        ) as isize
            > 32
    }
}
#[cfg(not(windows))]
pub(super) fn open(_: &str) -> bool {
    false
}

#[derive(Clone)]
struct Flow {
    account: Account,
    id: String,
    client: String,
    shutdown: Arc<Notify>,
}

fn parse(raw: &str, expected_state: &str) -> Option<Result<String, &'static str>> {
    if raw.len() > 8192 {
        return None;
    }
    let mut state = None;
    let mut code = None;
    let mut error = None;
    let mut issuer = None;
    for (key, value) in url::form_urlencoded::parse(raw.as_bytes()) {
        let slot = match key.as_ref() {
            "state" => &mut state,
            "code" => &mut code,
            "error" => &mut error,
            "iss" => &mut issuer,
            _ => continue,
        };
        if slot.is_some()
            || value.is_empty()
            || value.len() > 4096
            || value.chars().any(char::is_control)
        {
            return None;
        }
        *slot = Some(value.into_owned());
    }
    if state.as_deref() != Some(expected_state)
        || issuer.as_deref().is_some_and(|v| v != oidc::ISSUER)
    {
        return None;
    }
    match (code, error) {
        (Some(code), None) => Some(Ok(code)),
        (None, Some(_)) => Some(Err("登录已取消或未获授权，可以重试")),
        _ => None,
    }
}

async fn callback(
    State(flow): State<Flow>,
    method: Method,
    headers: HeaderMap,
    RawQuery(raw): RawQuery,
) -> Response {
    if method != Method::GET {
        return (
            StatusCode::METHOD_NOT_ALLOWED,
            [(header::CACHE_CONTROL, "no-store")],
        )
            .into_response();
    }
    if headers
        .get(header::HOST)
        .and_then(|value| value.to_str().ok())
        != Some(AUTHORITY)
    {
        return (StatusCode::BAD_REQUEST, "Invalid callback authority").into_response();
    }
    let Some(code) = raw.as_deref().and_then(|query| parse(query, &flow.id)) else {
        return (
            StatusCode::BAD_REQUEST,
            [(header::CACHE_CONTROL, "no-store")],
            "Invalid sign-in callback",
        )
            .into_response();
    };
    let Some((verifier, nonce)) = flow.account.claim(&flow.id) else {
        return (StatusCode::GONE, "Sign-in callback expired").into_response();
    };
    let result = match code {
        Ok(code) => oidc::exchange(&flow.client, &code, &verifier, &nonce)
            .await
            .map_err(|_| "NAccount 未完成身份验证，请核对网络或客户端注册后重试"),
        Err(message) => Err(message),
    };
    let success = flow.account.finish(&flow.id, result);
    tokio::spawn(async move {
        tokio::time::sleep(Duration::from_secs(3)).await;
        flow.shutdown.notify_one();
    });
    let outcome = if success { "/done" } else { "/failed" };
    (
        StatusCode::SEE_OTHER,
        [
            (header::LOCATION, outcome),
            (header::CACHE_CONTROL, "no-store"),
            (header::REFERRER_POLICY, "no-referrer"),
        ],
    )
        .into_response()
}

pub(super) async fn listen(
    listener: TcpListener,
    account: Account,
    id: String,
    client: String,
    shutdown: Arc<Notify>,
) {
    let app = Router::new()
        .route(CALLBACK_PATH, get(callback))
        .route(
            "/done",
            get(|| async {
                (
                    [
                        (header::CACHE_CONTROL, "no-store"),
                        (header::REFERRER_POLICY, "no-referrer"),
                    ],
                    "登录成功，请返回 Beaver。",
                )
            }),
        )
        .route(
            "/failed",
            get(|| async {
                (
                    [
                        (header::CACHE_CONTROL, "no-store"),
                        (header::REFERRER_POLICY, "no-referrer"),
                    ],
                    "登录未完成，请返回 Beaver 重试。",
                )
            }),
        )
        .with_state(Flow {
            account: account.clone(),
            id: id.clone(),
            client,
            shutdown: shutdown.clone(),
        });
    let timeout_account = account.clone();
    let timeout_id = id.clone();
    let _ = axum::serve(listener, app)
        .with_graceful_shutdown(async move {
            tokio::select! {
                _ = shutdown.notified() => {}
                _ = tokio::time::sleep(Duration::from_secs(300)) => {
                    timeout_account.finish(&timeout_id, Err("登录超时，可以重新打开浏览器"));
                }
            }
        })
        .await;
    account.finish(&id, Err("登录回调已结束，可以重试"));
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn callback_requires_exact_state_one_outcome_and_expected_issuer() {
        assert_eq!(parse("state=s&code=ok", "s"), Some(Ok("ok".into())));
        assert!(matches!(
            parse("state=s&error=access_denied", "s"),
            Some(Err(_))
        ));
        for query in [
            "state=other&code=ok",
            "state=s&state=s&code=ok",
            "state=s&code=one&code=two",
            "state=s&code=ok&error=no",
            "state=s&code=ok&iss=https%3A%2F%2Fexample.test",
            "state=s&code=ok&iss=https://auth.aiaimimi.com&iss=https://auth.aiaimimi.com",
            "state=s&code=%0A",
        ] {
            assert!(parse(query, "s").is_none(), "{query}");
        }
    }

    #[tokio::test]
    async fn denial_on_a_real_loopback_returns_a_clean_result_and_cannot_replay() {
        let dir = tempfile::tempdir().unwrap();
        let account = Account::new(Arc::new(std::sync::Mutex::new(
            super::super::Store::open(dir.path()).unwrap(),
        )));
        let stop = Arc::new(Notify::new());
        account.current.lock().unwrap().attempt = Some(super::super::Attempt {
            state: "test-state".into(),
            nonce: "unused".into(),
            verifier: "unused".into(),
            taken: false,
            shutdown: stop.clone(),
        });
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let base = format!("http://{}", listener.local_addr().unwrap());
        let server = tokio::spawn(listen(
            listener,
            account.clone(),
            "test-state".into(),
            "beaver-test".into(),
            stop.clone(),
        ));
        let http = reqwest::Client::builder()
            .no_proxy()
            .redirect(reqwest::redirect::Policy::none())
            .build()
            .unwrap();
        let url = format!("{base}{CALLBACK_PATH}?state=test-state&error=access_denied");
        let head = http
            .head(&url)
            .header(header::HOST, AUTHORITY)
            .send()
            .await
            .unwrap();
        assert_eq!(head.status(), StatusCode::METHOD_NOT_ALLOWED);
        let bad = http
            .get(&url)
            .header(header::HOST, "example.test")
            .send()
            .await
            .unwrap();
        assert_eq!(bad.status(), StatusCode::BAD_REQUEST);
        let ok = http
            .get(&url)
            .header(header::HOST, AUTHORITY)
            .send()
            .await
            .unwrap();
        assert_eq!(ok.status(), StatusCode::SEE_OTHER);
        assert_eq!(ok.headers()[header::LOCATION], "/failed");
        assert_eq!(ok.headers()[header::REFERRER_POLICY], "no-referrer");
        assert!(ok.text().await.unwrap().is_empty());
        assert!(matches!(
            account.status(),
            Ok(super::super::Status::Failed { .. })
        ));
        let replay = http
            .get(&url)
            .header(header::HOST, AUTHORITY)
            .send()
            .await
            .unwrap();
        assert_eq!(replay.status(), StatusCode::GONE);
        stop.notify_one();
        tokio::time::timeout(Duration::from_secs(3), server)
            .await
            .unwrap()
            .unwrap();
    }
}
