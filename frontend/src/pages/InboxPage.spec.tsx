import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { Account, Draft, Message } from "../features/inbox/logic";

const confirms: { title: string; description?: string; confirmLabel?: string }[] = [];
let confirmAnswer = true;
vi.mock("@/components/ui/confirm", () => ({
  confirmDialog: vi.fn(async (options: { title: string; description?: string; confirmLabel?: string }) => {
    confirms.push(options);
    return confirmAnswer;
  }),
}));
vi.mock("../components/Toast", () => ({ addToast: vi.fn() }));

type Reply = { status?: number; body: unknown };
const calls: { url: string; method: string; body: unknown }[] = [];
let routes: Record<string, Reply | ((body: unknown) => Reply)> = {};

vi.mock("../utils/authFetch", () => ({
  authFetch: vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const path = url.replace(/^.*?\/inbox/, "/inbox").replace(/\?.*$/, "");
    const body = init?.body ? JSON.parse(String(init.body)) : null;
    calls.push({ url, method, body });
    const route = routes[`${method} ${path}`];
    const reply = typeof route === "function" ? route(body) : route ?? { status: 404, body: { detail: { code: "not_found", message: "Not found" } } };
    return new Response(JSON.stringify(reply.body), { status: reply.status ?? 200 });
  }),
}));

import InboxPage from "./InboxPage";
import { MemoryRouter } from "react-router-dom";

const account: Account = {
  id: "a".repeat(32), address: "amina@example.com", username: "amina@example.com", imap_host: "imap.example.com",
  imap_port: 993, smtp_host: "smtp.example.com", smtp_port: 465, created: 1, last_poll: null, failures: 0, last_error: null,
};
const message: Message = {
  id: "m".repeat(32), account: account.id, uid: 7, message_id: "<m1@example.net>", sender: "Bilal", sender_address: "bilal@example.net",
  reply_to: "", to: "amina@example.com", subject: "Meeting on Thursday", date: "2026-12-07T10:00:00+00:00", snippet: "Can we meet?",
  size: 400, automatic: false, listed: false, skipped: null, triage: "reply", triage_p: 0.42, unsure: true, labelled_by: "mizan",
  summary: null, seen: false,
};
const draft: Draft = {
  id: "d".repeat(32), account: account.id, message: message.id, to: "bilal@example.net", subject: "Re: Meeting on Thursday",
  body: "Thursday works for me.", status: "draft", error: null, created: 1, updated: 1, sent: null,
};

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<MemoryRouter><QueryClientProvider client={client}><InboxPage /></QueryClientProvider></MemoryRouter>);
}

function withMail(drafts: Draft[] = [], messages: Message[] = [message]) {
  routes = {
    "GET /inbox/accounts": { body: { accounts: [account] } },
    "GET /inbox/settings": { body: { poll: false } },
    "GET /inbox/messages": { body: { messages, total: messages.length } },
    "GET /inbox/drafts": { body: { drafts, total: drafts.length } },
  };
}

