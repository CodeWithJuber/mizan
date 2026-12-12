import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { Agent, ApiClient } from "../types";
import { agentFormData, type AgentFormData } from "../utils/agentSettings.ts";
import { AgentModal } from "./AgentModal";

vi.mock("./Toast", () => ({ addToast: vi.fn() }));
// Your own context (docs/my-knowledge.md) has its own specs: here only that the dialog places it.
vi.mock("../features/agents/TryAgent", () => ({ TryAgent: () => <p>try box</p> }));
vi.mock("../features/agents/AgentHistory", () => ({ AgentHistory: ({ agentId }: { agentId: string }) => <p>history of {agentId}</p> }));
vi.mock("../features/context/KnowledgeManager", () => ({ KnowledgeManager: ({ scope }: { scope: string }) => <p>files in {scope}</p> }));

// Neutral model ids: the dialog lists models by name and never needs an id typed.
// Every model of the Anthropic provider is a Claude model to the dialog (isClaudeModel).
const responses: Record<string, Record<string, unknown>> = {
  "/providers": {
    active: "ollama", default_model: "small-1",
    providers: [{ name: "ollama", display: "Ollama", configured: true }, { name: "anthropic", display: "Anthropic", configured: true }],
  },
  "/connectors": { connectors: [{ id: "c1", name: "GitHub", slug: "github", enabled: true }] },
  "/agent-skills": { skills: [{ name: "tafsir-notes", description: "Notes", enabled: true }] },
};

function api(): ApiClient {
  const get = vi.fn(async (path: string) => {
    if (path.startsWith("/providers/ollama/models")) {
      return { models: [{ id: "small-1", name: "Small" }, { id: "large-2", name: "Large" }], total: 2 };
    }
    if (path.startsWith("/providers/anthropic/models")) return { models: [{ id: "fast-1", name: "Fast" }], total: 1 };
    return responses[path] ?? {};
  });
  const write = vi.fn(async () => ({}));
  return { get, post: write, put: write, patch: write, del: write, API_URL: "/api" };
}

