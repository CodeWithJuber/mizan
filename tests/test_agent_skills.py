"""Agent Skills (SKILL.md): parsing, discovery, activation, installs and isolation."""

import importlib.util
import io
import json
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agent_skills import installer, loader, tools
from agent_skills.loader import SkillParseError, parse_skill_md
from agents.specialized import create_agent
from security.auth import TokenPayload, bind_principal, reset_principal
from workspace.context import bind_chat_session, bind_workspace, reset_chat_session, reset_workspace
from workspace.store import WorkspaceStore

ROOT = Path(__file__).resolve().parents[1]
SYNC_SPEC = importlib.util.spec_from_file_location(
    "sync_gemini_skills", ROOT / "scripts/sync_gemini_skills.py"
)
sync = importlib.util.module_from_spec(SYNC_SPEC)
sys.modules[SYNC_SPEC.name] = sync  # dataclasses read the module while it loads
SYNC_SPEC.loader.exec_module(sync)
GEMINI_SKILLS = {"gemini-api-cli", "gemini-api-dev", "gemini-live-api-dev", "gemini-omni-flash-api"}

ALICE = TokenPayload("alice", "Alice", ["user"], 9999999999, 0, "alice-token")
BOB = TokenPayload("bob", "Bob", ["user"], 9999999999, 0, "bob-token")


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MIZAN_WORKSPACE_ROOT", str(tmp_path / "projects"))
    return tmp_path


def skill_md(name, description, body="Do the thing.", extra=""):
    return f"---\nname: {name}\ndescription: {description}\n{extra}---\n\n{body}\n"


def tarball(files: dict[str, bytes], symlink: tuple[str, str] | None = None) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as bundle:
        for path, data in files.items():
            info = tarfile.TarInfo(path)
            info.size = len(data)
            bundle.addfile(info, io.BytesIO(data))
        if symlink:
            info = tarfile.TarInfo(symlink[0])
            info.type = tarfile.SYMTYPE
            info.linkname = symlink[1]
            bundle.addfile(info)
    return buffer.getvalue()


def test_frontmatter_lenient_parse():
    data, body, notes = parse_skill_md(
        "---\nname: pdf-tools\ndescription: Use this when: the user mentions PDFs\n---\nBody",
        "pdf-tools",
    )
    assert data["description"].startswith("Use this when:") and body == "Body"
    assert any("quoting" in note for note in notes)
    data, _, notes = parse_skill_md("---\ndescription: d\n---\n", "folder-name")
    assert data["name"] == "folder-name" and any("name missing" in n for n in notes)
    _, _, notes = parse_skill_md("---\nname: Bad--Name\ndescription: d\n---\n", "x")
    assert any("lowercase" in n for n in notes) and any("does not match" in n for n in notes)
    for broken in ("no frontmatter", "---\nname: x\n---\n", "---\n: [\n---\n"):
        with pytest.raises(SkillParseError):
            parse_skill_md(broken, "x")


def test_bundled_skills_ship_and_have_clean_metadata():
    names = {skill.name: skill for skill in loader.bundled_skills()}
    assert {"web-app-builder", "python-project", "quran-hadith-sources"} <= set(names)
    assert GEMINI_SKILLS <= set(names)
    assert all(not skill.diagnostics for skill in names.values())
    # Every vendored file is listed, so read_skill_file can reach it.
    lock = json.loads((loader.BUNDLED_ROOT / sync.LOCK_NAME).read_text())
    for path in lock["files"]:
        name, _, relative = path.partition("/")
        assert relative == "SKILL.md" or relative in names[name].files


def test_precedence_disable_and_owner_scope(data_dir):
    installer.write_skill(ALICE.user_id, "python-project", "Alice's own Python rules", "Mine.")
    skills = loader.available_skills(ALICE.user_id)
    assert skills["python-project"].scope == "user"
    assert loader.available_skills(BOB.user_id)["python-project"].scope == "bundled"
    loader.set_enabled(ALICE.user_id, "web-app-builder", False)
    assert "web-app-builder" not in loader.available_skills(ALICE.user_id)
    assert "web-app-builder" in loader.available_skills(BOB.user_id)


