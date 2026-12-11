import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

let answer: { status: number; body: unknown };

vi.mock("../../utils/authFetch", () => ({
  authFetch: vi.fn(async () => new Response(JSON.stringify(answer.body), { status: answer.status, headers: { "Content-Type": "application/json" } })),
}));

import { useAuth } from "../../app/auth";
import { ModelPicker } from "./ModelPicker";

const models = {
  default: "claude-opus-5-5", total: 2,
  models: [
    { id: "claude-opus-5-5", name: "Claude Opus 5.5", provider: "anthropic", provider_name: "Anthropic", input_per_million: 5, output_per_million: 25, context: 200000, vision: true, default: true },
    { id: "llama3.3", name: "Llama 3.3", provider: "ollama", provider_name: "Ollama", input_per_million: null, output_per_million: null, context: 0, vision: false, default: false },
  ],
};

function renderPicker(value = "", onChange = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ModelPicker value={value} onChange={onChange} /></QueryClientProvider>);
  return onChange;
}

describe("the model picker", () => {
  beforeEach(() => {
    useAuth.setState({ token: "t" });
    answer = { status: 200, body: models };
  });
  afterEach(() => cleanup());

  it("lists each model by name, provider and price, the current one chosen", async () => {
    renderPicker("llama3.3");
    const llama = await screen.findByRole("radio", { name: /Llama 3\.3/ });
    expect(llama.getAttribute("aria-checked")).toBe("true");
    expect(screen.getByRole("radio", { name: /Claude Opus 5\.5/ }).getAttribute("aria-checked")).toBe("false");
    expect(screen.getByText("Anthropic · $5 in · $25 out per million tokens")).toBeTruthy();
    expect(screen.getByText("Ollama · Price unknown")).toBeTruthy();
  });

  it("picks a model, or the agent's own with nothing chosen", async () => {
    const onChange = renderPicker("llama3.3");
    fireEvent.click(await screen.findByRole("radio", { name: /Claude Opus 5\.5/ }));
    expect(onChange).toHaveBeenLastCalledWith("claude-opus-5-5");
    fireEvent.click(screen.getByRole("radio", { name: /Agent's own model/ }));
    expect(onChange).toHaveBeenLastCalledWith("");
  });

  it("names the model a message runs with when none is chosen", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><ModelPicker value="" onChange={vi.fn()} ownModel="llama3.3" /></QueryClientProvider>);
    const own = await screen.findByRole("radio", { name: "Default (llama3.3)" });
    expect(own.getAttribute("aria-checked")).toBe("true");
  });

  it("searches by name, id or provider", async () => {
    renderPicker();
    await screen.findByRole("radio", { name: /Llama/ });
    fireEvent.change(screen.getByLabelText("Search models"), { target: { value: "anthropic" } });
    expect(screen.queryByRole("radio", { name: /Llama/ })).toBeNull();
    fireEvent.change(screen.getByLabelText("Search models"), { target: { value: "gpt" } });
    expect(screen.getByText("No model matches “gpt”.")).toBeTruthy();
  });

  it("says plainly when no provider is configured", async () => {
    answer = { status: 200, body: { default: "", total: 0, models: [] } };
    renderPicker();
    expect(await screen.findByText(/No model provider is set up on this server/)).toBeTruthy();
  });

  it("shows why the list could not load, with a way to try again", async () => {
    answer = { status: 500, body: { detail: "boom" } };
    renderPicker();
    expect(await screen.findByText(/Could not load the models/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});
