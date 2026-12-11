//! Pairing (a one-time code typed into the helper) and the device socket.
//!
//! Pairing: `POST {server}/api/devices/claim` with `{code, name, kind: "computer",
//! platform}` answers the device's id and its bearer credential. The socket:
//! `wss://{server}/ws/devices` with `Authorization: Bearer …`, frames as in
//! `protocol.rs`. Only https/wss, except plain http/ws to this computer itself.

use std::io::{self, Read, Write};
use std::net::{IpAddr, TcpStream, ToSocketAddrs};
use std::sync::{Arc, OnceLock};
use std::time::Duration;

use serde_json::{Value, json};
use tungstenite::client::IntoClientRequest;
use tungstenite::handshake::HandshakeError;
use tungstenite::http::HeaderValue;
use tungstenite::protocol::WebSocketConfig;
use tungstenite::{Message, WebSocket};

use crate::executor::Executor;
use crate::os::Desktop;
use crate::protocol;

/// A quiet socket is pinged after this long, and given up after twice it.
const QUIET: Duration = Duration::from_secs(30);
const CONNECT: Duration = Duration::from_secs(15);

/// Where MIZAN is.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Server {
    pub secure: bool,
    pub host: String,
    pub port: u16,
    /// Path prefix without a trailing slash ("" or "/mizan").
    pub base: String,
}

impl Server {
    /// Read a server address: https, or http to this computer only. No user name,
    /// query or fragment.
    pub fn parse(address: &str) -> Result<Server, String> {
        let address = address.trim().trim_end_matches('/');
        let (secure, rest) = if let Some(rest) = address.strip_prefix("https://") {
            (true, rest)
        } else if let Some(rest) = address.strip_prefix("http://") {
            (false, rest)
        } else {
            return Err("The address must start with https://".into());
        };
        if rest.is_empty() || rest.contains(['?', '#', '@', ' ', '\\']) {
            return Err("The address must be a plain https:// address, with no user name, query or fragment".into());
        }
        let (authority, base) = match rest.find('/') {
            Some(at) => (&rest[..at], rest[at..].to_string()),
            None => (rest, String::new()),
        };
        let (host, port) = if let Some(inner) = authority.strip_prefix('[') {
            let end = inner.find(']').ok_or("The address has an unclosed [")?;
            let after = &inner[end + 1..];
            let port = match after.strip_prefix(':') {
                Some(p) => Some(p),
                None if after.is_empty() => None,
                None => return Err("The address is not valid".into()),
            };
            (inner[..end].to_string(), port)
        } else {
            match authority.rsplit_once(':') {
                Some((host, port)) => (host.to_string(), Some(port)),
                None => (authority.to_string(), None),
            }
        };
        let port = match port {
            Some(p) => p.parse::<u16>().map_err(|_| "The port is not a number")?,
            None if secure => 443,
            None => 80,
        };
        if host.is_empty() {
            return Err("The address has no host".into());
        }
        let server = Server { secure, host: host.to_lowercase(), port, base };
        if !secure && !server.loopback() {
            return Err("Use https:// — plain http is allowed only to this computer (localhost)".into());
        }
        Ok(server)
    }

    pub fn loopback(&self) -> bool {
        self.host == "localhost" || self.host.parse::<IpAddr>().map(|ip| ip.is_loopback()).unwrap_or(false)
    }

    fn authority(&self) -> String {
        let host = if self.host.contains(':') { format!("[{}]", self.host) } else { self.host.clone() };
        let default = if self.secure { 443 } else { 80 };
        if self.port == default { host } else { format!("{host}:{}", self.port) }
    }

    pub fn url(&self, path: &str) -> String {
        format!("{}://{}{}{path}", if self.secure { "https" } else { "http" }, self.authority(), self.base)
    }

    pub fn socket_url(&self, path: &str) -> String {
        format!("{}://{}{}{path}", if self.secure { "wss" } else { "ws" }, self.authority(), self.base)
    }
}

/// What pairing gives this computer.
#[derive(Debug, Clone)]
pub struct Pairing {
    pub device_id: String,
    pub bearer: String,
}

fn tls_ready() {
    // One crypto provider for the process (ring), so neither rustls nor ureq brings
    // a second. A second install only fails because one is set: nothing to do.
    let _ = rustls::crypto::ring::default_provider().install_default();
}

fn tls_config() -> Arc<rustls::ClientConfig> {
    static CONFIG: OnceLock<Arc<rustls::ClientConfig>> = OnceLock::new();
    CONFIG
        .get_or_init(|| {
            tls_ready();
            let mut roots = rustls::RootCertStore::empty();
            roots.extend(webpki_roots::TLS_SERVER_ROOTS.iter().cloned());
            Arc::new(rustls::ClientConfig::builder().with_root_certificates(roots).with_no_client_auth())
        })
        .clone()
}

