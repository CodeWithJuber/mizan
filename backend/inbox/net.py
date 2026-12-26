"""Connections to a person's mail servers: TLS always, to one vetted address, bounded.

- The server name is resolved once (``vet``); every address it gives must be public
  (net_guard's rule, plus NAT64 and IPv4-compatible forms of internal IPv4), and the
  connection goes to that vetted address with the name kept for SNI and certificate
  checks. Nothing looks the name up again, so a DNS rebind cannot move it inside.
- TLS only: IMAP on 993 and SMTP on 465 (implicit TLS) or 587 (STARTTLS, required
  before anything else is sent). Certificates are verified against the name.
- One ``Deadline`` per operation covers resolving, connecting, the handshake, login
  and every read and write; a watchdog shuts the sockets when it passes.
- Every read is bounded before it is buffered (``Wire``): a line, an IMAP literal
  (checked against its declared size before a byte of it is read), an SMTP reply and
  the whole session.
- ``call`` turns whatever happened into one typed ``InboxError``; never a server's
  words, never a password.
"""

from __future__ import annotations

import contextlib
import imaplib
import ipaddress
import re
import smtplib
import socket
import ssl
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, TypeVar

from connectors.net_guard import dev_mode, public_address
from gateway.mail import MAX_MESSAGE_BYTES

from .errors import InboxError

IMAP_PORTS = frozenset({993})
SMTP_PORTS = frozenset({465, 587})

IMAP_LINE = 256 * 1024
IMAP_LITERAL = MAX_MESSAGE_BYTES + 64 * 1024
IMAP_SESSION = 80 * 1024 * 1024  # 50 messages of at most 1 MB, and their envelopes
SMTP_LINE = 8 * 1024
SMTP_REPLY = 64 * 1024
SMTP_SESSION = 1024 * 1024

# The name MIZAN gives in EHLO: an address literal (RFC 5321 4.1.3), so no lookup of
# this machine's own name is ever made.
EHLO_NAME = "[127.0.0.1]"

_LABEL = re.compile(r"(?!-)[a-z0-9-]{1,63}(?<!-)")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")

T = TypeVar("T")


class Expired(TimeoutError):
    """The operation's deadline passed."""


class TooLarge(Exception):
    """A server sent (or declared) more than MIZAN reads. Not an ``OSError``, so the
    mail libraries pass it up unchanged."""


# ── the parts tests replace ─────────────────────────────────────────────────


def resolve(host: str, port: int) -> list[tuple]:
    return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)


def dial(address: str, port: int, timeout: float) -> socket.socket:
    """A TCP connection to an address (never a name: nothing is looked up)."""
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)
        sock.connect((address, port))
    except BaseException:
        sock.close()
        raise
    return sock


def tls_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


# ── the deadline ─────────────────────────────────────────────────────────────


class Deadline:
    """One time limit for a whole operation. ``remaining()`` bounds each blocking
    call; the watchdog shuts every watched socket when the time is up, for any call
    that would not otherwise wake."""

    def __init__(self, seconds: float):
        self.ends = time.monotonic() + seconds
        self._lock = threading.Lock()
        self._sockets: list[socket.socket] = []
        self._fired = False
        self._timer = threading.Timer(max(0.0, seconds), self._fire)
        self._timer.daemon = True
        self._timer.start()

    @property
    def expired(self) -> bool:
        return self._fired or time.monotonic() >= self.ends

    def remaining(self) -> float:
        left = self.ends - time.monotonic()
        if left <= 0 or self._fired:
            raise Expired("the operation's time is up")
        return left

    def watch(self, sock: socket.socket) -> None:
        with self._lock:
            fired = self._fired
            if not fired:
                self._sockets.append(sock)
        if fired:
            _shut(sock)

    def _fire(self) -> None:
        with self._lock:
            self._fired = True
            sockets, self._sockets = self._sockets, []
        for sock in sockets:
            _shut(sock)

    def close(self) -> None:
        self._timer.cancel()
        with self._lock:
            self._sockets = []

    def __enter__(self) -> Deadline:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def _shut(sock: socket.socket) -> None:
    # The plain socket's shutdown, also for a TLS socket: SSLSocket.shutdown would
    # drop its TLS object under a read running in another thread.
    with contextlib.suppress(OSError, ValueError):
        socket.socket.shutdown(sock, socket.SHUT_RDWR)


