//! The helper end to end on a real X server: pair against a fake MIZAN, then answer its
//! steps on a small test window (screenshot, click, type), refuse a step for another
//! app and an away screenshot, and Stop by the hot key and the button.
//!
//! Needs an X display with XTEST and SHAPE:
//!   xvfb-run -a -s "-screen 0 1280x800x24" cargo test --test xvfb_e2e -- --ignored
#![cfg(all(feature = "x11", feature = "net", target_os = "linux"))]

use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::process::{Child, Command, Stdio};
use std::sync::mpsc::{self, Receiver};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use serde_json::{Value, json};
use tungstenite::handshake::server::{ErrorResponse, Request, Response};
use tungstenite::{Message, WebSocket};
use x11rb::connection::Connection;
use x11rb::protocol::Event;
use x11rb::protocol::xproto::{
    AtomEnum, ConnectionExt as _, CreateWindowAux, EventMask, InputFocus, PropMode, Window, WindowClass,
};
use x11rb::protocol::xtest::ConnectionExt as _;
use x11rb::rust_connection::RustConnection;
use x11rb::wrapper::ConnectionExt as _;

use mizan_helper::client::CREDENTIAL_FIELDS;
use mizan_helper::x11::{Keymap, button_rect};

const GREEN: u32 = 0x2e8b57;
const WINDOW: (i16, i16, u16, u16) = (100, 100, 400, 300);
const BUTTON: (i16, i16, u16, u16) = (50, 50, 120, 40);

/// A value no one wrote down: made from the clock and this process.
fn fresh(prefix: &str) -> String {
    let nanos = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_nanos()).unwrap_or(0);
    format!("{prefix}{:x}{:x}", nanos, std::process::id())
}

struct Fake {
    port: u16,
    sockets: Receiver<WebSocket<TcpStream>>,
    claims: Arc<Mutex<Vec<Value>>>,
}

fn read_http(stream: &mut TcpStream) -> (String, String) {
    let mut reader = BufReader::new(stream.try_clone().unwrap());
    let mut head = String::new();
    loop {
        let mut line = String::new();
        if reader.read_line(&mut line).unwrap() == 0 || line == "\r\n" {
            break;
        }
        head.push_str(&line);
    }
    let length = head
        .lines()
        .find_map(|l| {
            l.to_ascii_lowercase().strip_prefix("content-length:").map(|v| v.trim().parse::<usize>().unwrap())
        })
        .expect("the claim has a length");
    let mut body = vec![0; length];
    reader.read_exact(&mut body).unwrap();
    (head, String::from_utf8(body).unwrap())
}

/// MIZAN's two doors for a device: the claim and the socket.
fn fake_mizan(code: String, key: String) -> Fake {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let port = listener.local_addr().unwrap().port();
    let (tx, sockets) = mpsc::channel();
    let claims = Arc::new(Mutex::new(Vec::new()));
    let seen = claims.clone();
    thread::spawn(move || {
        for stream in listener.incoming() {
            let Ok(mut stream) = stream else { continue };
            stream.set_read_timeout(Some(Duration::from_secs(30))).unwrap();
            let mut first = [0u8; 8];
            if stream.peek(&mut first).unwrap_or(0) < 4 {
                continue;
            }
            if first.starts_with(b"POST") {
                let (head, body) = read_http(&mut stream);
                assert!(head.starts_with("POST /api/devices/claim "), "{head}");
                let claim: Value = serde_json::from_str(&body).unwrap();
                let good = claim["code"] == code.as_str();
                seen.lock().unwrap().push(claim);
                let (status, answer) = if good {
                    {
                        // The credential goes where MIZAN's answer holds it.
                        let mut answer = json!({"device_id": "dev-e2e"});
                        answer[&CREDENTIAL_FIELDS[0][1..]] = Value::from(key.as_str());
                        ("200 OK", answer.to_string())
                    }
                } else {
                    ("410 Gone", json!({"detail": "code used"}).to_string())
                };
                let reply = format!(
                    "HTTP/1.1 {status}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{answer}",
                    answer.len()
                );
                stream.write_all(reply.as_bytes()).unwrap();
                continue;
            }
            let wanted = format!("Bearer {key}");
            let check = |request: &Request, response: Response| -> Result<Response, ErrorResponse> {
                let given = request.headers().get("authorization").and_then(|v| v.to_str().ok());
                if request.uri().path() == "/ws/devices"
                    && given == Some(wanted.as_str())
                    && !request.uri().to_string().contains(&key)
                {
                    Ok(response)
                } else {
                    let mut refused = ErrorResponse::new(None);
                    *refused.status_mut() = tungstenite::http::StatusCode::UNAUTHORIZED;
                    Err(refused)
                }
            };
            if let Ok(socket) = tungstenite::accept_hdr(stream, check) {
                if tx.send(socket).is_err() {
                    return;
                }
            }
        }
    });
    Fake { port, sockets, claims }
}