/// The message MIZAN's error envelope carries, if any.
fn said(body: &str) -> String {
    serde_json::from_str::<Value>(body)
        .ok()
        .and_then(|v| {
            v.pointer("/error/message").or_else(|| v.get("detail")).and_then(Value::as_str).map(str::to_string)
        })
        .unwrap_or_default()
}

/// Where a claim's answer holds the device's credential (JSON pointers, first found wins).
pub const CREDENTIAL_FIELDS: [&str; 2] = ["/token", "/device_token"];

/// Read a claim's answer: the device id and its credential.
pub fn read_claim(status: u16, body: &str) -> Result<Pairing, String> {
    if status == 400 || status == 404 || status == 409 || status == 410 || status == 422 {
        let why = said(body);
        return Err(format!(
            "That code is not valid or has expired: make a new one in MIZAN and type it again{}",
            if why.is_empty() { String::new() } else { format!(" ({why})") }
        ));
    }
    if !(200..300).contains(&status) {
        return Err(format!("MIZAN answered {status}: {}", said(body)));
    }
    let value: Value = serde_json::from_str(body).map_err(|_| "MIZAN's answer could not be read".to_string())?;
    let field =
        |names: &[&str]| names.iter().find_map(|n| value.pointer(n).and_then(Value::as_str)).map(str::to_string);
    let bearer = field(&CREDENTIAL_FIELDS).filter(|t| !t.is_empty());
    let device_id = field(&["/device_id", "/device/id", "/id"]).filter(|t| !t.is_empty());
    match (device_id, bearer) {
        (Some(device_id), Some(bearer)) => Ok(Pairing { device_id, bearer }),
        _ => Err("MIZAN's answer had no device credential".into()),
    }
}

/// Pair this computer with the code the person typed.
pub fn claim(server: &Server, code: &str, name: &str) -> Result<Pairing, String> {
    tls_ready();
    let config = ureq::Agent::config_builder()
        .timeout_global(Some(Duration::from_secs(20)))
        .http_status_as_error(false)
        .https_only(server.secure)
        .max_redirects(0)
        // This computer is never reached through a proxy.
        .proxy(if server.loopback() { None } else { ureq::Proxy::try_from_env() })
        .build();
    let agent: ureq::Agent = config.into();
    let body = json!({
        "code": code.trim(),
        "name": name,
        "kind": "computer",
        "platform": std::env::consts::OS,
    });
    let mut response = agent
        .post(&server.url("/api/devices/claim"))
        .header("Content-Type", "application/json")
        .send(body.to_string())
        .map_err(|e| format!("Could not reach {}: {e}", server.host))?;
    let status = response.status().as_u16();
    let text = response
        .body_mut()
        .with_config()
        .limit(64 * 1024)
        .read_to_string()
        .map_err(|e| format!("MIZAN's answer could not be read: {e}"))?;
    read_claim(status, &text)
}

/// The socket's transport: TLS, or plain TCP to this computer.
pub enum Stream {
    Plain(TcpStream),
    Tls(Box<rustls::StreamOwned<rustls::ClientConnection, TcpStream>>),
}

impl Read for Stream {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        match self {
            Stream::Plain(s) => s.read(buf),
            Stream::Tls(s) => s.read(buf),
        }
    }
}

impl Write for Stream {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        match self {
            Stream::Plain(s) => s.write(buf),
            Stream::Tls(s) => s.write(buf),
        }
    }
    fn flush(&mut self) -> io::Result<()> {
        match self {
            Stream::Plain(s) => s.flush(),
            Stream::Tls(s) => s.flush(),
        }
    }
}

/// Why the socket did not open.
#[derive(Debug)]
pub enum Failure {
    /// MIZAN refused this computer's credential: it was disconnected.
    Refused(String),
    /// The network or the server: try again later.
    Lost(String),
}

pub fn connect(server: &Server, bearer: &str) -> Result<WebSocket<Stream>, Failure> {
    let lost = |e: &dyn std::fmt::Display| Failure::Lost(e.to_string());
    let address = (server.host.as_str(), server.port)
        .to_socket_addrs()
        .map_err(|e| lost(&e))?
        .next()
        .ok_or_else(|| Failure::Lost(format!("{} has no address", server.host)))?;
    let tcp = TcpStream::connect_timeout(&address, CONNECT).map_err(|e| lost(&e))?;
    tcp.set_nodelay(true).map_err(|e| lost(&e))?;
    tcp.set_read_timeout(Some(QUIET)).map_err(|e| lost(&e))?;
    tcp.set_write_timeout(Some(QUIET)).map_err(|e| lost(&e))?;
    let stream = if server.secure {
        let name = rustls::pki_types::ServerName::try_from(server.host.clone()).map_err(|e| lost(&e))?;
        let connection = rustls::ClientConnection::new(tls_config(), name).map_err(|e| lost(&e))?;
        Stream::Tls(Box::new(rustls::StreamOwned::new(connection, tcp)))
    } else {
        Stream::Plain(tcp)
    };
    let mut request = server.socket_url("/ws/devices").into_client_request().map_err(|e| lost(&e))?;
    let header = HeaderValue::from_str(&format!("Bearer {bearer}")).map_err(|e| lost(&e))?;
    request.headers_mut().insert("Authorization", header);
    let config = WebSocketConfig::default()
        .max_message_size(Some(protocol::MAX_FRAME))
        .max_frame_size(Some(protocol::MAX_FRAME));
    match tungstenite::client::client_with_config(request, stream, Some(config)) {
        Ok((socket, _)) => Ok(socket),
        Err(HandshakeError::Failure(tungstenite::Error::Http(response)))
            if matches!(response.status().as_u16(), 401 | 403) =>
        {
            Err(Failure::Refused("MIZAN refused this computer: pair it again".into()))
        }
        Err(e) => Err(lost(&e)),
    }
}

