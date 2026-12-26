//! Native Deimos launches Wine/Proton with shared host mounts and process IDs.
use crate::errors::VaultError;
use crate::game::{self, Game};
use std::collections::{HashMap, HashSet};
use std::env;
#[cfg(target_os = "linux")]
use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{
    atomic::{AtomicU64, Ordering},
    Mutex, OnceLock,
};
use std::thread;
use std::time::{Duration, Instant};

const LAUNCH_TOKEN: &str = "WIZLAUNCH_LAUNCH_ID";
static NEXT_LAUNCH: AtomicU64 = AtomicU64::new(1);
static LAUNCHES: OnceLock<Mutex<HashMap<String, u32>>> = OnceLock::new();
#[cfg(target_os = "linux")]
static REAPING: OnceLock<Mutex<HashSet<u32>>> = OnceLock::new();

pub(crate) fn home() -> Result<PathBuf, VaultError> {
    env::var_os("HOME")
        .map(PathBuf::from)
        .ok_or_else(|| VaultError::LaunchFailed("HOME is not set".into()))
}

/// Proton is a `#!/usr/bin/env python3` script and Wine needs a 32-bit FHS
/// loader. Distributions that ship neither (NixOS, Guix) provide both only
/// inside Steam's FHS sandbox, which is how Steam itself starts Proton there;
/// without it the launch dies with exit 127 before Wine prints anything.
#[cfg(target_os = "linux")]
fn fhs_wrapper() -> Option<PathBuf> {
    if let Some(explicit) = env::var_os("WIZLAUNCH_FHS_WRAPPER") {
        return (!explicit.is_empty()).then(|| PathBuf::from(explicit));
    }
    if Path::new("/lib/ld-linux.so.2").exists() {
        return None;
    }
    let path = env::var_os("PATH")?;
    env::split_paths(&path)
        .map(|dir| dir.join("steam-run"))
        .find(|p| p.is_file())
}

/// The Steam Linux Runtime this Proton build declares it needs. `steam-run`
/// alone lacks the 32-bit libXi/libXcursor/libfreetype Wine loads at runtime;
/// without XInput2 the client hangs in an endless clip-cursor loop on the first
/// mouse click.
#[cfg(target_os = "linux")]
fn container_runtime(proton: &Path, steam_root: &Path) -> Option<PathBuf> {
    let value = |file: PathBuf, key: &str| {
        fs::read_to_string(file).ok()?.lines().find_map(|line| {
            let value = line.trim().strip_prefix(&format!("\"{key}\""))?;
            Some(value.trim().trim_matches('"').to_owned())
        })
    };
    let app_id = value(proton.with_file_name("toolmanifest.vdf"), "require_tool_appid")?;
    // Custom Proton builds live outside any library, in compatibilitytools.d.
    let own_library = proton.ancestors().nth(3).map(Path::to_path_buf);
    own_library
        .into_iter()
        .chain([steam_root.join("steamapps")])
        .find_map(|library| {
            let dir = value(library.join(format!("appmanifest_{app_id}.acf")), "installdir")?;
            let entry = library.join("common").join(dir).join("_v2-entry-point");
            entry.is_file().then_some(entry)
        })
}

#[cfg(target_os = "linux")]
pub(crate) fn steam_root() -> Result<PathBuf, VaultError> {
    if let Some(path) = env::var_os("STEAM_COMPAT_CLIENT_INSTALL_PATH") {
        return Ok(PathBuf::from(path));
    }
    let home = home()?;
    [".local/share/Steam", ".steam/root", ".steam/steam"]
        .iter()
        .map(|p| home.join(p))
        .find(|p| p.is_dir())
        .ok_or_else(|| {
            VaultError::LaunchFailed(
                "could not locate Steam; set STEAM_COMPAT_CLIENT_INSTALL_PATH".into(),
            )
        })
}