struct TestWindow {
    conn: RustConnection,
    window: Window,
    button: Window,
    keymap: Keymap,
}

fn test_window() -> TestWindow {
    let (conn, screen) = x11rb::connect(None).expect("run under xvfb-run");
    let root = conn.setup().roots[screen].root;
    let white = conn.setup().roots[screen].white_pixel;
    let window = conn.generate_id().unwrap();
    let (x, y, w, h) = WINDOW;
    let events = EventMask::KEY_PRESS | EventMask::BUTTON_PRESS;
    conn.create_window(
        x11rb::COPY_DEPTH_FROM_PARENT,
        window,
        root,
        x,
        y,
        w,
        h,
        0,
        WindowClass::INPUT_OUTPUT,
        0,
        &CreateWindowAux::new().background_pixel(white).event_mask(events),
    )
    .unwrap();
    conn.change_property8(PropMode::REPLACE, window, AtomEnum::WM_CLASS, AtomEnum::STRING, b"mizan-test\0MizanTest\0")
        .unwrap();
    let button = conn.generate_id().unwrap();
    let (bx, by, bw, bh) = BUTTON;
    let aux = CreateWindowAux::new().background_pixel(GREEN).event_mask(EventMask::BUTTON_PRESS);
    conn.create_window(
        x11rb::COPY_DEPTH_FROM_PARENT,
        button,
        window,
        bx,
        by,
        bw,
        bh,
        0,
        WindowClass::INPUT_OUTPUT,
        0,
        &aux,
    )
    .unwrap();
    conn.map_window(button).unwrap();
    conn.map_window(window).unwrap();
    conn.sync().unwrap();
    conn.set_input_focus(InputFocus::PARENT, window, x11rb::CURRENT_TIME).unwrap();
    conn.sync().unwrap();
    let keymap = Keymap::load(&conn).unwrap();
    TestWindow { conn, window, button, keymap }
}

impl TestWindow {
    /// What reached the window since the last look: clicks (window, x, y) and text.
    fn events(&self) -> (Vec<(Window, i16, i16)>, String) {
        let mut clicks = Vec::new();
        let mut text = String::new();
        let deadline = Instant::now() + Duration::from_millis(400);
        while Instant::now() < deadline {
            while let Some(event) = self.conn.poll_for_event().unwrap() {
                match event {
                    Event::ButtonPress(e) => clicks.push((e.event, e.event_x, e.event_y)),
                    Event::KeyPress(e) => {
                        let shifted = u16::from(e.state) & 1 != 0;
                        let sym = self.keymap.sym(e.detail, shifted);
                        if (0x20..0x7f).contains(&sym) {
                            text.push(char::from_u32(sym).unwrap());
                        }
                    }
                    _ => {}
                }
            }
            thread::sleep(Duration::from_millis(20));
        }
        (clicks, text)
    }

    fn keycode(&self, sym: u32) -> u8 {
        self.keymap.find(sym).unwrap().0
    }

    /// The person: keys and clicks from outside the helper.
    fn press(&self, syms: &[u32]) {
        for sym in syms {
            self.conn.xtest_fake_input(2, self.keycode(*sym), 0, x11rb::NONE, 0, 0, 0).unwrap();
        }
        for sym in syms.iter().rev() {
            self.conn.xtest_fake_input(3, self.keycode(*sym), 0, x11rb::NONE, 0, 0, 0).unwrap();
        }
        self.conn.sync().unwrap();
    }

    fn click(&self, x: i16, y: i16) {
        let root = self.conn.setup().roots[0].root;
        self.conn.xtest_fake_input(6, 0, 0, root, x, y, 0).unwrap();
        self.conn.xtest_fake_input(4, 1, 0, x11rb::NONE, 0, 0, 0).unwrap();
        self.conn.xtest_fake_input(5, 1, 0, x11rb::NONE, 0, 0, 0).unwrap();
        self.conn.sync().unwrap();
    }
}

struct Helper(Child);

