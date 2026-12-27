//! Account vault backed by the OS keyring (non-Windows).
//!
//! Windows keeps its own Credential Manager implementation in
//! `credential_store.rs`; moving it here would strand every account an existing
//! Windows install has already saved. Off Windows the `keyring` crate's default
//! stores are used: Secret Service over D-Bus on Linux (gnome-keyring, KWallet)
//! and the Keychain on macOS.
//!
//! One keyring entry holds both fields as a JSON object, so the username is
//! protected alongside the password rather than sitting in a plaintext index.
//!
//! The keyring has no enumeration API, so `list_credential_nicknames` reads the
//! nickname list `metadata` already maintains (`nicknames_order`) and keeps only
//! the entries the keyring can actually produce -- otherwise a keyring that was
//! cleared independently would leave phantom accounts in the launcher UI.
use crate::errors::VaultError;
use crate::metadata;
// Error comes from keyring's own re-export, not a direct keyring-core dependency:
// depending on keyring-core separately puts two copies in the graph and the error
// types stop unifying.
use keyring::v1::{Entry, Error as KeyringError};
use serde::{Deserialize, Serialize};

/// Keyring service name; the entry's username field carries the nickname, so an
/// account shows up as "Deimos / <nickname>" in Seahorse and friends.
const SERVICE: &str = "Deimos";

#[derive(Serialize, Deserialize)]
struct StoredCredential {
    username: String,
    password: String,
}

fn entry(nickname: &str) -> Result<Entry, VaultError> {
    // store_status() reports whether a backend was found at all; without this a
    // missing Secret Service surfaces as a confusing per-entry failure.
    if let Err(e) = Entry::store_status() {
        return Err(VaultError::CredentialWrite(format!(
            "no OS keyring available ({e}); on Linux this needs a Secret Service \
             provider such as gnome-keyring or kwallet to be running"
        )));
    }
    Entry::new(SERVICE, nickname)
        .map_err(|e| VaultError::CredentialWrite(format!("keyring entry for '{nickname}': {e}")))
}

pub fn write_credential(
    nickname: &str,
    username: &str,
    password: &str,
) -> Result<(), VaultError> {
    let blob = serde_json::to_string(&StoredCredential {
        username: username.to_string(),
        password: password.to_string(),
    })
    .map_err(|e| VaultError::CredentialWrite(e.to_string()))?;

    entry(nickname)?
        .set_password(&blob)
        .map_err(|e| VaultError::CredentialWrite(format!("{nickname}: {e}")))
}

pub fn read_credential(nickname: &str) -> Result<(String, String), VaultError> {
    let blob = entry(nickname)?.get_password().map_err(|e| match e {
        KeyringError::NoEntry => VaultError::CredentialNotFound(nickname.to_string()),
        other => VaultError::CredentialNotFound(format!("{nickname}: {other}")),
    })?;

    let stored: StoredCredential = serde_json::from_str(&blob)
        .map_err(|e| VaultError::CredentialNotFound(format!("{nickname}: malformed entry: {e}")))?;
    Ok((stored.username, stored.password))
}

pub fn delete_credential(nickname: &str) -> Result<(), VaultError> {
    entry(nickname)?.delete_credential().map_err(|e| match e {
        KeyringError::NoEntry => VaultError::CredentialNotFound(nickname.to_string()),
        other => VaultError::CredentialDelete(format!("{nickname}: {other}")),
    })
}

pub fn list_credential_nicknames() -> Result<Vec<String>, VaultError> {
    let meta = metadata::load()?;
    Ok(meta
        .nicknames_order
        .into_iter()
        .filter(|n| has_credential(n))
        .collect())
}

/// An entry that cannot be read right now, for instance because the user has not
/// unlocked the keyring, still counts: the account is not gone.
pub fn has_credential(nickname: &str) -> bool {
    match entry(nickname) {
        Ok(e) => !matches!(e.get_password(), Err(KeyringError::NoEntry)),
        Err(_) => false,
    }
}
