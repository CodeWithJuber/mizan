import { describe, expect, it } from "vitest";
import { chatFailureFields, restoredMessageFields } from "./chatFailure";

const person = {
  code: "budget_exhausted",
  message: "Your daily model budget of $1.00 is used up, so MIZAN did not send this to the model.",
  budget: { scope: "person", period: "day", limit_usd: 1 },
};

describe("a spending limit in the chat", () => {
  it("keeps the server's words and says the limit is the person's own", () => {
    const { error } = chatFailureFields(person);
    expect(error).toEqual({ code: "budget_exhausted", message: person.message, scope: "person" });
  });

  it("says a server-wide limit is the server's, not the person's", () => {
    const { error } = chatFailureFields({ ...person, budget: { scope: "server", period: "day" } });
    expect(error?.scope).toBe("server");
    expect(error?.message).toContain("server's daily limit");
    expect(error?.message).toContain("not your own");
    expect(error?.message).not.toContain("Your daily model budget");
  });

  it("reads the scope from a saved answer too, and none when the server sent none", () => {
    const saved = restoredMessageFields("", { status: "error", ...person, budget: { scope: "server", period: "month" } });
    expect(saved.error?.scope).toBe("server");
    expect(saved.error?.message).toContain("server's monthly limit");
    const older = chatFailureFields({ code: "budget_exhausted", message: "Your spending limit was reached." });
    expect(older.error).toEqual({ code: "budget_exhausted", message: "Your spending limit was reached." });
  });
});
