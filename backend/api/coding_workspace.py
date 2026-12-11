"""Owner-scoped coding projects and an honest isolation/hardware capability API."""

from __future__ import annotations

import asyncio
import base64
import logging
import os
import shutil
from pathlib import Path
from typing import Literal, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from api.artifacts import create_artifact, get_artifact, require_auth, validate_image
from security.auth import TokenPayload
from workspace import session_client
from workspace.context import refuse_if_busy
from workspace.execution import capabilities, run_project
from workspace.store import MAX_FILES, MAX_PROTECTED, MAX_RULES, WorkspaceStore

logger = logging.getLogger("mizan.workspaces")

router = APIRouter(prefix="/api/workspaces", tags=["coding workspaces"])


def require_editor(user: TokenPayload = Depends(require_auth)) -> TokenPayload:
    if not user.has_min_role("user"):
        raise HTTPException(403, "Project editing requires the user or administrator role")
    return user


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class FileWrite(BaseModel):
    path: str = Field(min_length=1, max_length=512)
    content: str = Field(max_length=1024 * 1024)
    expected_sha256: str | None = Field(default=None, max_length=64)


class FilePath(BaseModel):
    path: str = Field(min_length=1, max_length=512)


class FileRename(FilePath):
    new_path: str = Field(min_length=1, max_length=512)


class RunRequest(BaseModel):
    command: str = Field(min_length=1, max_length=10000)
    language: Literal["python", "javascript", "shell"] = "shell"
    timeout_s: int = Field(default=30, ge=1, le=120)


class CheckpointCreate(BaseModel):
    message: str = Field(default="Project checkpoint", min_length=1, max_length=200)


class CheckpointRestore(BaseModel):
    # Only these files (a path the checkpoint lacks is deleted); none means the whole project.
    paths: list[str] | None = Field(default=None, max_length=MAX_FILES)


class ProjectRule(BaseModel):
    """allow / ask / deny a tool (a name pattern such as ``workspace_run`` or ``mcp__*``)
    for commands or paths matching ``match`` (``*`` crosses ``/``)."""

    effect: Literal["allow", "ask", "deny"]
    tool: str = Field(min_length=1, max_length=100)
    match: str = Field(default="*", min_length=1, max_length=200)


class GitHubLink(BaseModel):
    """The GitHub repository a project proposes its changes to (docs/coding-workspaces.md)."""

    repo: str = Field(min_length=3, max_length=140)
    base: str = Field(default="main", min_length=1, max_length=200)
    # Which credential to use; none: the person's token, then their connector, then the App.
    via: Literal["token", "connector", "app"] | None = None


class ProjectDefaults(BaseModel):
    """What a chat turn on the project uses when its message names none (no agent: the
    web app always sends the chat's own). A part left out is the agent's own again."""

    model_config = ConfigDict(extra="forbid")

    model: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,199}$")
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None
    permission_mode: Literal["auto", "auto_edits", "ask", "plan"] | None = None


class WorkspaceUpdate(BaseModel):
    """A new name, goal, the project's protected paths (an empty list protects nothing),
    its rules (an empty list leaves every call to the permission mode), its defaults for a
    chat turn and/or its cap per run in US dollars (null clears it)."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    # Niyyah: what the project is for; "" clears it (the chat's first request is the goal).
    goal: str | None = Field(default=None, max_length=1000)
    protected_paths: list[str] | None = Field(default=None, max_length=MAX_PROTECTED)
    rules: list[ProjectRule] | None = Field(default=None, max_length=MAX_RULES)
    # The project's repository; null unlinks it (leaving it out changes nothing).
    github: GitHubLink | None = None
    defaults: ProjectDefaults | None = None
    run_usd: float | None = Field(default=None, ge=0.01, le=100)

    def changed(self) -> list[str]:
        """The fields this update changes: a null name, goal, list or rule set changes
        nothing; github, defaults and run_usd change when sent, even as null."""
        kept: list[str] = [
            key
            for key in ("name", "goal", "protected_paths", "rules")
            if getattr(self, key) is not None
        ]
        sent: list[str] = [
            key for key in ("github", "defaults", "run_usd") if key in self.model_fields_set
        ]
        return sorted(kept + sent)

    @model_validator(mode="after")
    def one_change(self) -> WorkspaceUpdate:
        if not self.changed():
            raise ValueError(
                "Send a name, a goal, protected_paths, rules, github, defaults or run_usd"
            )
        return self


class RuleTest(BaseModel):
    """Would this call be allowed, asked or denied by rule? ``rules`` tries rules before
    they are saved; without them the project's saved rules answer."""

    tool: str = Field(min_length=1, max_length=100)
    command: str | None = Field(default=None, max_length=4000)
    path: str | None = Field(default=None, max_length=500)
    rules: list[ProjectRule] | None = Field(default=None, max_length=MAX_RULES)