#[cfg(target_os = "macos")]
pub(crate) fn wine_prefix() -> Result<PathBuf, VaultError> {
    if let Some(path) = env::var_os("WIZLAUNCH_PREFIX").or_else(|| env::var_os("WINEPREFIX")) {
        return Ok(PathBuf::from(path));
    }
    let bottle = env::var_os("WIZLAUNCH_BOTTLE").ok_or_else(|| VaultError::LaunchFailed(
        "set WIZLAUNCH_BOTTLE to your CrossOver bottle name, or WIZLAUNCH_PREFIX to your Wine prefix".into()))?;
    Ok(home()?
        .join("Library/Application Support/CrossOver/Bottles")
        .join(bottle))
}

#[cfg(target_os = "macos")]
pub(crate) fn wine_command() -> Result<Command, VaultError> {
    let runner = env::var_os("WIZLAUNCH_WINE")
        .map(PathBuf::from)
        .unwrap_or_else(|| {
            PathBuf::from("/Applications/CrossOver.app/Contents/SharedSupport/CrossOver/bin/wine")
        });
    let prefix = wine_prefix()?;
    if !prefix.is_dir() {
        return Err(VaultError::LaunchFailed(format!(
            "Wine prefix not found: {}",
            prefix.display()
        )));
    }
    let mut cmd = Command::new(&runner);
    // The official Wizard101 bundle uses the same wrapper in Wizard101/wine;
    // its directory name is not a reliable way to identify CrossOver.
    if is_crossover_wrapper(&runner) {
        let bottle = prefix
            .file_name()
            .ok_or_else(|| VaultError::LaunchFailed("invalid bottle path".into()))?;
        cmd.arg("--bottle")
            .arg(bottle)
            .env("CX_BOTTLE", bottle)
            .env("CX_BOTTLE_PATH", prefix.parent().unwrap());
    }
    cmd.env("WINEPREFIX", prefix);
    Ok(cmd)
}

#[cfg(any(target_os = "macos", test))]
fn is_crossover_wrapper(runner: &Path) -> bool {
    use std::io::Read;
    let mut header = String::new();
    std::fs::File::open(runner)
        .and_then(|file| file.take(8192).read_to_string(&mut header))
        .is_ok()
        && header.starts_with("#!/usr/bin/perl")
        && header.contains("use CXUtils;")
}

#[cfg(any(target_os = "macos", test))]
fn configure_wine_launch(cmd: &mut Command, bin: &Path) {
    if is_crossover_wrapper(Path::new(cmd.get_program())) {
        let loader = Path::new(cmd.get_program()).with_file_name("wineloader64");
        if loader.is_file() {
            // winewrapper --run creates another Windows process, which can start
            // a new Unix group. --ux-app keeps CrossOver's bottle setup but execs
            // the native loader directly, preserving our per-account group.
            // Command::current_dir supplies Bin; --workdir is a winewrapper flag.
            cmd.arg("--ux-app").arg(loader);
            return;
        }
        // CrossOver manages the Windows working directory separately from the wrapper's.
        cmd.arg("--workdir").arg(bin);
    }
}