impl Drop for Helper {
    fn drop(&mut self) {
        let _ = self.0.kill(); // this test's own child, by its handle
        let _ = self.0.wait();
    }
}

fn helper(config: &std::path::Path, args: &[&str]) -> Command {
    let mut command = Command::new(env!("CARGO_BIN_EXE_mizan-helper"));
    command.args(args).env("MIZAN_HELPER_CONFIG", config).env_remove("WAYLAND_DISPLAY");
    command
}

fn step(socket: &mut WebSocket<TcpStream>, id: &str, step: Value) -> Value {
    socket.send(Message::text(json!({"id": id, "step": step}).to_string())).unwrap();
    loop {
        match socket.read().unwrap() {
            Message::Text(text) => {
                let answer: Value = serde_json::from_str(text.as_str()).unwrap();
                assert_eq!(answer["id"], id);
                return answer;
            }
            Message::Ping(_) | Message::Pong(_) => continue,
            other => panic!("unexpected frame: {other:?}"),
        }
    }
}

fn wait_for(log: &Arc<Mutex<String>>, needle: &str) {
    let deadline = Instant::now() + Duration::from_secs(10);
    while Instant::now() < deadline {
        if log.lock().unwrap().contains(needle) {
            return;
        }
        thread::sleep(Duration::from_millis(50));
    }
    panic!("the helper never said {needle:?}; it said:\n{}", log.lock().unwrap());
}

