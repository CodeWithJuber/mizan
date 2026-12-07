"""Harness profiles per model (docs/harness.md, Profiles per model).

A profile names the harness a model runs with: any of the harness toggles
(``harness.SETTINGS``), the base effort and the reasoning sandwich's levels, a short
note added to the system prompt below MIZAN's own rules, and tools it allows or denies.
It is chosen by the run's model id: the first profile, in the order an administrator
listed them, whose pattern matches. A pattern is a glob of ``*`` and ``?`` only, matched
in time linear in the model id (no regular expression a pattern could make slow).

Profiles are kept in ``$MIZAN_DATA_DIR/harness_profiles.json``, not as runtime
settings: those are one line of text each, while a profile is structured and its note
alone may be 2 KB. A missing file is no profiles; an unreadable or invalid one is also
no profiles, with a warning in the log, so a broken file never changes how a run
behaves, and a save never replaces it unless asked (it is then kept as a dated backup).
A save is atomic: written to a temporary file, synced, then renamed over the old one.
Each profile is versioned by the SHA-256 of its canonical JSON (RFC 8785).
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import tempfile
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from agents.agent_settings import _NAME, _single_line
from agents.harness import SETTINGS

logger = logging.getLogger("mizan.harness")

Level = Literal["low", "medium", "high", "xhigh", "max"]
CURRENT = "current"  # today's global settings, in an A/B test
ADDENDUM_BYTES = 2048
MAX_PROFILES = 50
MAX_MODEL_ID = 512
_PATTERN = re.compile(r"^[a-z0-9._:/@+*?\-]{1,128}$")


def glob_match(pattern: str, text: str) -> bool:
    """``*`` matches any run of characters and ``?`` one; everything else is itself.

    Only the most recent ``*`` is ever retried, so the work is at most
    ``len(pattern) * len(text)`` steps: linear in the model id for a given pattern,
    never the exponential backtracking a regular expression can fall into."""
    p = t = 0
    star, mark = -1, 0
    while t < len(text):
        if p < len(pattern) and pattern[p] in ("?", text[t]):
            p, t = p + 1, t + 1
        elif p < len(pattern) and pattern[p] == "*":
            star, mark, p = p, t, p + 1
        elif star >= 0:
            p, mark = star + 1, mark + 1
            t = mark
        else:
            return False
    while p < len(pattern) and pattern[p] == "*":
        p += 1
    return p == len(pattern)


class Sandwich(BaseModel):
    """The reasoning sandwich's levels; a phase left out is one step above the run's."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    plan: Level | None = None
    verify: Level | None = None


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9._\-]{0,63}$")
    match: str = Field(min_length=1, max_length=128)
    harness: dict[str, bool] = Field(default_factory=dict)
    effort: Level | None = None
    sandwich: Sandwich | None = None
    addendum: str = ""
    tools_allow: list[str] = Field(default_factory=list, max_length=200)
    tools_deny: list[str] = Field(default_factory=list, max_length=200)

    @field_validator("name")
    @classmethod
    def _not_current(cls, value: str) -> str:
        if value == CURRENT:
            raise ValueError(f"{CURRENT!r} names today's global settings; choose another name")
        return value

    @field_validator("match")
    @classmethod
    def _glob(cls, value: str) -> str:
        pattern = value.strip().lower()
        if not _PATTERN.match(pattern):
            raise ValueError(
                "A pattern is a model id with * and ? as wildcards: letters, digits "
                "and . _ - : / @ + only"
            )
        return pattern

    @field_validator("harness")
    @classmethod
    def _toggles(cls, value: dict[str, bool]) -> dict[str, bool]:
        unknown = sorted(set(value) - set(SETTINGS))
        if unknown:
            raise ValueError(f"Not a harness setting: {', '.join(unknown)}")
        return {key: value[key] for key in SETTINGS if key in value}

    @field_validator("addendum")
    @classmethod
    def _addendum(cls, value: str) -> str:
        text = value.strip()
        if len(text.encode("utf-8")) > ADDENDUM_BYTES:
            raise ValueError(f"The note is at most {ADDENDUM_BYTES} bytes in UTF-8")
        if "\x00" in text:
            raise ValueError("The note may not hold a NUL character")
        if text:
            from tadbir import amanah

            found = amanah.beyond_instructions(text, "harness profile")
            if found:
                kinds = ", ".join(sorted({str(item.get("kind")) for item in found}))
                raise ValueError(f"The note may not instruct past MIZAN's rules ({kinds})")
        return text

    @field_validator("tools_allow", "tools_deny")
    @classmethod
    def _tools(cls, value: list[str]) -> list[str]:
        names = []
        for item in value:
            name = _single_line(item, 128)
            if not re.match(_NAME, name):
                raise ValueError("Names use letters, digits and _ - . (and * ? as wildcards)")
            names.append(name)
        return list(dict.fromkeys(names))


