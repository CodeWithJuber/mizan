import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Connection, type Handlers, type SocketLike } from "../src/lib/connection";
import { Refusal } from "../src/lib/protocol";

class FakeSocket implements SocketLike {
  readyState = 0;
  sent: unknown[] = [];
  closed: number | undefined;
  onopen: ((event: unknown) => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;
  onerror: ((event: unknown) => void) | null = null;

  constructor(
    readonly url: string,
    readonly protocols: string[],
  ) {}

  send(data: string): void {
    this.sent.push(JSON.parse(data));
  }
  close(code?: number): void {
    this.closed = code;
  }
  open(): void {
    this.readyState = 1;
    this.onopen?.({});
  }
  receive(frame: unknown): void {
    this.onmessage?.({ data: JSON.stringify(frame) });
  }
  drop(code: number): void {
    this.readyState = 3;
    this.onclose?.({ code });
  }
}

describe("Connection", () => {
  let sockets: FakeSocket[];
  let handlers: Handlers & { states: string[]; forgot: string[]; opened: number };
  let conn: Connection;
  const cred = ["mzd", "f00", "abc_DEF-123"].join(".");

  beforeEach(() => {
    vi.useFakeTimers();
    sockets = [];
    handlers = {
      states: [],
      forgot: [],
      opened: 0,
      step: async (raw) => {
        const step = raw as { action: string };
        if (step.action === "click") throw new Refusal("stopped", "The person pressed Stop.");
        if (step.action === "boom") throw new Error("internal detail");
        return { url: "https://shop.example.org/", title: "Shop" };
      },
      hello: () => undefined,
      forget: (host) => handlers.forgot.push(host),
      open: () => {
        handlers.opened++;
      },
      state: (state) => handlers.states.push(state),
      stillPaired: async () => true,
    };
    conn = new Connection("https://mizan.example.com", cred, (url, protocols) => {
      const socket = new FakeSocket(url, protocols);
      sockets.push(socket);
      return socket;
    }, handlers);
  });
  afterEach(() => {
    conn.stop();
    vi.useRealTimers();
  });

  it("connects to the server's device socket, offering its credential as a subprotocol", () => {
    conn.start();
    expect(sockets[0]?.url).toBe("wss://mizan.example.com/ws/devices");
    expect(sockets[0]?.protocols).toEqual(["mizan.device", `device.${cred}`]);
    sockets[0]?.open();
    expect(handlers.states).toEqual(["online"]);
    expect(handlers.opened).toBe(1);
  });

  it("uses ws:// only for a server on this computer", () => {
    const local = new Connection("http://127.0.0.1:8000", cred, (url, protocols) => {
      const socket = new FakeSocket(url, protocols);
      sockets.push(socket);
      return socket;
    }, handlers);
    local.start();
    expect(sockets[0]?.url).toBe("ws://127.0.0.1:8000/ws/devices");
    local.stop();
  });

  it("answers each step with its id, a refusal as code and words, never internals", async () => {
    conn.start();
    sockets[0]?.open();
    sockets[0]?.receive({ id: "a1", step: { action: "read" } });
    sockets[0]?.receive({ id: "a2", step: { action: "click" } });
    sockets[0]?.receive({ id: "a3", step: { action: "boom" } });
    await vi.advanceTimersByTimeAsync(0);
    expect(sockets[0]?.sent).toEqual([
      { id: "a1", ok: true, result: { url: "https://shop.example.org/", title: "Shop" } },
      { id: "a2", ok: false, error: "stopped: The person pressed Stop." },
      { id: "a3", ok: false, error: "failed: The step could not be done in this browser." },
    ]);
  });

  it("carries out steps one at a time, in the order they came", async () => {
    const order: string[] = [];
    handlers.step = async (raw) => {
      const step = raw as { action: string; ms: number };
      order.push(`start ${step.action}`);
      await new Promise((resolve) => setTimeout(resolve, step.ms));
      order.push(`end ${step.action}`);
      return {};
    };
    conn.start();
    sockets[0]?.open();
    sockets[0]?.receive({ id: "1", step: { action: "slow", ms: 50 } });
    sockets[0]?.receive({ id: "2", step: { action: "fast", ms: 1 } });
    await vi.advanceTimersByTimeAsync(100);
    expect(order).toEqual(["start slow", "end slow", "start fast", "end fast"]);
  });

  it("forgets a site the person removed in MIZAN, and ignores frames it does not know", () => {
    conn.start();
    sockets[0]?.open();
    sockets[0]?.receive({ type: "forget_site", host: "shop.example.org" });
    sockets[0]?.receive({ type: "pong" });
    sockets[0]?.receive({ id: null, ok: true });
    sockets[0]?.onmessage?.({ data: "not json" });
    expect(handlers.forgot).toEqual(["shop.example.org"]);
  });

  it("pings every 20 seconds so the browser keeps the connection", async () => {
    conn.start();
    sockets[0]?.open();
    await vi.advanceTimersByTimeAsync(40_500);
    expect(sockets[0]?.sent).toEqual([{ type: "ping" }, { type: "ping" }]);
  });

  it("reconnects after a drop, waiting longer each time", async () => {
    conn.start();
    sockets[0]?.open();
    sockets[0]?.drop(1006);
    expect(handlers.states).toEqual(["online", "offline"]);
    await vi.advanceTimersByTimeAsync(999);
    expect(sockets).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(2);
    expect(sockets).toHaveLength(2);
    sockets[1]?.drop(1006);
    await vi.advanceTimersByTimeAsync(1_500);
    expect(sockets).toHaveLength(2);
    await vi.advanceTimersByTimeAsync(600);
    expect(sockets).toHaveLength(3);
  });

  it("stops for good when MIZAN revoked this browser", async () => {
    conn.start();
    sockets[0]?.open();
    sockets[0]?.drop(4401);
    await vi.advanceTimersByTimeAsync(120_000);
    expect(sockets).toHaveLength(1);
    expect(handlers.states).toEqual(["online", "revoked"]);
  });

  it("asks the server whether it is still paired when the socket will not open", async () => {
    handlers.stillPaired = async () => false;
    conn.start();
    sockets[0]?.drop(1006);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(sockets).toHaveLength(1);
    expect(handlers.states).toEqual(["revoked"]);
  });
});