pub fn launch_game(
    game_path: &str,
    login_server: &str,
    steam: bool,
    game: &Game,
) -> Result<u32, VaultError> {
    #[cfg(target_os = "linux")]
    {
        // Wine double-forks; keep its orphans under Deimos while it is alive.
        // Cross-run memory access comes from the user namespace below.
        unsafe extern "C" {
            fn prctl(option: i32, ...) -> i32;
        }
        if unsafe { prctl(36, 1usize, 0usize, 0usize, 0usize) } != 0 {
            return Err(VaultError::LaunchFailed(format!(
                "PR_SET_CHILD_SUBREAPER: {}",
                std::io::Error::last_os_error()
            )));
        }
    }
    let bin = Path::new(game_path)
        .join("Bin")
        .canonicalize()
        .map_err(|e| VaultError::LaunchFailed(format!("game Bin directory: {e}")))?;
    let exe = bin.join(game.exe);
    if !exe.is_file() {
        return Err(VaultError::LaunchFailed(format!(
            "Executable not found: {}",
            exe.display()
        )));
    }
    let (host, port) = login_server
        .rsplit_once(':')
        .filter(|(h, p)| !h.is_empty() && !p.is_empty())
        .ok_or_else(|| {
            VaultError::LaunchFailed(format!(
                "Invalid login server '{login_server}', expected host:port"
            ))
        })?;

    #[cfg(target_os = "linux")]
    let mut cmd = {
        let root = steam_root()?;
        let mut proton = env::var_os("WIZLAUNCH_PROTON")
            .map(PathBuf::from)
            .unwrap_or_else(|| root.join("steamapps/common/Proton - Experimental"));
        if proton.is_dir() {
            proton.push("proton");
        }
        // The existing Steam prefix has the game's graphics configuration. A
        // fresh Deimos prefix can reach a window without ever rendering the UI.
        let library = bin
            .ancestors()
            .find(|p| p.file_name().is_some_and(|n| n == "steamapps"))
            .map(Path::to_path_buf)
            .unwrap_or_else(|| root.join("steamapps"));
        let steam_prefix = library.join("compatdata").join(game.steam_app_id);
        let prefix = env::var_os("WIZLAUNCH_PREFIX")
            .or_else(|| env::var_os("STEAM_COMPAT_DATA_PATH"))
            .map(PathBuf::from)
            .or_else(|| steam_prefix.join("pfx").is_dir().then_some(steam_prefix))
            .unwrap_or(
                env::var_os("DEIMOS_LINUX_HOME")
                    .map(PathBuf::from)
                    .unwrap_or(home()?.join(".local/share/Deimos-linux"))
                    .join("prefix"),
            );
        // A host process owned by the namespace creator can access its clients
        // even after their launcher exits (Yama scope 1). Keep host UIDs and the
        // mount/PID namespaces: a private /tmp would split the wineserver session.
        let mut cmd = Command::new("unshare");
        cmd.args(["--user", "--map-current-user", "--"]);
        if let Some(wrapper) = fhs_wrapper() {
            // steam-run's bwrap dies with its parent and takes the container down
            // with it. This shell outlives Deimos, so the client does too.
            cmd.args(["sh", "-c", "\"$@\"; exit $?", "sh"]).arg(wrapper);
            match container_runtime(&proton, &root) {
                Some(runtime) => {
                    cmd.arg(runtime).args(["--verb=run", "--"]);
                }
                None => eprintln!(
                    "wizlaunch: the Steam Linux Runtime for {} is not installed; the client may hang on mouse input",
                    proton.display()
                ),
            }
        }
        cmd.arg(proton)
            // `run` maps the Steam library drive; `runinprefix` does not.
            .arg("run")
            .env("STEAM_COMPAT_DATA_PATH", prefix)
            .env("STEAM_COMPAT_CLIENT_INSTALL_PATH", &root)
            .env("STEAM_COMPAT_INSTALL_PATH", bin.parent().unwrap())
            .env(
                "STEAM_COMPAT_LIBRARY_PATHS",
                env::var_os("STEAM_COMPAT_LIBRARY_PATHS")
                    .unwrap_or_else(|| library.into_os_string()),
            )
            .env(
                "PROTON_USE_XALIA",
                env::var_os("PROTON_USE_XALIA").unwrap_or("0".into()),
            );
        cmd
    };
    #[cfg(target_os = "macos")]
    let mut cmd = wine_command()?;

    let token = format!(
        "{}-{}",
        std::process::id(),
        NEXT_LAUNCH.fetch_add(1, Ordering::Relaxed)
    );
    #[cfg(target_os = "macos")]
    {
        use std::os::unix::process::CommandExt;
        configure_wine_launch(&mut cmd, &bin);
        // The direct native loader inherits this group even if Wine reparents it.
        // Each parallel launch needs a separate group to keep account pairing exact.
        cmd.process_group(0);
    }
    cmd.arg(exe);
    if steam {
        cmd.arg("-ST");
    }
    cmd.args(game.client_args);
    cmd.arg("-L").arg(host).arg(port);
    let mut child = cmd
        .current_dir(&bin)
        .env(LAUNCH_TOKEN, &token)
        .stdin(Stdio::null())
        .spawn()
        .map_err(|e| VaultError::LaunchFailed(format!("starting game runtime: {e}")))?;
    let pid = child.id();
    #[cfg(target_os = "macos")]
    eprintln!(
        "wizlaunch: wrapper PID {pid}, runtime {:?}, CrossOver={}, args {:?}, cwd {:?}, prefix {:?}",
        cmd.get_program(), is_crossover_wrapper(Path::new(cmd.get_program())),
        cmd.get_args().collect::<Vec<_>>(), bin, env::var_os("WIZLAUNCH_PREFIX")
    );
    LAUNCHES
        .get_or_init(Default::default)
        .lock()
        .unwrap()
        .insert(token.clone(), pid);
    thread::spawn(move || {
        let _ = child.wait();
        #[cfg(target_os = "macos")]
        if let Some(launches) = LAUNCHES.get() {
            launches.lock().unwrap().remove(&token);
        }
    });
    Ok(pid)
}

