"""GitHub pull requests from a MIZAN project, opened on the server.

A project linked to a repository (``metadata.github``: repo ``owner/name``, base
branch, optional ``via``) is imported from its base branch (the commit's tarball),
which records the base commit and, for each file, the hash GitHub gave it and the
hash of what was imported. ``workspace_pull_request`` then commits the files that
differ from that import on the base commit with the Git Data API (blobs → tree on
the base tree → commit → branch ``mizan/…``) and opens a pull request ready for
review. The token never enters the sandbox, and nothing runs ``git push``.

Credentials, the first that applies (a project may pin one with ``via``):

1. the person's own token (``PUT /api/github/token``, sealed with connectors.key);
2. the token of their GitHub connector (GitHub's official MCP server);
3. MIZAN's GitHub App installation on the repository: for admins, and for others only
   on repositories ``MIZAN_GITHUB_APP_REPOS`` names (``owner/name`` or ``owner/*``).
   An installation token is asked for that one repository with contents and pull
   requests write, nothing more.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import secrets
import tarfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from urllib.parse import quote, urlsplit

import httpx
from fastapi import HTTPException

from connectors import secrets as sealed

from .store import _LOCK, MAX_FILES, MAX_PROJECT_BYTES, WorkspaceStore, parts

API = "https://api.github.com"
API_VERSION = "2026-03-10"
# The tarball redirect goes here, and nowhere else.
DOWNLOAD_HOST = "codeload.github.com"
BASE_FILE = "github-base.json"
SOURCES = ("token", "connector", "app")
MAX_PR_FILES = 300
REPO = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")
_BRANCH = re.compile(r"^[A-Za-z0-9._/-]{1,200}$")
WORKFLOWS = ".github/workflows/"


class GitHubError(HTTPException):
    """A GitHub problem said plainly; its status is the HTTP status MIZAN answers with."""


def valid_repo(repo: str) -> str:
    repo = str(repo or "").strip()
    if not REPO.fullmatch(repo) or repo.split("/")[1] in {".", ".."}:
        raise GitHubError(422, "A repository is owner/name, e.g. CodeWithJuber/mizan")
    return repo


def valid_branch(name: str) -> str:
    name = str(name or "").strip()
    if (
        not _BRANCH.fullmatch(name)
        or ".." in name
        or "//" in name
        or name.startswith(("/", "-", "."))
        or name.endswith(("/", ".", ".lock"))
    ):
        raise GitHubError(422, "That is not a branch name GitHub accepts")
    return name


def link(value: dict | None) -> dict | None:
    """A project's repository link as stored, checked; ``None`` unlinks."""
    if value is None:
        return None
    via = str(value.get("via") or "") or None
    if via is not None and via not in SOURCES:
        raise GitHubError(422, f"via is one of {', '.join(SOURCES)}")
    checked = {
        "repo": valid_repo(str(value.get("repo") or "")),
        "base": valid_branch(str(value.get("base") or "main")),
    }
    return {**checked, "via": via} if via else checked


