"""Hosted sites (docs/coding-workspaces.md#publishing-a-site).

A project's built ``dist/`` becomes an immutable snapshot: each file kept once by its
SHA-256 under ``private/<sha256(owner)>/sites/blobs/``, the site's manifest (path →
digest, size, type) in ``private/<sha256(owner)>/sites.sqlite3``. It is served at
``/sites/<capability>/``: the 256-bit capability is the link, so no login is needed,
and a global index maps only its SHA-256 to the owner's folder name, so the link
names no one and the index holds no link.

A snapshot starts as a draft the person looks at (it expires after ``DRAFT_SECONDS``).
A draft is never served publicly: it has no capability, and its owner sees it at
``/sites/preview/<site id>/`` only with a cookie a signed-in session was given for that
draft (:func:`preview`; HttpOnly, path-scoped, as long as the draft lives). Publishing
takes that draft by its digest, so the public link shows only what the person saw,
checks every file against its digest once, and mints a new capability the draft never
had. Revoking deletes the record and its index entry, so the link is 404 at once. Each
publish and each unpublish of a published site is a Sakk receipt.
"""

from __future__ import annotations

import hashlib
import html.parser
import json
import logging
import math
import os
import re
import secrets
import sqlite3
import tempfile
import threading
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

DRAFT_SECONDS = 15 * 60
MAX_SITES = 20  # drafts and published sites one person may hold at once
CSP = "sandbox allow-scripts allow-forms allow-popups"  # never allow-same-origin
_MB = 1024 * 1024
_CAP = re.compile(r"^[0-9a-f]{64}$")
_ID = re.compile(r"^[0-9a-f]{32}$")
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".map": "application/json",
    ".webmanifest": "application/manifest+json",
    ".txt": "text/plain; charset=utf-8",
    ".xml": "application/xml",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".wasm": "application/wasm",
    ".mp3": "audio/mpeg",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".pdf": "application/pdf",
}

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()
_index_lock = threading.Lock()


class SiteError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def now() -> float:
    return time.time()


def max_bytes() -> int:
    """``MIZAN_SITE_MAX_MB`` (default 10, the size of a project), read at each use."""
    try:
        megabytes = float(os.getenv("MIZAN_SITE_MAX_MB", "10"))
    except ValueError:
        megabytes = 10.0
    if not math.isfinite(megabytes) or megabytes <= 0:
        megabytes = 10.0
    return int(megabytes * _MB)


def _data() -> Path:
    return Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan"))


def _key(owner: str) -> str:
    return hashlib.sha256(owner.encode()).hexdigest()


def _home(key: str) -> Path:
    return _data() / "private" / key


def _lock(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def _held(key: str) -> bool:
    return (_home(key) / "sites.sqlite3").exists()


def _connect(key: str) -> sqlite3.Connection:
    path = _home(key) / "sites.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA secure_delete = ON")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sites (id TEXT PRIMARY KEY, workspace TEXT NOT NULL,"
        " cap TEXT NOT NULL, digest TEXT NOT NULL, manifest TEXT NOT NULL, bytes INTEGER"
        " NOT NULL, status TEXT NOT NULL, indexable INTEGER NOT NULL DEFAULT 0, created REAL"
        " NOT NULL, published REAL, expires REAL)"
    )
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(sites)")}
    if "preview" not in columns:
        # SHA-256 of the owner's preview cookie for a draft (none once published).
        conn.execute("ALTER TABLE sites ADD COLUMN preview TEXT")
    return conn


def _index() -> sqlite3.Connection:
    path = _data() / "sites.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS links (cap TEXT PRIMARY KEY, owner TEXT NOT NULL,"
        " site TEXT NOT NULL)"
    )
    return conn


def _cap_key(cap: str) -> str:
    return hashlib.sha256(cap.encode()).hexdigest()


def _blobs(key: str) -> Path:
    return _home(key) / "sites" / "blobs"


