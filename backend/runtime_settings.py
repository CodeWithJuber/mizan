"""Administrator-managed runtime settings.

Every operator setting MIZAN reads from the environment can also be changed by
an administrator in the UI. Saved values live in
``$MIZAN_DATA_DIR/runtime_settings.json`` (API keys and tokens sealed with the
data key) and are applied to the process environment at startup, before
modules read them, and immediately when saved. A saved value wins over the
server's ``.env``; resetting it restores the server's own value.

``apply`` says when a change takes effect:

- ``live``: the next request reads it.
- ``provider``: the active model is rebuilt for every agent right away.
- ``restart``: read once at startup; the UI shows "restart required".
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import threading
import time
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

Kind = Literal["text", "int", "float", "bool", "choice", "secret", "url"]
Apply = Literal["live", "provider", "restart"]


@dataclass(frozen=True)
class Setting:
    key: str
    group: str
    label: str
    kind: Kind
    description: str
    default: str = ""
    choices: tuple[str, ...] = ()
    minimum: float | None = None
    maximum: float | None = None
    apply: Apply = "live"
    allow_empty: bool = True


_PROVIDERS = (
    "auto",
    "anthropic",
    "openrouter",
    "openai",
    "ollama",
    "ruh",
    "ruh-remote",
    "qwen3",
    "mizan-hybrid",
    "mizan-owned",
    "mizan-minimind",
    "xai",
    "meta",
    "gemini",
    "llamacpp",
    "vllm",
    "lmstudio",
)
_BOOL = ("true", "false")
_LOCAL_RUNTIME_URLS = frozenset({"LLAMACPP_URL", "VLLM_URL", "LMSTUDIO_URL"})
# An amount, or the word off: a text box, since a number box cannot hold the word.
_AMOUNT_OR_OFF = frozenset({"MIZAN_BUDGET_ALL_DAILY_USD"})


def _check_model_routes(text: str) -> None:
    from api import model_routing  # lazy: the registry stays stdlib-only at import

    model_routing.parse(text)


# Settings whose text is structured: a value that does not parse is refused on save.
_STRUCTURED = {
    "MIZAN_MODEL_ROUTES": _check_model_routes,
}

SETTINGS: tuple[Setting, ...] = (
    # ── Orchestration ──
    Setting("MIZAN_ORCHESTRATION", "Model", "Who directs the work", "choice",
            "hybrid: MIZAN's own recipes (Quran, hadith, computing, dates, projects) run as "
            "before, and everything else, a connected tool or a request of several steps, goes "
            "to the model-driven agent loop, which chains tools itself. mizan: MIZAN's own "
            "architecture (Tadbir) plans, runs every tool and verifies; the language model "
            "only writes words and code and never controls a tool. llm: the model drives the "
            "agent loop. Each agent may choose its own. strict is the former name of mizan.",
            "hybrid", ("mizan", "hybrid", "strict", "llm")),
    Setting("MIZAN_DEFAULT_PERMISSION_MODE", "Agents", "Default permission mode", "choice",
            "What a chat does before an action when it sends no mode of its own (and its agent "
            "has none): auto runs every permitted tool, auto_edits asks before commands and "
            "outside changes, ask asks before every change, plan only reads.",
            "ask", ("auto", "auto_edits", "ask", "plan")),
    Setting("MIZAN_APPROVAL_FAST_ALLOW_SECONDS", "Agents", "Quick Allow (seconds)", "float",
            "An Allow given within this many seconds of the card appearing counts as a quick "
            "one toward the approval-fatigue hint.", "3.0", (), 0.5, 60),
    Setting("MIZAN_APPROVAL_FATIGUE_STREAK", "Agents", "Quick Allows before the fatigue hint",
            "int", "How many quick Allows in a row before the card says the person may be "
            "approving without reading.", "10", (), 2, 1000),
    Setting("MIZAN_MODEL_ROUTES", "Model", "Model routes (JSON)", "text",
            "Which model answers a chat that names none, as a JSON list of routes tried in "
            "order: [{\"when\": {\"modes\": [\"ask\"], \"providers\": [\"anthropic\"], "
            "\"max_chars\": 400}, \"model\": \"claude-haiku-5-5\"}]. Every condition is "
            "optional; the first route whose conditions all hold wins. Empty: no routing, the "
            "agent's own model answers (docs/admin-settings.md).", ""),
    Setting("MIZAN_ALWAYS_ASK_TOOLS", "Agents", "Tools that always ask", "text",
            "Comma-separated tool names that wait for a person in every permission mode (and "
            "are held when no one is watching), for example shahid_submit. Empty: the chat's "
            "permission mode decides for every tool.", ""),
    Setting("OTEL_EXPORTER_OTLP_ENDPOINT", "Agents", "Traces: OTLP endpoint", "url",
            "An OpenTelemetry collector (OTLP/HTTP), e.g. http://collector:4318. Empty: "
            "nothing is exported.", "", apply="restart"),
    Setting("OTEL_EXPORTER_OTLP_HEADERS", "Agents", "Traces: OTLP headers", "secret",
            "Headers for the collector, e.g. Authorization=Bearer …", "", apply="restart"),
    Setting("MIZAN_OTEL_CONTENT", "Agents", "Traces: include the request", "bool",
            "Send each run's request (first 1,000 characters, secrets covered). Off: no "
            "words leave.", "false", ("true", "false")),
    Setting("MIZAN_DUAL_CONTROL_TOOLS", "Agents", "Tools two people must allow", "text",
            "Comma-separated tool names that run only after their owner AND a different "
            "administrator allow them (Settings → Oversight). Empty: none.", ""),
    Setting("MIZAN_TABAYYUN", "Agents", "Ask before guessing (Tabayyun)", "choice",
            "ask: before an action the model chose changes something, for a request MIZAN did "
            "not read decisively, MIZAN asks one question when a reference the action needs (an "
            "address, a link, an id, a number, a date) is not in the person's words or in what "
            "the run saw; a run no one is watching holds the action instead. Reads are never "
            "asked about. off never asks (docs/tabayyun.md).",
            "ask", ("ask", "off")),
    Setting("MIZAN_WARA", "Agents", "Package check before installs (Wara')", "choice",
            "on: before a command installs a package from PyPI or npm, MIZAN asks the "
            "package's registry whether it exists and how old it is, OSV whether it is "
            "listed as malicious, and compares its name with popular packages. A name no "
            "registry has, or a malicious one, is refused; a new package one slip from a "
            "popular name asks a person, in every permission mode. A registry that cannot "
            "be reached never blocks an install. off checks nothing.",
            "on", ("on", "off")),
    # ── The agent loop's harness nudges (agents/harness.py, docs/harness.md): notes for
    # the model, never blocks.
    Setting("MIZAN_PRECOMPLETION", "Agents", "Check before finishing (PreCompletion)", "choice",
            "on: once per run, when the model gives its final answer after a tool that writes "
            "or runs something, MIZAN withdraws that draft for one turn in which the model "
            "re-reads the request, checks each part against what the tools returned, runs the "
            "project's tests if it changed code, and then answers. Never for read-only or "
            "conversational runs, never twice, never at the step budget. off: the first final "
            "answer is kept.",
            "on", ("on", "off")),
    Setting("MIZAN_EDIT_LOOP", "Agents", "Note on repeated edits of one file", "choice",
            "on: the 4th, 8th, … successful edit of the same file in one run carries a note "
            "to reconsider the approach instead of making another small variation. Nothing "
            "is blocked. off: no note.",
            "on", ("on", "off")),
    Setting("MIZAN_BUDGET_WARNINGS", "Agents", "Budget warnings in a run", "choice",
            "on: when a run has used 50%, 75% and 90% of its step budget or of its time "
            "(MIZAN_CHAT_RUN_SECONDS), the model is told once each how many steps and "
            "minutes are left and to finish and verify the required work. off: no warning.",
            "on", ("on", "off")),
    Setting("MIZAN_EFFORT_SANDWICH", "Agents", "More effort to plan and verify", "choice",
            "on: on Claude models, the first model call of a run (planning) and the call "
            "after the PreCompletion checklist (verification) use one effort level above the "
            "run's own (MIZAN_CHAT_EFFORT or the agent's effort), clamped to what the model "
            "supports; the tool turns between use the run's own. off: one level throughout.",
            "on", ("on", "off")),
    Setting("MIZAN_BUILD_VERIFY", "Agents", "Build and verify guidance", "choice",
            "on: a run on a project is told, in its system prompt, to plan and look first, "
            "write tests where none exist, run them and compare the result with the request, "
            "then fix; and that its work is checked by running it, with the request's exact "
            "paths and names. off: no guidance.",
            "on", ("on", "off")),
    Setting("MIZAN_LOCAL_CONTEXT", "Agents", "Project context at the start (LocalContext)",
            "choice",
            "on: a run on a project starts with one data block: the project's files to depth "
            "2, its manifests (package.json scripts, pyproject sections, requirements), the "
            "test command they imply and which tools its sandbox has (probed once per project "
            "session). off: the model looks for itself.",
            "on", ("on", "off")),
    Setting("MIZAN_EDIT_DIAGNOSTICS", "Agents", "Diagnostics after an edit", "choice",
            "on: after a successful edit or write of a Python, JavaScript or TypeScript file, "
            "MIZAN runs a fast check of that file in the project's sandbox (ruff, node "
            "--check, tsc with a tsconfig.json), at most 10 seconds, and adds the first 30 "
            "lines to the result. Skipped when the tool or the runner is missing. off: none.",
            "on", ("on", "off")),
    Setting("MIZAN_RESULT_OFFLOAD", "Agents", "Keep shortened tool results whole", "choice",
            "on: when a long run's older tool results are shortened to excerpts to fit the "
            "model's window, each excerpt names a ref and the read-only read_result tool "
            "returns the whole result (found through tool discovery). off: excerpts only.",
            "on", ("on", "off")),
    Setting("MIZAN_TOOL_CALLS_PER_MINUTE", "Agents", "Tool calls per minute", "int",
            "How often one agent may call the same tool per minute.", "120", (), 1, 10000),
    Setting("MIZAN_CHAT_PER_MINUTE", "Agents", "Chat messages per minute", "int",
            "Messages each signed-in user may send per minute (each may start model work).",
            "60", (), 1, 10000),
    Setting("MIZAN_DEBUG_MODE", "Model", "Debug mode (base model vs MIZAN)", "choice",
            "Who may send one message to the base model alone and to MIZAN side by side, with "
            "MIZAN's full trace: admins, every signed-in user, or no one. A comparison runs "
            "the model twice.",
            "admins", ("admins", "users", "off")),
    Setting("MIZAN_IMTIHAN_CONCURRENCY", "Model", "AGI test tasks at once", "int",
            "How many AGI test tasks run at the same time (each runs both arms). Chats are "
            "never queued behind a run: every run of an agent works on its own copy.",
            "4", minimum=1, maximum=8),
    Setting("MIZAN_QUEUE_CONCURRENCY", "Model", "Queued tasks at once", "int",
            "How many background tasks of the task queue run at the same time (each one a "
            "full agent run, some on a coding project). Read when MIZAN starts.",
            "3", minimum=1, maximum=8, apply="restart"),
    Setting("MIZAN_WORKSPACE_MAX_PROJECTS", "Model", "Projects per user", "int",
            "How many coding projects each user may keep. The Scratch project MIZAN runs "
            "chat code in and AGI test projects never count.",
            "10", minimum=1, maximum=200),
    Setting("MIZAN_WORKSPACE_AGENT", "Model", "Coding beyond MIZAN's recipes", "choice",
            "on: in a chat someone is reading, a coding request MIZAN's own recipes cannot "
            "build (a React or Next.js app, a server, a project with package.json) is given "
            "to the language model with the project's workspace tools only, each change "
            "asked or allowed by the chat's permission mode; MIZAN then checks the changed "
            "files and reports what it found. off: such requests are answered in words.",
            "on", ("on", "off")),
    Setting("MIZAN_TALIM", "Model", "Taught examples (Ta'lim)", "choice",
            "on: the examples administrators taught in Developer → Teach MIZAN (each batch "
            "kept only if it did not make MIZAN worse) are part of how MIZAN understands "
            "messages. off: they are set aside, and MIZAN reads messages with its shipped "
            "seeds only.",
            "on", ("on", "off"), apply="restart"),
    Setting("MIZAN_MUHASABA", "Model", "Self-review (Muhasaba)", "choice",
            "Once a day MIZAN re-checks the answers the model gave in words: arithmetic and "
            "quoted Quran or hadith text. Where it proves one wrong it posts a correction in "
            "that chat. Users can stop it with the chat preference muhasaba: off.",
            "on", ("on", "off")),
    Setting("MIZAN_TRUTH_GATE", "Model", "Truth Gate (Sidq)", "choice",
            "Before an answer is shown MIZAN checks what it can prove: arithmetic, quoted "
            "Quran and hadith text, actions claimed with no receipt, and links it never "
            "found. strict corrects or removes what is wrong, flag only marks it, off skips "
            "the check.",
            "strict", ("strict", "flag", "off")),
    Setting("MIZAN_AHL_DHIKR", "Model", "Ask sources (Ahl al-Dhikr)", "choice",
            "When a question asks about the world and the answer is in the language model's "
            "own words, MIZAN asks its sources about each claim before the answer is shown "
            "(what it settled before, Wikipedia, a web search) and shows what they say. What "
            "a source settles is kept, so the same claim comes from memory next time.",
            "on", ("on", "off")),
    Setting("MIZAN_CONTACT", "Model", "Contact for sources", "text",
            "How the sites MIZAN reads (Wikipedia and others) can reach this server's "
            "operator, sent in MIZAN's User-Agent as their policies ask, for example an "
            "email address. Empty sends only the project's address.",
            ""),
    Setting("MIZAN_IQTIBAS", "Model", "Quran quotes (Iqtibas)", "choice",
            "A message that is the Quran's own words (\"light upon light\") counts as a "
            "request to find the ayah, weighed by how unusual those words are in ordinary "
            "speech, so greetings and dhikr stay conversation. Reads the Quran texts Fihris "
            "downloads.",
            "on", ("on", "off")),
    Setting("MIZAN_AMANAH", "Model", "Injection check (Amanah)", "choice",
            "Outside text (pages, files, tool results, pasted text) is checked for "
            "instructions aimed at the AI. evidence adds a model trained on licensed "
            "prompt-injection datasets to the patterns; rules uses the patterns alone.",
            "evidence", ("evidence", "rules")),
    Setting("MIZAN_AUTOMATION_MAX_JOBS", "Model", "Scheduled jobs per person", "int",
            "How many scheduled jobs (Tasks → Schedules) each person may keep. Each "
            "runs as its owner, under their spending limit.",
            "20", minimum=1, maximum=500),
    Setting("MIZAN_AUTOMATION_MIN_INTERVAL_MINUTES", "Model", "Least time between runs", "int",
            "The fewest minutes between two runs of one person's scheduled job, checked when "
            "it is saved and again at each run, so raising it holds jobs saved before "
            "(administrators' jobs are not held to it). 60 is at most once an hour.",
            "60", minimum=1, maximum=1440),
    Setting("MIZAN_AUTOMATION_RUNS_PER_PERSON", "Model", "Scheduled runs at once per person",
            "int",
            "How many of one person's scheduled jobs run at the same time; the rest wait "
            "their turn while other people's jobs go ahead.",
            "2", minimum=1, maximum=8),
    Setting("MIZAN_AUTOMATION_RUNS_AT_ONCE", "Model", "Scheduled runs at once", "int",
            "How many scheduled jobs run at the same time on this server.",
            "4", minimum=1, maximum=32),
    Setting("MIZAN_MURAQABAH", "Model", "Watchers (Muraqabah)", "choice",
            "Each user's watchers run on schedule (daily, around prayers, on Hijri days, or "
            "when a page changes), quiet during salah, within a daily attention budget.",
            "on", ("on", "off")),
    Setting("MIZAN_TADHKIR_FIT", "Model", "Memory strength fit (Tadhkir)", "choice",
            "While MIZAN rests it fits how fast each memory database forgets (FSRS) on its "
            "own review log and tests the fit on later reviews. shadow reports a fit that "
            "passes without using it, because the log's repeat grades come from the "
            "parameters in use; apply adopts it.",
            "shadow", ("shadow", "apply")),
    Setting("MIZAN_RUH_READER", "Model", "Own language reader (Ruh reader)", "choice",
            "MIZAN's own small language model reads each message beside Lughah as a second "
            "opinion on its language. shadow computes and logs it without changing the "
            "decision; on weighs it in only after it beat Lughah on held-out seeds; off "
            "never loads it. Trained with python -m tadbir.ruh_reader --train.",
            "shadow", ("off", "shadow", "on")),
    Setting("MIZAN_TADRIB", "Model", "Learning while working (Tadrib)", "choice",
            "on: each message of a person who switched training on becomes a lesson that "
            "MIZAN's own language reader learns within seconds, where Lughah and the reader "
            "read the same language; one in five is held out as test, every lesson is listed "
            "and can be taken back, and the night consolidates the day. off keeps no lessons. "
            "Off by default: three pre-registered tests found no measurable gain (docs/tadrib.md).",
            "off", ("on", "off")),
    Setting("MIZAN_EPISODIC", "Model", "Episodic memory (shadow)", "choice",
            "shadow: each statement of a person whose learning is on is kept as a weak "
            "episode in their own memory, and an earlier episode that comes up again is "
            "strengthened; kept and counted, never used in answers yet, erased with its chat "
            "(Mahw). Never pasted text, an injection or scripture. off keeps nothing "
            "(docs/episodic-memory.md).",
            "shadow", ("shadow", "off")),
    Setting("MIZAN_TAHIYYA", "Model", "Return a salam (Tahiyya)", "choice",
            "on: a message that is a salam and nothing else is answered by MIZAN with the "
            "fuller greeting (4:86), with no model call; a salam with a request, a returned "
            "salam or a question about the salam goes on as usual. Measured before it was "
            "turned on (docs/fahm.md, \"Salam (4:86)\"). off sends every greeting to the model.",
            "on", ("on", "off")),
    Setting("MIZAN_HARNESS_EVOLUTION", "Model", "Instruction renewal (Tajdid)", "choice",
            "After repeated failures MIZAN asks the model to rewrite one of its code "
            "instructions, tries the new version on part of the work, and keeps it only when "
            "MIZAN's own checks show it is better.",
            "on", ("on", "off")),
    Setting("MIZAN_REPLAY", "Model", "Replay of verified runs (Athar)", "choice",
            "on: a request repeated in the same form (a watcher's task, the same question "
            "with other numbers) is answered by running the tool steps of the earlier "
            "verified runs again, with no model call, but only when every argument has a "
            "known source and an anytime-valid bound on how often the steps were right "
            "clears the cost-derived bar; a step that sends, pays, deletes or uses a "
            "connector tool that is not read-only is never replayed. off always asks the "
            "model (docs/automatic-learning.md).",
            "on", ("on", "off")),
    Setting("MIZAN_SKILL_REPLAY", "Model", "Replay of skills you recorded (Tadwin)", "choice",
            "on: a request that asks for a skill the person recorded from a run and saved, "
            "and gives every input, runs its recorded steps again with no model call; every "
            "step that changes something asks the person first, in every mode, and a failing "
            "step hands the rest to the model with the skill active. off: the skill is only "
            "activated for the model to follow (docs/skill-recorder.md).",
            "on", ("on", "off")),
    Setting("MIZAN_TADQIQ", "Model", "Audit of MIZAN's own answers (Tadqiq)", "choice",
            "on: a random sample of the answers MIZAN gave with no model call is asked of the "
            "model afterwards, in the background, without showing it MIZAN's answer, and the "
            "two are compared. Each family of requests has a monitor that warns "
            "administrators when disagreement rises above its baseline.",
            "on", ("on", "off")),
    Setting("MIZAN_AUDIT_RATE", "Model", "Share of answers audited (Tadqiq)", "float",
            "The probability that an answer MIZAN gave with no model call is audited. The "
            "owner approved 0.02 to 0.05, so a value from the server's environment is held "
            "there; a value saved here may be anything from 0 (no audits) to 1. Each audit "
            "is one model call charged to the person whose answer it checks.",
            "0.03", (), 0, 1),
    Setting("DEEP_RESEARCH_MAX_COST_USD", "Model", "Deep research: cost cap per run (USD)", "float",
            "Once one Deep research run has spent this much (Iqtisad's settled cost of its plan "
            "and sub-agents), no further sub-agent starts and the answer is written from the "
            "reports it has. Each person's own spending limits still apply on top.",
            "0.50", minimum=0, maximum=20),
    Setting("MIZAN_BUDGET_DAILY_USD", "Model", "Daily spending limit per user (USD)", "float",
            "Hard limit on what each user's model calls may cost per local day. Every call is "
            "checked before it is sent and its answer length capped to what is left, so no "
            "call can overspend. Administrators are not limited unless you set a limit for "
            "them; users can lower their own. Empty: the built-in limit of $1 a day applies "
            "to everyone who is not an administrator (switch it off below).", "", minimum=0),
    Setting("MIZAN_SIGNUP", "Security", "Who may sign up", "choice",
            "open: anyone may create an account on the sign-in page. invite: sign-up needs a "
            "one-time invite code an administrator made (Settings → Developer → Security). "
            "closed: nobody may sign up; administrators add people.",
            "open", ("open", "invite", "closed")),
    Setting("MIZAN_BUDGET_BUILTIN", "Model", "Built-in $1 a day limit", "choice",
            "While no daily limit above is set, people who are not administrators may spend "
            "$1 a day from this server's model key. off removes that limit on purpose (the "
            "server then has no daily limit for them).", "on", ("on", "off")),
    Setting("MIZAN_BUDGET_MONTHLY_USD", "Model", "Monthly spending limit per user (USD)",
            "float",
            "Hard limit on what each user's model calls may cost per calendar month, checked "
            "the same way as the daily limit. Empty: no limit.", "", minimum=0),
    Setting("MIZAN_BUDGET_ALL_DAILY_USD", "Model", "Daily limit for everyone together (USD)",
            "text",
            "Hard limit on what all people who are not administrators may spend together in "
            "one UTC day, on top of each person's own limit: a sign-up of many accounts "
            "cannot spend more than this. Calls in flight count. An amount in dollars; 0: "
            "nobody but administrators may use a paid model; off: no limit for everyone "
            "together. Empty or reset: $20.",
            "20", minimum=0),
    Setting("MIZAN_BUDGET_UNPRICED", "Model", "Models with no known price", "choice",
            "While a spending limit applies, a model MIZAN has no price for cannot be kept "
            "inside it. refuse blocks such calls; allow lets them run and charges what the "
            "provider reports.", "refuse", ("refuse", "allow")),
    Setting("MIZAN_LISAN_MODELS", "Model", "Models for code work (Wazn)", "text",
            "Optional comma-separated model IDs, cheapest first. MIZAN sends code work and an "
            "agent's work on a project to the cheapest model whose verified success is high "
            "enough; when its checks fail, the agent's own model takes over. Empty uses the "
            "agent's model.", ""),
    Setting("MIZAN_LISAN_READINESS", "Model", "Readiness for a cheaper model", "float",
            "How often (0.05-0.99) a cheaper model's work must verify before MIZAN gives it "
            "the work first.", "0.7", (), 0.05, 0.99),
    # ── Model ──
    Setting("LLM_PROVIDER", "Model", "Provider", "choice",
            "auto picks Anthropic, then OpenRouter, OpenAI, xAI, Meta and Google (Gemini) from "
            "the configured keys, then llama.cpp, vLLM and LM Studio when their URL is set.",
            "auto", _PROVIDERS, apply="provider"),
    Setting("DEFAULT_MODEL", "Model", "Default model", "text",
            "Model ID for agents, e.g. claude-opus-5-5 or anthropic/claude-opus-5.5 on "
            "OpenRouter. Empty uses the provider's default.", "", apply="provider"),
    Setting("MIZAN_OPENROUTER_FALLBACKS", "Model", "OpenRouter fallbacks", "text",
            "auto: free tool-capable fallbacks for a free model; none; or a comma list of "
            "model IDs.", "auto"),
    Setting("MIZAN_CHAT_EFFORT", "Model", "Claude effort", "choice",
            "How much the Claude model thinks per answer.", "high",
            ("low", "medium", "high", "xhigh", "max")),
    Setting("MIZAN_CHAT_TEMPERATURE", "Model", "Temperature (non-Claude)", "float",
            "Sampling temperature for other providers; Claude ignores it.", "0.5", (), 0, 1),
    Setting("MIZAN_CHAT_MAX_OUTPUT_TOKENS", "Model", "Max output tokens", "int",
            "Per-call output budget; empty uses the model's cap.", "", (), 256, 128000),
    Setting("MIZAN_SUPPORT_MODEL", "Model", "Teacher model (OpenRouter)", "text",
            "Explicit model for the teacher/support endpoint only.", ""),
    Setting("MIZAN_OWNED_ONLY", "Model", "Owned model only", "bool",
            "Block hosted inference entirely and use only MIZAN's own model.", "false",
            _BOOL, apply="provider"),
    # ── API keys ──
    Setting("ANTHROPIC_API_KEY", "API keys", "Anthropic API key", "secret",
            "Starts with sk-ant-. Without it Claude models route through OpenRouter.",
            apply="provider"),
    Setting("OPENROUTER_API_KEY", "API keys", "OpenRouter API key", "secret",
            "Access to 300+ hosted models.", apply="provider"),
    Setting("OPENAI_API_KEY", "API keys", "OpenAI API key", "secret", "", apply="provider"),
    Setting("XAI_API_KEY", "API keys", "xAI (Grok) API key", "secret",
            "From console.x.ai. Grok models are listed live from api.x.ai.", apply="provider"),
    Setting("META_API_KEY", "API keys", "Meta (Muse Spark) API key", "secret",
            "A Meta Model API key (Model API dashboard, API keys; Meta's own docs call it "
            "MODEL_API_KEY). Muse models are listed live from api.meta.ai.", apply="provider"),
    Setting("GEMINI_API_KEY", "API keys", "Google (Gemini) API key", "secret",
            "A Gemini API key from Google AI Studio. Gemini models are listed live from "
            "generativelanguage.googleapis.com. Kept on the server: the code sandbox never "
            "gets it.", apply="provider"),
    # ── Local runtimes: OpenAI-compatible servers the administrator runs (docs/cookbook.md).
    # Empty URL: off. A key only when the server was started with --api-key.
    Setting("LLAMACPP_URL", "Local models", "llama.cpp server URL", "url",
            "Where llama.cpp's llama-server listens, e.g. http://127.0.0.1:9931 (its "
            "--host and --port); /v1 is added when missing. Loopback and private addresses "
            "are allowed. Empty: off. MIZAN never starts the server.", "", apply="provider"),
    Setting("LLAMACPP_API_KEY", "Local models", "llama.cpp API key", "secret",
            "Only when llama-server was started with --api-key. Empty: no Authorization "
            "header is sent.", apply="provider"),
    Setting("VLLM_URL", "Local models", "vLLM server URL", "url",
            "Where vllm serve listens, e.g. http://127.0.0.1:8000; /v1 is added when missing. "
            "Empty: off. MIZAN never starts the server.", "", apply="provider"),
    Setting("VLLM_API_KEY", "Local models", "vLLM API key", "secret",
            "Only when vllm serve was started with --api-key (or VLLM_API_KEY). Empty: no "
            "Authorization header is sent.", apply="provider"),
    Setting("LMSTUDIO_URL", "Local models", "LM Studio server URL", "url",
            "LM Studio's local server, e.g. http://localhost:1234/v1. Empty: off. MIZAN "
            "never starts the server.", "", apply="provider"),
    Setting("LMSTUDIO_API_KEY", "Local models", "LM Studio API key", "secret",
            "Only when LM Studio's server requires authentication. Empty: no Authorization "
            "header is sent.", apply="provider"),
    Setting("MIZAN_COOKBOOK_RAM_GB", "Local models", "Cookbook: RAM (GB)", "float",
            "The memory the Cookbook plans with, instead of what it measures on this server "
            "(for a model meant for another machine). Empty: measured.", "", minimum=0.5,
            maximum=65536),
    Setting("MIZAN_COOKBOOK_VRAM_GB", "Local models", "Cookbook: GPU memory (GB)", "float",
            "The GPU memory the Cookbook plans with, instead of what nvidia-smi, rocm-smi or "
            "macOS report. 0 plans for a machine with no GPU. Empty: measured.", "",
            minimum=0, maximum=65536),
    Setting("MIZAN_BASE_API_KEY", "API keys", "Hybrid base model API key", "secret",
            "Key for the OpenAI-compatible base model endpoint.", apply="restart"),
    Setting("HF_TOKEN", "API keys", "Hugging Face token", "secret",
            "Lets MIZAN list and import your datasets and models from Hugging Face, private "
            "ones included, for admins only. MIZAN only reads with it; a read-only token is "
            "enough."),
    Setting("ARC_API_KEY", "API keys", "ARC-AGI-3 API key", "secret",
            "Lets MIZAN's explorer play the official ARC-AGI-3 games (AGI Test)."),
    # ── Chat limits ──
    Setting("MIZAN_CHAT_MAX_STEPS", "Chat limits", "Tool steps per answer", "int",
            "Tool rounds per run before a progress report.", "100", (), 1, 1000),
    Setting("MIZAN_CHAT_MAX_CONTINUATIONS", "Chat limits", "Auto-continuations", "int",
            "Continuations of a length-limited answer.", "20", (), 0, 200),
    Setting("MIZAN_CHAT_TOOL_RESULT_CHARS", "Chat limits", "Tool result characters", "int",
            "Characters of one tool result sent back to the model.", "20000", (), 2000, 500000),
    Setting("MIZAN_CONTEXT_HISTORY_TOKENS", "Chat limits", "History budget (tokens)", "int",
            "Older turns beyond this become a running summary.", "150000", (), 2000, 2000000),
    Setting("MIZAN_CONTEXT_FILL", "Chat limits", "Context share for history", "float",
            "Share of the model's context window used for history.", "0.5", (), 0.1, 0.8),
    Setting("MIZAN_ANTHROPIC_COMPACTION", "Chat limits", "Claude server compaction", "bool",
            "Let Claude compact very long single runs.", "true", _BOOL),
    Setting("MIZAN_TOOL_CATALOG_LIMIT", "Chat limits", "Tools offered per request", "int",
            "Tool definitions sent per request, including discovery; the rest are found "
            "with the discovery tool. Replaces MIZAN_CHAT_TOOL_SCHEMA_LIMIT.", "16", (), 2, 32),
    Setting("MIZAN_TOOL_CATALOG_BYTES", "Chat limits", "Tool definition bytes", "int",
            "Size budget for the tool definitions per request. Replaces "
            "MIZAN_CHAT_TOOL_SCHEMA_BYTES.", "32768", (), 4096, 65536),
    Setting("MIZAN_LLM_FIRST_PROGRESS_SECONDS", "Chat limits", "First progress timeout (s)",
            "int", "Wait for first visible text or tool progress.", "60", (), 1, 180),
    Setting("MIZAN_LLM_BUFFERED_FIRST_PROGRESS_SECONDS", "Chat limits",
            "First progress timeout, non-streaming (s)", "int", "", "180", (), 1, 900),
    Setting("MIZAN_LLM_PROGRESS_SECONDS", "Chat limits", "Progress timeout (s)", "int",
            "Wait between meaningful progress.", "60", (), 1, 180),
    Setting("MIZAN_LLM_THINKING_SECONDS", "Chat limits", "Silence while thinking (s)", "int",
            "How long a Claude call may be silent while a thinking block is open; never past "
            "the max model call.", "300", (), 1, 1800),
    Setting("MIZAN_LLM_MAX_CALL_SECONDS", "Chat limits", "Max model call (s)", "int",
            "", "600", (), 1, 1800),
    Setting("MIZAN_CHAT_RUN_SECONDS", "Chat limits", "Max chat run (s)", "int",
            "Context, queue and agent execution together.", "1800", (), 30, 7200),
    Setting("MIZAN_SUBAGENTS_MAX", "Chat limits", "Sub-agents at once", "int",
            "How many sub-agents one run may have working at the same time: subtask and "
            "delegate_task together, and Deep research's angles. Read when a run starts.",
            "3", (), 1, 8),
    # ── Learning & memory ──
    Setting("MIZAN_OWNED_LEARNING_AUTORUN", "Learning & memory", "Automatic own-model training",
            "bool", "Train when a human-approved bundle appears; never uses raw chats.", "true",
            _BOOL),
    Setting("MIZAN_MEMORY_MAINTENANCE", "Learning & memory", "Memory maintenance", "bool",
            "Hourly consolidation, dream replay and forgetting.", "true", _BOOL,
            apply="restart"),
    Setting("MIZAN_MEMORY_MAINTENANCE_SECONDS", "Learning & memory",
            "Maintenance interval (s)", "int", "", "3600", (), 60, 86400),
    Setting("RUH_ENABLED", "Learning & memory", "Ruh model", "bool",
            "Enable the local Ruh provider (needs a checkpoint).", "false", _BOOL,
            apply="restart"),
    # ── NLP & hybrid ──
    Setting("MIZAN_NLP_NATIVE_WSD", "NLP & hybrid", "Native Arabic sense disambiguation", "bool",
            "Use mizan.nlp's native WSD paths and tool.", "false", _BOOL, apply="restart"),
    Setting("MIZAN_NLP_ADVISORY", "NLP & hybrid", "NLP advisory notes", "bool",
            "", "true", _BOOL, apply="restart"),
    Setting("MIZAN_TARGET_LANGUAGE", "NLP & hybrid", "Target language", "text",
            "any, or a language code the hybrid gate enforces.", "any", apply="restart"),
    Setting("MIZAN_GATE_MAX_RETRIES", "NLP & hybrid", "Gate retries", "int",
            "", "1", (), 0, 2, apply="restart"),
    Setting("MIZAN_RETRY_MAX_TOKENS", "NLP & hybrid", "Gate retry tokens", "int",
            "", "4096", (), 64, 65536, apply="restart"),
    Setting("MIZAN_HYBRID_ENABLED", "NLP & hybrid", "Hybrid runtime", "bool",
            "Route through the hybrid base model with MIZAN's gates.", "false", _BOOL,
            apply="restart"),
    Setting("MIZAN_BASE_PROVIDER", "NLP & hybrid", "Hybrid base provider", "text",
            "", "openai-compatible", apply="restart"),
    Setting("MIZAN_BASE_MODEL", "NLP & hybrid", "Hybrid base model", "text",
            "", "", apply="restart"),
    Setting("MIZAN_BASE_URL", "NLP & hybrid", "Hybrid base URL", "url", "", "",
            apply="restart"),
    Setting("MIZAN_BASE_CONTEXT_WINDOW", "NLP & hybrid", "Hybrid context window", "int",
            "", "32768", (), 512, 2000000, apply="restart"),
    # ── Connectors, skills, coding ──
    Setting("MIZAN_PUBLIC_URL", "Connectors & coding", "Public URL", "url",
            "OAuth callback base when a proxy rewrites Host; empty uses the request.", ""),
    Setting("MIZAN_MCP_HOST_STDIO", "Connectors & coding", "Local MCP servers on host",
            "choice", "Who may run stdio MCP servers on the backend host; others use the "
            "sandbox.", "admin", ("admin", "all", "off")),
    Setting("MIZAN_MCP_ALLOW_PRIVATE_HOSTS", "Connectors & coding",
            "Private hosts connectors may reach", "text", "Comma-separated host names.", ""),
    Setting("MIZAN_GITHUB_APP_ID", "Connectors & coding", "GitHub App: ID", "text",
            "MIZAN's own GitHub App, for pull requests on repositories it is installed on "
            "(admins; others only on the repositories listed below).", ""),
    Setting("MIZAN_GITHUB_APP_PRIVATE_KEY", "Connectors & coding", "GitHub App: private key",
            "secret", "The app's private key (PEM, or the PEM base64-encoded on one line).",
            ""),
    Setting("MIZAN_GITHUB_APP_REPOS", "Connectors & coding",
            "GitHub App: repositories for everyone", "text",
            "Comma-separated owner/name or owner/* that non-admins may open pull requests on "
            "through the App. Empty: admins only.", ""),
    Setting("MIZAN_PROJECT_SKILLS", "Connectors & coding", "Project skills", "bool",
            "Load .agents/skills and .claude/skills from the bound project.", "true", _BOOL),
    # ── Channels ──
    Setting("TELEGRAM_BOT_TOKEN", "Channels", "Telegram bot token", "secret", "",
            apply="restart"),
    Setting("MIZAN_EMAIL_ADDRESS", "Channels", "Email: MIZAN's address", "text",
            "MIZAN's own mailbox. People mail it from their linked address and get the "
            "answer back by mail.", "", apply="restart"),
    Setting("MIZAN_EMAIL_USERNAME", "Channels", "Email: sign-in name", "text",
            "Empty means the address itself.", "", apply="restart"),
    Setting("MIZAN_EMAIL_PASSWORD", "Channels", "Email: password", "secret",
            "An app password for the mailbox (never your main password).", "",
            apply="restart"),
    Setting("MIZAN_EMAIL_IMAP_HOST", "Channels", "Email: IMAP server", "text",
            "For example imap.gmail.com (TLS, port 993).", "", apply="restart"),
    Setting("MIZAN_EMAIL_IMAP_PORT", "Channels", "Email: IMAP port", "int", "", "993",
            minimum=1, maximum=65535, apply="restart"),
    Setting("MIZAN_EMAIL_SMTP_HOST", "Channels", "Email: SMTP server", "text",
            "For example smtp.gmail.com.", "", apply="restart"),
    Setting("MIZAN_EMAIL_SMTP_PORT", "Channels", "Email: SMTP port", "int",
            "465 (TLS) or 587 (STARTTLS).", "465", minimum=1, maximum=65535,
            apply="restart"),
    Setting("MIZAN_EMAIL_AUTHSERV", "Channels", "Email: receiving server's name", "text",
            "The name your mail server writes first in Authentication-Results (Gmail: "
            "mx.google.com). Mail is answered only when that header says dmarc=pass for the "
            "sender's domain.", "", apply="restart"),
    Setting("DISCORD_BOT_TOKEN", "Channels", "Discord bot token", "secret", "",
            apply="restart"),
    Setting("SLACK_BOT_TOKEN", "Channels", "Slack: bot token", "secret",
            "xoxb-… from your Slack app (OAuth & Permissions). With the app token, MIZAN "
            "joins Slack over Socket Mode.", "", apply="restart"),
    Setting("SLACK_APP_TOKEN", "Channels", "Slack: app token", "secret",
            "xapp-… with connections:write (Basic Information → App-Level Tokens).", "",
            apply="restart"),
    Setting("WHATSAPP_TOKEN", "Channels", "WhatsApp: access token", "secret",
            "A permanent System User token for the WhatsApp Cloud API (Meta Business).", "",
            apply="restart"),
    Setting("MIZAN_WHATSAPP_PHONE_ID", "Channels", "WhatsApp: phone number ID", "text",
            "From WhatsApp Manager → API setup.", "", apply="restart"),
    Setting("MIZAN_WHATSAPP_NUMBER", "Channels", "WhatsApp: MIZAN's number", "text",
            "Shown to people linking, with country code (e.g. +39 …).", ""),
    Setting("MIZAN_WHATSAPP_APP_SECRET", "Channels", "WhatsApp: app secret", "secret",
            "Webhook events are accepted only when signed with it.", "", apply="restart"),
    Setting("MIZAN_WHATSAPP_VERIFY_TOKEN", "Channels", "WhatsApp: webhook verify token",
            "secret", "Any random string; enter the same in Meta's webhook settings for "
            "<public URL>/api/public/whatsapp.", "", apply="restart"),
    Setting("MIZAN_WHATSAPP_GRAPH_VERSION", "Channels", "WhatsApp: Graph API version",
            "text", "", "v24.0", apply="restart"),
    Setting("MIZAN_WHATSAPP_TEMPLATE", "Channels", "WhatsApp: notice template", "text",
            "An approved template with one body variable, for notices sent outside the "
            "24-hour window. Empty: such notices go only to the app and Telegram.", "",
            apply="restart"),
    Setting("MIZAN_WHATSAPP_TEMPLATE_LANGUAGE", "Channels", "WhatsApp: template language",
            "text", "", "en", apply="restart"),
    Setting("MIZAN_WHATSAPP_TEMPLATE_USD", "Channels", "WhatsApp: template price (USD)",
            "float", "What Meta charges you per template; each is admitted by the owner's "
            "spending limits before it is sent. Empty: no templates are sent.", "",
            minimum=0, apply="restart"),
    # ── Phone: texts and scripted calls through Twilio (docs/phone.md) ──
    Setting("MIZAN_PHONE", "Phone", "Texts and calls", "choice",
            "on lets people link their phone, text people and have MIZAN make scripted calls "
            "for them through your Twilio account. Every text and call is asked first, every "
            "time, and charged to the person's spending limits.", "off", ("on", "off")),
    Setting("TWILIO_ACCOUNT_SID", "Phone", "Twilio: account SID", "text",
            "AC… from the Twilio Console's account info.", ""),
    Setting("TWILIO_AUTH_TOKEN", "Phone", "Twilio: auth token", "secret",
            "From the Twilio Console. MIZAN signs requests with it and checks that texts and "
            "call events really come from Twilio; it is never shown again.", ""),
    Setting("MIZAN_PHONE_NUMBER", "Phone", "MIZAN's phone number", "text",
            "Your Twilio number, with country code (+1 …). Calls come from it; people text it "
            "to talk to MIZAN. Point its messaging webhook at <public URL>/api/public/twilio/sms.",
            ""),
    Setting("MIZAN_PHONE_MESSAGING_SERVICE_SID", "Phone", "Twilio: Messaging Service SID",
            "text", "MG… Optional: texts go out through this service (its sender pool, opt-out "
            "handling and A2P 10DLC registration) instead of the number above.", ""),
    Setting("MIZAN_PHONE_SMS_USD", "Phone", "Price per text segment (USD)", "float",
            "What one SMS segment costs you; each text is admitted by the person's spending "
            "limits before it is sent. Empty: no texts are sent.", "", minimum=0),
    Setting("MIZAN_PHONE_CALL_MINUTE_USD", "Phone", "Price per call minute (USD)", "float",
            "What one minute of an outgoing call costs you. Empty: no calls are placed.", "",
            minimum=0),
    Setting("MIZAN_PHONE_CALL_MAX_MINUTES", "Phone", "Longest call (minutes)", "int",
            "A call is admitted for this many minutes before it is placed and Twilio ends it "
            "there; the person is charged for the minutes Twilio reports.", "5", minimum=1,
            maximum=30),
    Setting("MIZAN_PHONE_DAILY_LIMIT", "Phone", "Texts and calls per person per day", "int",
            "Across the last 24 hours, counting link codes. 0: none.", "20", minimum=0,
            maximum=500),
    Setting("MIZAN_STT", "Channels", "Voice input (Sama')", "choice",
            "on lets people speak to MIZAN (the composer microphone and Telegram voice notes). "
            "Speech is turned into text on this server; the audio is kept nowhere.", "on",
            ("on", "off")),
    Setting("MIZAN_STT_MODEL_SIZE", "Channels", "Voice model size", "choice",
            "tiny is fastest; small hears Urdu, Hindi and Arabic best but needs about 500 MB "
            "of memory and more time. Downloaded once into the data volume.", "base",
            ("tiny", "base", "small")),
    Setting("MIZAN_STT_DAILY_SECONDS", "Channels", "Voice seconds per user per day", "int",
            "How many seconds of speech each non-admin user may send per day.", "1800",
            minimum=0),
)  # fmt: skip

BY_KEY = {item.key: item for item in SETTINGS}


class ConfigError(ValueError):
    """A setting holds a value MIZAN cannot use. Raised where it is read, never
    papered over with a default: the API answers 503 ``config_invalid`` naming the key."""

    code = "config_invalid"

    def __init__(self, key: str, message: str):
        super().__init__(f"{key}: {message}")
        self.key = key


def current(key: str) -> str:
    """The value a registered setting has now: the environment's (an administrator's
    saved value is applied there), else the registry's documented default. A value the
    registry would refuse on save raises :class:`ConfigError`."""
    setting = BY_KEY[key]
    raw = os.environ.get(key)
    if raw is None or not raw.strip():
        return setting.default
    try:
        return normalize(setting, raw)
    except ConfigError:
        raise
    except ValueError as exc:
        raise ConfigError(key, str(exc)) from None


_lock = threading.RLock()
_baseline: dict[str, str | None] = {}
_started: dict[str, str | None] = {}


@dataclass
class Change:
    applied: list[str] = field(default_factory=list)
    provider_changed: bool = False
    model_changed: bool = False
    restart_required: list[str] = field(default_factory=list)


def _path() -> Path:
    return Path(os.getenv("MIZAN_DATA_DIR", "data")) / "runtime_settings.json"


def _read() -> dict[str, dict[str, Any]]:
    try:
        data = json.loads(_path().read_text())
    except (OSError, ValueError):
        return {}
    values = data.get("values") if isinstance(data, dict) else None
    return {k: v for k, v in (values or {}).items() if k in BY_KEY and isinstance(v, dict)}


def _write(values: dict[str, dict[str, Any]]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        json.dump({"version": 1, "values": values}, handle, indent=1, sort_keys=True)
    os.replace(temporary, path)


def _seal(value: str) -> str:
    from connectors.secrets import seal

    return str(seal(value))


def _unseal(value: str) -> str:
    from connectors.secrets import unseal

    return str(unseal(value))


def normalize(setting: Setting, value: Any) -> str:
    """Validate an administrator's value; return its environment string."""
    if value is None:
        raise ValueError("A value is required")
    if setting.kind == "bool":
        if isinstance(value, bool):
            return "true" if value else "false"
        text = str(value).strip().lower()
        if text in {"1", "true", "yes", "on"}:
            return "true"
        if text in {"0", "false", "no", "off"}:
            return "false"
        raise ValueError("Expected true or false")
    text = str(value).strip()
    if "\n" in text or "\r" in text or "\x00" in text or len(text) > 4000:
        raise ValueError("Value must be a single line")
    if not text:
        if setting.kind == "secret" or not setting.allow_empty:
            raise ValueError("Value cannot be empty; use reset instead")
        return ""
    if setting.key in _AMOUNT_OR_OFF:
        if text.lower() == "off":
            return "off"
        return normalize(replace(setting, key="", kind="float"), text)
    if setting.kind == "choice":
        if text.lower() not in setting.choices:
            raise ValueError(f"Choose one of: {', '.join(setting.choices)}")
        return text.lower()
    if setting.kind in {"int", "float"}:
        try:
            number = float(text) if setting.kind == "float" else int(text)
        except ValueError:
            raise ValueError(
                f"Expected {'a number' if setting.kind == 'float' else 'an integer'}"
            ) from None
        if not math.isfinite(number):
            raise ValueError("Expected a finite number")
        if setting.minimum is not None and number < setting.minimum:
            raise ValueError(f"Minimum is {setting.minimum:g}")
        if setting.maximum is not None and number > setting.maximum:
            raise ValueError(f"Maximum is {setting.maximum:g}")
        return str(number)
    if setting.kind == "url" and not re.fullmatch(r"https?://[^\s/$.?#][^\s]*", text):
        raise ValueError("Expected an http(s) URL")
    if setting.key in _LOCAL_RUNTIME_URLS:
        try:
            parts = urlsplit(text)
            parts.port  # noqa: B018 - raises ValueError for a port that is not a number
        except ValueError:
            raise ValueError("Expected the server's address, e.g. http://127.0.0.1:8000") from None
        if "@" in parts.netloc or parts.query or parts.fragment or not parts.hostname:
            raise ValueError(
                "Give the server's address only; its key goes in its own API key setting"
            )
    if (
        setting.kind == "text"
        and setting.key == "DEFAULT_MODEL"
        and not re.fullmatch(r"[A-Za-z0-9._:/@+-]{1,200}", text)
    ):
        raise ValueError("Model IDs use letters, digits and . _ : / @ + -")
    check = _STRUCTURED.get(setting.key)
    if check is not None:
        check(text)
    return text


