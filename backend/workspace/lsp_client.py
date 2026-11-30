"""A language server asked once, inside a project's sandbox (stdlib only).

Copied into the workspace runtime image (``/lsp_client.py``) and run by MIZAN as
``python3 -I /lsp_client.py <mark> <action> <path> [line character]`` in the project's
sandbox, never on the host. It starts the server for the file's language over stdio
(Python: ``pyright-langserver``; TypeScript and JavaScript: TypeScript 7's own
``tsc --lsp``),
opens the one file, asks one question, and prints ``<mark>`` then the answer as JSON:

- ``diagnostics``: the errors and warnings the server publishes for the file,
- ``definition`` / ``references`` / ``hover`` at a 1-based line and character.

Paths are relative to the project; locations come back relative too. Nothing is written
to the project. The server reads the project's own config (pyrightconfig.json,
tsconfig.json) and, for TypeScript, its installed packages.

None of the project's code runs. The session puts project directories first on PATH
(``.cache/python-user/bin``, ``node_modules/.bin``) and the project's user site-packages
in PYTHONUSERBASE, so: this client runs isolated (``-I``: no user site, no PYTHON*
variables); each server is started with the image's own node by path on its package's
own entry file; and the servers get an environment whose PATH names no directory, so
pyright's search for a Python interpreter (which it would run in the project's
directory, where a ``json.py`` would be imported) finds none. Pyright is told where
installed packages are instead, as directories (``search_paths``).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(os.environ.get("MIZAN_PROJECT_ROOT", "/workspace")).resolve()
# The image's own node and servers, by path: nothing a project put on PATH or in its
# node_modules/.bin ever answers for them (the launchers' ``#!/usr/bin/env node`` would).
NODE = os.environ.get("MIZAN_LSP_NODE", "/usr/local/bin/node")
MODULES = Path(os.environ.get("MIZAN_LSP_MODULES", "/usr/local/lib/node_modules"))
PYRIGHT = [NODE, str(MODULES / "pyright" / "langserver.index.js"), "--stdio"]
# TypeScript 7's native server: its launcher runs the platform binary by absolute path.
TYPESCRIPT = [NODE, str(MODULES / "typescript" / "bin" / "tsc"), "--lsp", "--stdio"]
# The servers' PATH: an absolute directory that does not exist (an empty PATH entry would
# mean the working directory, the project), so no program is found by name.
NOWHERE = "/nonexistent-mizan-lsp"
SERVERS = {
    ".py": (PYRIGHT, "python"),
    ".pyi": (PYRIGHT, "python"),
    ".ts": (TYPESCRIPT, "typescript"),
    ".tsx": (TYPESCRIPT, "typescriptreact"),
    ".js": (TYPESCRIPT, "javascript"),
    ".jsx": (TYPESCRIPT, "javascriptreact"),
    ".mjs": (TYPESCRIPT, "javascript"),
    ".cjs": (TYPESCRIPT, "javascript"),
}
ACTIONS = ("diagnostics", "definition", "references", "hover")
WAIT_SECONDS = 45.0
# One question's whole budget, under the 90 s MIZAN gives the run (skills/builtin/
# coding_workspace.py LSP_TIMEOUT), so the client always prints its answer or its error.
BUDGET_SECONDS = 70.0


class ServerGone(OSError):
    """The language server stopped (crashed, killed for memory) before answering."""


MAX_ITEMS = 200


class Server:
    def __init__(self, command: list[str], home: str, settings: dict | None = None):
        # What the server answers for a configuration section it asks about.
        self.settings = settings or {}
        self.process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=ROOT,
            # Nothing inherited (no NODE_OPTIONS, no project PATH): a home of its own.
            env={"PATH": NOWHERE, "HOME": home, "TMPDIR": home, "LANG": "C.UTF-8"},
        )
        self.deadline = time.monotonic() + BUDGET_SECONDS
        self.gone = False
        self.next_id = 0
        self.replies: dict[int, dict] = {}
        self.notes: list[dict] = []
        self.lock = threading.Condition()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        stream = self.process.stdout
        assert stream is not None
        while True:
            length = 0
            while True:
                line = stream.readline()
                if not line:  # the server stopped: wake whoever waits, at once
                    with self.lock:
                        self.gone = True
                        self.lock.notify_all()
                    return
                if line in (b"\r\n", b"\n"):
                    break
                if line.lower().startswith(b"content-length:"):
                    length = int(line.split(b":", 1)[1].strip())
            message = json.loads(stream.read(length))
            with self.lock:
                if "id" in message and "method" not in message:
                    self.replies[int(message["id"])] = message
                elif "method" in message:
                    if message["method"] == "workspace/configuration":
                        items = (message.get("params") or {}).get("items") or []
                        self._send(
                            {
                                "jsonrpc": "2.0",
                                "id": message["id"],
                                "result": [
                                    self.settings.get(str(item.get("section") or ""))
                                    for item in items
                                ],
                            }
                        )
                    elif "id" in message:  # any other request from the server: empty
                        self._send({"jsonrpc": "2.0", "id": message["id"], "result": None})
                    self.notes.append(message)
                self.lock.notify_all()

    def _send(self, message: dict) -> None:
        body = json.dumps(message).encode()
        stdin = self.process.stdin
        assert stdin is not None
        stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        stdin.flush()

    def notify(self, method: str, params: dict) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def request(self, method: str, params: dict, timeout: float = WAIT_SECONDS) -> dict:
        with self.lock:
            self.next_id += 1
            ident = self.next_id
        self._send({"jsonrpc": "2.0", "id": ident, "method": method, "params": params})
        deadline = min(time.monotonic() + timeout, self.deadline)
        with self.lock:
            while ident not in self.replies:
                if self.gone:
                    raise ServerGone(f"the language server stopped during {method}")
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError(method)
                self.lock.wait(left)
            return self.replies.pop(ident)

    def wait_note(self, method: str, uri: str, timeout: float = WAIT_SECONDS) -> dict | None:
        deadline = min(time.monotonic() + timeout, self.deadline)
        with self.lock:
            while True:
                for note in self.notes:
                    if note.get("method") == method and note["params"].get("uri") == uri:
                        return note
                left = deadline - time.monotonic()
                if left <= 0 or self.gone:
                    return None
                self.lock.wait(left)

    def close(self) -> None:
        try:
            self.request("shutdown", {}, timeout=5)
            self.notify("exit", {})
        except Exception:  # noqa: BLE001 - the server is killed below anyway
            pass
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()


def inside(path: str) -> Path:
    target = (ROOT / path).resolve()
    if ROOT not in target.parents or not target.is_file():
        raise ValueError("a file inside the project is needed")
    return target


def relative(uri: str) -> str:
    path = Path(unquote(urlparse(uri).path)).resolve()
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return path.name  # a library's file: its name only


def where(item: dict) -> dict:
    uri = item.get("uri") or item.get("targetUri") or ""
    found = item.get("range") or item.get("targetSelectionRange") or {}
    start = found.get("start") or {}
    return {
        "path": relative(uri),
        "line": int(start.get("line", 0)) + 1,
        "character": int(start.get("character", 0)) + 1,
    }


def search_paths() -> list[str]:
    """Where installed Python packages are, as directories pyright reads (never by running
    a Python): the image's own site-packages and the project's user installs."""
    version = f"python{sys.version_info.major}.{sys.version_info.minor}"
    found = [
        sysconfig.get_paths()["purelib"],
        str(ROOT / ".cache" / "python-user" / "lib" / version / "site-packages"),
    ]
    return [path for path in found if Path(path).is_dir()]


def answer(action: str, path: str, line: int, character: int) -> dict:
    target = inside(path)
    command, language = SERVERS.get(target.suffix, (None, ""))
    if command is None:
        return {"error": f"no language server for {target.suffix or 'this file'}"}
    home = tempfile.mkdtemp(prefix="mizan-lsp-")
    paths = search_paths()
    settings = {
        "python.analysis": {"extraPaths": paths},
        "python": {"analysis": {"extraPaths": paths}},
    }
    server = Server(command, home, settings)
    try:
        server.request(
            "initialize",
            {
                "processId": os.getpid(),
                "rootUri": ROOT.as_uri(),
                "capabilities": {
                    "textDocument": {
                        "publishDiagnostics": {},
                        "diagnostic": {"dynamicRegistration": False},
                        "hover": {"contentFormat": ["plaintext", "markdown"]},
                        "definition": {"linkSupport": True},
                    },
                    # So pyright asks for its settings (the package directories).
                    "workspace": {"configuration": True},
                },
                "workspaceFolders": [{"uri": ROOT.as_uri(), "name": "project"}],
            },
        )
        server.notify("initialized", {})
        uri = target.as_uri()
        server.notify(
            "textDocument/didOpen",
            {
                "textDocument": {
                    "uri": uri,
                    "languageId": language,
                    "version": 1,
                    "text": target.read_text(encoding="utf-8", errors="replace"),
                }
            },
        )
        position = {"line": max(0, line - 1), "character": max(0, character - 1)}
        if action == "diagnostics":
            # Pulled where the server answers the request (LSP 3.17), else pushed.
            found, complete = [], False
            try:
                pulled = server.request(
                    "textDocument/diagnostic", {"textDocument": {"uri": uri}}, timeout=WAIT_SECONDS
                )
                if "result" in pulled and isinstance(pulled["result"], dict):
                    found, complete = list(pulled["result"].get("items") or []), True
            except TimeoutError:
                pass
            if not complete:
                note = server.wait_note("textDocument/publishDiagnostics", uri)
                found = (note or {}).get("params", {}).get("diagnostics", [])
                complete = note is not None
            severity = {1: "error", 2: "warning", 3: "information", 4: "hint"}
            return {
                "path": path,
                "complete": complete,
                "diagnostics": [
                    {
                        **where({"uri": uri, "range": d.get("range", {})}),
                        "severity": severity.get(d.get("severity", 1), "error"),
                        "message": str(d.get("message", ""))[:500],
                        "source": d.get("source"),
                        "code": d.get("code"),
                    }
                    for d in found[:MAX_ITEMS]
                ],
            }
        method = {
            "definition": "textDocument/definition",
            "references": "textDocument/references",
            "hover": "textDocument/hover",
        }[action]
        params: dict = {"textDocument": {"uri": uri}, "position": position}
        if action == "references":
            params["context"] = {"includeDeclaration": True}
        reply = server.request(method, params).get("result")
        if action == "hover":
            contents = (reply or {}).get("contents", "")
            if isinstance(contents, dict):
                contents = contents.get("value", "")
            elif isinstance(contents, list):
                contents = "\n".join(
                    c if isinstance(c, str) else c.get("value", "") for c in contents
                )
            return {"path": path, "hover": str(contents)[:4000]}
        items = reply if isinstance(reply, list) else [reply] if reply else []
        return {"path": path, "locations": [where(item) for item in items[:MAX_ITEMS]]}
    finally:
        server.close()
        shutil.rmtree(home, ignore_errors=True)


def main() -> None:
    if len(sys.argv) < 4 or sys.argv[2] not in ACTIONS:
        print(json.dumps({"error": "usage: lsp_client.py MARK ACTION PATH [LINE CHARACTER]"}))
        sys.exit(2)
    mark, action, path = sys.argv[1], sys.argv[2], sys.argv[3]
    line = int(sys.argv[4]) if len(sys.argv) > 4 else 1
    character = int(sys.argv[5]) if len(sys.argv) > 5 else 1
    try:
        found = answer(action, path, line, character)
    except (ValueError, TimeoutError, OSError) as exc:
        found = {"error": f"{type(exc).__name__}: {exc}"[:300]}
    print(mark)
    print(json.dumps(found, ensure_ascii=False))


if __name__ == "__main__":
    main()