class ArtifactPublish(FilePath):
    session_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    title: str | None = Field(default=None, min_length=1, max_length=200)


def publish_artifact(
    store: WorkspaceStore,
    workspace_id: str,
    *,
    user_id: str,
    path: str,
    session_id: str,
    title: str | None = None,
) -> dict:
    suffix = Path(path).suffix.lower()
    language = {
        ".py": "python",
        ".js": "javascript",
        ".ts": "typescript",
        ".tsx": "tsx",
        ".jsx": "jsx",
        ".css": "css",
        ".json": "json",
        ".sh": "bash",
    }.get(suffix)
    if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
        data = store.read_bytes(workspace_id, path)
        mime = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
        }[suffix]
        content = f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"
        validate_image(content)
        kind = "image"
    else:
        content = store.read(workspace_id, path)["content"]
        kind = (
            "html"
            if suffix in {".html", ".htm"}
            else "markdown"
            if suffix in {".md", ".txt"}
            else "code"
        )
    if not content or len(content) > 500000:
        raise HTTPException(413, "Artifact content must be 1..500000 characters")
    created = create_artifact(
        user_id=user_id,
        session_id=session_id,
        title=title or Path(path).name,
        kind=kind,
        content=content,
        language=language,
    )
    return {"artifact": get_artifact(user_id=user_id, artifact_id=created["id"])}


@router.get("")
async def list_workspaces(user: TokenPayload = Depends(require_auth)) -> dict:
    return {
        "workspaces": WorkspaceStore(user.user_id).list(),
        "capabilities": await capabilities(admin=user.has_role("admin")),
    }


@router.post("", status_code=201)
def create_workspace(body: WorkspaceCreate, user: TokenPayload = Depends(require_editor)) -> dict:
    return cast(dict, WorkspaceStore(user.user_id).create(body.name))


@router.patch("/{workspace_id}")
def update_workspace(
    workspace_id: str, body: WorkspaceUpdate, user: TokenPayload = Depends(require_editor)
) -> dict:
    """Rename a project, set its goal (Niyyah: each run's work is read against it), its
    protected paths (a change the agent makes to one of them asks the person in every
    permission mode) or its rules (allow / ask / deny a tool for matching commands or
    paths; deny holds in every mode) (docs/coding-workspaces.md)."""
    store = WorkspaceStore(user.user_id)
    metadata: dict = {}
    if body.name is not None or body.protected_paths is not None or body.rules is not None:
        metadata = store.update_project(
            workspace_id,
            name=body.name,
            protected_paths=body.protected_paths,
            rules=[rule.model_dump() for rule in body.rules] if body.rules is not None else None,
        )
    if body.goal is not None:
        metadata = store.set_goal(workspace_id, body.goal)
    if "github" in body.model_fields_set:
        from workspace import github

        linked = github.link(body.github.model_dump() if body.github else None)
        metadata = store.set_github(workspace_id, linked)
    if "defaults" in body.model_fields_set or "run_usd" in body.model_fields_set:
        settings: dict = {}
        if "defaults" in body.model_fields_set:
            settings["defaults"] = (
                body.defaults.model_dump(exclude_none=True) if body.defaults else {}
            )
        if "run_usd" in body.model_fields_set:
            settings["run_usd"] = body.run_usd
        metadata = store.set_settings(workspace_id, **settings)
    # Each change is a receipt in the person's Sakk chain: which fields, never their values.
    from security import sakk

    fields = body.changed()
    sakk.record(
        user.user_id,
        "project_settings",
        {"project": workspace_id, "fields": fields},
        f"Changed {', '.join(fields)} of a project",
    )
    return {"goal": "", **WorkspaceStore._public(metadata)} if metadata else {"goal": ""}


