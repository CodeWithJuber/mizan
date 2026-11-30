"""Vendor Google's Gemini Agent Skills into MIZAN's bundled skills, pinned by commit.

google-gemini/gemini-skills (Apache-2.0) publishes no release tags, so the pin is a
commit. The script fetches exactly that commit (shallow and blobless), checks that
``git rev-parse HEAD`` is the pin, and reads every file under ``skills/`` from git's
own tree, never from a checkout, so a link in the repository is never written to disk.
It refuses links, submodules, paths that leave their folder, names that are not
``gemini-…`` and anything over the size cap, then writes:

- ``backend/agent_skills/library/<name>/…``: each upstream skill under its upstream
  folder name, which is also its ``name`` (MIZAN's loader wants the two equal);
- ``backend/agent_skills/library/GEMINI_SKILLS.LICENSE``: upstream's LICENSE;
- ``backend/agent_skills/library/GEMINI_SKILLS.lock.json``: the repository, the commit,
  the licence and the SHA-256 of every file.

    python3 -I scripts/sync_gemini_skills.py            # vendor the locked commit again
    python3 -I scripts/sync_gemini_skills.py --to SHA   # move the pin to SHA (40 hex)
    python3 -I scripts/sync_gemini_skills.py --check    # files against the lock, offline

It never follows a branch: without ``--to`` it fetches the commit in the lock. Before a
``--to``, read upstream's diff; after it, read every changed file and run
``tests/test_agent_skills.py``, which scans the vendored text with Amanah. A
``MIZAN_NOTE.md`` in a vendored skill's folder is MIZAN's own note and is never
touched. Standard library and the git CLI only (docs/agent-skills.md).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIBRARY = ROOT / "backend" / "agent_skills" / "library"
LOCK_NAME = "GEMINI_SKILLS.lock.json"
LICENSE_NAME = "GEMINI_SKILLS.LICENSE"
REPO = "https://github.com/google-gemini/gemini-skills"
FIRST_PIN = "c4d0c62c1240e08a90546186bf320600ab6a039a"  # main on 18 Nov 2026
LICENCE = "Apache-2.0"
SOURCE = "skills/"
LOCAL_NOTE = "MIZAN_NOTE.md"  # MIZAN's own file beside a vendored skill
MAX_TOTAL_BYTES = 10 * 1024 * 1024
MAX_FILE_BYTES = 1024 * 1024  # the skill installer's cap for one file
MAX_SKILL_MD_BYTES = 256 * 1024  # the loader skips a larger SKILL.md
MAX_FILES_PER_SKILL = 100  # the loader lists at most 100 files of a skill
MAX_DEPTH = 8
COMMIT = re.compile(r"[0-9a-f]{40}")
SKILL_NAME = re.compile(r"gemini-[a-z0-9]+(?:-[a-z0-9]+)*")
# One path part: no leading dot (so no ".", "..", ".git" or hidden file), no separator.
PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,99}")
MODES = {"100644": False, "100755": True}
_REFUSED_MODES = {"120000": "a symbolic link", "160000": "a submodule"}


class SyncError(RuntimeError):
    """The upstream tree, the lock or the library holds something the sync refuses."""


@dataclass(frozen=True)
class Entry:
    path: str  # inside the library: <skill>/<rest>
    data: bytes
    executable: bool


def library_path(upstream: str) -> str:
    """The library path of an upstream ``skills/<skill>/…`` file. Anything that is not a
    plain relative path inside one ``gemini-…`` skill's folder is refused."""
    if not upstream.startswith(SOURCE):
        raise SyncError(f"{upstream!r} is not under {SOURCE}")
    parts = upstream[len(SOURCE) :].split("/")
    if not 2 <= len(parts) <= MAX_DEPTH:
        raise SyncError(f"{upstream!r} is not a file inside one skill's folder")
    for part in parts:
        if not PART.fullmatch(part) or part.lower() == ".git":
            raise SyncError(f"{upstream!r}: refused path part {part!r}")
    if not SKILL_NAME.fullmatch(parts[0]):
        raise SyncError(f"{upstream!r}: the skill folder {parts[0]!r} is not a gemini-… name")
    if len(parts) == 2 and parts[1] == LOCAL_NOTE:
        raise SyncError(f"{upstream!r} would replace MIZAN's own {LOCAL_NOTE}")
    return "/".join(parts)