# ── which hosts may be reached ─────────────────────────────────────────────────


@dataclass(frozen=True)
class Target:
    host: str  # the name, for SNI and the certificate check
    port: int
    address: str  # the one address connected to


def hostname(host: str) -> str:
    """The host as an IP literal or an ASCII DNS name with at least two labels."""
    text = (host or "").strip().lower()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    if not text or len(text) > 253:
        raise InboxError("invalid_host")
    with contextlib.suppress(ValueError):
        return str(ipaddress.ip_address(text))
    try:
        name = text.rstrip(".").encode("idna").decode("ascii")
    except UnicodeError:
        raise InboxError("invalid_host") from None
    labels = name.split(".")
    if len(labels) < 2 or not all(_LABEL.fullmatch(label) for label in labels):
        raise InboxError("invalid_host")
    if labels[-1].isdigit():
        raise InboxError("invalid_host")
    return name


def allowed(address: str) -> bool:
    """A public address, or loopback with MIZAN_DEV. NAT64 and IPv4-compatible forms
    of an internal IPv4 address count as internal."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        mapped = ip.ipv4_mapped
        if ip in _NAT64:
            mapped = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        elif int(ip) >> 32 == 0:  # ::a.b.c.d, deprecated IPv4-compatible
            mapped = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if dev_mode() and (ip.is_loopback or (mapped is not None and mapped.is_loopback)):
            return True
        if mapped is not None and not public_address(str(mapped)):
            return False
    elif dev_mode() and ip.is_loopback:
        return True
    return bool(public_address(str(ip)))


def _lookup(host: str, port: int, deadline: Deadline | None) -> list[str]:
    """The name's addresses, waited for no longer than the deadline (getaddrinfo has
    no timeout of its own, so it runs on a thread that is left behind if it hangs)."""
    found: dict[str, Any] = {}
    done = threading.Event()

    def run() -> None:
        try:
            found["infos"] = resolve(host, port)
        except Exception as exc:  # noqa: BLE001 - reported below as one typed error
            found["error"] = exc
        finally:
            done.set()

    threading.Thread(target=run, name="inbox-dns", daemon=True).start()
    if not done.wait(deadline.remaining() if deadline else 20.0):
        raise Expired("the name did not resolve in time")
    if "error" in found:
        raise InboxError("unreachable")
    addresses: list[str] = []
    for info in found.get("infos") or []:
        with contextlib.suppress(IndexError, TypeError):
            address = str(info[4][0])
            if address not in addresses:
                addresses.append(address)
    return addresses


def vet(host: str, port: int, ports: frozenset[int], deadline: Deadline | None = None) -> Target:
    """Check the port, read the name, resolve it once and refuse any internal address."""
    if port not in ports:
        raise InboxError("tls_required")
    name = hostname(host)
    try:
        addresses = [str(ipaddress.ip_address(name))]
    except ValueError:
        addresses = _lookup(name, port, deadline)
    if not addresses:
        raise InboxError("unreachable")
    if not all(allowed(address) for address in addresses):
        raise InboxError("host_refused")
    return Target(host=name, port=port, address=addresses[0])


# ── bounded reading and writing ──────────────────────────────────────────────


class Wire:
    """A socket read through limits checked before anything is buffered, and written
    with each wait bounded by the deadline."""

    def __init__(
        self,
        sock: socket.socket,
        deadline: Deadline,
        *,
        line_cap: int,
        session_cap: int,
        literal_cap: int = 0,
    ):
        self.sock = sock
        self.deadline = deadline
        self.line_cap = line_cap
        self.literal_cap = literal_cap
        self.session_cap = session_cap
        self.buffer = bytearray()
        self.received = 0
        self.eof = False

    def _fill(self) -> bool:
        if self.eof:
            return False
        self.sock.settimeout(self.deadline.remaining())
        chunk = self.sock.recv(65536)
        if not chunk:
            self.eof = True
            return False
        self.received += len(chunk)
        if self.received > self.session_cap:
            raise TooLarge("the session sent more than its limit")
        self.buffer += chunk
        return True

    def readline(self, limit: int = -1) -> bytes:
        while True:
            end = self.buffer.find(b"\n")
            if end >= 0:
                if end + 1 > self.line_cap:
                    raise TooLarge("a line longer than its limit")
                line = bytes(self.buffer[: end + 1])
                del self.buffer[: end + 1]
                return line
            if len(self.buffer) > self.line_cap:
                raise TooLarge("a line longer than its limit")
            if not self._fill():
                line = bytes(self.buffer)
                self.buffer.clear()
                return line

    def read(self, size: int) -> bytes:
        if size > self.literal_cap:
            raise TooLarge("a literal larger than its limit")
        while len(self.buffer) < size and self._fill():
            pass
        data = bytes(self.buffer[:size])
        del self.buffer[:size]
        return data

    def send(self, data: bytes) -> None:
        view = memoryview(data)
        while view:
            self.sock.settimeout(self.deadline.remaining())
            sent = self.sock.send(view)
            view = view[sent:]

    def close(self) -> None:
        """Nothing to free: the socket is closed by its owner."""


def connect_tls(
    target: Target, deadline: Deadline, sock: socket.socket | None = None
) -> ssl.SSLSocket:
    """TLS to the vetted address (or over ``sock``, for STARTTLS), verified against
    the name, the handshake bounded by the deadline."""
    raw = sock or dial(target.address, target.port, deadline.remaining())
    deadline.watch(raw)
    secured: ssl.SSLSocket | None = None
    try:
        secured = tls_context().wrap_socket(
            raw, server_hostname=target.host, do_handshake_on_connect=False
        )
        deadline.watch(secured)
        secured.settimeout(deadline.remaining())
        secured.do_handshake()
    except BaseException:
        (secured or raw).close()
        raise
    return secured


def _plain(text: str) -> bool:
    """Printable ASCII with no line breaks: what LOGIN and AUTH can carry safely."""
    return all(" " <= ch <= "~" for ch in text)


# ── IMAP and SMTP over the vetted address ───────────────────────────────────


class PinnedIMAP(imaplib.IMAP4_SSL):
    def __init__(self, target: Target, deadline: Deadline):
        self._target = target
        self._deadline = deadline
        self._wire: Wire | None = None
        super().__init__(target.host, target.port, timeout=deadline.remaining())

    def open(self, host: str = "", port: int | None = 993, timeout: float | None = None) -> None:
        self.host, self.port = host, self._target.port
        self.sock = connect_tls(self._target, self._deadline)
        self._wire = Wire(
            self.sock,
            self._deadline,
            line_cap=IMAP_LINE,
            literal_cap=IMAP_LITERAL,
            session_cap=IMAP_SESSION,
        )

    def shutdown(self) -> None:
        """imaplib's own closes a file object it opened, whose name depends on the Python
        version (``file``, ``_file`` from 3.14); this connection reads through ``Wire``."""
        with contextlib.suppress(OSError):  # the server hung up first
            self.sock.shutdown(socket.SHUT_RDWR)
        self.sock.close()

    def read(self, size: int) -> bytes:
        assert self._wire is not None
        return self._wire.read(size)

    def readline(self) -> bytes:
        assert self._wire is not None
        return self._wire.readline()

    def send(self, data: Any) -> None:
        assert self._wire is not None
        self._wire.send(bytes(data))

    def login(self, user: str, password: str) -> tuple[Literal["OK"], list[bytes]]:
        if not (_plain(user) and _plain(password)):
            raise InboxError("invalid_request")
        try:
            return super().login(user, password)
        except imaplib.IMAP4.abort:
            raise
        except imaplib.IMAP4.error:
            raise InboxError("auth_failed") from None
        finally:
            # imaplib keeps its last ten lines, the LOGIN line with the password among them.
            log = getattr(self, "_cmd_log", None)
            if isinstance(log, dict):
                log.clear()


class PinnedSMTP(smtplib.SMTP):
    """SMTP submission to the vetted address: implicit TLS on 465, or STARTTLS on 587
    before anything else is sent (a server that does not offer it is refused)."""

    def __init__(self, target: Target, deadline: Deadline):
        super().__init__(local_hostname=EHLO_NAME, timeout=deadline.remaining())
        self._target = target
        self._deadline = deadline
        self._wire: Wire | None = None
        self.last_code = 0
        self.handed_over = False  # the message itself was (perhaps partly) sent

    def _attach(self, sock: socket.socket) -> None:
        self.sock = sock
        self._wire = Wire(sock, self._deadline, line_cap=SMTP_LINE, session_cap=SMTP_SESSION)
        self.file = self._wire  # type: ignore[assignment]

    def open(self) -> None:
        target = self._target
        self._host = target.host
        if target.port == 465:
            self._attach(connect_tls(target, self._deadline))
        else:
            raw = dial(target.address, target.port, self._deadline.remaining())
            self._deadline.watch(raw)
            self._attach(raw)
        code, _ = self.getreply()
        if code != 220:
            raise smtplib.SMTPConnectError(code, b"")
        if target.port != 465:
            self.ehlo()
            if not self.has_extn("starttls"):
                raise InboxError("tls_failed")
            code, _ = self.docmd("STARTTLS")
            assert self._wire is not None
            # Anything the server sent after its 220 arrived in plain text: reading it
            # as a TLS-protected answer would let a man in the middle inject replies.
            if code != 220 or self._wire.buffer:
                raise InboxError("tls_failed")
            self._attach(connect_tls(target, self._deadline, sock=self.sock))
            self.helo_resp = self.ehlo_resp = None
            self.esmtp_features = {}
            self.does_esmtp = False
        self.ehlo()

    def getreply(self) -> tuple[int, bytes]:
        if self._wire is None:
            raise smtplib.SMTPServerDisconnected("not connected")
        lines: list[bytes] = []
        total = 0
        code = -1
        while True:
            try:
                line = self._wire.readline()
            except OSError as exc:
                self.close()
                raise smtplib.SMTPServerDisconnected("connection closed") from exc
            if not line:
                self.close()
                raise smtplib.SMTPServerDisconnected("connection closed")
            total += len(line)
            if total > SMTP_REPLY:
                raise TooLarge("a reply longer than its limit")
            lines.append(line[4:].strip(b" \t\r\n"))
            try:
                code = int(line[:3])
            except ValueError:
                code = -1
                break
            if line[3:4] != b"-":
                break
        self.last_code = code
        return code, b"\n".join(lines)

    def send(self, s: Any) -> None:
        if self._wire is None:
            raise smtplib.SMTPServerDisconnected("not connected")
        data = s.encode(self.command_encoding) if isinstance(s, str) else bytes(s)
        if self.last_code == 354:
            self.handed_over = True
        try:
            self._wire.send(data)
        except OSError as exc:
            self.close()
            raise smtplib.SMTPServerDisconnected("connection closed") from exc

    def login(self, user: str, password: str, *, initial_response_ok: bool = True) -> Any:
        if not (_plain(user) and _plain(password)):
            raise InboxError("invalid_request")
        try:
            return super().login(user, password, initial_response_ok=initial_response_ok)
        except smtplib.SMTPAuthenticationError:
            raise InboxError("auth_failed") from None

    def close(self) -> None:
        self._wire = None
        super().close()


def imap(host: str, port: int, deadline: Deadline) -> PinnedIMAP:
    return PinnedIMAP(vet(host, port, IMAP_PORTS, deadline), deadline)


def smtp(host: str, port: int, deadline: Deadline) -> PinnedSMTP:
    client = PinnedSMTP(vet(host, port, SMTP_PORTS, deadline), deadline)
    try:
        client.open()
    except BaseException:
        client.close()
        raise
    return client


# ── one typed error for whatever happened ───────────────────────────────────


def code_of(exc: BaseException, deadline: Deadline) -> str:
    if isinstance(exc, InboxError):
        return exc.code
    if isinstance(exc, TooLarge):
        return "too_large"
    if deadline.expired or isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, ssl.SSLError | ssl.CertificateError):
        return "tls_failed"
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return "auth_failed"
    if isinstance(exc, ConnectionRefusedError | socket.gaierror):
        return "unreachable"
    if isinstance(exc, imaplib.IMAP4.error | smtplib.SMTPException):
        return "server_error"
    if isinstance(exc, OSError):
        return "unreachable"
    return "server_error"


def call(fn: Callable[[], T], deadline: Deadline) -> T:
    """Run one operation; anything that goes wrong becomes one typed ``InboxError``."""
    try:
        return fn()
    except InboxError:
        raise
    except Exception as exc:  # noqa: BLE001 - every failure becomes a typed error
        raise InboxError(code_of(exc, deadline)) from None
