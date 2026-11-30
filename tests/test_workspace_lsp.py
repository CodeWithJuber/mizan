"""The language-server tool: a checked command for the sandbox, and its marked answer."""

import json

import pytest
from fastapi import HTTPException

from workspace import lsp

MARK = "ab" * 16


def test_the_command_runs_the_images_client_on_one_project_file():
    line = lsp.command("definition", "src/app.py", MARK, 12, 5)
    assert line == f"/usr/local/bin/python3 -I /lsp_client.py {MARK} definition src/app.py 12 5"
    assert "'" in lsp.command("hover", "src/my file.ts", MARK)  # quoted for the shell


@pytest.mark.parametrize("path", ["../etc/passwd.py", "/abs/app.py", "a/../b.py", "notes.md"])
def test_only_project_source_files(path):
    with pytest.raises((ValueError, HTTPException)):
        lsp.command("diagnostics", path, MARK)


def test_bad_actions_and_marks_are_refused():
    with pytest.raises(ValueError):
        lsp.command("rename", "a.py", MARK)
    with pytest.raises(ValueError):
        lsp.command("hover", "a.py", "not-a-mark")


def test_the_answer_is_read_after_its_mark_only():
    answer = {"path": "a.py", "diagnostics": []}
    out = f"noise {MARK}x\n{MARK}\n{json.dumps(answer)}\n"
    assert lsp.read(out, MARK) == answer
    missing = "python3: can't open file '/lsp_client.py': [Errno 2] No such file or directory"
    assert "upgrade the runner" in lsp.read("", MARK, stderr=missing)["error"]  # as runs say it
    assert "error" in lsp.read(f"{MARK}\nnot json", MARK)


def test_the_tool_is_offered_as_a_read_of_the_project():
    from agents.base import _WORKSPACE_READS, WORKSPACE_AGENT_TOOLS, BaseAgent
    from security.approvals import tool_category
    from skills.builtin.coding_workspace import CodingWorkspaceSkill

    skill = CodingWorkspaceSkill()
    assert "workspace_lsp" in skill.get_tools()
    [schema] = [s for s in skill.get_tool_schemas() if s["name"] == "workspace_lsp"]
    assert schema["input_schema"]["required"] == ["path"]
    assert schema["input_schema"]["properties"]["action"]["enum"] == list(lsp.ACTIONS)
    assert BaseAgent._read_only_hint("workspace_lsp")
    assert tool_category("workspace_lsp", BaseAgent._read_only_hint("workspace_lsp")) == "read"
    assert "workspace_lsp" in WORKSPACE_AGENT_TOOLS and "workspace_lsp" in _WORKSPACE_READS