def _frontmatter_name(text: str) -> str | None:
    match = re.match(r"^﻿?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", text, re.S)
    if not match:
        return None
    for line in match.group(1).splitlines():
        found = re.fullmatch(r"name:\s*['\"]?([^'\"\s]+)['\"]?\s*", line)
        if found:
            return found.group(1)
    return None


def validate(entries: list[Entry], license_text: bytes) -> list[str]:
    """The skills these files make, or SyncError when the set breaks a rule."""
    if b"Apache License" not in license_text or b"Version 2.0" not in license_text:
        raise SyncError("upstream LICENSE is not the Apache License 2.0")
    total = sum(len(entry.data) for entry in entries) + len(license_text)
    if total > MAX_TOTAL_BYTES:
        raise SyncError(f"{total} bytes is over the {MAX_TOTAL_BYTES}-byte cap")
    skills: dict[str, list[Entry]] = {}
    for entry in entries:
        library_path(SOURCE + entry.path)  # whoever built the entry, the same rules
        skills.setdefault(entry.path.split("/", 1)[0], []).append(entry)
    if not skills:
        raise SyncError(f"no skill under {SOURCE}")
    for name, files in sorted(skills.items()):
        if len(files) > MAX_FILES_PER_SKILL:
            raise SyncError(f"{name}: {len(files)} files, over {MAX_FILES_PER_SKILL}")
        skill_md = next((f for f in files if f.path == f"{name}/SKILL.md"), None)
        if skill_md is None:
            raise SyncError(f"{name}: no SKILL.md")
        if len(skill_md.data) > MAX_SKILL_MD_BYTES:
            raise SyncError(f"{name}/SKILL.md is over {MAX_SKILL_MD_BYTES} bytes")
        try:
            text = skill_md.data.decode("utf-8")
        except UnicodeDecodeError:
            raise SyncError(f"{name}/SKILL.md is not UTF-8") from None
        declared = _frontmatter_name(text)
        if declared != name:
            raise SyncError(f"{name}/SKILL.md names itself {declared!r}, not its folder")
        if not re.search(r"^description:\s*\S", text, re.M):
            raise SyncError(f"{name}/SKILL.md has no description")
    return sorted(skills)


# ── Fetching the pinned commit ─────────────────────────────────────────────


def _git(git_dir: Path, *args: str) -> bytes:
    command = [
        "git",
        "-c",
        "protocol.allow=never",
        "-c",
        "protocol.https.allow=always",
        "-c",
        "core.hooksPath=/dev/null",
        "-C",
        str(git_dir),
        *args,
    ]
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    result = subprocess.run(command, capture_output=True, env=env, timeout=300, check=False)
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", "replace").strip()[-500:]
        raise SyncError(f"git {args[0]} failed: {message}")
    return result.stdout


def fetch(sha: str, workdir: Path) -> Path:
    """A git directory holding exactly ``sha`` from upstream, its HEAD at that commit."""
    git_dir = workdir / "gemini-skills"
    git_dir.mkdir()
    _git(git_dir, "init", "--quiet")
    _git(git_dir, "remote", "add", "origin", REPO)
    _git(git_dir, "fetch", "--quiet", "--depth", "1", "--filter=blob:none", "origin", sha)
    _git(git_dir, "update-ref", "--no-deref", "HEAD", "FETCH_HEAD")
    head = _git(git_dir, "rev-parse", "HEAD^{commit}").decode().strip()
    if head != sha:
        raise SyncError(f"fetched {head}, not the pinned {sha}")
    return git_dir


