use super::CALLBACK;
use anyhow::{anyhow, ensure, Context, Result};
use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine as _};
use jsonwebtoken::{decode, decode_header, Algorithm, DecodingKey, Validation};
use reqwest::{Client, Response, Url};
use serde::{de::DeserializeOwned, Deserialize};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

pub(super) const ISSUER: &str = "https://auth.aiaimimi.com";
const AUTHORIZE: &str = "https://auth.aiaimimi.com/oauth2/v1/authorize";
const MAX_RESPONSE: usize = 65_536;

pub(super) fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs()
}

pub(super) fn random() -> String {
    format!(
        "{}{}",
        uuid::Uuid::new_v4().simple(),
        uuid::Uuid::new_v4().simple()
    )
}

pub(super) fn authorization(client_id: &str, state: &str, verifier: &str, nonce: &str) -> Url {
    let mut url = Url::parse(AUTHORIZE).expect("fixed authorization endpoint");
    let challenge = URL_SAFE_NO_PAD.encode(Sha256::digest(verifier.as_bytes()));
    url.query_pairs_mut().extend_pairs([
        ("client_id", client_id),
        ("redirect_uri", CALLBACK),
        ("response_type", "code"),
        ("scope", "openid profile"),
        ("state", state),
        ("nonce", nonce),
        ("code_challenge", &challenge),
        ("code_challenge_method", "S256"),
    ]);
    url
}

fn endpoint(doc: &Value, key: &str) -> Result<Url> {
    let url = Url::parse(doc[key].as_str().context("missing endpoint")?)?;
    ensure!(
        url.origin().ascii_serialization() == ISSUER
            && url.username().is_empty()
            && url.password().is_none()
            && url.query().is_none()
            && url.fragment().is_none(),
        "unexpected endpoint"
    );
    Ok(url)
}

async fn read<T: DeserializeOwned>(mut response: Response) -> Result<T> {
    ensure!(
        response.status().is_success(),
        "NAccount rejected the request"
    );
    let mut bytes = Vec::new();
    while let Some(chunk) = response.chunk().await? {
        ensure!(
            bytes.len() + chunk.len() <= MAX_RESPONSE,
            "response too large"
        );
        bytes.extend_from_slice(&chunk);
    }
    Ok(serde_json::from_slice(&bytes)?)
}

#[derive(Deserialize)]
struct Token {
    access_token: String,
    id_token: String,
    token_type: String,
    expires_in: u64,
}

#[derive(Deserialize)]
struct Claims {
    sub: String,
    nonce: String,
    exp: u64,
    iat: u64,
    aud: Value,
    azp: Option<String>,
}

fn verified(jwt: &str, client_id: &str, nonce: &str, keys: &Value) -> Result<Claims> {
    let header = decode_header(jwt)?;
    ensure!(header.alg == Algorithm::RS256, "unexpected algorithm");
    let kid = header
        .kid
        .filter(|kid| !kid.is_empty())
        .context("missing key ID")?;
    let mut matches = keys["keys"]
        .as_array()
        .context("missing keys")?
        .iter()
        .filter(|key| key["kid"].as_str() == Some(kid.as_str()));
    let key = matches.next().context("unknown verification key")?;
    ensure!(
        matches.next().is_none()
            && key["kty"] == "RSA"
            && key.get("alg").is_none_or(|value| value == "RS256")
            && key.get("use").is_none_or(|value| value == "sig"),
        "ambiguous verification key"
    );
    let decoding_key = DecodingKey::from_rsa_components(
        key["n"].as_str().context("missing modulus")?,
        key["e"].as_str().context("missing exponent")?,
    )?;
    let mut check = Validation::new(Algorithm::RS256);
    check.set_issuer(&[ISSUER]);
    check.set_audience(&[client_id]);
    check.set_required_spec_claims(&["iss", "aud", "sub", "exp", "iat"]);
    check.validate_nbf = true;
    let claims = decode::<Claims>(jwt, &decoding_key, &check)?.claims;
    ensure!(
        claims.nonce == nonce
            && claims.exp > now()
            && claims.iat <= now().saturating_add(60)
            && claims.azp.as_deref().is_none_or(|azp| azp == client_id)
            && !claims
                .aud
                .as_array()
                .is_some_and(|values| values.len() > 1 && claims.azp.is_none())
            && !claims.sub.is_empty()
            && claims.sub.len() <= 200
            && !claims.sub.chars().any(char::is_control),
        "invalid login identity"
    );
    Ok(claims)
}

#[derive(serde::Serialize, Deserialize)]
pub(super) struct Profile {
    pub client_id: String,
    pub issuer: String,
    pub subject: String,
    pub name: String,
    pub expires_at: u64,
}

