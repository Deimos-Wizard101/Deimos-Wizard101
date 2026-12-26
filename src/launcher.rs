use crate::errors::VaultError;
use crate::game::{Game, WIZARD101};
use std::collections::HashSet;
use std::ffi::c_void;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::thread;
use std::time::{Duration, Instant};
use windows::Win32::Foundation::{BOOL, HWND, LPARAM};
use windows::Win32::System::Diagnostics::ToolHelp::{
    CreateToolhelp32Snapshot, Process32FirstW, Process32NextW, PROCESSENTRY32W, TH32CS_SNAPPROCESS,
};
use windows::Win32::UI::WindowsAndMessaging::{
    EnumWindows, GetClassNameW, GetWindowRect, GetWindowThreadProcessId, IsWindow, IsWindowVisible,
};

const WIZARD_CLASS: &str = "Wizard Graphical Client";

/// Convert an isize handle to HWND (0.58 uses *mut c_void).
fn hwnd_from_isize(h: isize) -> HWND {
    HWND(h as *mut c_void)
}

/// Enumerate all open Wizard101 window handles (by window class).
pub fn get_wizard_handles() -> Vec<isize> {
    let mut handles: Vec<isize> = Vec::new();

    unsafe extern "system" fn enum_callback(hwnd: HWND, lparam: LPARAM) -> BOOL {
        let handles = &mut *(lparam.0 as *mut Vec<isize>);
        let mut class_buf = [0u16; 64];
        let len = GetClassNameW(hwnd, &mut class_buf);
        if len > 0 {
            let class_name = String::from_utf16_lossy(&class_buf[..len as usize]);
            if class_name == WIZARD_CLASS {
                handles.push(hwnd.0 as isize);
            }
        }
        BOOL(1) // continue enumeration
    }

    unsafe {
        let _ = EnumWindows(
            Some(enum_callback),
            LPARAM(&mut handles as *mut Vec<isize> as isize),
        );
    }

    handles
}

/// PIDs of running processes whose image name is `exe`.
fn pids_for_exe(exe: &str) -> Vec<u32> {
    let mut pids = Vec::new();
    let Ok(snapshot) = (unsafe { CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0) }) else {
        return pids;
    };
    let mut entry = PROCESSENTRY32W {
        dwSize: std::mem::size_of::<PROCESSENTRY32W>() as u32,
        ..Default::default()
    };
    unsafe {
        if Process32FirstW(snapshot, &mut entry).is_ok() {
            loop {
                let len = entry.szExeFile.iter().position(|c| *c == 0).unwrap_or(entry.szExeFile.len());
                let name = String::from_utf16_lossy(&entry.szExeFile[..len]);
                if name.eq_ignore_ascii_case(exe) {
                    pids.push(entry.th32ProcessID);
                }
                if Process32NextW(snapshot, &mut entry).is_err() {
                    break;
                }
            }
        }
        let _ = windows::Win32::Foundation::CloseHandle(snapshot);
    }
    pids
}

/// The largest visible top-level window of each PID in `pids`.
fn main_windows_for_pids(pids: &[u32]) -> Vec<isize> {
    struct Scan<'a> {
        pids: &'a [u32],
        best: std::collections::HashMap<u32, (i64, isize)>,
    }
    unsafe extern "system" fn enum_callback(hwnd: HWND, lparam: LPARAM) -> BOOL {
        let scan = &mut *(lparam.0 as *mut Scan);
        let mut pid: u32 = 0;
        GetWindowThreadProcessId(hwnd, Some(&mut pid));
        if !scan.pids.contains(&pid) || !IsWindowVisible(hwnd).as_bool() {
            return BOOL(1);
        }
        let mut rect = windows::Win32::Foundation::RECT::default();
        if GetWindowRect(hwnd, &mut rect).is_err() {
            return BOOL(1);
        }
        let area = ((rect.right - rect.left).max(0) as i64) * ((rect.bottom - rect.top).max(0) as i64);
        if area > 1 {
            let entry = scan.best.entry(pid).or_insert((0, 0));
            if area > entry.0 {
                *entry = (area, hwnd.0 as isize);
            }
        }
        BOOL(1)
    }
    let mut scan = Scan { pids, best: Default::default() };
    unsafe {
        let _ = EnumWindows(Some(enum_callback), LPARAM(&mut scan as *mut Scan as isize));
    }
    scan.best.into_values().map(|(_, h)| h).collect()
}