def read_tree(git_dir: Path) -> tuple[list[Entry], bytes, str]:
    """(skill files, LICENSE, commit date) of HEAD, read from git's objects."""
    listing = _git(git_dir, "ls-tree", "-r", "-z", "--full-tree", "HEAD")
    entries: list[Entry] = []
    license_text: bytes | None = None
    total = 0
    for record in listing.split(b"\0"):
        if not record:
            continue
        meta, _, raw_path = record.partition(b"\t")
        mode, kind, oid = meta.decode("ascii").split()
        try:
            upstream = raw_path.decode("utf-8")
        except UnicodeDecodeError:
            raise SyncError(f"a path that is not UTF-8: {raw_path!r}") from None
        if upstream != "LICENSE" and not upstream.startswith(SOURCE):
            continue
        if mode in _REFUSED_MODES or kind != "blob" or mode not in MODES:
            what = _REFUSED_MODES.get(mode, f"mode {mode}")
            raise SyncError(f"{upstream!r} is {what}; only regular files are vendored")
        size = int(_git(git_dir, "cat-file", "-s", oid).decode().strip())
        total += size
        if size > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
            raise SyncError(f"{upstream!r} takes the copy over the size cap")
        data = _git(git_dir, "cat-file", "blob", oid)
        if upstream == "LICENSE":
            license_text = data
            continue
        entries.append(Entry(library_path(upstream), data, MODES[mode]))
    if license_text is None:
        raise SyncError("upstream has no LICENSE")
    committed = _git(git_dir, "show", "-s", "--format=%cI", "HEAD").decode().strip()
    return entries, license_text, committed


# ── The library on disk ────────────────────────────────────────────────────


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _target(library: Path, relative: str) -> Path:
    """``library/relative``, refused when any part of the way is a link."""
    current = library
    if current.is_symlink():
        raise SyncError(f"{library} is a link")
    for part in relative.split("/"):
        current = current / part
        if current.is_symlink():
            raise SyncError(f"{current.relative_to(library)} is a link")
    return current


def read_lock(library: Path = LIBRARY) -> dict | None:
    path = library / LOCK_NAME
    if not path.exists():
        return None
    try:
        lock = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError) as exc:
        raise SyncError(f"{LOCK_NAME} is unreadable: {exc}") from None
    if not isinstance(lock, dict) or not isinstance(lock.get("files"), dict):
        raise SyncError(f"{LOCK_NAME} is not a lock")
    for relative in lock["files"]:
        library_path(SOURCE + str(relative))  # a tampered lock never points outside
    return lock