def blob_sha(data: bytes) -> str:
    """The hash git gives a file's content."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


# ── credentials ──────────────────────────────────────────────────────────


def _token_path(owner: str) -> Path:
    root = Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan")) / "github"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    return root / f"{hashlib.sha256(owner.encode()).hexdigest()}.json"


def save_token(owner: str, token: str, login: str) -> None:
    path = _token_path(owner)
    temporary = path.with_suffix(f".{secrets.token_hex(4)}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        json.dump({"token": sealed.seal(token), "login": login, "saved": _now()}, handle)
    os.replace(temporary, path)


def own_token(owner: str) -> tuple[str, str]:
    """(token, GitHub login) the person saved, or empty strings."""
    try:
        record = json.loads(_token_path(owner).read_text())
    except (OSError, ValueError):
        return "", ""
    token = str(sealed.unseal(str(record.get("token") or ""), "") or "")
    return token, str(record.get("login") or "")


def forget_token(owner: str) -> bool:
    try:
        _token_path(owner).unlink()
        return True
    except FileNotFoundError:
        return False


def connector_token(owner: str) -> str:
    """The token of the person's GitHub connector (GitHub's own MCP server), if any."""
    from connectors import store as connector_store

    for server in connector_store.list_servers(owner):
        url = urlsplit(str(server.get("url") or ""))
        if server.get("enabled") is False or url.hostname != "api.githubcopilot.com":
            continue
        try:
            headers, _env, oauth = connector_store.secrets_of(server)
        except sealed.SecretsUnreadable:
            continue
        bearer = next((str(v) for k, v in headers.items() if str(k).lower() == "authorization"), "")
        if bearer.lower().startswith("bearer ") and bearer[7:].strip():
            return bearer[7:].strip()
        access = str((oauth.get("tokens") or {}).get("access_token") or "")
        expires = oauth.get("expires_at")
        if access and (not expires or float(expires) > time.time() + 60):
            return access
    return ""


def app_config() -> tuple[str, str]:
    """(app id, PEM private key) of MIZAN's GitHub App, or empty strings."""
    app_id = os.getenv("MIZAN_GITHUB_APP_ID", "").strip()
    key = os.getenv("MIZAN_GITHUB_APP_PRIVATE_KEY", "").strip()
    if key and "-----BEGIN" not in key:
        try:  # saved base64-encoded, as a one-line setting
            key = base64.b64decode(key, validate=True).decode()
        except (ValueError, UnicodeDecodeError):
            key = ""
    return (app_id, key.replace("\\n", "\n")) if app_id and key else ("", "")


def app_allowed(repo: str, *, admin: bool) -> bool:
    """Who may act through MIZAN's App: admins anywhere it is installed, others only
    on the repositories an administrator listed."""
    if admin:
        return True
    owner = repo.split("/")[0].lower()
    listed = {
        item.strip().lower()
        for item in os.getenv("MIZAN_GITHUB_APP_REPOS", "").split(",")
        if item.strip()
    }
    return repo.lower() in listed or f"{owner}/*" in listed


def app_jwt(app_id: str, key: str, now: float | None = None) -> str:
    import jwt

    issued = int(now if now is not None else time.time()) - 60  # GitHub's clock may lag
    return str(jwt.encode({"iat": issued, "exp": issued + 540, "iss": app_id}, key, "RS256"))


