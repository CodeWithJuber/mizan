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
- **What a tool does is never an input.** An argument that chooses what the tool does
  (`action`, `profile`, `method`, `mode`, `verb`, `operation`, `op`, `subcommand`,
  `language`: git `log` or `push`, an explore or a general sub-agent, a shell or a
  Python program) keeps the recorded value, even when you said that word. A request
  that needs another one is not this skill.
- **References.** A value an earlier step returned (a link from a search result) is
  written as "the result of step N" with its path (`results[0].url`), so a replay uses
  what that step returns next time.
- **Written afresh.** A literal is kept only when it is your own words: every word of
  three letters or more in it is one your request said. Anything else was written for
  that run, by the model or copied out of an earlier result (a note's text, a long
  argument, one with line breaks): it is not kept, the step says "written afresh each
  time", and that run goes the normal way, through the model's loop and the checks on
  its words (Sidq on quotes), not a replay. A value that held an instruction aimed at
  the AI ([Amanah](amanah.md)) is never kept either: the step says "withheld".
- **No Quran or hadith text.** Scripture comes from MIZAN's source on every run, so a
  draft never keeps it as a literal, whoever wrote it. Text counts as scripture only
  when MIZAN matches it against the source (`recorder.reading`): four or more words of
  an ayah in order in the Quran's text Iqtibas reads (the editions Fihris downloads),
  or in the Uthmani ayahs Lughah's seeds carry; or a quote given under the name of one
  of the six books (`hadith_index.citations`, the quotes Sidq's hadith check reads). A
  statistical guess is never a match. The step then says "(Quran or hadith text: quote
  it from MIZAN's source each time)" and is not replayed. A run whose request matches
  is refused (`scripture`), naming what matched ("This request quotes the Quran,
  94:6"): ask with its reference and save that run. A description, when to use or an
  input's label that matches is dropped (from the model) or refused (your edit, 422
  `scripture`, naming the match), and so is saving a SKILL.md that holds it.
- **Arabic text MIZAN could not check.** When the Quran's text is not read on the
  server (the editions are not downloaded, `MIZAN_IQTIBAS=off`) or the check fails,
  MIZAN says nothing about Arabic-script text either way and keeps none of it as
  written: your own words, as you said them, become an input you give each time (the
  draft says "MIZAN could not check these words against the Quran, so they are an
  input you give each time", and the SKILL.md shows no example of it); any other such
  text is written afresh ("MIZAN could not check this text against the Quran, so it is
  written afresh each time"). The draft is saved as usual. Such words are not kept
  by an edit either: a description, when to use or label in Arabic script, or keeping
  such an input's value instead, is refused (422 `unchecked`) until the check can
  read it. Known gap: a hadith quoted without naming its book ("The Prophet said: …")
  or an ayah's translation is not matched; the own-words rule above still keeps it
  out unless you typed those words yourself.
- **No secrets.** A value holding [Satr](satr.md)'s `[redacted:…]` placeholder says
  "(a secret was here: MIZAN never keeps it; ask the person for it)", and the step is
  not replayed: the placeholder is never sent as text.
- **Asks first.** Every step that changes something (`approvals.tool_category` is not
  `read`) is marked **Asks first**, whatever mode the original chat ran in, and stays
  so: an edit cannot turn it off. A step made after Amanah found an instruction in the
  run (a read you allowed once under its hold too) asks first as well. You may mark a
  read step to ask first too.

A model (Lisan, task `skill_prose`) writes only the prose: the skill's name, a
one-line description and when to use it. It is shown your request (fenced as data)
and the tool names, never a tool result. Each field is checked by Amanah and dropped
for MIZAN's plain default if it holds an instruction; a broken or unavailable model
leaves the defaults ("Does again what you asked: …").

A run is refused (409, with a `code`) when it is still running (`still_running`), did
not finish well (`not_complete`), its record no longer matches its chain
(`record_changed`), it was made while you had `learning: off` (`learning_off`), it
called no tool (`no_steps`), or its request matches the Quran or a hadith in MIZAN's
sources (`scripture`, naming what matched). Someone else's run is a 404. A stateless chat keeps no run
record, so it offers nothing to save.

## Review and save

**Skills → Drafts** (`frontend/src/features/skills/SkillDrafts.tsx`) lists your drafts
newest first. A draft shows:

- name, description and when to use it, each editable and labelled;
- each input with what it was in that run, to rename or relabel; an input can be
  removed, and the value from that run is then kept as written;
- each step with its tool, what it does (reads, changes a project file, acts outside
  MIZAN), **Asks first** and **Written afresh each time**, its arguments in words
  (`query = "weekly report {month}"`, `url = (the result of step 1: results[0].url)`,
  a page's words marked as such, a placeholder for text written afresh, withheld,
  Quran or hadith, or a secret), and Remove (refused while a later step uses its
  result);
- the SKILL.md exactly as it will be saved;
- a note when Amanah found words aimed at the AI in it, and the draft's own notes
  (`notes`) when it holds Arabic text MIZAN could not check against the Quran.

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

- **Every input known** (the request gives each one, of its kind): the steps run in
  order through the agent's own tool gate (`_execute_tool_safe`: Izn, Wara', Satr, a
  Sakk receipt each) with no model call. Before each step its arguments are filled,
  and whether it changes something is decided from those filled arguments by the
  live gate's own reading (`approvals.tool_category`, with the agent's read-only and
  shell readings), never from the flag saved with the draft: the saved **Asks first**
  can only make a step stricter (a read marked so asks too). Each step runs inside
  `approvals.asking_first()`: every step that changes something asks you now, in every
  mode, an earlier **Always** included; in an unattended run it is held. A declined or
  held step ends the run with what was done.
- **Values of their kind.** A name or a word you give is words only (letters, digits,
  spaces, apostrophes, hyphens); a file stays inside the project (no `..` or `.`
  segment); a link keeps the recorded scheme, host and port and names no one (no
  `user@`); an email, date, number, month or day reads as one. A value that does not
  fit is not bound, so the skill is not replayed.
- **Command lines.** A value bound into a shell command line (`bash`, `workspace_run`
  unless its recorded language is another one, and the other tools in
  `shell.COMMAND_LINES`) holds no shell character at all (`recorder.inert`): no `$`,
  backtick, quote, backslash, `;`, `&`, `|`, `<`, `>`, parentheses, braces, brackets,
  `*`, `?`, `!`, `~`, `#`, line break or other control, format or invisible character,
  in any Unicode form (NFKC, and punctuation named like one, such as a full-width `＄`
  or curly quotes), and it does not start with `-`. Otherwise the request is not a
  replay and goes the ordinary way through the model. Where it goes is read from the
  recorded command: in a plain place (and a whole field the tool puts into its
  command) it is also quoted (`shlex.quote`), so it stays one word; inside the
  command's own quotes it goes in as it is; inside a here-document, a substitution or
  a comment no value goes at all. An earlier step's result put into a command line
  follows the same rules. A single word can still stand where the recorded command had
  a word you gave (the program, for "run make"); the step's category is read from the
  filled command, so a change asks first.
- **A step fails:** the replay stops there and never retries it as it was. The rest is
  handed to the model's loop with the skill activated, the reason ("step 2 failed: …"),
  and the earlier steps' results fenced as data.
- **An input left out, a value not of its kind, a step written afresh, or more
  asked:** the loop runs with the skill activated, told which.
- **No one to ask** (no approval context: the WebSocket `task` message, `/api/tasks`,
  the federation route): a step saved as **Asks first**, or whose filled arguments
  change something, never runs. The loop runs instead, with the skill activated and
  told not to run those steps but to say which would run and ask you to send the
  request from a chat; its own tool calls pass the gate as any request on that path
  does. A chat in plan mode also hands the skill to the loop.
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
- A label is the page's words, outside text: kept as data and fenced in SKILL.md
  between `<<untrusted …>>` markers, never an instruction. A label holding an
  instruction aimed at the AI, or text MIZAN's sources match as Quran or hadith, is
  withheld and the recording is not replayed; an Arabic label MIZAN could not check
  is written afresh with the draft's note. A recording's name that matches scripture,
  or is Arabic text MIZAN could not check, is not used as its request.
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
