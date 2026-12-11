import { describe, expect, it } from "vitest";
import { apiErrorMessage } from "./useApi";

describe("apiErrorMessage", () => {
  it("gives the server's reason when it refuses with a message and details", () => {
    // POST /api/agents/import refusing an agent file: detail is {message, amanah}.
    const refusal = {
      detail: { message: "This agent's instructions try to override MIZAN's rules, so it was not imported", amanah: { count: 1 } },
      error: { code: "validation_error", status: 422, message: "The request is not valid" },
    };
    expect(apiErrorMessage(refusal)).toBe("This agent's instructions try to override MIZAN's rules, so it was not imported");
  });

  it("keeps the plain detail, the fields of a validation error, and the envelope's message", () => {
    expect(apiErrorMessage({ detail: "Agent not found" })).toBe("Agent not found");
    expect(apiErrorMessage({ detail: [{ loc: ["body", "name"], msg: "Field required" }] })).toBe("name: Field required");
    expect(apiErrorMessage({ detail: { amanah: {} }, error: { message: "The request is not valid" } })).toBe("The request is not valid");
    expect(apiErrorMessage({})).toBe("");
  });
});