fn is_game(argv0: &str) -> bool {
    game::is_game_exe(argv0)
}

fn exe_game(argv0: &str) -> Option<&'static Game> {
    game::game_for_exe(argv0)
}

#[cfg(target_os = "linux")]
fn game_pids() -> Vec<u32> {
    game_pids_for(None)
}

/// PIDs of running clients, optionally only those of one game.
#[cfg(target_os = "linux")]
fn game_pids_for(game: Option<&Game>) -> Vec<u32> {
    fs::read_dir("/proc")
        .into_iter()
        .flatten()
        .flatten()
        .filter_map(|entry| {
            let pid = entry.file_name().to_str()?.parse().ok()?;
            let cmdline = fs::read(entry.path().join("cmdline")).ok()?;
            let argv0 = String::from_utf8_lossy(cmdline.split(|b| *b == 0).next()?);
            match game {
                Some(g) => (exe_game(&argv0) == Some(g)).then_some(pid),
                None => is_game(&argv0).then_some(pid),
            }
        })
        .collect()
}

#[cfg(target_os = "macos")]
fn game_pids() -> Vec<u32> {
    mac_game_pids(&output("/bin/ps", &["-axww", "-o", "pid=,comm="]), mac_process_argv)
}

#[cfg(any(target_os = "macos", test))]
fn native_wine_loader(path: &str) -> bool {
    matches!(path.rsplit('/').next().unwrap_or(""),
        "wine" | "wine64" | "wineloader" | "wineloader64" | "wine-preloader" | "wine64-preloader")
}

#[cfg(any(target_os = "macos", test))]
fn mac_game_argv(argv: &[String]) -> bool {
    let mut args = argv.iter();
    let Some(mut executable) = args.next() else { return false };
    // Direct Wine can retain its native loader as argv[0]. Only accept its
    // immediate executable operand, never an arbitrary later mention of the game.
    let mut loader = false;
    for _ in 0..2 {
        if !native_wine_loader(executable) { break; }
        let Some(next) = args.next() else { return false };
        executable = next;
        loader = true;
    }
    // Pirate101 is 32-bit, so the 64-bit loader starts it as another process
    // instead of becoming the game itself.
    exe_game(executable).is_some_and(|g| !loader || *g != game::PIRATE101)
}

#[cfg(any(target_os = "macos", test))]
fn mac_game_pids(snapshot: &str, argv: impl Fn(u32) -> Vec<String>) -> Vec<u32> {
    snapshot
        .lines()
        .filter_map(|line| {
            let (pid, executable) = line.trim().split_once(char::is_whitespace)?;
            let executable = executable.trim();
            if !is_game(executable) && !native_wine_loader(executable) { return None; }
            let pid = pid.parse().ok()?;
            mac_game_argv(&argv(pid)).then_some(pid)
        })
        .collect()
}

#[cfg(any(target_os = "macos", test))]
fn decode_mac_argv(bytes: &[u8]) -> Option<Vec<String>> {
    let argc = i32::from_ne_bytes(bytes.get(..4)?.try_into().ok()?);
    if argc <= 0 { return None; }
    let bytes = bytes.get(4..)?;
    let path_end = bytes.iter().position(|b| *b == 0)?;
    let mut rest = &bytes[path_end..];
    let start = rest.iter().position(|b| *b != 0)?;
    rest = &rest[start..];
    let mut args = Vec::new();
    for _ in 0..argc {
        let end = rest.iter().position(|b| *b == 0)?;
        args.push(String::from_utf8_lossy(&rest[..end]).into_owned());
        rest = &rest[end + 1..];
    }
    Some(args)
}

