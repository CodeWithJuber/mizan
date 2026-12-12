/**
 * The messaging apps a person can talk to MIZAN from, and which of their agents answers
 * in each (`GET`/`PUT /api/bab/agents`, docs/bab.md). No choice: their default agent.
 */

export const APPS = [
  { channel: "telegram", name: "Telegram" },
  { channel: "slack", name: "Slack" },
  { channel: "email", name: "Email" },
  { channel: "whatsapp", name: "WhatsApp" },
] as const;

export type AppChannel = (typeof APPS)[number]["channel"];

export interface AppAgent {
  channel: AppChannel;
  /** "" when none is chosen: the person's default agent answers. */
  agentId: string;
  agentName: string | null;
  /** The server's word when the chosen agent no longer stands (MIZAN's own answers). */
  note: string | null;
}

const text = (value: unknown): string | null => (typeof value === "string" && value ? value : null);

/** One app's view, as the server sends it (also the answer to a `PUT`). */
export function appAgent(data: unknown, channel: AppChannel): AppAgent {
  const row = data && typeof data === "object" ? (data as Record<string, unknown>) : {};
  return { channel, agentId: text(row.agent_id) ?? "", agentName: text(row.agent_name), note: text(row.note) };
}

/** Every app's view, in the page's order; an app the answer leaves out is the default. */
export function appAgents(data: unknown): Record<AppChannel, AppAgent> {
  const body = data && typeof data === "object" ? (data as { agents?: unknown }).agents : null;
  const views = body && typeof body === "object" && !Array.isArray(body) ? (body as Record<string, unknown>) : {};
  return Object.fromEntries(APPS.map(({ channel }) => [channel, appAgent(views[channel], channel)])) as Record<
    AppChannel,
    AppAgent
  >;
}

/** Who answers in an app, in words. */
export function answeredBy(view: AppAgent): string {
  if (view.note) return view.note;
  if (view.agentId && view.agentName) return `${view.agentName} answers you here.`;
  return "Your default agent answers you here.";
}
