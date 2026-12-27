//! cargo run --no-default-features --example launch_clients -- GAME_PATH [--steam]
//! Launches two clients, checks exact pairing, and leaves them open for hook checks.
use std::{
    collections::{HashMap, HashSet},
    thread,
    time::{Duration, Instant},
};
use wizlaunch::{launcher, steam};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let path = std::env::args()
        .nth(1)
        .ok_or("supply the game directory containing Bin")?;
    let steam_mode = std::env::args().any(|a| a == "--steam");
    if steam_mode {
        steam::ensure_steam_ready(steam::STEAM_LOGIN_TIMEOUT_SECS)?;
        steam::ensure_steam_appid(&path, wizlaunch::game::WIZARD101.steam_app_id)?;
    }
    let before: HashSet<_> = launcher::get_wizard_handles().into_iter().collect();
    let mut launched = HashMap::new();
    for label in ["account-A", "account-B"] {
        let pid = launcher::launch_game(&path, "login.us.wizard101.com:12000", steam_mode, &wizlaunch::game::WIZARD101)?;
        println!("{label}: launch PID {pid}");
        launched.insert(pid, label);
    }
    let deadline = Instant::now() + Duration::from_secs(90);
    while !launched.is_empty() && Instant::now() < deadline {
        for handle in launcher::get_wizard_handles() {
            if before.contains(&handle) {
                continue;
            }
            #[cfg(any(target_os = "linux", target_os = "macos"))]
            let launch_pid = launcher::get_launch_pid(handle);
            #[cfg(not(any(target_os = "linux", target_os = "macos")))]
            let launch_pid = launcher::get_window_pid(handle);
            if let Some(label) = launched.remove(&launch_pid) {
                let pid = launcher::get_window_pid(handle);
                assert!(launcher::is_window_valid(handle));
                #[cfg(target_os = "linux")]
                {
                    use std::os::unix::fs::FileExt;
                    let mem = std::fs::File::open(format!("/proc/{pid}/mem"))?;
                    let maps = std::fs::read_to_string(format!("/proc/{pid}/maps"))?;
                    let first = maps
                        .lines()
                        .find(|line| {
                            line.to_ascii_lowercase()
                                .contains("wizardgraphicalclient.exe")
                        })
                        .ok_or("game executable mapping not found")?;
                    let address = u64::from_str_radix(first.split('-').next().unwrap(), 16)?;
                    let mut byte = [0; 2];
                    mem.read_exact_at(&mut byte, address)?;
                    assert_eq!(&byte, b"MZ");
                }
                println!("{label}: window {handle}, game PID {pid}, launch PID {launch_pid} (memory readable on Linux)");
            }
        }
        thread::sleep(Duration::from_millis(500));
    }
    if !launched.is_empty() {
        return Err(format!("unpaired launches: {launched:?}").into());
    }
    Ok(())
}
