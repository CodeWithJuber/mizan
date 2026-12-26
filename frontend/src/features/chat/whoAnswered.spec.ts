import { describe, expect, it } from "vitest";
import { whoAnswered } from "./whoAnswered";

describe("whoAnswered", () => {
  it("names MIZAN when no model was called", () => {
    expect(whoAnswered({ calls: 0, zero_call: true, source: "mizan" })?.label).toBe("MIZAN alone");
  });

  it("names the small model whose work passed the checks", () => {
    const who = whoAnswered({ calls: 3, student: { model: "qwen3:4b", passed: true, teacher: "" } });
    expect(who?.label).toBe("Small model · qwen3:4b");
    expect(who?.title).toContain("passed MIZAN's checks");
  });

  it("says nothing was checked when nothing was", () => {
    const who = whoAnswered({ calls: 2, student: { model: "qwen3:4b", passed: null, teacher: "" } });
    expect(who?.label).toBe("Small model · qwen3:4b");
    expect(who?.title).toContain("nothing to check");
  });

  it("names the teacher, and why it was called", () => {
    const failed = whoAnswered({ calls: 5, student: { model: "qwen3:4b", passed: false, teacher: "claude-sonnet-5" } });
    expect(failed?.label).toBe("Teacher called · claude-sonnet-5");
    expect(failed?.title).toContain("failed MIZAN's checks");
    const unfinished = whoAnswered({ calls: 4, student: { model: "qwen3:4b", passed: null, teacher: "claude-sonnet-5" } });
    expect(unfinished?.title).toContain("did not finish");
  });

  it("adds nothing when the agent's own model simply answered, or the record is malformed", () => {
    expect(whoAnswered({ calls: 1, zero_call: false, source: "language_model" })).toBeNull();
    expect(whoAnswered(undefined)).toBeNull();
    expect(whoAnswered({ student: { model: "", passed: true, teacher: "" } })).toBeNull();
    expect(whoAnswered("nonsense" as never)).toBeNull();
  });
});