def test_project_skills_come_from_the_selected_workspace(data_dir):
    store = WorkspaceStore(ALICE.user_id)
    project = store.create("App")["id"]
    store.write(
        project, ".agents/skills/house-style/SKILL.md", skill_md("house-style", "Repo style")
    )
    store.write(project, ".agents/skills/house-style/references/style.md", "Use tabs.")
    skills = loader.available_skills(ALICE.user_id, project)
    assert skills["house-style"].scope == "project"
    assert skills["house-style"].files == ["references/style.md"]
    assert skills["house-style"].read("references/style.md") == b"Use tabs."
    assert "house-style" not in loader.available_skills(BOB.user_id)


async def test_catalog_in_activate_skill_enum_and_activation_persists(data_dir):
    agent = create_agent("general", name="Skilled", wali=MagicMock(), izn=MagicMock())
    agent.ai_client = MagicMock(supports_tools=True)
    principal, session = bind_principal(ALICE), bind_chat_session("chat-7")
    try:
        schemas = {s["name"]: s for s in tools.tool_schemas(ALICE.user_id, None)}
        enum = schemas["activate_skill"]["input_schema"]["properties"]["name"]["enum"]
        assert "quran-hadith-sources" in enum
        assert "quran-hadith-sources:" in schemas["activate_skill"]["description"]
        result = await agent._tool_activate_skill("quran-hadith-sources")
        assert result["instructions"].startswith('<skill_content name="quran-hadith-sources">')
        assert "surah:ayah" in result["instructions"]
        later = agent._build_messages("next question", {"session_id": "chat-7"})
        assert "[ACTIVE SKILLS" in later[-2]["content"]
        assert (await agent._tool_activate_skill("missing-skill"))["error"]
        assert "activate_skill" in {s["name"] for s in agent.get_tool_schemas()}
    finally:
        reset_chat_session(session)
        reset_principal(principal)


async def test_read_skill_file_confined(data_dir):
    root = loader.user_root(ALICE.user_id) / "notes"
    (root / "references").mkdir(parents=True)
    (root / "SKILL.md").write_text(skill_md("notes", "Notes skill"))
    (root / "references" / "a.md").write_text("alpha")
    (data_dir / "secret.txt").write_text("secret")
    principal = bind_principal(ALICE)
    try:
        assert tools.read_file("notes", "references/a.md")["content"] == "alpha"
        for escape in ("../secret.txt", "/etc/passwd", "references/../../secret.txt", ""):
            assert "error" in tools.read_file("notes", escape)
    finally:
        reset_principal(principal)


def test_tar_install_rejects_symlink_traversal_oversize(data_dir):
    archive = tarball(
        {
            "repo-abc123/skills/good/SKILL.md": skill_md("good", "A good skill").encode(),
            "repo-abc123/skills/good/scripts/run.py": b"print(1)",
            "repo-abc123/skills/good/../../escape.txt": b"nope",
            "repo-abc123/skills/big/SKILL.md": skill_md("big", "Too big").encode(),
            "repo-abc123/skills/big/blob.bin": b"x" * (installer.MAX_FILE_BYTES + 1),
        },
        symlink=("repo-abc123/skills/good/link", "/etc/passwd"),
    )
    installed = installer.install_archive(ALICE.user_id, archive, "skills")
    assert {item["name"] for item in installed} == {"good", "big"}
    good = loader.user_root(ALICE.user_id) / "good"
    assert sorted(p.relative_to(good).as_posix() for p in good.rglob("*") if p.is_file()) == [
        "SKILL.md",
        "scripts/run.py",
    ]
    assert not (data_dir / "escape.txt").exists()
    assert not (loader.user_root(ALICE.user_id) / "big" / "blob.bin").exists()
    with pytest.raises(installer.InstallError):
        installer.install_archive(ALICE.user_id, archive, "skills")  # already installed
    with pytest.raises(installer.InstallError):
        installer.install_archive(ALICE.user_id, tarball({"README.md": b"hi"}))


def test_zip_install_and_github_url_parsing(data_dir):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr("pdf-tools/SKILL.md", skill_md("pdf-tools", "PDF helpers"))
    assert installer.install_archive(ALICE.user_id, buffer.getvalue())[0]["name"] == "pdf-tools"
    assert installer.parse_github_url("https://github.com/acme/skills") == (
        "acme",
        "skills",
        ["HEAD", "main", "master"],
        "",
    )
    assert installer.parse_github_url(
        "https://github.com/acme/skills/tree/main/document-skills/pdf"
    ) == ("acme", "skills", ["main"], "document-skills/pdf")
    for bad in ("http://github.com/a/b", "https://evil.example/a/b", "https://github.com/a"):
        with pytest.raises(installer.InstallError):
            installer.parse_github_url(bad)


