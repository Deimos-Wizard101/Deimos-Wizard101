//! Steam readiness for native Linux Steam and Windows Steam in a macOS bottle.
use crate::errors::VaultError;
#[cfg(target_os = "linux")]
use std::sync::Mutex;
use std::{
    env, fs,
    path::Path,
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant},
};

pub const WIZARD101_APP_ID: &str = "799960";
pub const STEAM_LOGIN_TIMEOUT_SECS: u64 = 180;
#[cfg(target_os = "linux")]
static STEAM_STARTED: Mutex<Option<std::time::SystemTime>> = Mutex::new(None);

pub fn is_steam_running() -> bool {
    #[cfg(target_os = "linux")]
    {
        if let Ok(home) = crate::launcher::home() {
            if fs::read_to_string(home.join(".steam/steam.pid"))
                .ok()
                .and_then(|s| s.trim().parse::<u32>().ok())
                .is_some_and(|pid| pid != 0 && Path::new(&format!("/proc/{pid}")).exists())
            {
                return true;
            }
        }
        fs::read_dir("/proc")
            .into_iter()
            .flatten()
            .flatten()
            .any(|entry| {
                fs::read_to_string(entry.path().join("comm")).is_ok_and(|s| s.trim() == "steam")
            })
    }
    #[cfg(target_os = "macos")]
    {
        Command::new("ps")
            .args(["-axww", "-o", "comm="])
            .output()
            .is_ok_and(|out| {
                String::from_utf8_lossy(&out.stdout).lines().any(|s| {
                    s.trim()
                        .rsplit(['/', '\\'])
                        .next()
                        .is_some_and(|s| s.eq_ignore_ascii_case("steam.exe"))
                })
            })
    }
}

pub fn is_steam_logged_in() -> bool {
    if !is_steam_running() {
        return false;
    }
    #[cfg(target_os = "linux")]
    let registry = crate::launcher::home()
        .ok()
        .and_then(|h| fs::read_to_string(h.join(".steam/registry.vdf")).ok());
    #[cfg(target_os = "macos")]
    let registry = crate::launcher::wine_prefix()
        .ok()
        .and_then(|p| fs::read_to_string(p.join("user.reg")).ok());
    let configured = registry.is_some_and(|text| {
        text.lines().any(|line| {
            let mut quoted = line.split('"');
            quoted.next();
            let key = quoted.next().unwrap_or("");
            let separator = quoted.next().unwrap_or("");
            let value = quoted.next().unwrap_or("");
            (cfg!(target_os = "linux")
                && key.eq_ignore_ascii_case("AutoLoginUser")
                && !value.is_empty())
                || (key.eq_ignore_ascii_case("ActiveUser")
                    && (value.parse::<u64>().is_ok_and(|n| n != 0)
                        || separator
                            .trim()
                            .strip_prefix("=dword:")
                            .is_some_and(|v| u64::from_str_radix(v, 16).is_ok_and(|n| n != 0))))
        })
    });
    #[cfg(target_os = "linux")]
    {
        // AutoLoginUser survives logout. In a live startup check it admitted the
        // game before Steam signed in, and the game's Steam API then exited.
        let Ok(root) = crate::launcher::steam_root() else {
            return false;
        };
        let log = root.join("logs/connection_log.txt");
        if let Some(started) = *STEAM_STARTED.lock().unwrap() {
            if !fs::metadata(&log)
                .and_then(|m| m.modified())
                .is_ok_and(|t| t >= started)
            {
                return false;
            }
        }
        configured
            && fs::read_to_string(log).is_ok_and(|text| {
                text.lines()
                    .rev()
                    .find_map(|line| line.split_once("[Logged ").map(|(_, state)| state))
                    .is_some_and(|state| state.starts_with("On,"))
            })
    }
    #[cfg(target_os = "macos")]
    configured
}

pub fn steam_exe_path() -> Option<String> {
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::fs::PermissionsExt;
        let on_path = env::var_os("PATH").and_then(|path| {
            env::split_paths(&path).map(|p| p.join("steam")).find(|p| {
                fs::metadata(p).is_ok_and(|m| m.is_file() && m.permissions().mode() & 0o111 != 0)
            })
        });
        on_path
            .or_else(|| {
                crate::launcher::home()
                    .ok()
                    .map(|h| h.join(".steam/steam/steam.sh"))
                    .filter(|p| p.is_file())
            })
            .map(|p| p.to_string_lossy().into_owned())
    }
    #[cfg(target_os = "macos")]
    {
        env::var("WIZLAUNCH_STEAM_EXE").ok().or_else(|| {
            crate::launcher::wine_prefix()
                .ok()
                .map(|p| p.join("drive_c/Program Files (x86)/Steam/steam.exe"))
                .filter(|p| p.is_file())
                .map(|p| p.to_string_lossy().into_owned())
        })
    }
}

pub fn launch_steam() -> Result<(), VaultError> {
    let exe = steam_exe_path().ok_or_else(|| {
        VaultError::SteamUnavailable(
            "could not locate Steam (on macOS install Windows Steam in the game bottle)".into(),
        )
    })?;
    #[cfg(target_os = "linux")]
    let mut cmd = Command::new(exe);
    #[cfg(target_os = "linux")]
    {
        *STEAM_STARTED.lock().unwrap() = Some(std::time::SystemTime::now());
    }
    #[cfg(target_os = "macos")]
    let mut cmd = {
        let mut cmd = crate::launcher::wine_command()?;
        cmd.arg(exe);
        cmd
    };
    use std::os::unix::process::CommandExt;
    let mut child = cmd
        .process_group(0)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|e| VaultError::SteamUnavailable(format!("failed to launch Steam: {e}")))?;
    thread::spawn(move || {
        let _ = child.wait();
    });
    Ok(())
}

pub fn ensure_steam_ready(timeout_secs: u64) -> Result<(), VaultError> {
    if is_steam_logged_in() {
        return Ok(());
    }
    if !is_steam_running() {
        launch_steam()?;
    }
    let deadline = Instant::now() + Duration::from_secs(timeout_secs);
    while Instant::now() < deadline {
        if is_steam_logged_in() {
            return Ok(());
        }
        thread::sleep(Duration::from_secs(1));
    }
    Err(VaultError::SteamLoginTimeout(format!(
        "Steam was not signed in within {timeout_secs}s"
    )))
}
/// Ensure `<game_path>/Bin/steam_appid.txt` contains Wizard101's App ID so the
/// directly-launched client can initialize the Steamworks API. Idempotent.
pub fn ensure_steam_appid(game_path: &str) -> Result<(), VaultError> {
    let bin_dir = Path::new(game_path).join("Bin");
    if !bin_dir.is_dir() {
        return Err(VaultError::LaunchFailed(format!(
            "Bin directory not found: {}",
            bin_dir.display()
        )));
    }

    let appid_file = bin_dir.join("steam_appid.txt");
    let needs_write = match fs::read_to_string(&appid_file) {
        Ok(existing) => existing.trim() != WIZARD101_APP_ID,
        Err(_) => true,
    };

    if needs_write {
        fs::write(&appid_file, WIZARD101_APP_ID).map_err(|e| {
            VaultError::LaunchFailed(format!("failed to write steam_appid.txt: {e}"))
        })?;
    }

    Ok(())
}
