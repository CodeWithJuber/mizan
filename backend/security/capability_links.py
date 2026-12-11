"""Links whose path is a capability: the secret code sits in the path, so whoever holds
the link holds the access, with no sign-in. Every such route is listed here, once; a
new route that carries a code in its path is added here in the same change.

Two readers mask them:

- share snapshots (``sharing/snapshot.py``, ``mask``): a link to one of MIZAN's own
  routes quoted in an answer is shared as ``[redacted:link_code]``, so a share link never
  hands on a running dev server, another share link or a panel invite. Only MIZAN's own
  routes: the route must start the link's path (a relative link, ``./`` or ``../``, or
  right after a host, also one inside another link's path) and the code must have the
  exact shape MIZAN makes, so another site's ``/r/islam/s/<id>`` or
  ``/en/s/<article-slug>`` is shared as written. The link is read as a rendered page, a
  browser and the server read it (HTML entities and percent escapes decoded, backslashes
  as slashes, ``.`` and ``..`` segments and doubled slashes resolved), so a capability
  link is masked however it is written. Markdown emphasis touching a link (``_…_``,
  ``**…**``, ``~~…~~``, ``--`` after it) is read around it: the page shows the code
  between the markers, so a route after a run of ``_``/``~`` and a code with markers
  around it are masked. Route names and the preview's hex are matched as written: the
  server's routes and capabilities are lower case, and a mixed-case one reaches
  nothing. A code with no route before it, or a route inside another path
  (``a/s/<code>``), is not a link that opens anything and is not masked.
- the access-log filter (``sharing/store.CodeFilter``, ``logged``): logs keep the path,
  as ``/s/[code]``. A request line is always one of MIZAN's own paths, so any code there
  is masked, one with a character too many included.

Satr does not catch these: it never scores a link's path (a link is the address the
person asked about), and a 96-hex preview capability is not "high entropy" to it.
"""

from __future__ import annotations

import html
import re
from urllib.parse import unquote

# secrets.token_urlsafe(16): 128 bits in 22 characters, the last holding the final 2 bits,
# so it is always A, Q, g or w; a code ends where no letter or digit follows it (a "-",
# "_", "*" or "~" after it is Markdown or punctuation, not more of the code).
_TOKEN = r"[A-Za-z0-9_-]{21}[AQgw](?![A-Za-z0-9])"
_HEX96 = r"[0-9a-f]{96}(?![0-9a-f])"  # workspace/session_client.capability
_ANY = r"[A-Za-z0-9_-]+"

# (route, its code as MIZAN makes it, its code as a log may hold it).
ROUTES: tuple[tuple[str, str, str], ...] = (
    # A project's running dev server: workspace/session_client.capability.
    ("/api/workspaces/preview/", _HEX96, _ANY),
    # A share link: sharing/store.create, API and page.
    ("/api/public/share/", _TOKEN, _ANY),
    ("/s/", _TOKEN, r"[A-Za-z0-9_-]{16,}"),  # /s/about is a page name, not a code
    # A human-panel invite: imtihan/quwa.invite, API and page.
    ("/api/public/panel/", _TOKEN, _ANY),
    ("/panel/", _TOKEN, r"[A-Za-z0-9_-]{16,}"),
)

# Emphasis markers may sit between a route and its code (``/s/**<code>**``).
_AT_START = tuple(re.compile(re.escape(route) + f"[*_~]*({code})") for route, code, _ in ROUTES)
_END = r"(?![A-Za-z0-9_-])"
_LOGGED = tuple(re.compile(f"({re.escape(route)}){code}{_END}") for route, _, code in ROUTES)

SHARED_MARK = "[redacted:link_code]"
LOG_MARK = "[code]"

