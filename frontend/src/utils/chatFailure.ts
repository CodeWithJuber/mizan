import type { ChatMessage, MessageUsageMeta } from "../types.ts";

const record = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value);

/** Completion receipts live beside usage in both live events and stored metadata. */
export function messageUsage(event: Record<string, unknown>): MessageUsageMeta | undefined {
  const usage: MessageUsageMeta = record(event.usage) ? { ...event.usage } : {};
  const statuses = new Set([
    "abstained", "unverified_answer", "evidence_observed", "incomplete",
    "human_review_required", "reviewed_memory", "missing_receipt", "empty_response",
    "tool_request", "failed", "verified_by_mizan",
  ]);
  if (typeof event.completion_status === "string" && statuses.has(event.completion_status))
    usage.completion_status = event.completion_status as MessageUsageMeta["completion_status"];
  if (typeof event.answer_delivered === "boolean") usage.answer_delivered = event.answer_delivered;
  if (typeof event.task_verified === "boolean") usage.task_verified = event.task_verified;
  if (event.orchestrator === "mizan" || (record(event.usage) && event.usage.orchestrator === "mizan"))
    usage.orchestrator = "mizan";
  if (typeof event.finish_reason === "string") usage.finish_reason = event.finish_reason;
  if (typeof event.code === "string") usage.error_code = event.code;
  return Object.keys(usage).length ? usage : undefined;
}

/** Whose spending limit stopped the run, when the server says (`budget.scope`). */
function budgetScope(event: Record<string, unknown>): "person" | "server" | undefined {
  const budget = event.budget;
  if (event.code !== "budget_exhausted" || !record(budget)) return undefined;
  return budget.scope === "server" || budget.scope === "person" ? budget.scope : undefined;
}

/** A server-wide limit is not the person's: say whose it is. */
function serverLimitMessage(event: Record<string, unknown>): string {
  const budget = record(event.budget) ? event.budget : {};
  const word = budget.period === "month" ? "monthly" : "daily";
  return (
    `The server's ${word} limit for model calls is reached for everyone, so MIZAN did not send this to the model. ` +
    "This is not your own limit. MIZAN's own tools (Quran, hadith, calculations, dates) still work."
  );
}

/** Preserve answer bytes separately from a terminal failure notice. */
export function chatFailureFields(
  event: Record<string, unknown>,
  buffered = "",
): Pick<ChatMessage, "content" | "error" | "meta" | "model" | "requestId" | "messageId"> {
  const saved = typeof event.response === "string" ? event.response
    : typeof event.content === "string" ? event.content : "";
  const content = !saved || buffered.startsWith(saved) ? buffered : saved;
  const code = typeof event.code === "string" ? event.code : undefined;
  const scope = budgetScope(event);
  const message = scope === "server"
    ? serverLimitMessage(event)
    : typeof event.message === "string" && event.message.trim()
    ? event.message
    : code === "output_budget_exhausted"
      ? "The model reached its output limit before producing an answer. Try a smaller request or another model."
      : "The response could not be completed. Any partial text is preserved.";
  const meta = messageUsage(event);
  return {
    content, error: { code, message, ...(scope ? { scope } : {}) }, meta, model: meta?.model,
    requestId: typeof event.request_id === "string" ? event.request_id : undefined,
    messageId: typeof event.message_id === "string" ? event.message_id : undefined,
  };
}

