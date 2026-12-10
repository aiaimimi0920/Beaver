mod browser;
mod oidc;

use beaver_core::{
    preferences::{SystemVault, Vault},
    store::Store,
};
use serde::Serialize;
use std::sync::{Arc, Mutex};

const CALLBACK_PATH: &str = "/v1/naccount/callback";
const CALLBACK: &str = "http://127.0.0.1:8766/v1/naccount/callback";
const AUTHORITY: &str = "127.0.0.1:8766";
const NAMESPACE: &str = "desktop-naccount";
const RECORD: &str = "profile-v1";
// Public desktop OAuth client registered for this exact callback.
const DEFAULT_CLIENT_ID: &str = "CEa7be5278117C1557eb0e7512d2E903e2E6cba97B7E56DDE5506368eeE2E968";

#[derive(Serialize)]
#[serde(tag = "status", rename_all = "camelCase")]
pub(crate) enum Status {
    Unconfigured,
    SignedOut,
    Pending,
    SignedIn {
        name: String,
        #[serde(rename = "expiresAt")]
        expires_at: u64,
    },
    Failed {
        message: &'static str,
    },
}

struct Attempt {
    state: String,
    verifier: String,
    taken: bool,
    shutdown: Arc<tokio::sync::Notify>,
}
#[derive(Default)]
struct Current {
    attempt: Option<Attempt>,
    error: Option<&'static str>,
}

#[derive(Clone)]
pub(crate) struct Account {
    store: Arc<Mutex<Store>>,
    current: Arc<Mutex<Current>>,
}

fn valid_client_id(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 128
        && value
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
}

fn client_id() -> Option<String> {
    if !cfg!(windows) {
        return None;
    }
    match std::env::var("BEAVER_NACCOUNT_CLIENT_ID") {
        Ok(value) => Some(value),
        Err(std::env::VarError::NotPresent) => Some(
            option_env!("BEAVER_NACCOUNT_CLIENT_ID")
                .unwrap_or(DEFAULT_CLIENT_ID)
                .to_owned(),
        ),
        Err(_) => None,
    }
    .filter(|value| valid_client_id(value))
}

impl Account {
    pub(crate) fn new(store: Arc<Mutex<Store>>) -> Self {
        Self {
            store,
            current: Arc::new(Mutex::new(Current::default())),
        }
    }

    fn status(&self) -> Result<Status, String> {
        let current = self.current.lock().map_err(|_| "账户状态暂不可用")?;
        if current.attempt.is_some() {
            return Ok(Status::Pending);
        }
        if let Some(message) = current.error {
            return Ok(Status::Failed { message });
        }
        let Some(client) = client_id() else {
            return Ok(Status::Unconfigured);
        };
        self.profile(&client)
    }

    fn profile(&self, client: &str) -> Result<Status, String> {
        let store = self.store.lock().map_err(|_| "账户数据暂不可用")?;
        let record = store
            .get::<String>(NAMESPACE, RECORD)
            .map_err(|_| "无法读取账户数据")?;
        let Some(record) = record else {
            return Ok(Status::SignedOut);
        };
        let plain = SystemVault
            .decrypt(&record)
            .map_err(|_| "无法解密账户数据，请退出后重新登录")?;
        let profile: oidc::Profile =
            serde_json::from_str(&plain).map_err(|_| "账户记录有误，请退出后重新登录")?;
        if profile.issuer != oidc::ISSUER
            || profile.client_id != client
            || profile.expires_at <= oidc::now()
        {
            store
                .remove(NAMESPACE, RECORD)
                .map_err(|_| "无法移除过期账户数据")?;
            return Ok(Status::SignedOut);
        }
        Ok(Status::SignedIn {
            name: profile.name,
            expires_at: profile.expires_at,
        })
    }

    fn start(&self) -> Result<Status, String> {
        let Some(client) = client_id() else {
            return Ok(Status::Unconfigured);
        };
        let mut current = self.current.lock().map_err(|_| "账户状态暂不可用")?;
        if current.attempt.is_some() {
            return Ok(Status::Pending);
        }
        if let signed_in @ Status::SignedIn { .. } = self.profile(&client)? {
            return Ok(signed_in);
        }
        let listener = std::net::TcpListener::bind(AUTHORITY)
            .map_err(|_| "登录回调端口 8766 已被占用，请关闭其他 Beaver 登录窗口后重试")?;
        listener
            .set_nonblocking(true)
            .map_err(|_| "无法启动登录回调")?;
        let listener =
            tokio::net::TcpListener::from_std(listener).map_err(|_| "无法启动登录回调")?;
        let attempt = Attempt {
            state: oidc::random(),
            verifier: oidc::random(),
            taken: false,
            shutdown: Arc::new(tokio::sync::Notify::new()),
        };
        let url = oidc::authorization(&client, &attempt.state, &attempt.verifier);
        let id = attempt.state.clone();
        let shutdown = attempt.shutdown.clone();
        current.error = None;
        current.attempt = Some(attempt);
        drop(current);
        if !browser::open(url.as_str()) {
            self.finish(&id, Err("无法打开默认浏览器"));
            return self.status();
        }
        tauri::async_runtime::spawn(browser::listen(
            listener,
            self.clone(),
            id,
            client,
            shutdown,
        ));
        Ok(Status::Pending)
    }

