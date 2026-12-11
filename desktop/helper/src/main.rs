//! `mizan-helper`: pair this computer with MIZAN, then let MIZAN use it while you watch.
//!
//!   mizan-helper pair --server https://mizan.example [--name "My laptop"]   (code on stdin)
//!   mizan-helper run [--away-screenshots]
//!   mizan-helper status
//!   mizan-helper disconnect

use std::fs;
use std::io::{self, BufRead, IsTerminal, Write};
use std::path::PathBuf;
use std::process::ExitCode;
#[cfg(all(feature = "x11", target_os = "linux"))]
use std::{thread, time::Duration};

use serde::{Deserialize, Serialize};

use mizan_helper::client::{self, Failure, Server};
#[cfg(all(feature = "x11", target_os = "linux"))]
use mizan_helper::executor::{Entry, Observer, Settings, Shown};

const USAGE: &str = "\
MIZAN Helper: MIZAN sees your screen and uses your mouse and keyboard, every action shown.

  mizan-helper pair --server <address> [--name <name>]
      Pair this computer. Make a code in MIZAN (Settings, Devices, Connect your computer)
      and type it when asked (or pipe it in).
  mizan-helper run [--away-screenshots]
      Connect and answer MIZAN's steps until you close it. --away-screenshots lets MIZAN
      take screenshots for runs you are not watching (it never acts then).
  mizan-helper status
      The server, this computer's name, and whether MIZAN accepts it.
  mizan-helper disconnect
      Forget the credential on this computer.

Stop: the Stop button at the top right of the screen, or Ctrl+Alt+Shift+S.
The settings file is MIZAN_HELPER_CONFIG, or the system's default (docs/my-computer.md).";

/// What pairing left on this computer.
#[derive(Debug, Serialize, Deserialize)]
struct Saved {
    server: String,
    device_id: String,
    name: String,
    bearer: String,
}

fn config_path() -> Result<PathBuf, String> {
    if let Some(path) = std::env::var_os("MIZAN_HELPER_CONFIG") {
        return Ok(PathBuf::from(path));
    }
    let home = |var: &str| std::env::var_os(var).map(PathBuf::from);
    let dir = if cfg!(target_os = "windows") {
        home("APPDATA").map(|d| d.join("MIZAN Helper"))
    } else if cfg!(target_os = "macos") {
        home("HOME").map(|d| d.join("Library/Application Support/MIZAN Helper"))
    } else {
        home("XDG_CONFIG_HOME").or_else(|| home("HOME").map(|d| d.join(".config"))).map(|d| d.join("mizan-helper"))
    };
    dir.map(|d| d.join("config.json")).ok_or_else(|| "No home folder: set MIZAN_HELPER_CONFIG".into())
}

fn load() -> Result<Saved, String> {
    let path = config_path()?;
    let text = fs::read_to_string(&path)
        .map_err(|_| "This computer is not paired: run `mizan-helper pair` first".to_string())?;
    serde_json::from_str(&text).map_err(|_| format!("{} could not be read: pair again", path.display()))
}

/// Saved readable by this user only, replaced in one step.
fn save(saved: &Saved) -> Result<PathBuf, String> {
    let path = config_path()?;
    let dir = path.parent().ok_or("bad settings path")?;
    fs::create_dir_all(dir).map_err(|e| format!("{}: {e}", dir.display()))?;
    let part = path.with_extension("json.part");
    let mut options = fs::OpenOptions::new();
    options.write(true).create(true).truncate(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::{OpenOptionsExt, PermissionsExt};
        options.mode(0o600);
        let _ = fs::set_permissions(dir, fs::Permissions::from_mode(0o700));
    }
    let mut file = options.open(&part).map_err(|e| format!("{}: {e}", part.display()))?;
    let text = serde_json::to_string_pretty(saved).map_err(|e| e.to_string())?;
    file.write_all(text.as_bytes()).and_then(|_| file.sync_all()).map_err(|e| format!("{}: {e}", part.display()))?;
    fs::rename(&part, &path).map_err(|e| format!("{}: {e}", path.display()))?;
    Ok(path)
}

fn computer_name() -> String {
    let from_env = std::env::var("COMPUTERNAME").or_else(|_| std::env::var("HOSTNAME")).ok();
    let from_file = || fs::read_to_string("/etc/hostname").ok();
    from_env
        .or_else(from_file)
        .map(|n| n.trim().to_string())
        .filter(|n| !n.is_empty())
        .unwrap_or_else(|| "My computer".into())
}

fn option(args: &[String], name: &str) -> Result<Option<String>, String> {
    match args.iter().position(|a| a == name) {
        None => Ok(None),
        Some(i) => args.get(i + 1).cloned().map(Some).ok_or(format!("{name} needs a value")),
    }
}

fn pair(args: &[String]) -> Result<(), String> {
    let address = option(args, "--server")?.ok_or("pair needs --server <address>")?;
    let server = Server::parse(&address)?;
    let name = option(args, "--name")?.unwrap_or_else(computer_name);
    let stdin = io::stdin();
    if stdin.is_terminal() {
        print!("Pairing code from MIZAN: ");
        io::stdout().flush().map_err(|e| e.to_string())?;
    }
    let mut code = String::new();
    stdin.lock().read_line(&mut code).map_err(|e| e.to_string())?;
    let code = code.trim();
    if code.is_empty() {
        return Err("No code given: make one in MIZAN (Settings, Devices) and type it".into());
    }
    let pairing = client::claim(&server, code, &name)?;
    let saved = Saved {
        server: address.trim_end_matches('/').to_string(),
        device_id: pairing.device_id,
        name,
        bearer: pairing.bearer,
    };
    let path = save(&saved)?;
    println!("Paired \"{}\" with {}. Saved in {}.", saved.name, server.host, path.display());
    println!("Run `mizan-helper run` to let MIZAN use this computer while you watch.");
    Ok(())
}

