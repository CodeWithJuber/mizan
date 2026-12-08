import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { useState } from "react";

const listed = {
  data: undefined as { workspaces: { id: string; name: string; reserved?: boolean }[] } | undefined,
  isLoading: false,
  error: null as Error | null,
};

vi.mock("./projects", () => ({ useProjects: () => listed }));

const posted: { path: string; body?: Record<string, unknown> }[] = [];
vi.mock("../../components/Toast", () => ({ addToast: vi.fn() }));

import { JobProjectFields, NO_JOB_PROJECT, jobProjectBody, jobProjectChange, type JobProject } from "./JobProject";
import { QueueTaskForm } from "../../components/QueueTaskForm";
import { JobProjectDialog } from "../automation/JobProjectDialog";
import type { ApiClient } from "../../types";

const A = "a".repeat(32);
const B = "b".repeat(32);

function Fields() {
  const [value, setValue] = useState<JobProject>(NO_JOB_PROJECT);
  return (
    <MemoryRouter>
      <JobProjectFields idPrefix="t" value={value} onChange={setValue} />
      <output data-testid="value">{JSON.stringify(jobProjectBody(value))}</output>
    </MemoryRouter>
  );
}

describe("jobProjectBody", () => {
  it("sends nothing without a project and a copy only of a chosen one", () => {
    expect(jobProjectBody(NO_JOB_PROJECT)).toEqual({});
    expect(jobProjectBody({ workspace_id: "", fresh_copy: true })).toEqual({});
    expect(jobProjectBody({ workspace_id: A, fresh_copy: true })).toEqual({ workspace_id: A, fresh_copy: true });
    expect(jobProjectBody({ workspace_id: A, fresh_copy: false })).toEqual({ workspace_id: A, fresh_copy: false });
  });
});

describe("jobProjectChange", () => {
  it("takes the project off with null, and keeps a copy only with a project", () => {
    expect(jobProjectChange(NO_JOB_PROJECT)).toEqual({ workspace_id: null, fresh_copy: false });
    expect(jobProjectChange({ workspace_id: "", fresh_copy: true })).toEqual({ workspace_id: null, fresh_copy: false });
    expect(jobProjectChange({ workspace_id: A, fresh_copy: true })).toEqual({ workspace_id: A, fresh_copy: true });
    expect(jobProjectChange({ workspace_id: A, fresh_copy: false })).toEqual({ workspace_id: A, fresh_copy: false });
  });
});

describe("JobProjectFields", () => {
  afterEach(() => {
    cleanup();
    listed.data = undefined;
    listed.isLoading = false;
    listed.error = null;
    posted.length = 0;
  });

  it("lists the person's own projects, not reserved ones, and offers a copy once one is chosen", () => {
    listed.data = { workspaces: [{ id: A, name: "Parser" }, { id: B, name: "Scratch", reserved: true }] };
    render(<Fields />);
    const select = screen.getByLabelText(/Project/) as HTMLSelectElement;
    expect([...select.options].map((option) => option.text)).toEqual(["No project", "Parser"]);
    expect(screen.queryByRole("switch", { name: "Run on a fresh copy" })).toBeNull();
    fireEvent.change(select, { target: { value: A } });
    const copy = screen.getByRole("switch", { name: "Run on a fresh copy" });
    fireEvent.click(copy);
    expect(JSON.parse(screen.getByTestId("value").textContent || "{}")).toEqual({ workspace_id: A, fresh_copy: true });
    // Choosing no project drops the copy too.
    fireEvent.change(select, { target: { value: "" } });
    expect(screen.getByTestId("value").textContent).toBe("{}");
  });

  it("says what to do when there are no projects or they could not be loaded", () => {
    listed.data = { workspaces: [] };
    render(<Fields />);
    expect(screen.getByRole("link", { name: "Create one on the Code page" }).getAttribute("href")).toBe("/code");
    cleanup();
    listed.data = undefined;
    listed.error = new Error("down");
    render(<Fields />);
    expect(screen.getByText(/could not be loaded, so this runs without one/)).toBeTruthy();
  });

  it("queues a task on a fresh copy of the chosen project", async () => {
    listed.data = { workspaces: [{ id: A, name: "Parser" }] };
    const api = {
      post: vi.fn(async (path: string, body?: Record<string, unknown>) => {
        posted.push({ path, body });
        return { task_id: "t1", status: "queued" };
      }),
    } as unknown as ApiClient;
    const onQueued = vi.fn();
    render(
      <MemoryRouter>
        <QueueTaskForm api={api} onQueued={onQueued} />
      </MemoryRouter>,
    );
    const queue = screen.getByRole("button", { name: "Queue task" });
    expect(queue.hasAttribute("disabled")).toBe(true);
    fireEvent.change(screen.getByLabelText("Task"), { target: { value: "Fix the lint" } });
    fireEvent.change(screen.getByLabelText(/Project/), { target: { value: A } });
    fireEvent.click(screen.getByRole("switch", { name: "Run on a fresh copy" }));
    fireEvent.click(queue);
    await waitFor(() => expect(onQueued).toHaveBeenCalled());
    expect(posted).toEqual([
      { path: "/queue/tasks", body: { task: "Fix the lint", priority: "tahsiniyyah", workspace_id: A, fresh_copy: true } },
    ]);
  });
});

describe("JobProjectDialog", () => {
  afterEach(() => {
    cleanup();
    listed.data = undefined;
  });

  const job = { id: "job1", name: "Nightly lint", workspace_id: "gone", fresh_copy: true };

  it("shows a deleted project as such, takes it off and saves null", async () => {
    listed.data = { workspaces: [{ id: A, name: "Parser" }] };
    const patch = vi.fn(async () => ({}));
    const onSaved = vi.fn();
    const onClose = vi.fn();
    render(
      <MemoryRouter>
        <JobProjectDialog api={{ patch } as unknown as ApiClient} job={job} onClose={onClose} onSaved={onSaved} />
      </MemoryRouter>,
    );
    const select = screen.getByLabelText(/Project/) as HTMLSelectElement;
    expect(select.value).toBe("gone");
    expect(select.selectedOptions[0]?.text).toBe("A project that is no longer listed");
    const save = screen.getByRole("button", { name: "Save project" });
    expect(save.hasAttribute("disabled")).toBe(true); // nothing changed yet
    fireEvent.change(select, { target: { value: "" } });
    fireEvent.click(save);
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(patch).toHaveBeenCalledWith("/automation/jobs/job1", { workspace_id: null, fresh_copy: false });
    expect(onClose).toHaveBeenCalled();
  });

  it("keeps the dialog open with the server's words when the change is refused", async () => {
    listed.data = { workspaces: [{ id: A, name: "Parser" }] };
    const patch = vi.fn(async () => {
      throw new Error("Project limit reached");
    });
    const onSaved = vi.fn();
    const onClose = vi.fn();
    render(
      <MemoryRouter>
        <JobProjectDialog api={{ patch } as unknown as ApiClient} job={job} onClose={onClose} onSaved={onSaved} />
      </MemoryRouter>,
    );
    fireEvent.change(screen.getByLabelText(/Project/), { target: { value: A } });
    fireEvent.click(screen.getByRole("button", { name: "Save project" }));
    expect(await screen.findByText(/Not saved: Project limit reached\. The job keeps its project/)).toBeTruthy();
    expect(patch).toHaveBeenCalledWith("/automation/jobs/job1", { workspace_id: A, fresh_copy: true });
    expect(onSaved).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });
});