    fn cancel(&self, clear_profile: bool) -> Result<Status, String> {
        let mut current = self.current.lock().map_err(|_| "账户状态暂不可用")?;
        if let Some(attempt) = current.attempt.take() {
            attempt.shutdown.notify_one();
        }
        current.error = None;
        if clear_profile {
            self.store
                .lock()
                .map_err(|_| "账户数据暂不可用")?
                .remove(NAMESPACE, RECORD)
                .map_err(|_| "无法清除本机登录记录")?;
        }
        drop(current);
        self.status()
    }

    fn claim(&self, id: &str) -> Option<String> {
        let mut current = self.current.lock().ok()?;
        let attempt = current
            .attempt
            .as_mut()
            .filter(|a| a.state == id && !a.taken)?;
        attempt.taken = true;
        Some(std::mem::take(&mut attempt.verifier))
    }

    fn finish(&self, id: &str, result: Result<oidc::Profile, &'static str>) -> bool {
        let Ok(mut current) = self.current.lock() else {
            return false;
        };
        if !current.attempt.as_ref().is_some_and(|a| a.state == id) {
            return false;
        }
        current.attempt.take();
        let saved = result.and_then(|profile| {
            let plain = serde_json::to_string(&profile).map_err(|_| "无法保存账户信息")?;
            let sealed = SystemVault
                .encrypt(&plain)
                .map_err(|_| "无法使用 Windows 凭据保护保存账户")?;
            self.store
                .lock()
                .map_err(|_| "账户数据暂不可用")?
                .put(NAMESPACE, RECORD, &sealed)
                .map_err(|_| "无法保存账户信息")
        });
        current.error = saved.err();
        current.error.is_none()
    }
}

#[tauri::command]
pub(crate) async fn beaver_account(
    window: tauri::WebviewWindow,
    account: tauri::State<'_, Account>,
    action: String,
) -> Result<Status, String> {
    if window.label() != "main" {
        return Err("该窗口不能操作账户".into());
    }
    match action.as_str() {
        "status" => account.status(),
        "start" => account.start(),
        "cancel" => account.cancel(false),
        "logout" => account.cancel(true),
        _ => Err("不支持的账户操作".into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn cancelled_and_old_callbacks_cannot_complete_a_new_attempt() {
        let root = tempfile::tempdir().unwrap();
        let account = Account::new(Arc::new(Mutex::new(Store::open(root.path()).unwrap())));
        let start = |id: &str| {
            account.current.lock().unwrap().attempt = Some(Attempt {
                state: id.into(),
                verifier: "verifier".into(),
                taken: false,
                shutdown: Arc::new(tokio::sync::Notify::new()),
            });
        };
        start("first");
        assert!(account.claim("first").is_some());
        assert!(account.claim("first").is_none());
        account.cancel(false).unwrap();
        start("second");
        assert!(!account.finish("first", Err("previous")));
        assert!(account.claim("second").is_some());
    }
    #[test]
    fn client_id_is_a_bounded_public_identifier() {
        assert!(valid_client_id("Beaver_Desktop-1"));
        assert!(!valid_client_id("bad&token=secret"));
        assert!(!valid_client_id(""));
        assert!(!valid_client_id(&"a".repeat(129)));
    }

    #[cfg(windows)]
    #[test]
    fn verified_summary_is_dpapi_protected_and_logout_clears_only_account_record() {
        let root = tempfile::tempdir().unwrap();
        let store = Arc::new(Mutex::new(Store::open(root.path()).unwrap()));
        store
            .lock()
            .unwrap()
            .put("fixture", "project", &"preserve")
            .unwrap();
        let account = Account::new(store.clone());
        account.current.lock().unwrap().attempt = Some(Attempt {
            state: "test".into(),
            verifier: String::new(),
            taken: true,
            shutdown: Arc::new(tokio::sync::Notify::new()),
        });
        assert!(account.finish(
            "test",
            Ok(oidc::Profile {
                issuer: oidc::ISSUER.into(),
                client_id: "beaver-test".into(),
                subject: "private-profile-subject".into(),
                name: "Test User".into(),
                expires_at: oidc::now() + 60,
            })
        ));
        let encrypted = store
            .lock()
            .unwrap()
            .get::<String>(NAMESPACE, RECORD)
            .unwrap()
            .unwrap();
        assert!(encrypted.starts_with("beaver-dpapi-v1:"));
        assert!(!encrypted.contains("private-profile-subject"));
        assert!(matches!(
            account.profile("beaver-test"),
            Ok(Status::SignedIn { .. })
        ));
        account.cancel(true).unwrap();
        assert!(matches!(
            account.profile("beaver-test"),
            Ok(Status::SignedOut)
        ));
        assert_eq!(
            store
                .lock()
                .unwrap()
                .get::<String>("fixture", "project")
                .unwrap()
                .as_deref(),
            Some("preserve")
        );
    }
}