/** History uses the same error/receipt mapping as live responses. */
export function restoredMessageFields(
  content: string,
  metadata: Record<string, unknown> = {},
): Pick<ChatMessage, "content" | "error" | "meta" | "model" | "stopped" | "interrupted" | "requestId" | "messageId" | "held" | "images" | "documents" | "artifacts" | "checkpoint"> {
  const failure = metadata.status === "error"
    ? chatFailureFields({ ...metadata, content }) : undefined;
  const meta = failure?.meta ?? messageUsage(metadata);
  return {
    content, meta, model: meta?.model, error: failure?.error,
    requestId: typeof metadata.request_id === "string" ? metadata.request_id : undefined,
    messageId: typeof metadata.message_id === "string" ? metadata.message_id : undefined,
    // "cancelled" also includes broken transports/producer shutdown. Only the
    // local Stop action has evidence for the user-stopped label.
    stopped: false,
    interrupted: !failure && (metadata.status === "cancelled" || metadata.partial === true),
    held: heldActions(metadata.held),
    images: keptImages(metadata.images),
    documents: keptDocuments(metadata.documents),
    artifacts: keptArtifacts(metadata.artifacts),
    checkpoint: checkpointRef(metadata.checkpoint),
  };
}

/** The project checkpoint saved before a user message, as the server recorded it. */
export function checkpointRef(value: unknown): ChatMessage["checkpoint"] {
  return record(value) && typeof value.workspace_id === "string" && typeof value.id === "string"
    ? { workspace_id: value.workspace_id, id: value.id }
    : undefined;
}

/** The artifacts saved for an answer, by id (ids the server issued). */
export function keptArtifacts(value: unknown): ChatMessage["artifacts"] {
  if (!Array.isArray(value)) return undefined;
  const ids = value.filter((id): id is string => typeof id === "string" && /^[A-Za-z0-9_-]{1,64}$/.test(id));
  return ids.length ? ids : undefined;
}

/** The images a user message carried, by their kept ids. */
export function keptImages(value: unknown): ChatMessage["images"] {
  if (!Array.isArray(value)) return undefined;
  const items = value.flatMap((item) =>
    record(item) && typeof item.sha === "string" && /^[0-9a-f]{64}$/.test(item.sha)
      ? [{
          sha: item.sha,
          width: typeof item.width === "number" ? item.width : undefined,
          height: typeof item.height === "number" ? item.height : undefined,
        }]
      : [],
  );
  return items.length ? items : undefined;
}

/** The documents a user message carried (Qira'ah): each by its kept id and name only. */
export function keptDocuments(value: unknown): ChatMessage["documents"] {
  if (!Array.isArray(value)) return undefined;
  const items = value.flatMap((item) =>
    record(item) && typeof item.id === "string" && /^[0-9a-f]{64}$/.test(item.id) && typeof item.name === "string"
      ? [{ id: item.id, name: item.name, kind: typeof item.kind === "string" ? item.kind : undefined }]
      : [],
  );
  return items.length ? items : undefined;
}

function heldActions(value: unknown): ChatMessage["held"] {
  if (!Array.isArray(value)) return undefined;
  const items = value.flatMap((item) =>
    record(item) && typeof item.id === "string" && typeof item.tool === "string"
      ? [{ id: item.id, tool: item.tool, reason: typeof item.reason === "string" ? item.reason : undefined }]
      : [],
  );
  return items.length ? items : undefined;
}

/** Files MIZAN cannot read, or cannot read now, are refused before anything runs
 * (HTTP 413/415/422/503): a document it cannot read, its PDF readers busy, or more
 * than the composer's 36 MB of files together. */
export const DOCUMENT_REFUSALS = [
  "document_unsupported",
  "document_scanned",
  "document_unreadable",
  "document_too_large",
  "document_busy",
  "attachments_too_large",
];

/** JSON failures may be returned directly or inside an HTTP detail object. */
export function failureEnvelope(body: unknown): Record<string, unknown> | undefined {
  if (!record(body)) return;
  const candidate = record(body.detail) ? body.detail : body;
  if (candidate.type === "error" || candidate.code === "output_budget_exhausted" || candidate.code === "agent_failed")
    return candidate;
  // Refusals before any model work: the server's words are shown and nothing ran.
  // project_claimed: a background job is working in the chat's project (HTTP 409).
  if (["chat_stream_active", "request_already_submitted", "chat_capacity", "chat_capacity_reached", "project_claimed"].includes(String(candidate.code)))
    return candidate;
  if (DOCUMENT_REFUSALS.includes(String(candidate.code))) return candidate;
}