#[cfg(target_os = "macos")]
fn mac_process_argv(pid: u32) -> Vec<String> {
    unsafe extern "C" {
        fn sysctl(name: *mut i32, namelen: u32, oldp: *mut std::ffi::c_void,
            oldlenp: *mut usize, newp: *mut std::ffi::c_void, newlen: usize) -> i32;
    }
    let Ok(pid) = i32::try_from(pid) else { return Vec::new() };
    let mut max: i32 = 0;
    let mut size = std::mem::size_of::<i32>();
    let mut mib = [1, 8]; // CTL_KERN, KERN_ARGMAX
    if unsafe { sysctl(mib.as_mut_ptr(), 2, (&mut max as *mut i32).cast(),
        &mut size, std::ptr::null_mut(), 0) } != 0 || max <= 0 {
        return Vec::new();
    }
    let mut bytes = vec![0u8; max as usize];
    size = bytes.len();
    let mut mib = [1, 49, pid]; // CTL_KERN, KERN_PROCARGS2
    // ps renders argument boundaries as spaces; native argv preserves paths
    // such as Application Support and excludes environment entries via argc.
    if unsafe { sysctl(mib.as_mut_ptr(), 3, bytes.as_mut_ptr().cast(),
        &mut size, std::ptr::null_mut(), 0) } != 0 {
        return Vec::new();
    }
    decode_mac_argv(&bytes[..size]).unwrap_or_default()
}

#[cfg(test)]
mod tests {
    use super::*;

    const GAME_EXE: &str = game::WIZARD101.exe;

    #[test]
    fn parallel_process_groups_pair_only_their_own_children() {
        use std::io::{BufRead, BufReader, Write};
        use std::os::unix::process::CommandExt;

        let mut children = Vec::new();
        for _ in 0..2 {
            let mut wrapper = Command::new("/bin/sh")
                .args(["-c", "sleep 30 & game=$!; echo $game; read done; kill $game; wait"])
                .process_group(0)
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .stderr(Stdio::null())
                .spawn().unwrap();
            let mut line = String::new();
            BufReader::new(wrapper.stdout.take().unwrap()).read_line(&mut line).unwrap();
            children.push((wrapper, line.trim().parse::<u32>().unwrap()));
        }
        let launches = HashMap::from([
            ("first".to_string(), children[0].0.id()),
            ("second".to_string(), children[1].0.id()),
        ]);
        let matches: Vec<_> = children.iter()
            .map(|(wrapper, game)| (process_group_launch(*game, &launches), wrapper.id()))
            .collect();
        // Reap the fixtures even if a pairing assertion fails.
        for (mut wrapper, _) in children {
            writeln!(wrapper.stdin.take().unwrap(), "done").unwrap();
            wrapper.wait().unwrap();
        }
        for (actual, expected) in matches {
            assert_eq!(actual, expected);
        }
        assert_eq!(process_group_launch(std::process::id(), &launches), 0);
        assert_eq!(process_group_launch(0, &launches), 0);
        assert_eq!(process_group_launch(u32::MAX, &launches), 0);
    }

