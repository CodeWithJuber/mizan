# Skill Recorder (Tadwin, تدوين)

Something you asked MIZAN to do once, and it did well, can become one of your skills.
On a finished run's record (Settings → Oversight → a run → **Save as skill**) MIZAN
writes a draft SKILL.md from what the run actually did. You review the draft on
**Skills → Drafts** and press **Save skill**; only then is it a skill the agent can use.

The recorder lives in `backend/agent_skills/recorder.py` (building a draft),
`drafts.py` (the person's store) and `replay.py` (running a saved skill again).

## What a draft is made of

Everything structural comes from the run's [Katib record](oversight.md#katib-every-step-of-a-run-replayed-and-judged),
never from a model:

- **Steps.** Each tool call that succeeded is one step, with its tool and arguments,
  in order. Failed calls, sub-agents' nested calls and the harness's own steps
  (`mizan_discover_tools`, `todo_write`, `read_result`, `activate_skill`, …) are left out.
  A draft holds at most 40 steps.
- **Inputs.** A value you said in your request ("March", a link, a date, a quoted
  phrase, a number) becomes an input, named by what it is (`month`, `url`, `date`) or by
  the argument it fills. A value used by several steps is one input. An argument that
  wraps your words in others (`weekly report March`) keeps the other words and puts the
  input in its place; a lower- or upper-case use is kept as such.
- **References.** A value an earlier step returned (a link from a search result) is
  written as "the result of step N" with its path (`results[0].url`), so a replay uses
  what that step returns next time.
- **Written afresh.** Text composed for that run (a long argument, one with line breaks,
  or one copied out of an earlier result) is not kept: the step says "written afresh
  each time" and a replay hands it to the model's loop. A value that held an
  instruction aimed at the AI ([Amanah](amanah.md)) is never kept either: the step says
  "withheld".
- **Asks first.** Every step that changes something (`approvals.tool_category` is not
  `read`) is marked **Asks first**, whatever mode the original chat ran in, and stays
  so: an edit cannot turn it off. You may mark a read step to ask first too.

A model (Lisan, task `skill_prose`) writes only the prose: the skill's name, a
one-line description and when to use it. It is shown your request (fenced as data)
and the tool names, never a tool result. Each field is checked by Amanah and dropped
for MIZAN's plain default if it holds an instruction; a broken or unavailable model
leaves the defaults ("Does again what you asked: …").

A run is refused (409, with a `code`) when it is still running (`still_running`), did
not finish well (`not_complete`), its record no longer matches its chain
(`record_changed`), it was made while you had `learning: off` (`learning_off`), or it
called no tool (`no_steps`). Someone else's run is a 404. A stateless chat keeps no run
record, so it offers nothing to save.

## Review and save

**Skills → Drafts** (`frontend/src/features/skills/SkillDrafts.tsx`) lists your drafts
newest first. A draft shows:

- name, description and when to use it, each editable and labelled;
- each input with what it was in that run, to rename or relabel; an input can be
  removed, and the value from that run is then kept as written;
- each step with its tool, what it does (reads, changes a project file, acts outside
  MIZAN), **Asks first** and **Written afresh each time**, its arguments in words
  (`query = "weekly report {month}"`, `url = (the result of step 1: results[0].url)`),
  and Remove (refused while a later step uses its result);
- the SKILL.md exactly as it will be saved;
- a note when Amanah found words aimed at the AI in it.

**Save skill** keeps your edits and writes the SKILL.md into your own skills
(`installer.write_skill`, user scope). A name you already use is refused
(`name_taken`). A skill Amanah finds an instruction in is saved held, as any user skill
is, and waits for your **Trust** under Agent skills. Until you save, the loader never
sees a draft: it is not in `/api/agent-skills`, `activate_skill` or a chat.

The SKILL.md has sections **Inputs**, **Steps** (each changing step begins
**Asks first:**) and **When to ask**, so the agent can follow it as written whenever it
activates the skill.

## Running a saved recorded skill

The saved skill keeps its recipe (steps and inputs) beside it, pinned to the SKILL.md
it was saved as. Before [Athar](automatic-learning.md#athar-replay-of-verified-runs)
looks for a learned trace, `replay.run` checks whether your request asks for one of
your saved recorded skills (named by its words, or saying what its request said):

- **Every input known** (the request gives each one): the steps run in order through
  the agent's own tool gate (`_execute_tool_safe`: Izn, Wara', Satr, a Sakk receipt
  each) with no model call, inside `approvals.asking_first()`. Every step that changes
  something asks you now, in every mode, an earlier **Always** included; in an
  unattended run it is held. A declined or held step ends the run with what was done.
- **A step fails:** the replay stops there and never retries it as it was. The rest is
  handed to the model's loop with the skill activated, the reason ("step 2 failed: …"),
  and the earlier steps' results fenced as data.
- **An input left out, or more asked:** the loop runs with the skill activated.
- **No one to ask** (no approval context) while a step changes something, or a chat in
  plan mode: the loop runs instead, with the skill activated.
- **A stateless chat** never replays a recorded skill.

A skill whose SKILL.md was edited since it was saved, or that you turned off, is not
replayed. `MIZAN_SKILL_REPLAY` = `on` (default) | `off` turns replay off; the skill is
still a skill the agent can activate. It is your own decision, not something MIZAN
learned, so it runs whatever `MIZAN_REPLAY` says, and also with `learning: off`.

## Browser recordings

`POST /api/skills/recordings` takes what a paired browser recorded and makes a draft
from it, as a run does. The extension's **Record** button sends:

```json
{
  "device_id": "the paired device's id",
  "name": "renew-library-book",
  "steps": [
    {"kind": "goto", "url": "https://library.example.org/account"},
    {"kind": "click", "selector": "#renew", "label": "Renew"},
    {"kind": "fill", "selector": "input[name=card]", "label": "Card number", "parameter": "card"},
    {"kind": "press", "key": "Enter"}
  ]
}
```

- `goto` takes an `https` link only; `click` a selector and the visible label; `fill`
  a selector, the visible label and the **name of the input**, never the value typed:
  the model rejects any `value` field (422), so a typed value never reaches the server
  or the store. `press` takes Enter, Tab, Escape, ArrowDown, ArrowUp, Space or Backspace.
- 1 to 40 steps; unknown fields are refused.
- The draft becomes a [Shahid](shahid.md) read of the pages (`shahid_read`) and, when
  the recording clicked or pressed, a `shahid_submit` that sends only the requests the
  read held, asked first.

## Routes

All owner only: another person's run or draft is a 404. Lists are paged.

| Route | What it does |
|---|---|
| `POST /api/skills/drafts` | `{"run_id": "<32 hex>"}`: a draft from one of your runs |
| `POST /api/skills/recordings` | a draft from a browser recording (above) |
| `GET /api/skills/drafts?limit=&offset=` | your drafts, newest first (`items`, `total`) |
| `GET /api/skills/drafts/{id}` | one draft with its SKILL.md preview and Amanah findings |
| `PATCH /api/skills/drafts/{id}` | name, description, when to use, inputs (`rename`, `label`, `remove`), steps (`asks_first`, `remove`) |
| `POST /api/skills/drafts/{id}/save` | writes the SKILL.md; `{name, digest, held}` |
| `DELETE /api/skills/drafts/{id}` | deletes the draft (the run is kept) |

Making a draft counts against the chat message limit (`MIZAN_CHAT_PER_MINUTE`). At
most 100 drafts are kept per person (`too_many_drafts`).

## Where it is kept, and erased

Per person in `private/<sha256(owner)>/skill_drafts.sqlite3` (`secure_delete` on):
drafts with the chat their run belongs to, and saved skills' recipes. Erasing a chat
([Mahw](mahw.md)) erases the drafts from its runs and takes the chat out of a saved
skill's source; the skill itself is yours and stays until you remove it.