function open(props: { editingAgent?: Agent | null; onSave: (data: AgentFormData) => Promise<void>; canShare?: boolean }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <AgentModal
          editingAgent={props.editingAgent ?? null}
          initialData={agentFormData()}
          api={api()}
          onSave={props.onSave}
          onClose={() => undefined}
          canShare={props.canShare}
          toolCatalog={["bash", "web_search"]}
        />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const katib: Agent = {
  id: "agent-2", name: "Katib", role: "katib", state: "resting", nafs_level: 1, total_tasks: 0, success_rate: 0, hikmah_count: 0,
  tools: ["bash"], model: "small-1", provider: "ollama", editable: true, shared: false, follows_default: false,
  settings: { orchestration: "mizan", starter_prompts: ["Hello"], avatar: "✍️" },
};

const advanced = () => fireEvent.click(screen.getByRole("button", { name: /Advanced settings/ }));

describe("AgentModal (the agent builder)", () => {
  afterEach(() => cleanup());

  it("creates an agent from a name, what it should do, a picture and starter prompts, on MIZAN's default model", async () => {
    const onSave = vi.fn(async (_data: AgentFormData) => undefined);
    open({ onSave, canShare: true });
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "  Planner  " } });
    fireEvent.change(screen.getByLabelText("What it should do"), { target: { value: "Plan my week around salah." } });
    fireEvent.change(screen.getByLabelText("Picture"), { target: { value: "🗓️" } });
    fireEvent.click(screen.getByRole("button", { name: "Add starter prompt" }));
    fireEvent.change(screen.getByLabelText("Starter prompt 1"), { target: { value: "Plan my week" } });
    fireEvent.click(screen.getByRole("switch", { name: "Share with everyone on this server" }));
    // Nothing else is needed up front: no model, no tab.
    expect(screen.queryByRole("tab")).toBeNull();
    expect(screen.getByText(/MIZAN's default model/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Create agent" }));
    await waitFor(() => expect(onSave).toHaveBeenCalledTimes(1));
    const saved = onSave.mock.calls[0][0];
    expect(saved).toMatchObject({ name: "Planner", system_prompt: "Plan my week around salah.", shared: true, followDefault: true });
    expect(saved.settings).toMatchObject({ avatar: "🗓️", starter_prompts: ["Plan my week"] });
  });

  it("offers Try it for a new agent, and adds its files and history once it is saved", () => {
    open({ onSave: vi.fn(async () => undefined) });
    expect(screen.getByText("try box")).toBeTruthy();
    expect(screen.queryByText(/files in agent:/)).toBeNull();
    cleanup();
    open({ editingAgent: katib, onSave: vi.fn(async () => undefined) });
    expect(screen.getByText("try box")).toBeTruthy();
    expect(screen.getByText("files in agent:agent-2")).toBeTruthy();
    expect(screen.getByText("history of agent-2")).toBeTruthy();
  });

  it("offers MIZAN's default model first and lists models by name under Advanced", async () => {
    const onSave = vi.fn(async (_data: AgentFormData) => undefined);
    open({ onSave });
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Writer" } });
    advanced();
    const model = screen.getByLabelText("Model") as HTMLSelectElement;
    expect(model.options[0].textContent).toBe("MIZAN's default model");
    await waitFor(() => expect(within(model).getByRole("option", { name: "Large" })).toBeTruthy());
    expect(Array.from(model.options).some((option) => option.textContent?.includes("large-2"))).toBe(false);
    fireEvent.change(model, { target: { value: JSON.stringify(["ollama", "large-2"]) } });

    fireEvent.click(screen.getByRole("button", { name: "Create agent" }));
    await waitFor(() => expect(onSave).toHaveBeenCalledTimes(1));
    expect(onSave.mock.calls[0][0]).toMatchObject({ followDefault: false, provider: "ollama", model: "large-2" });
  });

  it("keeps how it works under Advanced: effort, steps, permission mode, orchestration, tools as groups, connectors and skills", async () => {
    const onSave = vi.fn(async (_data: AgentFormData) => undefined);
    open({ onSave });
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Careful" } });
    expect(screen.queryByLabelText("Max steps")).toBeNull();
    advanced();
    fireEvent.change(screen.getByLabelText("Who directs the work"), { target: { value: "hybrid" } });
    fireEvent.change(screen.getByLabelText("What it may do without asking"), { target: { value: "ask" } });
    fireEvent.change(screen.getByLabelText("Effort"), { target: { value: "high" } });
    fireEvent.change(screen.getByLabelText("Max steps"), { target: { value: "12" } });

    // A group of tools is one switch with a sentence saying what it lets the agent do.
    const code = screen.getByRole("switch", { name: "Run code and commands" });
    expect(code.getAttribute("aria-describedby")).toBeTruthy();
    expect(document.getElementById(code.getAttribute("aria-describedby") ?? "")?.textContent).toMatch(/sandbox/);
    fireEvent.click(code);
    // Single tools are still there for whoever wants them.
    fireEvent.click(screen.getByRole("button", { name: /Choose single tools/ }));
    fireEvent.click(screen.getByRole("button", { name: "web_search: available" }));

    const apps = screen.getByRole("switch", { name: "Connected apps" });
    const appsSentence = () => document.getElementById(apps.getAttribute("aria-describedby") ?? "")?.textContent ?? "";
    expect(appsSentence()).not.toMatch(/Only the connectors chosen/);
    fireEvent.click(await screen.findByRole("button", { name: "GitHub" }));
    // With a connector chosen, the apps switch says the connectors list decides which apps.
    expect(appsSentence()).toMatch(/Only the connectors chosen below are offered/);
    fireEvent.click(await screen.findByRole("button", { name: "tafsir-notes" }));
    fireEvent.click(screen.getByRole("switch", { name: "Let this agent save what it learns as skills" }));

    fireEvent.click(screen.getByRole("button", { name: "Create agent" }));
    await waitFor(() => expect(onSave).toHaveBeenCalledTimes(1));
    const settings = onSave.mock.calls[0][0].settings;
    expect(settings).toMatchObject({
      orchestration: "hybrid", permission_mode: "ask", effort: "high", max_steps: 12,
      tools_allow: ["web_search"], connectors: ["github"], skills: ["tafsir-notes"], learn_skills: false,
    });
    expect(settings.tools_deny).toEqual(expect.arrayContaining(["bash", "python_exec", "workspace_run"]));
  });

  it("sends a Claude model no temperature, and leaves it to other models", async () => {
    const onSave = vi.fn(async (_data: AgentFormData) => undefined);
    open({ onSave });
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Steady" } });
    advanced();
    const model = screen.getByLabelText("Model") as HTMLSelectElement;
    const temperature = () => screen.getByLabelText("Temperature") as HTMLInputElement;
    await waitFor(() => expect(within(model).getByRole("option", { name: "Large" })).toBeTruthy());
    fireEvent.change(model, { target: { value: JSON.stringify(["ollama", "large-2"]) } });
    expect(temperature().disabled).toBe(false);

    fireEvent.change(screen.getByLabelText("Models from"), { target: { value: "anthropic" } });
    await waitFor(() => expect(within(model).getByRole("option", { name: "Fast" })).toBeTruthy());
    fireEvent.change(model, { target: { value: JSON.stringify(["anthropic", "fast-1"]) } });
    expect(temperature().disabled).toBe(true);
    expect(screen.getByText(/no temperature is sent to them/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Create agent" }));
    await waitFor(() => expect(onSave).toHaveBeenCalledTimes(1));
    const saved = onSave.mock.calls[0][0];
    expect(saved).toMatchObject({ followDefault: false, provider: "anthropic", model: "fast-1" });
    expect(saved.settings.temperature).toBeNull();
  });

  it("drops an empty starter prompt when it saves", async () => {
    const onSave = vi.fn(async (_data: AgentFormData) => undefined);
    open({ onSave });
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Planner" } });
    fireEvent.click(screen.getByRole("button", { name: "Add starter prompt" }));
    fireEvent.click(screen.getByRole("button", { name: "Add starter prompt" }));
    fireEvent.change(screen.getByLabelText("Starter prompt 1"), { target: { value: "Plan my week" } });
    expect((screen.getByLabelText("Starter prompt 2") as HTMLInputElement).value).toBe("");

    fireEvent.click(screen.getByRole("button", { name: "Create agent" }));
    await waitFor(() => expect(onSave).toHaveBeenCalledTimes(1));
    expect(onSave.mock.calls[0][0].settings.starter_prompts).toEqual(["Plan my week"]);
  });

  it("names what is missing instead of saving", async () => {
    const onSave = vi.fn(async () => undefined);
    open({ onSave });
    fireEvent.click(screen.getByRole("button", { name: "Create agent" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/Give the agent a name/);
    expect(onSave).not.toHaveBeenCalled();
    // Only admins may share an agent.
    expect(screen.queryByRole("switch", { name: "Share with everyone on this server" })).toBeNull();
  });

  it("opens an agent with its saved settings, and opens Advanced where the problem is", async () => {
    const onSave = vi.fn(async () => undefined);
    open({ editingAgent: katib, onSave });
    expect((screen.getByLabelText("Picture") as HTMLInputElement).value).toBe("✍️");
    expect((screen.getByLabelText("Starter prompt 1") as HTMLInputElement).value).toBe("Hello");
    advanced();
    expect((screen.getByLabelText("Who directs the work") as HTMLSelectElement).value).toBe("mizan");
    fireEvent.change(screen.getByLabelText("Max steps"), { target: { value: "2.5" } });
    advanced();
    expect(screen.queryByLabelText("Max steps")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/whole number/);
    expect((screen.getByLabelText("Max steps") as HTMLInputElement).value).toBe("2.5");
    expect(onSave).not.toHaveBeenCalled();
  });

  it("goes back to MIZAN's default model for an agent that had one of its own", async () => {
    const onSave = vi.fn(async (_data: AgentFormData) => undefined);
    open({ editingAgent: katib, onSave });
    advanced();
    fireEvent.change(screen.getByLabelText("Model"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(onSave).toHaveBeenCalledTimes(1));
    expect(onSave.mock.calls[0][0].followDefault).toBe(true);
  });
});
