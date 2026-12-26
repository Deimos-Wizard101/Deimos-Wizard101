pub mod errors;
pub mod game;
pub mod metadata;

// Windows retains its native implementations; Linux/macOS launch through Wine.
// Other targets retain unsupported-platform stubs.
#[cfg(windows)]
pub mod credential_store;
#[cfg(not(windows))]
#[path = "credential_store_keyring.rs"]
pub mod credential_store;

#[cfg(windows)]
pub mod credui;
#[cfg(not(windows))]
#[path = "credui_stub.rs"]
pub mod credui;

#[cfg(windows)]
pub mod launcher;
#[cfg(any(target_os = "linux", target_os = "macos"))]
#[path = "launcher_unix.rs"]
pub mod launcher;
#[cfg(not(any(windows, target_os = "linux", target_os = "macos")))]
#[path = "launcher_stub.rs"]
pub mod launcher;

#[cfg(windows)]
pub mod login;
#[cfg(any(target_os = "linux", target_os = "macos"))]
#[path = "login_unix.rs"]
pub mod login;
#[cfg(not(any(windows, target_os = "linux", target_os = "macos")))]
#[path = "login_stub.rs"]
pub mod login;

#[cfg(windows)]
pub mod steam;
#[cfg(any(target_os = "linux", target_os = "macos"))]
#[path = "steam_unix.rs"]
pub mod steam;
#[cfg(not(any(windows, target_os = "linux", target_os = "macos")))]
#[path = "steam_stub.rs"]
pub mod steam;

#[cfg(feature = "pyo3")]
mod python;

#[cfg(feature = "pyo3")]
pub use python::*;
