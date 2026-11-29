"""GitHub pull requests from a project: import the base branch, commit only what changed
on the base commit with the Git Data API, open a ready-for-review pull request; the
person's token, their connector's or the App's (admins and listed repositories); always
asked; a secret in a changed file refuses."""

import io
import json
import tarfile

import httpx
import pytest
from fastapi import HTTPException

from connectors import secrets as sealed
from security.approvals import ALWAYS_ASK, ApprovalContext, always_ask_tools
from workspace import github
from workspace.store import WorkspaceStore

REPO = "acme/shop"
BASE_SHA = "b" * 40


def tarball(files: dict[str, bytes], *, link: str | None = None) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        top = tarfile.TarInfo("acme-shop-bbbbbbb")
        top.type = tarfile.DIRTYPE
        archive.addfile(top)
        for path, data in files.items():
            info = tarfile.TarInfo(f"acme-shop-bbbbbbb/{path}")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        if link:
            info = tarfile.TarInfo(f"acme-shop-bbbbbbb/{link}")
            info.type = tarfile.SYMTYPE
            info.linkname = "/etc/hostname"
            archive.addfile(info)
    return buffer.getvalue()


BASE = {
    "app.py": b"print('hi')\n",
    "README.md": b"# Shop\n",
    "old.txt": b"remove me\n",
    "run.sh": b"#!/bin/sh\necho run\n",
}


class FakeGitHub:
    """GitHub's REST API and codeload as a mock transport."""

    def __init__(self, *, redirect="https://codeload.github.com/acme/shop/legacy.tar.gz/x"):
        self.calls: list[tuple[str, str, dict]] = []
        self.redirect = redirect
        self.taken_refs: set[str] = set()
        self.auth: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        body = json.loads(request.content) if request.content else {}
        self.calls.append((method, path, body))
        self.auth.append(request.headers.get("authorization", ""))
        if request.url.host == "codeload.github.com":
            return httpx.Response(200, content=tarball(BASE, link="link.txt"))
        if path == f"/repos/{REPO}/commits/main":
            return httpx.Response(200, json={"sha": BASE_SHA})
        if path == f"/repos/{REPO}/git/trees/{BASE_SHA}":
            tree = [
                {"path": p, "type": "blob", "sha": github.blob_sha(d), "mode": "100644"}
                for p, d in BASE.items()
            ]
            tree[-1]["mode"] = "100755"  # run.sh is executable
            return httpx.Response(200, json={"sha": BASE_SHA, "tree": tree, "truncated": False})
        if path == f"/repos/{REPO}/tarball/{BASE_SHA}":
            return httpx.Response(302, headers={"location": self.redirect})
        if path == f"/repos/{REPO}/git/blobs":
            return httpx.Response(201, json={"sha": f"blob{len(self.calls):036d}"})
        if path == f"/repos/{REPO}/git/trees":
            return httpx.Response(201, json={"sha": "t" * 40})
        if path == f"/repos/{REPO}/git/commits":
            return httpx.Response(201, json={"sha": "c" * 40})
        if path == f"/repos/{REPO}/git/refs":
            if body["ref"] in self.taken_refs:
                return httpx.Response(422, json={"message": "Reference already exists"})
            return httpx.Response(201, json={"ref": body["ref"]})
        if path == f"/repos/{REPO}/pulls":
            return httpx.Response(
                201, json={"html_url": f"https://github.com/{REPO}/pull/7", "number": 7}
            )
        if path == f"/repos/{REPO}/installation":
            return httpx.Response(200, json={"id": 42})
        if path == "/app/installations/42/access_tokens":
            return httpx.Response(201, json={"token": "ghs_installation"})
        if path == "/user":
            return httpx.Response(200, json={"login": "alice-gh"})
        return httpx.Response(404, json={"message": "Not Found"})

    def made(self, suffix: str) -> list[dict]:
        return [
            body for method, path, body in self.calls if method == "POST" and path.endswith(suffix)
        ]


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_WORKSPACE_ROOT", str(tmp_path / "projects"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("MIZAN_CONNECTORS_KEY", raising=False)
    for name in ("MIZAN_GITHUB_APP_ID", "MIZAN_GITHUB_APP_PRIVATE_KEY", "MIZAN_GITHUB_APP_REPOS"):
        monkeypatch.delenv(name, raising=False)
    sealed.reset_cache()
    store = WorkspaceStore("alice")
    workspace = store.create("Shop")["id"]
    store.write(workspace, "scratch.txt", "local only\n")
    store.set_github(workspace, github.link({"repo": REPO, "base": "main"}))
    github.save_token("alice", "ghp_" + "a" * 36, "alice-gh")
    yield store, workspace
    sealed.reset_cache()


async def imported(project, fake):
    store, workspace = project
    return await github.import_base(
        "alice", workspace, admin=False, transport=httpx.MockTransport(fake)
    )


@pytest.mark.parametrize("repo", ["acme", "acme/..", "-x/y", "a/b/c", "acme/sh op"])
def test_only_owner_name_repositories(repo):
    with pytest.raises(HTTPException):
        github.valid_repo(repo)


