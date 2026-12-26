//! The KingsIsle clients wizlaunch can start. Wizard101 is the default;
//! Pirate101 shares the launcher/vault but differs in executable, Steam App ID
//! and login host. Both log in through memory: credentials are written into the
//! client and dispatched by its own code, so they never reach the command line
//! (argv is world-readable through /proc on Linux).
use crate::errors::VaultError;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Game {
    pub id: &'static str,
    pub exe: &'static str,
    pub steam_app_id: &'static str,
    pub default_login_server: &'static str,
    /// Extra client arguments this game needs to reach its login screen.
    pub client_args: &'static [&'static str],
}

pub const WIZARD101: Game = Game {
    id: "wizard101",
    exe: "WizardGraphicalClient.exe",
    steam_app_id: "799960",
    default_login_server: "login.us.wizard101.com:12000",
    client_args: &[],
};

pub const PIRATE101: Game = Game {
    id: "pirate101",
    exe: "Pirate.exe",
    steam_app_id: "620620",
    default_login_server: "login.us.pirate101.com:12000",
    // Disables the client's built-in patching, as PirateLauncher.exe does.
    client_args: &["-P", "0"],
};

pub const ALL: [&Game; 2] = [&WIZARD101, &PIRATE101];

pub fn resolve(id: Option<&str>) -> Result<&'static Game, VaultError> {
    match id.map(|s| s.trim().to_ascii_lowercase()) {
        None => Ok(&WIZARD101),
        Some(s) if s.is_empty() => Ok(&WIZARD101),
        Some(s) => ALL
            .iter()
            .copied()
            .find(|g| g.id == s)
            .ok_or_else(|| VaultError::LaunchFailed(format!("unknown game '{s}' (expected wizard101 or pirate101)"))),
    }
}

/// Whether `argv0` (a path or bare file name) is one of the known game clients.
pub fn is_game_exe(argv0: &str) -> bool {
    game_for_exe(argv0).is_some()
}

pub fn game_for_exe(argv0: &str) -> Option<&'static Game> {
    let name = argv0.rsplit(['/', '\\']).next().unwrap_or("");
    ALL.iter().copied().find(|g| name.eq_ignore_ascii_case(g.exe))
}
