import { chatFailureFields, failureEnvelope, messageUsage, restoredMessageFields } from "./chatFailure.ts";

let checks = 0;
function check(name: string, ok: boolean) {
  if (!ok) throw new Error(name);
  checks++;
}
const event = {
  type: "error",
  request_id: "request-1",
  message_id: "message-1",
  code: "output_budget_exhausted",
  message: "The model reached its output limit before producing an answer. Try a smaller request or another model.",
  completion_status: "incomplete",
  answer_delivered: false,
  task_verified: false,
  usage: {
    model: "mizan-owned",
    input_tokens: 100,
    output_tokens: 200,
    reasoning_tokens: 200,
    visible_output_tokens: 0,
    timings: { provider_ms: 1200, total_ms: 2300, tool_ms: 0 },
    calls: [{ model: "mizan-owned", output_tokens: 200 }],
    owned_checkpoint: { source: "registry", sha256: "a".repeat(64), generation: 2 },
  },
};
const live = chatFailureFields(event);
check("empty failure does not invent answer text", live.content === "");
check("empty failure has a visible separate notice", live.error?.message === event.message);
check("terminal receipts are attached to live usage", live.meta?.completion_status === "incomplete" && live.meta.answer_delivered === false && live.meta.task_verified === false && live.meta.error_code === event.code);
check("failed provider counts remain inspectable", live.meta?.output_tokens === 200 && live.meta.reasoning_tokens === 200 && live.meta.visible_output_tokens === 0);
check("failure timings survive normalization", live.meta?.timings?.provider_ms === 1200 && live.meta.timings.total_ms === 2300);
check("failure checkpoint and call receipts survive", live.meta?.owned_checkpoint?.generation === 2 && live.meta.calls?.[0].output_tokens === 200);
check("failed response still identifies the selected model", live.model === "mizan-owned");
check("live failure retains stable transport identities", live.requestId === "request-1" && live.messageId === "message-1");

const partial = "  Partial answer\n```python\nprint('unfinished')\n";
const partialFailure = chatFailureFields(event, partial);
check("partial text is byte-for-byte preserved", partialFailure.content === partial);
check("error notice stays outside an unfinished markdown fence", partialFailure.content === partial && !partialFailure.content.includes(event.message) && partialFailure.error?.message === event.message);
check("longer buffered prefix survives a shorter server partial", chatFailureFields({ ...event, response: "  Partial" }, partial).content === partial);
check("longer saved partial can restore tokens absent from buffer", chatFailureFields({ ...event, content: partial }, "  Partial").content === partial);
check("unknown error keeps its safe API notice", chatFailureFields({ code: "agent_failed", message: "The request failed safely." }).error?.message === "The request failed safely.");
check("legacy failure fallback is visible without invented measurements", Boolean(chatFailureFields({}).error?.message) && chatFailureFields({}).meta === undefined);
check("legacy output-limit failure gets the known safe message", chatFailureFields({ code: event.code }).error?.message === event.message);

const restored = restoredMessageFields("", { ...event, status: "error", partial: true });
check("empty stored failure renders the same notice as live", restored.content === "" && restored.error?.message === live.error?.message);
check("stored failure restores usage and completion receipt", JSON.stringify(restored.meta) === JSON.stringify(live.meta));
check("stored failure retains identities for resync", restored.requestId === live.requestId && restored.messageId === live.messageId);
check("failure history is not mislabeled user-stopped", restored.stopped === false);
const restoredPartial = restoredMessageFields(partial, { ...event, status: "error", partial: true });
check("stored partial failure preserves both text and notice", restoredPartial.content === partial && restoredPartial.error?.message === event.message && restoredPartial.stopped === false);
const cancelled = restoredMessageFields(partial, { status: "cancelled", partial: true });
check("server cancellation is interrupted without falsely claiming user Stop", cancelled.interrupted === true && cancelled.stopped === false && cancelled.error === undefined);
const emptyCancelled = restoredMessageFields("", { status: "cancelled", completion_status: "incomplete", answer_delivered: false });
check("empty cancelled history retains interruption and incomplete receipt", emptyCancelled.interrupted === true && emptyCancelled.content === "" && emptyCancelled.meta?.completion_status === "incomplete" && emptyCancelled.stopped === false);
check("normal history is not turned into a failure", restoredMessageFields("Answer", { usage: event.usage }).error === undefined && restoredMessageFields("Answer").meta === undefined);

