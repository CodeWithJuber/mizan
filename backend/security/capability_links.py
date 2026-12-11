"""Links whose path is a capability: the secret code sits in the path, so whoever holds
the link holds the access, with no sign-in. Every such route is listed here, once; a
new route that carries a code in its path is added here in the same change.

Two readers mask them:

- share snapshots (``sharing/snapshot.py``): a link quoted in an answer is shared as
  ``[redacted:link_code]``, so a share link never hands on a running dev server, another
  share link or a panel invite;
- the access-log filter (``sharing/store.CodeFilter``): logs keep the path, as
  ``/s/[code]``.

Satr does not catch these: it never scores a link's path (a link is the address the
person asked about), and a 96-hex preview capability is not "high entropy" to it.
"""

from __future__ import annotations

import re

# (path prefix, the code after it). A page path (``/s/``, ``/panel/``) needs a code's
# length, so ``/s/about`` stays; under an API prefix every segment is a code.
ROUTES: tuple[tuple[str, str], ...] = (
    # A project's running dev server: workspace/session_client.capability (96 hex).
    ("/api/workspaces/preview/", r"[A-Za-z0-9_-]+"),
    # A share link: sharing/store.create (secrets.token_urlsafe(16)), API and page.
    ("/api/public/share/", r"[A-Za-z0-9_-]+"),
    ("/s/", r"[A-Za-z0-9_-]{16,}"),
    # A human-panel invite: imtihan/quwa.invite (secrets.token_urlsafe(16)), API and page.
    ("/api/public/panel/", r"[A-Za-z0-9_-]+"),
    ("/panel/", r"[A-Za-z0-9_-]{16,}"),
)

_PATTERNS = tuple(
    re.compile(f"({re.escape(prefix)}){code}(?![A-Za-z0-9_-])") for prefix, code in ROUTES
)

SHARED_MARK = "[redacted:link_code]"
LOG_MARK = "[code]"


def mask(text: str, mark: str = SHARED_MARK) -> tuple[str, int]:
    """The text with every capability code replaced by ``mark``, and how many were."""
    total = 0
    for pattern in _PATTERNS:
        text, found = pattern.subn(lambda m: m.group(1) + mark, text)
        total += found
    return text, total
