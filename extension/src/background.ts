/**
 * The extension's background: the connection to the person's MIZAN server, MIZAN's
 * own tab, the sites the person allowed, Stop and pause, and Record. Steps are carried
 * out by `execute` (lib/executor.ts) through the browser calls below.
 */

import { ext } from "./lib/api";
import { isOwnServer, patternsFor, serverOrigin, sitesFrom, siteOf, twin, whoAmI } from "./lib/checks";
import { Connection, type ConnectionState, type SocketLike } from "./lib/connection";
import { type Env, execute, lostAnswer, type PageRequest, type Tab, unreached } from "./lib/executor";
import { NetHold } from "./lib/hold";
import { Refusal, type RefusalCode } from "./lib/protocol";
import { Recording, type Seen } from "./lib/record";
import { claim, type Paired, sendRecording, stillPaired, unpair } from "./lib/server";
import { type Mode, Work } from "./lib/work";

const HOLD_RULE = 1;
const LOAD_MS = 30_000;
const SETTLE_MS = 700;
const KEEPALIVE = "mizan-keepalive";

interface Stored extends Partial<Paired> {
  listed?: string[];
}

let connection: Connection | undefined;
let state: ConnectionState | "unpaired" = "unpaired";
let mizanTab: number | undefined;
let recording: { tab: number; rec: Recording } | undefined;

// ── stored state ─────────────────────────────────────────────────────────

async function stored(): Promise<Stored> {
  return (await ext.storage.local.get(["server", "cred", "deviceId", "name", "account", "listed"])) as Stored;
}

function hostOf(server: string | undefined): string {
  try {
    return server ? new URL(server).hostname : "";
  } catch {
    return "";
  }
}

async function currentSites(): Promise<string[]> {
  const saved = await stored();
  const granted = (await ext.permissions.getAll()).origins ?? [];
  return sitesFrom(saved.listed ?? [], granted, hostOf(saved.server));
}

async function reportSites(): Promise<void> {
  connection?.send({ type: "sites", sites: await currentSites() });
}

// ── MIZAN's tab ──────────────────────────────────────────────────────────

async function rememberTab(id: number | undefined): Promise<void> {
  mizanTab = id;
  void netHold.tab(id);
  // storage.session may be missing (an older Safari): then the id lives in memory only.
  await ext.storage.session?.set({ mizanTab: id ?? null }).catch(() => undefined);
}

async function loadTab(): Promise<number | undefined> {
  if (mizanTab === undefined) {
    const found = ((await ext.storage.session?.get("mizanTab").catch(() => ({}))) ?? {}) as { mizanTab?: number };
    mizanTab = typeof found.mizanTab === "number" ? found.mizanTab : undefined;
  }
  return mizanTab;
}

function asTab(tab: chrome.tabs.Tab): Tab {
  return {
    id: tab.id ?? -1,
    windowId: tab.windowId,
    url: tab.url ?? "",
    title: tab.title ?? "",
    active: tab.active,
  };
}

async function getTab(id: number | undefined): Promise<chrome.tabs.Tab | undefined> {
  if (id === undefined) return undefined;
  try {
    return await ext.tabs.get(id);
  } catch {
    return undefined;
  }
}

function loaded(id: number, limit: number): Promise<void> {
  return new Promise((resolve) => {
    const done = () => {
      clearTimeout(timer);
      ext.tabs.onUpdated.removeListener(listen);
      resolve();
    };
    const listen = (tabId: number, change: { status?: string }) => {
      if (tabId === id && change.status === "complete") done();
    };
    const timer = setTimeout(done, limit);
    ext.tabs.onUpdated.addListener(listen);
    void getTab(id).then((tab) => {
      if (tab?.status === "complete" && tab.url && tab.url !== "about:blank") done();
    });
  });
}

async function inject(id: number): Promise<void> {
  await ext.scripting.executeScript({ target: { tabId: id, frameIds: [0] }, files: ["page.js"] });
}

async function toPage(id: number, message: Record<string, unknown>): Promise<unknown> {
  return await ext.tabs.sendMessage(id, message, { frameId: 0 });
}

