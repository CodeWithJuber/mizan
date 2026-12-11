import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { SnapshotMessages } from "./SnapshotView";
import type { SharedMessage, SharedView } from "./api";

const SHA = "a".repeat(64);

function view(text: string, extra: Partial<SharedMessage> = {}): SharedView {
  return {
    kind: "chat",
    title: "Grants",
    taken: "2026-12-09T10:00:00+00:00",
    omitted: 0,
    messages: [
      { role: "user", text: "Which grants?", at: "", images: [{ sha: SHA, media_type: "image/png" }] },
      { role: "assistant", text, at: "", ...extra },
    ],
  };
}

afterEach(cleanup);

describe("SnapshotMessages", () => {
  it("shows the question and the answer with what MIZAN did, in plain words", () => {
    render(
      <SnapshotMessages
        view={view("The fund opens in May.", {
          steps: [{ label: "Searched the web", count: 2, ok: true }],
          sources: [{ title: "The fund", url: "https://example.org/fund" }],
        })}
        imageUrl={(sha) => `/api/public/share/code/images/${sha}`}
      />,
    );
    expect(screen.getByRole("article", { name: "Question" })).toBeTruthy();
    expect(screen.getByText("Searched the web (2)")).toBeTruthy();
    const source = screen.getByRole("link", { name: "The fund" });
    expect(source.getAttribute("rel")).toContain("noreferrer");
    const image = screen.getByRole("img", { name: "Sent with the question" });
    expect(image.getAttribute("src")).toBe(`/api/public/share/code/images/${SHA}`);
  });

  it("never loads a picture from elsewhere, and a script link is not a link", async () => {
    render(
      <SnapshotMessages
        view={view("See ![tracker](https://tracker.example/p.png) and [run](javascript:alert(1)) or [docs](https://docs.example/a).")}
      />,
    );
    await screen.findByText(/docs/);
    expect(document.querySelector('img[src*="tracker.example"]')).toBeNull();
    expect(document.querySelector('a[href^="javascript"]')).toBeNull();
    // Without an image address the question's picture is named, not fetched.
    expect(document.querySelectorAll("img")).toHaveLength(0);
  });

  it("says beside each answer that it was written with AI and may contain mistakes", () => {
    render(<SnapshotMessages view={view("The fund opens in May.")} />);
    const answer = screen.getByRole("article", { name: "Answer" });
    expect(within(answer).getByText("Answer from MIZAN")).toBeTruthy();
    expect(within(answer).getByText("Written with AI; it may contain mistakes.")).toBeTruthy();
    const question = screen.getByRole("article", { name: "Question" });
    expect(within(question).queryByText(/Written with AI/)).toBeNull();
  });

  it("says when a message was too long for a shared link and was cut", () => {
    render(<SnapshotMessages view={view("The start of a long answer", { cut: true })} />);
    expect(
      screen.getByText("This message is longer than a shared link holds: its end and its checks are not in this copy."),
    ).toBeTruthy();
  });

  it("says how many earlier messages are left out", () => {
    render(<SnapshotMessages view={{ ...view("x"), omitted: 3 }} />);
    expect(screen.getByText("3 earlier message(s) are not in this snapshot.")).toBeTruthy();
  });
});
