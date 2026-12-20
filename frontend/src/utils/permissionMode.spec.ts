import { describe, expect, it } from "vitest";
import {
  agentPermissionMode, baselinePermissionMode, chatPermissionMode, DEFAULT_PERMISSION_MODE, forgetPermissionMode,
  loadPermissionMode, PERMISSION_STORAGE_KEY, rememberPermissionMode, savedPermissionMode, serverPermissionDefault,
} from "./permissionMode";

function memory() {
  const items = new Map<string, string>();
  return {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => void items.set(key, value),
    removeItem: (key: string) => void items.delete(key),
    items,
  };
}

const broken = {
  getItem: () => {
    throw new Error("blocked");
  },
  setItem: () => {
    throw new Error("blocked");
  },
  removeItem: () => {
    throw new Error("blocked");
  },
};

describe("permission mode defaulting", () => {
  it("asks before each change when nothing was chosen anywhere", () => {
    expect(DEFAULT_PERMISSION_MODE).toBe("ask");
    expect(loadPermissionMode(undefined, memory())).toBe("ask");
    expect(chatPermissionMode({})).toEqual({ mode: "ask", source: "default" });
  });

  it("uses the server's default for the person when it names a known mode", () => {
    expect(loadPermissionMode("plan", memory())).toBe("plan");
    expect(loadPermissionMode("everything", memory())).toBe("ask");
    expect(baselinePermissionMode("plan")).toBe("plan");
    expect(baselinePermissionMode(null)).toBe("ask");
  });

  it("reads default_permission_mode from whichever loaded response has it", () => {
    expect(serverPermissionDefault({ user_id: "u1" }, { default_permission_mode: "auto_edits" })).toBe("auto_edits");
    expect(serverPermissionDefault({ default_permission_mode: "nonsense" }, null, undefined, [])).toBeNull();
    expect(serverPermissionDefault()).toBeNull();
  });

  it("keeps the browser's last pick above the server default, and forgets it on reset", () => {
    const store = memory();
    rememberPermissionMode("ask", store);
    expect(store.items.get(PERMISSION_STORAGE_KEY)).toBe("ask");
    expect(loadPermissionMode("auto", store)).toBe("ask");
    forgetPermissionMode(store);
    expect(savedPermissionMode(store)).toBeNull();
    expect(loadPermissionMode("auto_edits", store)).toBe("auto_edits");
  });

  it("never carries Full auto into another chat: it is for the chat it was picked in", () => {
    const store = memory();
    rememberPermissionMode("ask", store);
    rememberPermissionMode("auto", store);
    expect(store.items.has(PERMISSION_STORAGE_KEY)).toBe(false);
    expect(loadPermissionMode(undefined, store)).toBe("ask");
    // A browser that saved it before this rule asks first again.
    store.setItem(PERMISSION_STORAGE_KEY, "auto");
    expect(savedPermissionMode(store)).toBeNull();
    expect(loadPermissionMode(undefined, store)).toBe("ask");
  });

  it("ignores a saved value that is not a mode, and survives storage that throws", () => {
    const store = memory();
    store.setItem(PERMISSION_STORAGE_KEY, "yolo");
    expect(savedPermissionMode(store)).toBeNull();
    expect(loadPermissionMode(undefined, broken)).toBe("ask");
    expect(() => rememberPermissionMode("plan", broken)).not.toThrow();
    expect(() => forgetPermissionMode(broken)).not.toThrow();
  });

  it("takes the agent's own mode until the person picks one in the chat", () => {
    expect(agentPermissionMode({ settings: { permission_mode: "ask" } })).toBe("ask");
    expect(agentPermissionMode({ settings: { permission_mode: null } })).toBeNull();
    expect(agentPermissionMode({})).toBeNull();
    expect(agentPermissionMode(null)).toBeNull();

    // An agent's mode wins over the browser's last pick and the server default…
    expect(chatPermissionMode({ agent: "ask", saved: "auto", serverDefault: "auto" })).toEqual({ mode: "ask", source: "agent" });
    // …but not over a mode picked in this chat.
    expect(chatPermissionMode({ chosen: "auto", agent: "ask", saved: "plan" })).toEqual({ mode: "auto", source: "chat" });
    // With no agent mode, the browser's pick, then the server's default.
    expect(chatPermissionMode({ saved: "plan", serverDefault: "ask" })).toEqual({ mode: "plan", source: "saved" });
    expect(chatPermissionMode({ serverDefault: "ask" })).toEqual({ mode: "ask", source: "server" });
  });

  it("takes a project's default before the agent's and the browser's, never over the chat's own pick", () => {
    // The server's order for a run on a project: the message's mode, the project's, the agent's.
    expect(chatPermissionMode({ project: "ask", agent: "auto", saved: "plan" })).toEqual({ mode: "ask", source: "project" });
    expect(chatPermissionMode({ chosen: "auto", project: "ask" })).toEqual({ mode: "auto", source: "chat" });
    expect(chatPermissionMode({ project: null, saved: "plan" })).toEqual({ mode: "plan", source: "saved" });
  });
});