async function tellMode(mode: Mode): Promise<void> {
  const id = await loadTab();
  if (id === undefined) return;
  // The network hold follows the mode (lib/hold.ts), but never drops in the middle of
  // an action: Stop or a pause then must not let what MIZAN's click tried to send go out.
  try {
    await toPage(id, { mizan: "mode", mode });
  } catch {
    if (mode === "idle") return;
    try {
      await inject(id);
      await toPage(id, { mizan: "mode", mode });
    } catch {
      // Not a page the extension may enter (another site): no bar there.
    }
  }
}

async function applyHold(id: number | undefined): Promise<void> {
  const rules: chrome.declarativeNetRequest.Rule[] =
    id !== undefined
    ? [
        {
          id: HOLD_RULE,
          priority: 1,
          action: { type: "block" as chrome.declarativeNetRequest.RuleActionType },
          condition: {
            tabIds: [id],
            requestMethods: ["post", "put", "patch", "delete", "connect", "other"] as `${chrome.declarativeNetRequest.RequestMethod}`[],
          },
        },
      ]
    : [];
  await ext.declarativeNetRequest.updateSessionRules({ removeRuleIds: [HOLD_RULE], addRules: rules });
}

// The session rule outlives a restarted service worker: it is cleared first, then put
// back below if MIZAN was working in its tab when the browser restarted the worker.
const netHold = new NetHold(
  applyHold,
  ext.declarativeNetRequest.updateSessionRules({ removeRuleIds: [HOLD_RULE] }),
);

const work = new Work(
  (mode) => {
    void tellMode(mode);
    void netHold.mode(mode);
  },
  (saved) => {
    // storage.session may be missing (an older Safari): then a restart starts idle.
    void ext.storage.session?.set({ mizanWork: saved }).catch(() => undefined);
  },
);

async function restoreWork(): Promise<void> {
  try {
    await netHold.tab(await loadTab());
    const found = ((await ext.storage.session?.get("mizanWork")) ?? {}) as { mizanWork?: unknown };
    work.restore(found.mizanWork);
  } catch (error) {
    console.warn("MIZAN: what the last worker was doing could not be read", error);
  }
}

void restoreWork();

const env: Env = {
  sites: currentSites,
  async tab() {
    const tab = await getTab(await loadTab());
    return tab ? asTab(tab) : null;
  },
  async open(url) {
    let tab = await getTab(await loadTab());
    if (tab?.id !== undefined) {
      await ext.tabs.update(tab.id, { url });
    } else {
      tab = await ext.tabs.create({ url, active: true });
      await rememberTab(tab.id);
    }
    const id = tab.id as number;
    await new Promise((resolve) => setTimeout(resolve, 100));
    await loaded(id, LOAD_MS);
    const now = (await getTab(id)) ?? tab;
    if (siteOf(now.url ?? "") && (await currentSites()).includes(siteOf(now.url ?? ""))) {
      await tellMode(work.mode);
    }
    return asTab(now);
  },
  async settle(tab) {
    await new Promise((resolve) => setTimeout(resolve, SETTLE_MS));
    const now = await getTab(tab.id);
    if (now?.status === "loading") await loaded(tab.id, 10_000);
    const after = await getTab(tab.id);
    if (after && work.mode !== "idle") await tellMode(work.mode);
    return after ? asTab(after) : null;
  },
  async page(tab, request: PageRequest) {
    let answer: { ok?: boolean; result?: Record<string, unknown>; code?: string; words?: string } | undefined;
    try {
      answer = (await toPage(tab.id, { mizan: "step", request })) as typeof answer;
    } catch (error) {
      if (!unreached(error)) return lostAnswer(request);
      try {
        await inject(tab.id);
        await tellMode(work.mode);
        answer = (await toPage(tab.id, { mizan: "step", request })) as typeof answer;
      } catch {
        throw new Refusal("failed", "The extension could not reach the page in MIZAN's tab.");
      }
    }
    if (!answer?.ok) {
      throw new Refusal((answer?.code ?? "failed") as RefusalCode, answer?.words ?? "The page refused this step.");
    }
    return answer.result ?? {};
  },
  async capture(tab) {
    return await ext.tabs.captureVisibleTab(tab.windowId, { format: "jpeg", quality: 70 });
  },
  async bar(tab, shown) {
    try {
      await toPage(tab.id, { mizan: "bar", state: shown });
    } catch {
      // No bar to move.
    }
  },
  async hold(tab, on) {
    if (on) await netHold.begin(tab.id, false);
    else await netHold.end(false);
  },
  async lift(tab, on) {
    if (on) await netHold.begin(tab.id, true);
    else await netHold.end(true);
  },
  held: () => netHold.take(),
  sleep: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
};