class GitHub:
    """GitHub's REST API with one token."""

    def __init__(self, token: str, transport: httpx.AsyncBaseTransport | None = None):
        self._transport = transport
        self._client = httpx.AsyncClient(
            base_url=API,
            timeout=60,
            transport=transport,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": API_VERSION,
                "User-Agent": "MIZAN",
                **({"Authorization": f"Bearer {token}"} if token else {}),
            },
        )

    async def __aenter__(self) -> GitHub:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self._client.aclose()

    async def call(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = await self._client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise GitHubError(502, f"GitHub did not answer: {type(exc).__name__}") from None
        if response.status_code >= 400:
            try:
                message = str(response.json().get("message") or "")
            except ValueError:
                message = ""
            # GitHub's 401 (a revoked or expired token) is never passed on as a 401:
            # the web app would read it as the person's MIZAN session having ended.
            status = {401: 403, 403: 403, 404: 404, 409: 409, 422: 422}.get(
                response.status_code, 502
            )
            raise GitHubError(status, f"GitHub {response.status_code}: {message[:300]}")
        return response.json() if response.content else {}

    async def download(self, path: str, limit: int) -> bytes:
        """A tarball: GitHub answers with a redirect, followed only to codeload."""
        try:
            response = await self._client.get(path)
            if response.status_code in {301, 302, 303, 307, 308}:
                target = response.headers.get("location", "")
                parts_ = urlsplit(target)
                if parts_.scheme != "https" or parts_.hostname != DOWNLOAD_HOST:
                    raise GitHubError(502, "GitHub sent the download somewhere unexpected")
                data = bytearray()
                # No token goes to codeload: the redirect URL carries its own grant.
                async with (
                    httpx.AsyncClient(timeout=120, transport=self._transport) as plain,
                    plain.stream("GET", target) as stream,
                ):
                    if stream.status_code != 200:
                        raise GitHubError(502, f"The download failed ({stream.status_code})")
                    async for piece in stream.aiter_bytes():
                        data += piece
                        if len(data) > limit:
                            raise GitHubError(
                                413, "The repository is larger than the project quota"
                            )
                return bytes(data)
            if response.status_code != 200:
                raise GitHubError(
                    404 if response.status_code == 404 else 502,
                    f"GitHub {response.status_code}: the branch could not be downloaded",
                )
            if len(response.content) > limit:
                raise GitHubError(413, "The repository is larger than the project quota")
            return bytes(response.content)
        except httpx.HTTPError as exc:
            raise GitHubError(502, f"GitHub did not answer: {type(exc).__name__}") from None


async def credential(
    owner: str,
    repo: str,
    *,
    admin: bool,
    via: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[str, str]:
    """(token, source) for this person on this repository."""
    order = (via,) if via else SOURCES
    for source in order:
        if source == "token":
            token, _login = own_token(owner)
            if token:
                return token, "token"
        elif source == "connector":
            token = connector_token(owner)
            if token:
                return token, "connector"
        elif source == "app":
            app_id, key = app_config()
            if app_id and app_allowed(repo, admin=admin):
                async with GitHub("", transport) as app:
                    app._client.headers["Authorization"] = f"Bearer {app_jwt(app_id, key)}"
                    found = await app.call("GET", f"/repos/{repo}/installation")
                    made = await app.call(
                        "POST",
                        f"/app/installations/{int(found['id'])}/access_tokens",
                        json={
                            "repositories": [repo.split("/")[1]],
                            "permissions": {"contents": "write", "pull_requests": "write"},
                        },
                    )
                return str(made["token"]), "app"
    raise GitHubError(
        403,
        "No GitHub credential for this repository: save your token under Settings → "
        "GitHub, connect the GitHub connector, or ask an administrator to allow MIZAN's "
        "GitHub App on it.",
    )


# ── a project and its repository ──────────────────────────────────────────


def project_link(store: WorkspaceStore, workspace_id: str) -> dict:
    metadata = store._metadata(store.project(workspace_id))
    linked = metadata.get("github")
    if not isinstance(linked, dict) or not linked.get("repo"):
        raise GitHubError(409, "This project is not linked to a GitHub repository")
    return cast(dict, link(linked))


def base_state(store: WorkspaceStore, workspace_id: str) -> dict | None:
    try:
        return cast(dict, json.loads((store.project(workspace_id) / BASE_FILE).read_text()))
    except (OSError, ValueError):
        return None


def _untar(data: bytes) -> dict[str, bytes]:
    """The files of a GitHub tarball (its top folder dropped): regular files only."""
    files: dict[str, bytes] = {}
    total = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            for member in archive:
                if not member.isfile():
                    continue  # links, devices and folders never reach the project
                path = member.name.split("/", 1)[1] if "/" in member.name else ""
                if not path or path == ".git" or path.startswith(".git/") or "/.git/" in path:
                    continue
                try:
                    parts(path)
                except HTTPException:
                    continue
                handle = archive.extractfile(member)
                if handle is None:
                    continue
                content = handle.read(MAX_PROJECT_BYTES + 1)
                total += len(content)
                if len(files) >= MAX_FILES or total > MAX_PROJECT_BYTES:
                    raise GitHubError(413, "The repository is larger than the project quota")
                files[path] = content
    except tarfile.TarError:
        raise GitHubError(502, "GitHub's download could not be read") from None
    return files


async def import_base(
    owner: str,
    workspace_id: str,
    *,
    admin: bool,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict:
    """Replace the project's files with its base branch (a checkpoint first, so it can
    be undone) and remember what was imported."""
    store = WorkspaceStore(owner)
    linked = project_link(store, workspace_id)
    repo, base = linked["repo"], linked["base"]
    token, source = await credential(
        owner, repo, admin=admin, via=linked.get("via"), transport=transport
    )
    async with GitHub(token, transport) as github:
        commit = await github.call("GET", f"/repos/{repo}/commits/{quote(base, safe='/')}")
        sha = str(commit["sha"])
        tree = await github.call("GET", f"/repos/{repo}/git/trees/{sha}", params={"recursive": 1})
        if tree.get("truncated"):
            raise GitHubError(413, "The repository is too large to import")
        archive = await github.download(f"/repos/{repo}/tarball/{sha}", MAX_PROJECT_BYTES * 4)
    files = _untar(archive)
    known = {
        str(item["path"]): (str(item.get("mode") or "100644"), str(item["sha"]))
        for item in tree.get("tree") or []
        if item.get("type") == "blob"
    }
    imported = {
        path: {
            "mode": known.get(path, ("100644", ""))[0],
            "github": known.get(path, ("", ""))[1],
            "sha": blob_sha(content),
        }
        for path, content in files.items()
    }
    with _LOCK:
        before = store.checkpoint(workspace_id, f"Before importing {repo}@{base}", kind="manual")
        store._replace_files(workspace_id, files)
        after = store.checkpoint(workspace_id, f"Imported {repo}@{base}", kind="manual")
        store._atomic_json(
            store.project(workspace_id) / BASE_FILE,
            {
                "repo": repo,
                "base": base,
                "sha": sha,
                "files": imported,
                "imported_at": _now(),
                "via": source,
            },
        )
    return {
        "repo": repo,
        "base": base,
        "sha": sha,
        "files": len(files),
        "via": source,
        "checkpoint_before": before.get("id"),
        "checkpoint": after.get("id"),
    }


def changes(owner: str, workspace_id: str, current: dict[str, bytes] | None = None) -> dict:
    """What a pull request from this project would change against its import
    (``current``: the project's files, read once by the caller)."""
    store = WorkspaceStore(owner)
    linked = project_link(store, workspace_id)
    state = base_state(store, workspace_id)
    if state is None or (state.get("repo"), state.get("base")) != (
        linked["repo"],
        linked["base"],
    ):
        raise GitHubError(409, f"Import {linked['repo']}@{linked['base']} into this project first")
    imported: dict = state.get("files") or {}
    current = store.files(workspace_id) if current is None else current
    added = sorted(path for path in current if path not in imported)
    modified = sorted(
        path
        for path, data in current.items()
        if path in imported and blob_sha(data) != imported[path].get("sha")
    )
    deleted = sorted(path for path in imported if path not in current)
    return {
        "repo": linked["repo"],
        "base": linked["base"],
        "base_sha": state.get("sha"),
        "added": added,
        "modified": modified,
        "deleted": deleted,
        "workflows": any(p.startswith(WORKFLOWS) for p in (*added, *modified, *deleted)),
    }


def preview(owner: str, workspace_id: str) -> dict | None:
    """The change list an approval card shows before a pull request is opened."""
    try:
        found = changes(owner, workspace_id)
    except HTTPException:
        return None
    lines = [f"{found['repo']} ← changes on {found['base']}"]
    lines += [f"A {path}" for path in found["added"][:80]]
    lines += [f"M {path}" for path in found["modified"][:80]]
    lines += [f"D {path}" for path in found["deleted"][:80]]
    if found["workflows"]:
        lines.append("! changes GitHub Actions workflows (.github/workflows)")
    return {
        "path": f"{found['repo']} (pull request)",
        "diff": "\n".join(lines),
        "truncated": False,
        "new_file": False,
        "files": _count(found),
    }


def _count(found: dict) -> int:
    return len(found["added"]) + len(found["modified"]) + len(found["deleted"])


def _slug(title: str) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return words[:40].strip("-") or "change"


async def pull_request(
    owner: str,
    workspace_id: str,
    title: str,
    body: str = "",
    branch: str = "",
    *,
    admin: bool,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict:
    """Commit the project's changes on its base commit and open a pull request."""
    title = " ".join(str(title or "").split())[:200]
    if not title:
        raise GitHubError(422, "A pull request needs a title")
    store = WorkspaceStore(owner)
    linked = project_link(store, workspace_id)
    # One reading of the files: the list and the contents committed are the same.
    current = store.files(workspace_id)
    found = changes(owner, workspace_id, current)
    count = _count(found)
    if not count:
        raise GitHubError(409, "Nothing changed since the import: there is nothing to propose")
    if count > MAX_PR_FILES:
        raise GitHubError(
            413, f"{count} files changed; a pull request from MIZAN holds at most {MAX_PR_FILES}"
        )
    from security import satr

    leaking = [
        path
        for path in (*found["added"], *found["modified"])
        if satr.secrets_in(current[path].decode("utf-8", errors="replace"))
    ]
    if satr.secrets_in(f"{title}\n{body}"):
        leaking.append("the pull request's title or description")
    if leaking:
        raise GitHubError(
            422,
            "These files hold what looks like a secret, so no pull request was opened: "
            + ", ".join(leaking[:10]),
        )
    state = cast(dict, base_state(store, workspace_id))
    imported: dict = state.get("files") or {}
    repo, base, base_sha = found["repo"], found["base"], str(found["base_sha"])
    token, source = await credential(
        owner, repo, admin=admin, via=linked.get("via"), transport=transport
    )
    async with GitHub(token, transport) as github:
        entries: list[dict] = []
        for path in (*found["added"], *found["modified"]):
            blob = await github.call(
                "POST",
                f"/repos/{repo}/git/blobs",
                json={"content": base64.b64encode(current[path]).decode(), "encoding": "base64"},
            )
            mode = str((imported.get(path) or {}).get("mode") or "100644")
            entries.append({"path": path, "mode": mode, "type": "blob", "sha": blob["sha"]})
        for path in found["deleted"]:
            mode = str((imported.get(path) or {}).get("mode") or "100644")
            entries.append({"path": path, "mode": mode, "type": "blob", "sha": None})
        tree = await github.call(
            "POST", f"/repos/{repo}/git/trees", json={"base_tree": base_sha, "tree": entries}
        )
        commit = await github.call(
            "POST",
            f"/repos/{repo}/git/commits",
            json={"message": title, "tree": tree["sha"], "parents": [base_sha]},
        )
        name = valid_branch(branch) if branch else ""
        for attempt in range(3):
            candidate = name or f"mizan/{_slug(title)}-{secrets.token_hex(3)}"
            try:
                await github.call(
                    "POST",
                    f"/repos/{repo}/git/refs",
                    json={"ref": f"refs/heads/{candidate}", "sha": commit["sha"]},
                )
                name = candidate
                break
            except GitHubError as exc:
                if exc.status_code != 422 or name or attempt == 2:
                    raise GitHubError(
                        409 if exc.status_code == 422 else exc.status_code,
                        f"The branch {candidate} could not be made: {exc.detail}",
                    ) from None
        note = "\n\n---\nOpened by MIZAN from a project after its owner allowed it."
        opened = await github.call(
            "POST",
            f"/repos/{repo}/pulls",
            json={
                "title": title,
                "head": name,
                "base": base,
                "body": (str(body or "").strip()[:20000] + note).strip(),
                "draft": False,
            },
        )
    return {
        "url": str(opened.get("html_url") or ""),
        "number": opened.get("number"),
        "branch": name,
        "repo": repo,
        "base": base,
        "files": count,
        "via": source,
        "workflows_changed": found["workflows"],
    }


async def whoami(token: str, transport: httpx.AsyncBaseTransport | None = None) -> str:
    """The login a token belongs to (checked before it is saved)."""
    async with GitHub(token, transport) as github:
        return str((await github.call("GET", "/user")).get("login") or "")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
