import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

vi.mock("./ui/confirm", () => ({ confirmDialog: vi.fn(async () => true) }));

import { ApiError } from "../hooks/useApi";
import { confirmDialog } from "./ui/confirm";
import type { ApiClient } from "../types";
import type { ProfilesView } from "../utils/harness";
import HarnessProfiles from "./HarnessProfiles";

const SETTINGS = ["MIZAN_PRECOMPLETION", "MIZAN_EFFORT_SANDWICH"];
const LEVELS = ["low", "medium", "high", "xhigh", "max"];

function view(profiles: ProfilesView["profiles"], extra: Partial<ProfilesView> = {}): ProfilesView {
  return { profiles, readable: true, error: null, settings: SETTINGS, levels: LEVELS, ...extra };
}

function client(first: ProfilesView, put?: (body: Record<string, unknown>) => Promise<Record<string, unknown>>) {
  const calls: Record<string, unknown>[] = [];
  const api = {
    get: vi.fn(async () => first as unknown as Record<string, unknown>),
    put: vi.fn(async (_path: string, body?: Record<string, unknown>) => {
      calls.push(body ?? {});
      if (put) return put(body ?? {});
      const profiles = ((body?.profiles ?? []) as ProfilesView["profiles"]).map((p) => ({ ...p, digest: "f".repeat(64) }));
      return view(profiles) as unknown as Record<string, unknown>;
    }),
  } as unknown as ApiClient;
  return { api, calls };
}

const saved = { name: "fast", match: "vendor-model-mini-*", effort: "low", digest: "0123456789abcdef".repeat(4) };

