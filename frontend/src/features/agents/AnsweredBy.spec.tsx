import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import type { Agent } from "../../types";
import { AnswererMark, AnswererName } from "./AnsweredBy";

const katib: Agent = {
  id: "agent-2", name: "Katib", role: "katib", state: "resting", nafs_level: 1, total_tasks: 0, success_rate: 0,
  hikmah_count: 0, tools: [], settings: { avatar: "✍️" },
};
const khalifah: Agent = { ...katib, id: "agent-1", name: "Khalifah", role: "khalifah" as Agent["role"], settings: {}, mizan_own: true };

afterEach(cleanup);

function show(answerer: Parameters<typeof AnswererName>[0]["answerer"]) {
  return render(
    <div>
      <AnswererMark answerer={answerer} />
      <AnswererName answerer={answerer} />
    </div>,
  );
}

describe("who wrote an answer", () => {
  it("shows the agent's own picture and name", () => {
    const { container } = show({ kind: "agent", agent: katib });
    expect(screen.getByText("Katib")).toBeTruthy();
    expect(container.textContent).toContain("✍️");
  });

  it("shows MIZAN for MIZAN's own agent, naming the agent in a tooltip", () => {
    show({ kind: "mizan", agent: khalifah });
    const name = screen.getByText("MIZAN");
    expect(name.getAttribute("title")).toBe("MIZAN's own agent (Khalifah)");
  });

  it("says plainly when the agent that wrote it has been deleted", () => {
    const { container } = show({ kind: "deleted" });
    expect(screen.getByText("A deleted agent")).toBeTruthy();
    expect(container.querySelector("[data-answerer='deleted']")).toBeTruthy();
  });

  it("keeps a name an older answer carries", () => {
    show({ kind: "named", name: "Old helper" });
    expect(screen.getByText("Old helper")).toBeTruthy();
  });
});