@router.post("/{workspace_id}/rules/test")
def test_rule(
    workspace_id: str, body: RuleTest, user: TokenPayload = Depends(require_auth)
) -> dict:
    """Would this call be allowed, asked or denied by rule (deny > ask > allow), or is it
    left to the permission mode? The server's own ``rule_effect``, so the answer is the
    one a run would get."""
    from security.approvals import rule_effect

    store = WorkspaceStore(user.user_id)
    saved = store.rules(workspace_id)  # 404 when the project is not the caller's
    rules = [rule.model_dump() for rule in body.rules] if body.rules is not None else saved
    params: dict = {}
    if body.command is not None:
        params["command"] = body.command
    if body.path is not None:
        params["path"] = body.path
    effect = rule_effect(rules, body.tool, params)
    return {"effect": effect, "decides": "rule" if effect else "mode"}


@router.get("/{workspace_id}/settings/history")
def settings_history(workspace_id: str, user: TokenPayload = Depends(require_auth)) -> dict:
    """The project's settings changes, newest first, from the person's own receipts:
    which fields changed and when, never their values."""
    from security import sakk

    WorkspaceStore(user.user_id).project(workspace_id)  # 404 when not the caller's
    changes: list[dict] = []
    before: int | None = None
    try:
        chain = sakk.store()
        # Only settings receipts, a page at a time: the person's other projects share them.
        while len(changes) < 50:
            page = chain.receipts(user.user_id, limit=500, before=before, kind="project_settings")
            for receipt in page:
                # A receipt carries its fields at the top level (sakk.append).
                if receipt.get("project") != workspace_id:
                    continue
                named = receipt.get("fields")
                changes.append(
                    {
                        "fields": list(named) if isinstance(named, list) else [],
                        "at": receipt.get("at"),
                    }
                )
            if len(page) < 500:
                break
            before = page[-1]["seq"]
    except Exception:  # noqa: BLE001 - an unreadable chain shows no history, never an error
        logger.warning("Project settings history unreadable for %s", workspace_id)
    return {"changes": changes[:50]}


@router.post("/{workspace_id}/github/import")
async def import_github(workspace_id: str, user: TokenPayload = Depends(require_editor)) -> dict:
    """Replace the project's files with its repository's base branch (a checkpoint is
    taken first, so it can be restored) and remember the base for pull requests."""
    from workspace import github

    refuse_if_busy(user.user_id, workspace_id, "import")
    imported = await github.import_base(user.user_id, workspace_id, admin=user.has_role("admin"))
    return cast(dict, imported)


@router.get("/{workspace_id}/github/changes")
def github_changes(workspace_id: str, user: TokenPayload = Depends(require_auth)) -> dict:
    """The files a pull request from this project would add, change or delete."""
    from workspace import github

    return cast(dict, github.changes(user.user_id, workspace_id))


@router.delete("/{workspace_id}")
async def delete_workspace(workspace_id: str, user: TokenPayload = Depends(require_editor)) -> dict:
    """Delete a whole project, its checkpoints and its sandbox session."""
    await remove_project(user.user_id, workspace_id)
    return {"deleted": True, "id": workspace_id}