describe("HarnessProfiles", () => {
  afterEach(cleanup);

  it("lists each profile with its pattern and the start of its digest", async () => {
    const { api } = client(view([saved]));
    render(<HarnessProfiles api={api} />);
    expect(screen.getByText("Loading profiles…")).toBeTruthy();
    const row = (await screen.findByText("fast")).closest("li")!;
    expect(row.textContent).toContain("vendor-model-mini-*");
    expect(row.textContent).toContain("0123456789ab");
    expect(row.textContent).not.toContain("0123456789abc");
  });

  it("says what happens with no profiles and how to add one", async () => {
    const { api } = client(view([]));
    render(<HarnessProfiles api={api} />);
    expect(await screen.findByText(/No profiles yet/)).toBeTruthy();
  });

  it("adds a profile in a dialog and saves the whole list without digests", async () => {
    const { api, calls } = client(view([saved]));
    render(<HarnessProfiles api={api} />);
    fireEvent.click(await screen.findByRole("button", { name: "Add a profile" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: "lean" } });
    fireEvent.change(within(dialog).getByLabelText("Model pattern"), { target: { value: "vendor-*" } });
    fireEvent.change(within(dialog).getByLabelText("Tools denied"), { target: { value: "http_post, bash" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save profile" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(calls[0]).toEqual({
      profiles: [
        { name: "fast", match: "vendor-model-mini-*", effort: "low" },
        { name: "lean", match: "vendor-*", harness: {}, addendum: "", tools_allow: [], tools_deny: ["http_post", "bash"] },
      ],
    });
    expect(await screen.findByText("lean")).toBeTruthy();
  });

  it("shows the server's validation error on its field and keeps the dialog open", async () => {
    const refusal = async () => {
      throw new ApiError(422, "profiles.1.match: bad", [
        { loc: ["body", "profiles", 1, "match"], msg: "Value error, A pattern is a model id with * and ? as wildcards" },
      ]);
    };
    const { api } = client(view([saved]), refusal);
    render(<HarnessProfiles api={api} />);
    fireEvent.click(await screen.findByRole("button", { name: "Add a profile" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: "lean" } });
    const pattern = within(dialog).getByLabelText("Model pattern");
    fireEvent.change(pattern, { target: { value: "vendor-(a)+" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save profile" }));
    expect(await within(dialog).findByText("A pattern is a model id with * and ? as wildcards")).toBeTruthy();
    expect(pattern.getAttribute("aria-invalid")).toBe("true");
    expect(pattern.getAttribute("aria-describedby")).toBe("hp-match-error");
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("edits a profile in place, its settings shown as saved", async () => {
    const { api, calls } = client(view([{ ...saved, harness: { MIZAN_PRECOMPLETION: false } }]));
    render(<HarnessProfiles api={api} />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit fast" }));
    const dialog = await screen.findByRole("dialog");
    expect((within(dialog).getByLabelText("Name") as HTMLInputElement).value).toBe("fast");
    expect(within(dialog).getByLabelText("precompletion").textContent).toContain("Off");
    expect(within(dialog).getByLabelText("effort sandwich").textContent).toContain("Server's setting");
    expect(within(dialog).getByLabelText("Effort").textContent).toContain("low");
    fireEvent.change(within(dialog).getByLabelText("Model pattern"), { target: { value: "vendor-model-*" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save profile" }));
    await waitFor(() => expect(calls).toHaveLength(1));
    const [profile] = calls[0].profiles as Record<string, unknown>[];
    expect(profile).toMatchObject({ name: "fast", match: "vendor-model-*", effort: "low", harness: { MIZAN_PRECOMPLETION: false } });
  });

  it("removes a profile after asking", async () => {
    const { api, calls } = client(view([saved, { name: "slow", match: "vendor-*", digest: "e".repeat(64) }]));
    render(<HarnessProfiles api={api} />);
    fireEvent.click(await screen.findByRole("button", { name: "Remove fast" }));
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0]).toEqual({ profiles: [{ name: "slow", match: "vendor-*" }] });
  });

  it("does not let an unreadable file be overwritten by an edit and says how to fix it", async () => {
    const { api } = client(view([], { readable: false, error: "invalid JSON" }));
    render(<HarnessProfiles api={api} />);
    expect((await screen.findByRole("alert")).textContent).toContain("invalid JSON");
    expect((screen.getByRole("button", { name: "Add a profile" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("replaces an unreadable file only after asking, and names the backup it kept", async () => {
    const backup = "harness_profiles.json.bad-20261207T101500Z";
    const { api, calls } = client(view([], { readable: false, error: "invalid JSON" }), async () =>
      view([], { backup }) as unknown as Record<string, unknown>,
    );
    render(<HarnessProfiles api={api} />);
    fireEvent.click(await screen.findByRole("button", { name: "Replace the unreadable file (a backup is kept)" }));
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(vi.mocked(confirmDialog)).toHaveBeenCalled();
    expect(calls[0]).toEqual({ profiles: [], replace_unreadable: true });
    expect((await screen.findByRole("status")).textContent).toContain(backup);
    expect((screen.getByRole("button", { name: "Add a profile" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("changes nothing when the person does not confirm the replacement", async () => {
    vi.mocked(confirmDialog).mockResolvedValueOnce(false);
    const { api, calls } = client(view([], { readable: false, error: "invalid JSON" }));
    render(<HarnessProfiles api={api} />);
    fireEvent.click(await screen.findByRole("button", { name: "Replace the unreadable file (a backup is kept)" }));
    await waitFor(() => expect(vi.mocked(confirmDialog)).toHaveBeenCalled());
    expect(calls).toHaveLength(0);
  });

  it("shows the lock again when the file became unreadable before a save", async () => {
    const refusal = async () => {
      throw new ApiError(409, "The request is not valid", {
        code: "profiles_unreadable",
        message: "The saved profiles could not be read (JSONDecodeError); none are used. Nothing was saved",
      });
    };
    const { api } = client(view([saved]), refusal);
    render(<HarnessProfiles api={api} />);
    vi.mocked(api.get).mockResolvedValueOnce(
      view([], { readable: false, error: "JSONDecodeError" }) as unknown as Record<string, unknown>,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Remove fast" }));
    expect(await screen.findByRole("button", { name: "Replace the unreadable file (a backup is kept)" })).toBeTruthy();
  });

  it("names the problem when the profiles cannot be loaded and offers to try again", async () => {
    const api = { get: vi.fn(async () => { throw new ApiError(403, "Admin access required"); }) } as unknown as ApiClient;
    render(<HarnessProfiles api={api} />);
    expect((await screen.findByRole("alert")).textContent).toContain("Admin access required");
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});