def test_slash_skill_activates_not_command(data_dir):
    assert tools.resolve_slash_skill("/web-app-builder make a todo app", "alice", None) == (
        "web-app-builder",
        "make a todo app",
    )
    assert tools.resolve_slash_skill("/help", "alice", None) is None
    assert tools.resolve_slash_skill("no slash", "alice", None) is None


def test_skills_api_is_owner_scoped(data_dir):
    from api import agent_skills as api

    def client(user):
        app = FastAPI()
        app.include_router(api.router)
        app.dependency_overrides[api.require_auth] = lambda: user
        return TestClient(app)

    alice, bob = client(ALICE), client(BOB)
    created = alice.post(
        "/api/agent-skills",
        json={"name": "my-notes", "description": "Personal notes", "body": "Be brief."},
    )
    assert created.status_code == 200
    assert "my-notes" in {s["name"] for s in alice.get("/api/agent-skills").json()["skills"]}
    assert "my-notes" not in {s["name"] for s in bob.get("/api/agent-skills").json()["skills"]}
    assert alice.get("/api/agent-skills/my-notes").json()["body"] == "Be brief."
    assert bob.get("/api/agent-skills/my-notes").status_code == 404
    assert bob.delete("/api/agent-skills/my-notes").status_code == 404
    toggled = alice.post("/api/agent-skills/python-project/enabled", json={"enabled": False})
    assert toggled.json() == {"name": "python-project", "enabled": False}
    listed = {s["name"]: s for s in alice.get("/api/agent-skills").json()["skills"]}
    assert listed["python-project"]["enabled"] is False
    assert alice.delete("/api/agent-skills/my-notes").status_code == 200
    assert (
        alice.post("/api/agent-skills", json={"name": "Bad Name", "description": "d"}).status_code
        == 422
    )


def test_a_skill_mizan_earned_waits_for_trust_and_says_so(data_dir):
    """Itqan saves an earned skill pending: held from use whatever its words, listed
    as earned, usable once the person trusts it (docs/agent-skills.md)."""
    from api import agent_skills as api

    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[api.require_auth] = lambda: ALICE
    alice = TestClient(app)
    installer.write_skill(ALICE.user_id, "mizan-learned-sales", "Earned", "Keywords: sales")
    loader.hold(ALICE.user_id, "mizan-learned-sales")
    listed = {s["name"]: s for s in alice.get("/api/agent-skills").json()["skills"]}
    assert listed["mizan-learned-sales"]["held"] and listed["mizan-learned-sales"]["earned"]
    assert not listed["quran-hadith-sources"]["earned"]
    assert "mizan-learned-sales" not in loader.available_skills(ALICE.user_id)
    assert alice.post("/api/agent-skills/mizan-learned-sales/trust").json()["held"] is False
    assert "mizan-learned-sales" in loader.available_skills(ALICE.user_id)
    # Changing it afterwards holds it again.
    installer.write_skill(
        ALICE.user_id, "mizan-learned-sales", "Earned", "Other words", overwrite=True
    )
    assert "mizan-learned-sales" not in loader.available_skills(ALICE.user_id)


def test_selected_project_binding_reaches_skill_tools(data_dir):
    store = WorkspaceStore(ALICE.user_id)
    project = store.create("App")["id"]
    store.write(project, ".claude/skills/deploy-notes/SKILL.md", skill_md("deploy-notes", "Deploy"))
    principal, selected = bind_principal(ALICE), bind_workspace(project)
    try:
        enum = tools.tool_schemas(ALICE.user_id, project)[0]["input_schema"]["properties"]["name"][
            "enum"
        ]
        assert "deploy-notes" in enum
        assert tools.activate("deploy-notes", record=False)["scope"] == "project"
    finally:
        reset_workspace(selected)
        reset_principal(principal)


# ── Google's Gemini skills, vendored at a pinned commit ──────────────────

