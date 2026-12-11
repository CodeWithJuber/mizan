import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ShareTarget } from "./api";

// The first load fails as a lost chunk does; the next one gives the dialog.
const chunk = vi.hoisted(() => ({ failures: 1, loads: 0 }));
vi.mock("./ShareDialog", async () => {
  chunk.loads += 1;
  if (chunk.failures > 0) {
    chunk.failures -= 1;
    throw new TypeError("Failed to fetch dynamically imported module");
  }
  return {
    ShareDialog: ({ target }: { target: ShareTarget }) => <dialog open aria-label="Share">{JSON.stringify(target)}</dialog>,
  };
});

import { LazyShareDialog } from "./LazyShareDialog";

afterEach(cleanup);

describe("the share dialog loaded on demand", () => {
  it("says so in place when it does not load, and Try again loads it", async () => {
    const onClose = vi.fn();
    render(<LazyShareDialog target={{ chatId: "chat-1", messageId: "m-9" }} onClose={onClose} />);
    const failed = await screen.findByRole("dialog", { name: "The share window did not load" });
    expect(failed.textContent).toMatch(/Check your connection/);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    const dialog = await screen.findByRole("dialog", { name: "Share" });
    expect(JSON.parse(dialog.textContent ?? "")).toEqual({ chatId: "chat-1", messageId: "m-9" });
    expect(chunk.loads).toBe(2);
    expect(onClose).not.toHaveBeenCalled();
  });
});
