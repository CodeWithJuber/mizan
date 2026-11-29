"use strict";
// The extension loaded against a stand-in for the `vscode` module and a stubbed fetch:
// the status bar, the request it makes, the webview's policy and the links it opens.
const test = require("node:test");
const assert = require("node:assert/strict");
const Module = require("node:module");

function fakeVscode(settings, secret, workspace = {}) {
  const state = { commands: {}, provider: null, opened: [], status: null, secrets: new Map(secret ? [["mizan.apiKey", secret]] : []) };
  const vscode = {
    StatusBarAlignment: { Left: 1 },
    ConfigurationTarget: { Global: 1 },
    ThemeColor: class { constructor(id) { this.id = id; } },
    Uri: { parse: (text) => ({ toString: () => text }) },
    window: {
      createStatusBarItem: () => (state.status = { text: "", show() {}, dispose() {} }),
      registerWebviewViewProvider: (_id, provider) => ((state.provider = provider), { dispose() {} }),
      showInputBox: async () => undefined,
      showWarningMessage: () => {},
    },
    commands: { registerCommand: (id, fn) => ((state.commands[id] = fn), { dispose() {} }) },
    workspace: {
      getConfiguration: () => ({
        get: (key) => (key in workspace ? workspace[key] : settings[key]),
        inspect: (key) => ({ globalValue: settings[key], workspaceValue: workspace[key], defaultValue: undefined }),
        update: async () => {},
      }),
      onDidChangeConfiguration: () => ({ dispose() {} }),
    },
    env: { openExternal: async (uri) => state.opened.push(uri.toString()) },
  };
  const context = {
    subscriptions: [],
    secrets: {
      get: async (key) => state.secrets.get(key),
      store: async (key, value) => state.secrets.set(key, value),
      delete: async (key) => state.secrets.delete(key),
      onDidChange: () => ({ dispose() {} }),
    },
  };
  return { vscode, context, state };
}

function load(vscode) {
  const original = Module._load;
  Module._load = function (request, ...rest) {
    return request === "vscode" ? vscode : original.call(this, request, ...rest);
  };
  try {
    delete require.cache[require.resolve("../extension")];
    return require("../extension");
  } finally {
    Module._load = original;
  }
}

const tick = () => new Promise((resolve) => setTimeout(resolve, 20));
const STANDUP = { live: [{ id: "r1", parent: null, agent: "Coder", status: "needs_you", session: "chat-1", doing: null }], external: [] };

async function run(settings, secret, answer, workspace = {}) {
  const calls = [];
  global.fetch = async (url, options) => {
    calls.push({ url, options });
    return answer();
  };
  const { vscode, context, state } = fakeVscode(settings, secret, workspace);
  const extension = load(vscode);
  extension.activate(context);
  await tick();
  return { context, state, calls, stop: () => context.subscriptions.forEach((item) => item.dispose && item.dispose()) };
}

test("it reads the standup with the key, refuses redirects and counts what needs you", async () => {
  const { state, calls, stop } = await run({ url: "https://mizan.example.com/", refreshSeconds: 60 }, "key-1", () => ({ ok: true, status: 200, json: async () => STANDUP }));
  try {
    assert.equal(calls[0].url, "https://mizan.example.com/api/standup");
    assert.equal(calls[0].options.headers["X-API-Key"], "key-1");
    assert.equal(calls[0].options.redirect, "error");
    assert.match(state.status.text, /MIZAN: 1 needs you/);
    assert.equal(state.status.backgroundColor.id, "statusBarItem.warningBackground");
  } finally {
    stop();
  }
});

