/** The extension's popup (also its options page): pair, the sites MIZAN may use,
 * Stop, Record and Disconnect. Permissions are asked for here, from the person's click. */

import { ext } from "../lib/api";
import { patternsFor, serverOrigin, siteOf } from "../lib/checks";

interface Status {
  paired: boolean;
  server: string;
  account: string;
  name: string;
  state: "online" | "offline" | "revoked" | "unpaired";
  mode: "idle" | "working" | "paused" | "stopped";
  sites: string[];
  recording: { steps: number; full: boolean } | null;
}

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;

async function ask<T>(message: Record<string, unknown>): Promise<T> {
  const answer = (await ext.runtime.sendMessage(message)) as { ok: boolean; answer?: T; error?: string };
  if (!answer?.ok) throw new Error(answer?.error ?? "The extension did not answer.");
  return answer.answer as T;
}

let activeTab: chrome.tabs.Tab | undefined;
let last: Status | undefined;

function hostOf(server: string): string {
  try {
    return new URL(server).hostname;
  } catch {
    return "";
  }
}

function render(status: Status): void {
  last = status;
  const pill = $("state");
  const words = { online: "Connected", offline: "Not connected", revoked: "Removed", unpaired: "Not paired" };
  pill.textContent = words[status.state];
  pill.classList.toggle("online", status.state === "online");
  const paired = status.paired && status.state !== "revoked";
  $("pair").hidden = paired;
  $("paired").hidden = !paired;
  if (!paired) {
    const server = $<HTMLInputElement>("server");
    if (!server.value && status.server) server.value = hostOf(status.server);
    if (status.state === "revoked") {
      $("pair-error").textContent = "MIZAN removed this browser. Make a new code in Settings → Devices to connect it again.";
    }
    return;
  }
  $("who").textContent =
    status.state === "online"
      ? `Connected to ${hostOf(status.server)}${status.account ? ` as ${status.account}` : ""}.`
      : `Not connected to ${hostOf(status.server)} right now. MIZAN will try again.`;

  const working = status.mode !== "idle";
  $("work").hidden = !working;
  $("work-words").textContent =
    status.mode === "working"
      ? "MIZAN is working in its tab."
      : status.mode === "paused"
        ? "MIZAN paused because you used its tab."
        : "MIZAN stopped. It will not use this browser until you let it continue.";
  $("work-stop").hidden = status.mode !== "working" && status.mode !== "paused";
  $("work-go").hidden = status.mode === "working";
  $("work-go").textContent = status.mode === "stopped" ? "Let MIZAN continue" : "Continue";

  const list = $("sites");
  const shown = status.sites.join(" ");
  if (list.dataset.sites !== shown) list.dataset.sites = shown;
  else return renderRest(status);
  list.replaceChildren(
    ...status.sites.map((host) => {
      const item = document.createElement("li");
      const name = document.createElement("span");
      name.textContent = host;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "danger";
      remove.textContent = "Remove";
      remove.setAttribute("aria-label", `Remove ${host}`);
      remove.addEventListener("click", () => void act($("sites-error"), { mizan: "remove", host }));
      item.append(name, remove);
      return item;
    }),
  );
  renderRest(status);
}

/** Everything after the site list (kept apart so the list is redrawn only on change,
 * and a keyboard user's focus on a Remove button is not lost every refresh). */
function renderRest(status: Status): void {
  $("no-sites").hidden = status.sites.length > 0;

  const here = siteOf(activeTab?.url ?? "");
  const allowHere = $<HTMLButtonElement>("allow-here");
  allowHere.hidden = !here || status.sites.includes(here) || here === hostOf(status.server);
  allowHere.textContent = `Allow ${here}`;

  const recordable = here && status.sites.includes(here) && (activeTab?.url ?? "").startsWith("https:");
  $("record").hidden = Boolean(status.recording);
  $<HTMLButtonElement>("record").disabled = !recordable;
  $("record").title = recordable ? "" : "Open an https page of a site you allowed to record on it.";
  $("recording").hidden = !status.recording;
  if (status.recording) {
    const steps = status.recording.steps;
    $("rec-count").textContent =
      `Recording: ${steps} step${steps === 1 ? "" : "s"}${status.recording.full ? " (the most a recording holds)" : ""}.`;
  }
}

