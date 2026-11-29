# Agent Skills (SKILL.md)

MIZAN reads skills in the open Agent Skills format
([agentskills.io](https://agentskills.io/specification)). A skill is a folder
containing a `SKILL.md` file, plus optional `scripts/`, `references/` and
`assets/`:

```markdown
---
name: web-app-builder
description: Build and preview a small web app. Use when the user asks for a site, page or UI.
license: MIT            # optional
allowed-tools: workspace_write workspace_run   # optional, informational
---
Step-by-step instructions the agent follows once the skill is active…
```

The rules for `name`:

- lowercase letters, digits and single hyphens, up to 64 characters
- it should match the folder name

`description` is required and can be up to 1024 characters.

Validation is lenient, as in other clients:

- Cosmetic problems become diagnostics shown in the UI.
- A skill with no description, or with unreadable frontmatter, is skipped.

## Where skills come from

Sources, highest precedence first, for a name clash:

1. **Project** (highest): `.agents/skills/<name>/` or `.claude/skills/<name>/`
   inside the chat's bound coding project. Turn this off with
   `MIZAN_PROJECT_SKILLS=false`.
2. **User**: installed or written by you. Stored in
   `$MIZAN_DATA_DIR/agent_skills/<SHA-256 of your user id>/`.
3. **Bundled** (lowest): `backend/agent_skills/library/`.
   - `web-app-builder`
   - `python-project`
   - `quran-hadith-sources`: exact surah:ayah citations and graded hadith
     references
   - `humanize-writing`: rewrite AI-sounding text in two passes (diagnosis, then
     reconstruction) with references (rubric, taboo phrases, edit library, fact rules)
     and `scripts/validate.py`, four counted gates run in the sandbox (the same gates
     Nazm's `humanize` check uses: [nazm.md](nazm.md))

**Held skills (Amanah).** A project or user skill whose description or body
carries instructions aimed at the AI is held: it is listed with what Amanah
found but not offered to the agent until you trust it
(`POST /{name}/trust`). Trust covers the body as it is then; a later change to
the body holds it again. Bundled skills are trusted. A skill MIZAN earned from
work it verified three times (Itqan, `mizan-learned-*`) is held the same way
whatever its words (`loader.hold`), and the list marks it `earned`
([automatic-learning.md](automatic-learning.md#itqan-skills-earned-from-verified-work)).

## How the agent uses them (progressive disclosure)

1. The catalog (names and descriptions) lives in the description of the
   `activate_skill` tool. The tool window shows that tool only when the request
   matches, so ordinary chats stay small.
2. `activate_skill(name)` returns the body wrapped in `<skill_content>`, with a
   list of the skill's files. The UI shows a **skill** event.
3. `read_skill_file(name, path)` reads one of those files. The path must stay
   inside the skill folder; each file is limited to 256 KB.
4. Activated skills stay active for later turns of the same chat. Context
   compaction never folds them away.

Typing `/skill-name your request` activates a skill directly.

**Skills for some files only.** A SKILL.md may name the files it is for in its
frontmatter (`paths: ['db/*.sql', 'migrations/*']`, at most 20 relative globs). Such a
skill is not listed in `activate_skill`'s description; the first time a run reads a
project file matching one of its globs, the read's result says once
`[skill available for this file: <name>: <description> — load it with activate_skill]`
(`agent_skills.loader.skills_for_path`).

## Installing

Open **Skills → Agent Skills (SKILL.md)**, or use the API:

| Route (`/api/agent-skills`) | Purpose |
|---|---|
| `GET /` | all skills with scope, enabled, held and earned flags, and diagnostics |
| `GET /{name}`, `GET /{name}/file?path=` | read a skill or one of its files |
| `POST /install` `{url}` | install from GitHub: a repo, or a `tree/<ref>/<path>` folder URL |
| `POST /upload` | install from a `.zip` or `.tar.gz` |
| `POST /` `{name, description, body}` | write a skill in the UI |
| `POST /{name}/enabled` `{enabled}` | switch a skill on or off for you |
| `POST /{name}/trust` | accept a skill Amanah held, as its content is now |
| `DELETE /{name}` | remove a user skill |

Archive limits:

- The download is at most 30 MB.
- A skill is at most 5 MB and 200 files.
- A single file is at most 1 MB.
- An install adds at most 25 skills.
- Only regular files are extracted. Links, devices and paths that leave the
  folder are rejected.

Skill scripts are instructions for the agent. Running them still goes through
the workspace runner and the chat's approval mode.
