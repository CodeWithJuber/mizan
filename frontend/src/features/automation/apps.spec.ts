import { describe, expect, it } from "vitest";
import { APPS, answeredBy, appAgent, appAgents } from "./apps";

describe("the agent each messaging app answers with (GET /api/bab/agents)", () => {
  it("lists the four apps in one order", () => {
    expect(APPS.map((app) => app.channel)).toEqual(["telegram", "slack", "email", "whatsapp"]);
  });

  it("reads each app's choice, and an app the answer leaves out is the default agent", () => {
    const views = appAgents({
      agents: {
        telegram: { channel: "telegram", agent_id: "agent-2", agent_name: "Katib", note: null },
        slack: { channel: "slack", agent_id: null, agent_name: null, note: null },
        // An app the page does not know is not shown.
        discord: { channel: "discord", agent_id: "agent-1", agent_name: "Khalifah", note: null },
      },
    });
    expect(Object.keys(views)).toEqual(["telegram", "slack", "email", "whatsapp"]);
    expect(views.telegram).toEqual({ channel: "telegram", agentId: "agent-2", agentName: "Katib", note: null });
    expect(views.slack.agentId).toBe("");
    expect(views.email).toEqual({ channel: "email", agentId: "", agentName: null, note: null });
  });

  it("keeps the server's note when the chosen agent no longer stands", () => {
    const view = appAgent({ channel: "whatsapp", agent_id: "gone", agent_name: null, note: "MIZAN's own agent answered." }, "whatsapp");
    expect(view).toEqual({ channel: "whatsapp", agentId: "gone", agentName: null, note: "MIZAN's own agent answered." });
    expect(answeredBy(view)).toBe("MIZAN's own agent answered.");
  });

  it("reads nothing usable as the default agent, never throwing", () => {
    for (const body of [null, undefined, "x", 3, { agents: null }, { agents: [] }]) {
      expect(appAgents(body).telegram).toEqual({ channel: "telegram", agentId: "", agentName: null, note: null });
    }
    expect(appAgent({ agent_id: 7, agent_name: ["x"] }, "email")).toEqual({ channel: "email", agentId: "", agentName: null, note: null });
  });

  it("says who answers in words", () => {
    expect(answeredBy({ channel: "slack", agentId: "", agentName: null, note: null })).toBe("Your default agent answers you here.");
    expect(answeredBy({ channel: "slack", agentId: "agent-2", agentName: "Katib", note: null })).toBe("Katib answers you here.");
  });
});
