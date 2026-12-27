use crate::{credential_store, credui, errors::VaultError, game, launcher, login, metadata, steam};
use pyo3::prelude::*;
use std::collections::HashMap;

// ── Credential management ──────────────────────────────────────────

#[pyfunction]
fn prompt_save_account(py: Python<'_>, nickname: String) -> PyResult<()> {
    py.allow_threads(|| {
        let (username, password) =
            credui::prompt_credentials("Deimos — Save Account", &format!("Enter credentials for '{nickname}'"))?;
        credential_store::write_credential(&nickname, &username, &password)?;
        metadata::ensure_nickname(&nickname)?;
        Ok::<(), VaultError>(())
    })?;
    Ok(())
}

/// Save an account whose credentials were collected by the caller.
///
///  relies on the Windows CredUI dialog, which has no
/// equivalent off Windows; there Deimos collects the fields in its own Qt dialog
/// and calls this instead.
#[pyfunction]
fn save_account(
    py: Python<'_>,
    nickname: String,
    username: String,
    password: String,
) -> PyResult<()> {
    py.allow_threads(|| {
        credential_store::write_credential(&nickname, &username, &password)?;
        metadata::ensure_nickname(&nickname)?;
        Ok::<(), VaultError>(())
    })?;
    Ok(())
}

#[pyfunction]
fn delete_account(nickname: String) -> PyResult<()> {
    credential_store::delete_credential(&nickname)?;
    metadata::remove_nickname(&nickname)?;
    Ok(())
}

#[pyfunction]
fn list_accounts() -> PyResult<Vec<String>> {
    let cred_nicks = credential_store::list_credential_nicknames()?;
    let ordered = metadata::get_ordered_nicknames(&cred_nicks)?;
    Ok(ordered)
}

#[pyfunction]
fn reorder_accounts(ordered: Vec<String>) -> PyResult<()> {
    metadata::reorder(&ordered)?;
    Ok(())
}

#[pyfunction]
fn has_account(nickname: String) -> PyResult<bool> {
    Ok(credential_store::has_credential(&nickname))
}

// ── Per-account settings & validation ──────────────────────────────

/// Validate an account entry, returning a human-readable error string if it
/// needs attention, or `None` if it's fully configured. Older entries saved
/// before Steam support lack a Steam-mode flag and must be updated.
#[pyfunction]
fn validate_account(nickname: String) -> PyResult<Option<String>> {
    match metadata::get_steam(&nickname)? {
        Some(_) => Ok(None),
        None => Ok(Some(
            "This account was saved before Steam support was added. \
             Update it to choose whether it launches in Steam mode."
                .to_string(),
        )),
    }
}

/// Get an account's Steam-mode flag (`None` if unconfigured).
#[pyfunction]
fn get_account_steam(nickname: String) -> PyResult<Option<bool>> {
    Ok(metadata::get_steam(&nickname)?)
}

/// Set whether an account launches in Steam mode.
#[pyfunction]
fn set_account_steam(nickname: String, steam: bool) -> PyResult<()> {
    metadata::set_steam(&nickname, steam)?;
    Ok(())
}

/// Get an account's window placement / resolution config as a tuple
/// `(x, y, w, h, res_w, res_h, locked, borderless)`, or `None` if unset.
#[pyfunction]
fn get_window_config(
    nickname: String,
) -> PyResult<Option<(i32, i32, u32, u32, u32, u32, bool, bool)>> {
    match metadata::get_window(&nickname)? {
        Some(c) => Ok(Some((c.x, c.y, c.w, c.h, c.res_w, c.res_h, c.locked, c.borderless))),
        None => Ok(None),
    }
}

/// Set an account's window placement / resolution config.
#[pyfunction]
#[pyo3(signature = (nickname, x, y, w, h, res_w, res_h, locked, borderless = false))]
fn set_window_config(
    nickname: String,
    x: i32,
    y: i32,
    w: u32,
    h: u32,
    res_w: u32,
    res_h: u32,
    locked: bool,
    borderless: bool,
) -> PyResult<()> {
    metadata::set_window(
        &nickname,
        metadata::WindowConfig { x, y, w, h, res_w, res_h, locked, borderless },
    )?;
    Ok(())
}

