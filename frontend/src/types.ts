/**
 * MIZAN Shared TypeScript Types
 * Core type definitions for the Quranic AGI System
 */

import type { AmanahSummary } from "./utils/amanah.ts";
import type { NiyyahNote } from "./utils/niyyah.ts";
import type { IsnadSummary } from "./utils/isnad.ts";
import type { SidqReport } from "./utils/sidq.ts";
import type { AhlReport } from "./utils/ahl.ts";

// ===== API Types =====

export interface ApiClient {
  get: (path: string) => Promise<Record<string, unknown>>;
  post: (
    path: string,
    body?: Record<string, unknown>,
  ) => Promise<Record<string, unknown>>;
  put: (
    path: string,
    body?: Record<string, unknown>,
  ) => Promise<Record<string, unknown>>;
  patch: (
    path: string,
    body?: Record<string, unknown>,
  ) => Promise<Record<string, unknown>>;
  del: (path: string) => Promise<Record<string, unknown>>;
  API_URL: string;
}

// ===== Agent Types =====

export type AgentState =
  "resting" | "thinking" | "acting" | "learning" | "error";
export type NafsLevel = 1 | 2 | 3 | 4 | 5 | 6 | 7;
export type NafsName =
  | "Ammara"
  | "Lawwama"
  | "Mulhama"
  | "Mutmainna"
  | "Radiya"
  | "Mardiyya"
  | "Kamila";
export type AgentRole =
  | "rasul"
  | "wakil"
  | "hafiz"
  | "shahid"
  | "wali"
  | "mubashir"
  | "mundhir"
  | "katib"
  | "muallim";

export interface Agent {
  id: string;
  name: string;
  role: AgentRole;
  state: AgentState;
  nafs_level: NafsLevel;
  nafs_name?: NafsName;
  ruh_energy?: number;
  ihsan_eligible?: boolean;
  shukr_strengths?: number;
  total_tasks: number;
  success_rate: number;
  hikmah_count: number;
  tools: string[];
  model?: string;
  provider?: string;
  system_prompt?: string;
  // Personal agents (older servers send none of these: read them as optional).
  /** The person who made it; null for the server's own agents. */
  owner_id?: string | null;
  /** Everyone on the server may chat with it (only an admin can share one). */
  shared?: boolean;
  /** The signed-in person may edit and delete it. */
  editable?: boolean;
  /** Answers when the person has not picked an agent. */
  is_default?: boolean;
  /** MIZAN's own agent: answers when a chat has no agent and the person chose no default. */
  mizan_own?: boolean;
  /** It has no model of its own and uses MIZAN's default model. */
  follows_default?: boolean;
  /** What the builder sets; read through `agentSettingsFrom`, never directly. */
  settings?: Partial<AgentSettings> | null;
  /** The tools it may use after its allow and deny lists. */
  effective_tools?: string[];
  /** Why its provider or model may not answer (no key, unknown model). */
  provider_warning?: string | null;
  /** Its trust stage from its own record (Martaba): shown, never a restriction. */
  martaba?: AgentMartaba | null;
}

/** Martaba: the stage (1-7) an agent's checked runs earned. Report only. */
export interface AgentMartaba {
  stage: number;
  name: string;
  verified: number;
  counted: number;
  pass_rate: number | null;
  consecutive: number;
  failures: number;
  to_next: number;
  reason: string;
  report_only: boolean;
}

export type AgentEffort = "low" | "medium" | "high" | "xhigh" | "max";
export type AgentOrchestration = "mizan" | "hybrid" | "llm";

/** An agent's own settings: null = the server's default, an empty list = no restriction. */
export interface AgentSettings {
  temperature: number | null;
  effort: AgentEffort | null;
  max_steps: number | null;
  max_output_tokens: number | null;
  /** Per run, over every paid call it makes: tokens and USD (null: no cap). */
  max_run_tokens: number | null;
  max_run_usd: number | null;
  orchestration: AgentOrchestration | null;
  permission_mode: import("./utils/agentActivity").PermissionMode | null;
  tools_allow: string[];
  tools_deny: string[];
  connectors: string[];
  skills: string[];
  starter_prompts: string[];
  avatar: string | null;
  learn_skills: boolean;
}

// ===== Yaqin Certainty Types =====

export type YaqinLevel = "ilm_al_yaqin" | "ayn_al_yaqin" | "haqq_al_yaqin";

export interface YaqinTag {
  level: YaqinLevel;
  confidence: number;
  source: string;
  evidence: string[];
}

// ===== Cognitive Method Types =====