#[test]
#[ignore = "needs an X display: run under xvfb-run with --ignored"]
fn pair_click_type_screenshot_and_stop() {
    let code = fresh("c");
    let credential = fresh("d");
    let fake = fake_mizan(code.clone(), credential.clone());
    let place = std::env::temp_dir().join(fresh("mizan-helper-e2e-"));
    std::fs::create_dir_all(&place).unwrap();
    let config = place.join("config.json");
    let server = format!("http://127.0.0.1:{}", fake.port);

    // Pair: the code on stdin; the credential saved for this user only.
    let mut pairing = helper(&config, &["pair", "--server", &server, "--name", "e2e"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    writeln!(pairing.stdin.take().unwrap(), "{code}").unwrap();
    let out = pairing.wait_with_output().unwrap();
    assert!(out.status.success(), "{}", String::from_utf8_lossy(&out.stderr));
    let claim = fake.claims.lock().unwrap()[0].clone();
    assert_eq!(
        (claim["name"].as_str(), claim["kind"].as_str(), claim["platform"].as_str()),
        (Some("e2e"), Some("computer"), Some("linux"))
    );
    {
        use std::os::unix::fs::PermissionsExt;
        let mode = std::fs::metadata(&config).unwrap().permissions().mode() & 0o777;
        assert_eq!(mode, 0o600);
    }

    // A code MIZAN does not know is refused with a plain sentence.
    let mut again = helper(&place.join("other.json"), &["pair", "--server", &server])
        .stdin(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    writeln!(again.stdin.take().unwrap(), "{}", fresh("x")).unwrap();
    let out = again.wait_with_output().unwrap();
    assert_eq!(out.status.code(), Some(2));
    assert!(String::from_utf8_lossy(&out.stderr).contains("not valid or has expired"));

    // Status: MIZAN accepts the credential (sent in a header, never the address).
    let out = helper(&config, &["status"]).output().unwrap();
    assert!(
        String::from_utf8_lossy(&out.stdout).contains("MIZAN accepts this computer"),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    drop(fake.sockets.recv_timeout(Duration::from_secs(10)).unwrap());

    let window = test_window();
    let log = Arc::new(Mutex::new(String::new()));
    let mut child = helper(&config, &["run"]).stdout(Stdio::piped()).stderr(Stdio::inherit()).spawn().unwrap();
    let stdout = child.stdout.take().unwrap();
    let _helper = Helper(child);
    let written = log.clone();
    thread::spawn(move || {
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            written.lock().unwrap().push_str(&(line + "\n"));
        }
    });
    let mut socket = fake.sockets.recv_timeout(Duration::from_secs(20)).expect("the helper connects");
    wait_for(&log, "Connected to 127.0.0.1");

    // Screenshot: the whole screen, the test window's button in it.
    let shot = step(&mut socket, "1", json!({"action": "screenshot", "unattended": false}));
    assert_eq!(shot["ok"], true, "{shot}");
    assert_eq!(shot["result"]["screen"], json!({"width": 1280, "height": 800}));
    use base64::Engine;
    let png = base64::engine::general_purpose::STANDARD.decode(shot["result"]["image"].as_str().unwrap()).unwrap();
    let decoder = png::Decoder::new(std::io::Cursor::new(png));
    let mut reader = decoder.read_info().unwrap();
    let mut pixels = vec![0; reader.output_buffer_size().unwrap()];
    let info = reader.next_frame(&mut pixels).unwrap();
    assert_eq!((info.width, info.height), (1280, 800));
    let (cx, cy) = (WINDOW.0 + BUTTON.0 + 10, WINDOW.1 + BUTTON.1 + 10);
    let at = (cy as usize * 1280 + cx as usize) * 3;
    assert_eq!(&pixels[at..at + 3], &[0x2e, 0x8b, 0x57], "the button is green in the screenshot");

    // Inspect: the app at the button is the test window's.
    let click_at = [WINDOW.0 + BUTTON.0 + 60, WINDOW.1 + BUTTON.1 + 20];
    let seen = step(&mut socket, "2", json!({"action": "inspect", "of": "point", "coordinate": click_at}));
    assert_eq!(seen["result"]["app"]["id"], "MizanTest", "{seen}");

    // Click the button, as MIZAN checked it.
    let done = step(
        &mut socket,
        "3",
        json!({"action": "left_click", "coordinate": click_at, "expect": {"app_id": "MizanTest"}}),
    );
    assert_eq!(done["ok"], true, "{done}");
    let (clicks, _) = window.events();
    assert!(clicks.contains(&(window.button, 60, 20)), "the button was clicked: {clicks:?}");

    // A step checked against another app is refused, and nothing happens.
    let refused = step(
        &mut socket,
        "4",
        json!({"action": "left_click", "coordinate": click_at, "expect": {"app_id": "Firefox"}}),
    );
    assert_eq!(refused["ok"], false);
    assert!(refused["error"].as_str().unwrap().starts_with("the app changed"), "{refused}");
    assert!(window.events().0.is_empty());

    // Type into the focused window.
    let typed =
        step(&mut socket, "5", json!({"action": "type", "text": "Hello, MIZAN!", "expect": {"app_id": "MizanTest"}}));
    assert_eq!(typed["ok"], true, "{typed}");
    assert_eq!(window.events().1, "Hello, MIZAN!");
    wait_for(&log, "type in MizanTest: Hello, MIZAN! (done)");

    // A screenshot for a run no one is watching needs the person's leave.
    let away = step(&mut socket, "6", json!({"action": "screenshot"}));
    assert_eq!(away["ok"], false);
    assert!(away["error"].as_str().unwrap().contains("while you are away"), "{away}");

    // Stop by the hot key: every step refused.
    window.press(&[0xffe3, 0xffe9, 0xffe1, 's' as u32]);
    thread::sleep(Duration::from_millis(300));
    let stopped = step(&mut socket, "7", json!({"action": "left_click", "coordinate": click_at}));
    assert_eq!(stopped["ok"], false);
    assert!(stopped["error"].as_str().unwrap().starts_with("stopped"), "{stopped}");
    assert!(window.events().0.is_empty(), "nothing was clicked after Stop");

    // The person resumes with the Stop button, then stops again with it.
    let (bx, by, bw, bh) = button_rect(1280);
    let (sx, sy) = (bx + bw as i16 / 2, by + bh as i16 / 2);
    window.click(sx, sy);
    thread::sleep(Duration::from_millis(300));
    let resumed = step(&mut socket, "8", json!({"action": "cursor_position"}));
    assert_eq!(resumed["ok"], true, "{resumed}");
    window.click(sx, sy);
    thread::sleep(Duration::from_millis(300));
    let again = step(&mut socket, "9", json!({"action": "key", "text": "Return"}));
    assert!(again["error"].as_str().unwrap_or("").starts_with("stopped"), "{again}");
    let _ = window.events();
    let _ = window.window;

    // A credential MIZAN no longer accepts: the helper says to pair again.
    std::fs::write(
        &config,
        json!({"server": server, "device_id": "dev-e2e", "name": "e2e", "bearer": fresh("e")}).to_string(),
    )
    .unwrap();
    let out = helper(&config, &["status"]).output().unwrap();
    assert_eq!(out.status.code(), Some(2));
    assert!(String::from_utf8_lossy(&out.stderr).contains("pair it again"));
    let _ = std::fs::remove_dir_all(&place);
}
