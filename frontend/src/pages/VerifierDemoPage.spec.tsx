import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

const api = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  patch: vi.fn(),
  del: vi.fn(),
  API_URL: "/api",
}));

vi.mock("../hooks/useApi", () => ({ useApi: () => api }));

import VerifierDemoPage from "./VerifierDemoPage";

const bundle = {
  run_id: "demo-abc",
  overall_verdict: "supported",
  chain_head: "sha256:0123456789abcdef",
  verify: { ok: true, checked: 5, first_broken_seq: null, reason: null },
  claims: [
    {
      claim_id: "sha256:claim1",
      text: "2:255 is Ayat al-Kursi.",
      tag: "verified",
      verdict: { status: "pass", reason: "1 supporting source(s) >= threshold 1" },
    },
  ],
  evidence: [
    {
      source_kind: "quran",
      source_ref: "2:255",
      edition: "uthmani-v1.1",
      excerpt: "اللَّهُ لَا إِلَٰهَ إِلَّا هُوَ",
      excerpt_hash: "sha256:evidence1",
      stance: "supports",
    },
  ],
  morphology: {
    word: "كتب",
    root: "كتب",
    root_provenance: "verified",
    pattern: "VERB_PAST",
    pattern_provenance: "heuristic",
  },
  checkpoints: [{ step_kind: "question" }, { step_kind: "verdict_issue" }],
};

describe("VerifierDemoPage", () => {
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("opens with one next action and an honest empty state", () => {
    render(<VerifierDemoPage />);
    expect(screen.getByRole("button", { name: "Run verification" })).toBeTruthy();
    expect(screen.getByText(/Nothing verified yet/)).toBeTruthy();
    expect(api.post).not.toHaveBeenCalled();
  });

  it("runs the demo and shows verdict, tags, chain and morphology", async () => {
    api.post.mockResolvedValue(bundle);
    render(<VerifierDemoPage />);
    fireEvent.click(screen.getByRole("button", { name: "Run verification" }));
    expect(await screen.findByText("Supported")).toBeTruthy();
    expect(screen.getByText(/Chain verified/)).toBeTruthy();
    expect(screen.getByText(/✅ verified/)).toBeTruthy();
    expect(screen.getByText(/pattern VERB_PAST/)).toBeTruthy();
    expect(api.post).toHaveBeenCalledWith(
      "/verifier/demo/run",
      expect.objectContaining({
        generator_actor_id: "demo-generator",
        verifier_actor_id: "demo-verifier",
      }),
    );
  });

  it("cold user: exactly one next action, Arabic fields are RTL", () => {
    render(<VerifierDemoPage />);
    expect(screen.getAllByRole("button", { name: "Run verification" })).toHaveLength(1);
    expect(screen.getByLabelText("Evidence excerpt").getAttribute("dir")).toBe("rtl");
    expect(screen.getByLabelText(/Arabic word/).getAttribute("dir")).toBe("rtl");
    expect(screen.getByText(/press Run verification/)).toBeTruthy();
  });

  it("announces the running state and disables the one action", async () => {
    let resolve!: (v: unknown) => void;
    api.post.mockReturnValue(new Promise((r) => { resolve = r; }));
    render(<VerifierDemoPage />);
    fireEvent.click(screen.getByRole("button", { name: "Run verification" }));
    const busy = await screen.findByRole("button", { name: /Verifying/ });
    expect((busy as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByRole("status").textContent).toMatch(/Verifying/);
    resolve(bundle);
    expect(await screen.findByText("Supported")).toBeTruthy();
    // Morphology root is Arabic: rendered RTL, not reordered into the Latin line.
    const root = screen.getByText(/root/).querySelector('[dir="rtl"]');
    expect(root?.textContent).toContain("كتب");
  });

  it("shows the server reason on error with a fix, keeping the form", async () => {
    api.post.mockRejectedValue(
      new Error("claim 0 tagged 'verified' has unpinned source quran:2:255"),
    );
    render(<VerifierDemoPage />);
    fireEvent.click(screen.getByRole("button", { name: "Run verification" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("unpinned source");
    expect(screen.getByRole("button", { name: "Run verification" })).toBeTruthy();
  });
});