async def remove_project(owner_id: str, workspace_id: str) -> None:
    """Delete one of ``owner_id``'s projects as the Code page does: 404 when it is not
    theirs, 409 while a run works in it, its sandbox session stopped first."""
    store = WorkspaceStore(owner_id)
    store.project(workspace_id)
    refuse_if_busy(owner_id, workspace_id, "delete it")
    if await session_client.running(owner_id, workspace_id):
        try:
            await session_client.stop(owner_id, workspace_id)
        except HTTPException:
            pass  # the runner reaps sessions whose project is gone
    store.remove(workspace_id)
    from personal import knowledge

    # The project's own files in My knowledge go with it (docs/my-knowledge.md).
    await asyncio.to_thread(knowledge.forget_scope, owner_id, f"project:{workspace_id}")


@router.get("/{workspace_id}/export.zip")
async def export_workspace(
    workspace_id: str, user: TokenPayload = Depends(require_auth)
) -> Response:
    """The project's files (not git's folder) as a zip."""
    name, data = await asyncio.to_thread(WorkspaceStore(user.user_id).export_zip, workspace_id)
    return Response(
        data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/hardware")
def hardware(user: TokenPayload = Depends(require_auth)) -> dict:
    if not user.has_role("admin"):
        raise HTTPException(403, "Administrator role required")
    memory = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            if key in {"MemTotal", "MemAvailable"}:
                memory[key] = int(value.strip().split()[0]) * 1024
    except (OSError, ValueError):
        pass
    disk = shutil.disk_usage(os.getenv("MIZAN_DATA_DIR", "data"))
    return {
        "scope": "backend-container",
        "cpu_count": os.cpu_count(),
        "memory_total_bytes": memory.get("MemTotal"),
        "memory_available_bytes": memory.get("MemAvailable"),
        "disk_total_bytes": disk.total,
        "disk_available_bytes": disk.free,
        "gpus": [],
        "host_shell": False,
        "operations": ["isolated_project_run", "project_file_management", "project_checkpoint"],
    }


@router.get("/{workspace_id}/tree")
def tree(workspace_id: str, user: TokenPayload = Depends(require_auth)) -> dict:
    return cast(dict, WorkspaceStore(user.user_id).tree(workspace_id))


@router.get("/{workspace_id}/file")
def read_file(
    workspace_id: str,
    path: str = Query(min_length=1, max_length=512),
    user: TokenPayload = Depends(require_auth),
) -> dict:
    return cast(dict, WorkspaceStore(user.user_id).read(workspace_id, path))


_PREVIEW_SKIP = ("node_modules/", "dist/", "build/", ".next/", ".git/", "__pycache__/", ".venv/")
MAX_PREVIEW_BYTES = 3 * 1024 * 1024


@router.get("/{workspace_id}/files")
def text_files(workspace_id: str, user: TokenPayload = Depends(require_auth)) -> dict:
    """The project's text files in one response (for browser previews), bounded."""
    store = WorkspaceStore(user.user_id)
    files: dict[str, str] = {}
    total, skipped = 0, 0
    for entry in store.tree(workspace_id)["files"]:
        path = entry["path"]
        if entry["kind"] != "file" or any(
            path.startswith(d) or f"/{d}" in path for d in _PREVIEW_SKIP
        ):
            continue
        if total + entry["size"] > MAX_PREVIEW_BYTES:
            skipped += 1
            continue
        try:
            data = store.read_bytes(workspace_id, path)
        except HTTPException:
            skipped += 1
            continue
        if b"\x00" in data[:4096]:
            continue
        files[path] = data.decode("utf-8", "replace")
        total += len(data)
    return {"files": files, "skipped": skipped, "bytes": total}


@router.put("/{workspace_id}/file")
def write_file(
    workspace_id: str, body: FileWrite, user: TokenPayload = Depends(require_editor)
) -> dict:
    return cast(
        dict,
        WorkspaceStore(user.user_id).write(
            workspace_id, body.path, body.content, body.expected_sha256
        ),
    )


@router.post("/{workspace_id}/directory", status_code=201)
def create_directory(
    workspace_id: str, body: FilePath, user: TokenPayload = Depends(require_editor)
) -> dict:
    return cast(dict, WorkspaceStore(user.user_id).directory(workspace_id, body.path))


@router.post("/{workspace_id}/rename")
def rename_file(
    workspace_id: str, body: FileRename, user: TokenPayload = Depends(require_editor)
) -> dict:
    return cast(dict, WorkspaceStore(user.user_id).rename(workspace_id, body.path, body.new_path))


@router.delete("/{workspace_id}/file")
def delete_file(
    workspace_id: str,
    path: str = Query(min_length=1, max_length=512),
    user: TokenPayload = Depends(require_editor),
) -> dict:
    return cast(dict, WorkspaceStore(user.user_id).delete(workspace_id, path))


@router.post("/{workspace_id}/run")
async def execute_project(
    workspace_id: str, body: RunRequest, user: TokenPayload = Depends(require_editor)
) -> dict:
    return cast(
        dict,
        await run_project(
            WorkspaceStore(user.user_id), workspace_id, body.command, body.language, body.timeout_s
        ),
    )


@router.post("/{workspace_id}/checkpoint", status_code=201)
def checkpoint(
    workspace_id: str, body: CheckpointCreate, user: TokenPayload = Depends(require_editor)
) -> dict:
    return cast(dict, WorkspaceStore(user.user_id).checkpoint(workspace_id, body.message))


@router.get("/{workspace_id}/checkpoints")
def checkpoints(workspace_id: str, user: TokenPayload = Depends(require_auth)) -> dict:
    """The project's checkpoints and its ForgeKit verification (stale once files change)."""
    store = WorkspaceStore(user.user_id)
    return {
        "checkpoints": store.checkpoints(workspace_id),
        "verification": store.verification(workspace_id),
    }


@router.post("/{workspace_id}/checkpoints/{checkpoint_id}/restore")
async def restore_checkpoint(
    workspace_id: str,
    checkpoint_id: str,
    body: CheckpointRestore,
    user: TokenPayload = Depends(require_editor),
) -> dict:
    """Bring files back to a checkpoint (all, or ``paths``); the current state is saved first."""
    store = WorkspaceStore(user.user_id)
    refuse_if_busy(user.user_id, workspace_id, "restore")
    result = cast(
        dict, await asyncio.to_thread(store.restore, workspace_id, checkpoint_id, body.paths)
    )
    if result["restored"] or result["removed"]:
        # Islah: the person undid the latest answer's changes to this project.
        from tadbir import khatimah

        khatimah.signal(user.user_id, "restored", workspace=workspace_id)
    if (result["restored"] or result["removed"]) and await session_client.running(
        user.user_id, workspace_id
    ):
        try:
            result["session"] = await session_client.reconcile(user.user_id, workspace_id)
        except HTTPException as exc:
            result["session"] = {"warning": f"The sandbox session was not updated: {exc.detail}"}
    return result


@router.get("/{workspace_id}/checkpoints/{checkpoint_id}/file")
def checkpoint_file(
    workspace_id: str,
    checkpoint_id: str,
    path: str = Query(min_length=1, max_length=512),
    user: TokenPayload = Depends(require_auth),
) -> dict:
    """One file as it was in a checkpoint."""
    return cast(dict, WorkspaceStore(user.user_id).file_at(workspace_id, checkpoint_id, path))


@router.get("/{workspace_id}/diff")
def diff(
    workspace_id: str,
    checkpoint_id: str = Query(min_length=32, max_length=32),
    user: TokenPayload = Depends(require_auth),
) -> dict:
    return cast(dict, WorkspaceStore(user.user_id).diff(workspace_id, checkpoint_id))


@router.post("/{workspace_id}/artifact", status_code=201)
def artifact(
    workspace_id: str, body: ArtifactPublish, user: TokenPayload = Depends(require_editor)
) -> dict:
    return cast(
        dict,
        publish_artifact(
            WorkspaceStore(user.user_id), workspace_id, user_id=user.user_id, **body.model_dump()
        ),
    )
