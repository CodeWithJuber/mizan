import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const sent: Record<string, unknown>[] = [];
let reply: { status: number; body: unknown } = {
  status: 200,
  body: { answer: "Bread rises because yeast makes gas.", success: true, error_code: null, usage: { model: "m-1" } },
};

vi.mock("../../utils/authFetch", () => ({
  authFetch: vi.fn(async (_url: string, init?: RequestInit) => {
    sent.push(JSON.parse(String(init?.body)));
    return new Response(JSON.stringify(reply.body), { status: reply.status });
  }),
}));

import { TryAgent } from "./TryAgent";

const definition = { name: "Baker", system_prompt: "You are Zaid.", settings: { effort: "low" } };

beforeEach(() => {
  sent.length = 0;
  reply = {
    status: 200,
    body: { answer: "Bread rises because yeast makes gas.", success: true, error_code: null, usage: {} },
  };
});
afterEach(cleanup);

describe("TryAgent", () => {
  it("sends one message to the agent as defined now and shows the answer, saving nothing", async () => {
    render(<TryAgent definition={{ ...definition, agent_id: "a1" }} />);
    const send = screen.getByRole("button", { name: "Try it" }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Say something to this agent"), { target: { value: "Why does bread rise?" } });
    fireEvent.click(send);
    expect(await screen.findByText("Bread rises because yeast makes gas.")).toBeTruthy();
    expect(sent[0]).toMatchObject({
      message: "Why does bread rise?", agent_id: "a1", name: "Baker", system_prompt: "You are Zaid.",
      settings: { effort: "low" },
    });
    expect(screen.getByText(/Nothing is saved/)).toBeTruthy();
  });

  it("keeps the earlier tries on screen and can start over", async () => {
    render(<TryAgent definition={definition} />);
    const box = screen.getByLabelText("Say something to this agent");
    fireEvent.change(box, { target: { value: "First" } });
    fireEvent.click(screen.getByRole("button", { name: "Try it" }));
    await screen.findByText("Bread rises because yeast makes gas.");
    fireEvent.change(box, { target: { value: "Second" } });
    fireEvent.click(screen.getByRole("button", { name: "Try it" }));
    await waitFor(() => expect(screen.getAllByText("Bread rises because yeast makes gas.")).toHaveLength(2));
    expect(screen.getByText("First")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Start over" }));
    expect(screen.queryByText("First")).toBeNull();
  });

  it("says in words why a try was refused", async () => {
    reply = { status: 404, body: { detail: { code: "agent_not_found", message: "No such agent of yours" } } };
    render(<TryAgent definition={{ ...definition, agent_id: "gone" }} />);
    fireEvent.change(screen.getByLabelText("Say something to this agent"), { target: { value: "Hello" } });
    fireEvent.click(screen.getByRole("button", { name: "Try it" }));
    expect((await screen.findByRole("alert")).textContent).toContain("No such agent of yours");
  });

  it("explains a spending limit when the try ran out of money", async () => {
    reply = {
      status: 200,
      body: { answer: "", success: false, error_code: "budget_exhausted", usage: {} },
    };
    render(<TryAgent definition={definition} />);
    fireEvent.change(screen.getByLabelText("Say something to this agent"), { target: { value: "Hello" } });
    fireEvent.click(screen.getByRole("button", { name: "Try it" }));
    expect((await screen.findByRole("alert")).textContent).toContain("spending limit");
  });

  it("sends with Enter and keeps a new line for Shift+Enter", async () => {
    render(<TryAgent definition={definition} />);
    const box = screen.getByLabelText("Say something to this agent");
    fireEvent.change(box, { target: { value: "Hi" } });
    fireEvent.keyDown(box, { key: "Enter", shiftKey: true });
    expect(sent).toHaveLength(0);
    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => expect(sent).toHaveLength(1));
  });
});
