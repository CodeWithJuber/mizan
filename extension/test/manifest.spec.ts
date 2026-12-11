import { describe, expect, it } from "vitest";
import { E2E_HOSTS, manifest, TARGETS } from "../scripts/manifest.mjs";

const version = "1.2.3";

describe("manifest", () => {
  it.each(TARGETS)("%s asks for no site until the person allows one", (target) => {
    const m = manifest(target, { version });
    expect(m.manifest_version).toBe(3);
    expect(m.version).toBe(version);
    expect(m.host_permissions).toBeUndefined();
    expect(m.optional_host_permissions).toEqual(["*://*/*"]);
    expect(m.permissions).not.toContain("<all_urls>");
    expect(m.permissions).not.toContain("tabs");
    expect(m.permissions).not.toContain("cookies");
    expect(m.permissions).not.toContain("history");
    expect(m.content_scripts).toBeUndefined();
    expect(JSON.stringify(m)).not.toContain("<all_urls>");
  });

  it("gives Chromium a service worker and Firefox an event page with its id", () => {
    const chromium = manifest("chromium", { version });
    expect(chromium.background).toEqual({ service_worker: "background.js" });
    expect(chromium.minimum_chrome_version).toBe("116");
    expect(chromium.browser_specific_settings).toBeUndefined();

    const firefox = manifest("firefox", { version });
    expect(firefox.background).toEqual({ scripts: ["background.js"] });
    expect(firefox.browser_specific_settings.gecko.id).toMatch(/^[a-z0-9.-]+@[a-z0-9.-]+$/);
    expect(firefox.browser_specific_settings.gecko_android).toBeDefined();
    expect(firefox.minimum_chrome_version).toBeUndefined();

    const safari = manifest("safari", { version });
    expect(safari.background).toEqual({ service_worker: "background.js" });
  });

  it("allows the test site only in the e2e build", () => {
    expect(manifest("chromium", { version, e2e: true }).host_permissions).toEqual(E2E_HOSTS);
    expect(() => manifest("opera", { version })).toThrow(/unknown target/);
  });
});