@pytest.mark.parametrize("name", ["../main", "a..b", "-x", "x.lock", "a//b", "x/", "a b"])
def test_only_branch_names_github_takes(name):
    with pytest.raises(HTTPException):
        github.valid_branch(name)


def test_the_token_is_sealed_at_rest(project, tmp_path):
    token, login = github.own_token("alice")
    assert token.startswith("ghp_") and login == "alice-gh"
    [saved] = (tmp_path / "github").iterdir()
    assert "ghp_" not in saved.read_text() and oct(saved.stat().st_mode)[-3:] == "600"
    assert github.forget_token("alice") and github.own_token("alice") == ("", "")


async def test_import_replaces_the_files_with_the_base_branch(project):
    store, workspace = project
    fake = FakeGitHub()
    result = await imported(project, fake)
    assert result["sha"] == BASE_SHA and result["files"] == 4 and result["via"] == "token"
    files = store.files(workspace)
    assert set(files) == set(BASE)  # local-only file gone, symlink never written
    assert files["app.py"] == BASE["app.py"]
    # The token goes to GitHub, never to the download host.
    codeload = [a for (m, p, b), a in zip(fake.calls, fake.auth, strict=True) if "legacy" in p]
    assert codeload == [""]
    assert result["checkpoint_before"] != result["checkpoint"]
    names = [c["message"] for c in store.checkpoints(workspace)]
    assert f"Before importing {REPO}@main" in names


async def test_a_download_elsewhere_is_refused(project):
    with pytest.raises(HTTPException) as refused:
        await imported(project, FakeGitHub(redirect="https://evil.test/x.tar.gz"))
    assert refused.value.status_code == 502


async def test_a_pull_request_commits_only_what_changed(project):
    store, workspace = project
    fake = FakeGitHub()
    await imported(project, fake)
    store.write(workspace, "app.py", "print('hello')\n")
    store.write(workspace, "new.py", "X = 1\n")
    store.delete(workspace, "old.txt")
    found = github.changes("alice", workspace)
    assert (found["added"], found["modified"], found["deleted"]) == (
        ["new.py"],
        ["app.py"],
        ["old.txt"],
    )
    result = await github.pull_request(
        "alice",
        workspace,
        "Say hello",
        "Changes the greeting.",
        admin=False,
        transport=httpx.MockTransport(fake),
    )
    assert result["url"] == f"https://github.com/{REPO}/pull/7" and result["files"] == 3
    assert len(fake.made("/git/blobs")) == 2
    [tree] = fake.made("/git/trees")
    assert tree["base_tree"] == BASE_SHA
    deleted = [e for e in tree["tree"] if e["sha"] is None]
    assert deleted == [{"path": "old.txt", "mode": "100644", "type": "blob", "sha": None}]
    [commit] = fake.made("/git/commits")
    assert commit["parents"] == [BASE_SHA] and commit["message"] == "Say hello"
    [ref] = fake.made("/git/refs")
    assert ref["ref"].startswith("refs/heads/mizan/say-hello-")
    [pull] = fake.made("/pulls")
    assert pull["draft"] is False and pull["base"] == "main"
    assert pull["head"] == result["branch"] and pull["body"].startswith("Changes the greeting.")


async def test_an_executable_keeps_its_mode(project):
    store, workspace = project
    fake = FakeGitHub()
    await imported(project, fake)
    store.write(workspace, "run.sh", "#!/bin/sh\necho changed\n")
    await github.pull_request(
        "alice", workspace, "Change run", admin=False, transport=httpx.MockTransport(fake)
    )
    [tree] = fake.made("/git/trees")
    assert tree["tree"][0]["mode"] == "100755"


async def test_nothing_changed_or_a_secret_opens_nothing(project):
    store, workspace = project
    fake = FakeGitHub()
    await imported(project, fake)
    with pytest.raises(HTTPException) as unchanged:
        await github.pull_request(
            "alice", workspace, "Nothing", admin=False, transport=httpx.MockTransport(fake)
        )
    assert unchanged.value.status_code == 409
    store.write(
        workspace,
        "config.py",
        'AWS_SECRET_ACCESS_KEY = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYzEXAMPLEKEY"\n',
    )
    before = len(fake.calls)
    with pytest.raises(HTTPException) as leaking:
        await github.pull_request(
            "alice", workspace, "Config", admin=False, transport=httpx.MockTransport(fake)
        )
    assert leaking.value.status_code == 422 and "config.py" in leaking.value.detail
    assert len(fake.calls) == before  # GitHub was never called


async def test_a_taken_branch_name(project):
    store, workspace = project
    fake = FakeGitHub()
    await imported(project, fake)
    store.write(workspace, "app.py", "print(1)\n")
    fake.taken_refs.add("refs/heads/feature")
    with pytest.raises(HTTPException) as taken:
        await github.pull_request(
            "alice", workspace, "One", branch="feature", admin=False,
            transport=httpx.MockTransport(fake),
        )  # fmt: skip
    assert taken.value.status_code == 409 and fake.made("/pulls") == []