def apply_saved() -> None:
    """At startup: put saved values into the environment (they win over .env)."""
    with _lock:
        for key, entry in _read().items():
            _baseline.setdefault(key, os.environ.get(key))
            try:
                value = _unseal(entry["value"]) if entry.get("sealed") else str(entry["value"])
            except Exception:  # noqa: BLE001 - an unreadable secret must not stop startup
                continue
            os.environ[key] = value
        for setting in SETTINGS:
            _started.setdefault(setting.key, os.environ.get(setting.key))


def update(changes: dict[str, Any], actor: str) -> Change:
    """Validate every change, persist them together, then apply them."""
    unknown = sorted(set(changes) - BY_KEY.keys())
    if unknown:
        raise KeyError(", ".join(unknown))
    normalized: dict[str, str | None] = {}
    errors: dict[str, str] = {}
    for key, value in changes.items():
        if value is None:
            normalized[key] = None
            continue
        try:
            normalized[key] = normalize(BY_KEY[key], value)
        except ValueError as exc:
            errors[key] = str(exc)
    if errors:
        raise ValueError(json.dumps(errors))
    result = Change()
    with _lock:
        saved = _read()
        for key, value in normalized.items():
            setting = BY_KEY[key]
            before = os.environ.get(key)
            _baseline.setdefault(key, before if key not in saved else _baseline.get(key))
            if value is None:
                saved.pop(key, None)
                original = _baseline.get(key)
                if original is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = original
            else:
                saved[key] = {
                    "value": _seal(value) if setting.kind == "secret" else value,
                    "sealed": setting.kind == "secret",
                    "updated_at": time.time(),
                    "updated_by": actor,
                }
                os.environ[key] = value
            if os.environ.get(key) != before:
                result.applied.append(key)
                if setting.apply == "provider":
                    result.provider_changed = True
                    # Owned mode on/off must rebuild from the configured provider: the
                    # in-memory active one is still mizan-owned after leaving it.
                    if key in {"LLM_PROVIDER", "DEFAULT_MODEL", "MIZAN_OWNED_ONLY"}:
                        result.model_changed = True
        _write(saved)
    result.restart_required = restart_pending()
    if result.applied:
        _receipt(result.applied, actor)
    return result