// ── the connection ───────────────────────────────────────────────────────

async function forgetSite(host: string): Promise<void> {
  const saved = await stored();
  const drop = new Set([host, twin(host)]);
  await ext.storage.local.set({ listed: (saved.listed ?? []).filter((h) => !drop.has(h)) });
  for (const pattern of patternsFor(host)) {
    await ext.permissions.remove({ origins: [pattern] }).catch(() => false);
  }
  await reportSites();
}

async function connect(): Promise<void> {
  const saved = await stored();
  if (!saved.server || !saved.cred) {
    state = "unpaired";
    return;
  }
  if (connection) {
    connection.start();
    return;
  }
  const { server, cred } = saved;
  connection = new Connection(
    server,
    cred,
    (url, protocols) => new WebSocket(url, protocols) as unknown as SocketLike,
    {
      step: (raw) => execute(raw, env, work),
      hello: () => undefined,
      forget: (host) => void forgetSite(host),
      open: () => void reportSites(),
      state: (now) => {
        state = now;
        if (now === "revoked") void dropPairing();
      },
      stillPaired: () => stillPaired(fetch, server, cred),
    },
  );
  connection.start();
}

async function dropPairing(): Promise<void> {
  connection?.stop();
  connection = undefined;
  await ext.storage.local.remove(["cred", "deviceId", "name", "account"]);
}

async function pair(address: string, code: string): Promise<void> {
  const server = serverOrigin(address);
  const paired = await claim(fetch, server, code, whoAmI(navigator.userAgent));
  connection?.stop();
  connection = undefined;
  await ext.storage.local.set({ ...paired });
  state = "offline";
  await connect();
}

async function disconnect(): Promise<void> {
  const saved = await stored();
  if (saved.server && saved.cred) await unpair(fetch, saved.server, saved.cred).catch(() => undefined);
  await dropPairing();
  state = "unpaired";
}

// ── allowing sites ───────────────────────────────────────────────────────

async function allow(host: string): Promise<void> {
  const saved = await stored();
  if (!host || isOwnServer(host, hostOf(saved.server))) {
    throw new Error("MIZAN's own server cannot be a site it uses.");
  }
  const granted = new Set((await ext.permissions.getAll()).origins ?? []);
  const hosts = [host, twin(host)].filter((h) => h && granted.has(`*://${h}/*`));
  if (!hosts.length) throw new Error("Your browser did not allow that site.");
  await ext.storage.local.set({ listed: [...new Set([...(saved.listed ?? []), ...hosts])] });
  await reportSites();
}

// ── Record ───────────────────────────────────────────────────────────────

async function startRecording(tabId: number): Promise<void> {
  const tab = await getTab(tabId);
  const url = tab?.url ?? "";
  if (!(await currentSites()).includes(siteOf(url))) {
    throw new Error("Allow this site first: MIZAN records only on sites you allowed.");
  }
  const rec = new Recording();
  if (!rec.start(url)) throw new Error("Record works on https pages only.");
  recording = { tab: tabId, rec };
  await inject(tabId);
  await toPage(tabId, { mizan: "record", on: true });
}

async function stopRecording(): Promise<void> {
  const was = recording;
  recording = undefined;
  if (was) await toPage(was.tab, { mizan: "record", on: false }).catch(() => undefined);
}

async function finishRecording(name: string): Promise<string> {
  const saved = await stored();
  if (!recording) throw new Error("Nothing is being recorded.");
  if (!saved.server || !saved.cred || !saved.deviceId) throw new Error("Connect this browser to MIZAN first.");
  const body = recording.rec.body(saved.deviceId, name);
  const page = await sendRecording(fetch, saved.server, saved.cred, body);
  await stopRecording();
  await ext.tabs.create({ url: page });
  return page;
}

