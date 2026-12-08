"""Sub-agents (``subtask`` and ``delegate_task``, docs/agentic-coding.md).

- One pool of slots per run, sized by ``MIZAN_SUBAGENTS_MAX`` (a runtime setting, 1-8,
  default 3) when the run starts: both tools take a slot from it, so mixing them never
  runs more sub-agents at once than the setting allows.
- A sub-agent ends its report with a fenced JSON block ``{"summary", "findings"}``; the
  last such block is read against ``SCHEMA``. An unreadable one gives the start of the
  report as the summary and no findings: the model's structure is never trusted raw.
- ``files`` are the paths the sub-agent's own tool calls read or changed, noted as each
  call finishes in ``_execute_tool_safe`` (``note``), never what its report claims.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from jsonschema import Draft202012Validator

from agents.execution_contract import tool_result_failed

SETTING = "MIZAN_SUBAGENTS_MAX"
DEFAULT_MAX = 3
LIMIT = 8
REPORT_CAP = 8000
SUMMARY_CAP = 1000
FINDINGS_MAX = 20
FINDING_CAP = 500
FALLBACK_SUMMARY = 600
FILES_MAX = 50
PATH_CAP = 500
# The largest block worth parsing: a full summary and 20 full findings fit with room to
# spare, so a larger one is not the format asked for and is never handed to the parser.
BLOCK_CAP = 16_000

# What the child is asked for, in the words SCHEMA then checks.
REPORT_FORMAT = (
    "End the report with a fenced JSON block: ```json\n"
    '{"summary": "<what you found or did, at most 1,000 characters>", '
    '"findings": ["<one finding, at most 500 characters>"]}\n'
    "``` (at most 20 findings)."
)

SCHEMA = {
    "type": "object",
    "required": ["summary"],
    "properties": {
        "summary": {"type": "string", "maxLength": SUMMARY_CAP},
        "findings": {
            "type": "array",
            "maxItems": FINDINGS_MAX,
            "items": {"type": "string", "maxLength": FINDING_CAP},
        },
    },
}
_VALIDATOR = Draft202012Validator(SCHEMA)
_BLOCK = re.compile(r"```json[ \t]*\r?\n(.*?)```", re.IGNORECASE | re.DOTALL)

# Tools whose call names one file (its result's path when it gives one) and the tools
# whose result lists the files they read.
_PATH_TOOLS = frozenset(
    {"workspace_read", "workspace_edit", "workspace_write", "read_file", "write_file"}
)
_LISTED = {"workspace_grep": "matches", "workspace_glob": "files"}

_FILES: ContextVar[list[str] | None] = ContextVar("mizan_subagent_files", default=None)


def max_parallel() -> int:
    """``MIZAN_SUBAGENTS_MAX``, clamped to 1-8; the default when unreadable."""
    try:
        value = int(os.getenv(SETTING, str(DEFAULT_MAX)))
    except ValueError:
        value = DEFAULT_MAX
    return max(1, min(LIMIT, value))


def pool() -> asyncio.Semaphore:
    """A run's slots for sub-agents, sized by the setting as it is now."""
    return asyncio.Semaphore(max_parallel())


def slots(agent: Any) -> asyncio.Semaphore:
    """The run's pool (on the run's own copy of the agent), made on first use when the
    run did not make it at its start."""
    found = getattr(agent, "_subtask_slots", None)
    if found is None:
        found = agent._subtask_slots = pool()
    return found


def structured(text: str) -> dict:
    """The report's last fenced JSON block, if it meets ``SCHEMA``; otherwise the
    report's own words (without any JSON block) cut to 600 characters."""
    text = str(text or "")
    blocks = _BLOCK.findall(text)
    if blocks and len(blocks[-1]) <= BLOCK_CAP:
        try:
            value = json.loads(blocks[-1])
        except (ValueError, RecursionError):  # a child's words are never trusted raw
            value = None
        if value is not None and not any(True for _ in _VALIDATOR.iter_errors(value)):
            return {"summary": value["summary"], "findings": list(value.get("findings") or [])}
    words = _BLOCK.sub("", text).strip() or text.strip()
    return {"summary": words[:FALLBACK_SUMMARY], "findings": []}


@contextmanager
def collecting() -> Iterator[list[str]]:
    """Collect the files the tool calls of this context (one sub-agent) touch."""
    files: list[str] = []
    token = _FILES.set(files)
    try:
        yield files
    finally:
        _FILES.reset(token)


def note(tool: str, params: Any, result: Any) -> None:
    """One finished tool call: the files it read or changed, when a sub-agent runs."""
    files = _FILES.get()
    if files is None or len(files) >= FILES_MAX or not isinstance(result, dict):
        return
    if tool_result_failed(result):
        return
    found: list[Any] = []
    if tool in _PATH_TOOLS:
        found.append(result.get("path") or (params or {}).get("path"))
    elif tool in _LISTED:
        entries = result.get(_LISTED[tool])
        if isinstance(entries, list):
            found.extend(entry.get("path") for entry in entries if isinstance(entry, dict))
    for path in found:
        if not isinstance(path, str) or not path.strip():
            continue
        path = path.strip()[:PATH_CAP]
        if path not in files:
            files.append(path)
        if len(files) >= FILES_MAX:
            return


def outcome(text: str, files: list[str]) -> dict:
    """The structured part of a sub-agent's return (the caller adds its own fields)."""
    return {**structured(text), "files": list(files[:FILES_MAX])}
