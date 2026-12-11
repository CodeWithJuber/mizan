/**
 * One manifest per browser from one description. Sites are optional host permissions,
 * asked for one at a time when the person allows a site; nothing runs on a page until
 * then (no content script is declared, the page script is injected into MIZAN's tab).
 */

export const TARGETS = ["chromium", "firefox", "safari"];

/** The hosts the Playwright test may use without a permission prompt (a site is asked
 * for with its www twin, so both are here). */
export const E2E_HOSTS = ["*://shop.example.test/*", "*://www.shop.example.test/*", "http://127.0.0.1/*"];

const ICONS = { 16: "icons/icon-16.png", 32: "icons/icon-32.png", 48: "icons/icon-48.png", 128: "icons/icon-128.png" };

/**
 * @param {string} target
 * @param {{ version: string, e2e?: boolean }} options
 * @returns {Record<string, any>}
 */
export function manifest(target, { version, e2e = false }) {
  if (!TARGETS.includes(target)) throw new Error(`unknown target ${target}`);
  const base = {
    manifest_version: 3,
    name: "MIZAN",
    version,
    description: "MIZAN in your own browser: checked steps on the sites you allow, while you watch, with Stop.",
    icons: ICONS,
    action: { default_title: "MIZAN", default_popup: "popup.html", default_icon: ICONS },
    options_ui: { page: "popup.html", open_in_tab: true },
    permissions: ["storage", "activeTab", "scripting", "alarms", "declarativeNetRequest", "webRequest"],
    optional_host_permissions: ["*://*/*"],
    ...(e2e ? { host_permissions: E2E_HOSTS } : {}),
  };
  if (target === "chromium") {
    // 116: a WebSocket's messages keep the service worker alive.
    return { ...base, minimum_chrome_version: "116", background: { service_worker: "background.js" } };
  }
  if (target === "firefox") {
    return {
      ...base,
      background: { scripts: ["background.js"] },
      browser_specific_settings: {
        gecko: {
          id: "browser@mizan.codewithjuber",
          // 140 (an ESR) is the first desktop Firefox that reads data_collection_permissions.
          strict_min_version: "140.0",
          data_collection_permissions: { required: ["websiteContent", "browsingActivity"] },
        },
        gecko_android: { strict_min_version: "142.0" },
      },
    };
  }
  // Safari: Xcode's safari-web-extension-converter takes this folder as it is.
  return { ...base, background: { service_worker: "background.js" } };
}
