/**
 * Developer mode: whether this device shows the developer tools a person may use
 * (Settings' developer pages, Debug compare in the composer). Off by default, so the
 * everyday menus hold only what everyone uses (#124). Saved in localStorage; one shared
 * store, like the theme's, so every menu changes together.
 */

import { useSyncExternalStore } from "react";

const KEY = "mizan_developer_mode";

function read(): boolean {
  try {
    return localStorage.getItem(KEY) === "on";
  } catch {
    // Storage blocked: developer tools stay out of the menus.
    return false;
  }
}

let on = read();
const listeners = new Set<() => void>();

export function setDeveloperMode(next: boolean) {
  on = next;
  try {
    localStorage.setItem(KEY, next ? "on" : "off");
  } catch {
    // The choice still applies for this visit.
  }
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useDeveloperMode(): [boolean, (next: boolean) => void] {
  return [useSyncExternalStore(subscribe, () => on), setDeveloperMode];
}
