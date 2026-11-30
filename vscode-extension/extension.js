// MIZAN Standup for VS Code: your agents live in a sidebar, and a status bar count of what
// needs you. It reads GET /api/standup from your MIZAN server with your API key, which is
// kept in VS Code's secret storage (the system keychain), never in settings.
"use strict";

const vscode = require("vscode");
const crypto = require("crypto");
const { rows, serverUrl, summary } = require("./standup");

const SECRET = "mizan.apiKey";

/** A setting from the user's own settings only: a workspace never says where the key goes. */
function setting(name, fallback) {
  const found = vscode.workspace.getConfiguration("mizan").inspect(name);
  const value = found && found.globalValue !== undefined ? found.globalValue : found && found.defaultValue;
  return value === undefined ? fallback : value;
}

function activate(context) {
  const status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 50);
  status.command = "workbench.view.extension.mizan";
  status.text = "MIZAN";
  status.tooltip = "MIZAN Standup";
  status.show();
  context.subscriptions.push(status);

  let latest = null; // { data } or { error }
  let view = null;
  let timer = null;
  let generation = 0; // the newest refresh wins: an older answer never overwrites it
  let inFlight = 0; // requests still out

  const post = () => {
    if (view) view.webview.postMessage(latest && latest.error ? { error: latest.error } : { rows: rows(latest && latest.data) });
  };

  const refresh = async () => {
    const mine = ++generation;
    const address = serverUrl(setting("url", ""));
    const key = await context.secrets.get(SECRET);
    if (mine !== generation) return;
    if (address.error || !key) {
      latest = { error: address.error || "Set your MIZAN API key (MIZAN: Set API key)." };
      status.text = "$(circle-slash) MIZAN: not set up";
      status.backgroundColor = undefined;
      post();
      return;
    }
    inFlight += 1;
    try {
      const response = await fetch(`${address.url}/api/standup`, {
        headers: { "X-API-Key": key, Accept: "application/json" },
        redirect: "error", // the key is never sent on to wherever a redirect points
        signal: AbortSignal.timeout(10_000),
      });
      if (mine !== generation) return;
      if (response.status === 401 || response.status === 403) {
        latest = { error: "MIZAN refused the API key. Set it again with MIZAN: Set API key." };
        status.text = "$(key) MIZAN: key refused";
        status.backgroundColor = undefined;
        post();
        return;
      }
      if (!response.ok) throw new Error(`MIZAN answered ${Number(response.status)}`);
      const data = await response.json();
      if (mine !== generation) return;
      latest = { data };
      const said = summary(data);
      status.text = `${said.needsYou ? "$(bell-dot)" : "$(pulse)"} ${said.text}`;
      status.backgroundColor = said.needsYou ? new vscode.ThemeColor("statusBarItem.warningBackground") : undefined;
    } catch (error) {
      if (mine !== generation) return;
      // A fixed message: a runtime's own error text could quote a header, and so the key.
      const answered = error && /^MIZAN answered \d+$/.test(error.message || "") ? error.message : "";
      latest = { error: answered ? `${answered}.` : "MIZAN could not be reached. Check the address, the network and the key." };
      status.text = "$(warning) MIZAN: not reached";
      status.backgroundColor = undefined;
    } finally {
      inFlight -= 1;
    }
    post();
  };

  const schedule = () => {
    if (timer) clearInterval(timer);
    const every = Number(setting("refreshSeconds", 5)) || 5;
    // A tick while a request is still out waits for the next one: requests never pile up.
    timer = setInterval(() => inFlight > 0 || void refresh(), Math.max(2, Math.min(300, every)) * 1000);
  };
  context.subscriptions.push({ dispose: () => timer && clearInterval(timer) });

  context.subscriptions.push(
    vscode.window.registerWebviewViewProvider("mizan.standup", {
      resolveWebviewView(webviewView) {
        view = webviewView;
        webviewView.webview.options = { enableScripts: true, localResourceRoots: [] };
        webviewView.webview.html = page(webviewView.webview);
        webviewView.webview.onDidReceiveMessage(async (message) => {
          if (message && message.type === "open" && typeof message.session === "string" && /^[A-Za-z0-9_-]{1,100}$/.test(message.session)) {
            const address = serverUrl(setting("url", ""));
            if (address.url) await vscode.env.openExternal(vscode.Uri.parse(`${address.url}/chat/${message.session}`));
          } else if (message && message.type === "ready") {
            post();
          }
        });
        webviewView.onDidDispose(() => {
          view = null;
        });
      },
    }),
    vscode.commands.registerCommand("mizan.setServer", async () => {
      const value = await vscode.window.showInputBox({
        prompt: "Your MIZAN server",
        placeHolder: "https://mizan.example.com",
        value: setting("url", ""),
        validateInput: (text) => serverUrl(text).error || null,
      });
      if (value !== undefined) {
        await vscode.workspace.getConfiguration("mizan").update("url", serverUrl(value).url, vscode.ConfigurationTarget.Global);
        await refresh();
      }
    }),
    vscode.commands.registerCommand("mizan.setApiKey", async () => {
      const value = await vscode.window.showInputBox({
        prompt: "Your MIZAN API key (Settings → Account → API keys). Kept in the system keychain.",
        password: true,
        ignoreFocusOut: true,
      });
      if (value) {
        await context.secrets.store(SECRET, value.trim());
        await refresh();
      }
    }),
    vscode.commands.registerCommand("mizan.forgetApiKey", async () => {
      await context.secrets.delete(SECRET);
      await refresh();
    }),
    vscode.commands.registerCommand("mizan.refresh", () => refresh()),
    vscode.commands.registerCommand("mizan.openInBrowser", async () => {
      const address = serverUrl(setting("url", ""));
      if (address.url) await vscode.env.openExternal(vscode.Uri.parse(`${address.url}/agents/standup`));
      else vscode.window.showWarningMessage(address.error);
    }),
    vscode.workspace.onDidChangeConfiguration((event) => {
      if (event.affectsConfiguration("mizan")) {
        schedule();
        void refresh();
      }
    }),
    context.secrets.onDidChange((event) => {
      if (event.key === SECRET) void refresh();
    }),
  );

  schedule();
  void refresh();
}