def _write_blob(folder: Path, sha: str, data: bytes) -> None:
    target = folder / sha
    if target.exists():
        return  # content-addressed: the same bytes are kept once
    handle, temporary = tempfile.mkstemp(dir=folder, prefix=".part-")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _iso(moment: float | None) -> str | None:
    return datetime.fromtimestamp(moment, UTC).isoformat() if moment else None


def _expired(row: sqlite3.Row) -> bool:
    return row["status"] == "draft" and (row["expires"] or 0) <= now()


def _public(row: sqlite3.Row) -> dict:
    manifest = json.loads(row["manifest"])
    published = row["status"] == "published"
    return {
        "id": row["id"],
        "workspace_id": row["workspace"],
        "status": row["status"],
        # Only a published site has a public link; a draft is seen by its owner only.
        "url": f"/sites/{row['cap']}/" if published else None,
        "preview_url": None if published else f"/sites/preview/{row['id']}/",
        "digest": row["digest"],
        "files": len(manifest),
        "bytes": row["bytes"],
        "paths": sorted(manifest),
        "indexable": bool(row["indexable"]),
        "created_at": _iso(row["created"]),
        "published_at": _iso(row["published"]),
        "expires_at": _iso(row["expires"]) if row["status"] == "draft" else None,
    }


def _unlink(row: sqlite3.Row) -> None:
    """Remove the site's entries from the global index: its public link (a draft made
    before drafts had none may hold one) and its owner's preview."""
    keys = [_cap_key(row["cap"])] if row["cap"] else []
    if row["preview"]:
        keys.append(row["preview"])
    if keys:
        with _index_lock, closing(_index()) as index, index:
            index.executemany("DELETE FROM links WHERE cap = ?", [(key,) for key in keys])


def _drop(conn: sqlite3.Connection, row: sqlite3.Row) -> None:
    conn.execute("DELETE FROM sites WHERE id = ?", (row["id"],))
    _unlink(row)


def _sweep(key: str, conn: sqlite3.Connection) -> None:
    """Drop expired drafts, then the bytes no remaining site names."""
    for row in conn.execute("SELECT * FROM sites WHERE status = 'draft'").fetchall():
        if _expired(row):
            _drop(conn, row)
    named: set[str] = set()
    for (manifest,) in conn.execute("SELECT manifest FROM sites"):
        named.update(entry["sha"] for entry in json.loads(manifest).values())
    folder = _blobs(key)
    if folder.is_dir():
        for path in folder.iterdir():
            if path.is_file() and path.name not in named:
                path.unlink(missing_ok=True)


def _built(owner: str, workspace_id: str) -> dict[str, bytes]:
    """The project's ``dist/`` files, by their path inside it, within the size cap."""
    from workspace.store import WorkspaceStore

    store = WorkspaceStore(owner)
    entries = [
        entry
        for entry in store.tree(workspace_id)["files"]
        if entry["kind"] == "file" and entry["path"].startswith("dist/")
    ]
    if not entries:
        raise SiteError(
            422,
            "site_not_built",
            "The project has no dist/ folder. Build it first (on the Code page, Run "
            "`npm run build`), then publish.",
        )
    if not any(entry["path"] == "dist/index.html" for entry in entries):
        raise SiteError(
            422, "site_no_index", "dist/ has no index.html, so the site would have no first page."
        )
    limit = max_bytes()
    if sum(entry["size"] for entry in entries) > limit:
        raise SiteError(
            413,
            "site_too_large",
            f"dist/ is larger than the {limit / _MB:g} MB a site may be.",
        )
    files: dict[str, bytes] = {}
    total = 0
    for entry in entries:
        data = store.read_bytes(workspace_id, entry["path"])
        total += len(data)
        if total > limit:  # it grew since the listing
            raise SiteError(
                413, "site_too_large", f"dist/ is larger than the {limit / _MB:g} MB a site may be."
            )
        files[entry["path"][len("dist/") :]] = data
    return files