/// Clear an account's window config.
#[pyfunction]
fn clear_window_config(nickname: String) -> PyResult<()> {
    metadata::clear_window(&nickname)?;
    Ok(())
}

// ── GID tracking ───────────────────────────────────────────────────

#[pyfunction]
fn update_player_gid(nickname: String, gid: u64) -> PyResult<()> {
    metadata::update_gid(&nickname, gid)?;
    Ok(())
}

#[pyfunction]
fn get_player_gid(nickname: String) -> PyResult<Option<u64>> {
    let gid = metadata::get_gid(&nickname)?;
    Ok(gid)
}

#[pyfunction]
fn get_nickname_by_gid(gid: u64) -> PyResult<Option<String>> {
    let nick = metadata::get_nickname_by_gid(gid)?;
    Ok(nick)
}

// ── Launch + login ─────────────────────────────────────────────────

fn configured_steam(nickname: &str) -> Result<bool, VaultError> {
    metadata::get_steam(nickname)?.ok_or_else(|| VaultError::LaunchFailed(format!(
        "Account '{nickname}' is unconfigured; choose whether it launches in Steam mode"
    )))
}

fn login_handle(handle: isize, username: &str, password: &str, game: &game::Game) -> Result<isize, VaultError> {
    #[cfg(any(target_os = "linux", target_os = "macos"))]
    let pid = launcher::get_window_pid(handle);
    #[cfg(target_os = "macos")]
    eprintln!("wizlaunch: paired game PID {pid}; starting native login");
    let result = login::login_to_instance(handle, username, password, game);
    launcher::enable_window(handle, true);
    result?;
    #[cfg(target_os = "macos")]
    eprintln!("wizlaunch: game confirmed authentication for PID {pid}");
    // Wine can replace its splash window while the game initializes.
    #[cfg(any(target_os = "linux", target_os = "macos"))]
    let handle = launcher::get_wizard_handles().into_iter()
        .find(|h| launcher::get_window_pid(*h) == pid)
        .ok_or_else(|| VaultError::LoginFailed("game window disappeared during login".into()))?;
    Ok(handle)
}

#[pyfunction]
#[pyo3(signature = (nickname, game_path, login_server=None, timeout_secs=30, game=None))]
fn launch_instance(
    py: Python<'_>,
    nickname: String,
    game_path: String,
    login_server: Option<String>,
    timeout_secs: u64,
    game: Option<String>,
) -> PyResult<isize> {
    let game = game::resolve(game.as_deref())?;
    let login_server = login_server.unwrap_or_else(|| game.default_login_server.to_string());
    let steam = configured_steam(&nickname)?;
    py.allow_threads(|| {
        if steam {
            steam::ensure_steam_ready(steam::STEAM_LOGIN_TIMEOUT_SECS)?;
            steam::ensure_steam_appid(&game_path, game.steam_app_id)?;
        }

        #[cfg(not(any(target_os = "linux", target_os = "macos")))]
        let before: std::collections::HashSet<isize> =
            launcher::get_game_handles(game).into_iter().collect();

        let _pid = launcher::launch_game(&game_path, &login_server, steam, game)?;

        #[cfg(any(target_os = "linux", target_os = "macos"))]
        let handle = launcher::wait_for_launch_handle(_pid, timeout_secs)?;
        #[cfg(not(any(target_os = "linux", target_os = "macos")))]
        let handle = launcher::wait_for_new_handle(&before, timeout_secs, game)?;

        launcher::enable_window(handle, false);
        std::thread::sleep(std::time::Duration::from_secs(2));

        let (username, password) = credential_store::read_credential(&nickname)?;
        let handle = login_handle(handle, &username, &password, game)?;

        Ok::<isize, VaultError>(handle)
    })
    .map_err(Into::into)
}

