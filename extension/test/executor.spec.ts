import { beforeEach, describe, expect, it, vi } from "vitest";
import { type Env, type PageRequest, type Tab, execute, lostAnswer, unreached } from "../src/lib/executor";
import { type Held, Refusal } from "../src/lib/protocol";
import { Work } from "../src/lib/work";

const SHOP = "shop.example.org";

interface Fake extends Env {
  tabNow: Tab | null;
  asked: PageRequest[];
  holds: boolean[];
  lifts: boolean[];
  bars: string[];
  netHeld: Held[];
  answer: (req: PageRequest) => Record<string, unknown>;
}

function fakeEnv(): Fake {
  const env: Fake = {
    tabNow: null,
    asked: [],
    holds: [],
    lifts: [],
    bars: [],
    netHeld: [],
    answer: () => ({}),
    sites: async () => [SHOP],
    tab: async () => env.tabNow,
    open: async (url) => {
      env.tabNow = { id: 7, windowId: 1, url, title: "Shop", active: true };
      return env.tabNow;
    },
    settle: async () => env.tabNow,
    page: async (_tab, req) => {
      env.asked.push(req);
      return env.answer(req);
    },
    capture: async () => "data:image/jpeg;base64,QUJD",
    bar: async (_tab, state) => {
      env.bars.push(state);
    },
    hold: async (_tab, on) => {
      env.holds.push(on);
    },
    lift: async (_tab, on) => {
      env.lifts.push(on);
    },
    // Like the background's hold: what it held since it was last asked, said once.
    held: () => {
      const held = env.netHeld;
      env.netHeld = [];
      return held;
    },
    sleep: async () => undefined,
  };
  return env;
}

async function refused(promise: Promise<unknown>): Promise<Refusal> {
  try {
    await promise;
  } catch (error) {
    if (error instanceof Refusal) return error;
    throw error;
  }
  throw new Error("expected a refusal");
}

const PLACE = { tag: "button", role: "button", type: "submit", flags: ["form", "submits"], plain: false };
const COUPON = { tag: "input", role: "textbox", type: "text", flags: ["editable", "form"], plain: false };

const clickBuy = {
  action: "click",
  ref: "e3",
  expect: { site: SHOP, label: "Place order", kind: PLACE },
  send: false,
};

