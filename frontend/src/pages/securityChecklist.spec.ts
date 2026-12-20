import { describe, expect, it } from "vitest";
import { securityChecklist } from "./securityChecklist";

describe("securityChecklist", () => {
  it("never says localhost on a remote server (#125)", () => {
    const rows = securityChecklist({ local: false, signedIn: true, https: true });
    expect(rows.map((row) => row.label)).not.toContain("Running on localhost");
    expect(rows).toContainEqual({ label: "Running on a remote server", ok: true, info: true });
  });

  it("says this device when it runs locally", () => {
    const rows = securityChecklist({ local: true, signedIn: false, https: false });
    expect(rows).toContainEqual({ label: "Running on this device", ok: true, info: true });
    expect(rows.find((row) => row.label === "HTTPS enabled")?.ok).toBe(false);
  });

  it("marks HTTPS only for a remote page served over https", () => {
    expect(securityChecklist({ local: false, signedIn: false, https: true }).find((row) => row.label === "HTTPS enabled")?.ok).toBe(true);
    expect(securityChecklist({ local: false, signedIn: false, https: false }).find((row) => row.label === "HTTPS enabled")?.ok).toBe(false);
  });
});