def _write_file(path: Path, data: bytes, executable: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.sync")
    temporary.write_bytes(data)
    temporary.chmod(0o755 if executable else 0o644)
    os.replace(temporary, path)


def write(
    entries: list[Entry],
    license_text: bytes,
    sha: str,
    committed: str,
    library: Path = LIBRARY,
) -> dict:
    """Replace the vendored files with ``entries`` and write the lock; returns it."""
    skills = validate(entries, license_text)
    old = read_lock(library) or {"files": {}, "skills": []}
    for name in skills:
        folder = _target(library, name)
        if folder.exists() and name not in old.get("skills", []):
            raise SyncError(f"{name}: a bundled skill of that name is not a vendored one")
    keep = {entry.path for entry in entries}
    for relative in sorted(set(old["files"]) - keep):
        stale = _target(library, relative)
        if stale.is_file():
            stale.unlink()
        parent = stale.parent
        while parent != library and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent
    for entry in entries:
        _write_file(_target(library, entry.path), entry.data, entry.executable)
    _write_file(_target(library, LICENSE_NAME), license_text, False)
    lock = {
        "repo": REPO,
        "sha": sha,
        "committed": committed,
        "licence": LICENCE,
        "licence_file": LICENSE_NAME,
        "licence_sha256": _digest(license_text),
        "source": SOURCE,
        "skills": skills,
        "files": {
            entry.path: {
                "sha256": _digest(entry.data),
                "bytes": len(entry.data),
                "executable": entry.executable,
            }
            for entry in sorted(entries, key=lambda item: item.path)
        },
    }
    _write_file(
        _target(library, LOCK_NAME),
        (json.dumps(lock, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        False,
    )
    return lock


def check(library: Path = LIBRARY) -> list[str]:
    """What differs between the vendored files and the lock (empty: all is as locked)."""
    try:
        lock = read_lock(library)
    except SyncError as exc:
        return [str(exc)]
    if lock is None:
        return [f"{LOCK_NAME} is missing"]
    problems = []
    if lock.get("repo") != REPO or lock.get("licence") != LICENCE:
        problems.append("the lock names another repository or licence")
    if not COMMIT.fullmatch(str(lock.get("sha") or "")):
        problems.append("the lock's commit is not a full SHA-1")
    try:
        license_copy = _target(library, LICENSE_NAME)
        if _digest(license_copy.read_bytes()) != lock.get("licence_sha256"):
            problems.append(f"{LICENSE_NAME} differs from the lock")
    except (OSError, SyncError) as exc:
        problems.append(f"{LICENSE_NAME}: {exc}")
    for relative, info in sorted(lock["files"].items()):
        try:
            path = _target(library, relative)
            data = path.read_bytes()
        except (OSError, SyncError) as exc:
            problems.append(f"{relative}: {exc}")
            continue
        if _digest(data) != (info or {}).get("sha256"):
            problems.append(f"{relative}: SHA-256 differs from the lock")
        executable = bool(path.stat().st_mode & stat.S_IXUSR)
        if executable != bool((info or {}).get("executable")):
            problems.append(f"{relative}: executable bit differs from the lock")
    skills = [str(name) for name in lock.get("skills") or []]
    for name in skills:
        folder = library / name
        if folder.is_symlink() or not folder.is_dir():
            problems.append(f"{name}: not a folder")
            continue
        for current, dirs, files in os.walk(folder, followlinks=False):
            for item in [*dirs, *files]:
                path = Path(current) / item
                relative = path.relative_to(library).as_posix()
                if path.is_symlink():
                    problems.append(f"{relative} is a link")
                elif path.is_file() and relative not in lock["files"]:
                    if relative != f"{name}/{LOCAL_NOTE}":
                        problems.append(f"{relative} is not in the lock")
    for folder in sorted(library.glob("gemini-*")):
        if folder.name not in skills:
            problems.append(f"{folder.name} looks vendored but is not in the lock")
    return problems


def sync(sha: str, library: Path = LIBRARY) -> dict:
    workdir = Path(tempfile.mkdtemp(prefix="gemini-skills-"))
    try:
        entries, license_text, committed = read_tree(fetch(sha, workdir))
        return write(entries, license_text, sha, committed, library)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--to", metavar="SHA", help="move the pin to this full commit SHA")
    parser.add_argument("--check", action="store_true", help="verify files against the lock")
    args = parser.parse_args(argv)
    if args.check:
        if args.to:
            parser.error("--check reads the lock; it takes no --to")
        problems = check()
        for problem in problems:
            print(f"gemini skills: {problem}", file=sys.stderr)
        if not problems:
            locked = read_lock() or {}
            print(f"gemini skills: {len(locked.get('files', {}))} files match {locked.get('sha')}")
        return 1 if problems else 0
    try:
        lock = read_lock()
    except SyncError as exc:
        print(f"gemini skills: {exc}", file=sys.stderr)
        return 1
    sha = (args.to or (lock or {}).get("sha") or FIRST_PIN).strip().lower()
    if not COMMIT.fullmatch(sha):
        parser.error("--to takes a full 40-character commit SHA, never a branch or tag")
    before = dict((lock or {}).get("files") or {})
    try:
        written = sync(sha)
    except SyncError as exc:
        print(f"gemini skills: {exc}", file=sys.stderr)
        return 1
    after = written["files"]
    for relative in sorted(set(before) | set(after)):
        if relative not in after:
            print(f"removed  {relative}")
        elif relative not in before:
            print(f"added    {relative}")
        elif before[relative].get("sha256") != after[relative]["sha256"]:
            print(f"changed  {relative}")
    print(f"gemini skills: {len(after)} files at {sha} ({written['committed']})")
    print("Read every added or changed file, then run pytest tests/test_agent_skills.py.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