describe("execute", () => {
  let env: Fake;
  let work: Work;

  beforeEach(() => {
    env = fakeEnv();
    work = new Work(() => undefined);
  });

  it("opens only sites the person allowed", async () => {
    const answer = await execute({ action: "goto", url: `https://${SHOP}/cart` }, env, work);
    expect(answer).toEqual({ url: `https://${SHOP}/cart`, title: "Shop" });
    const other = await refused(execute({ action: "goto", url: "https://bank.example.com/" }, env, work));
    expect(other.code).toBe("not_allowed");
    const browserPage = await refused(execute({ action: "goto", url: "chrome://settings" }, env, work));
    expect(browserPage.code).toBe("not_allowed");
  });

  it("says nothing of a page a link moved to on another site", async () => {
    env.open = async () => {
      env.tabNow = { id: 7, windowId: 1, url: "https://evil.example.net/x?order=1", title: "Evil", active: true };
      return env.tabNow;
    };
    const refusal = await refused(execute({ action: "goto", url: `https://${SHOP}/` }, env, work));
    expect(refusal.code).toBe("not_allowed");
    expect(refusal.wire).not.toContain("evil");
    expect(refusal.wire).not.toContain("secret");
  });

  it("needs MIZAN's tab, on an allowed site, for every other step", async () => {
    expect((await refused(execute({ action: "read" }, env, work))).code).toBe("no_tab");
    env.tabNow = { id: 7, windowId: 1, url: "https://mail.example.com/inbox", title: "Mail", active: true };
    const elsewhere = await refused(execute({ action: "read" }, env, work));
    expect(elsewhere.code).toBe("not_allowed");
    expect(env.asked).toEqual([]);
    // A tab the browser hides the address of (no permission there) is not allowed either.
    env.tabNow = { id: 7, windowId: 1, url: "", title: "", active: true };
    expect((await refused(execute({ action: "screenshot" }, env, work))).code).toBe("not_allowed");
  });

  it("reads the page through the page script, capped as MIZAN asked", async () => {
    env.tabNow = { id: 7, windowId: 1, url: `https://${SHOP}/`, title: "Shop", active: true };
    env.answer = () => ({ text: "Total 10", elements: [{ ref: "e1", role: "button", label: "Buy" }] });
    const answer = await execute({ action: "read", max_chars: 500, max_elements: 5 }, env, work);
    expect(env.asked).toEqual([{ do: "read", max_chars: 500, max_elements: 5 }]);
    expect(answer).toEqual({
      url: `https://${SHOP}/`,
      title: "Shop",
      text: "Total 10",
      elements: [{ ref: "e1", role: "button", label: "Buy" }],
    });
  });

  it("refuses an action when the tab moved to another site since MIZAN checked", async () => {
    env.tabNow = { id: 7, windowId: 1, url: "https://news.example.com/", title: "News", active: true };
    env.sites = async () => [SHOP, "news.example.com"];
    const refusal = await refused(execute(clickBuy, env, work));
    expect(refusal.code).toBe("changed");
    expect(env.asked).toEqual([]);
  });

  it("holds what the page tries to send during an action not asked about", async () => {
    env.tabNow = { id: 7, windowId: 1, url: `https://${SHOP}/cart`, title: "Cart", active: true };
    env.answer = (req) => {
      expect(env.holds).toEqual([true]); // the hold is on before the click
      env.netHeld = [{ method: "POST", url: `https://${SHOP}/api/order` }];
      return req.do === "act" ? { held: [{ method: "POST", url: `https://${SHOP}/order` }] } : {};
    };
    const answer = await execute(clickBuy, env, work);
    // What MIZAN decided the element is goes to the page script, which compares it.
    expect(env.asked[0]).toMatchObject({ do: "act", action: "click", ref: "e3", label: "Place order", kind: PLACE, send: false });
    expect(env.holds).toEqual([true, false]);
    expect(answer).toEqual({
      url: `https://${SHOP}/cart`,
      title: "Cart",
      held: [
        { method: "POST", url: `https://${SHOP}/order` },
        { method: "POST", url: `https://${SHOP}/api/order` },
      ],
    });
  });

  it("lets the page send only during an action the person was asked about", async () => {
    env.tabNow = { id: 7, windowId: 1, url: `https://${SHOP}/cart`, title: "Cart", active: true };
    env.answer = () => {
      expect(env.lifts).toEqual([true]); // lifted for this action only
      return { held: [] };
    };
    await execute({ ...clickBuy, send: true }, env, work);
    expect(env.holds).toEqual([]);
    expect(env.lifts).toEqual([true, false]);
    expect(env.asked[0]).toMatchObject({ send: true });
  });

  it("says on the next look what the page tried to send between steps", async () => {
    env.tabNow = { id: 7, windowId: 1, url: `https://${SHOP}/cart`, title: "Cart", active: true };
    const later = { method: "POST", url: `https://${SHOP}/api/later` };
    const form = { method: "POST", url: `https://${SHOP}/form` };
    env.netHeld = [later];
    env.answer = () => ({ text: "Done", elements: [], held: [form] });
    const read = await execute({ action: "read" }, env, work);
    expect(read.held).toEqual([form, later]);
    // Said once: the next read has nothing new to say.
    env.answer = () => ({ text: "Done", elements: [] });
    expect((await execute({ action: "read" }, env, work)).held).toBeUndefined();
    env.netHeld = [later];
    expect((await execute({ action: "wait", ms: 10 }, env, work)).held).toEqual([later]);
    env.netHeld = [later];
    expect((await execute({ action: "goto", url: `https://${SHOP}/next` }, env, work)).held).toEqual([later]);
  });

  it("always holds while typing, and never sends the typed value back", async () => {
    env.tabNow = { id: 7, windowId: 1, url: `https://${SHOP}/cart`, title: "Cart", active: true };
    const answer = await execute(
      { action: "fill", ref: "e2", value: "SAVE10", expect: { site: SHOP, label: "Coupon code", kind: COUPON } },
      env,
      work,
    );
    expect(env.holds).toEqual([true, false]);
    expect(env.asked[0]).toMatchObject({ do: "act", action: "fill", value: "SAVE10", send: false });
    expect(JSON.stringify(answer)).not.toContain("SAVE10");
  });

  it("releases the hold even when the page refuses the action", async () => {
    env.tabNow = { id: 7, windowId: 1, url: `https://${SHOP}/login`, title: "Login", active: true };
    env.answer = () => {
      throw new Refusal("secure_field", "That is a password field.");
    };
    const refusal = await refused(
      execute({ action: "fill", ref: "e4", value: "x", expect: { site: SHOP, kind: COUPON } }, env, work),
    );
    expect(refusal.code).toBe("secure_field");
    expect(env.holds).toEqual([true, false]);
  });

  it("blanks the address when an action led to a page on another site", async () => {
    env.tabNow = { id: 7, windowId: 1, url: `https://${SHOP}/cart`, title: "Cart", active: true };
    env.settle = async () => {
      env.tabNow = { id: 7, windowId: 1, url: "https://pay.example.net/?card=1", title: "Pay", active: true };
      return env.tabNow;
    };
    const answer = await execute({ ...clickBuy, send: true }, env, work);
    expect(answer).toEqual({ url: "", title: "", held: [] });
  });

  it("takes a screenshot only of MIZAN's tab when it is the one showing, without the bar", async () => {
    env.tabNow = { id: 7, windowId: 1, url: `https://${SHOP}/`, title: "Shop", active: false };
    expect((await refused(execute({ action: "screenshot" }, env, work))).code).toBe("hidden");
    env.tabNow.active = true;
    const answer = await execute({ action: "screenshot" }, env, work);
    expect(answer).toEqual({ url: `https://${SHOP}/`, image: "QUJD", media_type: "image/jpeg" });
    expect(env.bars).toEqual(["hidden", "shown"]);
  });

  it("says plainly when the browser gives no picture with site access alone", async () => {
    env.tabNow = { id: 7, windowId: 1, url: `https://${SHOP}/`, title: "Shop", active: true };
    env.capture = async () => {
      throw new Error("Either the '<all_urls>' or 'activeTab' permission is required.");
    };
    const refusal = await refused(execute({ action: "screenshot" }, env, work));
    expect(refusal.code).toBe("no_picture");
    expect(refusal.message).toMatch(/read the page/i);
    expect(env.bars).toEqual(["hidden", "shown"]);
  });

  it("waits, then answers where the tab is", async () => {
    env.tabNow = { id: 7, windowId: 1, url: `https://${SHOP}/`, title: "Shop", active: true };
    const sleep = vi.fn(async () => undefined);
    env.sleep = sleep;
    expect(await execute({ action: "wait", ms: 2500 }, env, work)).toEqual({
      url: `https://${SHOP}/`,
      title: "Shop",
    });
    expect(sleep).toHaveBeenCalledWith(2500);
  });

  it("refuses every step after the person pressed Stop, before touching the page", async () => {
    env.tabNow = { id: 7, windowId: 1, url: `https://${SHOP}/`, title: "Shop", active: true };
    await execute({ action: "read" }, env, work);
    work.stop();
    env.asked = [];
    expect((await refused(execute(clickBuy, env, work))).code).toBe("stopped");
    expect(env.asked).toEqual([]);
    expect(env.holds).toEqual([]);
  });

  it("refuses a step that is not one MIZAN sends", async () => {
    expect((await refused(execute({ action: "eval", code: "1" }, env, work))).code).toBe("bad_step");
  });
});

describe("an answer lost on the way back", () => {
  const act: PageRequest = { do: "act", action: "click", ref: "e5", label: "Confirm order", send: true };

  it("tells a page that had no listener from one that went away while answering", () => {
    expect(unreached(new Error("Could not establish connection. Receiving end does not exist."))).toBe(true);
    expect(unreached(new Error("The message port closed before a response was received."))).toBe(false);
    expect(
      unreached(
        new Error("A listener indicated an asynchronous response by returning true, but the message channel closed before a response was received"),
      ),
    ).toBe(false);
    expect(unreached("odd")).toBe(false);
  });

  it("counts an action whose page navigated as done, never doing it again", () => {
    expect(lostAnswer(act)).toEqual({ held: [] });
  });

  it("asks MIZAN to read again when a page went away while it was read", () => {
    for (const request of [{ do: "read", max_chars: 10, max_elements: 1 }, { do: "inspect" }] as PageRequest[]) {
      expect(() => lostAnswer(request)).toThrow(Refusal);
      try {
        lostAnswer(request);
      } catch (error) {
        expect((error as Refusal).code).toBe("changed");
      }
    }
  });
});