/// Main windows of the running clients of one game. Wizard101 keeps its window
/// class match; other games are matched by executable name.
pub fn get_game_handles(game: &Game) -> Vec<isize> {
    if *game == WIZARD101 {
        get_wizard_handles()
    } else {
        main_windows_for_pids(&pids_for_exe(game.exe))
    }
}

/// Normalize a user-supplied path to the platform's native separators.
fn normalize_path(path: &str) -> PathBuf {
    Path::new(path).components().collect()
}

/// Launch the game process.
/// `login_server` is "host:port" (e.g. "login.us.wizard101.com:12000").
/// When `steam` is true, the client is started in Steam mode (`-ST`); callers
/// are responsible for ensuring Steam is ready and `steam_appid.txt` is present
/// (see [`crate::steam`]).
///
/// Returns the spawned process ID. The client doesn't re-exec, so this PID owns
/// the resulting game window — callers can match a new window back to the exact
/// spawn via [`get_window_pid`].
pub fn launch_game(
    game_path: &str,
    login_server: &str,
    steam: bool,
    game: &Game,
) -> Result<u32, VaultError> {
    let bin_dir = normalize_path(game_path).join("Bin");
    let exe = bin_dir.join(game.exe);

    if !exe.exists() {
        return Err(VaultError::LaunchFailed(format!(
            "Executable not found: {}",
            exe.display()
        )));
    }

    let (host, port) = login_server.rsplit_once(':').ok_or_else(|| {
        VaultError::LaunchFailed(format!(
            "Invalid login server format '{login_server}', expected host:port"
        ))
    })?;

    let mut cmd = Command::new(&exe);
    if steam {
        cmd.arg("-ST");
    }
    cmd.args(game.client_args);
    cmd.arg("-L").arg(host).arg(port);
    let child = cmd
        .current_dir(&bin_dir)
        .spawn()
        .map_err(|e| VaultError::LaunchFailed(e.to_string()))?;

    Ok(child.id())
}

/// Wait for a new game window to appear that wasn't in `before_handles`.
/// Returns the new window handle, or error on timeout.
pub fn wait_for_new_handle(
    before_handles: &HashSet<isize>,
    timeout_secs: u64,
    game: &Game,
) -> Result<isize, VaultError> {
    let deadline = Instant::now() + Duration::from_secs(timeout_secs);

    while Instant::now() < deadline {
        let current = get_game_handles(game);
        for h in &current {
            if !before_handles.contains(h) {
                return Ok(*h);
            }
        }
        thread::sleep(Duration::from_millis(500));
    }

    Err(VaultError::LaunchTimeout(
        "No new wizard window detected".to_string(),
    ))
}

/// Get the process ID that owns a window handle (0 if the handle is invalid).
pub fn get_window_pid(hwnd: isize) -> u32 {
    let mut pid: u32 = 0;
    unsafe {
        GetWindowThreadProcessId(hwnd_from_isize(hwnd), Some(&mut pid));
    }
    pid
}

/// Disable or enable a window (prevents user input during login).
pub fn enable_window(hwnd: isize, enable: bool) {
    #[link(name = "user32")]
    extern "system" {
        fn EnableWindow(hwnd: *mut c_void, enable: i32) -> i32;
    }
    unsafe {
        EnableWindow(hwnd as *mut c_void, if enable { 1 } else { 0 });
    }
}

/// Check if a window handle is still valid.
pub fn is_window_valid(hwnd: isize) -> bool {
    unsafe { IsWindow(hwnd_from_isize(hwnd)).as_bool() }
}

/// Kill the process that owns a given window handle.
pub fn kill_process_by_handle(hwnd: isize) -> Result<bool, VaultError> {
    let mut pid: u32 = 0;
    unsafe {
        GetWindowThreadProcessId(hwnd_from_isize(hwnd), Some(&mut pid));
    }

    if pid == 0 {
        return Ok(false);
    }

    use windows::Win32::System::Threading::{OpenProcess, TerminateProcess, PROCESS_TERMINATE};

    unsafe {
        let process = OpenProcess(PROCESS_TERMINATE, false, pid)
            .map_err(|e| VaultError::WindowsApi(e.to_string()))?;
        let result = TerminateProcess(process, 1);
        let _ = windows::Win32::Foundation::CloseHandle(process);
        Ok(result.is_ok())
    }
}