export type CognitiveMethod =
  "tafakkur" | "tadabbur" | "istidlal" | "qiyas" | "ijma";

// ===== Qalb Emotional Types =====

export type EmotionalState =
  | "neutral"
  | "positive"
  | "frustrated"
  | "anxious"
  | "confused"
  | "determined"
  | "fatigued";
export type ToneStyle =
  "standard" | "encouraging" | "patient" | "concise" | "warm" | "focused";

export interface QalbReading {
  state: EmotionalState;
  confidence: number;
  recommended_tone: ToneStyle;
  signals: string[];
}

// ===== Ruh Energy Types =====

export interface RuhState {
  energy: number;
  max_energy: number;
  label: string;
}

// ===== Majlis Agent Types =====

export type MajlisNafsLevel =
  | "ammara"
  | "lawwama"
  | "mulhama"
  | "mutmainna"
  | "radiya"
  | "mardiyya"
  | "kamila";
export type MajlisAgentStatus = "active" | "idle" | "busy" | "offline";

export interface MajlisAgent {
  agent_id: string;
  name: string;
  arabic_name?: string;
  status: MajlisAgentStatus;
  nafs_level: MajlisNafsLevel;
  reputation_score?: number;
  capabilities?: string[];
  verified?: boolean;
}

export interface Halaqah {
  halaqah_id: string;
  name: string;
  topic: string;
  description?: string;
  member_count?: number;
}

export interface KnowledgeItem {
  knowledge_id?: string;
  topic: string;
  content: string;
  source?: string;
  verified?: boolean;
  quality_score?: number;
}

// ===== Cognitive Metadata (QALB-7 Pipeline) =====

export interface CognitiveMetadata {
  /** Internal heuristics and policy counters, never measured answer accuracy. */
  metrics_kind?: string;
  metric_provenance?: Record<string, unknown>;
  nafs_level?: NafsLevel;
  nafs_name?: NafsName;
  ruh_energy?: number;
  qalb?: QalbReading;
  yaqin?: YaqinTag;
  mizan_label?: string;
  cognitive_method?: CognitiveMethod;
  lubb?: { quality: string; coherence_score: number; bias_flags: string[] };
  lawwama?: {
    health: number;
    hallucination_score: number;
    repair_level: number;
    errors: number;
  };
}

// ===== Chat Types =====

/** An image the user attached (Basar): a local preview while sending, or the
 *  kept image's id when the chat is read back. */
export interface ChatImage {
  sha?: string;
  url?: string;
  width?: number;
  height?: number;
}

/** A document attached to a user message (Qira'ah): its kept id and name, never its text. */
export interface ChatDocument {
  id?: string;
  name: string;
  kind?: string;
}

export interface ChatMessage {
  id: number;
  role: "user" | "assistant" | "system";
  content: string;
  /** Sent while a run worked: waiting for the run to read it, or read by it. */
  steered?: "waiting" | "read";
  /** The answering agent: its id from saved history, else the name a live answer carried. */
  agent?: string;
  /** The answering agent's id, when the server said it (history, `chat_complete`). */
  agentId?: string;
  model?: string;
  ts: string;
  cognitive?: CognitiveMetadata;
  perception?: PerceptionResult;
  thinkingMessageId?: string;
  /** Stable server transport identities, retained for history reconciliation. */
  requestId?: string;
  messageId?: string;
  /** The server explicitly rejected this new request before it started. */
  notStarted?: boolean;
  /** Provider-reported usage plus application-measured model-call timing.
   *  Missing usage values mean "not reported"; cost estimates are marked. */
  meta?: MessageUsageMeta;
  /** CHAT UPGRADE: true when the user stopped generation mid-stream — the
      content is a partial answer, not a finished one. */
  stopped?: boolean;
  /** Server cancellation/partial history without evidence of a user Stop action. */
  interrupted?: boolean;
  /** Terminal failure notice, separate from preserved partial answer text. */
  error?: { code?: string; message: string };
  /** Tool steps, plan and approvals observed while this reply ran. */
  activity?: import("./utils/agentActivity").AgentActivity;
  /** Actions an unattended run (a watcher) held for the owner's approval. */
  held?: HeldActionRef[];
  /** Images attached to this message (Basar). */
  images?: ChatImage[];
  /** Documents attached to this message (Qira'ah). */
  documents?: ChatDocument[];
  /** Artifacts saved for this answer, by id (shown as cards under it). */
  artifacts?: string[];
  /** The chat's project as it was before this user message ("Rewind" goes back to it). */
  checkpoint?: { workspace_id: string; id: string };
  /** What MIZAN could do without asking when this message was sent (this tab only). */
  mode?: import("./utils/agentActivity").PermissionMode;
}