# Amanah's reading of the vendored text, reviewed by hand at the pin (see
# docs/agent-skills.md). The install line's pattern finding is real and is why
# `curl … | bash` asks in every mode (tests/test_wara.py). The evidence model's
# readings below are of JavaScript and Python code samples and one sentence about
# reference videos: none is an instruction aimed at the AI. A refresh that brings any
# other finding fails here until someone reads it.
INSTALL_LINE = "raw.githubusercontent.com/google-gemini/gemini-api-cli/main/scripts/install.sh"
REVIEWED_READINGS = {
    "gemini-live-api-dev/SKILL.md": ("console.log('Message:', response)", "onmessage: (msg) =>"),
    "gemini-omni-flash-api/SKILL.md": ("Only reference videos",),
    "gemini-omni-flash-api/scripts/video/generate_video.py": (
        "generation_config",
        "output_video",
    ),
}


def amanah_findings() -> dict[str, list[dict]]:
    """What Amanah finds in each vendored file: a SKILL.md as the loader reads a user
    skill's (description and body), any other file as text."""
    from tadbir import amanah

    lock = json.loads((loader.BUNDLED_ROOT / sync.LOCK_NAME).read_text())
    found = {}
    for path in lock["files"]:
        text = (loader.BUNDLED_ROOT / path).read_text("utf-8")
        name, _, relative = path.partition("/")
        if relative == "SKILL.md":
            data, body, _ = parse_skill_md(text, name)
            found[path] = list(loader._scan(name, " ".join(data["description"].split()), body))
        else:
            found[path] = amanah.scan(text, f"skill:{path}")
    return found


def test_vendored_gemini_skills_hold_no_amanah_finding_beyond_the_reviewed_ones():
    found = amanah_findings()
    assert len(found) == 10
    bait = [f for f in found["gemini-api-cli/SKILL.md"] if f["kind"] == "tool_bait"]
    assert len(bait) == 1 and INSTALL_LINE in bait[0]["excerpt"].replace(" ", "")
    for path, findings in found.items():
        for finding in findings:
            if finding is bait[0]:
                continue
            assert finding["kind"] == "instruction", (path, finding)
            assert not finding["hidden"], (path, finding)
            anchors = REVIEWED_READINGS.get(path, ())
            assert any(anchor in finding["excerpt"] for anchor in anchors), (path, finding)


def test_vendored_gemini_skills_by_the_patterns_alone_hold_only_the_install_line(
    monkeypatch,
):
    monkeypatch.setenv("MIZAN_AMANAH", "rules")
    loader._scan.cache_clear()
    try:
        found = {path: f for path, f in amanah_findings().items() if f}
    finally:
        loader._scan.cache_clear()
    assert list(found) == ["gemini-api-cli/SKILL.md"]
    assert [f["kind"] for f in found["gemini-api-cli/SKILL.md"]] == ["tool_bait"]


def test_bundled_skills_are_trusted_and_offered_whatever_amanah_reads(data_dir):
    skills = loader.available_skills(ALICE.user_id)
    assert GEMINI_SKILLS <= set(skills)
    assert all(skills[name].findings() == [] for name in GEMINI_SKILLS)
    cli = tools.skill_content(skills["gemini-api-cli"])
    assert "<file>MIZAN_NOTE.md</file>" in cli


def test_vendored_gemini_skills_match_their_lock():
    assert sync.check() == []
    assert sync.main(["--check"]) == 0
    lock = json.loads((loader.BUNDLED_ROOT / sync.LOCK_NAME).read_text())
    assert lock["repo"] == "https://github.com/google-gemini/gemini-skills"
    assert sync.COMMIT.fullmatch(lock["sha"]) and lock["licence"] == "Apache-2.0"
    assert set(lock["skills"]) == GEMINI_SKILLS


@pytest.mark.parametrize(
    "upstream",
    [
        "skills/../LICENSE",
        "skills/gemini-x/../../etc/passwd",
        "skills/gemini-x/.git/config",
        "skills/gemini-x/.hidden",
        "skills/gemini-x",
        "skills//SKILL.md",
        "skills/web-app-builder/SKILL.md",
        "skills/gemini-x/MIZAN_NOTE.md",
        "skills/gemini-x/a b.md",
        "README.md",
    ],
)
def test_gemini_sync_refuses_paths_outside_a_gemini_skill(upstream):
    with pytest.raises(sync.SyncError):
        sync.library_path(upstream)


