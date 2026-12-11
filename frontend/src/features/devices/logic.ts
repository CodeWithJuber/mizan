/**
 * Settings → Devices (docs/devices.md): the pure parts of the page, tested on their own.
 */

export type DeviceKind = "browser" | "computer";

export interface Device {
  id: string;
  kind: DeviceKind;
  name: string;
  platform: string;
  created: string | null;
  last_seen: string | null;
  online: boolean;
  sites: string[];
}

export interface DeviceList {
  devices: Device[];
  total: number;
  limit: number;
  offset: number;
}

export interface PairingCode {
  code: string;
  kind: DeviceKind;
  expires: string;
  expires_in: number;
}

/** Where the docs live for a person reading them in a browser. */
export const DOCS = "https://github.com/CodeWithJuber/mizan/blob/main/docs/";

const PLATFORMS: Record<string, string> = {
  chrome: "Chrome",
  chromium: "Chromium",
  edge: "Edge",
  brave: "Brave",
  opera: "Opera",
  vivaldi: "Vivaldi",
  arc: "Arc",
  firefox: "Firefox",
  "firefox-android": "Firefox for Android",
  safari: "Safari",
  "safari-ios": "Safari on iPhone or iPad",
  linux: "Linux",
  macos: "macOS",
  windows: "Windows",
};

export function platformLabel(platform: string): string {
  return PLATFORMS[platform] ?? "Other";
}

/** The address a device types to reach this MIZAN: the API's own origin. */
export function serverAddress(apiUrl: string, pageHref: string): string {
  try {
    return new URL(apiUrl, pageHref).origin;
  } catch {
    return "";
  }
}

function ago(seconds: number): string {
  if (seconds < 90) return "a minute ago";
  const minutes = Math.round(seconds / 60);
  if (minutes < 90) return `${minutes} minutes ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 36) return `${hours} hours ago`;
  const days = Math.round(hours / 24);
  return `${days} days ago`;
}

/** "Connected now", "Last connected 5 minutes ago" or "Never connected yet". */
export function seenWords(device: Pick<Device, "online" | "last_seen">, now: number): string {
  if (device.online) return "Connected now";
  if (!device.last_seen) return "Never connected yet";
  const at = Date.parse(device.last_seen);
  if (Number.isNaN(at)) return "Not connected";
  return `Last connected ${ago(Math.max(0, (now - at) / 1000))}`;
}

/** Whole minutes left on a code, at least 0. */
export function minutesLeft(expires: string, now: number): number {
  const at = Date.parse(expires);
  if (Number.isNaN(at)) return 0;
  return Math.max(0, Math.ceil((at - now) / 60_000));
}

/** The sentence an error answer carries: the API's envelope, or a plain detail. */
export function errorText(body: unknown, status: number): string {
  if (body && typeof body === "object") {
    const record = body as { error?: { message?: unknown }; detail?: unknown };
    const detail = record.detail;
    if (typeof detail === "string" && detail) return detail;
    if (detail && typeof detail === "object" && typeof (detail as { message?: unknown }).message === "string") {
      return (detail as { message: string }).message;
    }
    if (typeof record.error?.message === "string" && record.error.message) return record.error.message;
  }
  return `Request failed (${status})`;
}

/** Codes are easier to type in groups of four. */
export function grouped(code: string): string {
  return code.replace(/(.{4})(?=.)/g, "$1 ");
}
