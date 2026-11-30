# MIZAN Standup for VS Code

Your MIZAN agents live in a VS Code sidebar: what each one is doing, whether it needs
you, its sub-agents, and your computer's Claude Code and Codex sessions when
`scripts/standup_reporter.py` reports them. The status bar counts what needs you.

## Set up

1. In MIZAN, make an API key: Settings → Account → API keys.
2. In VS Code, run **MIZAN: Set server address** (for example `https://mizan.example.com`;
   `http://` only for `localhost`) and **MIZAN: Set API key**. The key is kept in VS Code's
   secret storage (your system keychain), never in settings.
3. Open the MIZAN view in the activity bar. It refreshes every 5 seconds
   (`mizan.refreshSeconds`).

"Answer in the chat" opens the chat that needs you in your browser. **MIZAN: Open Standup
in the browser** opens the full page, with replays of earlier runs.

## Privacy

The extension calls only your MIZAN server (`GET /api/standup`), refuses redirects, and
shows what that page shows you. It sends nothing else and needs no other account.