    #[test]
    fn bundled_crossover_receives_working_directory() {
        let root = env::temp_dir().join(format!(
            "wizlaunch-wrapper-{}-{}", std::process::id(),
            NEXT_LAUNCH.fetch_add(1, Ordering::Relaxed)
        ));
        let runner = root.join("Wizard101.app/Contents/SharedSupport/wizard101/Wizard101/wine");
        std::fs::create_dir_all(runner.parent().unwrap()).unwrap();
        std::fs::write(&runner, "#!/usr/bin/perl\nuse warnings;\nuse strict;\nuse CXUtils;\n").unwrap();
        let bin = root.join("bottle/drive_c/Program Files/Wizard101/Bin");
        {
            let mut cmd = Command::new(&runner);
            configure_wine_launch(&mut cmd, &bin);
            cmd.arg(bin.join(GAME_EXE)).args(["-L", "login.us.wizard101.com", "12000"]);
            let args: Vec<_> = cmd.get_args().map(|arg| arg.to_string_lossy().into_owned()).collect();
            assert_eq!(args, vec![
                "--workdir".to_string(), bin.to_string_lossy().into_owned(),
                bin.join(GAME_EXE).to_string_lossy().into_owned(),
                "-L".to_string(), "login.us.wizard101.com".to_string(), "12000".to_string(),
            ]);
        }
        let loader = runner.with_file_name("wineloader64");
        std::fs::write(&loader, b"\xcf\xfa\xed\xfe").unwrap();
        let mut direct = Command::new(&runner);
        direct.args(["--bottle", "wizard101"]);
        configure_wine_launch(&mut direct, &bin);
        direct.arg(bin.join(GAME_EXE)).args(["-ST", "-L", "login.us.wizard101.com", "12000"])
            .current_dir(&bin);
        let args: Vec<_> = direct.get_args().map(|arg| arg.to_string_lossy().into_owned()).collect();
        assert_eq!(args, vec![
            "--bottle".to_string(), "wizard101".to_string(),
            "--ux-app".to_string(), loader.to_string_lossy().into_owned(),
            bin.join(GAME_EXE).to_string_lossy().into_owned(),
            "-ST".to_string(), "-L".to_string(), "login.us.wizard101.com".to_string(), "12000".to_string(),
        ]);
        assert_eq!(direct.get_current_dir(), Some(bin.as_path()));
        // A native Wine executable must not receive CrossOver-only options.
        std::fs::write(&runner, b"\xcf\xfa\xed\xfe").unwrap();
        let mut native = Command::new(&runner);
        configure_wine_launch(&mut native, &bin);
        assert_eq!(native.get_args().count(), 0);
        std::fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn mac_processes_match_argv_zero_not_arguments() {
        let game = "/Users/gabe/Library/Application Support/Wizard101/Bin/WizardGraphicalClient.exe";
        let snapshot = format!("101 {game}\n102 /tmp/winetemp/wineloader64\n103 /usr/bin/grep\n104 /usr/bin/python3\n105 /tmp/wine64-preloader\n106 /tmp/wineloader64\n107 /tmp/wineloader64\n");
        let argv = |pid| {
            let args = match pid {
                101 => vec![game, "-L", "host", "12000"],
                102 => vec!["/tmp/wineloader64", game, "-L", "host", "12000"],
                105 => vec!["/tmp/wine64-preloader", "/tmp/wineloader64", game],
                106 => vec!["/tmp/wineloader64", "winewrapper.exe", "--run", game],
                107 => vec!["/tmp/wineloader64", "notepad.exe", game],
                _ => panic!("Unrelated processes must not be inspected"),
            };
            args.into_iter().map(str::to_owned).collect()
        };
        assert_eq!(mac_game_pids(&snapshot, argv), vec![101, 102, 105]);
    }

    #[test]
    fn mac_argv_preserves_spaces_and_stops_before_environment() {
        let mut raw = 3i32.to_ne_bytes().to_vec();
        raw.extend_from_slice(b"/tmp/wineloader64\0\0/loader/wineloader64\0/Library/Application Support/WizardGraphicalClient.exe\0\0SECRET=unused\0");
        let args = decode_mac_argv(&raw).unwrap();
        assert_eq!(args, vec!["/loader/wineloader64", "/Library/Application Support/WizardGraphicalClient.exe", ""]);
        assert!(mac_game_argv(&args));
        assert!(decode_mac_argv(&raw[..raw.len() - 20]).is_none());
        assert!(decode_mac_argv(&[]).is_none());
        assert!(decode_mac_argv(&0i32.to_ne_bytes()).is_none());
    }
}

fn output(program: &str, args: &[&str]) -> String {
    // Match wizwalker's five-second bound so an X server stall cannot hang launch.
    let Ok(mut child) = Command::new(program)
        .args(args)
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
    else {
        return String::new();
    };
    let stdout = child.stdout.take().unwrap();
    let reader = thread::spawn(move || {
        use std::io::Read;
        let mut result = String::new();
        let _ = stdout.take(4 * 1024 * 1024).read_to_string(&mut result);
        result
    });
    let deadline = Instant::now() + Duration::from_secs(5);
    loop {
        match child.try_wait() {
            Ok(Some(status)) => {
                let result = reader.join().unwrap_or_default();
                return if status.success() {
                    result.trim().to_owned()
                } else {
                    String::new()
                };
            }
            Ok(None) if Instant::now() < deadline => thread::sleep(Duration::from_millis(10)),
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return String::new();
            }
        }
    }
}

