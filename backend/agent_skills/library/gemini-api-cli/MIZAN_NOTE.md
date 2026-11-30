# MIZAN's note on this skill

This skill is Google's `gemini-api-cli` (google-gemini/gemini-skills, Apache-2.0),
vendored unchanged at the commit in `../GEMINI_SKILLS.lock.json`. This note is MIZAN's
own file, not part of the upstream skill.

- **The install line.** `SKILL.md` installs the CLI with
  `curl -fsSL https://raw.githubusercontent.com/google-gemini/gemini-api-cli/main/scripts/install.sh | bash`.
  That pipes an unpinned script, whatever `main` holds at that moment, into a shell
  without anyone reading it. MIZAN asks the person before running any command that runs
  a downloaded script this way, in every permission mode (`auto` and "Always" included).
  It holds the command when no one is watching, and refuses it when no one can be asked
  (Wara', `docs/wara.md`). Setting `GEMINI_VERSION=<tag>` pins the release the script
  installs, but the script itself still comes from `main`.
- **Network and key.** The CLI calls `generativelanguage.googleapis.com` with
  `GEMINI_API_KEY`. MIZAN never hands its own provider key to the sandbox, and the
  sandbox reaches only the hosts its administrator allows (`docs/agent-skills.md`).