#[pyfunction]
#[pyo3(signature = (nicknames, game_path, login_server=None, timeout_secs=30, game=None))]
fn launch_instances(
    py: Python<'_>,
    nicknames: Vec<String>,
    game_path: String,
    login_server: Option<String>,
    timeout_secs: u64,
    game: Option<String>,
) -> PyResult<HashMap<String, isize>> {
    let game = game::resolve(game.as_deref())?;
    let login_server = login_server.unwrap_or_else(|| game.default_login_server.to_string());
    // Resolve per-account Steam mode up front so we can prepare Steam once.
    let mut steam_flags: Vec<bool> = Vec::with_capacity(nicknames.len());
    for nickname in &nicknames {
        steam_flags.push(configured_steam(nickname)?);
    }
    let any_steam = steam_flags.iter().any(|&s| s);
    py.allow_threads(|| {
        if any_steam {
            steam::ensure_steam_ready(steam::STEAM_LOGIN_TIMEOUT_SECS)?;
            steam::ensure_steam_appid(&game_path, game.steam_app_id)?;
        }

        let mut known: std::collections::HashSet<isize> =
            launcher::get_game_handles(game).into_iter().collect();

        // Spawn every client before waiting so mixed Steam/non-Steam batches load
        // in parallel. Windows pairs by process ID; Wine's launch identity
        // preserves that association even after the game reparents itself.
        let mut pid_to_nick: HashMap<u32, String> = HashMap::new();
        let mut spawn_order: Vec<String> = Vec::with_capacity(nicknames.len());
        let mut spawn_error = None;
        for (nickname, &steam) in nicknames.iter().zip(steam_flags.iter()) {
            match launcher::launch_game(&game_path, &login_server, steam, game) {
                Ok(pid) => {
                    pid_to_nick.insert(pid, nickname.clone());
                    spawn_order.push(nickname.clone());
                }
                Err(e) => {
                    eprintln!("Failed to spawn client '{nickname}': {e}");
                    spawn_error = Some(e);
                }
            }
        }
        let want = spawn_order.len();
        if want == 0 {
            if let Some(error) = spawn_error { return Err(error); }
        }

        // Collect the new windows as clients finish loading (in parallel), pairing
        // each to its account by the spawning PID.
        let mut handle_for_nick: HashMap<String, isize> = HashMap::new();
        #[cfg(not(any(target_os = "linux", target_os = "macos")))]
        let mut leftover_handles: Vec<isize> = Vec::new();
        let deadline = std::time::Instant::now() + std::time::Duration::from_secs(timeout_secs);
        while handle_for_nick.len() < want && std::time::Instant::now() < deadline {
            for h in launcher::get_game_handles(game) {
                if known.contains(&h) {
                    continue; // already seen (pre-existing or handled)
                }
                #[cfg(any(target_os = "linux", target_os = "macos"))]
                let pid = launcher::get_launch_pid(h);
                #[cfg(not(any(target_os = "linux", target_os = "macos")))]
                let pid = launcher::get_window_pid(h);
                match pid_to_nick.remove(&pid) {
                    Some(nick) => {
                        known.insert(h);
                        handle_for_nick.insert(nick, h);
                    }
                    None => {
                        // Wine can expose its PID before its launch identity is
                        // readable. Retry it; never assign credentials by order.
                        #[cfg(not(any(target_os = "linux", target_os = "macos")))]
                        {
                            known.insert(h);
                            leftover_handles.push(h);
                        }
                    }
                }
            }
            if handle_for_nick.len() < want {
                std::thread::sleep(std::time::Duration::from_millis(500));
            }
        }

        // Fallback: if any window couldn't be matched by PID (unexpected — e.g. the
        // client re-execed), pair leftover windows to still-unmatched accounts in
        // spawn order so a launched client is never silently dropped.
        // Wine may reparent clients; an unverified window must never receive
        // another account's credentials based on the order windows appeared.
        #[cfg(not(any(target_os = "linux", target_os = "macos")))]
        if handle_for_nick.len() < want && !leftover_handles.is_empty() {
            let mut leftovers = leftover_handles.into_iter();
            for nick in &spawn_order {
                if handle_for_nick.contains_key(nick) {
                    continue;
                }
                match leftovers.next() {
                    Some(h) => {
                        handle_for_nick.insert(nick.clone(), h);
                    }
                    None => break,
                }
            }
        }

        #[cfg(any(target_os = "linux", target_os = "macos"))]
        if !pid_to_nick.is_empty() {
            #[cfg(target_os = "macos")]
            launcher::log_launch_diagnostics();
            return Err(VaultError::LaunchTimeout(format!(
                "No matching game windows for: {}. Detected game PIDs: {:?}. Check Proton/Wine startup output.",
                pid_to_nick.values().cloned().collect::<Vec<_>>().join(", "),
                launcher::get_game_handles(game).into_iter()
                    .map(launcher::get_window_pid).collect::<Vec<_>>()
            )));
        }

        // Freeze input on every window, let them finish initializing (they've been
        // loading in parallel), then log each in. Login is a memory write (no window
        // focus), so any-order logins are safe.
        for &handle in handle_for_nick.values() {
            launcher::enable_window(handle, false);
        }
        std::thread::sleep(std::time::Duration::from_secs(2));

        let mut results = HashMap::new();
        for (nickname, handle) in handle_for_nick {
            let (username, password) = credential_store::read_credential(&nickname)?;
            let handle = login_handle(handle, &username, &password, game)?;
            results.insert(nickname, handle);
        }

        Ok::<HashMap<String, isize>, VaultError>(results)
    })
    .map_err(Into::into)
}

