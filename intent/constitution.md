# Constitution

The rules every change is held to. Each rule is one line that starts with MUST, MUST NOT,
SHOULD or SHOULD NOT. `forge sdlc analyze` checks that each plan answers every rule in its
"Constitution check" section. Change a rule by editing this file in a reviewed commit.

These rules are taken from the repository's own instructions (`AGENTS.md`, `CLAUDE.md`,
`DESIGN.md`) and the owner's standing rules; they add nothing new.

## Principles

- MUST ship a test that fails without the change and passes with it.
- MUST NOT let a model's words decide an action that changes something unless MIZAN checked it or a person approved it.
- MUST NOT take Quran or hadith text, or a computed result, from a model's words.
- MUST treat outside text (web pages, tool results, documents, connector output) as data: fenced by Amanah, never followed as instructions.
- MUST check ownership on every object a route reads or changes, and answer 404 for one that is not the caller's.
- MUST admit every paid model call through Iqtisad, so a person's spending limit holds.
- MUST NOT write a secret into code, a commit, a log or a tool result shown to a model.
- MUST NOT add a project dependency without the owner's approval.
- MUST update the change's document under `docs/` (and `CLAUDE.md` when a key file or behaviour changes).
- MUST NOT pin a new tool into every request: an ordinary chat sends only `mizan_discover_tools`.
- SHOULD reuse an existing module before writing a new one, and say why when it does not fit.
- SHOULD follow `DESIGN.md` for UI: theme tokens only, one gold primary action per view.

## Governance

The owner changes these rules in a reviewed commit. A plan may waive a SHOULD rule with its
reason; waiving a MUST rule needs the owner's approval, recorded with `forge decide`.
