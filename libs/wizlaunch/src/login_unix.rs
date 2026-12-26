//! Reuse the native zhol backend inside the signed Python host on macOS.
use crate::errors::VaultError;
use crate::game::Game;

#[cfg(feature = "pyo3")]
pub fn login_to_instance(
    handle: isize,
    username: &str,
    password: &str,
    game: &Game,
) -> Result<(), VaultError> {
    use pyo3::prelude::*;
    let pid = crate::launcher::get_window_pid(handle);
    if pid == 0 {
        return Err(VaultError::LoginFailed("Could not get game PID".into()));
    }
    Python::with_gil(|py| {
        let module = PyModule::from_code_bound(
            py,
            include_str!("login_unix.py"),
            "wizlaunch_login.py",
            "wizlaunch_login",
        )?;
        module.getattr("login")?.call1((pid, username, password, game.id))?;
        Ok::<_, PyErr>(())
    })
    .map_err(|e| VaultError::LoginFailed(format!("native login: {e}")))
}

#[cfg(not(feature = "pyo3"))]
pub fn login_to_instance(
    _handle: isize,
    _username: &str,
    _password: &str,
    _game: &Game,
) -> Result<(), VaultError> {
    Err(VaultError::LoginFailed(
        "native login requires the Python extension and zhol; launch through Deimos".into(),
    ))
}