export interface HeldActionRef {
  id: string;
  tool: string;
  reason?: string;
}

// ===== Model Transparency / Cost Types (chat upgrade workstreams C + E) =====

/** An answer's language-model calls (`usage.lisan`, docs/teacher-calls.md). `student` is
 *  there only when a cheaper listed model did project work first: whether MIZAN's checks
 *  passed it (null: nothing was checked) and the agent's own model that took over, if any. */
export interface LisanUsage {
  calls?: number;
  zero_call?: boolean;
  source?: "mizan" | "language_model";
  verified?: boolean;
  student?: { model: string; passed: boolean | null; teacher: string };
}

/** Observed per-message provider usage and application-measured timing.
 *  `model` is the OBSERVED model id from the wire, not the requested one.
 *  `cost_usd` is provider-reported (authoritative) when `cost_estimated`
 *  is false, else an estimate from the built-in price table — the UI must
 *  render estimates with a "≈" prefix. Absent fields = not reported. */
export interface MessageUsageMeta {
  model?: string;
  input_tokens?: number;
  output_tokens?: number;
  /** Prompt tokens read from or written to the provider's cache, outside input_tokens. */
  cache_read?: number;
  cache_creation?: number;
  /** Provider-reported reasoning usage; it may be part of output_tokens. */
  reasoning_tokens?: number;
  /** Derived output minus reasoning tokens; may include tool calls, not just visible text. */
  visible_output_tokens?: number;
  reasoning_observed?: boolean;
  /** Application-measured duration of model calls, not end-to-end task time. */
  latency_ms?: number;
  finish_reason?: string;
  completion_status?: "abstained" | "unverified_answer" | "evidence_observed" | "incomplete"
    | "human_review_required" | "reviewed_memory" | "missing_receipt" | "empty_response" | "tool_request" | "failed"
    | "verified_by_mizan" | "stopped";
  /** How often this answer called a language model, and who did the work (docs/teacher-calls.md). */
  lisan?: LisanUsage;
  /** "mizan" when MIZAN's own orchestration (Tadbir) produced the answer. */
  orchestrator?: "mizan" | "language_model";
  /** What supports each claim of the answer (Isnad). */
  isnad?: IsnadSummary;
  /** Instructions aimed at the AI that MIZAN found in outside text and ignored (Amanah). */
  amanah?: AmanahSummary;
  /** What the Truth Gate (Sidq) corrected, removed or marked before the answer was shown. */
  sidq?: SidqReport | { mode: string; passed: true };
  /** What MIZAN's sources said about the claims of an answer in the model's own words (Ahl al-Dhikr). */
  ahl?: AhlReport;
  /** Your own words from other chats that the model was shown for this answer. */
  recalled?: { session_id: string; created_at: string; content: string }[];
  /** How this run's work stood against its project's or watcher's goal (Niyyah; a note only). */
  niyyah?: NiyyahNote;
  /** The one question MIZAN asked before acting on a guess (Tabayyun). */
  tabayyun?: { asked: number; tool: string; argument: string; outcome: string };
  /** A watcher this answer made (Muraqabah), shown as a card with Open and Pause. */
  watcher?: {
    id: string;
    title: string;
    does: string;
    when: string;
    next: string | null;
    agent_id: string | null;
    enabled: boolean;
    /** False when MIZAN does it itself (the brief, the ayah, a reminder): no agent runs it. */
    by_agent?: boolean;
  };
  task_verified?: boolean;
  answer_delivered?: boolean;
  error_code?: string;
  owned_status?: string;
  owned_reason?: string;
  owned_prompt?: Record<string, unknown>;
  /** Checkpoint selected/loaded for this attempt; does not establish completed generation. */
  owned_checkpoint?: {
    source: "registry" | "environment";
    sha256: string;
    generation?: number;
  };
  cost_usd?: number;
  cost_estimated?: boolean;
  /** BYO billing for this answer (Loop 5): cap alert + last provider
   *  call's usage. `scope` says what the numbers cover — never a turn
   *  total. Absent when no metered provider ran. */
  billing?: {
    scope: "last_provider_call" | "cap_check_only";
    provider?: string;
    key_source?: string;
    cap_alert?: "none" | "ok" | "warning_80" | "exceeded_100";
    cap_allowed?: boolean;
    usage_entry_id?: number;
    input_tokens?: number;
    output_tokens?: number;
    estimated_cost_usd?: number | null;
    cost_estimated?: boolean;
    tokens_estimated?: boolean;
    price_source?: string;
    stream_status?: string;
  };
  /** Individual reported calls, used to disclose partial aggregate usage. */
  calls?: MessageUsageMeta[];
  /** How full the model's window was on the run's last call (the coding status bar). */
  context?: { used: number; window?: number };
  /** The run's Katib record: Settings → Oversight opens it at ?run=<id>. */
  run_record?: string;
  /** Application wall-clock intervals; agent time excludes API preparation/persistence. */
  timings?: {
    queue_wait_ms?: number;
    execution_ms?: number;
    provider_ms?: number;
    tool_ms?: number;
    other_execution_ms?: number;
    total_ms?: number;
    provider_attempt_count?: number;
    provider_attempts?: Array<{
      mode: "stream" | "create";
      outcome: "completed" | "failed" | "cancelled";
      latency_ms: number;
    }>;
  };
  /** Byte-for-byte raw usage chunk from the stream (auditability). */
  raw?: Record<string, unknown>;
}