def _receipt(keys: list[str], actor: str) -> None:
    """A Sakk receipt for every change: which settings, by whom, and an HMAC
    of their new values (never the values). Channel tokens and allowlists are
    changed only here, from an administrator's signed-in request; no agent
    tool reaches this function."""
    try:
        from security import sakk

        values = {key: os.environ.get(key) for key in keys}
        sakk.record(
            "system",
            "setting",
            {"keys": keys, "by": actor, "values": sakk.store().mac("system", values)},
            f"settings · {', '.join(keys)}"[:120],
        )
    except Exception:  # noqa: BLE001 - the change is saved; the receipt is best effort
        logging.getLogger("mizan.settings").warning("Settings change receipt not written")


def saved(key: str) -> bool:
    """Whether an administrator saved a value for this setting here (it then
    wins over the server's environment)."""
    return key in _read()


def restart_pending() -> list[str]:
    return [
        item.key
        for item in SETTINGS
        if item.apply == "restart" and os.environ.get(item.key) != _started.get(item.key)
    ]


def public_view() -> dict[str, Any]:
    saved = _read()
    pending = set(restart_pending())
    rows = []
    for setting in SETTINGS:
        current = os.environ.get(setting.key)
        source = (
            "admin" if setting.key in saved else "environment" if current is not None else "default"
        )
        row = asdict(setting)
        row["choices"] = list(setting.choices)
        row["source"] = source
        row["restart_pending"] = setting.key in pending
        if setting.kind == "secret":
            row["value"] = None
            row["is_set"] = bool(current)
        else:
            row["value"] = current if current is not None else setting.default
            row["is_set"] = current is not None
        entry = saved.get(setting.key)
        row["updated_at"] = entry.get("updated_at") if entry else None
        rows.append(row)
    groups = list(dict.fromkeys(item.group for item in SETTINGS))
    return {"groups": groups, "settings": rows, "restart_required": sorted(pending)}