fn status() -> Result<(), String> {
    let saved = load()?;
    let server = Server::parse(&saved.server)?;
    println!("Computer: {} ({})", saved.name, saved.device_id);
    println!("Server:   {}", saved.server);
    match client::connect(&server, &saved.bearer) {
        Ok(mut socket) => {
            let _ = socket.close(None);
            let _ = socket.flush();
            println!("MIZAN accepts this computer.");
            Ok(())
        }
        Err(Failure::Refused(why)) => Err(why),
        Err(Failure::Lost(why)) => Err(format!("Cannot reach MIZAN now: {why}")),
    }
}

fn disconnect() -> Result<(), String> {
    let path = config_path()?;
    match fs::remove_file(&path) {
        Ok(()) => {
            println!("This computer's credential is gone. MIZAN can no longer use it.");
            println!("Remove it from the list in MIZAN too: Settings, Devices.");
            Ok(())
        }
        Err(e) if e.kind() == io::ErrorKind::NotFound => {
            println!("This computer is not paired.");
            Ok(())
        }
        Err(e) => Err(format!("{}: {e}", path.display())),
    }
}

#[cfg(all(feature = "x11", target_os = "linux"))]
fn clock(unix_seconds: u64) -> String {
    let day = unix_seconds % 86_400;
    format!("{:02}:{:02}:{:02} UTC", day / 3600, day % 3600 / 60, day % 60)
}

/// The log, one line per step, and the overlay.
#[cfg(all(feature = "x11", target_os = "linux"))]
struct Watch<F: Fn(Shown) + Send> {
    overlay: F,
}

#[cfg(all(feature = "x11", target_os = "linux"))]
impl<F: Fn(Shown) + Send> Observer for Watch<F> {
    fn show(&self, shown: Shown) {
        (self.overlay)(shown);
    }
    fn logged(&self, entry: &Entry) {
        let app = if entry.app.is_empty() { String::new() } else { format!(" in {}", entry.app) };
        let detail = if entry.detail.is_empty() { String::new() } else { format!(": {}", entry.detail) };
        println!("{} {}{app}{detail} ({})", clock(entry.unix_seconds), entry.action, entry.outcome);
        let _ = io::stdout().flush();
    }
}

#[cfg(all(feature = "x11", target_os = "linux"))]
fn run(args: &[String]) -> Result<(), String> {
    use std::sync::Arc;
    use std::sync::atomic::AtomicBool;

    use mizan_helper::executor::Executor;
    use mizan_helper::x11::{HOT_KEY, Overlay, X11Desktop};

    let saved = load()?;
    let server = Server::parse(&saved.server)?;
    let settings = Settings { away_screenshots: args.iter().any(|a| a == "--away-screenshots") };
    if std::env::var_os("WAYLAND_DISPLAY").is_some() && std::env::var_os("DISPLAY").is_none() {
        return Err("This is a Wayland session with no X display: see docs/my-computer.md (Wayland)".into());
    }
    let stop = Arc::new(AtomicBool::new(false));
    let desktop = X11Desktop::connect()?;
    let (overlay, warnings) = Overlay::start(stop.clone())?;
    for warning in warnings {
        eprintln!("{warning}");
    }
    let watch = Watch { overlay: move |shown| overlay.show(shown) };
    let mut executor = Executor::new(desktop, stop, settings).with_observer(Box::new(watch));
    println!("Stop at any time: the Stop button at the top right, or {HOT_KEY}.");
    let mut wait = 1;
    loop {
        match client::connect(&server, &saved.bearer) {
            Ok(mut socket) => {
                println!("Connected to {} as \"{}\".", server.host, saved.name);
                wait = 1;
                if let Err(why) = client::serve(&mut socket, &mut executor) {
                    eprintln!("Connection lost: {why}");
                } else {
                    eprintln!("MIZAN closed the connection.");
                }
            }
            Err(Failure::Refused(why)) => return Err(why),
            Err(Failure::Lost(why)) => eprintln!("Cannot reach MIZAN: {why}. Trying again in {wait} s."),
        }
        thread::sleep(Duration::from_secs(wait));
        wait = (wait * 2).min(30);
    }
}

#[cfg(not(all(feature = "x11", target_os = "linux")))]
fn run(_args: &[String]) -> Result<(), String> {
    Err(format!(
        "This build cannot use the screen on {} yet: pairing works, using the computer is Linux (X11) only for now (docs/my-computer.md)",
        std::env::consts::OS
    ))
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let result = match args.first().map(String::as_str) {
        Some("pair") => pair(&args[1..]),
        Some("run") => run(&args[1..]),
        Some("status") => status(),
        Some("disconnect") => disconnect(),
        Some("help" | "--help" | "-h") | None => {
            println!("{USAGE}");
            return ExitCode::SUCCESS;
        }
        Some(other) => Err(format!("Unknown command: {other}\n\n{USAGE}")),
    };
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(why) => {
            eprintln!("{why}");
            ExitCode::from(2)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    #[cfg(all(feature = "x11", target_os = "linux"))]
    fn clock_reads_the_time_of_day() {
        assert_eq!(clock(0), "00:00:00 UTC");
        assert_eq!(clock(86_400 + 3_723), "01:02:03 UTC");
    }

    #[test]
    fn options_need_values() {
        let args: Vec<String> = ["--server", "https://x.example", "--name"].iter().map(|s| s.to_string()).collect();
        assert_eq!(option(&args, "--server").unwrap().as_deref(), Some("https://x.example"));
        assert!(option(&args, "--name").is_err());
        assert_eq!(option(&args, "--other").unwrap(), None);
    }
}
