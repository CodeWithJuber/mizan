import { renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ADMIN_ONLY, ApiError, apiErrorMessage, useApi } from "./useApi";

function reply(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => vi.restoreAllMocks());

describe("a 403 in words", () => {
  it("says an administrator can open it, not that the server failed", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      reply(403, {
        detail: "Administrator role required",
        error: { code: "forbidden", status: 403, message: "Administrator role required" },
      }),
    );
    const { result } = renderHook(() => useApi());
    const error = await result.current.get("/queue").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(403);
    expect((error as ApiError).message).toBe("Only an administrator can open this.");
    expect(ADMIN_ONLY).toBe("Only an administrator can open this.");
  });

  it("reads the same for an empty 403 and the older admin wording", () => {
    expect(apiErrorMessage({}, 403)).toBe(ADMIN_ONLY);
    expect(apiErrorMessage({ detail: "Admin access required" }, 403)).toBe(ADMIN_ONLY);
  });

  it("keeps a 403 that names another reason, and other statuses as they were", () => {
    expect(apiErrorMessage({ detail: "This chat is not yours" }, 403)).toBe("This chat is not yours");
    expect(apiErrorMessage({ detail: "Administrator role required" }, 400)).toBe("Administrator role required");
    expect(apiErrorMessage({ detail: "Not found" })).toBe("Not found");
  });
});
