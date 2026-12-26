"""Fake mail servers for the Inbox tests: real TLS on 127.0.0.1, every command recorded.

``FakeIMAP`` speaks enough IMAP4rev1 for MIZAN's reads (CAPABILITY, LOGIN, EXAMINE,
SELECT, UID SEARCH, UID FETCH, LOGOUT) and answers anything else with OK, so a client
that sent a command that changes a mailbox would be seen in ``commands``, not refused.
``FakeSMTP`` speaks SMTP submission over implicit TLS (465) or STARTTLS (587).
Both can misbehave on purpose (``hostile``) to test the client's bounds.

Certificates are made at run time (self-signed, one host name each).
"""

from __future__ import annotations

import base64
import contextlib
import datetime
import re
import socket
import ssl
import tempfile
import threading
import time
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

HOST = "mail.test.example"


def certificate(name: str) -> tuple[Path, Path, str]:
    """(certificate file, key file, certificate PEM) for one DNS name."""
    key = ec.generate_private_key(ec.SECP256R1())
    # Each its own subject: before Python 3.13 (no partial-chain flag by default) a trust
    # store holding two self-signed roots of one name checks a server against the first.
    # The name the client checks is the SAN below.
    unique = f"{name} {x509.random_serial_number():x}"
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, unique)])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=2))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    folder = Path(tempfile.mkdtemp(prefix="inbox-tls-"))
    pem = cert.public_bytes(serialization.Encoding.PEM)
    (folder / "cert.pem").write_bytes(pem)
    (folder / "key.pem").write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return folder / "cert.pem", folder / "key.pem", pem.decode()


class _Server:
    def __init__(self, name: str = HOST):
        self.cert, self.key, self.pem = certificate(name)
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.commands: list[str] = []
        self.connections = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def tls(self) -> ssl.SSLContext:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.cert, self.key)
        return context

    def _serve(self) -> None:
        self.listener.settimeout(0.2)
        while not self._stop.is_set():
            try:
                conn, _ = self.listener.accept()
            except (TimeoutError, OSError):
                continue
            self.connections += 1
            threading.Thread(target=self._guarded, args=(conn,), daemon=True).start()

    def _guarded(self, conn: socket.socket) -> None:
        with contextlib.suppress(OSError, ssl.SSLError, ValueError):
            conn.settimeout(15)
            self.handle(conn)
        with contextlib.suppress(OSError):
            conn.close()

    def handle(self, conn: socket.socket) -> None:  # pragma: no cover - overridden
        raise NotImplementedError

    def close(self) -> None:
        self._stop.set()
        with contextlib.suppress(OSError):
            self.listener.close()


def _lines(sock):
    buffer = b""
    while True:
        while b"\r\n" not in buffer:
            chunk = sock.recv(65536)
            if not chunk:
                return
            buffer += chunk
        line, buffer = buffer.split(b"\r\n", 1)
        yield line


