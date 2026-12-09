/** Web Push in the browser: turn MIZAN's notices on or off for this device. */
import type { ApiClient } from "../types";

/** The server's base64url VAPID key as the bytes PushManager.subscribe wants. */
export function keyBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const padded = base64url.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (base64url.length % 4)) % 4);
  const binary = atob(padded);
  const bytes = new Uint8Array(new ArrayBuffer(binary.length));
  for (let index = 0; index < binary.length; index++) bytes[index] = binary.charCodeAt(index);
  return bytes;
}

export type PushState = "unsupported" | "denied" | "off" | "on";

export function pushSupported(): boolean {
  return typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

/** Register the notifications-only service worker (it caches nothing). */
export async function registerWorker(): Promise<ServiceWorkerRegistration | undefined> {
  if (!pushSupported()) return undefined;
  return navigator.serviceWorker.register("/sw.js", { scope: "/" });
}

export async function currentSubscription(): Promise<PushSubscription | null> {
  if (!pushSupported()) return null;
  const registration = await navigator.serviceWorker.getRegistration("/");
  return registration ? registration.pushManager.getSubscription() : null;
}

export async function pushState(): Promise<PushState> {
  if (!pushSupported()) return "unsupported";
  if (Notification.permission === "denied") return "denied";
  return (await currentSubscription()) ? "on" : "off";
}

/** Ask the browser, then subscribe this device with MIZAN's key and tell the server.
 * False when the person did not allow notifications; throws when a step failed. */
export async function turnOnPush(api: Pick<ApiClient, "get" | "post">): Promise<boolean> {
  if ((await Notification.requestPermission()) !== "granted") return false;
  const registration = (await registerWorker()) ?? (await navigator.serviceWorker.ready);
  const { public_key } = (await api.get("/bab/push/key")) as { public_key: string };
  const subscription = await registration.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: keyBytes(public_key),
  });
  await api.post("/bab/push/subscription", subscription.toJSON() as Record<string, unknown>);
  return true;
}