async def test_a_pull_request_needs_the_import_first(project):
    _store, workspace = project
    with pytest.raises(HTTPException) as first:
        github.changes("alice", workspace)
    assert first.value.status_code == 409 and "Import" in first.value.detail
    assert github.preview("alice", workspace) is None


async def test_the_approval_card_lists_the_files(project):
    store, workspace = project
    await imported(project, FakeGitHub())
    store.write(workspace, ".github/workflows/ci.yml", "on: push\n")
    shown = github.preview("alice", workspace)
    assert shown["diff"].splitlines()[1] == "A .github/workflows/ci.yml"
    assert "GitHub Actions workflows" in shown["diff"] and shown["files"] == 1


def test_a_pull_request_is_asked_every_time():
    assert "workspace_pull_request" in ALWAYS_ASK <= always_ask_tools()
    auto = ApprovalContext("alice", "s", "auto", always={"workspace_pull_request"})
    assert auto.needs_approval("workspace_pull_request")
    unattended = ApprovalContext("alice", "s", "ask", deferred=True)
    assert unattended.needs_approval("workspace_pull_request")


def rsa_key() -> str:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


async def test_credentials_in_order_and_the_app_only_where_allowed(project, monkeypatch):
    fake = FakeGitHub()
    transport = httpx.MockTransport(fake)
    assert (await github.credential("alice", REPO, admin=False, transport=transport))[1] == "token"
    github.forget_token("alice")
    monkeypatch.setattr(github, "connector_token", lambda owner: "gho_connector")
    assert await github.credential("alice", REPO, admin=False, transport=transport) == (
        "gho_connector",
        "connector",
    )
    monkeypatch.setattr(github, "connector_token", lambda owner: "")
    with pytest.raises(HTTPException) as none:
        await github.credential("alice", REPO, admin=False, transport=transport)
    assert none.value.status_code == 403
    monkeypatch.setenv("MIZAN_GITHUB_APP_ID", "123")
    monkeypatch.setenv("MIZAN_GITHUB_APP_PRIVATE_KEY", rsa_key().replace("\n", "\\n"))
    with pytest.raises(HTTPException):  # not an admin, repository not listed
        await github.credential("alice", REPO, admin=False, transport=transport)
    monkeypatch.setenv("MIZAN_GITHUB_APP_REPOS", "acme/*")
    token, source = await github.credential("alice", REPO, admin=False, transport=transport)
    assert (token, source) == ("ghs_installation", "app")
    [asked] = fake.made("/access_tokens")
    assert asked == {
        "repositories": ["shop"],
        "permissions": {"contents": "write", "pull_requests": "write"},
    }
    assert fake.auth[-1].startswith("Bearer ey")  # the App's JWT, never a saved token
    monkeypatch.setenv("MIZAN_GITHUB_APP_REPOS", "")  # an admin needs no listing
    assert await github.credential("bob", REPO, admin=True, transport=transport) == (
        "ghs_installation",
        "app",
    )


def test_a_project_may_pin_its_credential():
    assert github.link({"repo": REPO, "base": "dev", "via": "app"}) == {
        "repo": REPO,
        "base": "dev",
        "via": "app",
    }
    with pytest.raises(HTTPException):
        github.link({"repo": REPO, "via": "password"})


def test_the_tool_is_offered_with_the_projects_tools():
    from skills.builtin.coding_workspace import CodingWorkspaceSkill

    skill = CodingWorkspaceSkill()
    [schema] = [s for s in skill.get_tool_schemas() if s["name"] == "workspace_pull_request"]
    assert schema["input_schema"]["required"] == ["title"]
    assert "workspace_pull_request" in skill.get_tools()


def test_linking_alone_is_a_valid_change(project, tmp_path):
    from api.coding_workspace import WorkspaceUpdate, update_workspace
    from security.auth import TokenPayload

    store, workspace = project
    user = TokenPayload("alice", "Alice", ["user"], 9999999999, 0, "t")
    linked = update_workspace(workspace, WorkspaceUpdate(github={"repo": "acme/web"}), user)
    assert linked["github"] == {"repo": "acme/web", "base": "main"}
    unlinked = update_workspace(workspace, WorkspaceUpdate.model_validate({"github": None}), user)
    assert "github" not in unlinked
    with pytest.raises(ValueError):
        WorkspaceUpdate()


async def test_a_refused_token_never_reads_as_logged_out(project):
    def refuse(request):
        return httpx.Response(401, json={"message": "Bad credentials"})

    with pytest.raises(HTTPException) as refused:
        await github.whoami("ghp_" + "b" * 36, httpx.MockTransport(refuse))
    assert refused.value.status_code == 403


async def test_a_secret_in_the_title_opens_nothing(project):
    store, workspace = project
    fake = FakeGitHub()
    await imported(project, fake)
    store.write(workspace, "app.py", "print(2)\n")
    before = len(fake.calls)
    with pytest.raises(HTTPException) as leaking:
        await github.pull_request(
            "alice", workspace, "Rotate ghp_" + "c" * 36, admin=False,
            transport=httpx.MockTransport(fake),
        )  # fmt: skip
    assert leaking.value.status_code == 422 and "title" in leaking.value.detail
    assert len(fake.calls) == before