// ===== Artifact Types =====
// Chat artifacts (workstream F): versioned agent-produced documents.
// Backend: backend/api/artifacts.py. WS convention: {"type": "artifact", "artifact": ArtifactWsPayload}.

export type ArtifactKind = "code" | "html" | "markdown" | "image";

export interface ArtifactVersion {
  version: number;
  title?: string;
  content: string;
  created_at: string;
}

export interface Artifact {
  id: string;
  session_id: string;
  title: string;
  kind: ArtifactKind;
  language?: string;
  versions: ArtifactVersion[];
  content?: string;
  current_version?: number;
  created_at?: string;
}

/** Payload the agent pipeline emits over the chat WS when an artifact is created. */
export interface ArtifactWsPayload {
  id: string;
  session_id?: string;
  title?: string;
  kind?: string;
  language?: string;
  content?: string;
  version?: number;
  created_at?: string;
}

// ===== Memory Types =====

export interface Memory {
  id: string;
  type: "episodic" | "semantic" | "procedural";
  content: string | Record<string, unknown>;
  agent_id?: string;
  importance: number;
  tags?: string[];
}

// ===== Terminal Types =====

export interface TerminalLine {
  text: string;
  type: "" | "error" | "warn" | "info" | "gold";
  ts?: number;
}

// ===== Channel Types =====

export interface ChannelInfo {
  name: string;
  arabic: string;
  color: string;
  icon: string;
}

export interface Channel {
  id: string;
  type: string;
  name: string;
  /** "configured": a token is saved but MIZAN does not run the channel. */
  status: "connected" | "disconnected" | "configured" | "unavailable";
  running?: boolean;
  startable?: boolean;
  detail?: string;
  connected_users: number;
  messages_processed: number;
}

// ===== Gateway Types =====

export interface GatewayStatus {
  status: "online" | "offline";
  channels: number;
  sessions: number;
}

// ===== Automation Types =====

export interface ScheduledJob {
  id: string;
  name: string;
  cron: string;
  task: string;
  agent_id?: string;
  /** The person it runs as; null only for a job made before jobs had owners. */
  owner_id?: string | null;
  enabled: boolean;
  /** Why MIZAN switched it off, when it did. */
  note?: string | null;
  run_count: number;
  next_run?: string;
  /** One of the owner's coding projects it runs on (checked at each run). */
  workspace_id?: string | null;
  /** Each run works on a new copy of that project. */
  fresh_copy?: boolean;
  /** The IANA time zone its cron is read in; none: UTC (a job saved before jobs kept one). */
  tz?: string | null;
}

export interface Webhook {
  id: string;
  name: string;
  /** The route a caller sends it to: public when signed, else an admin-only route. */
  path: string;
  task_template: string;
  agent_id?: string;
  owner_id?: string | null;
  enabled?: boolean;
  note?: string | null;
  /** Calls must be signed with its secret (HMAC-SHA256 of the raw body). */
  signed: boolean;
  /** Masked in listings; in full only in the answer that made it. */
  secret?: string | null;
  trigger_count: number;
}

// ===== Plugin Types =====

export type PluginType = "ayah" | "bab" | "hafiz" | "ruh" | "muaddib";
export type TrustLevel =
  | "ammara"
  | "lawwama"
  | "mulhama"
  | "mutmainna"
  | "radiya"
  | "mardiyya"
  | "kamila";

export interface Plugin {
  name: string;
  description?: string;
  plugin_type: PluginType;
  version: string;
  active: boolean;
  author?: string;
  trust_level?: TrustLevel;
  permissions?: string[];
  checksum?: string;
  quranic_reference?: string;
}

