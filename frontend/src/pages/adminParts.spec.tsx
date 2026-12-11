import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ApiClient } from "../types";

let admin = false;
vi.mock("../app/auth", () => ({ useIsAdmin: () => admin }));
vi.mock("../components/Toast", () => ({ useToast: () => ({ addToast: vi.fn() }), addToast: vi.fn() }));
vi.mock("../components/NotificationsCard", () => ({ NotificationsCard: () => <p>your notifications</p> }));
vi.mock("../components/TelegramLink", () => ({ TelegramLink: () => <p>link Telegram</p> }));
vi.mock("../components/SlackLink", () => ({ SlackLink: () => <p>link Slack</p> }));
vi.mock("../components/EmailLink", () => ({ EmailLink: () => <p>link email</p> }));
vi.mock("../components/WhatsAppLink", () => ({ WhatsAppLink: () => <p>link WhatsApp</p> }));
vi.mock("../components/TadbirLearning", () => ({ default: () => <p>what MIZAN learned</p> }));

import ChannelsPage from "./ChannelsPage";
import MajlisPage from "./MajlisPage";

afterEach(() => {
  cleanup();
  admin = false;
});

function client() {
  const asked: string[] = [];
  const reject = async (path: string) => {
    asked.push(path);
    throw new Error("403");
  };
  const api = {
    get: reject,
    post: reject,
    put: reject,
    delete: reject,
  } as unknown as ApiClient;
  return { api, asked };
}

const open = (page: React.ReactElement) => render(<MemoryRouter>{page}</MemoryRouter>);

describe("channels: the bot cards are for administrators, the links are for everyone", () => {
  it("shows a person who is not an administrator their own links and the plain state, and asks for nothing the server refuses", () => {
    const { api, asked } = client();
    open(<ChannelsPage api={api} />);
    expect(screen.getByText("link Telegram")).toBeTruthy();
    expect(screen.getByText("your notifications")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Only an administrator can open this" })).toBeTruthy();
    expect(screen.queryByText(/Messaging is offline/)).toBeNull();
    expect(screen.queryByText(/Gateway offline/)).toBeNull();
    expect(asked).toEqual([]);
  });

  it("asks for the gateway and shows the bot cards to an administrator", async () => {
    admin = true;
    const { api, asked } = client();
    open(<ChannelsPage api={api} />);
    await screen.findByText(/^Gateway offline/);
    expect(asked).toContain("/gateway/channels");
    expect(screen.queryByRole("heading", { name: "Only an administrator can open this" })).toBeNull();
  });
});

describe("Majlis: the agent tabs are for administrators, what MIZAN learned is for everyone", () => {
  it("shows a person who is not an administrator only what they can use, with the plain state", () => {
    const { api, asked } = client();
    open(<MajlisPage api={api} />);
    expect(screen.getByRole("tab", { name: "Learning" })).toBeTruthy();
    expect(screen.queryByRole("tab", { name: "Halaqahs" })).toBeNull();
    expect(screen.getByText("what MIZAN learned")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Only an administrator can open this" })).toBeTruthy();
    expect(asked).toEqual([]);
  });

  it("keeps every tab for an administrator", async () => {
    admin = true;
    const { api } = client();
    open(<MajlisPage api={api} />);
    expect(screen.getByRole("tab", { name: "Halaqahs" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Leaderboard" })).toBeTruthy();
  });
});