describe("InboxPage", () => {
  beforeEach(() => {
    confirmAnswer = true;
  });
  afterEach(() => {
    cleanup();
    calls.length = 0;
    confirms.length = 0;
    routes = {};
  });

  it("starts with the account form and the app-password hint when there is no account", async () => {
    routes = { "GET /inbox/accounts": { body: { accounts: [] } }, "GET /inbox/settings": { body: { poll: false } } };
    show();
    await screen.findByRole("form", { name: "Add a mail account" });
    expect(screen.getByText(/This form signs in with an app password/)).toBeTruthy();
    // #131: the connector it mentions is one click away, not only named.
    expect(screen.getByRole("link", { name: "Settings → Connectors" }).getAttribute("href")).toBe("/settings/connectors?add=1");
    const address = screen.getByLabelText("Email address");
    fireEvent.change(address, { target: { value: "amina@gmail.com" } });
    fireEvent.blur(address);
    expect((screen.getByLabelText("IMAP server") as HTMLInputElement).value).toBe("imap.gmail.com");
    expect((screen.getByLabelText("SMTP server") as HTMLInputElement).value).toBe("smtp.gmail.com");
    expect(screen.getByText(/Gmail connector instead/)).toBeTruthy();
    expect(screen.queryByText(/Messages/)).toBeNull();
  });

  it("names the field the server refused and keeps the password out of the page", async () => {
    routes = {
      "GET /inbox/accounts": { body: { accounts: [] } },
      "GET /inbox/settings": { body: { poll: false } },
      "POST /inbox/accounts": { status: 422, body: { detail: { code: "auth_failed", message: "The server refused the user name or password" } } },
    };
    show();
    await screen.findByRole("form", { name: "Add a mail account" });
    fireEvent.change(screen.getByLabelText("Email address"), { target: { value: "amina@example.com" } });
    fireEvent.change(screen.getByLabelText("IMAP server"), { target: { value: "imap.example.com" } });
    fireEvent.change(screen.getByLabelText("SMTP server"), { target: { value: "smtp.example.com" } });
    const word = screen.getByLabelText("App password");
    expect(word.getAttribute("type")).toBe("password");
    fireEvent.change(word, { target: { value: ["typed", "at", "run", "time"].join("-") } });
    fireEvent.click(screen.getByRole("button", { name: "Add account" }));
    expect((await screen.findByRole("alert")).textContent).toBe("The server refused the user name or password");
    expect(word.getAttribute("aria-invalid")).toBe("true");
    const sent = calls.find((call) => call.method === "POST");
    expect(sent?.body).toMatchObject({ imap_port: 993, smtp_port: 465, address: "amina@example.com" });
  });

  it("lists mail with its label in words, and filters by label", async () => {
    withMail();
    show();
    const list = await screen.findByRole("region", { name: /Messages/ });
    await within(list).findByText("Meeting on Thursday");
    expect(within(list).getByText("Reply (unsure)")).toBeTruthy();
    fireEvent.click(within(list).getByRole("button", { name: "Read later" }));
    await waitFor(() => expect(calls.some((call) => call.url.includes("triage=read_later"))).toBe(true));
    expect(within(list).getByRole("button", { name: "Read later" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("shows a message's text as plain text, never as HTML", async () => {
    withMail();
    routes["GET /inbox/messages/" + message.id + "/body"] = {
      body: { text: '<img src=x onerror="alert(1)"><b>Hello</b>', message: { ...message, seen: true } },
    };
    show();
    fireEvent.click(await screen.findByText("Meeting on Thursday"));
    fireEvent.click(await screen.findByRole("button", { name: "Open the message" }));
    const text = await screen.findByText('<img src=x onerror="alert(1)"><b>Hello</b>');
    expect(text.tagName).toBe("PRE");
    expect(document.querySelector("img")).toBeNull();
    expect(document.querySelector("b")).toBeNull();
  });

  it("sends only after a confirm that names the recipient, and not when it is cancelled", async () => {
    withMail([draft]);
    routes[`POST /inbox/drafts/${draft.id}/send`] = (body) => ({ body: { draft: { ...draft, status: "sent", sent: 2 }, seen: body } });
    show();
    fireEvent.click(await screen.findByText("Meeting on Thursday"));
    const send = await screen.findByRole("button", { name: "Send" });

    confirmAnswer = false;
    fireEvent.click(send);
    await waitFor(() => expect(confirms).toHaveLength(1));
    expect(confirms[0]?.description).toContain("bilal@example.net");
    expect(confirms[0]?.description).toContain("amina@example.com");
    expect(confirms[0]?.confirmLabel).toBe("Send to bilal@example.net");
    expect(confirms[0]?.description).not.toContain("Replies go to");
    expect(calls.some((call) => call.url.endsWith("/send"))).toBe(false);

    confirmAnswer = true;
    fireEvent.click(send);
    await screen.findByText("Sent");
    const sent = calls.filter((call) => call.url.endsWith("/send"));
    expect(sent).toHaveLength(1);
    expect(sent[0]?.body).toEqual({ confirm_to: "bilal@example.net", again: false });
    expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
  });

  it("says so before sending when the reply goes to the mail's Reply-To, not its sender", async () => {
    const elsewhere = { ...message, reply_to: "billing@pay.example.org" };
    withMail([{ ...draft, to: "billing@pay.example.org" }], [elsewhere]);
    confirmAnswer = false;
    show();
    fireEvent.click(await screen.findByText("Meeting on Thursday"));
    fireEvent.click(await screen.findByRole("button", { name: "Send" }));
    await waitFor(() => expect(confirms).toHaveLength(1));
    expect(confirms[0]?.description).toContain(
      "Replies go to billing@pay.example.org, not the sender bilal@example.net.",
    );
    expect(confirms[0]?.confirmLabel).toBe("Send to billing@pay.example.org");
  });

  it("saves an edited draft before it is sent", async () => {
    withMail([draft]);
    routes[`PATCH /inbox/drafts/${draft.id}`] = (body) => ({ body: { ...draft, ...(body as object), updated: 2 } });
    routes[`POST /inbox/drafts/${draft.id}/send`] = { body: { draft: { ...draft, body: "Friday instead.", status: "sent" } } };
    show();
    fireEvent.click(await screen.findByText("Meeting on Thursday"));
    fireEvent.change(await screen.findByLabelText("Reply text"), { target: { value: "Friday instead." } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(calls.some((call) => call.url.endsWith("/send"))).toBe(true));
    const order = calls.filter((call) => call.method !== "GET").map((call) => call.method);
    expect(order).toEqual(["PATCH", "POST"]);
    expect(calls.find((call) => call.method === "PATCH")?.body).toMatchObject({ body: "Friday instead." });
  });

  it("asks before removing an account and says what is erased", async () => {
    withMail();
    routes[`DELETE /inbox/accounts/${account.id}`] = { body: { removed: {} } };
    show();
    fireEvent.click(await screen.findByRole("button", { name: `Remove ${account.address}` }));
    await waitFor(() => expect(calls.some((call) => call.method === "DELETE")).toBe(true));
    expect(confirms[0]?.description).toMatch(/every message, summary, draft, label and reminder/);
  });

  it("says why the Inbox could not load and offers to try again", async () => {
    routes = { "GET /inbox/accounts": { status: 503, body: { detail: { code: "store_unavailable", message: "The Inbox store cannot be opened now" } } } };
    show();
    expect((await screen.findByRole("alert")).textContent).toContain("The Inbox store cannot be opened now");
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});
