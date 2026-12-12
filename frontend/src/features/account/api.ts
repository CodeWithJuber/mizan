/**
 * The `/api/auth/*` account routes (backend/api/main.py, docs/accounts.md), with the
 * server's request and answer shapes. Answers are read before use (`logic.ts`).
 */
import { config } from "../../config";
import { ApiError, apiErrorMessage } from "../../hooks/useApi";
import { authFetch } from "../../utils/authFetch";
import { parseSignupInfo, readCodes, readToken, type SignupInfo } from "./logic";

async function call(path: string, method: "GET" | "POST" | "DELETE", body?: Record<string, unknown>): Promise<Record<string, unknown>> {
  const response = await authFetch(`${config.API_URL}${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    // DELETE /auth/account carries the password in its body, as the server reads it.
    body: body ? JSON.stringify(body) : undefined,
  });
  let data: Record<string, unknown> = {};
  try {
    data = (await response.json()) as Record<string, unknown>;
  } catch {
    // An empty or non-JSON answer: the status says what happened.
  }
  if (!response.ok) throw new ApiError(response.status, apiErrorMessage(data) || `Request failed (${response.status})`, data.detail);
  return data;
}

export async function signupInfo(): Promise<SignupInfo> {
  const info = parseSignupInfo(await call("/auth/signup", "GET"));
  if (!info) throw new Error("The server's answer could not be read. Try again.");
  return info;
}

export interface Registered {
  token: string;
  username: string;
  codes: string[];
  emailPending: boolean;
}

export async function register(body: {
  username: string;
  password: string;
  age_16_or_older: boolean;
  invite?: string;
  email?: string;
}): Promise<Registered> {
  const data = await call("/auth/register", "POST", body);
  return {
    token: readToken(data),
    username: typeof data.username === "string" ? data.username : body.username,
    codes: readCodes(data),
    emailPending: data.email_pending === true,
  };
}

export async function recover(username: string, code: string, chosen: string): Promise<void> {
  await call("/auth/recover", "POST", { username, code, new_password: chosen });
}

export async function forgot(address: string): Promise<void> {
  await call("/auth/forgot", "POST", { address });
}

export async function confirmEmail(token: string): Promise<void> {
  await call("/auth/email/confirm", "POST", { token });
}

export async function resetPassword(token: string, chosen: string): Promise<void> {
  await call("/auth/reset", "POST", { token, new_password: chosen });
}

/** The new password; every other session ends and the answer's token replaces this one's. */
export async function changePassword(current: string, next: string): Promise<string> {
  return readToken(await call("/auth/password", "POST", { current_password: current, new_password: next }));
}

export async function newRecoveryCodes(password: string): Promise<string[]> {
  return readCodes(await call("/auth/recovery-codes", "POST", { password }));
}

/** True when the confirmation mail went out. */
export async function addEmail(address: string): Promise<boolean> {
  return (await call("/auth/email", "POST", { address: address.trim() })).sent === true;
}

export async function removeEmail(): Promise<void> {
  await call("/auth/email", "DELETE");
}

export async function signOutEverywhere(): Promise<void> {
  await call("/auth/logout", "POST", { everywhere: true });
}

export async function deleteAccount(password: string): Promise<void> {
  await call("/auth/account", "DELETE", { password });
}

/** One invite code, shown once (administrators). */
export async function makeInvite(): Promise<{ code: string; validDays: number }> {
  const data = await call("/admin/invites", "POST");
  if (typeof data.code !== "string" || !data.code) throw new Error("The server's answer could not be read. Try again.");
  return { code: data.code, validDays: typeof data.valid_days === "number" ? data.valid_days : 7 };
}