class FakeIMAP(_Server):
    """``messages`` maps UID -> raw message bytes (all dated today unless ``dates``)."""

    def __init__(
        self,
        messages: dict[int, bytes] | None = None,
        *,
        user: str = "amina@test.example",
        word: str = "",
        uidvalidity: str = "41",
        hostile: str = "",
        name: str = HOST,
        sizes: dict[int, int] | None = None,
    ):
        self.messages = dict(messages or {})
        self.user, self.word = user, word
        self.uidvalidity = uidvalidity
        self.hostile = hostile
        self.sizes = sizes or {}
        self.logins: list[tuple[str, str]] = []
        super().__init__(name)

    def handle(self, conn: socket.socket) -> None:
        if self.hostile == "stall":
            time.sleep(10)
            return
        sock = self.tls().wrap_socket(conn, server_side=True)
        if self.hostile == "drip":
            for byte in b"* OK IMAP4rev1 ready\r\n":
                sock.sendall(bytes([byte]))
                time.sleep(0.4)
            return
        if self.hostile == "long_line":
            sock.sendall(b"* OK " + b"x" * (3 * 1024 * 1024))
            time.sleep(1)
            return
        sock.sendall(b"* OK IMAP4rev1 ready\r\n")
        for raw in _lines(sock):
            line = raw.decode("utf-8", "replace")
            tag, _, rest = line.partition(" ")
            command, _, args = rest.partition(" ")
            name = command.upper()
            if name == "UID":
                sub, _, args = args.partition(" ")
                name = f"UID {sub.upper()}"
            self.commands.append(f"{name} {args}".strip())
            if name == "CAPABILITY":
                sock.sendall(b"* CAPABILITY IMAP4rev1\r\n" + f"{tag} OK done\r\n".encode())
            elif name == "LOGIN":
                user, word = _login_args(args)
                self.logins.append((user, word))
                if (user, word) == (self.user, self.word):
                    sock.sendall(f"{tag} OK logged in\r\n".encode())
                else:
                    sock.sendall(
                        f"{tag} NO [AUTHENTICATIONFAILED] Invalid credentials\r\n".encode()
                    )
            elif name in {"SELECT", "EXAMINE"}:
                top = max(self.messages, default=0)
                sock.sendall(
                    (
                        f"* {len(self.messages)} EXISTS\r\n* 0 RECENT\r\n"
                        f"* OK [UIDVALIDITY {self.uidvalidity}] ok\r\n"
                        f"* OK [UIDNEXT {top + 1}] ok\r\n"
                        f"{tag} OK [READ-ONLY] done\r\n"
                    ).encode()
                )
            elif name == "UID SEARCH":
                low = 1
                found = re.search(r"UID (\d+):\*", args)
                if found:
                    low = int(found.group(1))
                uids = [uid for uid in sorted(self.messages) if uid >= low]
                if not uids and self.messages and found:
                    uids = [max(self.messages)]  # RFC 3501: n:* always holds the last message
                listed = " ".join(str(uid) for uid in uids)
                sock.sendall(f"* SEARCH {listed}\r\n{tag} OK done\r\n".encode())
            elif name == "UID FETCH":
                self._fetch(sock, tag, args)
            elif name == "LOGOUT":
                sock.sendall(f"* BYE bye\r\n{tag} OK done\r\n".encode())
                return
            else:
                sock.sendall(f"{tag} OK done\r\n".encode())

    def _fetch(self, sock, tag: str, args: str) -> None:
        wanted, _, items = args.partition(" ")
        uids = [int(part) for part in wanted.split(",") if part.isdigit()]
        order = sorted(self.messages)
        for uid in uids:
            if uid not in self.messages:
                continue
            number = order.index(uid) + 1
            raw = self.messages[uid]
            if "RFC822.SIZE" in items:
                size = self.sizes.get(uid, len(raw))
                sock.sendall(f"* {number} FETCH (UID {uid} RFC822.SIZE {size})\r\n".encode())
                continue
            if self.hostile == "huge_literal":
                sock.sendall(f"* {number} FETCH (UID {uid} BODY[] {{{10**12}}}\r\n".encode())
                sock.sendall(b"x" * 1024)
                time.sleep(2)
                return
            section = "BODY[]"
            body = raw
            fields = re.search(r"BODY\.PEEK\[(HEADER\.FIELDS \([^)]*\))\]", items)
            if fields:
                section = f"BODY[{fields.group(1)}]"
                body = raw.split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n"
            sock.sendall(f"* {number} FETCH (UID {uid} {section} {{{len(body)}}}\r\n".encode())
            sock.sendall(body + b")\r\n")
        sock.sendall(f"{tag} OK done\r\n".encode())


def _login_args(args: str) -> tuple[str, str]:
    parts = re.findall(r'"((?:[^"\\]|\\.)*)"|(\S+)', args)
    values = [
        quoted.replace('\\"', '"').replace("\\\\", "\\") if quoted else bare
        for quoted, bare in parts
    ]
    return (values + ["", ""])[0], (values + ["", ""])[1]


