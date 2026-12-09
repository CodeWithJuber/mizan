import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

const record = { id: "k1", type: "semantic", content: "Water boils at 100 °C at sea level", importance: 0.7, tags: [] };

// One client for every render, as useApi gives a stable one.
const api = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  patch: vi.fn(),
  del: vi.fn(),
  API_URL: "/api",
}));

vi.mock("../hooks/useApi", () => ({ useApi: () => api }));
// Stored knowledge records are an administrator's (`/api/memory/*`).
const who = vi.hoisted(() => ({ admin: true }));
vi.mock("../app/auth", () => ({ useIsAdmin: () => who.admin }));
// The other panels on this page have their own specs and servers.
vi.mock("../components/DaftarPanel", () => ({ default: () => null }));
vi.mock("../components/LearningConsent", () => ({ LearningConsent: () => null }));
vi.mock("../components/ReaderLessons", () => ({ ReaderLessons: () => null }));
vi.mock("../components/ConversationMemorySummary", () => ({ ConversationMemorySummary: () => null }));

import MemoryPage from "./MemoryPage";

describe("MemoryPage", () => {
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    who.admin = true;
  });

  it("names itself in plain words with its MIZAN name beside", async () => {
    api.get.mockResolvedValue({ results: [] });
    render(<MemoryPage />);
    expect(screen.getByRole("heading", { name: "Memory · Daftar" })).toBeTruthy();
    await screen.findByText("No knowledge records stored yet");
  });

  it("shows a person who is not an administrator their own parts only, with no error", () => {
    who.admin = false;
    render(<MemoryPage />);
    expect(screen.getByRole("heading", { name: "Memory · Daftar" })).toBeTruthy();
    expect(screen.queryByText("Knowledge records")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(api.get).not.toHaveBeenCalled();
    expect(api.post).not.toHaveBeenCalled();
  });

  it("opens with the stored knowledge records", async () => {
    api.get.mockResolvedValue({ results: [record] });
    render(<MemoryPage />);
    expect(await screen.findByText(record.content)).toBeTruthy();
    expect(api.get).toHaveBeenCalledTimes(1);
    expect(api.get).toHaveBeenCalledWith("/memory/list?limit=30");
    expect(api.post).not.toHaveBeenCalled();
  });

  it("says when the records could not be loaded, and Try again loads them", async () => {
    api.get.mockRejectedValueOnce(new Error("Request failed (500)")).mockResolvedValue({ results: [record] });
    render(<MemoryPage />);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Request failed (500)");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(record.content)).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(api.get).toHaveBeenCalledTimes(2);
  });

  it("searches with the words typed and the kind chosen", async () => {
    api.get.mockResolvedValue({ results: [] });
    api.post.mockResolvedValue({ results: [record] });
    render(<MemoryPage />);
    await screen.findByText("No knowledge records stored yet");
    fireEvent.change(screen.getByRole("textbox", { name: "Search memories" }), { target: { value: "water" } });
    fireEvent.click(screen.getByRole("button", { name: "Knowledge" }));
    expect(await screen.findByText(record.content)).toBeTruthy();
    expect(api.post).toHaveBeenCalledWith("/memory/query", { query: "water", limit: 30, memory_type: "semantic" });
  });
});
