/**
 * A stand-in for the parts of a MIZAN server the extension talks to: the claim of a
 * pairing code, `GET`/`DELETE /api/devices/self`, `POST /api/skills/recordings` (PR O's
 * contract) and the `/ws/devices` socket (a minimal RFC 6455 server, text frames only),
 * which sends steps the way backend/devices/browser.py shapes them. Started by the test.
 */

import { createHash, randomBytes } from "node:crypto";
import { createServer } from "node:http";

const CODE = "K7QX-2M4P";
const GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11";
const PARAMETER = /^[a-z][a-z0-9_]{0,39}$/;
const KEYS = new Set(["Enter", "Tab", "Escape", "ArrowDown", "ArrowUp", "Space", "Backspace"]);

/** PR O's checks of a recording, so the extension's body is held to the real contract. */
export function checkRecording(body) {
  const fields = new Set(Object.keys(body));
  for (const field of fields) if (!["device_id", "name", "steps"].includes(field)) return `extra ${field}`;
  if (!/^[A-Za-z0-9._:-]{1,128}$/.test(body.device_id ?? "")) return "device_id";
  if (body.name !== undefined && (typeof body.name !== "string" || body.name.length > 80)) return "name";
  const steps = body.steps;
  if (!Array.isArray(steps) || steps.length < 1 || steps.length > 40) return "steps";
  if (steps[0].do !== "goto") return "first step";
  for (const step of steps) {
    const keys = Object.keys(step).sort().join(",");
    if (step.do === "goto") {
      if (keys !== "do,url" || !step.url.startsWith("https://") || step.url.length > 1990) return "goto";
    } else if (step.do === "click") {
      if (keys !== "do,label,selector") return "click";
    } else if (step.do === "fill") {
      if (keys !== "do,label,parameter,selector" || !PARAMETER.test(step.parameter)) return "fill";
    } else if (step.do === "press") {
      if (keys !== "do,key" || !KEYS.has(step.key)) return "press";
    } else return "do";
    if ("selector" in step && (step.selector.length < 1 || step.selector.length > 300)) return "selector";
    if ("label" in step && (step.label.length < 1 || step.label.length > 200)) return "label";
  }
  return "";
}

function frame(text) {
  const data = Buffer.from(text);
  let head;
  if (data.length < 126) {
    head = Buffer.from([0x81, data.length]);
  } else if (data.length < 65536) {
    head = Buffer.from([0x81, 126, 0, 0]);
    head.writeUInt16BE(data.length, 2);
  } else {
    head = Buffer.alloc(10);
    head[0] = 0x81;
    head[1] = 127;
    head.writeBigUInt64BE(BigInt(data.length), 2);
  }
  return Buffer.concat([head, data]);
}

/** Read whole client frames (masked) from what arrived so far. */
function frames(buffer) {
  const out = [];
  let at = 0;
  while (buffer.length - at >= 2) {
    const opcode = buffer[at] & 15;
    let length = buffer[at + 1] & 127;
    let head = 2;
    if (length === 126) {
      if (buffer.length - at < 4) break;
      length = buffer.readUInt16BE(at + 2);
      head = 4;
    } else if (length === 127) {
      if (buffer.length - at < 10) break;
      length = Number(buffer.readBigUInt64BE(at + 2));
      head = 10;
    }
    if (buffer.length - at < head + 4 + length) break;
    const mask = buffer.subarray(at + head, at + head + 4);
    const data = Buffer.from(buffer.subarray(at + head + 4, at + head + 4 + length));
    for (let i = 0; i < data.length; i++) data[i] ^= mask[i % 4];
    out.push({ opcode, data });
    at += head + 4 + length;
  }
  return { out, rest: buffer.subarray(at) };
}

