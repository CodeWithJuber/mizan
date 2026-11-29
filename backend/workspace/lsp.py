"""The language-server question MIZAN asks in a project's sandbox, and its answer.

The workspace runtime image carries the servers, pinned (docker/Dockerfile.workspace-runtime:
pyright for Python, TypeScript 7's own ``tsc --lsp`` for TypeScript and JavaScript) and
``/lsp_client.py`` (``workspace/lsp_client.py``, stdlib only). MIZAN runs that client with
the image's own Python, by path, in the project's live session or a one-shot run that
copies nothing back, and reads the JSON after a fresh random mark. Pure functions: build
the command, read the output.
"""

from __future__ import annotations

import json
import re
import shlex

from .store import parts

PYTHON = "/usr/local/bin/python3"
CLIENT = "/lsp_client.py"
ACTIONS = ("diagnostics", "definition", "references", "hover")
LANGUAGES = (".py", ".pyi", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
_MARK = re.compile(r"[0-9a-f]{16,64}")


def command(action: str, path: str, mark: str, line: int = 1, character: int = 1) -> str:
    """The shell line that asks one question about one project file."""
    if action not in ACTIONS:
        raise ValueError(f"action is one of {', '.join(ACTIONS)}")
    if not _MARK.fullmatch(mark):
        raise ValueError("a fresh hex mark is needed")
    clean = "/".join(parts(path))  # relative, no traversal
    if not clean.endswith(LANGUAGES):
        raise ValueError("Python, TypeScript or JavaScript files only")
    # Isolated (-I): the session's PYTHONUSERBASE is the project's, and a .pth there
    # would run at this client's start.
    args = [
        PYTHON,
        "-I",
        CLIENT,
        mark,
        action,
        clean,
        str(max(1, int(line))),
        str(max(1, int(character))),
    ]
    return " ".join(shlex.quote(arg) for arg in args)


def read(stdout: str, mark: str, stderr: str = "") -> dict:
    """The answer after the mark; an error when it is missing (an older runtime image
    says so on stderr: python3 cannot open /lsp_client.py)."""
    lines = stdout.splitlines()
    for index, line in enumerate(lines):
        if line.strip() == mark and index + 1 < len(lines):
            try:
                found = json.loads(lines[index + 1])
            except ValueError:
                break
            return found if isinstance(found, dict) else {"error": "unreadable answer"}
    said = f"{stdout}\n{stderr}"
    if "lsp_client.py" in said and "No such file" in said:
        return {"error": "this runner's image has no language servers yet; upgrade the runner"}
    return {"error": "the language server gave no answer", "output": said.strip()[-500:]}