def draft(owner: str, workspace_id: str) -> dict:
    """Snapshot the project's ``dist/`` as a draft the person can look at."""
    files = _built(owner, workspace_id)
    manifest: dict[str, dict[str, str | int]] = {
        path: {
            "sha": hashlib.sha256(data).hexdigest(),
            "size": len(data),
            "type": TYPES.get(Path(path).suffix.lower(), "application/octet-stream"),
        }
        for path, data in files.items()
    }
    digest = hashlib.sha256(
        json.dumps(
            {path: entry["sha"] for path, entry in manifest.items()},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    key = _key(owner)
    with _lock(key), closing(_connect(key)) as conn, conn:
        _sweep(key, conn)
        (held,) = conn.execute("SELECT COUNT(*) FROM sites").fetchone()
        if held >= MAX_SITES:
            raise SiteError(
                409,
                "too_many_sites",
                f"You hold {MAX_SITES} sites and drafts; revoke one before making another.",
            )
        folder = _blobs(key)
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        for path, data in files.items():
            _write_blob(folder, str(manifest[path]["sha"]), data)
        site_id, made = secrets.token_hex(16), now()
        # No capability yet: a draft is never served publicly (publish mints one).
        conn.execute(
            "INSERT INTO sites (id, workspace, cap, digest, manifest, bytes, status, created,"
            " expires) VALUES (?, ?, '', ?, ?, ?, 'draft', ?, ?)",
            (
                site_id,
                workspace_id,
                digest,
                json.dumps(manifest),
                sum(len(data) for data in files.values()),
                made,
                made + DRAFT_SECONDS,
            ),
        )
        row = conn.execute("SELECT * FROM sites WHERE id = ?", (site_id,)).fetchone()
        return _public(row)


def _mine(key: str, workspace_id: str, site_id: str) -> tuple[sqlite3.Connection, sqlite3.Row]:
    """The person's store and one site of this project in it, else 404."""
    missing = SiteError(404, "site_not_found", "No such site of yours.")
    if not _held(key) or not _ID.fullmatch(site_id):
        raise missing
    conn = _connect(key)
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM sites WHERE id = ? AND workspace = ?", (site_id, workspace_id)
    ).fetchone()
    if row is None:
        conn.close()
        raise missing
    return conn, row


def listed(owner: str, workspace_id: str, limit: int, offset: int) -> dict:
    key = _key(owner)
    with _lock(key):
        if not _held(key):
            return {"sites": [], "total": 0, "limit": limit, "offset": offset}
        with closing(_connect(key)) as conn, conn:
            _sweep(key, conn)
            (total,) = conn.execute(
                "SELECT COUNT(*) FROM sites WHERE workspace = ?", (workspace_id,)
            ).fetchone()
            rows = conn.execute(
                "SELECT * FROM sites WHERE workspace = ? ORDER BY created DESC, id"
                " LIMIT ? OFFSET ?",
                (workspace_id, limit, offset),
            ).fetchall()
    return {
        "sites": [_public(row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


def _open_draft(row: sqlite3.Row) -> None:
    if row["status"] != "draft":
        raise SiteError(409, "site_not_draft", "This site is already published.")
    if _expired(row):
        raise SiteError(
            409,
            "site_expired",
            f"The draft expired after {DRAFT_SECONDS // 60} minutes; make it again.",
        )


def preview(owner: str, workspace_id: str, site_id: str) -> tuple[str, int, dict]:
    """A new preview cookie value for one of the owner's drafts, how many seconds it
    may live (the draft's own time left), and the draft. The cookie replaces any
    earlier one for the draft; only its SHA-256 is kept."""
    key = _key(owner)
    with _lock(key):
        conn, row = _mine(key, workspace_id, site_id)
        with closing(conn), conn:
            _open_draft(row)
            token = secrets.token_hex(32)
            if row["preview"]:
                with _index_lock, closing(_index()) as index, index:
                    index.execute("DELETE FROM links WHERE cap = ?", (row["preview"],))
            conn.execute("UPDATE sites SET preview = ? WHERE id = ?", (_cap_key(token), site_id))
            with _index_lock, closing(_index()) as index, index:
                index.execute(
                    "INSERT INTO links (cap, owner, site) VALUES (?, ?, ?)",
                    (_cap_key(token), key, site_id),
                )
            left = max(1, int((row["expires"] or 0) - now()))
            row = conn.execute("SELECT * FROM sites WHERE id = ?", (site_id,)).fetchone()
    return token, left, _public(row)


# Every text file a site can publish holds words a visitor reads or a script writes; a
# quotation of the Quran or a hadith in any of them is checked (``check_site_scripture``).
TEXT_SUFFIXES = {
    ".html",
    ".htm",
    ".js",
    ".mjs",
    ".css",
    ".svg",
    ".json",
    ".md",
    ".txt",
    ".xml",
}
_MARKUP = {".html", ".htm", ".svg", ".xml"}
_ESCAPES = re.compile(r"\\u\{([0-9a-fA-F]{1,6})\}|\\u([0-9a-fA-F]{4})|\\x([0-9a-fA-F]{2})")
_CSS_ESCAPE = re.compile(r"\\([0-9a-fA-F]{1,6})\s?")
# Where a script, a JSON file or a stylesheet starts a new statement or list entry: a
# reference and the Arabic beside it then read as separate lines, as on a page.
_BREAKS = re.compile(r"[\n;{}`]+|(?<=[\"']),")


class _Words(html.parser.HTMLParser):
    """Every place a markup file holds words, one per line: text nodes, the value of every
    attribute (alt, title, ``data-*``, a meta tag's ``content`` …), comments, and the text
    of scripts and styles."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        self.lines.extend(value.strip() for _name, value in attrs if value and value.strip())

    def handle_startendtag(self, tag: str, attrs) -> None:
        self.handle_starttag(tag, attrs)

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.lines.append(data.strip())

    def handle_comment(self, data: str) -> None:
        self.handle_data(data)


def _code(match: re.Match[str]) -> str:
    try:
        return chr(int(next(group for group in match.groups() if group), 16))
    except (ValueError, OverflowError):
        return str(match.group())


def _unescaped(text: str, suffix: str) -> str:
    """Escapes a script, a JSON file or a stylesheet writes letters with (``\\u0642``,
    ``\\x41``, a CSS ``\\642``) read as the letters."""
    text = _ESCAPES.sub(_code, text)
    return _CSS_ESCAPE.sub(_code, text) if suffix == ".css" else text


def text_of(page: bytes, suffix: str = ".html") -> str:
    """The words of one file the site publishes, a line each where the file has places for
    them (markup), else its lines broken at statement and entry ends, so a reference and
    the Arabic beside it in a script or a JSON file are separate lines as in a page."""
    raw = page.decode("utf-8", "replace")
    if suffix in _MARKUP:
        reader = _Words()
        reader.feed(raw)
        reader.close()
        # a script's text is code: its escapes and its quotes break lines as in a script
        return "\n".join(
            part
            for line in reader.lines
            for part in _BREAKS.split(_unescaped(line, ".js"))
            if part.strip()
        )
    text = _unescaped(raw, suffix)
    if suffix in {".md", ".txt"}:
        return text
    return "\n".join(part for part in _BREAKS.split(text) if part.strip())


def page_texts(owner: str, workspace_id: str, site_id: str) -> dict[str, str]:
    """The words of each text file of one of the owner's drafts, by path (``text_of``)."""
    key = _key(owner)
    with _lock(key):
        conn, row = _mine(key, workspace_id, site_id)
        with closing(conn), conn:
            _open_draft(row)
            manifest = json.loads(row["manifest"])
    folder = _blobs(key)
    found: dict[str, str] = {}
    for path, entry in sorted(manifest.items()):
        suffix = Path(path).suffix.lower()
        if suffix in TEXT_SUFFIXES:
            found[path] = text_of((folder / str(entry["sha"])).read_bytes(), suffix)
    return found


def _intact(key: str, manifest: dict) -> bool:
    """Every file of the snapshot still holds the bytes its digest names."""
    folder = _blobs(key)
    for entry in manifest.values():
        try:
            data = (folder / entry["sha"]).read_bytes()
        except OSError:
            return False
        if hashlib.sha256(data).hexdigest() != entry["sha"]:
            return False
    return True


def publish(owner: str, workspace_id: str, site_id: str, digest: str, indexable: bool) -> dict:
    """Make the draft the person looked at public, by its digest, at a new link."""
    from security import sakk

    key = _key(owner)
    with _lock(key):
        conn, row = _mine(key, workspace_id, site_id)
        with closing(conn), conn:
            _open_draft(row)
            if not secrets.compare_digest(row["digest"], digest):
                raise SiteError(
                    409,
                    "site_changed",
                    "This is not the draft you looked at; look at it again before publishing.",
                )
            # Each file is checked against its digest once, here; serving trusts it.
            if not _intact(key, json.loads(row["manifest"])):
                raise SiteError(
                    409,
                    "site_changed",
                    "The draft's files changed on the server; make a new draft and look at it.",
                )
            _unlink(row)
            cap = secrets.token_hex(32)
            conn.execute(
                "UPDATE sites SET status = 'published', published = ?, expires = NULL,"
                " indexable = ?, cap = ?, preview = NULL WHERE id = ?",
                (now(), int(indexable), cap, site_id),
            )
            with _index_lock, closing(_index()) as index, index:
                index.execute(
                    "INSERT INTO links (cap, owner, site) VALUES (?, ?, ?)",
                    (_cap_key(cap), key, site_id),
                )
            row = conn.execute("SELECT * FROM sites WHERE id = ?", (site_id,)).fetchone()
    manifest = json.loads(row["manifest"])
    sakk.record(
        owner,
        "site_publish",
        {
            "project": workspace_id,
            "site": site_id,
            "digest": row["digest"],
            "files": len(manifest),
            "bytes": row["bytes"],
            "indexable": bool(indexable),
        },
        "Published a site",
    )
    return _public(row)


def revoke(owner: str, workspace_id: str, site_id: str, *, why: str = "revoked") -> dict:
    """Take a site down (a draft is simply dropped); its link is 404 from now on."""
    from security import sakk

    key = _key(owner)
    with _lock(key):
        conn, row = _mine(key, workspace_id, site_id)
        with closing(conn), conn:
            _drop(conn, row)
            _sweep(key, conn)
    if row["status"] == "published":
        sakk.record(
            owner,
            "site_unpublish",
            {
                "project": workspace_id,
                "site": site_id,
                "digest": row["digest"],
                "was": "published",
                "why": why,
            },
            "Took a site down",
        )
    return {"removed": site_id, "was": row["status"]}


def remove_project(owner: str, workspace_id: str) -> int:
    """Take down every site of a project being deleted."""
    key = _key(owner)
    if not _held(key):
        return 0
    with closing(_connect(key)) as conn:
        ids = [
            site_id
            for (site_id,) in conn.execute(
                "SELECT id FROM sites WHERE workspace = ?", (workspace_id,)
            ).fetchall()
        ]
    for site_id in ids:
        revoke(owner, workspace_id, site_id, why="project_deleted")
    return len(ids)


def erase_owner(owner: str) -> None:
    """Account deletion: every link of the person is 404 and their snapshots are gone."""
    import shutil

    key = _key(owner)
    with _lock(key):
        with _index_lock, closing(_index()) as index, index:
            index.execute("DELETE FROM links WHERE owner = ?", (key,))
        (_home(key) / "sites.sqlite3").unlink(missing_ok=True)
        shutil.rmtree(_home(key) / "sites", ignore_errors=True)


_LINK = re.compile(r"/sites/[0-9A-Fa-f]{64}")


class LinkFilter(logging.Filter):
    """Keeps a site's link out of the access log: the capability is its only key."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                _LINK.sub("/sites/[link]", item) if isinstance(item, str) else item
                for item in record.args
            )
        elif isinstance(record.msg, str):
            record.msg = _LINK.sub("/sites/[link]", record.msg)
        return True


def well_formed(cap: str) -> bool:
    return bool(_CAP.fullmatch(cap))


def well_formed_id(site_id: str) -> bool:
    return bool(_ID.fullmatch(site_id))


def _inside(path: str) -> str | None:
    """The snapshot path a request names, or None when it could leave the snapshot."""
    if not path or path.endswith("/"):
        path += "index.html"
    pieces = path.split("/")
    if len(path) > 1024 or any(
        piece in {"", ".", ".."} or "\\" in piece or "\x00" in piece for piece in pieces
    ):
        return None
    return path


@dataclass(frozen=True)
class Found:
    """A file of a site to serve: where its bytes are, its type and its digest (the
    ETag, checked when the site was published), and whether search engines may list it."""

    file: Path
    type: str
    sha: str
    indexable: bool

    def read(self) -> bytes:
        return self.file.read_bytes()


def _site_of(token: str) -> tuple[str, sqlite3.Row] | None:
    """The owner's folder name and the site a capability or preview cookie names."""
    with closing(_index()) as index:
        link = index.execute(
            "SELECT owner, site FROM links WHERE cap = ?", (_cap_key(token),)
        ).fetchone()
    if link is None:
        return None
    key, site_id = link
    if not _held(key):
        return None
    with closing(_connect(key)) as conn:
        row = conn.execute("SELECT * FROM sites WHERE id = ?", (site_id,)).fetchone()
    return None if row is None else (key, row)


def _file(key: str, row: sqlite3.Row, wanted: str, *, indexable: bool) -> Found | None:
    manifest = json.loads(row["manifest"])
    entry = manifest.get(wanted)
    if entry is None and "." not in wanted.rsplit("/", 1)[-1]:
        entry = manifest.get("index.html")  # a path a single-page app routes itself
    if entry is None:
        return None
    file = _blobs(key) / entry["sha"]
    if not file.is_file():
        return None
    return Found(file, entry["type"], entry["sha"], indexable)


def resolve(cap: str, path: str) -> Found | None:
    """A file of a published site, else None (a draft is never served publicly)."""
    wanted = _inside(path)
    if not well_formed(cap) or wanted is None:
        return None
    found = _site_of(cap)
    if found is None:
        return None
    key, row = found
    if row["status"] != "published" or not secrets.compare_digest(row["cap"], cap):
        return None
    return _file(key, row, wanted, indexable=bool(row["indexable"]))


def previewed(site_id: str, token: str, path: str) -> Found | None:
    """A file of an open draft, for the browser holding its preview cookie, else None."""
    wanted = _inside(path)
    if not well_formed_id(site_id) or not well_formed(token) or wanted is None:
        return None
    found = _site_of(token)
    if found is None:
        return None
    key, row = found
    if (
        row["id"] != site_id
        or row["status"] != "draft"
        or _expired(row)
        or not row["preview"]
        or not secrets.compare_digest(row["preview"], _cap_key(token))
    ):
        return None
    return _file(key, row, wanted, indexable=False)


PREVIEW_COOKIE = "mizan_site_preview"


def preview_cookie(site_id: str, token: str, seconds: int) -> str:
    """The ``Set-Cookie`` value for a draft's preview: sent back only to that draft's
    paths, never readable by a script, over https only, and (``SameSite=None``)
    with the sandboxed draft's own requests for its scripts and styles, which come
    from an opaque origin."""
    return (
        f"{PREVIEW_COOKIE}={token}; Path=/sites/preview/{site_id}/; Max-Age={int(seconds)};"
        " HttpOnly; Secure; SameSite=None"
    )


def headers(sha: str, indexable: bool) -> dict[str, str]:
    """What every file of a site is served with (and its 404)."""
    sent = {
        "Content-Security-Policy": CSP,
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        # A module script or font from the sandbox's opaque origin is a CORS request.
        "Access-Control-Allow-Origin": "*",
        "Cache-Control": "no-cache",
    }
    if sha:
        sent["ETag"] = f'"{sha}"'
    if not indexable:
        sent["X-Robots-Tag"] = "noindex"
    return sent