# A run of text a link can be written in: spaces, quotes, Markdown and HTML brackets end it.
_SPAN = re.compile(r"[^\s<>\"'`()\[\]{}]+")
_HOST_END = re.compile(r"[/?#]")
# A path ends at its query or fragment, or where another link starts inside it
# (``…/web/2026/https://…``), so each character is read in one path only.
_PATH_END = re.compile(r"[?#]|(?<=:)//")
_HOST_NAME = re.compile(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_NAME_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._~%-"
# Characters of a path segment: a "/" after one of them is inside a path, not its start.
_IN_PATH = frozenset(_NAME_CHARS + "/")
_EMPHASIS = "_~"  # Markdown markers that are also path characters ("*" is not one)


def _resolved(path: str) -> str:
    """A path as a browser sends it and the server routes it: ``.`` and ``..`` segments
    resolved, empty segments (doubled slashes) dropped."""
    kept: list[str] = []
    for segment in path.split("/"):
        if segment in ("", "."):
            continue
        if segment == "..":
            if kept:
                kept.pop()
            continue
        kept.append(segment)
    closed = "/" if path.endswith("/") and kept else ""
    return "/" + "/".join(kept) + closed


def _within(rest: str) -> tuple[str, int]:
    """The rest of a capability link's resolved path with any further code masked."""
    pieces: list[str] = []
    done = total = 0
    at = rest.find("/")
    while at >= 0:
        found = next((hit for pattern in _AT_START if (hit := pattern.match(rest, at))), None)
        if found is None:
            at = rest.find("/", at + 1)
            continue
        pieces.append(rest[done : found.start(1)] + SHARED_MARK)
        done, total = found.end(), total + 1
        at = rest.find("/", done)
    pieces.append(rest[done:])
    return "".join(pieces), total


def _route(path: str) -> tuple[str, int] | None:
    """The resolved path with its code masked, when it reaches a capability route."""
    resolved = _resolved(path)
    for pattern in _AT_START:
        found = pattern.match(resolved)
        if found:
            rest, more = _within(resolved[found.end() :])
            return resolved[: found.start(1)] + SHARED_MARK + rest, 1 + more
    return None


def _path_start(read: str, at: int) -> int:
    """Where the path holding the "/" at ``at`` starts, or -1 when that "/" is inside a
    path already read: a path starts with nothing of a path before it, after emphasis
    markers (``_/s/…``, ``~~/s/…``), after a host written without a scheme
    (``mizan.example/s/…``, also ``_mizan.example/…``), or with ``./`` and ``../``."""
    if at == 0 or read[at - 1] not in _IN_PATH:
        return at
    segment = read[read.rfind("/", 0, at) + 1 : at]
    markers = len(segment) - len(segment.rstrip(_EMPHASIS))
    if markers and (markers == at or read[at - markers - 1] not in _IN_PATH):
        return at
    digits = segment.rstrip("0123456789")
    body = digits[:-1] if digits.endswith(":") and len(digits) < len(segment) else segment
    name = body[len(body.rstrip(_NAME_CHARS)) :].lstrip(_EMPHASIS)
    if _HOST_NAME.fullmatch(name):
        return at
    if segment in (".", "..") and (
        at == len(segment) or read[at - len(segment) - 1] not in _IN_PATH
    ):
        return at - len(segment)
    return -1


def _masked(read: str) -> tuple[str, int]:
    """One span of decoded text with every capability link masked: each path that starts
    a link and resolves to a route."""
    pieces: list[str] = []
    done = total = 0
    at = read.find("/")
    while at >= 0:
        if read.startswith("//", at):  # a host; its path, if it has one, starts after it
            host_end = _HOST_END.search(read, at + 2)
            stop = host_end.start() if host_end else len(read)
            if stop == len(read) or read[stop] != "/":
                at = read.find("/", stop)
                continue
            start = stop
        else:
            start = _path_start(read, at)
            if start < 0:
                at = read.find("/", at + 1)
                continue
        path_end = _PATH_END.search(read, start + 1)
        end = path_end.start() if path_end else len(read)
        hit = _route(read[start:end])
        if hit:
            pieces.append(read[done:start] + hit[0])
            done, total = end, total + hit[1]
        at = read.find("/", end)
    if not total:
        return read, 0
    pieces.append(read[done:])
    return "".join(pieces), total


def mask(text: str) -> tuple[str, int]:
    """Shared text with the code of every link to a capability route replaced by
    ``SHARED_MARK``, and how many were. A masked link is given as it resolves (entities
    and escapes decoded, its path resolved); every other link is left exactly as
    written."""
    total = 0

    def one(found: re.Match[str]) -> str:
        nonlocal total
        span = found.group()
        if "/" not in span and "\\" not in span and "&" not in span:
            return span
        masked, count = _masked(unquote(html.unescape(span)).replace("\\", "/"))
        if not count:
            return span
        total += count
        return masked

    return _SPAN.sub(one, text), total


def logged(text: str) -> str:
    """A log line with every capability code replaced by ``LOG_MARK``."""
    for pattern in _LOGGED:
        text = pattern.sub(lambda m: m.group(1) + LOG_MARK, text)
    return text