class FakeSMTP(_Server):
    """Submission over implicit TLS (``mode="tls"``) or STARTTLS (``mode="starttls"``)."""

    def __init__(
        self,
        *,
        mode: str = "tls",
        user: str = "amina@test.example",
        word: str = "",
        hostile: str = "",
        name: str = HOST,
    ):
        self.mode = mode
        self.user, self.word = user, word
        self.hostile = hostile
        self.data: list[bytes] = []
        self.plain_after_greeting: list[str] = []  # commands read before TLS (STARTTLS mode)
        super().__init__(name)

    def handle(self, conn: socket.socket) -> None:
        greeting = b"220 mail.test.example ESMTP ready\r\n"
        if self.mode == "tls":
            sock = self.tls().wrap_socket(conn, server_side=True)
            sock.sendall(greeting)
            return self._secure(sock, _lines(sock))
        conn.sendall(greeting)
        for raw in _lines(conn):
            line = raw.decode("utf-8", "replace")
            verb = line.split(" ", 1)[0].upper()
            self.commands.append(line if verb != "AUTH" else "AUTH " + line.split(" ")[1])
            self.plain_after_greeting.append(verb)
            if verb in {"EHLO", "HELO"}:
                offers = ["250-mail.test.example", "250-AUTH PLAIN LOGIN", "250-SIZE 10000000"]
                if self.hostile != "no_starttls":
                    offers.append("250-STARTTLS")
                offers.append("250 8BITMIME")
                conn.sendall(("\r\n".join(offers) + "\r\n").encode())
            elif verb == "STARTTLS" and self.hostile == "inject":
                # A man in the middle: a forged reply sent in plain text with the 220,
                # to be read later as if it came over TLS (STARTTLS response injection).
                conn.sendall(b"220 go ahead\r\n250 injected\r\n")
                sock = self.tls().wrap_socket(conn, server_side=True)
                return self._secure(sock, _lines(sock))
            elif verb == "STARTTLS":
                conn.sendall(b"220 go ahead\r\n")
                sock = self.tls().wrap_socket(conn, server_side=True)
                return self._secure(sock, _lines(sock))
            elif verb == "QUIT":
                conn.sendall(b"221 bye\r\n")
                return None
            else:
                conn.sendall(b"530 must issue STARTTLS first\r\n")
        return None

    def _secure(self, sock, lines) -> None:
        for raw in lines:
            line = raw.decode("utf-8", "replace")
            verb = line.split(" ", 1)[0].upper()
            self.commands.append(line if verb != "AUTH" else "AUTH " + line.split(" ")[1])
            if verb in {"EHLO", "HELO"} and self.hostile == "flood":
                with contextlib.suppress(OSError):
                    while True:
                        sock.sendall(b"250-" + b"y" * 1000 + b"\r\n")
                return
            if verb in {"EHLO", "HELO"}:
                sock.sendall(b"250-mail.test.example\r\n250-AUTH PLAIN LOGIN\r\n250 8BITMIME\r\n")
            elif verb == "AUTH":
                self._auth(sock, line)
            elif verb in {"MAIL", "RCPT"}:
                sock.sendall(b"250 ok\r\n")
            elif verb == "DATA":
                sock.sendall(b"354 go\r\n")
                body = b""
                for chunk in lines:
                    if chunk == b".":
                        break
                    body += chunk + b"\r\n"
                self.data.append(body)
                if self.hostile == "drop_after_data":
                    return
                sock.sendall(b"250 queued\r\n")
            elif verb == "QUIT":
                sock.sendall(b"221 bye\r\n")
                return
            else:
                sock.sendall(b"250 ok\r\n")

    def _auth(self, sock, line: str) -> None:
        parts = line.split(" ")
        if len(parts) >= 3 and parts[1].upper() == "PLAIN":
            decoded = base64.b64decode(parts[2]).split(b"\0")
            user, word = decoded[1].decode(), decoded[2].decode()
            ok = (user, word) == (self.user, self.word)
            sock.sendall(b"235 ok\r\n" if ok else b"535 5.7.8 bad credentials\r\n")
        else:
            sock.sendall(b"504 unsupported\r\n")
