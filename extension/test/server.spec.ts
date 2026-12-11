import { describe, expect, it } from "vitest";
import { claim, draftUrl, sendRecording, stillPaired, unpair } from "../src/lib/server";

const SERVER = "https://mizan.example.com";
const cred = ["mzd", "f00", "abc_DEF-123"].join(".");

interface Call {
  url: string;
  init: RequestInit;
}

function fakeFetch(status: number, body: unknown) {
  const calls: Call[] = [];
  const fetcher = async (url: string | URL | Request, init?: RequestInit) => {
    calls.push({ url: String(url), init: init ?? {} });
    return new Response(body === undefined ? null : JSON.stringify(body), {
      status,
      headers: { "content-type": "application/json" },
    });
  };
  return { calls, fetcher: fetcher as typeof fetch };
}

function header(call: Call | undefined, name: string): string {
  return new Headers(call?.init.headers).get(name) ?? "";
}

describe("pairing with the server", () => {
  it("spends the code as a browser and keeps what the answer gives", async () => {
    const { calls, fetcher } = fakeFetch(200, {
      device_id: "dev_1",
      token: cred,
      device: { id: "dev_1", name: "Chrome on Linux" },
      account: "amina",
    });
    const paired = await claim(fetcher, SERVER, " abcd-efgh ", { name: "Chrome on Linux", platform: "linux" });
    expect(paired).toEqual({ server: SERVER, cred, deviceId: "dev_1", name: "Chrome on Linux", account: "amina" });
    expect(calls[0]?.url).toBe(`${SERVER}/api/devices/claim`);
    expect(calls[0]?.init.method).toBe("POST");
    expect(calls[0]?.init.redirect).toBe("error");
    expect(calls[0]?.init.credentials).toBe("omit");
    expect(JSON.parse(String(calls[0]?.init.body))).toEqual({
      code: "abcd-efgh",
      kind: "browser",
      name: "Chrome on Linux",
      platform: "linux",
    });
  });

  it("says what is wrong with a code in words a person can act on", async () => {
    const invalid = fakeFetch(400, { detail: { code: "code_invalid" }, error: { code: "code_invalid" } });
    await expect(claim(invalid.fetcher, SERVER, "x", { name: "", platform: "other" })).rejects.toThrow(
      /new code/,
    );
    const kind = fakeFetch(400, { error: { code: "code_kind" } });
    await expect(claim(kind.fetcher, SERVER, "x", { name: "", platform: "other" })).rejects.toThrow(/browser/);
    const busy = fakeFetch(429, { error: { code: "rate_limited" } });
    await expect(claim(busy.fetcher, SERVER, "x", { name: "", platform: "other" })).rejects.toThrow(/minute/);
    await expect(claim(busy.fetcher, SERVER, "", { name: "", platform: "other" })).rejects.toThrow(/code/);
  });

  it("refuses an answer without a credential", async () => {
    const odd = fakeFetch(200, { device_id: "dev_1" });
    await expect(claim(odd.fetcher, SERVER, "x", { name: "", platform: "other" })).rejects.toThrow();
  });
});

describe("the device's own calls", () => {
  it("asks whether it is still paired with its credential in a header, never the address", async () => {
    const gone = fakeFetch(401, { error: { code: "unauthorized" } });
    expect(await stillPaired(gone.fetcher, SERVER, cred)).toBe(false);
    expect(gone.calls[0]?.url).toBe(`${SERVER}/api/devices/self`);
    expect(gone.calls[0]?.url).not.toContain(cred);
    expect(header(gone.calls[0], "authorization")).toBe(`Bearer ${cred}`);
    expect(await stillPaired(fakeFetch(200, {}).fetcher, SERVER, cred)).toBe(true);
    // The server being away is not a removal: keep trying.
    expect(await stillPaired(fakeFetch(503, {}).fetcher, SERVER, cred)).toBe(true);
  });

  it("removes itself", async () => {
    const done = fakeFetch(200, { removed: true });
    await unpair(done.fetcher, SERVER, cred);
    expect(done.calls[0]?.init.method).toBe("DELETE");
    expect(header(done.calls[0], "authorization")).toBe(`Bearer ${cred}`);
  });

  it("sends a recording and gives the draft's page", async () => {
    const made = fakeFetch(201, { id: "draft 7" });
    const body = { device_id: "dev_1", steps: [{ do: "goto" as const, url: "https://shop.example.org/" }] };
    const page = await sendRecording(made.fetcher, SERVER, cred, body);
    expect(page).toBe(`${SERVER}/settings/skills?tab=drafts&draft=draft%207`);
    expect(made.calls[0]?.url).toBe(`${SERVER}/api/skills/recordings`);
    expect(JSON.parse(String(made.calls[0]?.init.body))).toEqual(body);
    expect(draftUrl(SERVER, "a/b")).toBe(`${SERVER}/settings/skills?tab=drafts&draft=a%2Fb`);
  });

  it("explains a server that cannot take recordings, or one it refused", async () => {
    const body = { device_id: "dev_1", steps: [] };
    await expect(sendRecording(fakeFetch(404, {}).fetcher, SERVER, cred, body)).rejects.toThrow(/newer MIZAN/);
    await expect(
      sendRecording(fakeFetch(422, { error: { message: "steps: too many" } }).fetcher, SERVER, cred, body),
    ).rejects.toThrow(/too many/);
    await expect(sendRecording(fakeFetch(401, {}).fetcher, SERVER, cred, body)).rejects.toThrow(/paired/);
  });
});