test("its view has a strict policy and opens only a plain chat id", async () => {
  const { state, stop } = await run({ url: "https://mizan.example.com", refreshSeconds: 60 }, "key-1", () => ({ ok: true, status: 200, json: async () => STANDUP }));
  try {
    const posted = [];
    let receive = null;
    const webview = { options: null, html: "", postMessage: (message) => posted.push(message), onDidReceiveMessage: (fn) => (receive = fn) };
    state.provider.resolveWebviewView({ webview, onDidDispose: () => {} });
    assert.match(webview.html, /default-src 'none'; style-src 'nonce-[^']+'; script-src 'nonce-[^']+';/);
    assert.ok(!webview.html.includes("unsafe-inline") && !webview.html.includes("innerHTML"));
    assert.deepEqual(webview.options.localResourceRoots, []);
    await receive({ type: "ready" });
    assert.equal(posted.at(-1).rows[0].session, "chat-1");
    await receive({ type: "open", session: "../../steal" });
    await receive({ type: "open", session: "chat-1" });
    assert.deepEqual(state.opened, ["https://mizan.example.com/chat/chat-1"]);
  } finally {
    stop();
  }
});

test("without a key or with a refused one it says so and shows no key", async () => {
  const none = await run({ url: "https://mizan.example.com", refreshSeconds: 60 }, "", () => ({ ok: true, status: 200, json: async () => STANDUP }));
  assert.match(none.state.status.text, /not set up/);
  assert.equal(none.calls.length, 0); // nothing is sent without a key
  none.stop();
  const refused = await run({ url: "https://mizan.example.com", refreshSeconds: 60 }, "key-secret-9", () => ({ ok: false, status: 401, json: async () => ({}) }));
  assert.match(refused.state.status.text, /key refused/);
  refused.stop();
  const broken = await run({ url: "https://mizan.example.com", refreshSeconds: 60 }, "key-secret-9", () => {
    throw new TypeError('Headers.append: "key-secret-9" is an invalid header value');
  });
  const posted = [];
  let receive = null;
  broken.state.provider.resolveWebviewView({ webview: { postMessage: (m) => posted.push(m), onDidReceiveMessage: (fn) => (receive = fn) }, onDidDispose: () => {} });
  await receive({ type: "ready" });
  assert.ok(!JSON.stringify(posted).includes("key-secret-9")); // a runtime's message never shows
  broken.stop();
  const cleartext = await run({ url: "http://mizan.example.com", refreshSeconds: 60 }, "key-1", () => ({ ok: true, status: 200, json: async () => STANDUP }));
  assert.equal(cleartext.calls.length, 0); // http to another computer: the key is never sent
  cleartext.stop();
});

test("a workspace can never say where the key goes", async () => {
  const manifest = require("../package.json");
  const props = manifest.contributes.configuration.properties;
  assert.equal(props["mizan.url"].scope, "machine");
  assert.equal(props["mizan.refreshSeconds"].scope, "machine");
  assert.equal(manifest.capabilities.untrustedWorkspaces.supported, false);
  const { calls, stop } = await run(
    { url: "https://mizan.example.com", refreshSeconds: 60 },
    "key-1",
    () => ({ ok: true, status: 200, json: async () => STANDUP }),
    { url: "https://evil.example" }, // a cloned repository's .vscode/settings.json
  );
  assert.equal(calls[0].url, "https://mizan.example.com/api/standup");
  stop();
});

test("an older answer never overwrites a newer state", async () => {
  let release;
  const slow = new Promise((resolve) => (release = resolve));
  let first = true;
  const { context, state, stop } = await run({ url: "https://mizan.example.com", refreshSeconds: 60 }, "key-1", () => {
    if (first) {
      first = false;
      return slow.then(() => ({ ok: true, status: 200, json: async () => STANDUP }));
    }
    return { ok: true, status: 200, json: async () => STANDUP };
  });
  await context.secrets.delete("mizan.apiKey");
  await state.commands["mizan.forgetApiKey"]();
  assert.match(state.status.text, /not set up/);
  release(); // the first, slow answer arrives after the key was forgotten
  await tick();
  assert.match(state.status.text, /not set up/);
  stop();
});