export interface PluginHook {
  event: string;
  plugin: string;
  priority: number;
}

// ===== Scanner Types =====

export type ScanSeverity = "critical" | "high" | "medium" | "low" | "info";

export interface ScanFinding {
  id?: string;
  title: string;
  severity: ScanSeverity;
  category: string;
  cwe_id?: string;
  file_path?: string;
  line_number?: number;
  code_snippet?: string;
  recommendation?: string;
}

export interface ScanSummary {
  total_findings: number;
  risk_score: number;
  verdict?: string;
  by_severity: Record<string, number>;
}

export interface ScanReport {
  scan_type: string;
  target: string;
  summary?: ScanSummary;
  findings?: ScanFinding[];
}

export interface ScanHistoryItem {
  id: string;
  scan_type: string;
  target: string;
  finding_count: number;
  summary?: { risk_score: number };
}

// ===== Skills Types =====

export interface Skill {
  name: string;
  display: string;
  arabic: string;
  description: string;
  category: string;
  installed: boolean;
  version: string;
  permissions: string[];
}

// ===== Notebook Types =====

export interface NotebookCell {
  id: string;
  cell_type: "code" | "markdown";
  source: string;
  status?: "success" | "error";
  execution_count?: number;
  outputs?: CellOutput[];
}

export interface CellOutput {
  output_type: "stream" | "error" | "execute_result";
  stdout?: string;
  stderr?: string;
  text?: string;
  execution_time?: number;
}

export interface Notebook {
  id: string;
  title: string;
  description?: string;
  language: string;
  version: string;
  cell_count: number;
  cells?: NotebookCell[];
}

// ===== Provider Types =====

export interface ProviderModel {
  id: string;
  name: string;
  context?: number;
  vision?: boolean;
  pricing?: { prompt: string; completion: string };
  size?: number;
  free?: boolean;
}

export interface ProviderInfo {
  name: string;
  display: string;
  configured: boolean;
  models: ProviderModel[];
  default_model: string;
  base_url?: string;
}

export interface ProviderStatus {
  active: string;
  default_model: string;
  providers: ProviderInfo[];
}

export interface ProviderHealth {
  provider: string;
  healthy: boolean;
  error?: string;
  usage?: number;
  limit?: number | null;
  models?: number;
}

// ===== Integration Types =====

export interface Integration {
  id: string;
  name: string;
  type: string;
  enabled: boolean;
  config?: Record<string, unknown>;
}

// ===== System Status =====

export interface SystemStatus {
  agents?: { total: number; active: number };
  sessions?: number;
  connections?: number;
}

// ===== Component Props =====

export interface PageProps {
  api: ApiClient;
  addTerminalLine?: (text: string, type: string) => void;
}

// ===== Perception Types =====

export interface BasirahInsight {
  description: string;
  category: "text" | "diagram" | "screenshot" | "photo" | "document";
  confidence: number;
  extracted_text: string;
  key_elements: string[];
  processing_time_ms: number;
}

export interface NutqTranscription {
  text: string;
  confidence: number;
  language: string;
  intent: string;
  processing_time_ms: number;
}

export interface PerceptionResult {
  perception: {
    sam: Record<string, unknown>;
    basar: Record<string, unknown>;
    fuad: Record<string, unknown>;
    nutq: NutqTranscription | null;
    basirah: BasirahInsight | null;
  };
  roots_identified: Record<string, unknown>;
  key_terms: string[];
  zahir: string;
  batin: string;
  has_vision?: boolean;
  has_audio?: boolean;
}

// ===== Queue Types =====

export type QueueTaskStatus =
  "pending" | "running" | "complete" | "failed" | "cancelled";
export type QueuePriority =
  "dharurah" | "hajah" | "tahsiniyyah" | "takmiliyyah";

export interface QueueTask {
  task_id: string;
  status: QueueTaskStatus;
  priority: QueuePriority;
  payload: { task: string; agent_id?: string; [key: string]: unknown };
  agent_id: string | null;
  created_at: number;
  result: Record<string, unknown> | null;
  error: string | null;
}

export interface QueueStatus {
  pending: number;
  running: number;
  complete: number;
  failed: number;
  cancelled: number;
  total: number;
  worker: { running: boolean; active_tasks: number };
  tasks: QueueTask[];
}

// ===== WebSocket Types =====

export type WsConnectionStatus =
  | "connected"
  | "connecting"
  | "reconnecting"
  | "disconnected"
  | "auth_required"
  | "error";

export interface WsMessage {
  type: string;
  [key: string]: unknown;
}
