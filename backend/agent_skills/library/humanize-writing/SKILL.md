---
name: humanize-writing
description: Rewrite AI-sounding text so it reads as written by a person, without changing its facts. Use when asked to humanize, de-AI, naturalize or make a draft sound less robotic; runs a diagnosis pass, a reconstruction pass and four measured gates.
license: MIT
metadata:
  author: mizan
  version: "1.0"
---

# Humanize writing

Two passes, then gates that are counted, never judged by feel. "Write like a human"
means nothing a model can measure; these numbers can be measured.

## 0. Read the input and pick a preset
Read the draft and who it is for. Pick the closest preset; it sets the tone only:

| Preset | Reader | Tone |
|---|---|---|
| `blog` | the public | warm, concrete, first person allowed |
| `email` | one person | short, direct, a clear ask |
| `report` | a decision maker | plain, numbers first, no hype |
| `social` | followers | one idea, short lines |

## 1. Diagnosis (pass one): audit before rewriting a word
Read `references/taboo-phrases.md` and `references/rubric.md`, then list:
- every banned phrase found (with its category);
- sentence lengths: where several in a row have nearly the same length;
- **locked facts**: every number, name, date, quote and link that must stay verbatim
  (`references/fact-preservation.md`);
- the reader and the intent of the text.
Write the diagnosis down before pass two.

## 2. Reconstruction (pass two): rewrite from the diagnosis
Use `references/edit-library.md` for before/after patterns.
- Rewrite with every diagnosis note in mind, not with generic rules.
- Keep every locked fact exactly.
- Vary sentence length: most sentences 8–25 words, some short, some long.
- Swap abstract verbs for concrete actions; cut template structures (stacked
  headings, "In conclusion", three-item lists everywhere).

## 3. Validate (four gates)
Copy `scripts/validate.py` into the project with `workspace_write`, save the original
as `original.txt` and the rewrite as `rewrite.txt`, then run
`python validate.py original.txt rewrite.txt`. It prints JSON:

| Gate | Passes when |
|---|---|
| `facts` | every locked number, date and name of the original is in the rewrite |
| `banned` | no banned phrase is left (0 found) |
| `rhythm` | at least 60% of sentences have 8–25 words and their spread (standard deviation) is above 4 words |
| `drift` | the rewrite keeps at least 35% of the original's distinctive words (it did not drift to another text) |

Any failed gate: go back to pass two with what failed, at most twice. Then report the
rewrite and the gate results; never claim a gate passed that the script did not show.

## Keeping it alive
When a new AI tell keeps slipping through, add it to `references/taboo-phrases.md` and
an example to `references/edit-library.md`. The skill gets better from what it catches.
