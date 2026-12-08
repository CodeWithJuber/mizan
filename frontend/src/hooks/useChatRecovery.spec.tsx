import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, renderHook } from "@testing-library/react";
import { RECOVERY_WINDOW_MS, recoveryRetryDelay } from "../utils/chatRecovery.ts";

/** What the server answers to the next run-state reads; a thrown error is a dead network. */
let answer: () => Response = () => { throw new TypeError("Failed to fetch"); };
let reads = 0;
vi.mock("../utils/authFetch", () => ({
  authFetch: vi.fn(async () => { reads++; return answer(); }),
}));

const { useChatRecovery } = await import("./useChatRecovery.ts");

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const run = { request_id: "r1", session_id: "s", status: "running", phase: "agent_execution" };
const working = () => json({ state: "active", request: run, history_saved: null });
const saved = () => json({ state: "terminal", request: { ...run, status: "complete" }, history_saved: true });
const offline = (): Response => { throw new TypeError("Failed to fetch"); };

function mount() {
  const onResolved = vi.fn();
  const hook = renderHook(() => useChatRecovery({
    sessionId: "s", authRevision: 0, readHistory: async () => true, onResolved,
  }));
  return { ...hook, onResolved, state: () => hook.result.current.state?.state };
}
const settle = () => act(async () => { await vi.advanceTimersByTimeAsync(0); });
/** Moves the clock on a second at a time, so React schedules each next check as it would
 *  with real time (one long jump inside one act() never lets the effect re-run). */
const wait = async (ms: number) => {
  for (let left = ms; left > 0; left -= 1000)
    await act(async () => { await vi.advanceTimersByTimeAsync(Math.min(1000, left)); });
};

beforeEach(() => {
  vi.useFakeTimers();
  localStorage.setItem("mizan_token", "t");
  reads = 0;
  answer = offline;
});
afterEach(() => { cleanup(); vi.useRealTimers(); localStorage.clear(); });

describe("how long to wait before checking an unconfirmed answer again", () => {
  it("doubles from 2 s to a ceiling of 30 s", () => {
    expect([0, 1, 2, 3, 4, 5, 9].map((attempt) => recoveryRetryDelay(attempt, 0)))
      .toEqual([2000, 4000, 8000, 16_000, 30_000, 30_000, 30_000]);
  });

  it("stops once no run could still be going", () => {
    expect(recoveryRetryDelay(0, RECOVERY_WINDOW_MS - 1)).toBe(2000);
    expect(recoveryRetryDelay(0, RECOVERY_WINDOW_MS)).toBeNull();
    expect(RECOVERY_WINDOW_MS).toBe(30 * 60_000);
  });
});

describe("a chat whose answer was not confirmed", () => {
  it("is checked again by itself, 2 s and then 4 s later", async () => {
    const chat = mount();
    act(() => chat.result.current.begin("r1", "r1"));
    await settle();
    expect(chat.state()).toBe("unknown");
    expect(reads).toBe(1);
    await wait(1999);
    expect(reads).toBe(1);
    await wait(1);
    expect(reads).toBe(2);
    await wait(3999);
    expect(reads).toBe(2);
    await wait(1);
    expect(reads).toBe(3);
  });

  it("shows the saved answer as soon as a check gets through", async () => {
    const chat = mount();
    act(() => chat.result.current.begin("r1", "r1"));
    await settle();
    answer = saved;
    await wait(2000);
    expect(chat.state()).toBe("terminal");
    expect(chat.onResolved).toHaveBeenCalledWith("s", "r1");
    await wait(60_000);
    expect(reads).toBe(2);
  });

  it("stops checking by itself after the longest a run can last", async () => {
    const chat = mount();
    act(() => chat.result.current.begin("r1", "r1"));
    await settle();
    await wait(RECOVERY_WINDOW_MS + 60_000);
    const checked = reads;
    expect(checked).toBeGreaterThan(50);
    await wait(10 * 60_000);
    expect(reads).toBe(checked);
    expect(chat.state()).toBe("unknown");
  });
});

describe("coming back to the page", () => {
  const returns: [string, () => void][] = [
    ["the page is shown again", () => document.dispatchEvent(new Event("visibilitychange"))],
    ["the network is back", () => window.dispatchEvent(new Event("online"))],
    ["the page is restored from the back/forward cache", () => window.dispatchEvent(new Event("pageshow"))],
  ];

  it.each(returns)("checks an unconfirmed answer at once when %s", async (_name, comeBack) => {
    const chat = mount();
    act(() => chat.result.current.begin("r1", "r1"));
    await settle();
    await wait(2000 + 4000 + 8000);  // three more failed checks: the next would wait 16 s
    expect(reads).toBe(4);
    answer = saved;
    act(comeBack);
    await settle();
    expect(reads).toBe(5);
    expect(chat.state()).toBe("terminal");
    expect(chat.onResolved).toHaveBeenCalledWith("s", "r1");
  });

  it.each(returns)("checks a run that is still working at once when %s", async (_name, comeBack) => {
    answer = working;
    const chat = mount();
    act(() => chat.result.current.begin("r1", "r1"));
    await settle();
    expect(chat.state()).toBe("active");
    answer = saved;
    act(comeBack);
    await settle();
    expect(reads).toBe(2);
    expect(chat.state()).toBe("terminal");
  });

  it("starts the wait over, so a second failure is checked 2 s later", async () => {
    const chat = mount();
    act(() => chat.result.current.begin("r1", "r1"));
    await settle();
    await wait(2000 + 4000 + 8000);
    act(() => { window.dispatchEvent(new Event("online")); });
    await settle();
    expect(reads).toBe(5);
    await wait(2000);
    expect(reads).toBe(6);
  });

  it("does nothing for a chat with nothing to confirm", async () => {
    const chat = mount();
    act(() => { document.dispatchEvent(new Event("visibilitychange")); window.dispatchEvent(new Event("online")); });
    await settle();
    expect(reads).toBe(0);
    answer = saved;
    act(() => chat.result.current.begin("r1", "r1"));
    await settle();
    expect(chat.state()).toBe("terminal");
    act(() => { document.dispatchEvent(new Event("visibilitychange")); window.dispatchEvent(new Event("pageshow")); });
    await settle();
    expect(reads).toBe(1);
  });

  it("does not check while the page is hidden", async () => {
    const chat = mount();
    act(() => chat.result.current.begin("r1", "r1"));
    await settle();
    const hidden = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    act(() => { document.dispatchEvent(new Event("visibilitychange")); });
    await settle();
    expect(reads).toBe(1);
    hidden.mockRestore();
  });

  it("stops listening when the chat is closed", async () => {
    const chat = mount();
    act(() => chat.result.current.begin("r1", "r1"));
    await settle();
    chat.unmount();
    window.dispatchEvent(new Event("online"));
    await vi.advanceTimersByTimeAsync(60_000);
    expect(reads).toBe(1);
  });
});
