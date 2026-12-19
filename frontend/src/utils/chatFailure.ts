import type { ChatMessage, MessageUsageMeta } from "../types.ts";

const record = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value);

/** Completion receipts live beside usage in both live events and stored metadata. */
export function messageUsage(event: Record<string, unknown>): MessageUsageMeta | undefined {
  const usage: MessageUsageMeta = record(event.usage) ? { ...event.usage } : {};
  delete usage.billing; // only the validated top-level block below may set it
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
  const billing = keptBilling(event.billing);
  if (billing) usage.billing = billing;
  return Object.keys(usage).length ? usage : undefined;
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
  const message = typeof event.message === "string" && event.message.trim()
    ? event.message
    : code === "output_budget_exhausted"
      ? "The model reached its output limit before producing an answer. Try a smaller request or another model."
      : "The response could not be completed. Any partial text is preserved.";
  const meta = messageUsage(event);
  return {
    content, error: { code, message }, meta, model: meta?.model,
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

/** BYO billing beside usage (live frame and saved metadata share the shape).
 *  Only known fields survive; an unknown cap state or scope drops the block
 *  rather than showing a warning MIZAN cannot name. */
export function keptBilling(value: unknown): MessageUsageMeta["billing"] {
  if (!record(value)) return undefined;
  if (value.scope !== "last_provider_call" && value.scope !== "cap_check_only") return undefined;
  const alerts = new Set(["none", "ok", "warning_80", "exceeded_100"]);
  if (value.cap_alert !== undefined && !alerts.has(String(value.cap_alert))) return undefined;
  const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) && v >= 0 ? v : undefined);
  const str = (v: unknown) => (typeof v === "string" && v ? v : undefined);
  const billing: NonNullable<MessageUsageMeta["billing"]> = {
    scope: value.scope,
    provider: str(value.provider),
    key_source: str(value.key_source),
    cap_alert: value.cap_alert as NonNullable<MessageUsageMeta["billing"]>["cap_alert"],
    cap_allowed: typeof value.cap_allowed === "boolean" ? value.cap_allowed : undefined,
    usage_entry_id: num(value.usage_entry_id),
    input_tokens: num(value.input_tokens),
    output_tokens: num(value.output_tokens),
    estimated_cost_usd: value.estimated_cost_usd === null ? null : num(value.estimated_cost_usd),
    cost_estimated: typeof value.cost_estimated === "boolean" ? value.cost_estimated : undefined,
    tokens_estimated: typeof value.tokens_estimated === "boolean" ? value.tokens_estimated : undefined,
    price_source: str(value.price_source),
    stream_status: str(value.stream_status),
  };
  if (billing.scope === "cap_check_only") {
    // No recorded call: usage numbers must not ride along.
    billing.usage_entry_id = undefined;
    billing.input_tokens = undefined;
    billing.output_tokens = undefined;
    billing.estimated_cost_usd = undefined;
    billing.tokens_estimated = undefined;
    billing.stream_status = undefined;
  }
  return billing;
}