const corrected = messageUsage({ ...event, usage: { ...event.usage, completion_status: "evidence_observed", task_verified: true } });
check("final receipt overrides stale usage receipt", corrected?.completion_status === "incomplete" && corrected.task_verified === false);
check("normalizing does not mutate original usage", !("completion_status" in event.usage));
check("absent telemetry does not fabricate zero counters", messageUsage({}) === undefined);
check("direct canonical JSON error is recognized", failureEnvelope(event) === event);
check("nested HTTP error is recognized", failureEnvelope({ detail: event }) === event);
check("ordinary HTTP detail stays an HTTP failure", failureEnvelope({ detail: "Unauthorized" }) === undefined);
const claimed = { code: "project_claimed", message: "A background job is working in this project. Send your message when it finishes." };
check("a project a job holds is a refusal with the server's words", failureEnvelope({ detail: claimed }) === claimed);
check("non-object JSON does not become a chat failure", failureEnvelope(null) === undefined && failureEnvelope([]) === undefined);
const withHeld = restoredMessageFields("Ready.", {
  muraqabah: true,
  held: [{ id: "a".repeat(32), tool: "bash", reason: "" }, { id: 7, tool: "x" }],
});
check("held actions are restored for the approval card", withHeld.held?.length === 1 && withHeld.held[0].tool === "bash");
check("a message without held actions has none", restoredMessageFields("Hi", {}).held === undefined);
for (const code of ["document_unsupported", "document_scanned", "document_unreadable", "document_too_large", "document_busy", "attachments_too_large"]) {
  const refused = { code, message: "report.docx is a Word file, and MIZAN cannot read those yet." };
  check(`a document MIZAN cannot read (${code}) is a refusal with the server's words`, failureEnvelope({ detail: refused }) === refused);
}
const withDocuments = restoredMessageFields("Summarise this", {
  documents: [
    { id: "b".repeat(64), name: "invoice.pdf", kind: "pdf", chars: 120, cut: false },
    { id: "not-an-id", name: "x.txt", kind: "text" },
    { id: "c".repeat(64), name: 7 },
  ],
});
check("a message's documents come back by id and name, never their text",
  withDocuments.documents?.length === 1 && withDocuments.documents[0].name === "invoice.pdf"
  && withDocuments.documents[0].kind === "pdf" && !("text" in withDocuments.documents[0]));
check("a message without documents has none", restoredMessageFields("Hi", {}).documents === undefined);
const billed = messageUsage({ usage: { model: "m-1" }, billing: { scope: "last_provider_call", provider: "anthropic", cap_alert: "exceeded_100", input_tokens: 1000, estimated_cost_usd: 0.01, api_key: "secret" } });
check("billing cap alert survives normalization", billed?.billing?.cap_alert === "exceeded_100" && billed.billing.input_tokens === 1000);
check("billing unknown fields are dropped", billed?.billing !== undefined && !("api_key" in billed.billing));
check("billing with unknown scope is dropped, not shown", messageUsage({ billing: { scope: "turn_total", cap_alert: "exceeded_100" } }) === undefined);
check("billing with unknown cap state is dropped", messageUsage({ billing: { scope: "cap_check_only", cap_alert: "panic" } }) === undefined);
check("empty billing object fabricates nothing", messageUsage({ billing: {} }) === undefined);
check("raw usage.billing never survives unvalidated", messageUsage({ usage: { billing: { scope: "turn_total", cap_alert: "panic" } } }) === undefined);
const capOnly = messageUsage({ billing: { scope: "cap_check_only", cap_alert: "warning_80", input_tokens: 999 } });
check("cap_check_only drops usage numbers", capOnly?.billing?.cap_alert === "warning_80" && capOnly.billing.input_tokens === undefined);
console.log(`${checks} failure/history checks passed`);