pub(super) async fn exchange(
    client_id: &str,
    code: &str,
    verifier: &str,
    nonce: &str,
) -> Result<Profile> {
    let http = Client::builder()
        .redirect(reqwest::redirect::Policy::none())
        .https_only(true)
        .timeout(Duration::from_secs(8))
        .user_agent("Beaver-NAccount/1")
        .build()?;
    let doc: Value = read(
        http.get(format!("{ISSUER}/.well-known/openid-configuration"))
            .send()
            .await?,
    )
    .await?;
    let supports = |key: &str, value: &str| {
        doc[key]
            .as_array()
            .is_some_and(|options| options.iter().any(|option| option == value))
    };
    ensure!(
        doc["issuer"] == ISSUER
            && supports("code_challenge_methods_supported", "S256")
            && supports("token_endpoint_auth_methods_supported", "none")
            && supports("id_token_signing_alg_values_supported", "RS256")
            && endpoint(&doc, "authorization_endpoint")?.as_str() == AUTHORIZE,
        "unexpected issuer"
    );
    let token_url = endpoint(&doc, "token_endpoint")?;
    let keys_url = endpoint(&doc, "jwks_uri")?;
    let profile_url = endpoint(&doc, "userinfo_endpoint")?;
    let token: Token = read(
        http.post(token_url)
            .form(&[
                ("grant_type", "authorization_code"),
                ("client_id", client_id),
                ("code", code),
                ("redirect_uri", CALLBACK),
                ("code_verifier", verifier),
            ])
            .send()
            .await?,
    )
    .await?;
    ensure!(
        token.token_type.eq_ignore_ascii_case("bearer")
            && !token.access_token.is_empty()
            && token.access_token.len() <= 8192
            && token.id_token.len() <= 16384
            && token.expires_in > 0,
        "invalid token response"
    );
    let keys = read(http.get(keys_url).send().await?).await?;
    let identity = verified(&token.id_token, client_id, nonce, &keys)?;
    let user: Value = read(
        http.get(profile_url)
            .bearer_auth(&token.access_token)
            .send()
            .await?,
    )
    .await?;
    ensure!(
        user["sub"].as_str() == Some(identity.sub.as_str()),
        "profile subject mismatch"
    );
    let name = ["nickname", "preferred_username", "name"]
        .into_iter()
        .filter_map(|field| user[field].as_str())
        .map(|value| {
            value
                .trim()
                .chars()
                .filter(|ch| !ch.is_control())
                .take(80)
                .collect::<String>()
        })
        .find(|value| !value.is_empty())
        .unwrap_or_else(|| identity.sub.clone());
    let expires_at = identity.exp.min(now().saturating_add(token.expires_in));
    if expires_at <= now() {
        return Err(anyhow!("login expired"));
    }
    // Only the verified identity summary is returned and stored; bearer tokens never reach the UI.
    Ok(Profile {
        issuer: ISSUER.into(),
        client_id: client_id.into(),
        subject: identity.sub,
        name,
        expires_at,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rejects_discovery_endpoints_outside_exact_issuer() {
        for value in [
            "http://auth.aiaimimi.com/token",
            "https://auth.aiaimimi.com.evil.test/token",
            "https://user@auth.aiaimimi.com/token",
            "https://auth.aiaimimi.com/token#secret",
            "https://auth.aiaimimi.com:444/token",
        ] {
            assert!(endpoint(&serde_json::json!({"token":value}), "token").is_err());
        }
        assert!(endpoint(
            &serde_json::json!({"token":"https://auth.aiaimimi.com/token"}),
            "token"
        )
        .is_ok());
    }
    #[test]
    fn browser_url_has_s256_state_and_nonce_but_not_the_verifier() {
        let url = authorization("beaver", "state", "test_verifier", "nonce");
        let fields = url
            .query_pairs()
            .collect::<std::collections::BTreeMap<_, _>>();
        assert_eq!(fields["redirect_uri"], CALLBACK);
        assert_eq!(fields["state"], "state");
        assert_eq!(fields["nonce"], "nonce");
        assert_eq!(fields["code_challenge_method"], "S256");
        assert_eq!(
            fields["code_challenge"],
            URL_SAFE_NO_PAD.encode(Sha256::digest(b"test_verifier"))
        );
        assert!(!url.as_str().contains("test_verifier"));
        assert_ne!(random(), random());
    }

    #[test]
    fn signed_id_token_requires_beaver_audience_nonce_expiry_and_exact_key() {
        let vectors: Value = serde_json::from_str(include_str!("oidc_vectors.json")).unwrap();
        let keys = &vectors["keys"];
        let valid = vectors["valid"].as_str().unwrap();
        let claims = verified(valid, "beaver-test", "attempt-nonce", keys).unwrap();
        assert_eq!(claims.sub, "test-subject");
        assert!(verified(valid, "loom-test", "attempt-nonce", keys).is_err());
        assert!(verified(valid, "beaver-test", "different-nonce", keys).is_err());
        for token in vectors["invalid"].as_array().unwrap() {
            assert!(verified(
                token.as_str().unwrap(),
                "beaver-test",
                "attempt-nonce",
                keys
            )
            .is_err());
        }
        let key = keys["keys"][0].clone();
        assert!(verified(
            valid,
            "beaver-test",
            "attempt-nonce",
            &serde_json::json!({"keys":[key, key]})
        )
        .is_err());
    }
}
