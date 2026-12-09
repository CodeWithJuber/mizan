import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";

const state = vi.hoisted(() => ({
  value: { runProgress: null as { startedAt: number } | null, streaming: false },
}));
const push = vi.hoisted(() => ({ pushState: vi.fn(), turnOnPush: vi.fn() }));
const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));

vi.mock("./ChatProvider", () => ({ useChatState: () => state.value }));
vi.mock("../../hooks/useApi", () => ({ useApi: () => api }));
vi.mock("../../utils/push", () => push);
vi.mock("../../components/Toast", () => ({ addToast: vi.fn() }));

import { PushOffer } from "./PushOffer";

const QUESTION = "Want a notice when a long answer is ready?";

/** A run that started at 0 and ended `seconds` later. */
async function run(seconds: number) {
  const view = render(<PushOffer />);
  state.value = { runProgress: { startedAt: 0 }, streaming: true };
  view.rerender(<PushOffer />);
  vi.spyOn(Date, "now").mockReturnValue(seconds * 1000);
  state.value = { runProgress: null, streaming: false };
  await act(async () => view.rerender(<PushOffer />));
  return view;
}

beforeEach(() => {
  localStorage.clear();
  push.pushState.mockResolvedValue("off");
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.clearAllMocks();
  state.value = { runProgress: null, streaming: false };
});

describe("the offer of a notice after a long run", () => {
  it("shows once a run took over a minute and notices are off", async () => {
    await run(61);
    expect(await screen.findByText(QUESTION)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Turn on" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Not now" })).toBeTruthy();
  });

  it("stays away after a short run", async () => {
    await run(60);
    expect(screen.queryByText(QUESTION)).toBeNull();
  });

  it("stays away when notices are already on, blocked or not possible here", async () => {
    for (const answer of ["on", "denied", "unsupported"]) {
      push.pushState.mockResolvedValue(answer);
      await run(120);
      expect(screen.queryByText(QUESTION)).toBeNull();
      cleanup();
    }
  });

  it("remembers Not now", async () => {
    await run(90);
    fireEvent.click(await screen.findByRole("button", { name: "Not now" }));
    expect(screen.queryByText(QUESTION)).toBeNull();
    cleanup();
    await run(300);
    expect(screen.queryByText(QUESTION)).toBeNull();
  });

  it("turns notices on with the same steps as Settings → Channels", async () => {
    push.turnOnPush.mockResolvedValue(true);
    await run(90);
    await act(async () => fireEvent.click(await screen.findByRole("button", { name: "Turn on" })));
    expect(push.turnOnPush).toHaveBeenCalledWith(api);
    expect(screen.queryByText(QUESTION)).toBeNull();
  });
});