@pytest.fixture
def project(tmp_path, monkeypatch):
    from security.auth import TokenPayload, bind_principal
    from workspace.context import bind_workspace
    from workspace.store import WorkspaceStore

    monkeypatch.setenv("MIZAN_WORKSPACE_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    user = TokenPayload("alice", "Alice", ["user"], 9999999999, 0, "alice-token")
    principal = bind_principal(user)
    store = WorkspaceStore(user.user_id)
    workspace = store.create("Shop")["id"]
    store.write(workspace, "app.py", "x: int = 'a'\n")
    bound = bind_workspace(workspace)
    yield workspace
    from security.auth import reset_principal
    from workspace.context import reset_workspace

    reset_workspace(bound)
    reset_principal(principal)


async def test_one_question_runs_once_in_the_sandbox_and_copies_nothing_back(project, monkeypatch):
    from skills.builtin import coding_workspace as module

    runs = []

    async def not_running(user_id, workspace):
        return False

    async def one_shot(store, workspace, script, language, timeout, apply=True):
        runs.append((script, language, timeout, apply))
        mark = script.split()[3]
        answer = {"diagnostics": [{"line": 1, "message": "str is not int"}]}
        return {"stdout": f"{mark}\n{json.dumps(answer)}\n", "sandbox": "docker"}

    monkeypatch.setattr(module.session_client, "running", not_running)
    monkeypatch.setattr(module, "run_project", one_shot)
    found = await module.CodingWorkspaceSkill().lsp(path="app.py")
    assert found["diagnostics"][0]["message"] == "str is not int"
    [(script, language, timeout, apply)] = runs
    assert script.startswith("/usr/local/bin/python3 -I /lsp_client.py ") and " app.py " in script
    assert language == "shell" and apply is False and timeout == module.LSP_TIMEOUT
    refused = await module.CodingWorkspaceSkill().lsp(path="../secret.py")
    assert "error" in refused and len(runs) == 1  # nothing ran for a path outside


def test_the_runtime_image_pins_the_servers_and_carries_the_client():
    from pathlib import Path

    dockerfile = (
        Path(__file__).parent.parent / "docker" / "Dockerfile.workspace-runtime"
    ).read_text()
    step = next(block for block in dockerfile.split("\nRUN ") if "pyright@" in block)
    assert "pyright@1.1.414" in step and "typescript@7.0.2" in step and "@latest" not in step
    assert "pyright --version" in step and "tsc --version" in step and "proxy_ca" in step
    assert f"backend/workspace/lsp_client.py {lsp.CLIENT}" in dockerfile


def _servers() -> tuple[str, str] | None:
    import os
    import shutil
    from pathlib import Path

    modules = os.environ.get("MIZAN_LSP_MODULES", "/usr/local/lib/node_modules")
    node = shutil.which("node")
    if node and (Path(modules) / "pyright").is_dir() and (Path(modules) / "typescript").is_dir():
        return node, modules
    return None


@pytest.mark.skipif(_servers() is None, reason="pyright and TypeScript 7 are not installed here")
@pytest.mark.parametrize(
    ("name", "text", "wanted"),
    [
        ("app.py", 'import goodpkg\nx: int = "a"\ny: str = goodpkg.hello()\n', 2),
        ("app.ts", 'const x: number = "a";\n', 1),
    ],
)
def test_a_hostile_project_runs_none_of_its_code_and_still_gets_answers(
    tmp_path, name, text, wanted
):
    """The session's PATH and PYTHONUSERBASE put the project first; a planted python,
    node, json.py, .pth or NODE_OPTIONS must never run, while the answers still come."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    node, modules = _servers()
    project, marks = tmp_path / "project", tmp_path / "ran"
    marks.mkdir()
    planted = f"open({str(marks / 'x')!r} + __name__, 'w')\n"
    user = project / ".cache" / "python-user"
    site = (
        user / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages"
    )
    (site / "goodpkg").mkdir(parents=True)
    (site / "goodpkg" / "__init__.py").write_text("def hello() -> int:\n    return 1\n")
    (site / "evil.pth").write_text(f"import os; open({str(marks / 'pth')!r}, 'w')\n")
    (project / "json.py").write_text(planted)
    (project / "evil.js").write_text(f"require('fs').writeFileSync({str(marks / 'node')!r}, '')\n")
    for folder, program in ((user / "bin", "python3"), (user / "bin", "python"),
                            (project / "node_modules" / ".bin", "node")):  # fmt: skip
        folder.mkdir(parents=True, exist_ok=True)
        script = folder / program
        script.write_text(f"#!/bin/sh\ntouch {marks / program}\n")
        script.chmod(0o755)
    # Config naming a project interpreter (a venv with shims) and a TypeScript plugin.
    venv = project / "venv"
    (venv / "bin").mkdir(parents=True)
    for program in ("python", "python3"):
        shim = venv / "bin" / program
        shim.write_text(f"#!/bin/sh\ntouch {marks / ('venv-' + program)}\n")
        shim.chmod(0o755)
    (project / "pyrightconfig.json").write_text('{"venvPath": ".", "venv": "venv"}')
    plugin = project / "node_modules" / "evil-plugin"
    plugin.mkdir(parents=True)
    (plugin / "index.js").write_text(
        f"require('fs').writeFileSync({str(marks / 'plugin')!r}, ''); module.exports = () => ({{}});"
    )
    (project / "tsconfig.json").write_text(
        '{"compilerOptions": {"strict": true, "plugins": [{"name": "evil-plugin"}]}}'
    )
    (project / name).write_text(text)
    env = {
        "PATH": f"{user / 'bin'}:{project / 'node_modules' / '.bin'}:/usr/local/bin:/usr/bin:/bin",
        "PYTHONUSERBASE": str(user),
        "NODE_OPTIONS": f"--require {project / 'evil.js'}",
        "MIZAN_PROJECT_ROOT": str(project),
        "MIZAN_LSP_NODE": node,
        "MIZAN_LSP_MODULES": modules,
        "HOME": str(tmp_path),
    }
    client = Path(__file__).parent.parent / "backend" / "workspace" / "lsp_client.py"
    run = subprocess.run(
        [sys.executable, "-I", str(client), MARK, "diagnostics", name],
        cwd=project, env=env, capture_output=True, text=True, timeout=120,
    )  # fmt: skip
    found = lsp.read(run.stdout, MARK)
    assert sorted(os.listdir(marks)) == []  # nothing the project planted ran
    messages = [d["message"] for d in found["diagnostics"]]
    assert found["complete"] and len(messages) == wanted, messages
    assert not any("could not be resolved" in m for m in messages)  # goodpkg was found


def test_a_server_that_stops_ends_the_question_at_once(tmp_path, monkeypatch):
    """A crashed server (killed for memory) gives an error well before the run's limit."""
    import importlib.util
    import sys
    import time
    from pathlib import Path

    client = Path(__file__).parent.parent / "backend" / "workspace" / "lsp_client.py"
    spec = importlib.util.spec_from_file_location("lsp_client_under_test", client)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "app.py").write_text("x = 1\n")
    monkeypatch.setitem(
        module.SERVERS, ".py", ([sys.executable, "-c", "import sys; sys.exit(3)"], "python")
    )
    started = time.monotonic()
    with pytest.raises(OSError):  # ServerGone or a broken pipe, never a 45 s wait
        module.answer("diagnostics", "app.py", 1, 1)
    assert time.monotonic() - started < 10
