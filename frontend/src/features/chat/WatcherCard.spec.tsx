import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { WatcherCard, WatcherCardView, isWatcherCard } from "./WatcherCard";

// The chat's card reads the agent list the chat keeps (GET /api/agents) and the API client.
vi.mock("../agents/agents", () => ({ useAgents: () => ({ data: [{ id: "agent-2", name: "Katib" }] }) }));
vi.mock("../../hooks/useApi", () => ({ useApi: () => ({ patch: vi.fn(async () => undefined) }) }));

const card = {
  id: "w1",
  title: "Morning brief",
  does: "Today's calendar, open to-dos, prayer times and what waited overnight",
  when: "every day at 07:00",
  next: "2026-12-10T02:00:00+00:00",
  agent_id: null,
  enabled: true,
};

function show(onPause = vi.fn(async () => undefined), agentName?: string, watcher: typeof card & { by_agent?: boolean } = card) {
  render(
    <MemoryRouter>
      <WatcherCardView watcher={watcher} onPause={onPause} agentName={agentName} />
    </MemoryRouter>,
  );
  return onPause;
}

describe("WatcherCard", () => {
  it("names the watcher's own agent from the chat's agent list", () => {
    const { container } = render(
      <MemoryRouter>
        <WatcherCard watcher={{ ...card, agent_id: "agent-2" }} />
      </MemoryRouter>,
    );
    expect(container.textContent).toContain("Katib");
    expect(container.textContent).not.toContain("Your default agent");
  });

  it("says the default agent when the watcher names none", () => {
    const { container } = render(
      <MemoryRouter>
        <WatcherCard watcher={card} />
      </MemoryRouter>,
    );
    expect(container.textContent).toContain("Your default agent");
    expect(container.textContent).not.toContain("Katib");
  });

  afterEach(cleanup);

  it("says what the watcher does, when, and which agent", () => {
    show();
    expect(screen.getByRole("region", { name: "Watcher made: Morning brief" })).toBeTruthy();
    expect(screen.getByText(card.does)).toBeTruthy();
    expect(screen.getByText(/every day at 07:00/)).toBeTruthy();
    expect(screen.getByText("Your default agent")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open" }).getAttribute("href")).toBe("/automations/watchers?watcher=w1");
  });

  it("names no agent for a task MIZAN does itself (the brief, a reminder)", () => {
    show(undefined, undefined, { ...card, by_agent: false });
    expect(screen.getByText("None: MIZAN does it itself, with no model")).toBeTruthy();
    expect(screen.queryByText("Your default agent")).toBeNull();
  });

  it("names the agent when the watcher has one", () => {
    show(undefined, "Coder");
    expect(screen.getByText("Coder")).toBeTruthy();
  });

  it("pauses the watcher and says so", async () => {
    const onPause = show();
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    expect(onPause).toHaveBeenCalledWith("w1");
    expect(await screen.findByText(/Paused\. Resume it on the Watchers page\./)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Pause" })).toBeNull();
  });

  it("says why a pause failed and keeps the button", async () => {
    show(vi.fn(async () => { throw new Error("Watcher not found"); }));
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    expect(await screen.findByText("It could not be paused: Watcher not found. Try again, or open it.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Pause" })).toBeTruthy();
  });

  it("knows a card from anything else in an answer's usage", () => {
    expect(isWatcherCard(card)).toBe(true);
    expect(isWatcherCard({ id: "w1" })).toBe(false);
    expect(isWatcherCard(null)).toBe(false);
    expect(isWatcherCard("watcher")).toBe(false);
  });
});