class Registry(BaseModel):
    """Every profile, in the order they are tried."""

    model_config = ConfigDict(extra="forbid")

    profiles: list[Profile] = Field(default_factory=list, max_length=MAX_PROFILES)

    @field_validator("profiles")
    @classmethod
    def _unique(cls, value: list[Profile]) -> list[Profile]:
        names = [profile.name for profile in value]
        if len(set(names)) != len(names):
            raise ValueError("Each profile name may be used once")
        return value


def digest(profile: Profile) -> str:
    """The profile's version: SHA-256 of its canonical JSON."""
    from security.sakk import digest as canonical_digest

    return str(canonical_digest(profile.model_dump(mode="json")))


def public(profile: Profile) -> dict[str, Any]:
    return {**profile.model_dump(mode="json"), "digest": digest(profile)}


# ── Storage ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Loaded:
    profiles: tuple[Profile, ...]
    error: str | None = None


_cache: dict[str, Any] = {"key": None, "loaded": Loaded(())}


def _path() -> Path:
    return Path(os.getenv("MIZAN_DATA_DIR", "data")) / "harness_profiles.json"


def load() -> Loaded:
    """The saved profiles, read again only when the file changed."""
    path = _path()
    try:
        info = path.stat()
    except OSError:
        return Loaded(())  # no file (or no data folder): no profiles
    key = (str(path), info.st_mtime_ns, info.st_size)
    if _cache["key"] == key:
        cached: Loaded = _cache["loaded"]
        return cached
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("the file is not a JSON object")
        loaded = Loaded(tuple(Registry(profiles=raw.get("profiles", [])).profiles))
    except (OSError, ValueError, ValidationError) as exc:
        reason = type(exc).__name__
        logger.warning("harness profiles unreadable (%s): running with none", reason)
        loaded = Loaded((), f"The saved profiles could not be read ({reason}); none are used")
    _cache.update(key=key, loaded=loaded)
    return loaded


class Unreadable(Exception):
    """The saved file could not be read: replacing it unasked would lose what an
    administrator wrote there."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# One save at a time in this process, from reading the old file to the rename.
_lock = threading.Lock()


def save(profiles: list[Profile], actor: str, *, replace_unreadable: bool = False) -> str | None:
    """Replace every profile; a Sakk receipt names who and each profile's digest.

    An unreadable file is never replaced unasked (``Unreadable``). With
    ``replace_unreadable`` it is first kept as ``harness_profiles.json.bad-<UTC time>``,
    and that name is returned (None when there was nothing to keep)."""
    registry = Registry(profiles=profiles)
    body = [profile.model_dump(mode="json") for profile in registry.profiles]
    path = _path()
    backup: Path | None = None
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        error = load().error
        if error is not None and not replace_unreadable:
            raise Unreadable(error)
        temporary = _write_temporary(path, {"version": 1, "profiles": body})
        try:
            if error is not None:
                backup = _keep_unreadable(path)
            os.replace(temporary, path)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
        _sync_folder(path.parent)
        _cache.update(key=None)
    try:
        from security import sakk

        sakk.record(
            "system",
            "setting",
            {
                "keys": ["harness_profiles"],
                "by": actor,
                "profiles": {profile.name: digest(profile) for profile in registry.profiles},
                **({"kept_unreadable": backup.name} if backup else {}),
            },
            "settings · harness profiles",
        )
    except Exception:  # noqa: BLE001 - the change is saved; the receipt is best effort
        logger.warning("Harness profiles change receipt not written")
    return backup.name if backup else None


def _write_temporary(path: Path, content: dict[str, Any]) -> Path:
    """The new file beside the old one (so the rename stays on one file system),
    private (``mkstemp`` makes it 0600) and on disk before it is renamed."""
    handle = tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
    )
    temporary = Path(handle.name)
    try:
        with handle:
            json.dump(content, handle, indent=1, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return temporary


def _keep_unreadable(path: Path) -> Path:
    """Move the unreadable file aside under a dated name no earlier backup has."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    backup = path.with_name(f"{path.name}.bad-{stamp}")
    count = 1
    while backup.exists():
        count += 1
        backup = path.with_name(f"{path.name}.bad-{stamp}-{count}")
    os.rename(path, backup)
    return backup


def _sync_folder(folder: Path) -> None:
    """Make the rename itself durable, where the platform lets a folder be opened."""
    try:
        descriptor = os.open(folder, os.O_RDONLY)
    except OSError:
        return  # Windows: a folder cannot be opened this way
    try:
        with contextlib.suppress(OSError):
            os.fsync(descriptor)
    finally:
        os.close(descriptor)


def match(model: str) -> Profile | None:
    """The first saved profile whose pattern matches this model id."""
    model_id = str(model or "").strip().lower()
    if len(model_id) > MAX_MODEL_ID:
        return None
    for profile in load().profiles:
        if glob_match(profile.match, model_id):
            return profile
    return None
