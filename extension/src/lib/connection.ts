/**
 * The device connection to the person's MIZAN server (`/ws/devices`, docs/devices.md).
 * A browser cannot set a header on a WebSocket, so the credential goes as the
 * subprotocol `device.<credential>` beside `mizan.device`. Steps are carried out one at
 * a time; a ping every 20 s keeps an extension's service worker awake (Chrome 116+).
 */

import { Refusal } from "./protocol";

export const PROTOCOL = "mizan.device";
export const REVOKED = 4401;
const PING_MS = 20_000;
const FIRST_RETRY_MS = 1_000;
const LAST_RETRY_MS = 60_000;

export interface SocketLike {
  readyState: number;
  send(data: string): void;
  close(code?: number): void;
  onopen: ((event: unknown) => void) | null;
  onmessage: ((event: { data: unknown }) => void) | null;
  onclose: ((event: { code: number }) => void) | null;
  onerror: ((event: unknown) => void) | null;
}

export type ConnectionState = "online" | "offline" | "revoked";

export interface Handlers {
  /** Carry out one step; a `Refusal` is answered as its code and words. */
  step(raw: unknown): Promise<Record<string, unknown>>;
  hello(frame: Record<string, unknown>): void;
  /** The person removed this site in MIZAN: drop the browser's permission for it. */
  forget(host: string): void;
  /** Just connected: report the allowed sites. */
  open(): void;
  state(state: ConnectionState): void;
  /** After a connection that never opened: is the credential still good? */
  stillPaired(): Promise<boolean>;
}

export function socketUrl(server: string): string {
  const url = new URL("/ws/devices", server);
  url.protocol = url.protocol === "http:" ? "ws:" : "wss:";
  return url.href;
}

export class Connection {
  private socket: SocketLike | undefined;
  private retry = FIRST_RETRY_MS;
  private retryTimer: ReturnType<typeof setTimeout> | undefined;
  private pingTimer: ReturnType<typeof setInterval> | undefined;
  private queue: Promise<void> = Promise.resolve();
  private stopped = false;

  constructor(
    private readonly server: string,
    private readonly cred: string,
    private readonly make: (url: string, protocols: string[]) => SocketLike,
    private readonly handlers: Handlers,
  ) {}

  get online(): boolean {
    return this.socket?.readyState === 1;
  }

  start(): void {
    this.stopped = false;
    if (this.socket && this.socket.readyState <= 1) return;
    clearTimeout(this.retryTimer);
    let opened = false;
    const socket = this.make(socketUrl(this.server), [PROTOCOL, `device.${this.cred}`]);
    this.socket = socket;
    socket.onopen = () => {
      opened = true;
      this.retry = FIRST_RETRY_MS;
      clearInterval(this.pingTimer);
      this.pingTimer = setInterval(() => this.send({ type: "ping" }), PING_MS);
      this.handlers.state("online");
      this.handlers.open();
    };
    socket.onmessage = (event) => this.receive(event.data);
    socket.onerror = () => undefined; // onclose follows and decides
    socket.onclose = (event) => {
      clearInterval(this.pingTimer);
      if (this.socket === socket) this.socket = undefined;
      void this.closed(event.code, opened);
    };
  }

  stop(): void {
    this.stopped = true;
    clearTimeout(this.retryTimer);
    clearInterval(this.pingTimer);
    const socket = this.socket;
    this.socket = undefined;
    if (socket) {
      socket.onclose = null;
      socket.close(1000);
    }
  }

  send(frame: unknown): void {
    if (this.socket?.readyState === 1) this.socket.send(JSON.stringify(frame));
  }

  private async closed(code: number, opened: boolean): Promise<void> {
    if (this.stopped) return;
    let revoked = code === REVOKED;
    if (!revoked && !opened) {
      // A refused handshake reads as 1006 in a browser: ask the server plainly.
      revoked = !(await this.handlers.stillPaired().catch(() => true));
    }
    if (revoked) {
      this.stopped = true;
      this.handlers.state("revoked");
      return;
    }
    this.handlers.state("offline");
    this.retryTimer = setTimeout(() => this.start(), this.retry);
    this.retry = Math.min(this.retry * 2, LAST_RETRY_MS);
  }

  private receive(data: unknown): void {
    let frame: unknown;
    try {
      frame = JSON.parse(String(data));
    } catch {
      return;
    }
    if (!frame || typeof frame !== "object") return;
    const found = frame as Record<string, unknown>;
    if (typeof found.id === "string" && found.id && "step" in found) {
      const id = found.id;
      this.queue = this.queue.then(() => this.answer(id, found.step));
      return;
    }
    if (found.type === "hello") this.handlers.hello(found);
    else if (found.type === "forget_site" && typeof found.host === "string") {
      this.handlers.forget(found.host);
    }
  }

  private async answer(id: string, step: unknown): Promise<void> {
    try {
      const result = await this.handlers.step(step);
      this.send({ id, ok: true, result });
    } catch (error) {
      const words =
        error instanceof Refusal ? error.wire : "failed: The step could not be done in this browser.";
      this.send({ id, ok: false, error: words });
    }
  }
}