#[cfg(target_os = "linux")]
fn window_area(handle: isize) -> Option<u64> {
    let geometry = output(
        "xdotool",
        &["getwindowgeometry", "--shell", &handle.to_string()],
    );
    let value = |key: &str| {
        geometry
            .lines()
            .find_map(|line| line.strip_prefix(key)?.parse::<u64>().ok())
    };
    let (width, height) = (value("WIDTH=")?, value("HEIGHT=")?);
    (width > 1 && height > 1).then_some(width * height)
}

/// Main windows of every running client of either game (the pairing logic
/// matches launches by PID, so the mix is harmless).
pub fn get_wizard_handles() -> Vec<isize> {
    handles_for_pids(game_pids())
}

/// Main windows of the running clients of one game.
pub fn get_game_handles(game: &Game) -> Vec<isize> {
    #[cfg(target_os = "linux")]
    return handles_for_pids(game_pids_for(Some(game)));
    #[cfg(target_os = "macos")]
    return game_pids()
        .into_iter()
        .filter(|pid| mac_process_argv(*pid).iter().any(|a| exe_game(a) == Some(game)))
        .map(|pid| pid as isize)
        .collect();
}

fn handles_for_pids(pids: Vec<u32>) -> Vec<isize> {
    #[cfg(target_os = "linux")]
    return pids
        .into_iter()
        .filter_map(|pid| {
            output("xdotool", &["search", "--pid", &pid.to_string()])
                .lines()
                .filter_map(|line| line.parse::<isize>().ok())
                .filter_map(|handle| {
                    let area = window_area(handle)?;
                    (!output("xdotool", &["getwindowname", &handle.to_string()]).is_empty())
                        .then_some((handle, area))
                })
                .max_by_key(|(_, area)| *area)
                .map(|(handle, _)| handle)
        })
        .collect();
    #[cfg(target_os = "macos")]
    return pids.into_iter().map(|pid| pid as isize).collect();
}

pub fn get_window_pid(handle: isize) -> u32 {
    #[cfg(target_os = "linux")]
    return output("xdotool", &["getwindowpid", &handle.to_string()])
        .parse()
        .unwrap_or(0);
    #[cfg(target_os = "macos")]
    return u32::try_from(handle).unwrap_or(0);
}

#[cfg(any(target_os = "macos", test))]
fn process_group_launch(pid: u32, launches: &HashMap<String, u32>) -> u32 {
    unsafe extern "C" {
        fn getpgid(pid: i32) -> i32;
    }
    let Ok(pid) = i32::try_from(pid) else { return 0 };
    if pid <= 0 {
        return 0;
    }
    let group = unsafe { getpgid(pid) };
    if group > 0 && launches.values().any(|launch| *launch == group as u32) {
        group as u32
    } else {
        0
    }
}

#[cfg(target_os = "macos")]
pub fn log_launch_diagnostics() {
    let launches = LAUNCHES.get().and_then(|map| map.lock().ok().map(|map| map.clone()))
        .unwrap_or_default();
    for pid in game_pids().into_iter().chain(launches.values().copied()) {
        let launch = process_group_launch(pid, &launches);
        eprintln!("wizlaunch: PID {pid}, matched launch {launch}, process (pid ppid pgid command): {}",
            output("/bin/ps", &["-p", &pid.to_string(), "-o", "pid=,ppid=,pgid=,command="]));
    }
}

