"""A project's own conventions for the agent: AGENTS.md, CLAUDE.md or GEMINI.md.

Ported from the Harness Engineering reference harness (R6, hierarchical context files):
the file at the root of the chat's project goes into the system prompt; a file in a
folder below is shown once, with the first file the run reads under it. In each folder
the first of :data:`NAMES` that exists is the one read.

The files are the project owner's, but a project can hold text from elsewhere (an
import, a clone), so each is read through Amanah's rules first: one with an instruction
aimed at overriding the AI, hidden text or an exfiltration link is not loaded, and the
run is told why. The learned injection score is not applied here: a conventions file is
instructions by design.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

NAMES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")
MAX_BYTES = 8 * 1024


def _rule_findings(text: str, source: str) -> list[dict]:
    from tadbir import amanah

    return [found for found in amanah.scan(text, source) if found.get("kind") != "instruction"]


def read(store: Any, workspace_id: str, folder: str = "") -> tuple[str, str] | None:
    """(path, text) of the first conventions file in ``folder`` that is safe to show,
    or (path, "") when one exists but Amanah's rules refuse it; None when none exists."""
    for name in NAMES:
        path = f"{folder}/{name}" if folder else name
        try:
            text = store.read(workspace_id, path)["content"]
        except HTTPException:
            continue
        if not isinstance(text, str):
            continue
        if _rule_findings(text, f"conventions:{path}"):
            return path, ""
        capped = text.encode("utf-8")[:MAX_BYTES].decode("utf-8", "ignore")
        # The file cannot close its own wrapper and speak outside it.
        return path, capped.replace("</context-file", "<\\/context-file")
    return None


def for_prompt(store: Any, workspace_id: str) -> str:
    """The system prompt's block for the project's root conventions, or ""."""
    found = read(store, workspace_id)
    if found is None:
        return ""
    path, text = found
    if not text:
        return (
            f"\n\n[PROJECT CONVENTIONS — {path} was not loaded: Amanah found text in it aimed "
            "at overriding the AI.]"
        )
    return (
        f"\n\n[PROJECT CONVENTIONS — {path} at the root of this chat's project, written for "
        "coding agents. Follow them where they do not conflict with the rules above.]\n"
        f'<context-file path="{path}">\n{text}\n</context-file>'
    )


def nested_for(store: Any, workspace_id: str, path: str, announced: set[str]) -> list[str]:
    """Conventions files in the folders above ``path`` (the root excluded) not shown in
    this run yet, each once, outermost first."""
    folders = path.split("/")[:-1]
    notes: list[str] = []
    for depth in range(1, len(folders) + 1):
        folder = "/".join(folders[:depth])
        if folder in announced:
            continue
        announced.add(folder)
        found = read(store, workspace_id, folder)
        if found is None:
            continue
        found_path, text = found
        if not text:
            notes.append(f"{found_path} was not loaded: Amanah found text in it aimed at the AI.")
        else:
            notes.append(f'<context-file path="{found_path}">\n{text}\n</context-file>')
    return notes
