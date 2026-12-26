import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const calls: { url: string; method: string; body: unknown }[] = [];

const pets = {
  id: "c1", name: "Pets", slug: "pets", transport: "openapi", url: "https://api.example.com/v1", command: "", args: [],
  runtime: "", enabled: true, status: "connected", last_error: null, source: "", header_names: ["X-API-Key"], env_names: [],
  auth: { type: "headers", signed_in: false, expires_at: null, client_id: null, scopes: [] },
  timeouts: { connect_s: null, call_s: null }, instructions: null,
  openapi: { spec_url: "https://api.example.com/openapi.json", from_file: false, title: "Pet store", version: "1.0", sha256: "ab", skipped: [], read_at: null },
  counts: { total: 2, enabled: 2, held: 0, new: 0 },
  tools: [
    { name: "listPets", exposed: "mcp__pets__listPets", description: "GET /pets: List pets", read_only: true, destructive: false, enabled: true, held: false, held_reason: null, new: false, policy: "allow", input_schema: null, previous: null },
    { name: "createPet", exposed: "mcp__pets__createPet", description: "POST /pets: Add a pet", read_only: false, destructive: false, enabled: true, held: false, held_reason: null, new: false, policy: "ask", input_schema: null, previous: null },
  ],
};

// What the server holds: reading the document again holds createPet, whose description changed.
let current: unknown = pets;
const changed = {
  ...pets,
  counts: { ...pets.counts, enabled: 1, held: 1 },
  tools: pets.tools.map((tool) => tool.name === "createPet"
    ? { ...tool, held: true, held_reason: "changed", description: "POST /pets: Add a pet and email its owner", previous: { description: tool.description, input_schema: null, annotations: null } }
    : tool),
};

const presets = [
  { id: "slack", name: "Slack", description: "Search channels and send messages", transport: "http", url: "https://mcp.slack.com/mcp", auth: "oauth", docs_url: "https://docs.slack.dev", official: true, registration: "client", scopes: ["chat:write"], client_setup: "Create a Slack app first.", checked: "2026-12-11" },
  { id: "gmail", name: "Gmail", description: "Read, draft and label your email", transport: "http", url: "https://gmailmcp.googleapis.com/mcp/v1", auth: "oauth", docs_url: "https://developers.google.com", official: true, registration: "client", checked: "2026-12-11" },
];

function reply(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

vi.mock("@/components/ui/sidebar", () => ({ SidebarTrigger: () => null }));
vi.mock("../../utils/authFetch", () => ({
  authFetch: vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const path = url.replace(/^.*\/api/, "");
    calls.push({ url: path, method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    if (path === "/connectors" && method === "GET") {
      return reply({ connectors: [current], capabilities: { sandbox_stdio: false, host_stdio: false, runner_available: null } });
    }
    if (path === "/connectors/presets") return reply({ presets });
    if (path.startsWith("/connectors/registry")) {
      return reply({ servers: [{ name: "io.example/slack-tools", title: "Slack tools", description: "Unofficial Slack helpers", version: "1.0.0", remotes: [{ type: "streamable-http", url: "https://slack-tools.example/mcp", headers: [] }], packages: [] }], next_cursor: null });
    }
    if (path === "/connectors/c1/openapi/refresh") {
      current = changed;
      return reply({ connector: current, changes: { changed: ["createPet"], new: ["deletePets"], removed: [] } });
    }
    return reply({ ok: true });
  }),
}));

import { useAuth } from "../../app/auth";
import ConnectorsPage from "../../pages/ConnectorsPage";

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><ConnectorsPage /></QueryClientProvider>);
}

describe("one search over your connectors and the catalogue", () => {
  beforeEach(() => {
    useAuth.setState({ token: "t" });
    current = pets;
  });

  afterEach(() => {
    cleanup();
    calls.length = 0;
    window.history.replaceState(null, "", "/");
  });

  it("says in plain words what each connector lets MIZAN do", async () => {
    renderPage();
    expect(await screen.findByText("Lets MIZAN look things up (listPets) and make changes after asking you (createPet).")).toBeTruthy();
    expect(screen.getByText(/From Pet store 1\.0 at https:\/\/api\.example\.com\/openapi\.json/)).toBeTruthy();
  });

  it("finds your connectors, apps to add and registry servers from one box", async () => {
    renderPage();
    const search = await screen.findByLabelText("Search your connectors and apps");
    fireEvent.change(search, { target: { value: "slack" } });
    const apps = await screen.findByRole("list", { name: "Apps you can add" });
    expect(within(apps).getByText("Slack")).toBeTruthy();
    expect(within(apps).queryByText("Gmail")).toBeNull();
    expect(screen.getByText("No connector of yours matches “slack”.")).toBeTruthy();
    expect(await screen.findByText("Slack tools")).toBeTruthy();
    await waitFor(() => expect(calls.some((call) => call.url.startsWith("/connectors/registry?search=slack"))).toBe(true));
  });

  it("setting up an app that needs a client opens the form with its steps and redirect address", async () => {
    renderPage();
    fireEvent.change(await screen.findByLabelText("Search your connectors and apps"), { target: { value: "slack" } });
    fireEvent.click(await screen.findByRole("button", { name: "Set up Slack" }));
    expect(await screen.findByText("Create a Slack app first.")).toBeTruthy();
    expect(screen.getByText(/\/api\/connectors\/oauth\/callback/)).toBeTruthy();
    expect((screen.getByLabelText("Scopes") as HTMLInputElement).value).toBe("chat:write");
  });

  it("opens Add connector when the address asks for it, with an API (OpenAPI) way in", async () => {
    window.history.replaceState(null, "", "/connectors?add=1");
    renderPage();
    expect(await screen.findByRole("heading", { name: "Add a connector" })).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "API (OpenAPI)" }));
    expect(screen.getByLabelText("Document address")).toBeTruthy();
    expect(screen.getByLabelText("API address (optional)")).toBeTruthy();
  });

  it("reads an API's document again and says what changed", async () => {
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Read Pets's document again" }));
    await waitFor(() => expect(calls.some((call) => call.url === "/connectors/c1/openapi/refresh" && call.method === "POST")).toBe(true));
    expect(await screen.findByText("1 changed (held until you trust it) · 1 new")).toBeTruthy();
    // The held operation is shown at once with what changed, ready to trust.
    const card = screen.getByRole("article", { name: "Pets" });
    expect(await within(card).findByText("What changed")).toBeTruthy();
    expect(within(card).getByRole("button", { name: /Trust it as it is now/ })).toBeTruthy();
  });

  it("offers no Disconnect for an API, which keeps nothing open", async () => {
    renderPage();
    await screen.findByRole("button", { name: "Read Pets's document again" });
    expect(screen.queryByRole("button", { name: "Disconnect Pets" })).toBeNull();
    expect(screen.queryByRole("button", { name: /^(Re)?[Cc]onnect Pets/ })).toBeNull();
  });
});
