/**
 * API Hook for MIZAN
 * Centralized API calls with auth support
 */

import { useCallback, useMemo } from "react";
import type { ApiClient } from "../types";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";
import { RESTART_MESSAGE, isRestarting } from "../utils/restarting";

export class ApiError extends Error {
  status: number;
  /** The server's `detail`: a message, or a validation error's list of fields. */
  detail: unknown;
  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

/** What a person who is not an administrator reads for an admin-only route. */
export const ADMIN_ONLY = "Only an administrator can open this.";

// The server's own words for a role refusal (`enforce_api_access` and older routes).
const ROLE_REFUSAL = /^(administrator role required|admin access required|forbidden)$/i;

/** What went wrong, from the server's error envelope (`detail` + `error.message`).
 * A 403 for a role reads as {@link ADMIN_ONLY}, never as a failed connection; a 403
 * that names another reason keeps it. */
export function apiErrorMessage(data: Record<string, unknown>, status?: number): string {
  if (status === 403) {
    const said = typeof data.detail === "string" ? data.detail.trim() : "";
    if (!said || ROLE_REFUSAL.test(said)) return ADMIN_ONLY;
  }
  if (typeof data.detail === "string" && data.detail) return data.detail;
  // A refusal with details ({message, …}, e.g. an agent import Amanah refused): its message.
  const detail = data.detail;
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const message = (detail as { message?: unknown }).message;
    if (typeof message === "string" && message) return message;
  }
  // A validation error lists where and why: name the first few fields.
  if (Array.isArray(data.detail)) {
    const lines = data.detail.slice(0, 2).flatMap((item) => {
      if (!item || typeof item !== "object") return [];
      const { loc, msg } = item as { loc?: unknown; msg?: unknown };
      if (typeof msg !== "string") return [];
      const field = Array.isArray(loc) ? loc.filter((part) => part !== "body").join(".") : "";
      return [field ? `${field}: ${msg}` : msg];
    });
    if (lines.length) return lines.join("; ");
  }
  const error = data.error;
  if (error && typeof error === "object" && typeof (error as { message?: unknown }).message === "string") {
    return (error as { message: string }).message;
  }
  return typeof error === "string" ? error : "";
}

async function handleResponse(res: Response): Promise<Record<string, unknown>> {
  let data: Record<string, unknown> = {};
  try {
    data = (await res.json()) as Record<string, unknown>;
  } catch {
    // non-JSON body — keep empty
  }
  if (!res.ok) {
    const msg = apiErrorMessage(data, res.status) || (isRestarting(res) ? RESTART_MESSAGE : `Request failed (${res.status})`);
    throw new ApiError(res.status, msg, data.detail);
  }
  return data;
}

export function useApi(): ApiClient {
  const getToken = useCallback(() => {
    return localStorage.getItem("mizan_token") || "";
  }, []);

  const headers = useCallback(() => {
    const h: Record<string, string> = { "Content-Type": "application/json" };
    const token = getToken();
    if (token) h["Authorization"] = `Bearer ${token}`;
    return h;
  }, [getToken]);

  const get = useCallback(
    async (path: string) => {
      const res = await authFetch(`${config.API_URL}${path}`, {
        headers: headers(),
      });
      return handleResponse(res);
    },
    [headers],
  );

  const post = useCallback(
    async (path: string, body?: Record<string, unknown>) => {
      const res = await authFetch(`${config.API_URL}${path}`, {
        method: "POST",
        headers: headers(),
        body: JSON.stringify(body),
      });
      return handleResponse(res);
    },
    [headers],
  );

  const put = useCallback(
    async (path: string, body?: Record<string, unknown>) => {
      const res = await authFetch(`${config.API_URL}${path}`, {
        method: "PUT",
        headers: headers(),
        body: JSON.stringify(body),
      });
      return handleResponse(res);
    },
    [headers],
  );

  const patch = useCallback(
    async (path: string, body?: Record<string, unknown>) => {
      const res = await authFetch(`${config.API_URL}${path}`, {
        method: "PATCH",
        headers: headers(),
        body: JSON.stringify(body),
      });
      return handleResponse(res);
    },
    [headers],
  );

  const del = useCallback(
    async (path: string) => {
      const res = await authFetch(`${config.API_URL}${path}`, {
        method: "DELETE",
        headers: headers(),
      });
      return handleResponse(res);
    },
    [headers],
  );

  return useMemo(
    () => ({ get, post, put, patch, del, API_URL: config.API_URL }),
    [get, post, put, patch, del],
  );
}