/// The launch wrapper's PID, for pairing only; memory and signals use the real PID.
pub fn get_launch_pid(handle: isize) -> u32 {
    let pid = get_window_pid(handle);
    // Wine reparents the game to init, losing ancestry before a window appears.
    // The inherited token survives that reparenting and distinguishes parallel launches.
    #[cfg(target_os = "linux")]
    let token = fs::read(format!("/proc/{pid}/environ"))
        .ok()
        .and_then(|bytes| {
            bytes.split(|b| *b == 0).find_map(|item| {
                String::from_utf8_lossy(item)
                    .strip_prefix(&format!("{LAUNCH_TOKEN}="))
                    .map(str::to_owned)
            })
        });
    #[cfg(target_os = "macos")]
    let launch_pid = LAUNCHES.get()
        .and_then(|map| map.lock().ok().map(|map| process_group_launch(pid, &map)))
        .unwrap_or(0);
    #[cfg(target_os = "linux")]
    let launch_pid = token
        .as_ref()
        .and_then(|t| LAUNCHES.get()?.lock().ok()?.get(t).copied())
        .unwrap_or(0);
    #[cfg(target_os = "linux")]
    if launch_pid != 0
        && REAPING
            .get_or_init(Default::default)
            .lock()
            .unwrap()
            .insert(pid)
    {
        thread::spawn(move || {
            unsafe extern "C" {
                fn waitpid(pid: i32, status: *mut i32, options: i32) -> i32;
            }
            // Subreaper adoption also makes us responsible for reaping the game.
            let result = unsafe { waitpid(pid as i32, std::ptr::null_mut(), 0) };
            if result > 0 {
                LAUNCHES
                    .get()
                    .unwrap()
                    .lock()
                    .unwrap()
                    .remove(&token.unwrap());
            }
            REAPING.get().unwrap().lock().unwrap().remove(&pid);
        });
    }
    launch_pid
}

pub fn wait_for_launch_handle(pid: u32, timeout_secs: u64) -> Result<isize, VaultError> {
    let deadline = Instant::now() + Duration::from_secs(timeout_secs);
    while Instant::now() < deadline {
        if let Some(handle) = get_wizard_handles()
            .into_iter()
            .find(|h| get_launch_pid(*h) == pid)
        {
            return Ok(handle);
        }
        thread::sleep(Duration::from_millis(500));
    }
    Err(VaultError::LaunchTimeout(format!(
        "No game window for launch PID {pid}; check Proton/Wine startup output"
    )))
}

pub fn wait_for_new_handle(
    before: &HashSet<isize>,
    timeout_secs: u64,
    game: &Game,
) -> Result<isize, VaultError> {
    let deadline = Instant::now() + Duration::from_secs(timeout_secs);
    while Instant::now() < deadline {
        if let Some(handle) = get_game_handles(game)
            .into_iter()
            .find(|h| !before.contains(h))
        {
            return Ok(handle);
        }
        thread::sleep(Duration::from_millis(500));
    }
    Err(VaultError::LaunchTimeout(
        "No new wizard window detected".into(),
    ))
}

// X11 and macOS have no equivalent to Win32 EnableWindow for another process.
pub fn enable_window(_handle: isize, _enable: bool) {}

pub fn is_window_valid(handle: isize) -> bool {
    #[cfg(target_os = "linux")]
    return !output(
        "xdotool",
        &["getwindowgeometry", "--shell", &handle.to_string()],
    )
    .is_empty();
    #[cfg(target_os = "macos")]
    return game_pids().contains(&get_window_pid(handle));
}

pub fn kill_process_by_handle(handle: isize) -> Result<bool, VaultError> {
    let pid = get_window_pid(handle);
    if pid == 0 {
        return Ok(false);
    }
    let status = Command::new("kill")
        .args(["-TERM", &pid.to_string()])
        .status()
        .map_err(|e| VaultError::LaunchFailed(format!("SIGTERM to game PID {pid}: {e}")))?;
    Ok(status.success())
}
