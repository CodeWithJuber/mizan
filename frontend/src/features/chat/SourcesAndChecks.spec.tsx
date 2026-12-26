import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { SourcesAndChecks } from "./SourcesAndChecks";
import type { MessageUsageMeta } from "../../types";

const isnad = {
  counts: { sahih: 2, hasan: 1, daif: 1, mawdu: 0 },
  claims: 4,
  supported: 0.75,
  ledger: [
    { text: "Sabr is patience in hardship.", kind: "sentence", grade: "sahih", support: ["Lane's Lexicon"] },
    { text: "A loop prints three numbers.", kind: "sentence", grade: "daif", support: [] },
  ],
};

describe("SourcesAndChecks", () => {
  afterEach(cleanup);

  it("keeps the opened Isnad in plain words, never a bare 0% or da'if (#126)", () => {
    const unchecked = { counts: { sahih: 0, hasan: 0, daif: 7, mawdu: 0 }, claims: 7, supported: 0, ledger: [] };
    render(<SourcesAndChecks meta={{ isnad: unchecked } as unknown as MessageUsageMeta} />);
    fireEvent.click(screen.getByRole("button", { expanded: false }));
    const opened = screen.getByTitle("What supports each claim (Isnad)");
    expect(opened.textContent).toContain("7 model's words only");
    expect(opened.textContent).not.toMatch(/da'if/i);
    expect(screen.getByRole("img", { name: /Claims/ }).getAttribute("aria-label")).toBe("Claims: 7 model's words only");
  });

  it("says why each line from another chat was used (#126)", () => {
    const recalled = [{ session_id: "old", created_at: "2026-12-01T08:00:00Z", content: "I work at a bakery", because: ["bakery", "work"] }];
    render(<SourcesAndChecks meta={{ recalled } as unknown as MessageUsageMeta} />);
    fireEvent.click(screen.getByRole("button", { expanded: false }));
    expect(screen.getByText(/recalled for: bakery, work/)).toBeTruthy();
  });

  it("names who did the work: a small model, the teacher it called, or MIZAN alone", () => {
    const lisan = { calls: 5, student: { model: "qwen3:4b", passed: false, teacher: "claude-sonnet-5" } };
    render(<SourcesAndChecks meta={{ model: "claude-sonnet-5", lisan } as MessageUsageMeta} />);
    expect(screen.getByText("Teacher called · claude-sonnet-5")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { expanded: false }));
    expect(screen.getByText(/qwen3:4b, a smaller model, tried first, but its work failed MIZAN's checks/)).toBeTruthy();
    cleanup();
    render(<SourcesAndChecks meta={{ lisan: { calls: 0, zero_call: true } } as MessageUsageMeta} />);
    expect(screen.getByText("MIZAN alone")).toBeTruthy();
    cleanup();
    // The agent's own model simply answered: its chip names it, nothing is added.
    render(<SourcesAndChecks meta={{ model: "claude-sonnet-5", lisan: { calls: 1, zero_call: false } } as MessageUsageMeta} />);
    expect(screen.queryByText(/Small model|Teacher called|MIZAN alone/)).toBeNull();
  });

  it("shows nothing when there is nothing to show", () => {
    const { container } = render(<SourcesAndChecks meta={{} as MessageUsageMeta} />);
    expect(container.innerHTML).toBe("");
  });

  it("folds the Isnad grades and usage into one row that opens the details", () => {
    const meta = { model: "m-1", input_tokens: 812, output_tokens: 96, isnad } as unknown as MessageUsageMeta;
    render(<SourcesAndChecks meta={meta} />);
    const row = screen.getByRole("button", { expanded: false });
    expect(row.textContent).toContain("2 verified · 1 supported · 1 model's words only");
    expect(row.textContent).toContain("m-1");
    expect(screen.queryByText("Sources — what supports each claim")).toBeNull();
    fireEvent.click(row);
    expect(screen.getByText("Sources — what supports each claim")).toBeTruthy();
    expect(screen.queryByText("Raw metadata (debug)")).toBeNull();
  });

  it("says plainly how many links the model wrote that MIZAN did not open", () => {
    const sidq = { mode: "strict", passed: true, links: { unopened: 2 } };
    render(<SourcesAndChecks meta={{ sidq } as unknown as MessageUsageMeta} />);
    const row = screen.getByRole("button", { expanded: false });
    expect(row.textContent).toContain("2 links not opened");
    fireEvent.click(row);
    expect(screen.getByText("2 links were written by the model. MIZAN did not open them.")).toBeTruthy();
    expect(screen.queryByText(/actions claimed without a receipt, and links/)).toBeNull();
    cleanup();
    render(<SourcesAndChecks meta={{ sidq: { ...sidq, links: { unopened: 1 } } } as unknown as MessageUsageMeta} />);
    fireEvent.click(screen.getByRole("button", { expanded: false }));
    expect(screen.getByText("1 link was written by the model. MIZAN did not open it.")).toBeTruthy();
    cleanup();
    const { container } = render(
      <SourcesAndChecks meta={{ sidq: { mode: "strict", passed: true } } as unknown as MessageUsageMeta} />,
    );
    expect(container.innerHTML).toBe("");
  });

  it("notes drift from the project's goal only when the alarm is on, and stops nothing", () => {
    const niyyah = {
      scope: "project", goal: "A todo list app", goal_source: "stated", work: 2, drift: 1, cusum: 1.3,
      alarm: true, off_goal: ["workspace_write billing/invoice.py"],
    };
    render(<SourcesAndChecks meta={{ niyyah } as unknown as MessageUsageMeta} />);
    const row = screen.getByRole("button", { expanded: false });
    expect(row.textContent).toContain("Off the project's goal?");
    fireEvent.click(row);
    expect(screen.getByText(/the goal you set: “A todo list app”/)).toBeTruthy();
    expect(screen.getByText("workspace_write billing/invoice.py")).toBeTruthy();
    cleanup();
    const { container } = render(
      <SourcesAndChecks meta={{ niyyah: { ...niyyah, alarm: false } } as unknown as MessageUsageMeta} />,
    );
    expect(container.innerHTML).toBe("");
  });

  it("warns on the BYO spending cap, quiet when within caps", () => {
    const billing = { scope: "last_provider_call", provider: "anthropic", cap_alert: "exceeded_100", input_tokens: 1000, output_tokens: 500, estimated_cost_usd: 0.01, cost_estimated: true };
    render(<SourcesAndChecks meta={{ billing } as unknown as MessageUsageMeta} />);
    const row = screen.getByRole("button", { expanded: false });
    expect(row.textContent).toContain("spending cap reached");
    fireEvent.click(row);
    expect(screen.getByText("Your spending cap")).toBeTruthy();
    expect(screen.getByText(/Last model call \(anthropic\)/)).toBeTruthy();
    cleanup();
    const { container } = render(
      <SourcesAndChecks meta={{ billing: { ...billing, cap_alert: "ok" } } as unknown as MessageUsageMeta} />,
    );
    expect(container.innerHTML).toBe("");
  });

  it("never shows a chip that only says Details: the row names what it holds", () => {
    render(<SourcesAndChecks meta={{ completion_status: "evidence_observed" } as MessageUsageMeta} />);
    const row = screen.getByRole("button", { expanded: false });
    expect(row.textContent).toContain("Tool results observed");
    expect(row.textContent).not.toContain("Details");
    cleanup();
    // Debug mode with nothing measured: no row that opens onto nothing.
    const { container } = render(<SourcesAndChecks meta={{} as MessageUsageMeta} cognitive={{}} debug />);
    expect(container.innerHTML).toBe("");
  });

  it("says each check in plain words, its name as a tooltip, and nothing under 12 px", () => {
    const sidq = { checked: 2, corrected: [{ kind: "arithmetic", before: "2+2=5", after: "2+2=4" }], removed: [], flagged: [] };
    const { container } = render(<SourcesAndChecks meta={{ isnad, sidq } as unknown as MessageUsageMeta} />);
    fireEvent.click(screen.getByRole("button", { expanded: false }));
    expect(screen.getByText("Sources — what supports each claim").getAttribute("title")).toMatch(/^Isnad/);
    expect(container.innerHTML).not.toMatch(/text-\[(9|10|11)px\]/);
  });

  it("shows the raw metadata only in debug mode", () => {
    render(<SourcesAndChecks meta={{ model: "m-1" } as MessageUsageMeta} debug />);
    fireEvent.click(screen.getByRole("button"));
    expect(screen.getByText("Raw metadata (debug)")).toBeTruthy();
  });
});

describe("SourcesAndChecks: model calls and the run record (FR-004)", () => {
  afterEach(cleanup);

  it("lists each model call and links to the run's record", async () => {
    const { MemoryRouter } = await import("react-router-dom");
    const meta = {
      model: "claude-opus-5-5", input_tokens: 1300, output_tokens: 80, cost_usd: 0.02,
      calls: [
        { model: "claude-haiku-5-5", input_tokens: 300, output_tokens: 20, cost_usd: 0.0004, cost_estimated: true },
        { model: "claude-opus-5-5", input_tokens: 1000, output_tokens: 60 },
      ],
      run_record: "a".repeat(32),
    } as unknown as MessageUsageMeta;
    render(<MemoryRouter><SourcesAndChecks meta={meta} /></MemoryRouter>);
    fireEvent.click(screen.getByRole("button", { expanded: false }));
    const items = screen.getByRole("list", { name: "Model calls" }).querySelectorAll("li");
    expect([...items].map((item) => item.textContent)).toEqual([
      "claude-haiku-5-5 · 300 in / 20 out · ~$0.0004",
      "claude-opus-5-5 · 1.0k in / 60 out",
    ]);
    const link = screen.getByRole("link", { name: "Open this run's record" });
    expect(link.getAttribute("href")).toBe(`/settings/oversight?run=${"a".repeat(32)}`);
  });

  it("shows no list for one call and no link without a record", async () => {
    const { MemoryRouter } = await import("react-router-dom");
    const meta = { model: "m-1", input_tokens: 10, output_tokens: 2, calls: [{ model: "m-1" }] } as unknown as MessageUsageMeta;
    render(<MemoryRouter><SourcesAndChecks meta={meta} /></MemoryRouter>);
    fireEvent.click(screen.getByRole("button", { expanded: false }));
    expect(screen.queryByRole("list", { name: "Model calls" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Open this run's record" })).toBeNull();
  });
});
