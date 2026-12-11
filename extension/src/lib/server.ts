/**
 * The extension's calls to the person's MIZAN server (docs/devices.md): spend a pairing
 * code, check the credential, remove this browser, send a recording. The credential
 * travels only in a header, never in an address; redirects are refused so it cannot
 * be carried to another host.
 */

import type { RecordedStep } from "./record";

export interface Paired {
  server: string;
  cred: string;
  deviceId: string;
  name: string;
  account: string;
}

type Fetch = typeof fetch;

function bearer(cred: string): Record<string, string> {
  return { authorization: `Bearer ${cred}` };
}

async function errorCode(res: Response): Promise<{ code: string; message: string }> {
  try {
    const body = (await res.json()) as { error?: { code?: string; message?: string } };
    return { code: String(body?.error?.code ?? ""), message: String(body?.error?.message ?? "") };
  } catch {
    return { code: "", message: "" };
  }
}

async function call(fetcher: Fetch, url: string, init: RequestInit): Promise<Response> {
  try {
    return await fetcher(url, { ...init, redirect: "error", credentials: "omit", cache: "no-store" });
  } catch {
    throw new Error("Your MIZAN server did not answer. Check its address and that it is running.");
  }
}

const CLAIM_WORDS: Record<string, string> = {
  code_invalid: "That code is not valid, was used, or is older than 10 minutes: make a new code in MIZAN, Settings → Devices.",
  code_kind: "That code is for a computer: make a code for a browser in Settings → Devices.",
  too_many_devices: "Your account has as many devices as it may: remove one in Settings → Devices.",
  rate_limited: "Too many tries: wait a minute and try again.",
  store_unavailable: "Your MIZAN server cannot save devices right now: ask its administrator.",
};

/** Spend a code from Settings → Devices and get this browser's credential. */
export async function claim(
  fetcher: Fetch,
  server: string,
  code: string,
  who: { name: string; platform: string },
): Promise<Paired> {
  const typed = String(code ?? "").trim();
  if (!typed) throw new Error("Type the code from MIZAN, Settings → Devices.");
  const res = await call(fetcher, `${server}/api/devices/claim`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ code: typed.slice(0, 64), kind: "browser", name: who.name, platform: who.platform }),
  });
  if (!res.ok) {
    const { code: why } = await errorCode(res);
    throw new Error(CLAIM_WORDS[why] ?? `Your MIZAN server did not take the code (${res.status}).`);
  }
  const body = (await res.json()) as {
    device_id?: unknown;
    token?: unknown;
    device?: { name?: unknown };
    account?: unknown;
  };
  if (typeof body.token !== "string" || !body.token || typeof body.device_id !== "string") {
    throw new Error("Your MIZAN server gave an answer this extension cannot use.");
  }
  return {
    server,
    cred: body.token,
    deviceId: body.device_id,
    name: String(body.device?.name ?? who.name),
    account: String(body.account ?? ""),
  };
}

/** False only when the server says this credential no longer works. */
export async function stillPaired(fetcher: Fetch, server: string, cred: string): Promise<boolean> {
  try {
    const res = await call(fetcher, `${server}/api/devices/self`, { headers: bearer(cred) });
    return res.status !== 401 && res.status !== 403;
  } catch {
    return true;
  }
}

export async function unpair(fetcher: Fetch, server: string, cred: string): Promise<void> {
  await call(fetcher, `${server}/api/devices/self`, { method: "DELETE", headers: bearer(cred) });
}

export function draftUrl(server: string, id: string): string {
  return `${server}/settings/skills?tab=drafts&draft=${encodeURIComponent(id)}`;
}

/** Send a recording; the answer is the page where its draft skill opens. */
export async function sendRecording(
  fetcher: Fetch,
  server: string,
  cred: string,
  body: { device_id: string; name?: string; steps: RecordedStep[] },
): Promise<string> {
  const res = await call(fetcher, `${server}/api/skills/recordings`, {
    method: "POST",
    headers: { "content-type": "application/json", ...bearer(cred) },
    body: JSON.stringify(body),
  });
  if (res.status === 404) {
    throw new Error("Your MIZAN server cannot take recordings yet: it needs a newer MIZAN.");
  }
  if (res.status === 401 || res.status === 403) {
    throw new Error("This browser is no longer paired with MIZAN: connect it again.");
  }
  if (!res.ok) {
    const { message } = await errorCode(res);
    throw new Error(`MIZAN could not use this recording${message ? `: ${message}` : ` (${res.status})`}.`);
  }
  const made = (await res.json()) as { id?: unknown };
  if (typeof made.id !== "string" || !made.id) throw new Error("MIZAN did not say which draft it made.");
  return draftUrl(server, made.id);
}
