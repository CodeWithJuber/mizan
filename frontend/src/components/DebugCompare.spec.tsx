import { StrictMode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import DebugCompare from "./DebugCompare";
import type { ApiClient } from "../types";

const past = { id: "r1", created_at: 1, prompt: "Ayatul Kursi sunao", intent: "quran", mizan_verified: true, base_unsupported: 0, quote: null };

/** An API whose debug status answers when `answer` is called (or at once with `enabled`). */
function fakeApi(enabled?: boolean) {
  let answer: (on: boolean) => void = () => {};
  const status = new Promise<Record<string, unknown>>((resolve) => {
    answer = (on) => resolve({ enabled: on });
    if (enabled !== undefined) answer(enabled);
  });
  const api = {
    get: vi.fn(async (path: string) => (path === "/debug/status" ? status : { runs: [past] })),
    // The comparison never ends here: the page stays on "Comparing…".
    post: vi.fn(() => new Promise<Record<string, unknown>>(() => {})),
    put: vi.fn(),
    patch: vi.fn(),
    del: vi.fn(),
    API_URL: "/api",
  } as unknown as ApiClient & { get: ReturnType<typeof vi.fn>; post: ReturnType<typeof vi.fn> };
  return { api, answer: (on: boolean) => answer(on) };
}

const compares = (api: { post: ReturnType<typeof vi.fn> }) =>
  api.post.mock.calls.filter(([path]) => path === "/debug/compare");

describe("DebugCompare", () => {
  afterEach(cleanup);

  it("lists the recent comparisons when it opens", async () => {
    const { api } = fakeApi(true);
    render(<DebugCompare api={api} />);
    expect(await screen.findByText("Ayatul Kursi sunao")).toBeTruthy();
    expect(api.get).toHaveBeenCalledWith("/debug/runs");
    expect(compares(api)).toHaveLength(0);
  });

  it("runs a prompt sent from the chat once debug mode is on, and hands it back", async () => {
    const { api } = fakeApi(true);
    const used = vi.fn();
    const { rerender } = render(
      <StrictMode><DebugCompare api={api} initialPrompt="2**100" onPromptUsed={used} /></StrictMode>,
    );
    expect(await screen.findByRole("button", { name: "Comparing…" })).toBeTruthy();
    expect(compares(api)).toHaveLength(1);
    expect(compares(api)[0][1]).toMatchObject({ prompt: "2**100", permission_mode: "auto" });
    expect(used).toHaveBeenCalledTimes(1);
    expect((screen.getByRole("textbox") as HTMLTextAreaElement).value).toBe("2**100");
    // The chat clears its prompt once it is used: nothing runs again.
    rerender(<StrictMode><DebugCompare api={api} initialPrompt={undefined} onPromptUsed={used} /></StrictMode>);
    await screen.findByText("Ayatul Kursi sunao");
    expect(compares(api)).toHaveLength(1);
    expect(used).toHaveBeenCalledTimes(1);
  });

  it("puts the chat's prompt back in the box when debug mode turns out to be on", async () => {
    const { api, answer } = fakeApi();
    const used = vi.fn();
    render(<DebugCompare api={api} initialPrompt="Bukhari 1" onPromptUsed={used} />);
    const box = screen.getByRole("textbox") as HTMLTextAreaElement;
    fireEvent.change(box, { target: { value: "typed while waiting" } });
    expect(compares(api)).toHaveLength(0);
    answer(true);
    await waitFor(() => expect(compares(api)).toHaveLength(1));
    expect(compares(api)[0][1]).toMatchObject({ prompt: "Bukhari 1" });
    expect(box.value).toBe("Bukhari 1");
    expect(used).toHaveBeenCalledTimes(1);
  });

  it("keeps the chat's prompt unused while debug mode is off", async () => {
    const { api } = fakeApi(false);
    const used = vi.fn();
    render(<DebugCompare api={api} initialPrompt="2**100" onPromptUsed={used} />);
    expect(await screen.findByText(/Debug mode is off for this account/)).toBeTruthy();
    expect(compares(api)).toHaveLength(0);
    expect(used).not.toHaveBeenCalled();
  });

  it("treats a status that cannot be read as off", async () => {
    const { api } = fakeApi(true);
    api.get.mockImplementation(async (path: string) => {
      if (path === "/debug/status") throw new Error("Request failed (500)");
      return { runs: [] };
    });
    const used = vi.fn();
    render(<DebugCompare api={api} initialPrompt="2**100" onPromptUsed={used} />);
    expect(await screen.findByText(/Debug mode is off for this account/)).toBeTruthy();
    expect(compares(api)).toHaveLength(0);
    expect(used).not.toHaveBeenCalled();
  });

  it("runs nothing on its own without a prompt from the chat", async () => {
    const { api } = fakeApi(true);
    render(<DebugCompare api={api} />);
    await screen.findByText("Ayatul Kursi sunao");
    expect(compares(api)).toHaveLength(0);
    expect(screen.getByRole("button", { name: "Compare" })).toBeTruthy();
  });
});