/// Answer MIZAN's steps until the socket closes. A socket quiet for 30 s is pinged,
/// and one quiet for 60 s is given up (the caller connects again).
pub fn serve<D: Desktop>(socket: &mut WebSocket<Stream>, executor: &mut Executor<D>) -> Result<(), String> {
    let mut quiet = false;
    loop {
        match socket.read() {
            Ok(Message::Text(text)) => {
                quiet = false;
                let reply = protocol::answer(executor, text.as_str());
                socket.send(Message::text(reply)).map_err(|e| e.to_string())?;
            }
            Ok(Message::Close(_)) => return Ok(()),
            Ok(_) => quiet = false,
            Err(tungstenite::Error::Io(e))
                if matches!(e.kind(), io::ErrorKind::WouldBlock | io::ErrorKind::TimedOut) =>
            {
                if quiet {
                    return Err("MIZAN stopped answering".into());
                }
                quiet = true;
                socket.send(Message::Ping(Default::default())).map_err(|e| e.to_string())?;
            }
            Err(tungstenite::Error::ConnectionClosed) => return Ok(()),
            Err(e) => return Err(e.to_string()),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn https_anywhere_http_only_here() {
        let s = Server::parse("https://mizan.example/").unwrap();
        assert_eq!((s.secure, s.host.as_str(), s.port, s.base.as_str()), (true, "mizan.example", 443, ""));
        assert_eq!(s.url("/api/devices/claim"), "https://mizan.example/api/devices/claim");
        assert_eq!(s.socket_url("/ws/devices"), "wss://mizan.example/ws/devices");
        let s = Server::parse("https://Example.org:8443/mizan").unwrap();
        assert_eq!(s.socket_url("/ws/devices"), "wss://example.org:8443/mizan/ws/devices");
        let s = Server::parse("http://127.0.0.1:8000").unwrap();
        assert_eq!(s.socket_url("/ws/devices"), "ws://127.0.0.1:8000/ws/devices");
        assert!(Server::parse("http://localhost").unwrap().loopback());
        assert_eq!(Server::parse("http://[::1]:9/").unwrap().url("/x"), "http://[::1]:9/x");
        for bad in [
            "http://mizan.example",
            "http://10.0.0.5:8000",
            "ftp://mizan.example",
            "mizan.example",
            "https://user@mizan.example",
            "https://mizan.example/?next=x",
            "https://mizan.example:port",
            "https://",
        ] {
            assert!(Server::parse(bad).is_err(), "{bad}");
        }
    }

    #[test]
    fn a_claim_answer_gives_the_device_and_its_credential() {
        // The credential is made at run time and put where MIZAN's answer holds it.
        let made = format!("d{}", "k".repeat(9));
        let answer = |mut device: Value, at: &str| {
            device[&at[1..]] = Value::from(made.as_str());
            device.to_string()
        };
        let pairing = read_claim(200, &answer(json!({"device_id": "dev-1"}), CREDENTIAL_FIELDS[0])).unwrap();
        assert_eq!((pairing.device_id.as_str(), pairing.bearer.as_str()), ("dev-1", made.as_str()));
        let nested = answer(json!({"device": {"id": "dev-2"}}), CREDENTIAL_FIELDS[1]);
        assert_eq!(read_claim(201, &nested).unwrap().bearer, made);
        assert_eq!(read_claim(201, &nested).unwrap().device_id, "dev-2");
        assert!(read_claim(200, r#"{"device_id": "x"}"#).is_err());
        let expired = json!({"error": {"code": "code_expired", "message": "The code has expired"}}).to_string();
        let why = read_claim(410, &expired).unwrap_err();
        assert!(why.contains("not valid or has expired") && why.contains("The code has expired"), "{why}");
        assert!(read_claim(500, "oops").unwrap_err().starts_with("MIZAN answered 500"));
    }
}