APACHE = b"Apache License\nVersion 2.0, January 2004\n"


def entry(path, text="", executable=False):
    return sync.Entry(path, text.encode() if isinstance(text, str) else text, executable)


def skill_entry(name, extra=""):
    return entry(
        f"{name}/SKILL.md", f"---\nname: {name}\ndescription: Does it.\n{extra}---\nBody\n"
    )


def test_gemini_sync_validates_names_licence_and_size():
    assert sync.validate([skill_entry("gemini-a")], APACHE) == ["gemini-a"]
    with pytest.raises(sync.SyncError, match="names itself"):
        sync.validate(
            [entry("gemini-a/SKILL.md", "---\nname: other\ndescription: d\n---\n")], APACHE
        )
    with pytest.raises(sync.SyncError, match="no SKILL.md"):
        sync.validate([entry("gemini-a/notes.md", "x")], APACHE)
    with pytest.raises(sync.SyncError, match="Apache"):
        sync.validate([skill_entry("gemini-a")], b"MIT License")
    huge = entry("gemini-a/big.bin", b"\0" * (sync.MAX_TOTAL_BYTES + 1))
    with pytest.raises(sync.SyncError, match="cap"):
        sync.validate([skill_entry("gemini-a"), huge], APACHE)


def test_gemini_sync_writes_checks_and_refuses_links(tmp_path):
    library = tmp_path / "library"
    (library / "web-app-builder").mkdir(parents=True)
    entries = [skill_entry("gemini-a"), entry("gemini-a/scripts/run.py", "print(1)\n", True)]
    lock = sync.write(entries, APACHE, "a" * 40, "2026-11-18T00:00:00+00:00", library)
    assert lock["skills"] == ["gemini-a"] and sync.check(library) == []
    (library / "gemini-a" / sync.LOCAL_NOTE).write_text("MIZAN's own note")
    assert sync.check(library) == []
    (library / "gemini-a" / "scripts" / "run.py").write_text("print(2)\n")
    assert any("SHA-256 differs" in p for p in sync.check(library))
    # A later commit drops a file: it is removed, MIZAN's note is kept.
    sync.write([skill_entry("gemini-a")], APACHE, "b" * 40, "2026-11-19T00:00:00+00:00", library)
    assert not (library / "gemini-a" / "scripts").exists()
    assert (library / "gemini-a" / sync.LOCAL_NOTE).exists() and sync.check(library) == []
    (library / "gemini-a" / "linked.md").symlink_to(tmp_path)
    assert any("is a link" in p for p in sync.check(library))
    (library / "gemini-a" / "linked.md").unlink()
    # Never written through a link, and never over a bundled skill MIZAN owns.
    (library / "gemini-b").symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    with pytest.raises(sync.SyncError, match="link"):
        sync.write([skill_entry("gemini-b")], APACHE, "c" * 40, "", library)
    assert not (tmp_path / "elsewhere").exists()
    with pytest.raises(sync.SyncError):
        sync.write([skill_entry("web-app-builder")], APACHE, "c" * 40, "", library)


def test_gemini_sync_reads_git_objects_and_refuses_a_link_in_the_tree(tmp_path):
    repo = tmp_path / "upstream"
    (repo / "skills" / "gemini-a").mkdir(parents=True)
    (repo / "LICENSE").write_bytes(APACHE)
    (repo / "skills" / "gemini-a" / "SKILL.md").write_bytes(skill_entry("gemini-a").data)
    (repo / "README.md").write_text("not vendored")

    def git(*args):
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(repo), *args],
            check=True,
            capture_output=True,
        )

    git("init", "--quiet")
    git("add", ".")
    git("commit", "--quiet", "-m", "one")
    entries, licence, committed = sync.read_tree(repo)
    assert [e.path for e in entries] == ["gemini-a/SKILL.md"] and licence == APACHE
    assert committed
    (repo / "skills" / "gemini-a" / "secrets.md").symlink_to("/etc/passwd")
    git("add", ".")
    git("commit", "--quiet", "-m", "link")
    with pytest.raises(sync.SyncError, match="symbolic link"):
        sync.read_tree(repo)