async function act(errorAt: HTMLElement, message: Record<string, unknown>): Promise<void> {
  errorAt.textContent = "";
  try {
    render(await ask<Status>(message));
  } catch (error) {
    errorAt.textContent = error instanceof Error ? error.message : String(error);
  }
}

async function allowSite(host: string): Promise<void> {
  const errorAt = $("sites-error");
  errorAt.textContent = "";
  if (!host) {
    errorAt.textContent = "Type a site's address, such as example.org.";
    return;
  }
  if (last && host === hostOf(last.server)) {
    errorAt.textContent = "MIZAN's own server cannot be a site it uses.";
    return;
  }
  let granted = false;
  try {
    granted = await ext.permissions.request({ origins: patternsFor(host) });
  } catch (error) {
    errorAt.textContent = error instanceof Error ? error.message : "Your browser did not ask.";
    return;
  }
  if (!granted) {
    errorAt.textContent = "Your browser did not allow it, so MIZAN will not use that site.";
    return;
  }
  await act(errorAt, { mizan: "allow", host });
}

function typedSite(text: string): string {
  const trimmed = text.trim();
  return siteOf(/^[a-z]+:\/\//i.test(trimmed) ? trimmed : `https://${trimmed}/`);
}

function wire(): void {
  $("pair-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const errorAt = $("pair-error");
    errorAt.textContent = "";
    let origin: string;
    try {
      origin = serverOrigin($<HTMLInputElement>("server").value);
    } catch (error) {
      errorAt.textContent = error instanceof Error ? error.message : String(error);
      $("server").focus();
      return;
    }
    const url = new URL(origin);
    const button = $<HTMLButtonElement>("connect");
    button.disabled = true;
    // Asked first, while the click still counts: the extension may then call the server.
    ext.permissions
      .request({ origins: [`${url.protocol}//${url.hostname}/*`] })
      .then(async (granted) => {
        if (!granted) throw new Error("Your browser did not let the extension reach your MIZAN server.");
        render(await ask<Status>({ mizan: "pair", server: origin, code: $<HTMLInputElement>("code").value }));
        $<HTMLInputElement>("code").value = "";
      })
      .catch((error: unknown) => {
        errorAt.textContent = error instanceof Error ? error.message : String(error);
      })
      .finally(() => {
        button.disabled = false;
      });
  });
  $("allow-here").addEventListener("click", () => void allowSite(siteOf(activeTab?.url ?? "")));
  $("allow-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const input = $<HTMLInputElement>("other");
    void allowSite(typedSite(input.value)).then(() => {
      if (!$("sites-error").textContent) input.value = "";
    });
  });
  $("work-stop").addEventListener("click", () => void act($("sites-error"), { mizan: "stop" }));
  $("work-go").addEventListener("click", () => void act($("sites-error"), { mizan: "continue" }));
  $("record").addEventListener("click", () => void act($("rec-error"), { mizan: "record-start", tab: activeTab?.id }));
  $("rec-discard").addEventListener("click", () => void act($("rec-error"), { mizan: "record-discard" }));
  $("rec-send").addEventListener("click", () => {
    const errorAt = $("rec-error");
    errorAt.textContent = "";
    ask<{ page: string }>({ mizan: "record-send", name: $<HTMLInputElement>("rec-name").value })
      .then(() => ask<Status>({ mizan: "status" }))
      .then(render)
      .catch((error: unknown) => {
        errorAt.textContent = error instanceof Error ? error.message : String(error);
      });
  });
  $("disconnect").addEventListener("click", () => void act($("rec-error"), { mizan: "disconnect" }));
}

async function start(): Promise<void> {
  wire();
  try {
    [activeTab] = await ext.tabs.query({ active: true, currentWindow: true });
  } catch {
    activeTab = undefined;
  }
  const refresh = () =>
    ask<Status>({ mizan: "status" })
      .then(render)
      .catch((error: unknown) => {
        $("state").textContent = "Not available";
        $("pair-error").textContent = error instanceof Error ? error.message : String(error);
        $("pair").hidden = false;
      });
  await refresh();
  setInterval(() => void refresh(), 2000);
}

void start();