// ── Utilities ──────────────────────────────────────────────────────

#[pyfunction]
fn kill_instance(handle: isize) -> PyResult<bool> {
    let result = launcher::kill_process_by_handle(handle)?;
    Ok(result)
}

#[pyfunction]
fn get_wizard_handles() -> PyResult<Vec<isize>> {
    Ok(launcher::get_wizard_handles())
}

/// Main window handles of the running clients of `game` ("wizard101" or "pirate101").
#[pyfunction]
#[pyo3(signature = (game=None))]
fn get_game_handles(game: Option<String>) -> PyResult<Vec<isize>> {
    let game = game::resolve(game.as_deref())?;
    Ok(launcher::get_game_handles(game))
}

// ── Module ─────────────────────────────────────────────────────────

#[pymodule]
pub fn wizlaunch(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", "0.5.0")?;  // 0.5.0: `game=` selects Wizard101 (default) or Pirate101; both log in through memory
    m.add_function(wrap_pyfunction!(prompt_save_account, m)?)?;
    m.add_function(wrap_pyfunction!(save_account, m)?)?;
    m.add_function(wrap_pyfunction!(delete_account, m)?)?;
    m.add_function(wrap_pyfunction!(list_accounts, m)?)?;
    m.add_function(wrap_pyfunction!(reorder_accounts, m)?)?;
    m.add_function(wrap_pyfunction!(has_account, m)?)?;
    m.add_function(wrap_pyfunction!(validate_account, m)?)?;
    m.add_function(wrap_pyfunction!(get_account_steam, m)?)?;
    m.add_function(wrap_pyfunction!(set_account_steam, m)?)?;
    m.add_function(wrap_pyfunction!(get_window_config, m)?)?;
    m.add_function(wrap_pyfunction!(set_window_config, m)?)?;
    m.add_function(wrap_pyfunction!(clear_window_config, m)?)?;
    m.add_function(wrap_pyfunction!(update_player_gid, m)?)?;
    m.add_function(wrap_pyfunction!(get_player_gid, m)?)?;
    m.add_function(wrap_pyfunction!(get_nickname_by_gid, m)?)?;
    m.add_function(wrap_pyfunction!(launch_instance, m)?)?;
    m.add_function(wrap_pyfunction!(launch_instances, m)?)?;
    m.add_function(wrap_pyfunction!(kill_instance, m)?)?;
    m.add_function(wrap_pyfunction!(get_wizard_handles, m)?)?;
    m.add_function(wrap_pyfunction!(get_game_handles, m)?)?;
    Ok(())
}
