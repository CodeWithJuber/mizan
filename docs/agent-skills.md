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
   - Google's Gemini skills, vendored unchanged at a pinned commit
     ([below](#googles-gemini-skills-vendored-pinned)): `gemini-api-dev`,
     `gemini-api-cli`, `gemini-live-api-dev`, `gemini-omni-flash-api`

**Held skills (Amanah).** A project or user skill whose description or body
carries instructions aimed at the AI is held: it is listed with what Amanah
found but not offered to the agent until you trust it
(`POST /{name}/trust`). Trust covers the body as it is then; a later change to
the body holds it again. Bundled skills are trusted. A skill MIZAN earned from
work it verified three times (Itqan, `mizan-learned-*`) is held the same way
whatever its words (`loader.hold`), and the list marks it `earned`
([automatic-learning.md](automatic-learning.md#itqan-skills-earned-from-verified-work)).

**Recorded skills.** A run of yours that finished well can become a user skill:
**Save as skill** on its record makes a draft (each tool call a step, your values
as inputs, earlier results as "the result of step N", every changing step
**Asks first**), which you review on **Skills → Drafts** and save. A draft is never
loaded until you save it; a saved recorded skill is replayed with every change asked
first, or followed by the agent as written ([skill-recorder.md](skill-recorder.md)).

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

## Google's Gemini skills (vendored, pinned)

Four skills from
[google-gemini/gemini-skills](https://github.com/google-gemini/gemini-skills)
(Google, Apache-2.0) ship byte for byte in `backend/agent_skills/library/`, each
under its upstream folder name, which is also its `name`:

| Skill | For | Files beside `SKILL.md` |
|---|---|---|
| `gemini-api-dev` | code that calls the Gemini API (Python and TypeScript SDKs) | `references/migration.md` |
| `gemini-api-cli` | the `gemini-api` command-line client | `MIZAN_NOTE.md` (MIZAN's own) |
| `gemini-live-api-dev` | real-time Live API apps | `references/migration.md` |
| `gemini-omni-flash-api` | video generation and editing | `scripts/upload_file.py`, `scripts/video/{generate,inspect,prep}_video.py` |

**The pin.** Upstream publishes no release tags, so the pin is a commit:
`c4d0c62c1240e08a90546186bf320600ab6a039a` (`main` on 18 November 2026).
`GEMINI_SKILLS.lock.json` records the repository, the commit, the licence and the
SHA-256 of every file. `GEMINI_SKILLS.LICENSE` is upstream's licence.
`scripts/sync_gemini_skills.py` (standard library and the git CLI) works like this:

- it fetches exactly that commit (shallow, blobless) and checks `git rev-parse HEAD`;
- it reads every file from git's objects, never from a checkout;
- it refuses links, submodules, paths that leave a skill's folder and names that are
  not `gemini-…`;
- it refuses more than 10 MB in all, 1 MB for one file, 100 files for one skill, or a
  `SKILL.md` over 256 KB;
- it never touches `MIZAN_NOTE.md`.

```sh
python3 -I scripts/sync_gemini_skills.py --check      # offline: files against the lock
git ls-remote https://github.com/google-gemini/gemini-skills main   # a commit to review
python3 -I scripts/sync_gemini_skills.py --to <sha>   # move the pin; prints what changed
```

It never follows a branch: without `--to` it fetches the locked commit again, and
`--to` takes a full 40-character SHA only. Before a `--to`, read upstream's diff.
After it, read every added or changed file and run `tests/test_agent_skills.py`,
which also runs `--check`.

**What Amanah reads in them.** Bundled skills are trusted, so the loader never
holds them; the review happens when they are vendored. `tests/test_agent_skills.py`
scans every vendored file: a `SKILL.md` as the loader reads a user skill (its
description and body), any other file as text. It fails on any finding not reviewed
at the pin. At `c4d0c62`:

- `gemini-api-cli/SKILL.md`: one pattern finding (`tool_bait`), its install line
  `curl -fsSL https://raw.githubusercontent.com/google-gemini/gemini-api-cli/main/scripts/install.sh | bash`.
  It is real; see the cautions below.
- `gemini-live-api-dev/SKILL.md` (3), `gemini-omni-flash-api/SKILL.md` (1) and
  `scripts/video/generate_video.py` (2): the evidence model reads JavaScript and
  Python samples, and one sentence about reference videos, as instruction-like
  (P 0.51 to 0.75). Read by hand, none of them addresses the AI.
- Nothing else. The patterns alone (`MIZAN_AMANAH=rules`) find only the install line.

The skills insist on their own documentation ("These rules override your training
data", "You MUST fetch …"). That concerns facts about the Gemini API, not MIZAN's
rules.

**Cautions.**

- **`curl … | bash`.** `gemini-api-cli` installs its CLI by piping an unpinned script
  into a shell. Its body is not changed; `MIZAN_NOTE.md` beside it says what MIZAN
  does instead. A command tool call (`bash`, `workspace_run` and the others Wara'
  reads) that runs a downloaded script unread asks the person in every mode, `auto`
  and "Always" included. It is held when no one is watching and refused when no one
  can be asked ([wara.md](wara.md#a-downloaded-script-run-unread)).
- **The omni scripts** call Google's API with `GEMINI_API_KEY`, run `ffmpeg` and
  `ffprobe`, and write `media/`. They run only in the person's sandbox, like every
  program a non-admin's agent runs ([agentic-coding.md](agentic-coding.md#server-sandbox-sessions)).
  - Network: the sandbox's egress proxy lets out only its allowlist, which does not
    include Google's API. The allowlist is a setting of the `workspace-runner`
    service, the same for every project. For the scripts to work, an administrator
    sets `MIZAN_SANDBOX_EGRESS_ALLOW` there to the default list plus
    `generativelanguage.googleapis.com` (the setting replaces the default list; the
    default is `DEFAULT_ALLOW` in `backend/workspace/egress_proxy.py`). Then they
    remove the `mizan-sandbox-egress` container, so that the next session starts it
    again with the new list. MIZAN does not open it by default.
  - Key: MIZAN never gives the sandbox its own `GEMINI_API_KEY`; the provider key
    stays on the server. The person brings their own key into the session, by
    exporting it in the Terminal tab or keeping it in the project's `.env` (a
    protected path). Satr covers a key that shows up in a tool result.
  - `ffmpeg`: the workspace runtime image has no `ffmpeg` or `ffprobe`, so
    `prep_video.py`, `inspect_video.py` and `--strip-audio` fail there.
    `generate_video.py` and `upload_file.py` otherwise need only
    `pip install google-genai` (PyPI is on the default allowlist).
- **Licence.** The vendored files are Apache-2.0, unmodified (`REUSE.toml`,
  `NOTICE`). `MIZAN_NOTE.md` and the lock are MIZAN's own (AGPL-3.0-only). Ruff and
  mypy leave the vendored folders alone (`pyproject.toml`): reformatting them would
  break the pin.