/** The view: a strict policy (no remote content, this one script), data set as text. */
function page(webview) {
  const nonce = crypto.randomBytes(16).toString("base64");
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'nonce-${nonce}'; script-src 'nonce-${nonce}';">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style nonce="${nonce}">
  body { font-family: var(--vscode-font-family); font-size: var(--vscode-font-size); color: var(--vscode-foreground); padding: 0 8px; }
  .group { margin: 10px 0 4px; font-size: 11px; text-transform: none; color: var(--vscode-descriptionForeground); }
  .run { border-left: 3px solid var(--vscode-panel-border); padding: 4px 8px; margin: 6px 0; }
  .run.needs_you { border-color: var(--vscode-notificationsWarningIcon-foreground); }
  .run.blocked { border-color: var(--vscode-errorForeground); }
  .run.working { border-color: var(--vscode-testing-iconPassed); }
  .run.stalled { border-color: var(--vscode-editorWarning-foreground); }
  .run.waiting { border-color: var(--vscode-textLink-foreground); }
  .title { font-weight: 600; }
  .label { float: right; font-size: 11px; }
  .muted { color: var(--vscode-descriptionForeground); }
  button { margin-top: 4px; color: var(--vscode-button-foreground); background: var(--vscode-button-background); border: 0; padding: 2px 8px; cursor: pointer; }
  button:focus-visible { outline: 1px solid var(--vscode-focusBorder); }
</style></head>
<body><div id="root" aria-live="polite"><p class="muted">Loading…</p></div>
<script nonce="${nonce}">
  const vscode = acquireVsCodeApi();
  const root = document.getElementById("root");
  const el = (tag, cls, text) => { const node = document.createElement(tag); if (cls) node.className = cls; if (text) node.textContent = text; return node; };
  window.addEventListener("message", (event) => {
    const message = event.data || {};
    root.replaceChildren();
    if (message.error) { root.append(el("p", "muted", message.error)); return; }
    const list = message.rows || [];
    if (!list.length) { root.append(el("p", "muted", "No agent is working now.")); return; }
    let group = null;
    for (const row of list) {
      if (row.group !== group) { group = row.group; root.append(el("div", "group", group === "MIZAN" ? "MIZAN agents" : "On " + group)); }
      const box = el("div", "run " + row.status);
      const head = el("div", "title", row.title);
      head.append(el("span", "label", row.label));
      box.append(head);
      if (row.detail) box.append(el("div", "", row.detail));
      if (row.doing) box.append(el("div", "muted", row.doing));
      for (const child of row.children || []) box.append(el("div", "muted", "↳ " + child));
      if (row.session) {
        const open = el("button", "", "Answer in the chat");
        open.addEventListener("click", () => vscode.postMessage({ type: "open", session: row.session }));
        box.append(open);
      }
      root.append(box);
    }
  });
  vscode.postMessage({ type: "ready" });
</script></body></html>`;
}

function deactivate() {}

module.exports = { activate, deactivate };