export function startMock(port) {
  const cred = `mzd.e2e.${randomBytes(24).toString("base64url")}`;
  const seen = { claims: [], recordings: [], unpaired: 0, sites: [], protocols: [] };
  let socket;
  let next = 1;
  const waiting = new Map();
  const listeners = new Set();
  const authorized = (req) => req.headers.authorization === `Bearer ${cred}`;

  const server = createServer((req, res) => {
    let raw = "";
    req.on("data", (chunk) => (raw += chunk));
    req.on("end", () => {
      const json = (status, body) => {
        res.writeHead(status, { "content-type": "application/json" });
        res.end(JSON.stringify(body));
      };
      if (req.method === "POST" && req.url === "/api/devices/claim") {
        const body = JSON.parse(raw || "{}");
        seen.claims.push(body);
        if (body.code !== CODE) return json(400, { detail: "x", error: { code: "code_invalid", status: 400, message: "x" } });
        return json(200, {
          device_id: "dev_e2e",
          token: cred,
          device: { id: "dev_e2e", kind: "browser", name: body.name, platform: body.platform, created: "2026-12-11T00:00:00Z" },
          account: "amina",
        });
      }
      if (req.url === "/api/devices/self") {
        if (!authorized(req)) return json(401, { detail: "no" });
        if (req.method === "DELETE") {
          seen.unpaired += 1;
          res.writeHead(204).end();
          socket?.end();
          return;
        }
        return json(200, { id: "dev_e2e" });
      }
      if (req.method === "POST" && req.url === "/api/skills/recordings") {
        if (!authorized(req)) return json(401, { detail: "no" });
        const body = JSON.parse(raw || "{}");
        seen.recordings.push(body);
        const wrong = checkRecording(body);
        if (wrong) return json(422, { detail: wrong, error: { code: "invalid", status: 422, message: wrong } });
        return json(200, { id: "draft_e2e" });
      }
      if (req.method === "GET" && req.url?.startsWith("/settings/skills")) {
        res.writeHead(200, { "content-type": "text/html" });
        res.end("<title>Draft skill</title><p>Your draft</p>");
        return;
      }
      json(404, { detail: "not here" });
    });
  });

  server.on("upgrade", (req, sock) => {
    const offered = String(req.headers["sec-websocket-protocol"] ?? "")
      .split(",")
      .map((p) => p.trim());
    seen.protocols.push(offered.map((p) => (p.startsWith("device.") ? "device.<cred>" : p)));
    if (req.url !== "/ws/devices" || !offered.includes("mizan.device") || !offered.includes(`device.${cred}`)) {
      sock.end("HTTP/1.1 403 Forbidden\r\n\r\n");
      return;
    }
    const accept = createHash("sha1").update(`${req.headers["sec-websocket-key"]}${GUID}`).digest("base64");
    sock.write(
      "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n" +
        `Sec-WebSocket-Accept: ${accept}\r\nSec-WebSocket-Protocol: mizan.device\r\n\r\n`,
    );
    socket = sock;
    sock.write(frame(JSON.stringify({ type: "hello", device_id: "dev_e2e", kind: "browser", name: "e2e" })));
    let buffer = Buffer.alloc(0);
    sock.on("data", (chunk) => {
      const read = frames(Buffer.concat([buffer, chunk]));
      buffer = read.rest;
      for (const { opcode, data } of read.out) {
        if (opcode === 8) return sock.end();
        if (opcode === 9) sock.write(Buffer.concat([Buffer.from([0x8a, data.length]), data]));
        if (opcode !== 1) continue;
        const message = JSON.parse(data.toString());
        if (message.type === "ping") sock.write(frame(JSON.stringify({ type: "pong" })));
        if (message.type === "sites") seen.sites.push(message.sites);
        const answer = waiting.get(message.id);
        if (answer) {
          waiting.delete(message.id);
          answer(message);
        }
        for (const listen of listeners) listen(message);
      }
    });
    sock.on("error", () => undefined);
    sock.on("close", () => {
      if (socket === sock) socket = undefined;
    });
  });

  return new Promise((resolve) => {
    server.listen(port, "127.0.0.1", () =>
      resolve({
        code: CODE,
        seen,
        address: `http://127.0.0.1:${port}`,
        connected: () => Boolean(socket),
        /** Send one step and wait for the extension's answer. */
        step(step) {
          if (!socket) throw new Error("the extension is not connected");
          const id = `s${next++}`;
          const answered = new Promise((done) => waiting.set(id, done));
          socket.write(frame(JSON.stringify({ id, step })));
          return answered;
        },
        /** Wait for a message from the extension that passes `test`. */
        until(test) {
          return new Promise((done) => {
            const listen = (message) => {
              if (test(message)) {
                listeners.delete(listen);
                done(message);
              }
            };
            listeners.add(listen);
          });
        },
        close: () =>
          new Promise((done) => {
            socket?.destroy();
            server.close(() => done());
          }),
      }),
    );
  });
}