// ── status for the popup ─────────────────────────────────────────────────

async function status(): Promise<Record<string, unknown>> {
  const saved = await stored();
  return {
    paired: Boolean(saved.cred),
    server: saved.server ?? "",
    account: saved.account ?? "",
    name: saved.name ?? "",
    state: saved.cred ? (connection?.online ? "online" : state === "revoked" ? "revoked" : "offline") : "unpaired",
    mode: work.mode,
    sites: await currentSites(),
    recording: recording ? { steps: recording.rec.steps.length, full: recording.rec.full } : null,
  };
}

// ── messages ─────────────────────────────────────────────────────────────

const fromExtensionPage = (sender: chrome.runtime.MessageSender) =>
  sender.id === ext.runtime.id && typeof sender.url === "string" && sender.url.startsWith(ext.runtime.getURL(""));

async function fromPopup(message: Record<string, unknown>): Promise<unknown> {
  switch (message.mizan) {
    case "status":
      return await status();
    case "pair":
      await pair(String(message.server ?? ""), String(message.code ?? ""));
      return await status();
    case "disconnect":
      await disconnect();
      return await status();
    case "allow":
      await allow(String(message.host ?? ""));
      return await status();
    case "remove":
      await forgetSite(String(message.host ?? ""));
      return await status();
    case "stop":
      work.stop();
      return await status();
    case "continue":
      work.resume();
      return await status();
    case "record-start":
      await startRecording(Number(message.tab));
      return await status();
    case "record-send":
      return { page: await finishRecording(String(message.name ?? "")) };
    case "record-discard":
      await stopRecording();
      return await status();
    default:
      throw new Error("Unknown request.");
  }
}

ext.runtime.onMessage.addListener((raw: unknown, sender, respond) => {
  if (!raw || typeof raw !== "object") return false;
  const message = raw as Record<string, unknown>;
  const tabId = sender.tab?.id;
  if (sender.id !== ext.runtime.id) return false;
  // From the page script in MIZAN's tab: only the person's own controls.
  if (tabId !== undefined && !fromExtensionPage(sender)) {
    if (tabId === mizanTab) {
      if (message.mizan === "stop") work.stop();
      else if (message.mizan === "continue") work.resume();
      else if (message.mizan === "person") work.person();
    }
    if (recording && tabId === recording.tab) {
      if (message.mizan === "recorded") recording.rec.add(message.seen as Seen);
      else if (message.mizan === "record-done") void ext.action.openPopup?.().catch(() => undefined);
    }
    return false;
  }
  if (!fromExtensionPage(sender)) return false;
  fromPopup(message).then(
    (answer) => respond({ ok: true, answer }),
    (error: unknown) => respond({ ok: false, error: error instanceof Error ? error.message : "Something failed." }),
  );
  return true;
});

ext.tabs.onRemoved.addListener((tabId) => {
  if (tabId === mizanTab) void rememberTab(undefined);
  if (recording?.tab === tabId) recording = undefined;
});

ext.tabs.onUpdated.addListener((tabId, change) => {
  if (change.status !== "complete") return;
  if (recording?.tab === tabId) {
    void inject(tabId)
      .then(() => toPage(tabId, { mizan: "record", on: true }))
      .catch(() => undefined);
  }
});

ext.webRequest.onBeforeRequest.addListener((details) => {
  netHold.note(details);
  return undefined;
}, { urls: ["<all_urls>"] });
ext.webRequest.onErrorOccurred.addListener((details) => netHold.note(details), { urls: ["<all_urls>"] });

ext.permissions.onAdded.addListener(() => void reportSites());
ext.permissions.onRemoved.addListener(() => void reportSites());

ext.alarms.create(KEEPALIVE, { periodInMinutes: 0.5 });
ext.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === KEEPALIVE) void connect();
});
ext.runtime.onStartup.addListener(() => void connect());
ext.runtime.onInstalled.addListener(() => void connect());
void connect();
