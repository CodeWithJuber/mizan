import { describe, expect, it } from "vitest";
import { MAX_STEPS, Recording, parameterFor } from "../src/lib/record";

describe("Record", () => {
  it("starts on an https page and records clicks, fields and keys, never a value", () => {
    const rec = new Recording();
    expect(rec.start("https://shop.example.org/cart")).toBe(true);
    rec.add({ kind: "click", selector: "#apply", label: "Apply coupon" });
    rec.add({ kind: "fill", selector: "#coupon", label: "Coupon code", value: "SAVE10" } as never);
    rec.add({ kind: "press", key: "Enter" });
    const body = rec.body("dev_1", "Apply a coupon");
    expect(body).toEqual({
      device_id: "dev_1",
      name: "Apply a coupon",
      steps: [
        { do: "goto", url: "https://shop.example.org/cart" },
        { do: "click", selector: "#apply", label: "Apply coupon" },
        { do: "fill", selector: "#coupon", label: "Coupon code", parameter: "coupon_code" },
        { do: "press", key: "Enter" },
      ],
    });
    expect(JSON.stringify(body)).not.toContain("SAVE10");
  });

  it("refuses to start anywhere but an https page", () => {
    for (const url of ["http://shop.example.org/", "chrome://settings", "", `https://x.org/${"a".repeat(2000)}`]) {
      expect(new Recording().start(url), url).toBe(false);
    }
  });

  it("records one fill per field however many times the person types in it", () => {
    const rec = new Recording();
    rec.start("https://shop.example.org/");
    rec.add({ kind: "fill", selector: "#q", label: "Search" });
    rec.add({ kind: "fill", selector: "#q", label: "Search" });
    expect(rec.steps).toHaveLength(2);
  });

  it("names each field's parameter once, as MIZAN's rule wants it", () => {
    const used = new Set<string>();
    expect(parameterFor("Coupon code", used)).toBe("coupon_code");
    expect(parameterFor("Coupon code", used)).toBe("coupon_code_2");
    expect(parameterFor("2nd line", used)).toBe("field_2nd_line");
    expect(parameterFor("الاسم", used)).toBe("field");
    expect(parameterFor("x".repeat(80), used)).toMatch(/^[a-z][a-z0-9_]{0,39}$/);
  });

  it("drops what the server would refuse and stops at the step limit", () => {
    const rec = new Recording();
    rec.start("https://shop.example.org/");
    expect(rec.add({ kind: "click", selector: "", label: "Nothing" })).toBe(false);
    expect(rec.add({ kind: "click", selector: "a".repeat(301), label: "Long" })).toBe(false);
    expect(rec.add({ kind: "press", key: "Control" })).toBe(false);
    expect(rec.add({ kind: "click", selector: "#x", label: "" })).toBe(true);
    expect(rec.steps[1]).toEqual({ do: "click", selector: "#x", label: "#x" });
    for (let i = 0; i < 60; i++) rec.add({ kind: "click", selector: `#b${i}`, label: `B ${i}` });
    expect(rec.steps).toHaveLength(MAX_STEPS);
    expect(rec.full).toBe(true);
  });

  it("leaves the name out when the person gave none, and cuts a long one", () => {
    const rec = new Recording();
    rec.start("https://shop.example.org/");
    expect(rec.body("dev_1", "  ")).not.toHaveProperty("name");
    expect(rec.body("dev_1", "n".repeat(200)).name).toHaveLength(80);
  });
});
