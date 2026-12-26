"""
MIZAN API Gateway (باب - Bab)
==============================

"And Allah is the Guardian (Wali) over His servants" - Quran 42:6

RESTful + WebSocket API for the MIZAN AGI System
Secured with Wali Guardian, Izn Permissions, and Input Validation
"""

import asyncio
import contextlib
import functools
import hashlib
import json
import logging
import os
import sqlite3
import sys
import time
import unicodedata
import uuid
import weakref
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, nullcontext
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal, cast

from ag_ui.core import RunAgentInput as AguiRunInput
from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from starlette.datastructures import UploadFile as StarletteUploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import HTTPConnection
from starlette.routing import Route

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

# Administrator-saved settings reach the environment before any module reads it.
import runtime_settings
import runtime_settings_bootstrap  # noqa: F401
from _version import __version__
from agents.agent_settings import AgentSettingsPatch
from agents.federation import AgentFederation
from agents.harness_profiles import Registry as HarnessProfilesRegistry
from agents.specialized import create_agent
from api import mcp_server
from api.chat_stream import (
    HEARTBEAT_SECONDS,
    MAX_RESPONSE_CHARACTERS,
    TEXT_CHUNK_CHARACTERS,
    ChatEventChannel,
    ChatRunLease,
    ChatStreamingResponse,
    ChatStreamLedger,
    ChatTransportGuard,
    StreamDeliveryError,
    drop_finished,
    wait_for_stop,
    withdrawn,
)
from api.commands import handle_command
from automation.qadr import QadrScheduler
from automation.triggers import TriggerManager
from cognitive.thinking_stream import ThinkingPhase, ThinkingStream
from core.architecture import MizanBalancer, ShuraCouncil
from core.events import EVENTS, event_bus
from core.hooks import HOOKS, hook_registry
from core.middleware import middleware_pipeline
from core.plugins import plugin_manager
from core.qalb import QalbEngine
from memory.dhikr import CONSENT_PREFERENCES, DhikrMemorySystem
from memory.knowledge_graph import KnowledgeGraph
from mizan_owned.schemas import (
    ContextRequest,
    LearningRollbackRequest,
    LearningRunRequest,
    OwnedRequest,
    RetractionRequest,
    ReviewRequest,
    resolve_context,
)
from perception import basar
from providers import (
    COMPATIBLE_ENDPOINTS,
    check_provider_health,
    create_provider,
    fetch_compatible_models,
    fetch_ollama_models,
    fetch_openrouter_models,
    get_default_model,
    get_provider_status,
    normalize_model_for_provider,
    requested_effort,
    set_active_state,
)
from qca.cognitive_methods import select_method

# New Quranic systems
from qca.yaqin_engine import YaqinEngine
from reasoning.context_manager import ContextManager
from reasoning.planner import TafakkurPlanner
from security.auth import (
    MizanAuth,
    TokenPayload,
    UserRecord,
    bind_principal,
    current_user_id,
    reset_principal,
    set_request_roles,
    verify_password,
)
from security.client_address import ClientAddress, limit_key
from security.izn import IznPermission
from security.validation import InputValidator
from security.wali import RateLimiter, SecurityConfig, WaliGuardian
from skills.registry import SkillRegistry
from task_queue.priorities import TaskPriority
from task_queue.task_queue import MizanTaskQueue, QueuedTask
from task_queue.worker import TaskWorker
from task_queue.worker import concurrency as queue_concurrency
from training_manager import training_manager

logger = logging.getLogger("mizan.api")

# ===== LIFESPAN =====


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan — startup and shutdown logic."""
    import time as _time

    app.state.start_time = _time.time()
    logger.info("MIZAN (ميزان) Starting...")
    logger.info("   'And the heaven He raised and imposed the balance' - 55:7")

    try:
        interrupted = ChatStreamLedger(
            memory._get_conn, memory._release_conn
        ).interrupt_unfinished()
        if interrupted:
            logger.info(
                "Marked %d chat request(s) cut off by the restart as cancelled", interrupted
            )
    except Exception as exc:  # noqa: BLE001 - startup must not fail on a receipt table
        logger.warning("Chat receipts could not be checked at startup: %s", exc)

    # Create default agents if none exist
    existing = await memory.get_all_agents()
    if not existing:
        default_agents = [
            {"name": "Khalifah", "type": "super", "role": "Universal"},
            {"name": "Mubashir", "type": "browser", "role": "Browser"},
            {"name": "Mundhir", "type": "research", "role": "Researcher"},
            {"name": "Katib", "type": "code", "role": "Coder"},
        ]

        for da in default_agents:
            agent = create_agent(
                da["type"],
                name=da["name"],
                config={"model": os.getenv("DEFAULT_MODEL", "")},
                **_agent_services(),
            )
            agent.owner_id, agent.shared = None, True
            _publish_agent(agent)

            await memory.save_agent_profile(
                {
                    "id": agent.id,
                    "name": agent.name,
                    "role": da["type"],
                    "nafs_level": 1,
                    "capabilities": list(agent.tools.keys()),
                    "config": {"model": os.getenv("DEFAULT_MODEL", "")},
                    "owner_id": None,
                    "shared": True,
                }
            )
    else:
        for profile in existing:
            agent = create_agent(
                profile.get("role", "general"),
                agent_id=profile["id"],
                name=profile["name"],
                config=profile.get("config", {}),
                **_agent_services(),
            )
            agent.owner_id = profile.get("owner_id")
            agent.shared = bool(profile.get("shared", True))
            agent.total_tasks = profile.get("total_tasks", 0) or 0
            agent.learning_iterations = profile.get("learning_iterations", 0)
            # Restore the evidence Nafs evolution weighs, not just the count.
            agent.success_count = round(
                float(profile.get("success_rate") or 0.0) * agent.total_tasks
            )
            agent.error_count = profile.get("error_count", 0) or 0
            agent.nafs_level = max(1, min(7, int(profile.get("nafs_level") or 1)))
            agent._created_at = profile.get("created_at")
            try:
                agent.hikmah_count = await memory.count_hikmah(agent.id)
            except Exception:
                agent.hikmah_count = 0
            _publish_agent(agent)
            if isinstance(agent.config.get("provider_override"), dict) and agent.ai_client is None:
                # Its own provider cannot start (a key removed): it follows the default
                # provider now, and says so, instead of keeping a choice that never works.
                await _drop_stale_override(agent)

    logger.info(f"{len(active_agents)} agents initialized")

    # Inject global registry references into agents
    for agent in active_agents.values():
        _wire_agent(agent)

    # Restore persisted provider/model choice
    try:
        saved_provider = await memory.get_preference("active_provider")
        saved_model = await memory.get_preference("active_model")
        if saved_provider and saved_model:
            restored = create_provider(provider=saved_provider, model=saved_model)
            if restored:
                restored_model = normalize_model_for_provider(saved_model, restored.provider_name)
                for agent in active_agents.values():
                    override = agent.config.get("provider_override")
                    if isinstance(override, dict):
                        selected = create_provider(
                            provider=override.get("provider"), model=override.get("model")
                        )
                        if selected is not None:
                            agent.ai_client = selected
                            agent.ai_model = normalize_model_for_provider(
                                override["model"], selected.provider_name
                            )
                            continue
                        await _drop_stale_override(agent, save=False)
                    agent.ai_client, agent.ai_model = restored, restored_model
                    agent.config["model"] = restored_model
                    if getattr(agent, "provider_warning", None):
                        await memory.save_agent_profile(_agent_profile(agent))
                set_active_state(restored.provider_name, restored_model)
                logger.info(f"Restored provider: {saved_provider}/{saved_model}")
    except Exception as exc:
        logger.warning(f"Could not restore provider preference: {exc}")

    # Qadr: saved jobs and webhook triggers, each run as its owner.
    _start_automation()
    await scheduler.start()

    # Load built-in skills
    try:
        skill_registry.discover_builtin()
    except Exception as e:
        logger.warning(f"Skill discovery: {e}")

    # Load plugins
    try:
        await plugin_manager.load_all()
        logger.info(f"[WASILAH] {len(plugin_manager._loaded)} plugins loaded")
    except Exception as e:
        logger.warning(f"Plugin loading: {e}")

    # Emit system startup event
    await event_bus.emit(
        "system.startup",
        {
            "agents": len(active_agents),
            "skills": len(skill_registry.list_skills()),
            "plugins": len(plugin_manager.list_plugins()),
        },
    )

    # Wire training manager to WebSocket broadcast
    training_manager.set_broadcast(manager.broadcast)

    # Initialize task queue + start worker
    global task_worker
    await task_queue.initialize()

    async def handle_queued_task(payload: dict) -> dict:
        """Route queued tasks to agents and broadcast results."""
        if payload.get("kind") == "document":
            return await _process_document(payload)
        task_text = payload.get("task", "")
        agent_id = payload.get("agent_id")
        if not agent_id and active_agents:
            agent_id = choose_agent_for_task(task_text)
        if not agent_id or agent_id not in active_agents:
            return {"error": "No agent available"}
        agent = active_agents[agent_id]
        # A project named here was checked as the owner's when queued; it is checked
        # again as the run starts (workspace/jobs.py), and the task fails if it is gone.
        workspace_id = payload.get("workspace_id")
        result = await _run_unattended(
            agent,
            task_text,
            payload.get("owner_id"),
            "queue",
            workspace_id=str(workspace_id) if workspace_id else None,
            fresh_copy=bool(payload.get("fresh_copy")),
        )
        await manager.broadcast(
            {
                "type": "queue_task_complete",
                "task": task_text,
                "agent": agent.name,
                "result": result.get("response", str(result)),
            }
        )
        return cast(dict, result)

    task_worker = TaskWorker(task_queue, handle_queued_task, max_concurrent=queue_concurrency())
    asyncio.create_task(task_worker.start())
    logger.info("[QUEUE] Task queue initialized, worker started")

    from mizan_owned.learning_service import learning_service

    await learning_service.start()

    async def keep_model_limits_fresh() -> None:
        # Context windows and output caps drive history budgets and output
        # limits; refresh them from the providers' own catalogs hourly.
        from providers import refresh_model_limits

        while True:
            try:
                await refresh_model_limits()
            except Exception as exc:
                logger.debug("Model limit refresh failed: %s", exc)
            await asyncio.sleep(3600)

    async def maintain_memory() -> None:
        # Offline consolidation (Tafakkur/Nisyan, dream replay, living-memory
        # upkeep) on a fixed cadence instead of only on a manual request.
        try:
            interval = max(60.0, float(os.getenv("MIZAN_MEMORY_MAINTENANCE_SECONDS", "3600")))
        except ValueError:
            interval = 3600.0
        while True:
            await asyncio.sleep(interval)
            try:
                result = await memory.consolidate()
                logger.info("[DHIKR] Scheduled consolidation pruned %s", result["records_pruned"])
            except Exception as exc:
                logger.warning("Scheduled memory consolidation failed: %s", exc)
            for agent in list(active_agents.values()):
                for job in (
                    getattr(getattr(agent, "dream_engine", None), "run_consolidation", None),
                    getattr(getattr(agent, "living_memory", None), "run_maintenance", None),
                ):
                    if callable(job):
                        try:
                            await asyncio.to_thread(job)
                        except Exception as exc:
                            logger.debug("Agent memory maintenance failed: %s", exc)

    memory_maintenance_task = (
        asyncio.create_task(maintain_memory())
        if os.getenv("MIZAN_MEMORY_MAINTENANCE", "true").lower() not in {"0", "false", "no"}
        else None
    )

    model_limits_task = (
        asyncio.create_task(keep_model_limits_fresh())
        if os.getenv("MIZAN_MODEL_LIMITS_REFRESH", "true").lower() not in {"0", "false", "no"}
        else None
    )

    # Iqtibas reads the Quran's texts (fetched once, as Fihris fetches them) so a
    # message that quotes the Quran is recognised from the first chat; best effort.
    from tadbir import iqtibas

    iqtibas_task = asyncio.create_task(iqtibas.warm()) if iqtibas.enabled() else None

    async def self_review() -> None:
        # Muhasaba: MIZAN re-checks the answers the model gave in words and
        # posts a correction where it can prove one wrong.
        from tadbir import muhasaba

        await asyncio.sleep(600)
        while True:
            if os.getenv("MIZAN_MUHASABA", "on").lower() not in {"off", "0", "false", "no"}:
                try:
                    await muhasaba.run(memory)
                except Exception as exc:
                    logger.warning("Muhasaba review failed: %s", exc)
            try:
                interval = max(600.0, float(os.getenv("MIZAN_MUHASABA_SECONDS", "86400")))
            except ValueError:
                interval = 86400.0
            await asyncio.sleep(interval)

    self_review_task = asyncio.create_task(self_review())

    async def rest() -> None:
        # Nawm: while no request runs, the answers MIZAN learned from a teacher
        # are replayed by Need × Gain and asked of their sources again.
        from tadbir import nawm

        await asyncio.sleep(900)
        while True:
            if nawm.enabled():
                try:
                    await nawm_night()
                except Exception as exc:  # noqa: BLE001 - one night's failure ends that night
                    logger.warning("Nawm replay failed: %s", exc)
            try:
                interval = max(600.0, float(os.getenv("MIZAN_NAWM_SECONDS", "86400")))
            except ValueError:
                interval = 86400.0
            await asyncio.sleep(interval)

    rest_task = asyncio.create_task(rest())
    # Tadrib: the reader learns each lesson while no request runs.
    from tadbir import tadrib

    tadrib.configure(_no_run_active)

    async def watch_for_users() -> None:
        # Muraqabah: each user's watchers, judged against salah and attention.
        await asyncio.sleep(30)
        while True:
            if os.getenv("MIZAN_MURAQABAH", "on").lower() not in {"off", "0", "false", "no"}:
                try:
                    await _muraqabah_pass(datetime.now(UTC))
                except Exception as exc:
                    logger.warning("Muraqabah pass failed: %s", exc)
            try:
                await _remind_held()
            except Exception as exc:  # noqa: BLE001 - the held actions stay listed in MIZAN
                logger.warning("Held-action reminders not sent: %s", exc)
            try:
                from phone import calls as phone_calls

                # Calls past their longest length with no report: asked of Twilio, settled.
                await phone_calls.sweep()
            except Exception as exc:  # noqa: BLE001 - asked again in a minute
                logger.warning("Phone calls not settled: %s", type(exc).__name__)
            await asyncio.sleep(60)

    watch_task = asyncio.create_task(watch_for_users())

    async def poll_inboxes() -> None:
        # Inbox: each person's own mail, read every 10 minutes for those who turned it
        # on (one loop; per-account backoff after failures; docs/inbox.md).
        from inbox import service as inbox_service

        def active(owner: str) -> bool:
            record = auth.get_user(owner)
            return record is not None and record.enabled

        await asyncio.sleep(45)
        while True:
            try:
                await inbox_service.poll_due(active)
            except Exception as exc:  # noqa: BLE001 - the next pass tries again
                logger.warning("Inbox poll pass failed: %s", type(exc).__name__)
            await asyncio.sleep(60)

    inbox_task = asyncio.create_task(poll_inboxes())

    # Bab: the Telegram bot, when a token is set (long polling, no webhook).
    telegram_stop = asyncio.Event()
    telegram_task = None
    if os.getenv("TELEGRAM_BOT_TOKEN") and os.getenv("MIZAN_TELEGRAM", "on").lower() not in {
        "off",
        "0",
        "false",
        "no",
    }:
        global _telegram_bot
        from gateway import store as bab_store
        from gateway.telegram import TelegramBot

        _telegram_bot = TelegramBot(
            os.environ["TELEGRAM_BOT_TOKEN"],
            bab_store.store(),
            _bab_turn,
            _bab_decide,
            hear=_bab_hear,
        )
        telegram_task = asyncio.create_task(_telegram_bot.run(telegram_stop))

    # Bab: email, when MIZAN's own mailbox is configured (IMAP polling + SMTP).
    mail_task = None
    if os.getenv("MIZAN_EMAIL", "on").lower() not in {"off", "0", "false", "no"}:
        from gateway import mail as bab_mail

        mail_config = bab_mail.MailConfig.from_env()
        if mail_config is not None:
            global _mail_bot
            from gateway import store as bab_mail_store

            _mail_bot = bab_mail.MailBot(
                mail_config,
                bab_mail_store.store(),
                functools.partial(_bab_turn, channel="email"),
            )
            mail_task = asyncio.create_task(_mail_bot.run(telegram_stop))

    # Bab: WhatsApp (official Cloud API, webhook), when Meta's credentials are set.
    from gateway import whatsapp as bab_whatsapp

    whatsapp_config = bab_whatsapp.WhatsAppConfig.from_env()
    if whatsapp_config is not None and os.getenv("MIZAN_WHATSAPP", "on").lower() not in {
        "off",
        "0",
        "false",
        "no",
    }:
        global _whatsapp_bot
        from gateway import store as bab_whatsapp_store

        _whatsapp_bot = bab_whatsapp.WhatsAppBot(
            whatsapp_config,
            bab_whatsapp_store.store(),
            functools.partial(_bab_turn, channel="whatsapp"),
        )

    # Bab: Slack, when both tokens are set (Socket Mode: outbound, no public URL).
    slack_task = None
    if (
        os.getenv("SLACK_BOT_TOKEN")
        and os.getenv("SLACK_APP_TOKEN")
        and os.getenv("MIZAN_SLACK", "on").lower() not in {"off", "0", "false", "no"}
    ):
        global _slack_bot
        from agents import steering
        from gateway import store as bab_slack_store
        from gateway.slack import SlackBot
        from security.approvals import always_ask_tools, broker

        _slack_bot = SlackBot(
            os.environ["SLACK_BOT_TOKEN"],
            os.environ["SLACK_APP_TOKEN"],
            bab_slack_store.store(),
            _bab_slack_turn,
            functools.partial(_bab_decide, via="slack"),
            broker.resolve,
            project=_bab_project,
            steer=steering.offer,
            unread=steering.unread,
            always_ask=always_ask_tools,
        )
        slack_task = asyncio.create_task(_slack_bot.run(telegram_stop))

    from connectors.manager import manager as connector_manager

    def _connector_owner_roles(user_id: str) -> list[str] | None:
        # Launch-time checks (a host stdio server) read the owner's roles now.
        record = auth.get_user(user_id)
        return list(record.roles) if record is not None and record.enabled else None

    connector_manager.role_lookup = _connector_owner_roles
    connector_manager.start()
    sakk_task = asyncio.create_task(_sakk_daily())
    from core import telemetry

    # OpenTelemetry export, only when an OTLP endpoint is set (docs/telemetry.md).
    telemetry.configure()

    logger.info("MIZAN ready - Bismillah!")

    # The MCP server's calls run in its manager's task group (docs/mcp-server.md).
    async with _mcp_manager.run():
        yield  # App is running

    # Shutdown
    await connector_manager.shutdown()
    from security import katib

    # Run records handed to the writer are written before the process ends.
    await asyncio.to_thread(katib.flush, 10.0)
    from core import telemetry

    await asyncio.to_thread(telemetry.shutdown)  # sends the spans still batched
    if model_limits_task is not None:
        model_limits_task.cancel()
    if iqtibas_task is not None:
        iqtibas_task.cancel()
    if memory_maintenance_task is not None:
        memory_maintenance_task.cancel()
    self_review_task.cancel()
    rest_task.cancel()
    watch_task.cancel()
    inbox_task.cancel()
    sakk_task.cancel()
    telegram_stop.set()
    if mail_task is not None:
        mail_task.cancel()
    if _whatsapp_bot is not None:
        await _whatsapp_bot.close()
    if telegram_task is not None and _telegram_bot is not None:
        telegram_task.cancel()
        await _telegram_bot.close()
    if slack_task is not None and _slack_bot is not None:
        try:
            # The stop event closes the Socket Mode connection; give it a moment.
            await asyncio.wait_for(slack_task, timeout=5)
        except (TimeoutError, asyncio.CancelledError):
            slack_task.cancel()
        await _slack_bot.close()
    await learning_service.stop()
    if task_worker:
        await task_worker.stop()
        logger.info("[QUEUE] Task worker stopped")
    await event_bus.emit("system.shutdown", {})

    # Persist Masalik neural pathways to disk before shutdown
    try:
        if hasattr(memory, "masalik"):
            memory.masalik.save_to_disk()
            logger.info("[MASALIK] Neural pathways persisted to disk")
    except Exception as e:
        logger.warning(f"[MASALIK] Failed to save pathways: {e}")

    # Persist agent profiles
    try:
        for agent in active_agents.values():
            await memory.save_agent_profile(
                {
                    "id": agent.id,
                    "name": agent.name,
                    "role": agent.role,
                    "nafs_level": agent.nafs_level,
                    "capabilities": list(agent.tools.keys()),
                    "total_tasks": agent.total_tasks,
                    "success_rate": agent.success_rate,
                    "error_count": agent.error_count,
                    "learning_iterations": agent.learning_iterations,
                    "config": agent.config or {},
                }
            )
        logger.info(f"[AGENTS] {len(active_agents)} agent profiles persisted")
    except Exception as e:
        logger.warning(f"[AGENTS] Failed to persist profiles: {e}")

    await plugin_manager.unload_all()
    await scheduler.stop()
    logger.info("MIZAN shutdown complete")


# ===== APP INITIALIZATION =====

# Every shipped API route requires a principal unless explicitly public.
_PUBLIC_API = {
    "/",
    "/api/health",
    "/api/auth/login",
    "/api/auth/register",
    "/api/auth/signup",
    "/api/auth/recover",
    "/api/auth/forgot",
    "/api/auth/reset",
    "/api/auth/email/confirm",
    "/api/v1/root-analyze",
    "/api/v1/tokenize",
    "/api/v1/q28-features",
    "/api/openapi.json",
    "/api/docs",
    # Authorization servers redirect the browser here; the single-use OAuth
    # state (not a session) identifies the waiting connector, and the page
    # finishes with the person's own credential (/api/connectors/oauth/complete).
    "/api/connectors/oauth/callback",
    # MIZAN's OAuth client metadata document (its URL is MIZAN's client ID).
    "/api/connectors/oauth/client-metadata.json",
}
# Dev-server previews: the capability in the path is the credential, and every
# response carries a CSP sandbox (opaque origin), so no session is involved.
_PUBLIC_API_PREFIXES = ("/api/workspaces/preview/",)
# Read-only pages anyone may see (the reliability scorecard, signed Sakk roots).
_OPEN_API_PREFIXES = ("/api/public/",)
# Writes under an admin-only write prefix that every person makes on their own things
# (the Skill Recorder's drafts of their own runs: docs/skill-recorder.md).
_OWNER_WRITES = ("/api/skills/drafts", "/api/skills/recordings")
_ADMIN_PREFIXES = (
    "/api/status",
    "/api/cookbook",
    "/api/harness",
    "/api/integrations",
    "/api/nafs",
    "/api/settings",
    "/api/security",
    "/api/plugins",
    "/api/training",
    "/api/owned/support",
    "/api/owned/reviews",
    "/api/owned/retract",
    "/api/owned/export",
    "/api/owned/research",
    "/api/owned/learning",
    # Schedules (/api/automation/jobs) are everyone's own; webhooks stay with administrators.
    "/api/automation/webhooks",
    "/api/channels",
    "/api/gateway",
    "/api/doctor",
    "/api/events",
    "/api/hooks",
    "/api/middleware",
    "/api/extensibility",
    "/api/tasks",
    "/api/memory",
    "/api/queue",
    "/api/federation",
    "/api/plan",
    "/api/perception",
    "/api/knowledge",
    "/api/shura",
)


async def enforce_api_access(request: HTTPConnection):
    if request.scope["type"] == "websocket":
        yield
        return
    if request.url.path in _PUBLIC_API or request.url.path.startswith(
        _PUBLIC_API_PREFIXES + _OPEN_API_PREFIXES
    ):
        yield
        return
    principal = await require_auth(
        request.headers.get("authorization"), request.headers.get("x-api-key")
    )
    path = request.url.path
    administrative = path.startswith(_ADMIN_PREFIXES) or path == "/api/version"
    if request.scope.get("method") not in {"GET", "HEAD", "OPTIONS"}:
        # /api/agents is not here: everyone may make agents of their own, and each
        # agent route checks that the caller owns the agent (or is an administrator).
        administrative |= path.startswith(
            (
                "/api/providers",
                "/api/preferences",
                "/api/skills",
                "/api/sandbox",
                "/api/memory",
            )
        ) and not path.startswith(_OWNER_WRITES)
    if administrative and not principal.has_role("admin"):
        raise HTTPException(403, "Administrator role required")
    binding = bind_principal(principal)
    try:
        yield
    finally:
        reset_principal(binding)


app = FastAPI(
    title="MIZAN (ميزان) - Agentic Personal AI",
    description=(
        "MIZAN's API. Sign in with POST /api/auth/login and send "
        "`Authorization: Bearer <token>` (or `X-API-Key`). Who may call each route: "
        "docs/api-reference.md. Measured reliability: /api/public/reliability."
    ),
    version=__version__,
    lifespan=lifespan,
    dependencies=[Depends(enforce_api_access)],
    # Under /api/, where the proxy sends requests to the backend (the site's own
    # /docs is the web app).
    openapi_url="/api/openapi.json",
    docs_url="/api/docs",
    redoc_url=None,
)

# ===== SECURITY INITIALIZATION =====

security_config = SecurityConfig.from_env()
wali = WaliGuardian(security_config)
auth = MizanAuth(
    secret_key=security_config.secret_key,
    expiry_hours=security_config.jwt_expiry_hours,
)
izn = IznPermission()
validator = InputValidator(max_input_length=security_config.max_input_length)


class _OriginBoundCORS(CORSMiddleware):
    """Starlette sends Access-Control-Allow-Credentials on every response that
    has an Origin header, matched or not; it is sent here only together with
    a matched, echoed origin."""

    async def simple_response(self, scope, receive, send, request_headers) -> None:
        origin = request_headers.get("origin", "")
        if self.is_allowed_origin(origin):
            await super().simple_response(scope, receive, send, request_headers)
            return

        async def without_credentials(message):
            if message["type"] == "http.response.start":
                message["headers"] = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.lower() != b"access-control-allow-credentials"
                ]
            await send(message)

        await super().simple_response(scope, receive, without_credentials, request_headers)


# CORS - configurable, not wildcard
app.add_middleware(
    _OriginBoundCORS,
    allow_origins=security_config.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "PUT"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-API-Key",
        "X-Mizan-Chat-Id",
        "Idempotency-Key",
    ],
)

# ===== GLOBAL STATE =====
memory = DhikrMemorySystem(db_path=os.getenv("DB_PATH", "/data/mizan_memory.db"))
knowledge_graph = KnowledgeGraph(db_path=os.getenv("DB_PATH", "/data/mizan_memory.db"))
context_manager = ContextManager()
planner = TafakkurPlanner()
balancer = MizanBalancer()
shura = ShuraCouncil()
active_agents: dict[str, Any] = {}
active_sessions: dict[str, dict] = {}
scheduler = QadrScheduler()
trigger_manager = TriggerManager()
skill_registry = SkillRegistry()

# New Quranic system instances
yaqin_engine = YaqinEngine()
qalb_engine = QalbEngine()
federation = AgentFederation()
thinking_stream = ThinkingStream()

# Task queue + worker
task_queue = MizanTaskQueue(db_path=os.getenv("QUEUE_DB_PATH", "/data/mizan_queue.db"))
task_worker: TaskWorker | None = None


# ===== AUTHENTICATION BEFORE THE BODY =====


@app.middleware("http")
async def credentials_first(request: Request, call_next):
    """A request with no valid credential is answered 401 before its body is
    read, so a malformed body from an unknown caller is never parsed (route
    dependencies run only after the body). Roles are still checked by
    ``enforce_api_access``."""
    path = request.url.path
    if (
        request.method == "OPTIONS"
        or not path.startswith("/api/")
        or path in _PUBLIC_API
        or path.startswith(_PUBLIC_API_PREFIXES + _OPEN_API_PREFIXES)
        or auth.extract_token(
            request.headers.get("authorization"), request.headers.get("x-api-key")
        )
    ):
        return await call_next(request)
    refusal = _credential_refusal(
        request.headers.get("authorization"), request.headers.get("x-api-key")
    )
    return JSONResponse(status_code=401, content=error_body(401, refusal))


def _credential_refusal(authorization: str | None, api_key: str | None) -> str:
    """Why a credential is refused, in plain words: an account whose deletion has
    begun refuses its own genuine credentials from that moment."""
    owner = auth.credential_owner(authorization, api_key)
    if owner and auth.being_deleted(owner):
        return "This account is being deleted."
    return "Authentication required"


# ===== SECURITY HEADERS MIDDLEWARE =====


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    """Add security headers to all responses"""
    response = await call_next(request)

    if request.url.path.startswith(_PUBLIC_API_PREFIXES):
        # Previews are framed by Mizan itself and keep their own sandbox policy.
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    # Prevent clickjacking attacks
    response.headers["X-Frame-Options"] = "DENY"

    # Prevent MIME type sniffing
    response.headers["X-Content-Type-Options"] = "nosniff"

    # Enable browser XSS protection
    response.headers["X-XSS-Protection"] = "1; mode=block"

    # Strict transport security (HTTPS only)
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    # Content Security Policy (the API's docs page loads Swagger UI from jsDelivr)
    cdn = " https://cdn.jsdelivr.net" if request.url.path == "/api/docs" else ""
    response.headers["Content-Security-Policy"] = (
        f"default-src 'self'; script-src 'self' 'unsafe-inline'{cdn}; "
        f"style-src 'self' 'unsafe-inline'{cdn}; img-src 'self' data:{cdn and ' https://fastapi.tiangolo.com'}"
    )

    # Referrer policy (a route may set a stricter one: share links send none)
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")

    # Permissions policy
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"

    return response


# ===== OBSERVABILITY (Loop 11): request ring + structured event line =====


@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    """Record outcome into the bounded ring; chat/verifier events also get
    one structured JSON log line carrying the requestId (no content/secrets)."""
    from observability import RING, log_event

    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    started = time.perf_counter()
    response = await call_next(request)
    latency_ms = (time.perf_counter() - started) * 1000
    path = request.url.path
    if path.startswith("/api/"):
        RING.record(
            path=path, status=response.status_code, latency_ms=latency_ms, request_id=request_id
        )
        if path.startswith(("/api/chat", "/api/verifier")):
            log_event(
                "http_request",
                request_id=request_id,
                method=request.method,
                path=path,
                status=response.status_code,
                latency_ms=round(latency_ms, 3),
            )
    response.headers.setdefault("X-Request-Id", request_id)
    return response


# ===== GLOBAL EXCEPTION HANDLER =====


# One error shape on every route: FastAPI's `detail` (what clients already
# read) and a stable `error` object: a machine code, the status, a sentence.
_ERROR_CODES = {
    400: "bad_request",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "too_large",
    422: "invalid_request",
    429: "rate_limited",
    500: "internal",
    502: "upstream_failed",
    503: "unavailable",
}


def error_body(status: int, detail: Any) -> dict:
    # A detail that carries its own message ({"code", "message"}) gives the envelope that
    # message, so the two never disagree.
    said = detail.get("message") if isinstance(detail, dict) else None
    message = (
        detail
        if isinstance(detail, str)
        else said
        if isinstance(said, str)
        else "The request is not valid"
    )
    return {
        "detail": detail,
        "error": {
            "code": _ERROR_CODES.get(status, "error" if status >= 400 else "ok"),
            "status": status,
            "message": message,
        },
    }


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(exc.status_code, exc.detail),
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    # Where and why, never the input itself: a 10 MB image must not come back
    # as a 14 MB error, and a rejected value is not echoed to the caller.
    errors = [
        {key: value for key, value in error.items() if key not in ("input", "ctx", "url")}
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content=error_body(422, jsonable_encoder(errors)))


@app.exception_handler(runtime_settings.ConfigError)
async def config_error_handler(request: Request, exc: runtime_settings.ConfigError):
    # A setting MIZAN cannot use: named, so an administrator can fix it, never papered
    # over with some default. The message says what is wrong, never the value itself.
    detail = {"code": exc.code, "key": exc.key, "message": str(exc)}
    logger.error("config_invalid key=%s path=%s", exc.key, request.url.path)
    return JSONResponse(status_code=503, content=error_body(503, detail))


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global exception handler - never expose stack traces"""
    import traceback

    logger.error(f"Unhandled exception: {exc}\n{traceback.format_exc()}")
    detail = str(exc) if os.getenv("DEBUG") else "An unexpected error occurred"
    return JSONResponse(status_code=500, content=error_body(500, detail))


# ===== AUTH DEPENDENCY =====


async def get_current_user(
    authorization: str | None = Header(None),
    x_api_key: str | None = Header(None, alias="X-API-Key"),
) -> TokenPayload | None:
    """
    Extract user from auth headers.
    Returns None if no auth (allows open access with optional auth).
    For protected endpoints, use require_auth instead.
    """
    return await require_auth(authorization, x_api_key)


async def require_auth(
    authorization: str | None = Header(None),
    x_api_key: str | None = Header(None, alias="X-API-Key"),
) -> TokenPayload:
    """Require authentication - raises 401 if not authenticated"""
    token = auth.extract_token(authorization, x_api_key)
    if not token:
        raise HTTPException(401, _credential_refusal(authorization, x_api_key))
    set_request_roles(token.roles)
    return token


# ===== PYDANTIC MODELS (with validation) =====

AGENT_PROVIDER_PATTERN = r"^(anthropic|openrouter|openai|xai|meta|ollama|llamacpp|vllm|lmstudio|ruh|ruh-remote|qwen3|mizan-hybrid|mizan-owned|mizan-minimind)$"


AGENT_TYPE_PATTERN = (
    r"^(super|khalifah|general|browser|research|code|communication|wakil|mubashir|mundhir|"
    r"katib|rasul)$"
)


class AgentCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    type: str = Field(default="super", pattern=AGENT_TYPE_PATTERN)
    provider: str | None = Field(default=None, pattern=AGENT_PROVIDER_PATTERN)
    model: str | None = Field(default=None, min_length=1, max_length=200)
    system_prompt: str | None = Field(None, max_length=10000)
    # The tools this agent is made for: its settings.tools_allow when that is not given.
    capabilities: list[str] = Field(default_factory=list, max_length=200)
    settings: AgentSettingsPatch | None = None
    # Shared with everyone (administrators only; anyone else's agent is their own).
    shared: bool | None = None
    # No model of its own: it uses MIZAN's default model and moves when that changes.
    follow_default: bool = False

    @model_validator(mode="after")
    def _follow_or_choose(self) -> "AgentCreate":
        if self.follow_default and (self.provider is not None or self.model is not None):
            raise ValueError("Choose a model, or follow MIZAN's default model, not both")
        return self


class AgentUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    model: str | None = Field(None, max_length=200)
    system_prompt: str | None = Field(None, max_length=10000)
    # Merged key by key; a key sent as null goes back to its default.
    settings: AgentSettingsPatch | None = None


class AgentExportBody(BaseModel):
    """One agent in ``mizan-agent/1``: no keys, no memory, no record."""

    name: str = Field(..., min_length=1, max_length=100)
    type: str = Field(default="general", pattern=AGENT_TYPE_PATTERN)
    provider: str | None = Field(default=None, pattern=AGENT_PROVIDER_PATTERN)
    model: str | None = Field(default=None, min_length=1, max_length=200)
    system_prompt: str | None = Field(None, max_length=10000)
    settings: AgentSettingsPatch | None = None


class TaskRequest(BaseModel):
    task: str = Field(..., min_length=1, max_length=50000)
    agent_id: str | None = None
    context: dict | None = None
    parallel: bool = False


class ChatMessage(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    content: str = Field(..., min_length=1, max_length=50000)
    agent_id: str | None = None
    model_override: str | None = Field(None, max_length=200)
    # The browser's IANA timezone, for dates MIZAN states itself (Tadbir Waqt).
    timezone: str | None = Field(None, max_length=64, pattern=r"^[A-Za-z0-9_+\-/]+$")


class ImageIn(BaseModel):
    media_type: str = Field("image/png", pattern=r"^image/(png|jpeg|jpg|webp|gif)$")
    # base64 of the file, with or without a data: prefix (10 MB of image at most)
    data: str = Field(..., min_length=8, max_length=14_000_000)


class DocumentIn(BaseModel):
    """A document attached to a chat message (Qira'ah): its name as shown and its bytes.
    What kind of file it is comes from the bytes, never from the name."""

    name: str = Field(..., min_length=1, max_length=255)
    # base64 of the file, with or without a data: prefix (10 MB of file at most)
    data: str = Field(..., min_length=4, max_length=14_000_000)


class ContextBlockIn(BaseModel):
    """Text the client sends beside a message (its own context, say an open file or a
    selection): outside data the model reads, never the person's words."""

    kind: str = Field(..., pattern=r"^[a-z_]{1,32}$")
    text: str = Field(..., min_length=1, max_length=32_768)


class ClientToolIn(BaseModel):
    """A tool the client runs on the person's own machine (agents/client_tools.py)."""

    name: str = Field(..., pattern=r"^[a-z][a-z0-9_]{0,47}$")
    description: str = Field(..., min_length=1, max_length=1000)
    input_schema: dict[str, Any]
    # True only for a tool that changes nothing: plan mode offers only these, and they
    # run without asking. Every other client tool is a change, asked as the mode says.
    read_only: bool = False

    @model_validator(mode="after")
    def _schema(self) -> "ClientToolIn":
        if self.input_schema.get("type") != "object":
            raise ValueError("input_schema must be a JSON Schema with type object")
        if len(json.dumps(self.input_schema)) > CLIENT_TOOL_SCHEMA_BYTES:
            raise ValueError(f"input_schema is over {CLIENT_TOOL_SCHEMA_BYTES} bytes")
        return self


class ClientWorkspace(BaseModel):
    # A label for the person's project, shown on approval cards; never a path.
    name: str = Field(..., min_length=1, max_length=100)


CLIENT_TOOL_SCHEMA_BYTES = 8_192
CLIENT_TOOLS_BYTES = 49_152


class CodingFix(BaseModel):
    """An error the person asked MIZAN to fix ("Fix with MIZAN" on the preview)."""

    source: str = Field("preview", pattern=r"^(preview|server|terminal)$")
    error: str = Field(..., min_length=1, max_length=8000)


class StreamChatMessage(ChatMessage):
    # One UUID per user action: a client that resends it after an ambiguous
    # network failure never creates a second model call. A client that omits
    # it gets one made here (sent back in every event), and its retries are
    # new requests.
    request_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    workspace_id: str | None = Field(None, min_length=1, max_length=100)
    # Izn for interactive chats: auto | auto_edits | ask | plan. Omitted keeps
    # the legacy behaviour (no prompts) for older clients.
    permission_mode: str | None = Field(None, pattern=r"^(auto|auto_edits|ask|plan)$")
    # Images the user attached (Basar): shown to the model with this message.
    images: list[ImageIn] = Field(default_factory=list, max_length=4)
    # Documents the user attached (Qira'ah): PDF, text, Markdown or CSV, read on the
    # server and given to the model as outside data with this message and the next.
    documents: list[DocumentIn] = Field(default_factory=list, max_length=4)
    # The client's own context (Qira'ah, same path as documents): fenced as outside data and
    # labelled with its kind; not saved as the person's words, not learned from, not read by Fahm.
    context_blocks: list[ContextBlockIn] = Field(default_factory=list, max_length=8)
    # The agents' internal telemetry ("thinking" events, cognitive scores) is
    # sent only when asked for (the web app's thinking panel); by default the
    # stream carries the answer, its status and its receipts.
    thinking: bool = False
    # An evaluation: no recall of other chats, nothing learned, nothing captured
    # as a training candidate (memory/stateless.py). Reported in usage.memory.
    stateless: bool = False
    # Buttons, never words (Fahm reads "go ahead" as conversation): the person approved
    # the plan the last answer made, or asks MIZAN to fix an error its project showed.
    # Either gives the request to the model with the project's tools (Tadbir).
    plan_approved: bool = False
    fix: CodingFix | None = None
    # A button, never words: continue this person's interrupted run (Katib) without
    # repeating a tool call it finished (agents/siyaq.py, docs/agentic-coding.md).
    continue_run: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")
    # A button, never words: the message is a request MIZAN's previous answer offered (an
    # ```ask line, AskCards.tsx), so it is an action to map even when Fahm reads its words
    # as conversation (a long query after "search the web for" outweighs the asking words).
    ask: bool = False
    # Deep research (docs/research.md): a toggle and its cost confirmation, both
    # buttons; research_max_angles caps the angles below the effort class's limit.
    research: bool = False
    research_confirmed: bool = False
    research_max_angles: int | None = Field(None, ge=1, le=5)
    # The effort this message's run uses in place of the agent's own (the coding status
    # bar, docs/coding-workspaces.md); omitted keeps the agent's.
    effort: str | None = Field(None, pattern=r"^(low|medium|high|xhigh|max)$")
    # A remote client's own tools, run on the person's machine and answered with
    # POST /api/chat/client-tools/{call_id} (docs/api-testing.md, Client tools).
    client_tools: list[ClientToolIn] = Field(default_factory=list, max_length=24)
    workspace: ClientWorkspace | None = None

    @model_validator(mode="after")
    def _client_tools(self) -> "StreamChatMessage":
        names = [tool.name for tool in self.client_tools]
        if len(names) != len(set(names)):
            raise ValueError("client_tools names must be unique")
        if sum(len(json.dumps(t.model_dump())) for t in self.client_tools) > CLIENT_TOOLS_BYTES:
            raise ValueError(f"client_tools are over {CLIENT_TOOLS_BYTES} bytes together")
        return self

    @model_validator(mode="after")
    def _coding_button(self) -> "StreamChatMessage":
        if (self.plan_approved or self.fix) and self.permission_mode in (None, "plan"):
            raise ValueError("plan_approved and fix need a permission_mode that allows changes")
        if self.plan_approved and self.fix:
            raise ValueError("Send plan_approved or fix, not both")
        if self.ask and (self.plan_approved or self.fix):
            raise ValueError("Send ask alone, not with plan_approved or fix")
        return self


class IntegrationCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    type: str = Field(..., pattern=r"^(mcp|openai|anthropic|openrouter|ollama|webhook|email)$")
    config: dict = {}
    enabled: bool = True


class MemoryQuery(BaseModel):
    query: str = Field(..., min_length=1, max_length=5000)
    memory_type: str | None = Field(None, pattern=r"^(episodic|semantic|procedural)$")
    agent_id: str | None = None
    limit: int = Field(default=10, ge=1, le=100)


class MemoryStore(BaseModel):
    content: str = Field(..., min_length=1, max_length=50000)
    memory_type: str = Field(default="semantic", pattern=r"^(episodic|semantic|procedural)$")
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    tags: list[str] = []
    expires: str = Field(default="", max_length=40)


class DaftarEdit(BaseModel):
    content: str | None = Field(None, min_length=1, max_length=50000)
    tags: list[str] | None = None
    expires: str | None = Field(None, max_length=40)


class DaftarForget(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=500)
    topic: str = Field(default="", max_length=200)
    confirm: bool = False


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=200)


MINIMUM_AGE = 16  # the owner's decision of 30 Oct 2026 (docs/consent.md)


class RegisterRequest(LoginRequest):
    invite: str = Field("", max_length=100, description="One-time invite code (invite mode).")
    # The same rule as EmailRequest.address, or empty: a newline never reaches a header.
    email: str = Field(
        "",
        max_length=254,
        pattern=r"^(|[^@\s]+@[^@\s]+\.[^@\s]+)$",
        description="Optional, only where the server can send mail.",
    )
    age_16_or_older: bool = Field(
        False, description=f"The person confirms they are {MINIMUM_AGE} or older."
    )


class ShuraRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=10000)
    context: dict = {}


def _checked_zone(value: str | None) -> str | None:
    from automation.qadr import valid_zone

    if value and not valid_zone(value):
        raise ValueError("Unknown time zone (use an IANA name such as Europe/London)")
    return value or None


class ScheduleJobRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    cron: str = Field(..., min_length=1, max_length=100)
    task: str = Field(..., min_length=1, max_length=10000)
    agent_id: str | None = None
    # One of your coding projects the job works on, checked as yours now and at each
    # run; fresh_copy: each run works on a new copy of it (docs/automation.md).
    workspace_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    fresh_copy: bool = False
    # Your time zone: the cron is read on your clock, so 09:00 stays 09:00 when the
    # clocks change (none: UTC).
    tz: str | None = Field(default=None, max_length=64)

    @field_validator("tz")
    @classmethod
    def _known_zone(cls, value: str | None) -> str | None:
        return _checked_zone(value)


class JobUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    cron: str | None = Field(default=None, min_length=1, max_length=100)
    task: str | None = Field(default=None, min_length=1, max_length=10000)
    agent_id: str | None = None
    enabled: bool | None = None
    # The job's project, changed by its owner only: sent as null it takes the project
    # off (read from the fields sent, so null is a change, not "left out").
    workspace_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    fresh_copy: bool | None = None
    # Its zone; sent as null, back to UTC (left out, unchanged).
    tz: str | None = Field(default=None, max_length=64)

    @field_validator("tz")
    @classmethod
    def _known_zone(cls, value: str | None) -> str | None:
        return _checked_zone(value)


class WebhookCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    task_template: str = Field(..., min_length=1, max_length=10000)
    agent_id: str | None = None
    # Calls must then be signed with it (HMAC-SHA256 of the raw body). Your own
    # (e.g. the one a GitHub webhook has), or `signed: true` for MIZAN to make one.
    secret: str | None = Field(default=None, min_length=16, max_length=256)
    signed: bool = False

    @field_validator("secret", mode="before")
    @classmethod
    def _blank_is_no_secret(cls, value):
        # Clients that sent "" for "no secret" before keep working.
        return None if isinstance(value, str) and not value.strip() else value


class WebhookUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    task_template: str | None = Field(default=None, min_length=1, max_length=10000)
    agent_id: str | None = None
    enabled: bool | None = None


class SkillInstallRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)


class MultimodalInput(BaseModel):
    """Input for multimodal perception analysis (text + image + audio)."""

    text: str = Field(default="", max_length=50000)
    image_base64: str | None = None  # base64-encoded image
    audio_base64: str | None = None  # base64-encoded audio
    media_type: str = Field(default="image/png", max_length=50)
    agent_id: str | None = None
    qalb_state: str = Field(default="", max_length=50)

    # NOTE: Startup and shutdown logic is handled by the lifespan context manager above.


# ===== WEBSOCKET MANAGER =====


class ConnectionManager:
    def __init__(self, max_connections: int = 50):
        self.connections: dict[str, WebSocket] = {}
        self.max_connections = max_connections
        self.owners: dict[str, str] = {}

    async def connect(self, ws_id: str, websocket: WebSocket) -> bool:
        if len(self.connections) >= self.max_connections:
            await websocket.close(code=1013, reason="Max connections reached")
            return False
        await websocket.accept()
        self.connections[ws_id] = websocket
        return True

    def disconnect(self, ws_id: str):
        self.connections.pop(ws_id, None)
        self.owners.pop(ws_id, None)

    async def send(self, ws_id: str, data: dict) -> bool:
        ws = self.connections.get(ws_id)
        if ws:
            try:
                await ws.send_json(json.loads(json.dumps(data, default=str)))
                return True
            except Exception:
                logger.error("WebSocket send failed for %s", ws_id, exc_info=True)
                self.disconnect(ws_id)
        return False

    async def send_required(self, ws_id: str, data: dict):
        if not await self.send(ws_id, data):
            raise asyncio.CancelledError("WebSocket delivery stopped")

    async def broadcast(self, data: dict):
        owner = current_user_id()
        session_id = data.get("session_id")
        if session_id:
            owner = await memory.session_owner(session_id)
            if not owner:
                return
        disconnected = []
        for ws_id, ws in list(self.connections.items()):
            if not owner or self.owners.get(ws_id) != owner:
                continue
            try:
                await ws.send_json(json.loads(json.dumps(data, default=str)))
            except Exception:
                logger.error("WebSocket broadcast failed for %s", ws_id, exc_info=True)
                disconnected.append(ws_id)
        for ws_id in disconnected:
            self.disconnect(ws_id)


manager = ConnectionManager(max_connections=security_config.ws_max_connections)


# ===== AUTH ROUTES =====


# Failed sign-ins, counted per client and per account name: five a minute,
# then 429 with Retry-After (a forwarded client address can be forged, the
# account name cannot be spread). A successful sign-in costs nothing.
_login_failures = RateLimiter(per_minute=5, burst=5)


class _SettingLimiter(RateLimiter):
    """A token bucket whose rate is an administrator's setting, read on every check."""

    def __init__(self, setting: str, default: int):
        super().__init__(per_minute=default, burst=max(10, default // 3))
        self.setting, self.default = setting, default

    def _sync(self) -> None:
        try:
            rate = int(float(os.getenv(self.setting, str(self.default))))
        except (TypeError, ValueError, OverflowError):
            rate = self.default
        self.per_minute = max(1, min(rate, 10_000))
        self.burst = max(10, self.per_minute // 3)

    def check(self, key: str) -> bool:
        self._sync()
        return bool(super().check(key))

    def peek(self, key: str) -> float:
        self._sync()
        return float(super().peek(key))


# Chat messages per signed-in user (each message may start model work):
# MIZAN_CHAT_PER_MINUTE, default 60.
_chat_messages = _SettingLimiter("MIZAN_CHAT_PER_MINUTE", 60)


def _rate_headers(limiter: RateLimiter, key: str) -> dict[str, str]:
    remaining = max(0, int(limiter.peek(key)))
    headers = {"RateLimit-Limit": str(limiter.per_minute), "RateLimit-Remaining": str(remaining)}
    wait = limiter.wait_seconds(key)
    if wait:
        headers["Retry-After"] = str(wait)
        headers["RateLimit-Reset"] = str(wait)
    return headers


@app.post("/api/auth/login")
async def login(req: LoginRequest, request: Request):
    """Authenticate and get JWT token"""
    from security import accounts

    client = limit_key(request.client.host) if request.client else "unknown"
    keys = (f"ip:{client}", f"user:{req.username.casefold()}")
    for key in keys:
        if _login_failures.peek(key) < 1:
            raise HTTPException(
                429,
                "Too many failed sign-ins; try again later",
                headers=_rate_headers(_login_failures, key),
            )
    user = auth.authenticate(req.username, req.password)
    if not user:
        for key in keys:
            _login_failures.check(key)
        # A keyed tag, never the typed name (it may be a password typed in the wrong field).
        tag = accounts.name_tag(req.username)
        wali.audit.log("login_failed", {"name_hmac": tag}, severity="warning")
        # Add delay on failed login to prevent brute force attacks
        await asyncio.sleep(1)
        raise HTTPException(
            401, "Invalid credentials", headers=_rate_headers(_login_failures, keys[1])
        )

    token = auth.create_token(user)
    wali.audit.log("login_success", {"username": req.username, "user_id": user.id})
    return {"token": token, "user_id": user.id, "username": user.username, "roles": user.roles}


# Sign-ups per client address (a forged forwarded address cannot be spread across
# names, but a person can make a few accounts, not thousands): 5 a minute by default.
_signup_attempts = RateLimiter(per_minute=5, burst=5)
# Open sign-ups per client address per UTC day, keyed like the login limiter: each
# account may spend the built-in daily limit, so this bounds what one address gains by
# making accounts (MIZAN_BUDGET_ALL_DAILY_USD bounds everyone together). An invite is
# an administrator's own choice and is not counted.
SIGNUPS_PER_DAY = 3
_signup_days: dict[str, tuple[str, int]] = {}
# Recovery, reset and forgot-password answers: counted like failed sign-ins.
_recovery_failures = RateLimiter(per_minute=5, burst=5)
# Mail MIZAN sends for accounts (confirmations, resets): three an hour per person and
# per address, so nobody can make MIZAN's mailbox flood an address.
_account_mail = RateLimiter(per_minute=3 / 60, burst=3)


def _signups_today(key: str) -> int:
    day, count = _signup_days.get(key, ("", 0))
    return count if day == datetime.now(UTC).date().isoformat() else 0


def _count_signup(key: str) -> None:
    today = datetime.now(UTC).date().isoformat()
    for old in [k for k, (day, _) in _signup_days.items() if day != today]:
        del _signup_days[old]
    _signup_days[key] = (today, _signups_today(key) + 1)


def _until_utc_midnight() -> int:
    now = datetime.now(UTC)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int((tomorrow - now).total_seconds()))


def _mail_wait(user_id: str, address: str) -> int:
    """0 when one more account mail may go to this person and address (and counts it),
    else the seconds until one may."""
    from security import accounts

    keys = (f"mail-user:{user_id}", f"mail-to:{accounts.digest(address.strip().lower())}")
    wait = int(max(_account_mail.wait_seconds(key) for key in keys))
    if wait:
        return wait
    for key in keys:
        _account_mail.check(key)
    return 0


def _signup_mode() -> str:
    mode = os.getenv("MIZAN_SIGNUP", "open").strip().lower()
    return mode if mode in {"open", "invite", "closed"} else "open"


def _client_key(request: Request, prefix: str) -> str:
    """The key of an account limit (sign-ups, recovery tries): the client's address,
    an IPv6 client's /64."""
    return f"{prefix}:{limit_key(request.client.host) if request.client else 'unknown'}"


def _limited(limiter: RateLimiter, key: str, message: str) -> None:
    if not limiter.check(key):
        raise HTTPException(429, message, headers=_rate_headers(limiter, key))


def _plain_error(status: int, sentence: str) -> HTTPException:
    return HTTPException(status, sentence)


class SignupInfo(BaseModel):
    mode: str
    email: bool
    min_length: int


@app.get("/api/auth/signup", response_model=SignupInfo)
async def signup_info():
    """What the sign-in page needs to draw the right form (public, reads settings only)."""
    from security import accounts

    return SignupInfo(
        mode=_signup_mode(),
        email=_mail_ready(),
        min_length=accounts.MIN_PASSWORD_LENGTH,
    )


def _mail_ready() -> bool:
    """Mail for accounts needs MIZAN's mailbox and its public address: a link in a
    mail must open from the reader's own mail program."""
    from security import accounts

    config = accounts.mail_config()
    return config is not None and config.public_url.startswith(("https://", "http://"))


def _send_email_link(address: str, kind: str, token: str) -> bool:
    from security import accounts

    if not _mail_ready():
        return False
    # The code is after the "#": a browser never sends the fragment, so no access log, proxy
    # or Referer header holds a code that is good for 30 minutes. The page reads it, takes it
    # out of the address and posts it.
    link = f"{accounts.mail_config().public_url}/login?{kind}=1#k={token}"
    if kind == "confirm":
        subject, text = (
            "Confirm your email for MIZAN",
            (
                "Open this link to confirm this address. If you did not ask for it, ignore this "
                f"message.\n\n{link}\n"
            ),
        )
    else:
        subject, text = (
            "Reset your MIZAN password",
            (
                "Open this link within 30 minutes to choose a new password. If you did not ask "
                f"for it, ignore this message; your password is unchanged.\n\n{link}\n"
            ),
        )
    return bool(accounts.send_mail(address, subject, text))


@app.post("/api/auth/register")
async def register(req: RegisterRequest, request: Request):
    """Register a new user aged 16 or older (docs/consent.md): chats with an
    Islamic assistant reveal religious belief, a special category of personal
    data, and a younger child needs a parent's consent. Eight one-time recovery
    codes come back once (docs/accounts.md)."""
    from security import accounts

    mode = _signup_mode()
    if mode == "closed":
        raise _plain_error(
            403, "Sign-up is closed on this server. Ask an administrator for an account."
        )
    signups = _client_key(request, "signup")
    _limited(_signup_attempts, signups, "Too many sign-ups from here; try again later")
    if mode == "open" and _signups_today(signups) >= SIGNUPS_PER_DAY:
        raise HTTPException(
            429,
            f"{SIGNUPS_PER_DAY} accounts were already made from this address today. "
            "Try again tomorrow, or ask an administrator for an invite.",
            headers={"Retry-After": str(_until_utc_midnight())},
        )
    if not req.age_16_or_older:
        raise HTTPException(
            422, f"MIZAN is for people aged {MINIMUM_AGE} or older; confirm your age to sign up"
        )
    problem = accounts.check_password(req.password, req.username)
    if problem:
        raise HTTPException(422, problem)
    invite_refused = _plain_error(
        403, "Sign-up needs a valid invite code, and each code works once."
    )
    # The invite is judged first (a name is never revealed to someone without one) but
    # spent only after every other check passes, so a failed sign-up keeps it.
    if mode == "invite" and not accounts.store().invite_valid(req.invite.strip()):
        raise invite_refused
    for u in auth._users.values():
        if u.username == req.username:
            raise HTTPException(409, "Username already exists")
    # Checked before the account is made: one made without codes could never recover.
    _need_codes()
    if mode == "invite" and not accounts.store().use_invite(req.invite.strip()):
        raise invite_refused

    user = auth.create_user(req.username, req.password, roles=["user"])
    if mode == "open":
        _count_signup(signups)  # no await since the check: two sign-ups cannot both pass
    token = auth.create_token(user)
    codes = accounts.store().new_recovery_codes(user.id)
    email_pending, email_problem = False, None
    address = req.email.strip()
    if address and _mail_ready():
        # The account and its codes are made: a mail that cannot go never undoes them.
        try:
            if not _mail_wait(user.id, address):
                link = accounts.store().set_email(user.id, address)
                email_pending = await asyncio.to_thread(_send_email_link, address, "confirm", link)
        except Exception as exc:  # noqa: BLE001 - reported to the person, never a 500
            logger.warning("Sign-up confirmation mail failed: %s", type(exc).__name__)
        if not email_pending:
            email_problem = (
                "The confirmation mail could not be sent. Your account is ready; add your "
                "address again later in Settings."
            )
    wali.audit.log(
        "user_registered",
        {"username": req.username, "user_id": user.id, "age_attested": MINIMUM_AGE},
    )
    return {
        "token": token,
        "user_id": user.id,
        "username": user.username,
        "recovery_codes": codes,
        "email_pending": email_pending,
        "email_problem": email_problem,
    }


class RecoverRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=100)
    code: str = Field(..., min_length=1, max_length=40)
    new_password: str = Field(..., min_length=1, max_length=200)


_RECOVERY_REFUSED = "That did not work. Check the name and the code, or ask for a new one."
_CODES_UNAVAILABLE = (
    "This server cannot make or check recovery codes right now (its key cannot be read). "
    "An administrator needs to restore connectors.key; try again later."
)


def _need_codes() -> None:
    """503 before anything is made or looked up when recovery codes cannot work."""
    from security import accounts

    if not accounts.codes_ready():
        raise _plain_error(503, _CODES_UNAVAILABLE)


@app.post("/api/auth/recover")
async def recover(req: RecoverRequest, request: Request):
    """Choose a new password with one of the eight recovery codes; each works once.
    The answer is the same whether the name exists or not."""
    from security import accounts

    # Counted per client address only (which bounds every (address, name) pair):
    # wrong codes sent from elsewhere never lock a name's owner out.
    key = _client_key(request, "recover")
    if _recovery_failures.peek(key) < 1:
        raise HTTPException(
            429, "Too many tries; wait a while", headers=_rate_headers(_recovery_failures, key)
        )
    problem = accounts.check_password(req.new_password, req.username)
    if problem:  # said before a code is spent, and says nothing about the name
        raise HTTPException(422, problem)
    _need_codes()  # before the name is looked up: the same answer for every name
    user = auth.find_by_username(req.username)
    valid = bool(user) and accounts.store().use_recovery_code(user.id, req.code)  # type: ignore[union-attr]
    if not valid:
        _recovery_failures.check(key)
        # A keyed tag of what was typed (a password typed in the wrong field never lands here).
        typed = accounts.name_tag(req.username)
        wali.audit.log("recovery_failed", {"name_hmac": typed}, severity="warning")
        raise HTTPException(400, _RECOVERY_REFUSED)
    auth.set_password(user.id, req.new_password)  # type: ignore[union-attr]
    auth.revoke_all(user.id)  # type: ignore[union-attr]
    auth.end_api_keys(user.id)  # type: ignore[union-attr]
    wali.audit.log("password_recovered", {"user_id": user.id})  # type: ignore[union-attr]
    return {"recovered": True}


class PasswordChange(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=200)
    new_password: str = Field(..., min_length=1, max_length=200)


async def _check_current(user: TokenPayload, password: str, request: Request) -> UserRecord:
    record = auth.get_user(user.user_id)
    key = f"pw:{user.user_id}"
    if _login_failures.peek(key) < 1:
        raise HTTPException(
            429,
            "Too many wrong passwords; wait a minute",
            headers=_rate_headers(_login_failures, key),
        )
    # The hash takes a quarter of a second of CPU on purpose: in a worker thread, so the
    # one server process keeps answering everyone else meanwhile.
    if record is None or not await asyncio.to_thread(
        verify_password, password, record.password_hash
    ):
        _login_failures.check(key)
        wali.audit.log("password_check_failed", {"user_id": user.user_id}, severity="warning")
        raise HTTPException(403, "That is not your current password.")
    return record


@app.post("/api/auth/password")
async def change_password(
    req: PasswordChange, request: Request, user: TokenPayload = Depends(require_auth)
):
    """Change your password; every other session of yours and every API key end, this
    session continues."""
    from security import accounts

    if user.jti.startswith("apikey_"):
        raise HTTPException(400, "Sign in with your password to change it")
    record = await _check_current(user, req.current_password, request)
    problem = accounts.check_password(req.new_password, record.username)
    if problem:
        raise HTTPException(422, problem)
    auth.set_password(record.id, req.new_password)
    auth.revoke_all(record.id)
    ended = auth.end_api_keys(record.id)
    wali.audit.log("password_changed", {"user_id": record.id, "api_keys_ended": ended})
    return {"changed": True, "token": auth.create_token(record), "api_keys_ended": ended}


class PasswordOnly(BaseModel):
    password: str = Field(..., min_length=1, max_length=200)


@app.post("/api/auth/recovery-codes")
async def new_recovery_codes(
    req: PasswordOnly, request: Request, user: TokenPayload = Depends(require_auth)
):
    """Make a new set of eight codes; the old set stops working. Shown once."""
    from security import accounts

    record = await _check_current(user, req.password, request)
    _need_codes()
    codes = accounts.store().new_recovery_codes(record.id)
    wali.audit.log("recovery_codes_renewed", {"user_id": record.id})
    return {"recovery_codes": codes}


class EmailRequest(BaseModel):
    address: str = Field(..., min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _need_mail() -> None:
    if not _mail_ready():
        raise HTTPException(404, "This server cannot send email.")


@app.post("/api/auth/email")
async def add_email(req: EmailRequest, user: TokenPayload = Depends(require_auth)):
    """Add an address for password reset; it counts once the person opens the link."""
    from security import accounts

    _need_mail()
    wait = _mail_wait(user.user_id, req.address)
    if wait:
        raise HTTPException(
            429,
            "MIZAN sent enough account mail for now; try again within the hour.",
            headers={"Retry-After": str(wait)},
        )
    link = accounts.store().set_email(user.user_id, req.address)
    sent = await asyncio.to_thread(_send_email_link, req.address, "confirm", link)
    wali.audit.log("email_added", {"user_id": user.user_id})
    return {"sent": sent}


@app.delete("/api/auth/email")
async def remove_email(user: TokenPayload = Depends(require_auth)):
    from security import accounts

    accounts.store().remove_email(user.user_id)
    wali.audit.log("email_removed", {"user_id": user.user_id})
    return {"removed": True}


class TokenBody(BaseModel):
    token: str = Field(..., min_length=8, max_length=100)


@app.post("/api/auth/email/confirm")
async def confirm_email(req: TokenBody, request: Request):
    from security import accounts

    _limited(_recovery_failures, _client_key(request, "confirm"), "Too many tries; wait a while")
    try:
        owner = accounts.store().confirm(req.token)
    except accounts.AddressTaken:
        raise HTTPException(
            409, "That address is already confirmed for another account. Use another address."
        ) from None
    if owner is None:
        raise HTTPException(400, "That link has expired or was already used.")
    wali.audit.log("email_confirmed", {"user_id": owner})
    return {"confirmed": True}


class ForgotRequest(BaseModel):
    address: str = Field(..., min_length=3, max_length=254)


@app.post("/api/auth/forgot")
async def forgot_password(req: ForgotRequest, request: Request):
    """Send a reset link to a confirmed address. The answer is the same for every address."""
    from security import accounts

    _need_mail()
    _limited(_recovery_failures, _client_key(request, "forgot"), "Too many tries; wait a while")
    owner = accounts.store().user_for_confirmed_address(req.address)
    # Past the hourly mail limit nothing is sent, and the answer stays the same.
    if owner and not _mail_wait(owner, req.address.strip()):
        one_time = accounts.store().new_link(owner, "reset", accounts.RESET_TTL, req.address)
        await asyncio.to_thread(_send_email_link, req.address.strip(), "reset", one_time)
        wali.audit.log("reset_link_sent", {"user_id": owner})
    return {"sent": True}


class ResetRequest(TokenBody):
    new_password: str = Field(..., min_length=1, max_length=200)


@app.post("/api/auth/reset")
async def reset_password(req: ResetRequest, request: Request):
    from security import accounts

    _limited(_recovery_failures, _client_key(request, "reset"), "Too many tries; wait a while")
    pending = accounts.store().peek_link(req.token, "reset")
    pending_user = auth.get_user(pending) if pending else None
    problem = accounts.check_password(
        req.new_password, pending_user.username if pending_user else ""
    )
    if problem:
        raise HTTPException(422, problem)
    owner = accounts.store().use_link(req.token, "reset")
    if owner is None:
        raise HTTPException(400, "That link has expired or was already used.")
    auth.set_password(owner, req.new_password)
    auth.revoke_all(owner)
    auth.end_api_keys(owner)
    wali.audit.log("password_reset", {"user_id": owner})
    return {"reset": True}


@app.post("/api/admin/invites")
async def make_invite(user: TokenPayload = Depends(require_auth)):
    """One invite code for invite-only sign-up: shown once, kept as a SHA-256, single use,
    valid for seven days (administrators)."""
    from security import accounts

    _require_admin(user)
    wali.audit.log("invite_made", {"by": user.user_id})
    return {"code": accounts.store().new_invite(), "valid_days": 7}


class AccountDeletion(BaseModel):
    password: str = Field(..., min_length=1, max_length=200)


async def _delete_user_agents(user_id: str) -> int:
    """The person's own agents: the live ones as ``DELETE /api/agents/{id}`` does, then
    any saved profile that never loaded, and their default-agent choice."""
    from memory import mahw

    ids = [
        aid for aid, agent in active_agents.items() if getattr(agent, "owner_id", None) == user_id
    ]
    for agent_id in ids:
        del active_agents[agent_id]
        balancer.agents.pop(agent_id, None)
        shura.members.pop(agent_id, None)
        for key in [key for key in _user_agents if key[1] == agent_id]:
            copy = _user_agents.pop(key)
            _user_teams.get(key[0], {}).pop(copy.id, None)
    removed = mahw._run(memory.db_path, "DELETE FROM agent_profiles WHERE owner_id = ?", (user_id,))
    mahw._run(
        memory.db_path, "DELETE FROM preferences WHERE key = ?", (_default_agent_key(user_id),)
    )
    _user_teams.pop(user_id, None)
    return int(max(len(ids), removed))


def _drop_live_state(user_id: str) -> None:
    """In-memory copies of a person's state, dropped as their account goes."""
    _private_memories.pop(str(_private_dir(user_id)), None)
    for key in [key for key in _user_agents if key[0] == user_id]:
        _user_agents.pop(key, None)
    for key in [key for key in _stream_runs if key[0] == user_id]:
        _stream_runs.pop(key, None)


def _forget_session(user_id: str, session_id: str) -> None:
    active_sessions.pop(session_id, None)
    _stream_runs.pop((user_id, session_id), None)


def _has_active_run(user_id: str) -> bool:
    if any(key[0] == user_id for key in _stream_sessions):
        return True
    if any(
        key[0] == user_id and lease.producer is not None and not lease.producer.done()
        for key, lease in _stream_runs.items()
    ):
        return True
    return any(t.status == "running" for t in task_queue.owned_by(user_id))


# One deletion at a time, from its checks to the account's removal (two administrators
# deleting each other must leave one). Per event loop: tests run several.
_DELETION_LOCKS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = (
    weakref.WeakKeyDictionary()
)


def _deletion_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _DELETION_LOCKS.get(loop)
    if lock is None:
        lock = _DELETION_LOCKS[loop] = asyncio.Lock()
    return lock


@app.delete("/api/auth/account")
async def delete_account(
    req: AccountDeletion, request: Request, user: TokenPayload = Depends(require_auth)
):
    """Delete your account: your password again, then everything of yours (every store
    in ``docs/accounts.md``), then the account. Data goes first; when a step fails the
    account stays, the answer is 503 naming the steps, and asking again finishes."""
    if user.jti.startswith("apikey_"):
        raise HTTPException(400, "Sign in with your password to delete your account")
    record = await _check_current(user, req.password, request)
    async with _deletion_lock():
        if auth.get_user(record.id) is None:
            raise HTTPException(409, "Your account was already deleted.")
        if "admin" in record.roles and not any(
            other.id != record.id and other.enabled and "admin" in other.roles
            for other in auth._users.values()
        ):
            raise HTTPException(
                409,
                "You are the only administrator. Make someone else an administrator first, "
                "then delete your account.",
            )
        if _has_active_run(record.id):
            raise HTTPException(
                409,
                "One of your chats or tasks is still running. Stop it or wait for it to "
                "finish, then delete your account.",
            )
        # From here every credential of the person is refused (HTTP, API key, WebSocket),
        # so nothing new is written into a store after its step erased it.
        auth.begin_deletion(record.id)
        try:
            return await _erase_account(record, user)
        finally:
            auth.end_deletion(record.id)


async def _erase_account(record: UserRecord, user: TokenPayload) -> dict:
    import sqlite3

    from security import erasure

    wali.audit.log("account_deletion_started", {"user_id": record.id})
    try:
        # Opened before any step runs: when the person's own memory (read by the chats
        # step) cannot be opened, nothing is erased and the answer names that step. The
        # first opening makes its tables, in a worker thread (no one else can open it
        # now: the person's credentials are refused while this runs).
        if not user.has_role("admin"):
            await asyncio.to_thread(_private_memory, user)
        targets = erasure.Targets(
            user_id=record.id,
            memory=memory,
            private=await _own_memory(user),
            scheduler=scheduler,
            triggers=trigger_manager,
            task_queue=task_queue,
            delete_agents=_delete_user_agents,
            drop_live=_drop_live_state,
            forget_session=_forget_session,
        )
    except (OSError, sqlite3.Error) as exc:
        logger.warning(
            "Account deletion could not open the person's memory: %s", type(exc).__name__
        )
        removed, failed = {}, ["chats"]
    else:
        try:
            removed, failed = await erasure.run(targets)
        except erasure.Refused:
            raise HTTPException(409, "Your account is already being deleted.") from None
    if failed:
        wali.audit.log(
            "account_deletion_incomplete",
            {"user_id": record.id, "steps": failed},
            severity="warning",
        )
        raise HTTPException(
            503,
            "Could not erase: "
            + ", ".join(failed)
            + ". Your account is kept so you can sign in and try again; nothing was lost.",
        )
    erasure.record(record.id, removed)
    auth.delete_user(record.id)
    wali.audit.log(
        "account_deleted", {"user_id": record.id, "stores": sum(1 for n in removed.values() if n)}
    )
    return {"deleted": True, "removed": {k: v for k, v in removed.items() if v}}


@app.get("/api/admin/account-deletions")
async def account_deletions(limit: int = 100, user: TokenPayload = Depends(require_auth)):
    """What each deleted account's deletion removed, per store: no name, no id, no content."""
    from security import erasure

    if not user.has_role("admin"):
        raise HTTPException(403, "Administrator role required")
    return {"deletions": await asyncio.to_thread(erasure.deletions, limit)}


@app.get("/api/auth/me")
async def auth_me(user: TokenPayload = Depends(require_auth)):
    """Who this credential belongs to, its roles, when the token expires, and the
    server's default permission mode for chats."""
    from datetime import UTC, datetime

    from security.approvals import default_mode as default_permission_mode

    def moment(value: float) -> str:
        return datetime.fromtimestamp(value, UTC).isoformat(timespec="seconds")

    api_key = user.jti.startswith("apikey_")
    return {
        "user_id": user.user_id,
        "username": user.username,
        "roles": user.roles,
        "credential": "api_key" if api_key else "token",
        "issued_at": None if api_key else moment(user.iat),
        "expires_at": None if api_key else moment(user.exp),
        # What a chat does before an action when it sends no mode of its own.
        "default_permission_mode": default_permission_mode(),
    }


class LogoutRequest(BaseModel):
    # Also end every other token this account was given before now.
    everywhere: bool = False


@app.post("/api/auth/logout")
async def logout(req: LogoutRequest | None = None, user: TokenPayload = Depends(require_auth)):
    """End this token now (it stays revoked across restarts); with
    ``everywhere``, every token the account was given before now."""
    if user.jti.startswith("apikey_"):
        raise HTTPException(400, "An API key is not a session: remove the key instead")
    auth.revoke_token(user.jti, user.exp)
    everywhere = bool(req and req.everywhere)
    if everywhere:
        auth.revoke_all(user.user_id)
    wali.audit.log("logout", {"user_id": user.user_id, "everywhere": everywhere})
    return {"logged_out": True, "everywhere": everywhere}


@app.post("/api/auth/api-key")
async def create_api_key(user: TokenPayload = Depends(require_auth)):
    """Create an API key for the authenticated user"""
    key = auth.create_api_key(user.user_id)
    if not key:
        raise HTTPException(404, "User not found")
    return {"api_key": key}


# ===== ROUTES =====


@app.get("/")
async def root():
    return {
        "system": "MIZAN (ميزان)",
        "verse": "And the heaven He raised and imposed the balance (Mizan) - 55:7",
        "version": __version__,
        "agents": len(active_agents),
        "status": "active",
    }


# === AGENTS ===


_AGENT_SUMMARY = ("id", "name", "role", "state", "nafs_level", "current_task", "model", "load")
# A person may keep this many agents of their own (each is a full agent in memory).
MAX_AGENTS_PER_USER = 50
AGENT_EXPORT_FORMAT = "mizan-agent/1"


def _agent_summary(found: dict) -> dict:
    """An agent in a few fields (the full profile is several kilobytes)."""
    return {key: found.get(key) for key in _AGENT_SUMMARY if key in found}


# ── Personal agents (docs/personal-agents.md) ─────────────────────────────


def _agent_services(**overrides: Any) -> dict:
    """What every agent is built with: at startup, a new agent and a user's own copy."""
    services: dict[str, Any] = {
        "memory": memory,
        "wali": wali,
        "izn": izn,
        "skill_registry": skill_registry,
        "plugin_manager": plugin_manager,
        "knowledge_graph": knowledge_graph,
        "context_manager": context_manager,
        "planner": planner,
    }
    services.update(overrides)
    return services


def _wire_agent(agent, registry: dict | None = None):
    """Give an agent the registry it delegates in (all agents, or a user's own team),
    the balancer and the Shura council."""
    agent._agent_registry = active_agents if registry is None else registry
    agent._balancer = balancer
    agent._shura = shura
    return agent


def _publish_agent(agent) -> None:
    active_agents[agent.id] = agent
    balancer.register(agent.id)
    shura.members[agent.id] = agent
    _wire_agent(agent)


def _agent_profile(agent) -> dict:
    """The agent as saved: its live record too, so an edit never resets its counters."""
    return {
        "id": agent.id,
        "name": agent.name,
        "role": agent.role,
        "nafs_level": agent.nafs_level,
        "capabilities": list(agent.tools),
        "config": agent.config,
        "created_at": getattr(agent, "_created_at", None),
        "total_tasks": agent.total_tasks,
        "success_rate": agent.success_rate,
        "error_count": agent.error_count,
        "learning_iterations": agent.learning_iterations,
        "owner_id": getattr(agent, "owner_id", None),
        "shared": bool(getattr(agent, "shared", True)),
    }


async def _drop_stale_override(agent, *, save: bool = True) -> None:
    """An agent whose own provider cannot start follows the default one, and says so."""
    override = agent.config.pop("provider_override", None) or {}
    name = str(override.get("provider") or "its provider")
    agent.provider_warning = (
        f"{name} could not start (check its API key in Settings), so this agent now uses "
        "the default provider. Choose a model for it again to set its own."
    )
    if agent.ai_client is None:
        agent.ai_client = create_provider()
        if agent.ai_client is not None:
            agent.ai_model = get_default_model(agent.ai_client.provider_name)
            agent.config["model"] = agent.ai_model
    agent._config_revision = getattr(agent, "_config_revision", 0) + 1
    logger.warning("Agent %s: %s", agent.name, agent.provider_warning)
    if save:
        await memory.save_agent_profile(_agent_profile(agent))


def _routed_model(agent, mode: str, content: str) -> str | None:
    """The model MIZAN_MODEL_ROUTES names for a chat that names none (api/model_routing.py),
    checked like a person's own pick; None when no route matches."""
    from api import model_choice, model_routing

    provider = str(getattr(getattr(agent, "ai_client", None), "provider_name", "") or "")
    routed: str | None = model_routing.route(mode=mode, provider=provider, chars=len(content or ""))
    if routed is None:
        return None
    try:
        model_choice.check(routed)
    except model_choice.ModelRefused as refused:
        raise HTTPException(
            503,
            {
                "code": "routing_model_unavailable",
                "key": model_routing.KEY,
                "message": f"The routed model {routed!r}: {refused.message}",
            },
        ) from None
    return routed


def _orchestration(agent) -> str:
    """Who directs this agent's runs (mizan | hybrid | llm): its own setting, else the server's."""
    from agents import agent_settings
    from tadbir import engine

    own = agent_settings.of(getattr(agent, "config", None)).get("orchestration")
    with engine.bind_mode(own):
        return str(engine.orchestration_mode())


def _permission_mode(agent) -> str:
    """The permission mode of a chat that sends none: the agent's own, else the
    server's default (MIZAN_DEFAULT_PERMISSION_MODE)."""
    from agents import agent_settings
    from security.approvals import default_mode

    own = agent_settings.of(getattr(agent, "config", None)).get("permission_mode")
    return str(own) if own in agent_settings.PERMISSION_MODES else default_mode()


def _broadcast_view(agent) -> dict:
    """What every open WebSocket is told of an agent: a shared agent without its
    persona; nothing of someone's own agent (empty: not broadcast)."""
    if not getattr(agent, "shared", True):
        return {}
    data: dict = dict(agent.to_dict())
    data.pop("system_prompt", None)
    return data


def _settings_allowed(user: Any, settings: dict | None) -> None:
    """Orchestration "llm" turns MIZAN's own recipes off, so the model would answer
    Quran and hadith requests itself: only an administrator may choose it for an agent."""
    if settings and settings.get("orchestration") == "llm" and not _agent_admin(user):
        raise HTTPException(
            403, "Only an administrator may let the model drive every request (llm)"
        )


def _caller(user: Any) -> TokenPayload | None:
    """The signed-in caller; None for an internal call (never from a request: every
    agent route requires a credential)."""
    return user if isinstance(user, TokenPayload) else None


def _agent_admin(user: Any) -> bool:
    caller = _caller(user)
    return caller is None or caller.has_role("admin")


def _agent_visible(user: Any, agent) -> bool:
    """Administrators see every agent; everyone else the shared ones and their own."""
    caller = _caller(user)
    if caller is None or caller.has_role("admin"):
        return True
    return bool(getattr(agent, "shared", True)) or getattr(agent, "owner_id", None) == (
        caller.user_id
    )


def _agent_editable(user: Any, agent) -> bool:
    caller = _caller(user)
    if caller is None or caller.has_role("admin"):
        return True
    return bool(getattr(agent, "owner_id", None) == caller.user_id)


def _visible_agents(user: Any) -> dict:
    """The agents this caller may see, by id (slash commands list only these)."""
    return {key: agent for key, agent in active_agents.items() if _agent_visible(user, agent)}


def _visible_agent(user: Any, agent_id: str):
    agent = active_agents.get(agent_id)
    if agent is None or not _agent_visible(user, agent):
        raise HTTPException(404, "Agent not found")
    return agent


def _editable_agent(user: Any, agent_id: str):
    agent = _visible_agent(user, agent_id)
    if not _agent_editable(user, agent):
        raise HTTPException(403, "Only this agent's owner or an administrator may change it")
    return agent


def _default_agent_key(user_id: str) -> str:
    return f"default_agent:{user_id}"


def _own_preference_keys(user_id: str) -> frozenset[str]:
    """The keys of the preferences store that belong to one person. Every other key
    is the server's (the active provider and model, keys an administrator saved)."""
    return frozenset({_default_agent_key(user_id)})


# Server-wide preference keys a person who is not an administrator may read. None:
# the web app reads its own settings from owner-scoped routes, not from this store.
_SHARED_PREFERENCES: frozenset[str] = frozenset()


async def _default_agent_id(user_id: str) -> str | None:
    """The person's own default agent, when it still exists and they may use it."""
    if not user_id:
        return None
    try:
        chosen = await memory.get_preference(_default_agent_key(user_id))
    except Exception:  # noqa: BLE001 - a preference read must not stop a chat
        return None
    agent = active_agents.get(chosen) if chosen else None
    if agent is None:
        return None
    if not getattr(agent, "shared", True) and getattr(agent, "owner_id", None) != user_id:
        principal = _owner_token(user_id)
        if principal is None or not principal.has_role("admin"):
            return None  # no longer theirs to use
    return str(chosen)


async def _default_agent_for(user_id: str):
    """The agent channels (Telegram, email, WhatsApp) and watchers use for this person:
    their default agent, else MIZAN's own (Khalifah), else ``_fallback_agent``."""
    chosen = await _default_agent_id(user_id)
    if chosen:
        return active_agents.get(chosen)
    return _mizan_own_agent() or _fallback_agent(user_id) or _tadbir_coordinator()


def _mizan_own_agent():
    """MIZAN's own agent: a shared agent no person owns, Khalifah first. It answers a chat
    that names no agent when the person chose none for the chat and has no default.

    An agent with an owner is never MIZAN's own, an administrator's shared one included.
    When no ownerless shared agent runs, MIZAN has none (``None``): no agent is shown as
    MIZAN's own, ``PATCH /api/chat/{id}`` with ``agent_id: null`` unbinds the chat, and a
    chat, channel or watcher is answered by ``_fallback_agent`` under its own name; only
    when that finds none either does a channel keep its older ``_tadbir_coordinator``
    (D-0094)."""
    ownerless = [
        agent
        for agent in active_agents.values()
        if getattr(agent, "shared", True) and getattr(agent, "owner_id", None) is None
    ]
    ownerless.sort(key=lambda agent: getattr(agent, "role", "") != "khalifah")  # stable
    return ownerless[0] if ownerless else None


def _agent_key(agent) -> str | None:
    """The id an agent is kept under in ``active_agents``: its own ``id``, else its key."""
    if agent is None:
        return None
    own = getattr(agent, "id", None)
    if isinstance(own, str) and own:
        return own
    return next((key for key, value in active_agents.items() if value is agent), None)


def _fallback_agent(user_id: str | None):
    """The agent that answers when MIZAN has no agent of its own: the person's own agent
    first, then a shared one; never someone else's private agent, for an administrator
    either (D-0094)."""
    agents = list(active_agents.values())
    own = [a for a in agents if user_id and getattr(a, "owner_id", None) == user_id]
    shared = [a for a in agents if getattr(a, "shared", True)]
    return (own or shared or [None])[0]


async def _chat_agent(user: TokenPayload, session_id: str, requested: str | None):
    """The agent (a template) that answers this message, and what the chat is bound to
    after it (``_UNSET``: unchanged).

    A message naming an agent the person may use is answered by it and binds the chat
    to it. One naming someone else's own agent is answered by MIZAN's own, and the chat
    keeps its agent. One naming an agent that no longer exists names none. A message
    naming none is answered by the chat's agent, then the person's default agent, then
    MIZAN's own; a chat bound to an agent that is gone (or no longer theirs) is unbound.
    """
    named = active_agents.get(requested) if requested else None
    stored = await memory.session_agent(user.user_id, session_id)
    if named is not None:
        if not _agent_visible(user, named):
            return _mizan_own_agent() or _fallback_agent(user.user_id), _UNSET
        return named, (named.id if stored != named.id else _UNSET)
    rebind: Any = _UNSET
    if stored:
        bound = active_agents.get(stored)
        if bound is not None and _agent_visible(user, bound):
            return bound, _UNSET
        rebind = None
    default_id = await _default_agent_id(user.user_id)
    chosen = (active_agents.get(default_id) if default_id else None) or _mizan_own_agent()
    return chosen or _fallback_agent(user.user_id), rebind


_UNSET: Any = object()


async def _agent_view(
    user: Any, agent, *, template=None, default_id: Any = _UNSET, own_id: Any = _UNSET
) -> dict:
    """An agent as this caller sees it: whether they may change it, whether it is their
    default, and its persona only when they may change it. A listing passes
    ``default_id`` and ``own_id`` (MIZAN's own agent's id) found once for all its agents."""
    template = template or agent
    data: dict = dict(agent.to_dict())
    data["id"] = template.id
    data["owner_id"] = getattr(template, "owner_id", None)
    data["shared"] = bool(getattr(template, "shared", True))
    data["provider_warning"] = getattr(template, "provider_warning", None)
    editable = _agent_editable(user, template)
    data["editable"] = editable
    caller = _caller(user)
    if default_id is _UNSET:
        default_id = await _default_agent_id(caller.user_id) if caller is not None else None
    data["is_default"] = bool(default_id and default_id == template.id)
    # No model of its own: it moves with MIZAN's default model (POST /api/agents with
    # follow_default, DELETE /api/agents/{id}/model).
    data["follows_default"] = not isinstance(template.config.get("provider_override"), dict)
    if own_id is _UNSET:
        own = _mizan_own_agent()
        own_id = own.id if own is not None else None
    data["mizan_own"] = own_id is not None and own_id == template.id
    if not editable:
        data.pop("system_prompt", None)
    from tadbir import martaba

    # The trust stage its record earned (report only: it restricts nothing).
    data["martaba"] = martaba.view(agent)
    return data


def _new_agent_config(
    model: str, system_prompt: str | None, settings: dict | None, capabilities: list[str]
) -> dict[str, Any]:
    from agents import agent_settings

    config: dict[str, Any] = {"model": model, "system_prompt": system_prompt}
    patch = dict(settings or {})
    if capabilities and not patch.get("tools_allow"):
        # AgentCreate.capabilities: the tools this agent is made for.
        patch["tools_allow"] = list(capabilities)
    agent_settings.apply(config, agent_settings.merge({}, patch))
    return config


async def _build_agent(
    user: Any,
    *,
    name: str,
    agent_type: str,
    provider: str | None,
    model: str | None,
    system_prompt: str | None,
    settings: dict | None,
    capabilities: list[str] | None = None,
    shared: bool | None = None,
    follow_default: bool = False,
):
    """Resolve a provider once, then persist the validated agent before publishing it.
    ``follow_default``: built with MIZAN's default model and kept without a model of its
    own, so it moves with the default (``_switch_all_agents``, a restart)."""
    _settings_allowed(user, settings)
    caller = _caller(user)
    if caller is not None and not caller.has_role("admin"):
        owned = sum(
            1
            for agent in active_agents.values()
            if getattr(agent, "owner_id", None) == caller.user_id
        )
        if owned >= MAX_AGENTS_PER_USER:
            raise HTTPException(413, f"You have {owned} agents; delete one to make another")
    selected_provider = provider
    selected_model = model
    if selected_provider is None or selected_model is None:
        runtime = get_provider_status()
        selected_provider = selected_provider or runtime.get("active")
        if selected_model is None:
            if selected_provider == runtime.get("active") and selected_provider:
                selected_model = runtime.get("default_model") or get_default_model(
                    selected_provider
                )
            else:
                # get_default_model also reads global DEFAULT_MODEL, which
                # belongs to the active provider. An explicitly selected other
                # provider must use its own catalog default or an explicit ID.
                selected_model = next(
                    (
                        item.get("default_model")
                        for item in runtime.get("providers", [])
                        if item.get("name") == selected_provider
                    ),
                    None,
                )
    if not selected_provider or not selected_model or not selected_model.strip():
        raise HTTPException(400, "Select a configured provider and a model")
    config = _new_agent_config(selected_model, system_prompt, settings, capabilities or [])
    config["provider_override"] = {"provider": selected_provider, "model": selected_model}

    # BaseAgent invokes the shared factory, including its owned-only guard.
    # Building privately avoids a second provider initialization or a partial
    # agent becoming visible when that factory rejects the selection.
    try:
        agent = create_agent(agent_type, name=name, config=config, **_agent_services())
    except Exception as exc:
        logger.warning("Agent initialization unavailable (%s)", type(exc).__name__)
        raise HTTPException(400, "Cannot initialize the requested provider") from exc
    if agent.ai_client is None:
        raise HTTPException(400, "Cannot initialize the requested provider")
    config["model"] = agent.ai_model
    config["provider_override"] = {
        "provider": agent.ai_client.provider_name,
        "model": agent.ai_model,
    }
    if follow_default:
        agent.config.pop("provider_override", None)
    # Administrators make agents for everyone unless they say otherwise; anyone
    # else's agent is their own.
    admin = caller is None or caller.has_role("admin")
    agent.owner_id = caller.user_id if caller is not None else None
    agent.shared = (True if shared is None else bool(shared)) if admin else False
    agent._created_at = datetime.now(UTC).isoformat()

    await memory.save_agent_profile({**_agent_profile(agent), "role": agent_type})
    _publish_agent(agent)

    if view := _broadcast_view(agent):  # someone's own agent is told to no one else
        await manager.broadcast({"type": "agent_created", "agent": view})

    wali.audit.log("agent_created", {"agent_id": agent.id, "name": agent.name, "type": agent_type})
    await event_bus.emit(
        "agent.created", {"agent_id": agent.id, "name": agent.name, "type": agent_type}
    )
    return agent


@app.get("/api/agents")
async def list_agents(
    user: TokenPayload = Depends(require_auth),
    detail: bool = True,
    limit: int = Query(200, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """The agents you may use (shared ones and your own; administrators see all) with
    their Nafs profile and settings; ``detail=false`` gives each in a few fields, and
    ``limit``/``offset`` page through them."""
    visible = [agent for agent in active_agents.values() if _agent_visible(user, agent)]
    default_id = await _default_agent_id(user.user_id)
    own = _mizan_own_agent()
    own_id = own.id if own is not None else None
    agents_data = []
    for agent in visible[offset : offset + limit]:
        if user.has_role("admin"):
            d = await _agent_view(user, agent, default_id=default_id, own_id=own_id)
            d["load"] = balancer.load_weights.get(agent.id, 0)
        else:
            private = await chat_agent_for(user, agent)
            d = await _agent_view(
                user, private, template=agent, default_id=default_id, own_id=own_id
            )
        agents_data.append(d if detail else _agent_summary(d))
    return {"agents": agents_data, "total": len(visible), "offset": offset}


@app.post("/api/agents")
async def create_new_agent(req: AgentCreate, user: TokenPayload | None = Depends(get_current_user)):
    """A new agent: an administrator's is shared with everyone unless ``shared`` is
    false; anyone else's is their own, seen and changed by them alone."""
    agent = await _build_agent(
        user,
        name=req.name,
        agent_type=req.type,
        provider=req.provider,
        model=req.model,
        system_prompt=req.system_prompt,
        settings=req.settings.model_dump(exclude_unset=True) if req.settings else None,
        capabilities=req.capabilities,
        shared=req.shared,
        follow_default=req.follow_default,
    )
    return await _agent_view(user, agent)


class DefaultAgent(BaseModel):
    agent_id: str | None = Field(None, max_length=100)


@app.get("/api/agents/default")
async def get_default_agent(user: TokenPayload = Depends(require_auth)) -> DefaultAgent:
    """Your default agent: it answers your chats that name none, your Telegram, email
    and WhatsApp messages and your watchers' tasks (None: Khalifah)."""
    return DefaultAgent(agent_id=await _default_agent_id(user.user_id))


@app.put("/api/agents/default")
async def set_default_agent(
    req: DefaultAgent, user: TokenPayload = Depends(require_auth)
) -> DefaultAgent:
    """Choose your default agent (one you may use); null goes back to Khalifah."""
    if req.agent_id is not None:
        _visible_agent(user, req.agent_id)
    await memory.set_preference(_default_agent_key(user.user_id), req.agent_id or "")
    return DefaultAgent(agent_id=await _default_agent_id(user.user_id))


@app.get("/api/agents/starters")
async def agent_starters(user: TokenPayload = Depends(require_auth)):
    """Starter agents by kind of work, each a mizan-agent/1 export to make yours with
    POST /api/agents/import (agents/starters.py)."""
    from agents.starters import starters

    return {"starters": starters()}


class AgentImport(BaseModel):
    format: Literal["mizan-agent/1"]
    agent: AgentExportBody


@app.post("/api/agents/import")
async def import_agent(req: AgentImport, user: TokenPayload = Depends(require_auth)):
    """An agent exported with GET /api/agents/{id}/export, made again as yours. Its
    persona is read by Amanah first: one that tries to override MIZAN's rules, hide
    something from the user or send their data away is refused."""
    from tadbir import amanah

    body = req.agent
    findings = amanah.beyond_instructions(body.system_prompt or "", "agent import")
    if findings:
        raise HTTPException(
            422,
            {
                "message": "This agent's instructions try to override MIZAN's rules, hide "
                "something from you or send your data away, so it was not imported",
                "amanah": amanah.summary(findings),
            },
        )
    provider = body.provider
    if provider is not None and not _provider_startable(provider):
        provider = None  # this server has no key for it: the default provider instead
    agent = await _build_agent(
        user,
        name=body.name,
        agent_type=body.type,
        provider=provider,
        model=body.model if provider else None,
        system_prompt=body.system_prompt,
        settings=body.settings.model_dump(exclude_unset=True) if body.settings else None,
        shared=False,
    )
    return await _agent_view(user, agent)


def _provider_startable(provider: str) -> bool:
    status = get_provider_status()
    return any(
        item.get("name") == provider and item.get("configured") for item in status["providers"]
    )


@app.get("/api/agents/{agent_id}")
async def get_agent(agent_id: str, user: TokenPayload = Depends(require_auth)):
    """One agent you may use, with its settings and the tools its model is offered."""
    template = _visible_agent(user, agent_id)
    agent = await chat_agent_for(user, template)
    return await _agent_view(user, agent, template=template)


@app.post("/api/agents/{agent_id}/clone")
async def clone_agent(agent_id: str, user: TokenPayload = Depends(require_auth)):
    """A copy of an agent you may use, as your own ("<name> (copy)"). The persona is
    copied only when you may see it."""
    from agents import agent_settings

    template = _visible_agent(user, agent_id)
    override = template.config.get("provider_override")
    follows = not isinstance(override, dict)
    override = override or {}
    provider = override.get("provider") or getattr(template.ai_client, "provider_name", None)
    if follows or (provider is not None and not _provider_startable(provider)):
        provider = None  # it follows the default, or its own provider cannot start now
    agent = await _build_agent(
        user,
        name=f"{template.name} (copy)"[:100],
        agent_type=_agent_type(template),
        provider=provider,
        model=(override.get("model") or template.ai_model) if provider else None,
        system_prompt=template.config.get("system_prompt")
        if _agent_editable(user, template)
        else None,
        settings=agent_settings.of(template.config),
        shared=False if not _agent_admin(user) else None,
        follow_default=follows,
    )
    return await _agent_view(user, agent)


def _agent_type(agent) -> str:
    """The AgentCreate type that builds this agent again."""
    role = str(getattr(agent, "role", "") or "general")
    return role if role in _AGENT_TYPES else "general"


_AGENT_TYPES = frozenset(
    {"super", "khalifah", "general", "browser", "research", "code", "communication", "wakil",
     "mubashir", "mundhir", "katib", "rasul"}
)  # fmt: skip


@app.get("/api/agents/{agent_id}/export")
async def export_agent(agent_id: str, user: TokenPayload = Depends(require_auth)):
    """The agent as ``mizan-agent/1`` JSON, for POST /api/agents/import here or on
    another server (no keys, no memory, no record). The persona is included only when
    you may see it."""
    from agents import agent_settings

    agent = _visible_agent(user, agent_id)
    override = agent.config.get("provider_override") or {}
    return {
        "format": AGENT_EXPORT_FORMAT,
        "agent": {
            "name": agent.name,
            "type": _agent_type(agent),
            "provider": override.get("provider") or getattr(agent.ai_client, "provider_name", None),
            "model": override.get("model") or agent.ai_model,
            "system_prompt": (agent.config.get("system_prompt") or "")
            if _agent_editable(user, agent)
            else "",
            "settings": agent_settings.of(agent.config),
        },
    }


@app.delete("/api/agents/{agent_id}")
async def delete_agent(agent_id: str, user: TokenPayload | None = Depends(get_current_user)):
    """Delete an agent you own (administrators: any); its saved profile goes too."""
    _editable_agent(user, agent_id)
    del active_agents[agent_id]
    balancer.agents.pop(agent_id, None)
    shura.members.pop(agent_id, None)
    # Its profile goes too, so it does not come back at the next start.
    await memory.delete_agent_profile(agent_id)
    for key in [key for key in _user_agents if key[1] == agent_id]:
        copy = _user_agents.pop(key)
        _user_teams.get(key[0], {}).pop(copy.id, None)
    wali.audit.log("agent_deleted", {"agent_id": agent_id})
    await event_bus.emit("agent.deleted", {"agent_id": agent_id})
    return {"deleted": agent_id}


@app.put("/api/agents/{agent_id}")
async def update_agent(
    agent_id: str,
    req: AgentUpdate,
    user: TokenPayload | None = Depends(get_current_user),
):
    """Change an agent's name, model, persona or settings (each setting merged on its
    own; null resets it). Its record (tasks, success, Nafs) is kept."""
    from agents import agent_settings

    agent = active_agents.get(agent_id)
    if not agent:
        raise HTTPException(404, "Agent not found")
    _editable_agent(user, agent_id)

    provider_obj = None
    if req.model is not None:
        provider_obj = create_provider(model=req.model)
        if provider_obj is None:
            raise HTTPException(400, "Requested model provider is unavailable")
    async with agent_settings_lock(agent):
        if req.name is not None:
            agent.name = req.name
        if req.system_prompt is not None:
            agent.config["system_prompt"] = req.system_prompt
        if req.settings is not None:
            _settings_allowed(user, req.settings.model_dump(exclude_unset=True))
            current = agent_settings.of(agent.config)
            agent_settings.apply(
                agent.config,
                agent_settings.merge(current, req.settings.model_dump(exclude_unset=True)),
            )
        if provider_obj is not None and req.model is not None:
            agent.ai_client = provider_obj
            agent.ai_model = normalize_model_for_provider(req.model, provider_obj.provider_name)
            agent.config["model"] = agent.ai_model
            agent.config["provider_override"] = {
                "provider": provider_obj.provider_name,
                "model": agent.ai_model,
            }
            agent.provider_warning = None
        agent._config_revision = getattr(agent, "_config_revision", 0) + 1

    await memory.save_agent_profile(_agent_profile(agent))

    if view := _broadcast_view(agent):  # someone's own agent is told to no one else
        await manager.broadcast({"type": "agent_updated", "agent": view})
    return await _agent_view(user, agent)


class AgentModelRequest(BaseModel):
    provider: str = Field(
        ...,
        pattern=AGENT_PROVIDER_PATTERN,
    )
    model: str = Field(..., min_length=1, max_length=200)


@app.post("/api/agents/{agent_id}/model")
async def set_agent_model(
    agent_id: str,
    req: AgentModelRequest,
    user: TokenPayload | None = Depends(get_current_user),
):
    """Set the model of an agent you own (administrators: any); others keep theirs."""
    agent = active_agents.get(agent_id)
    if not agent:
        raise HTTPException(404, f"Agent '{agent_id}' not found")
    _editable_agent(user, agent_id)

    provider = create_provider(provider=req.provider, model=req.model)
    if not provider:
        raise HTTPException(400, f"Cannot initialize provider '{req.provider}'. Check API key.")

    req.provider = getattr(provider, "provider_name", req.provider)
    req.model = normalize_model_for_provider(req.model, req.provider)
    async with agent_settings_lock(agent):
        agent.ai_client = provider
        agent.ai_model = req.model
        agent.config["model"] = req.model
        agent.config["provider_override"] = {"provider": req.provider, "model": req.model}
        agent.provider_warning = None
        agent._config_revision = getattr(agent, "_config_revision", 0) + 1
    await memory.save_agent_profile(_agent_profile(agent))

    await manager.broadcast(
        {
            "type": "agent_model_changed",
            "agent_id": agent_id,
            "provider": req.provider,
            "model": req.model,
        }
    )

    wali.audit.log("agent_model_changed", {"agent_id": agent_id, "model": req.model})
    return {"agent_id": agent_id, "provider": req.provider, "model": req.model}


@app.delete("/api/agents/{agent_id}/model")
async def follow_default_model(
    agent_id: str, user: TokenPayload | None = Depends(get_current_user)
):
    """An agent you own (administrators: any) gives up its own model and uses MIZAN's
    default model again, moving when the default changes. 400 when no default is ready."""
    agent = _editable_agent(user, agent_id)
    runtime = get_provider_status()
    provider_name = runtime.get("active")
    model = runtime.get("default_model") or (
        get_default_model(provider_name) if provider_name else None
    )
    provider = create_provider(provider=provider_name, model=model) if model else None
    if provider is None or not model:
        raise HTTPException(
            400, "MIZAN's default model is not ready: set up a provider in Settings first"
        )
    model = normalize_model_for_provider(model, provider.provider_name)
    async with agent_settings_lock(agent):
        agent.config.pop("provider_override", None)
        agent.ai_client, agent.ai_model = provider, model
        agent.config["model"] = model
        agent.provider_warning = None
        agent._config_revision = getattr(agent, "_config_revision", 0) + 1
    await memory.save_agent_profile(_agent_profile(agent))
    if view := _broadcast_view(agent):  # someone's own agent is told to no one else
        await manager.broadcast({"type": "agent_updated", "agent": view})
    wali.audit.log("agent_model_changed", {"agent_id": agent_id, "model": "default"})
    return await _agent_view(user, agent)


# === TASKS ===


@app.post("/api/tasks")
async def run_task(
    req: TaskRequest,
    background_tasks: BackgroundTasks,
    user: TokenPayload | None = Depends(get_current_user),
):
    """Execute a task - single or parallel"""

    if req.parallel and not req.agent_id:
        task_id = str(uuid.uuid4())
        agent_ids = list(active_agents.keys())[:3]

        async def run_parallel():
            tasks = []
            for aid in agent_ids:
                agent = active_agents[aid]
                tasks.append(agent.execute(req.task, req.context))

            with await owner_consent(user.user_id if user else None):
                results = await asyncio.gather(*tasks, return_exceptions=True)

            await manager.broadcast(
                {
                    "type": "task_complete",
                    "task_id": task_id,
                    "parallel": True,
                    "results": [r if isinstance(r, dict) else {"error": str(r)} for r in results],
                }
            )

        background_tasks.add_task(run_parallel)
        return {"task_id": task_id, "mode": "parallel", "agents": agent_ids}

    agent_id = req.agent_id or balancer.select_agent()
    if not agent_id or agent_id not in active_agents:
        if not active_agents:
            raise HTTPException(503, "No agents available")
        agent_id = list(active_agents.keys())[0]

    agent = active_agents[agent_id]
    balancer.assign(agent_id)

    task_id = str(uuid.uuid4())

    async def run_single():
        try:

            async def stream_cb(chunk: str, **kwargs):
                # Tool frames are not task text; a withdrawn draft is said as such.
                kind = kwargs.get("chunk_type", "text")
                if kind == "retract":
                    text = str(kwargs.get("text") or "")
                    await manager.broadcast(
                        {"type": "task_retract", "task_id": task_id, "characters": len(text)}
                    )
                if kind != "text":
                    return
                await manager.broadcast(
                    {
                        "type": "task_stream",
                        "task_id": task_id,
                        "agent_id": agent_id,
                        "chunk": chunk,
                    }
                )

            with await owner_consent(user.user_id if user else None):
                result = await agent.execute(req.task, req.context, stream_callback=stream_cb)
            balancer.release(agent_id)

            await manager.broadcast(
                {
                    "type": "task_complete",
                    "task_id": task_id,
                    "agent_id": agent_id,
                    "result": result,
                }
            )
        except Exception as e:
            balancer.release(agent_id)
            await manager.broadcast(
                {
                    "type": "task_error",
                    "task_id": task_id,
                    "error": str(e),
                }
            )

    background_tasks.add_task(run_single)
    return {"task_id": task_id, "agent_id": agent_id, "status": "running"}


@app.get("/api/tasks/history")
async def get_task_history(agent_id: str | None = None, limit: int = 50):
    limit = min(limit, 200)
    history = await memory.get_task_history(agent_id, limit)
    return {"history": history}


_user_agents: dict[tuple[str, str], Any] = {}
_user_teams: dict[str, dict[str, Any]] = {}


def agent_settings_lock(agent):
    """Serialize settings with execution, so a running request retains its config."""
    if not hasattr(agent, "_execution_lock"):
        agent._execution_lock = asyncio.Lock()
    return agent._execution_lock


_private_memories: dict[str, DhikrMemorySystem] = {}


def _private_dir(user_id: str) -> Path:
    """Where this user's own memory and learning live."""
    import hashlib

    return (
        Path(os.getenv("MIZAN_DATA_DIR", "/data/mizan"))
        / "private"
        / hashlib.sha256(user_id.encode()).hexdigest()
    )


def _private_memory(user: TokenPayload) -> DhikrMemorySystem:
    """This user's own memory database, shared by all their agents."""
    directory = _private_dir(user.user_id)
    key = str(directory)
    if key not in _private_memories:
        directory.mkdir(parents=True, exist_ok=True)
        _private_memories[key] = DhikrMemorySystem(db_path=str(directory / "memory.db"))
    return _private_memories[key]


def _from_template(instance, template) -> None:
    """What a user's copy takes from its agent: who owns it, whether it is shared, its
    provider warning and its Nafs level (the record is the agent's own)."""
    instance.owner_id = getattr(template, "owner_id", None)
    instance.shared = bool(getattr(template, "shared", True))
    instance.provider_warning = getattr(template, "provider_warning", None)
    instance.nafs_level = max(instance.nafs_level, getattr(template, "nafs_level", 1) or 1)


def _private_agent(user: TokenPayload, template):
    """This user's own instance of an agent, with private memory and learning."""
    key = (user.user_id, template.id)
    if key not in _user_agents:
        private_memory = _private_memory(user)
        instance = create_agent(
            template.role,
            name=template.name,
            config=deepcopy(template.config),
            **_agent_services(
                memory=private_memory,
                knowledge_graph=private_memory.knowledge_graph,
                plugin_manager=None,  # plugins are the server's, not a user's team's
            ),
        )
        instance.ai_model, instance.ai_client = template.ai_model, template.ai_client
        instance._template_revision = getattr(template, "_config_revision", 0)
        instance._template_id = template.id
        _from_template(instance, template)
        _user_agents[key] = instance
    instance = _user_agents[key]
    # The user's agents form their own Majlis: each knows the others, so
    # MIZAN can give each part of a request to the agent that fits it.
    team = _user_teams.setdefault(user.user_id, {})
    team[instance.id] = instance
    _wire_agent(instance, team)
    return instance


async def chat_agent_for(user: TokenPayload, template):
    if not _agent_visible(user, template):
        # Someone else's own agent: this person is answered by the shared one.
        template = _tadbir_coordinator() or template
    if user.has_role("admin"):
        return template
    for other in active_agents.values():
        if _agent_visible(user, other):
            _private_agent(user, other)
    team = _user_teams.get(user.user_id, {})
    for member_id, member in list(team.items()):
        found = active_agents.get(getattr(member, "_template_id", None) or "")
        if found is None or not _agent_visible(user, found):
            team.pop(member_id, None)  # its agent was removed or is no longer theirs
    instance = _private_agent(user, template)
    if instance._template_revision != getattr(template, "_config_revision", 0):
        async with agent_settings_lock(instance):
            instance.name = template.name
            instance.config = deepcopy(template.config)
            instance.ai_model, instance.ai_client = template.ai_model, template.ai_client
            instance._template_revision = getattr(template, "_config_revision", 0)
            _from_template(instance, template)
    return instance


async def authorize_session(session_id: str, user: TokenPayload, *, create: bool = False):
    if not session_id or len(session_id) > 100:
        raise HTTPException(400, "Invalid session id")
    if not await memory.authorize_session(
        session_id, user.user_id, create=create, adopt_legacy=user.has_role("admin")
    ):
        raise HTTPException(404, "Session not found")


# === CHAT ===


def choose_agent_for_task(task: str) -> str:
    """Thompson-sample an agent by its learned success in this task's category.

    Each agent's Shukr record is a Beta posterior; sampling balances using
    proven agents with occasionally trying less-tested ones.
    """
    agents = list(active_agents.values())
    first = agents[0]
    try:
        category = first._classify_task(task)
        samples = {agent.id: agent.shukr.posterior(agent.id, category).sample() for agent in agents}
        return str(max(samples, key=lambda agent_id: samples[agent_id]))
    except Exception:
        return cast(str, first.id)


async def chat_history(session_id: str, session: dict, agent, task: str) -> list[dict]:
    """Model-sized history: running summary of old turns + recent turns that fit."""
    from providers import effective_limits
    from reasoning.context_engine import ContextEngine, agent_summarizer

    try:
        window, _ = effective_limits(
            getattr(agent, "ai_client", None), getattr(agent, "ai_model", "") or ""
        )
        reserve = agent._history_reserve(window) if hasattr(agent, "_history_reserve") else 0
        history: list[dict] = await ContextEngine(memory).history_for(
            session_id, window, agent_summarizer(agent), current=task, reserved_tokens=reserve
        )
        return history
    except Exception as exc:  # noqa: BLE001 - history assembly must never stop a chat
        logger.warning("Context engine unavailable; using recent turns: %s", exc)
        return list(session["history"][:-1][-50:])


# The learning and training choices (docs/consent.md).
CONSENT_KEYS = CONSENT_PREFERENCES


def consent_bindings(preferences: list[dict]) -> contextlib.ExitStack:
    """The user's own choices for this run (docs/consent.md): MIZAN learns from
    their work for them unless ``learning: off``; their words become training
    candidates only with ``training: on``."""
    from memory import stateless

    chosen = {str(item["key"]): str(item["value"]).strip().lower() for item in preferences}
    stack = contextlib.ExitStack()
    if chosen.get("learning") == "off":
        stack.enter_context(stateless.no_learning("learning: off"))
    if chosen.get("training") == "on":
        stack.enter_context(stateless.allow_training("training: on"))
    return stack


async def owner_consent(owner_id: str | None) -> contextlib.ExitStack:
    """:func:`consent_bindings` for a run done for ``owner_id`` (a watcher, a
    queued or scheduled task, the WebSocket chat). If their choices cannot be
    read, nothing is learned or captured: the safe reading of a choice unknown."""
    if not owner_id:
        return contextlib.ExitStack()
    try:
        return consent_bindings(await memory.get_chat_preferences(owner_id))
    except Exception:  # noqa: BLE001 - never fail a run over a preference read
        logger.warning("Preferences unavailable; this run learns and keeps nothing")
        return consent_bindings([{"key": "learning", "value": "off"}])


async def chat_context(
    user: TokenPayload,
    session_id: str,
    session: dict,
    agent,
    task: str,
    workspace_id: str | None = None,
):
    # Chat routes have already appended the current input for persistence.
    # Pass prior turns once; BaseAgent appends the current task itself.
    preferences = await memory.get_chat_preferences(user.user_id)
    from memory import stateless

    recall_off = stateless.active() or any(
        item["key"] == "cross_chat_recall" and str(item["value"]).strip().lower() == "off"
        for item in preferences
    )
    history = await chat_history(session_id, session, agent, task)
    # 'Azm: a new chat on a project (or with an agent) starts where the last one left
    # it; carried across chats like recall, so off with it (docs/azm.md).
    handoff = None
    from memory import azm

    # learning: off keeps nothing for the person, and so starts them from nothing kept.
    learning_off = not stateless.learns() or any(
        item["key"] == "learning" and str(item["value"]).strip().lower() == "off"
        for item in preferences
    )
    if not history and not recall_off and not learning_off and azm.kept_for(user.user_id):
        try:
            handoff = await asyncio.to_thread(
                azm.opening,
                user.user_id,
                chat_id=session_id,
                workspace_id=workspace_id
                or await memory.session_workspace(user.user_id, session_id),
                agent_id=str(
                    getattr(agent, "_template_id", None) or getattr(agent, "id", "") or ""
                ),
                task=task,
            )
        except Exception:  # noqa: BLE001 - a hand-off never stops a chat
            logger.warning("Hand-off unavailable for a new chat", exc_info=True)
    return {
        "session_id": session_id,
        **({"workspace_id": workspace_id} if workspace_id else {}),
        "history": history,
        # Your own words from other chats; shown under the answer when used,
        # and off when you set the preference cross_chat_recall: off.
        "conversation_memory": []
        if recall_off
        else await memory.recall_conversations(user.user_id, task, exclude_session=session_id),
        "user_preferences": preferences,
        **({"handoff": handoff} if handoff else {}),
    }


_stream_sessions: set[tuple[str, str]] = set()
_stream_runs: dict[tuple[str, str], ChatRunLease] = {}


@app.get("/api/chat/{session_id}/run-state")
async def chat_run_state(
    session_id: str,
    request_id: uuid.UUID | None = None,
    user: TokenPayload = Depends(require_auth),
):
    if not session_id or len(session_id) > 100:
        raise HTTPException(400, "Invalid session id")
    owner = await memory.session_owner(session_id)
    if owner is None:
        # A browser can save its UUID before the first POST reaches us. This
        # read must neither create nor adopt a session simply to recover it.
        return {"state": "idle", "request": None, "history_saved": None}
    await authorize_session(session_id, user)
    lease = _stream_runs.get((user.user_id, session_id))
    if lease is not None and not lease.finished:
        # This is session availability: live work takes precedence over a
        # requested older/missing receipt. Return its explicit server identity.
        return {"state": "active", "request": lease.public(), "history_saved": lease.history_saved}
    ledger = ChatStreamLedger(memory._get_conn, memory._release_conn)
    return ledger.run_state(user.user_id, session_id, str(request_id) if request_id else None)


class StopChatRequest(BaseModel):
    request_id: uuid.UUID | None = None


@app.post("/api/chat/{session_id}/stop")
async def stop_chat(
    session_id: str, req: StopChatRequest | None = None, user: TokenPayload = Depends(require_auth)
):
    """Stop the user's active run in this chat (the Stop button). A dropped
    connection never does this: the run goes on and saves its answer."""
    if not session_id or len(session_id) > 100:
        raise HTTPException(400, "Invalid session id")
    if await memory.session_owner(session_id) is None:
        return {"stopped": False}
    await authorize_session(session_id, user)
    lease = _stream_runs.get((user.user_id, session_id))
    if (
        lease is None
        or lease.producer is None
        or lease.producer.done()
        or (
            req is not None
            and req.request_id is not None
            and str(req.request_id) != lease.request_id
        )
    ):
        return {"stopped": False}
    lease.stop_requested = True
    lease.producer.cancel()
    return {"stopped": True, "request_id": lease.request_id}


class SteerRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=8000)


@app.post("/api/chat/{session_id}/steer")
async def steer_chat(
    session_id: str, req: SteerRequest, user: TokenPayload = Depends(require_auth)
):
    """Add words to your run that is working in this chat: it reads them before its next
    step (priority "next"). 409 when no run of yours works there: send it as a message."""
    from agents import steering

    if not session_id or len(session_id) > 100:
        raise HTTPException(400, "Invalid session id")
    await authorize_session(session_id, user)
    if not _chat_messages.check(f"user:{user.user_id}"):
        raise HTTPException(
            429,
            "Too many messages; wait a moment",
            headers=_rate_headers(_chat_messages, f"user:{user.user_id}"),
        )
    accepted = steering.offer(user.user_id, session_id, req.content)
    if accepted is None:
        raise HTTPException(409, "No run of yours is working in this chat; send it as a message")
    return {"accepted": accepted}


@app.delete("/api/chat/{session_id}")
async def delete_chat(session_id: str, user: TokenPayload = Depends(require_auth)):
    """Delete a chat and everything MIZAN derived from it (Mahw). The answer is
    a receipt: what was removed from each store, how many checks ran over what
    is left, and how many traces were found (none, when it worked)."""
    from api import artifacts as artifact_store
    from memory import mahw
    from security.approvals import held_store

    await authorize_session(session_id, user)
    key = (user.user_id, session_id)
    lease = _stream_runs.get(key)
    if key in _stream_sessions or (
        lease is not None and lease.producer is not None and not lease.producer.done()
    ):
        raise HTTPException(409, "This chat is still answering; stop it first")
    receipt = await mahw.erase_chat(
        chat_db=memory.db_path,
        artifacts_db=artifact_store._db_path(),
        private=await _own_memory(user),
        owner=user.user_id,
        session_id=session_id,
        held_db=held_store().path,
    )
    active_sessions.pop(session_id, None)
    _stream_runs.pop(key, None)
    # A scheduled job's own chat: its runs no longer point at it, and say it was erased
    # (the job's next run starts the chat again, empty).
    scheduler.forget_chat(user.user_id, session_id)
    from security import sakk

    sakk.record(
        user.user_id,
        "erase",
        {
            "chat": sakk.store().mac(user.user_id, session_id),
            "removed": sum(int(v) for v in (receipt.get("removed") or {}).values()),
            "traces": int(receipt.get("traces") or 0),
        },
        "chat erased (Mahw)",
    )
    return receipt


class ChatUpdate(BaseModel):
    """Name a chat (``title``), bind it to one of the user's projects (``workspace_id``)
    or unbind it (``workspace_id: null``), or choose the agent that answers it
    (``agent_id``; null: MIZAN's own): at least one of these."""

    title: str | None = Field(
        None, description="The chat's name: 1-120 characters after trimming, one line."
    )
    workspace_id: str | None = Field(
        None,
        min_length=1,
        max_length=100,
        description="The project this chat works on; null unbinds it.",
    )
    agent_id: str | None = Field(
        None,
        min_length=1,
        max_length=100,
        description="The agent that answers this chat (shared or your own); null: MIZAN's own.",
    )

    @field_validator("title")
    @classmethod
    def _one_line_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        title = value.strip()
        if not title:
            raise ValueError("A chat title cannot be empty")
        if len(title) > 120:
            raise ValueError("A chat title has at most 120 characters")
        # Control characters (newlines, tabs, NUL, DEL, C1) and lone surrogates.
        if any(unicodedata.category(char) in ("Cc", "Cs") for char in title):
            raise ValueError("A chat title cannot contain control characters")
        return title

    @model_validator(mode="after")
    def _something_to_change(self) -> "ChatUpdate":
        sent = self.model_fields_set & {"title", "workspace_id", "agent_id"}
        if not sent:
            raise ValueError("Send a title, a workspace_id or an agent_id")
        if "title" in sent and self.title is None:
            raise ValueError("A chat title cannot be empty")
        return self


@app.patch("/api/chat/{session_id}")
async def update_chat(session_id: str, req: ChatUpdate, user: TokenPayload = Depends(require_auth)):
    """Name one of the user's chats (the chat list shows the title and searches it),
    bind it to one of their projects so its messages work on that project, or choose the
    agent that answers its messages that name none."""
    await authorize_session(session_id, user)
    answer: dict[str, Any] = {"session_id": session_id}
    chosen_agent: str | None = None
    if "agent_id" in req.model_fields_set:
        # Checked before anything changes: an agent this person may not use is a 404.
        if req.agent_id is not None:
            chosen_agent = _visible_agent(user, req.agent_id).id
        else:
            own = _mizan_own_agent()
            chosen_agent = own.id if own is not None else None
    if "workspace_id" in req.model_fields_set:
        if req.workspace_id:
            from workspace.context import authorize_owned_workspace

            authorize_owned_workspace(req.workspace_id, user.user_id)
        if not await memory.bind_session_workspace(user.user_id, session_id, req.workspace_id):
            raise HTTPException(404, "Session not found")  # erased meanwhile
        answer["workspace_id"] = req.workspace_id
    if "agent_id" in req.model_fields_set:
        if not await memory.bind_session_agent(user.user_id, session_id, chosen_agent):
            raise HTTPException(404, "Session not found")  # erased meanwhile
        answer["agent_id"] = chosen_agent
    if "title" in req.model_fields_set:
        if not await memory.rename_session(user.user_id, session_id, req.title):
            raise HTTPException(404, "Session not found")
        answer["title"] = req.title
    return answer


def chat_completion_receipt(result: dict) -> dict:
    """Carry observed completion state through storage and all chat transports."""
    return {
        key: result[key]
        for key in ("completion_status", "answer_delivered", "task_verified", "learning_capture")
        if key in result
    }


def chat_failure_payload(result: dict) -> dict:
    """Expose only fixed public errors, retaining the execution's final receipt."""
    public_errors = {
        "output_budget_exhausted": "The model reached its output limit before producing an answer. Try a smaller request or another model.",
        "provider_timeout": "The model took too long to answer, so MIZAN stopped waiting. What it had written is kept above. Ask again, or try a smaller request or another model.",
        "chat_run_timeout": "This chat reached its run time limit. No automatic retry was made; check saved history before sending more work.",
        "model_refused": "The model declined this request. Rephrase it or choose another model.",
        "provider_unavailable": "The model provider was overloaded or returned an error, and stayed that way through MIZAN's automatic retries. What it had written is kept above. Ask again in a moment, or choose another model.",
        "provider_rate_limited": "The selected model is rate-limited by its provider right now (free models are often busy). Try again in a minute, or choose another model.",
        "provider_credit": "The model provider's account has run out of credit (HTTP 402), so it refused the request before answering. An administrator needs to add credit at the provider; until then only short answers may get through.",
        "own_model_not_ready": "MIZAN's own model (Ruh) is selected as the language model, but it cannot answer in words yet: it returned no text. An administrator can choose a hosted model again in Settings → Providers. MIZAN's own recipes (Quran, hadith, calculations, code, and answers it learned) still work.",
        "empty_answer": "The model finished without writing an answer. Try again, or choose another model.",
        "budget_exhausted": "Your spending limit was reached. See Settings → Spending.",
    }
    code = result.get("error_code")
    if code == "provider_unavailable" and result.get("provider_status") == 429:
        code = "provider_rate_limited"
    if code == "paused":
        # Waqf: the pause's own words (an administrator's reason), never internals.
        public_errors["paused"] = str(result.get("error") or "Paused")[:400]
    if code == "research_failed":
        # Each angle by its objective and a fixed status word, never raw errors.
        raw = result.get("research")
        found: dict = raw if isinstance(raw, dict) else {}
        lines = ["Deep research found nothing to answer from:"] + [
            f"- {str(angle.get('objective', ''))[:200]}: "
            + ("not run" if angle.get("status") == "not_run" else "failed")
            for angle in (found.get("angles") or [])
            if isinstance(angle, dict)
        ]
        if found.get("stopped") == "run_cap":
            lines.append("The run reached its cost cap (DEEP_RESEARCH_MAX_COST_USD).")
        public_errors["research_failed"] = "\n".join(lines)
    budget = result.get("budget") if code == "budget_exhausted" else None
    if isinstance(budget, dict):
        public_errors["budget_exhausted"] = _budget_message(budget)
    if not isinstance(code, str) or code not in public_errors:
        code = "agent_failed"
    message = public_errors.get(
        code, "The agent could not complete this request. Any partial output was saved."
    )
    status = result.get("completion_status")
    receipt = {
        "completion_status": "incomplete"
        if code in public_errors or status == "incomplete"
        else "failed",
        "answer_delivered": False,
        "task_verified": False,
    }
    usage = result.get("usage")
    return {
        "code": code,
        "message": message,
        "usage": {**(usage if isinstance(usage, dict) else {}), **receipt},
        **({"budget": budget} if isinstance(budget, dict) else {}),
        **receipt,
    }


def _budget_message(budget: dict) -> str:
    """The spending-limit message, built only from numbers and fixed words."""
    if budget.get("reason") == "unpriced":
        return (
            "This model has no known price, so MIZAN cannot keep it inside your spending "
            "limit. Choose a priced model, or ask an administrator to add its price."
        )
    if budget.get("reason") == "unavailable":
        return "MIZAN cannot read its spending ledger right now, so no paid model call may run."
    if budget.get("scope") == "server":
        return (
            "Today's model spending for everyone on this server is used up, so MIZAN did not "
            "send this to the model. It renews at midnight UTC, or an administrator can raise "
            "it. MIZAN's own tools (Quran, hadith, calculations, dates) still work without "
            "the model."
        )
    word = "daily" if budget.get("period") == "day" else "monthly"
    limit = budget.get("limit_usd")
    amount = f" of ${float(limit):.2f}" if isinstance(limit, (int, float)) else ""
    renews = _renews_in_words(str(budget.get("resets_at") or ""))
    return (
        f"Your {word} model budget{amount} is used up, so MIZAN did not send this to the "
        f"model. It renews {renews}. See Settings → Spending for what was used. MIZAN's own "
        "tools (Quran, hadith, calculations, dates) still work without the model."
    )


def _renews_in_words(stamp: str) -> str:
    """ "on 28 Oct at 00:00" from an ISO time in the person's own zone."""
    from datetime import datetime

    try:
        moment = datetime.fromisoformat(stamp)
    except ValueError:
        return "later"
    return f"on {moment.day} {moment.strftime('%b')} at {moment:%H:%M}"


def chat_provider_attempts(agent) -> dict:
    """Copy only measured attempt timings, never exception text or guessed usage."""
    timings = getattr(agent, "_execution_timings", None)
    raw = timings.get("provider_attempts") if isinstance(timings, dict) else None
    if not isinstance(raw, list):
        return {}
    attempts = []
    provider_ms = 0.0
    for attempt in raw[:64]:
        if not isinstance(attempt, dict):
            continue
        mode, outcome, elapsed = (
            attempt.get("mode"),
            attempt.get("outcome"),
            attempt.get("latency_ms"),
        )
        if (
            not isinstance(mode, str)
            or mode not in {"stream", "create"}
            or not isinstance(outcome, str)
            or outcome not in {"completed", "failed", "cancelled", "timed_out"}
            or not isinstance(elapsed, (int, float))
            or isinstance(elapsed, bool)
            or not 0 <= elapsed <= 86_400_000
        ):
            continue
        attempts.append({"mode": mode, "outcome": outcome, "latency_ms": elapsed})
        provider_ms += elapsed
    if not attempts:
        return {}
    return {
        "provider_attempts": attempts,
        "provider_attempt_count": len(attempts),
        "provider_ms": round(provider_ms, 1),
    }


def _prepare_images(owner: str, images: list[ImageIn]) -> list[Any]:
    """Each attached image checked, re-encoded without its metadata, and kept
    for its owner (Basar); a file that is not a readable image is refused."""
    prepared = []
    for item in images:
        try:
            image = basar.prepare(basar.decode(item.data))
        except basar.ImageError as exc:
            raise HTTPException(400, str(exc)) from exc
        basar.store(owner, image)
        prepared.append(image)
    return prepared


_DOCUMENT_STATUS = {"document_unsupported": 415, "document_too_large": 413, "document_busy": 503}
# What the composer sends with one message at most, images and documents together
# (frontend/src/utils/chatDocuments.ts MAX_TOTAL_BYTES); a client that sends more is refused.
MAX_ATTACHMENT_BYTES = 36 * 1024 * 1024


def _attachment_bytes(items: list[ImageIn] | list[DocumentIn]) -> int:
    """How many bytes base64 attachments decode to, counted without decoding them."""
    total = 0
    for item in items:
        body = item.data.split(",", 1)[1] if item.data.startswith("data:") else item.data
        total += len(body) * 3 // 4 - body[-2:].count("=")
    return total


def _check_attachments(images: list[ImageIn], documents: list[DocumentIn]) -> None:
    if _attachment_bytes(images) + _attachment_bytes(documents) > MAX_ATTACHMENT_BYTES:
        raise HTTPException(
            413,
            {
                "code": "attachments_too_large",
                "message": "The files attached to this message are more than 36 MB together. "
                "Send fewer or smaller files, or send them over more than one message.",
            },
        )


async def _read_documents(owner: str, documents: list[DocumentIn]) -> list[Any]:
    """Each attached document read (Qira'ah), all of them before any is kept: a file
    MIZAN cannot read is refused before anything runs, with a plain sentence saying why,
    and leaves nothing on disk (:func:`_keep_documents` keeps them once the message that
    names them is saved)."""
    from perception import qiraah

    prepared = []
    for item in documents:
        name = qiraah.clean_name(item.name)
        try:
            raw = await asyncio.to_thread(basar.decode, item.data)
        except basar.ImageError:
            raise HTTPException(
                422,
                {
                    "code": "document_unreadable",
                    "message": f"{name} did not arrive whole. Attach it again.",
                },
            ) from None
        try:
            document = await qiraah.read(name, raw, owner=owner)
        except qiraah.DocumentError as exc:
            raise HTTPException(
                _DOCUMENT_STATUS.get(exc.code, 422), {"code": exc.code, "message": str(exc)}
            ) from None
        prepared.append(document)
    return prepared


def _keep_documents(owner: str, documents: list[Any]) -> None:
    """The texts of a saved message's documents, kept so the next turn can read them."""
    from perception import qiraah

    for document in documents:
        try:
            qiraah.store(owner, document)
        except OSError as exc:  # the turn still reads it; the next one will not
            logger.warning("A document's text could not be kept: %s", type(exc).__name__)


def _user_metadata(message: dict) -> dict:
    metadata = message.get("metadata") or {}
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except ValueError:
            metadata = {}
    return metadata if isinstance(metadata, dict) else {}


async def _earlier_documents(owner: str, session_id: str) -> list[Any]:
    """The documents of the user's previous message in this chat, if it had any."""
    from perception import qiraah

    try:
        recent = await memory.get_messages(session_id, limit=6)
    except Exception:  # noqa: BLE001 - no history: nothing to read
        return []
    for message in reversed(recent):
        if message.get("role") != "user":
            continue
        ids = [str(item.get("id", "")) for item in _user_metadata(message).get("documents") or []]
        return [doc for sha in ids if (doc := qiraah.load(owner, sha)) is not None]
    return []


async def _earlier_images(owner: str, session_id: str) -> list[Any]:
    """The images of the user's previous message in this chat, if it had any."""
    try:
        recent = await memory.get_messages(session_id, limit=6)
    except Exception:  # noqa: BLE001 - no history: nothing to show
        return []
    for message in reversed(recent):
        if message.get("role") != "user":
            continue
        metadata = message.get("metadata") or {}
        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata)
            except ValueError:
                metadata = {}
        shas = [str(item.get("sha", "")) for item in metadata.get("images") or []]
        return [image for sha in shas if (image := basar.load(owner, sha)) is not None]
    return []


@app.get("/api/media/{sha}")
async def get_media(sha: str, user: TokenPayload = Depends(require_auth)):
    """One of your own images from a chat (Basar); never another user's."""
    image = basar.load(user.user_id, sha)
    if image is None:
        raise HTTPException(404, "Image not found")
    return Response(
        content=image.data,
        media_type=image.media_type,
        headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )


async def _turn_checkpoint(
    channel: Any, owner_id: str, workspace_id: str, session_id: str, request_id: str
) -> dict | None:
    """Save the project as it is before this message (one read of the project; nothing
    is written when it is unchanged since the last checkpoint) and announce it. A failure
    is reported and the turn goes on. The checkpoint names its chat and request, never
    the message's words, so erasing the chat (Mahw) leaves none of them behind."""
    from workspace.store import WorkspaceStore

    try:
        saved = await asyncio.to_thread(
            WorkspaceStore(owner_id).checkpoint,
            workspace_id,
            "Before a chat message",
            kind="turn",
            origin={"session_id": session_id, "request_id": request_id},
        )
    except HTTPException as exc:
        await channel.emit("checkpoint", workspace_id=workspace_id, error=str(exc.detail)[:300])
        return None
    except Exception:
        logger.exception("Turn checkpoint failed for project %s", workspace_id)
        await channel.emit(
            "checkpoint", workspace_id=workspace_id, error="The project could not be saved"
        )
        return None
    await channel.emit(
        "checkpoint",
        workspace_id=workspace_id,
        checkpoint_id=saved["id"],
        checkpoint_kind="turn",
        reused=saved["reused"],
        created_at=saved["created_at"],
    )
    return {"workspace_id": workspace_id, "id": saved["id"]}


@app.post("/api/chat/stream", response_class=StreamingResponse)
async def stream_chat(
    req: StreamChatMessage,
    user: TokenPayload = Depends(require_auth),
):
    """One authenticated POST produces one SSE stream; it is never replayed.

    The run belongs to the server, not to the connection: if the reader
    disconnects or stalls, the run still finishes and saves its answer, and
    ``/api/chat/{session_id}/run-state`` reports it active until then. Only
    ``POST /api/chat/{session_id}/stop`` cancels it. Clients must not
    automatically retry with a fresh request UUID after an uncertain network
    outcome; read owned chat history instead.
    """
    return await _chat_turn(req, user)


async def _chat_turn(
    req: StreamChatMessage, user: TokenPayload, agui: Any = None
) -> ChatStreamingResponse:
    """The web chat's turn. With ``agui`` (an ``api.agui.Held``, POST /api/agui) a
    client answers held actions after the run: nothing is asked mid-run, and what the
    permission mode says needs the person is held and collected for the run's
    interrupts."""
    request_started = asyncio.get_running_loop().time()
    if req.research and not req.research_confirmed:
        # Nothing saved, nothing spent: the cost is confirmed first (FR-008).
        raise HTTPException(
            409,
            {
                "code": "research_unconfirmed",
                "message": "Deep research needs its cost confirmed: turn on the "
                "confirmation in the Deep research option, then send again.",
            },
        )
    if not _chat_messages.check(f"user:{user.user_id}"):
        raise HTTPException(
            429,
            "Too many messages; wait a moment",
            headers=_rate_headers(_chat_messages, f"user:{user.user_id}"),
        )
    if req.model_override:
        # A model no provider here serves is refused before the chat is created
        # (model_invalid | model_unknown | model_not_configured; api/model_choice.py).
        from api import model_choice

        try:
            model_choice.check(req.model_override)
        except model_choice.ModelRefused as refused:
            raise HTTPException(422, {"code": refused.code, "message": refused.message}) from None
    await authorize_session(req.session_id, user, create=True)
    # The project this message works on: the one sent, else the one the chat is bound to.
    stored_workspace = await memory.session_workspace(user.user_id, req.session_id)
    workspace_id = req.workspace_id or stored_workspace
    workspace_context: Any = None
    if workspace_id:
        try:
            from workspace import context as selected_workspace_context
        except ImportError as exc:
            raise HTTPException(503, "Coding workspaces are not available") from exc
        workspace_context = selected_workspace_context
        try:
            workspace_context.authorize_owned_workspace(workspace_id, user.user_id)
        except HTTPException:
            if req.workspace_id:
                raise
            # The chat's project was deleted: the chat goes on without one.
            await memory.bind_session_workspace(user.user_id, req.session_id, None)
            workspace_id, workspace_context = None, None
    if workspace_context:
        # A background job working in this project alone: the message waits (409
        # project_claimed), refused before anything is claimed or saved.
        workspace_context.refuse_if_claimed(user.user_id, workspace_id)
    # The project's settings fill what the message leaves out (its model, effort and
    # mode) and bind its cap per run (docs/coding-workspaces.md, Settings).
    project_settings: dict = {"defaults": {}, "run_usd": None}
    if workspace_id:
        try:
            from workspace.store import WorkspaceStore

            project_settings = WorkspaceStore(user.user_id).settings(workspace_id)
        except HTTPException:
            pass
    project_defaults = project_settings["defaults"]
    chosen_model = req.model_override or project_defaults.get("model")
    if chosen_model and not req.model_override:
        # A project's saved default is checked like a message's own choice (it may
        # name a model no provider here serves any more), before anything is claimed.
        from api import model_choice

        try:
            model_choice.check(chosen_model)
        except model_choice.ModelRefused as refused:
            raise HTTPException(
                422,
                {
                    "code": refused.code,
                    "message": f"The project's default model: {refused.message} "
                    "Change it in the project's settings.",
                },
            ) from None
    chosen_effort = req.effort or project_defaults.get("effort")
    # The chat's agent answers a message that names none (docs/personal-agents.md).
    template, chat_agent_binding = await _chat_agent(user, req.session_id, req.agent_id)
    agent_id = _agent_key(template)
    if agent_id not in active_agents and not req.content.startswith("/"):
        raise HTTPException(503, "No agents available")
    agent = await chat_agent_for(user, template) if agent_id in active_agents else None
    # A chat that sends no mode gets its project's, its agent's own, else the server's
    # default (MIZAN_DEFAULT_PERMISSION_MODE, ask). Read here, before anything is claimed,
    # so a setting that does not parse is a 503 config_invalid, not a broken stream.
    effective_mode = (
        req.permission_mode or project_defaults.get("permission_mode") or _permission_mode(agent)
    )
    if not chosen_model and agent is not None:
        chosen_model = _routed_model(agent, effective_mode, req.content)
    # Loop 5 slice 1: main chat resolves the user's BYO key first (server
    # env second), records stream usage, and honours user-set hard caps
    # before anything is claimed or spent. Admin turns run on the shared
    # template agent, so they are never swapped. BYO storage disabled
    # falls back to the existing env-only client (logged by type only).
    chat_provider_original = None
    chat_provider_metered = None
    if agent is not None and not user.has_role("admin"):
        from api.byo import get_store
        from byo.store import MasterKeyMissing, NoProviderKey
        from byo.wiring import CapBlocked, chat_metered_provider

        try:
            chat_provider_metered = chat_metered_provider(agent, user.user_id, store=get_store())
        except CapBlocked as blocked:
            raise HTTPException(
                402,
                {"code": "hard_cap_reached", "message": str(blocked)},
            ) from None
        except NoProviderKey as missing:
            raise HTTPException(
                503,
                {"code": "no_provider_key", "message": str(missing)},
            ) from None
        except MasterKeyMissing as exc:
            logger.info("byo chat wiring fallback: %s", type(exc).__name__)
        # Swap happens below, once the request is claimed: a refusal in
        # between must not leave the agent holding this turn's provider.
    resume = None
    if req.continue_run:
        # Checked before the request is claimed: a refusal leaves the chat free.
        from security import katib

        resume = await asyncio.to_thread(katib.resumable, user.user_id, req.continue_run)
        if resume is None or resume["session"] != req.session_id:
            raise HTTPException(404, "No interrupted run of yours to continue in this chat")
    _check_attachments(req.images, req.documents)
    # A PDF is read in a bounded process of its own; a document MIZAN cannot read stops
    # here, before any document or image of the message is kept (no message would name them).
    documents = await _read_documents(user.user_id, req.documents)
    # Decoding and re-encoding is CPU work; keep it off the event loop.
    attached = await asyncio.to_thread(_prepare_images, user.user_id, req.images)
    request_id, message_id = str(req.request_id), str(uuid.uuid4())
    ledger = ChatStreamLedger(memory._get_conn, memory._release_conn)
    previous = ledger.claim(
        user.user_id,
        request_id,
        req.session_id,
        message_id,
        # The receipt keeps which images and documents were sent, never the files.
        {
            **req.model_dump(mode="json", exclude={"images", "documents", "context_blocks"}),
            "context_blocks": [block.kind for block in req.context_blocks],
            "images": [image.sha for image in attached],
            "documents": [document.sha for document in documents],
        },
    )
    if previous:
        raise HTTPException(
            409,
            {
                "code": "request_already_submitted",
                "message": "Read session history; this request will not run again",
                **previous,
            },
        )
    stream_key = (user.user_id, req.session_id)
    previous_lease = _stream_runs.get(stream_key)
    if previous_lease is not None and previous_lease.stop_requested and not previous_lease.finished:
        # Stop is final for the person at once; the server may still be cancelling.
        await wait_for_stop(previous_lease)
    if previous_lease is not None:
        drop_finished(_stream_runs, _stream_sessions, stream_key, previous_lease)
        previous_lease = _stream_runs.get(stream_key)
    if stream_key in _stream_sessions:
        ledger.update(user.user_id, request_id, "rejected")
        raise HTTPException(
            409,
            {
                "code": "chat_stream_active",
                "message": "A chat stream is still active for this session.",
                "request_id": request_id,
                "session_id": req.session_id,
                "active_request": previous_lease.public() if previous_lease else None,
            },
        )
    if len(_stream_sessions) >= security_config.ws_max_connections:
        ledger.update(user.user_id, request_id, "rejected")
        raise HTTPException(
            429,
            {
                "code": "chat_capacity_reached",
                "message": "Chat capacity is currently full.",
                "request_id": request_id,
            },
        )
    _stream_sessions.add(stream_key)
    lease = ChatRunLease(req.session_id, request_id, message_id)
    _stream_runs[stream_key] = lease

    def release_finished_run(_task=None):
        # A closed socket does not prove producer cancellation finished, and a
        # completed producer does not prove all terminal frames were delivered.
        if lease.finished and _stream_runs.get(stream_key) is lease:
            _stream_runs.pop(stream_key, None)
            _stream_sessions.discard(stream_key)

    def transport_finished():
        lease.transport_finished = True
        if lease.producer is None:
            # No body iteration means no provider or tool invocation started.
            try:
                ledger.update(user.user_id, request_id, "rejected")
            except Exception:
                logger.warning("Unstarted chat receipt update unavailable")
        release_finished_run()

    if req.fix and not workspace_id:
        raise HTTPException(422, "Fix with MIZAN needs the chat's project")

    if req.workspace_id and req.workspace_id != stored_workspace:
        # Sending with a project binds the chat to it, so later messages keep it.
        await memory.bind_session_workspace(user.user_id, req.session_id, req.workspace_id)
    if chat_agent_binding is not _UNSET:
        # Sending with an agent binds the chat to it; an agent that is gone is unbound.
        await memory.bind_session_agent(user.user_id, req.session_id, chat_agent_binding)
    if chat_provider_metered is not None and agent is not None:
        chat_provider_original = agent.ai_client
        agent.ai_client = chat_provider_metered
    channel = ChatEventChannel(
        session_id=req.session_id, message_id=message_id, request_id=request_id
    )
    cancellation_reason = "task_cancelled"

    async def process_stream():
        nonlocal cancellation_reason
        from api.usage import build_usage_summary, verification_summary

        binding = bind_principal(user)
        workspace_binding = (
            workspace_context.bind_workspace(workspace_id) if workspace_context else None
        )
        # Delete and restore wait while this run works in the project.
        busy = contextlib.ExitStack()
        from api import iqtisad

        # Every paid call of this run is recorded under its request.
        busy.enter_context(iqtisad.bind_request(request_id))
        # The user's learning and training choices (docs/consent.md).
        busy.enter_context(await owner_consent(user.user_id))
        turn_checkpoint: dict | None = None
        session: dict | None = None
        response_parts: list[str] = []
        response_characters = 0
        execution_started = False
        persisted = False
        persistence_failed = False
        result: dict | None = None
        execution_stage = "context_preparation"
        lease.update(phase=execution_stage)
        terminal_status = "error"
        trace = thinking_stream.create_trace(message_id)
        artifact_ids: list[str] = []  # delivered, in order; kept on the message
        tool_calls = [0]  # tool_start frames of this run, for chat_complete.verification
        selected_model: str | None = None

        async def deliver(kind: str, **data):
            nonlocal cancellation_reason, execution_stage
            previous_stage = execution_stage
            execution_stage = "delivery"
            try:
                await channel.emit(kind, **data)
            except StreamDeliveryError as exc:
                # Delivery failures must stop the execution rather than trigger
                # an agent recovery call or subsequent tools.
                cancellation_reason = "delivery_failed"
                raise asyncio.CancelledError("Chat delivery stopped") from exc
            else:
                execution_stage = previous_stage

        async def saved_artifact(reference: Any):
            # Agent/tool output is not an authorization source. Resolve only
            # artifacts actually stored for this principal and this session.
            from api.artifacts import get_artifact

            artifact_id = reference.get("id") if isinstance(reference, dict) else None
            if not isinstance(artifact_id, str) or artifact_id in artifact_ids:
                return
            artifact = get_artifact(user_id=user.user_id, artifact_id=artifact_id)
            if not artifact or artifact["session_id"] != req.session_id:
                return
            artifact_ids.append(artifact_id)
            # Large content is read from the owner-protected artifact endpoint.
            await deliver(
                "artifact", artifact={k: v for k, v in artifact.items() if k != "content"}
            )

        def published_artifacts():
            # This request's own run of the agent: the base agent may still hold
            # another run's tool results.
            from agents.base import run_of

            for receipt in getattr(run_of(agent), "_last_tool_results", []) or []:
                tool_result = receipt.get("result")
                if receipt.get("name") == "workspace_artifact" and isinstance(tool_result, dict):
                    yield tool_result.get("artifact", tool_result)

        async def stream_cb(chunk: str, **kwargs):
            nonlocal response_characters, execution_started, cancellation_reason, execution_stage
            execution_started = True
            execution_stage = "agent_execution"
            lease.provider_attempt_count = None
            lease.update(phase="agent_execution")
            kind = kwargs.get("chunk_type", "text")
            if kind == "tool_use":
                await deliver("tool_use", tool_name=kwargs.get("tool_name", "unknown"))
                # A successfully saved artifact survives a later model failure.
                for reference in published_artifacts():
                    await saved_artifact(reference)
                return
            if kind == "artifact":
                await saved_artifact(kwargs.get("artifact"))
                return
            if kind == "retract":
                # The agent withdrew a draft it streamed (PreCompletion, the capability
                # nudge): it leaves the live reply and is never saved as a partial.
                kept = withdrawn("".join(response_parts), kwargs.get("text"))
                if kept is not None:
                    response_parts[:] = [kept] if kept else []
                    response_characters = len(kept)
                    await deliver("chat_retract", characters=len(str(kwargs.get("text"))))
                return
            response_characters += len(chunk)
            if response_characters > MAX_RESPONSE_CHARACTERS:
                cancellation_reason = "response_limit_exceeded"
                execution_stage = "delivery"
                raise asyncio.CancelledError("Chat response exceeds the output limit")
            response_parts.append(chunk)
            for start in range(0, len(chunk), TEXT_CHUNK_CHARACTERS):
                await deliver("chat_stream", chunk=chunk[start : start + TEXT_CHUNK_CHARACTERS])

        async def thinking_cb(phase: str, content: str, confidence: float, metadata: dict):
            nonlocal execution_started, execution_stage
            execution_started = True
            execution_stage = "agent_execution"
            lease.provider_attempt_count = None
            lease.update(phase="agent_execution")
            thinking_stream.add_step(
                trace.request_id, ThinkingPhase(phase), content, confidence, metadata
            )
            if req.thinking:
                await deliver(
                    "thinking",
                    phase=phase,
                    content=content,
                    confidence=confidence,
                    metadata=metadata,
                )

        async def save_assistant(content: str, metadata: dict):
            nonlocal persistence_failed
            try:
                await memory.save_message(
                    req.session_id, "assistant", content, agent_id, metadata=metadata
                )
                lease.history_saved = True
            except Exception:
                lease.history_saved = False
                persistence_failed = True
                raise

        def interruption_receipt() -> dict:
            return {
                "cancellation_reason": cancellation_reason,
                "execution_stage": execution_stage,
                "request_elapsed_ms": round(
                    (asyncio.get_running_loop().time() - request_started) * 1000, 1
                ),
            }

        def billing_now() -> dict:
            from byo.wiring import chat_billing_metadata

            result: dict = chat_billing_metadata(chat_provider_metered)
            return result

        async def persist_partial(status: str, final_result: dict | None = None):
            nonlocal persisted
            if persisted or session is None:
                return
            from agents.base import run_of

            ran = run_of(agent)  # this request's own run of the agent
            usage = (
                build_usage_summary(getattr(ran, "_llm_calls", []) or [])
                if agent and execution_started
                else {}
            )
            if execution_started and (attempts := chat_provider_attempts(ran)):
                usage["timings"] = attempts
                lease.provider_attempt_count = attempts["provider_attempt_count"]
            receipt = (
                chat_failure_payload({"usage": usage, **final_result})
                if final_result is not None
                else {
                    "completion_status": "incomplete",
                    "answer_delivered": False,
                    "task_verified": False,
                }
            )
            partial = "".join(response_parts)
            await save_assistant(
                partial,
                {
                    "message_id": message_id,
                    "request_id": request_id,
                    "status": status,
                    "partial": True,
                    "usage": usage,
                    "billing": billing_now(),
                    "usage_incomplete": final_result is None,
                    **receipt,
                    **(interruption_receipt() if status == "cancelled" else {}),
                },
            )
            if partial.strip():
                # An empty reply is stored with its receipt but never replayed as a turn.
                session["history"].append({"role": "assistant", "content": partial})
            persisted = True

        try:
            if workspace_context:
                try:
                    busy.enter_context(workspace_context.running_in(user.user_id, workspace_id))
                except HTTPException as refused:
                    # A job claimed the project after the check before the stream: the
                    # run ends at once with the reason, nothing saved or started.
                    detail = refused.detail if isinstance(refused.detail, dict) else {}
                    await channel.emit(
                        "error",
                        code=str(detail.get("code") or "project_busy"),
                        message=str(detail.get("message") or refused.detail),
                        completion_status="incomplete",
                        answer_delivered=False,
                        task_verified=False,
                    )
                    return
            selected_model = chosen_model or (agent.ai_model if agent else None)
            # First frame: what this run will use, so a client need not guess (docs/api-testing.md).
            await channel.emit(
                "run_info",
                model=selected_model,
                permission_mode=effective_mode,
                agent_id=agent_id,
                workspace_bound=bool(workspace_id),
                orchestration=_orchestration(agent),
            )
            await channel.emit(
                "status",
                status="accepted",
                phase="context_preparation",
                elapsed_ms=lease.public()["elapsed_ms"],
                streaming_mode="buffered" if str(selected_model).startswith("ruh") else "provider",
                input_modalities=["text"],
            )
            session = active_sessions.get(req.session_id)
            if session is None:
                stored = await memory.get_messages(req.session_id, limit=50)
                session = {
                    "history": [{"role": m["role"], "content": m["content"]} for m in stored]
                }
                active_sessions[req.session_id] = session
            # Images shown with this turn: the ones attached now, or with no new
            # ones, those of the message just before it ("is image ka HTML banao").
            seen = attached or await _earlier_images(user.user_id, req.session_id)
            # Documents read with this turn: the ones attached now, or those of the
            # message just before it ("ab iska khulasa likho").
            read_now = documents or await _earlier_documents(user.user_id, req.session_id)
            if workspace_id:
                turn_checkpoint = await _turn_checkpoint(
                    channel, user.user_id, workspace_id, req.session_id, request_id
                )
                if turn_checkpoint and workspace_context:
                    # An approval card promises Rewind only from this message's own
                    # checkpoint (agents/base.py _approval_scope).
                    kept = workspace_context.bind_turn_checkpoint(
                        workspace_id, turn_checkpoint["id"]
                    )
                    busy.callback(workspace_context.reset_turn_checkpoint, kept)
            user_message_id = await memory.save_message(
                req.session_id,
                "user",
                req.content,
                agent_id,
                metadata={
                    "request_id": request_id,
                    # "Rewind code to before this message" restores this checkpoint.
                    **({"checkpoint": turn_checkpoint} if turn_checkpoint else {}),
                    **({"images": [image.meta() for image in attached]} if attached else {}),
                    # Only each document's id, name and kind: its text is kept apart.
                    **({"documents": [doc.meta() for doc in documents]} if documents else {}),
                    # Never recalled in the user's other chats (Dhikr.recall_conversations).
                    **({"stateless": True} if req.stateless else {}),
                },
            )
            # Kept only now that a message names them, so Mahw finds every one it keeps.
            if documents:
                await asyncio.to_thread(_keep_documents, user.user_id, documents)
            session["history"].append({"role": "user", "content": req.content})
            ledger.update(user.user_id, request_id, "running")
            lease.update(status="running", phase="context_preparation")
            await channel.emit(
                "status",
                status="running",
                phase="context_preparation",
                elapsed_ms=lease.public()["elapsed_ms"],
            )
            # "/skill-name request" activates one of the user's Agent Skills
            # for this chat instead of being treated as a built-in command.
            task_content = req.content
            skill_command = None
            if agent is not None and req.content.startswith("/"):
                from agent_skills.tools import resolve_slash_skill

                skill_command = resolve_slash_skill(req.content, user.user_id, workspace_id)
            if skill_command:
                from agent_skills.tools import activate
                from workspace.context import bind_chat_session, reset_chat_session

                skill_name, rest = skill_command
                session_token = bind_chat_session(req.session_id)
                try:
                    activate(skill_name)
                finally:
                    reset_chat_session(session_token)
                task_content = rest or f"Use the {skill_name} skill for this chat."
                cmd_result = {"is_command": False}
            else:
                cmd_result = await handle_command(
                    req.content,
                    agent=agent,
                    session_id=req.session_id,
                    sessions=active_sessions,
                    memory=memory,
                    active_agents=_visible_agents(user),
                )
            if cmd_result.get("is_command"):
                result = {"success": True, "result": cmd_result["response"], "usage": {}}
            else:
                await channel.emit("typing", agent=agent.name, agent_id=agent_id)
                from agents.provider_limits import chat_run_seconds, run_clock

                async def phase_cb(phase: str):
                    nonlocal execution_stage, execution_started
                    execution_stage = phase
                    if phase == "agent_execution":
                        execution_started = True
                        lease.provider_attempt_count = None
                    lease.update(phase=phase)
                    await channel.emit(
                        "status",
                        status="running",
                        phase=phase,
                        elapsed_ms=lease.public()["elapsed_ms"],
                    )

                from agents import client_tools, siyaq
                from agents.events import bind_event_sink
                from security.approvals import bind_approvals
                from security.approvals import chat_context as approvals_for_chat
                from security.approvals import client_context as client_approvals
                from tadbir.waqt import bind_timezone

                async def activity_sink(kind: str, payload: dict):
                    # Structured tool/todo/approval frames for this run only.
                    if kind == "tool_start":
                        tool_calls[0] += 1
                    if kind == "steer_applied":
                        # Words the person sent mid-run join the chat where the run read them.
                        await memory.save_message(
                            req.session_id,
                            "user",
                            str(payload.get("text") or ""),
                            metadata={"steer": True, "status": "complete"},
                        )
                    await deliver(kind, **payload)

                # A person reads this chat: they are asked, and what they allowed
                # "always" in it earlier still holds.
                mode = effective_mode
                approval_context = (
                    client_approvals(user.user_id, req.session_id, mode, "agui")
                    if agui is not None
                    else approvals_for_chat(user.user_id, req.session_id, mode)
                )
                if approval_context is not None and (req.plan_approved or req.fix):
                    # What the person pressed, for Tadbir to act on (never their words).
                    approval_context.button = (
                        {"plan_approved": True}
                        if req.plan_approved
                        else {"fix": req.fix.model_dump() if req.fix else {}}
                    )
                elif approval_context is not None and req.ask:
                    approval_context.button = {"ask": True}
                if approval_context is not None and agui is None:
                    approval_context.reader_gone = channel.gone
                run_seconds = chat_run_seconds()
                run_deadline = asyncio.timeout(run_seconds)
                try:
                    # The agent loop's budget warnings read this run's deadline.
                    async with run_deadline, run_clock(run_seconds):
                        from memory import stateless

                        with stateless.bind(req.stateless):
                            context = await chat_context(
                                user, req.session_id, session, agent, req.content, workspace_id
                            )
                        # The person's message this run answers ('Azm's decisions name it).
                        context["message_id"] = user_message_id
                        if resume is not None:
                            context["resume"] = resume
                        await phase_cb("queued")
                        from agents import research, steering
                        from perception import qiraah

                        with (
                            stateless.bind(req.stateless),
                            bind_event_sink(activity_sink),
                            bind_approvals(approval_context),
                            bind_timezone(req.timezone),
                            basar.bind(seen),
                            # The documents go to the model beside the task, never in it:
                            # Fahm, Tadbir's recipes, Qasd's learning, the learner and
                            # "remember" read the person's words alone, so a document
                            # never maps to an action (Qira'ah).
                            qiraah.bind(
                                [
                                    *read_now,
                                    *(
                                        qiraah.context_document(block.kind, block.text)
                                        for block in req.context_blocks
                                    ),
                                ]
                            ),
                            # Messages sent while this run works join it (Steer, "next").
                            steering.bind(user.user_id, req.session_id),
                            # AG-UI: what this run holds becomes its interrupts.
                            agui.collect() if agui is not None else nullcontext(),
                            siyaq.bind_resume(resume),
                            # Deep research, confirmed above: a flag only this turn sets.
                            research.requested(req.research_max_angles)
                            if req.research
                            else nullcontext(),
                            requested_effort(chosen_effort),
                            iqtisad.project_cap(project_settings["run_usd"]),
                            # A client's own tools: only for a person reading this chat now.
                            client_tools.bind(
                                [
                                    client_tools.Declared(
                                        t.name, t.description, t.input_schema, t.read_only
                                    )
                                    for t in req.client_tools
                                ]
                                if agui is None
                                and approval_context is not None
                                and approval_context.interactive
                                else [],
                                req.workspace.name if req.workspace else None,
                            ),
                        ):
                            result = await agent.execute(
                                task_content,
                                context,
                                stream_callback=stream_cb,
                                thinking_callback=thinking_cb,
                                model_override=chosen_model,
                                phase_callback=phase_cb,
                            )
                except TimeoutError:
                    if not run_deadline.expired():
                        raise
                    from agents.base import run_of

                    ran = run_of(agent)  # this request's own run of the agent
                    usage = (
                        build_usage_summary(getattr(ran, "_llm_calls", []) or [])
                        if execution_started
                        else {}
                    )
                    if execution_started and (attempts := chat_provider_attempts(ran)):
                        usage["timings"] = attempts
                    result = {"success": False, "error_code": "chat_run_timeout", "usage": usage}
            observed_count = (
                result.get("usage", {}).get("timings", {}).get("provider_attempt_count")
            )
            if isinstance(observed_count, int) and observed_count >= 0:
                lease.provider_attempt_count = observed_count
            execution_stage = "delivery"
            lease.update(phase="delivery")
            final = result.get("result", "".join(response_parts))
            if isinstance(final, dict):
                final = final.get("response", str(final))
            final = str(final)
            if len(final) > MAX_RESPONSE_CHARACTERS:
                raise StreamDeliveryError("Chat response exceeds the output limit")
            if not result.get("success", True):
                await persist_partial("error", result)
                await channel.emit("error", **chat_failure_payload(result), billing=billing_now())
                return
            # Artifacts first, so the saved message keeps their ids for a reload.
            for reference in result.get("artifacts", []) or []:
                await saved_artifact(reference)
            if execution_started:
                for reference in published_artifacts():
                    await saved_artifact(reference)
            # Save before the terminal event: a disconnected browser can read
            # the final response and exact observed usage without resubmitting.
            # Pictures MIZAN made for the answer (a browser screenshot), by kept id.
            made = [
                {"sha": str(item["sha"]), "media_type": str(item.get("media_type", "image/png"))}
                for item in result.get("images") or []
                if isinstance(item, dict) and item.get("sha")
            ][:4]
            # Loop 5 slice 2: cap alert + last-call usage reach the user in
            # the terminal frame and survive reload in saved metadata.
            # {} when no metered provider ran (admin/keyless): no billing
            # is fabricated. Scope labels live in chat_billing_metadata.
            billing = billing_now()
            await save_assistant(
                final,
                {
                    "message_id": message_id,
                    "request_id": request_id,
                    "status": "complete",
                    "usage": result.get("usage", {}),
                    "billing": billing,
                    **chat_completion_receipt(result),
                    **({"images": made} if made else {}),
                    **({"artifacts": artifact_ids} if artifact_ids else {}),
                },
            )
            session["history"].append({"role": "assistant", "content": final})
            persisted, terminal_status = True, "complete"
            # A project MIZAN made in a chat without one becomes the chat's project, so
            # the next message ("add dark mode") works on it.
            chat_workspace = workspace_id
            made_workspace = result.get("workspace_id")
            if not workspace_id and isinstance(made_workspace, str) and made_workspace:
                await memory.bind_session_workspace(user.user_id, req.session_id, made_workspace)
                chat_workspace = made_workspace
            thinking_stream.complete(message_id)
            completed_trace = thinking_stream.get_trace(message_id)
            # Qwen3 = generation → attach the QG understanding layer
            # (root/pattern/role) to every response. Best-effort: a failure
            # here must never break the chat stream.
            understanding_kw: dict = {}
            if getattr(getattr(agent, "ai_client", None), "provider_name", "") == "qwen3":
                try:
                    from api.qwen3_understanding import analyze_understanding

                    understanding_kw = {"understanding": analyze_understanding(final)}
                except Exception as exc:  # noqa: BLE001
                    logger.warning("qwen3 understanding layer failed: %s", exc)
            await channel.emit(
                "chat_complete",
                **understanding_kw,
                response=final,
                images=made,
                artifacts=artifact_ids,
                usage=result.get("usage", {}),
                # The run's main model: the override or the agent's, else the last call's.
                model=selected_model or result.get("usage", {}).get("model"),
                verification=verification_summary(result.get("usage") or {}, tool_calls[0]),
                billing=billing,
                **chat_completion_receipt(result),
                agent=agent.name if agent else None,
                agent_id=agent_id,
                success=True,
                workspace_id=chat_workspace,
                checkpoint=turn_checkpoint,
                **(
                    {
                        "cognitive": {
                            k: result[k]
                            for k in (
                                "nafs_level",
                                "nafs_name",
                                "ruh_energy",
                                "qalb",
                                "yaqin",
                                "mizan_label",
                                "cognitive_method",
                                "lubb",
                                "lawwama",
                                "metrics_kind",
                                "metric_provenance",
                            )
                            if result.get(k) is not None
                        },
                        "thinking_trace": completed_trace.to_dict() if completed_trace else None,
                    }
                    if req.thinking
                    else {}
                ),
            )
        except asyncio.CancelledError:
            if lease.stop_requested:
                cancellation_reason = "user_stopped"
            if terminal_status != "complete":
                terminal_status = "cancelled"
                try:
                    await persist_partial("cancelled")
                except Exception:
                    logger.warning("Cancelled chat persistence unavailable for %s", message_id)
                logger.info(
                    "Chat interrupted message=%s diagnostics=%s", message_id, interruption_receipt()
                )
            if not channel.closed:
                try:
                    await channel.emit(
                        "error",
                        code="delivery_stopped",
                        message="Chat delivery was interrupted",
                        **interruption_receipt(),
                        completion_status="incomplete",
                        answer_delivered=False,
                        task_verified=False,
                    )
                except StreamDeliveryError:
                    logger.warning("Cancelled chat reader unavailable for message %s", message_id)
            raise
        except Exception:
            logger.exception("Chat stream failed for message %s", message_id)
            if terminal_status != "complete" and not persistence_failed:
                try:
                    await persist_partial("error")
                except Exception:
                    logger.warning("Chat persistence unavailable for %s", message_id)
            if not channel.closed:
                try:
                    if persistence_failed:
                        await channel.emit(
                            "error",
                            **{
                                **chat_failure_payload(result or {}),
                                "code": "history_save_failed",
                                "message": "Chat delivery failed and the reply could not be saved.",
                                "history_saved": False,
                            },
                        )
                    else:
                        await channel.emit(
                            "error",
                            code="stream_failed",
                            message="The chat stream could not complete",
                        )
                except StreamDeliveryError:
                    logger.warning("Chat reader unavailable for message %s", message_id)
        finally:
            lease.update(status=terminal_status)
            try:
                ledger.update(user.user_id, request_id, terminal_status)
                thinking_stream.complete(message_id)
            finally:
                busy.close()
                # Restore the agent's own client; only if ours is still in
                # place (a concurrent turn of the same user may have swapped).
                if (
                    chat_provider_metered is not None
                    and agent is not None
                    and agent.ai_client is chat_provider_metered
                ):
                    agent.ai_client = chat_provider_original
                if workspace_context and workspace_binding is not None:
                    workspace_context.reset_workspace(workspace_binding)
                reset_principal(binding)

    async def event_frames():
        producer = asyncio.create_task(process_stream(), name=f"chat-stream-{message_id}")
        lease.producer = producer
        producer.add_done_callback(release_finished_run)
        try:
            # A reader that fell behind gets no more deltas, but the stream stays
            # open (with heartbeats) for the final event (ChatEventChannel).
            while not producer.done() or not channel.queue.empty():
                try:
                    frame = await asyncio.wait_for(channel.queue.get(), timeout=HEARTBEAT_SECONDS)
                except TimeoutError:
                    if not producer.done():
                        yield ": heartbeat\n\n"
                    continue
                yield frame
        finally:
            # The run is not tied to this connection. A phone switching
            # networks, a locked screen or a restarting proxy ends the stream,
            # not the work: the run finishes and saves its answer, and the app
            # reads it from history (run-state shows it active until then).
            # Only POST /api/chat/{session_id}/stop cancels a run.
            channel.detach()

    return ChatStreamingResponse(
        event_frames(),
        release_stream=transport_finished,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "X-Accel-Buffering": "no",
            "X-Chat-Request-ID": request_id,
            "X-Chat-Message-ID": message_id,
        },
    )


# ── AG-UI: the chat as the Agent-User Interaction protocol (docs/agui.md) ──


@app.post("/api/agui", response_class=StreamingResponse)
async def agui_run(run: AguiRunInput, user: TokenPayload = Depends(require_auth)):
    """One AG-UI 1.0 run with the person's default agent (or ``forwardedProps.agent_id``):
    the web chat's own turn, its stream as AG-UI events. Actions that need the person are
    held and returned as the run's interrupts; the next run answers them in ``resume``."""
    return await _agui(run, user, None)


@app.post("/api/agui/{agent_id}", response_class=StreamingResponse)
async def agui_run_agent(
    agent_id: str, run: AguiRunInput, user: TokenPayload = Depends(require_auth)
):
    """One AG-UI 1.0 run with this agent (one the person may use), as ``POST /api/agui``."""
    return await _agui(run, user, agent_id)


async def _agui(run: AguiRunInput, user: TokenPayload, agent_id: str | None):
    from ag_ui.encoder import EventEncoder

    from api import agui

    try:
        turn = agui.read_input(run)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if turn.message is None and not turn.resume:
        raise HTTPException(422, "Send a user message, or answer the run's interrupts in resume")
    held = agui.Held()
    inner: ChatStreamingResponse | None = None
    named = agent_id or turn.props.get("agent_id")
    if named and named not in active_agents:
        # An AG-UI client names its agent: one that is not running is refused, as
        # before (the web chat answers a stale page's deleted agent instead, D-0087).
        raise HTTPException(503, "No agents available")
    if turn.message is not None:
        try:
            req = StreamChatMessage(
                session_id=turn.thread_id,
                content=turn.message.text,
                agent_id=agent_id or turn.props.get("agent_id"),
                request_id=agui.request_id(user.user_id, turn.thread_id, turn.message.id),
                images=turn.message.images,
                **{key: value for key, value in turn.props.items() if key != "agent_id"},
            )
        except ValidationError as exc:
            errors = exc.errors()
            where = ".".join(str(part) for part in errors[0]["loc"]) if errors else ""
            said = errors[0]["msg"] if errors else "not valid"
            raise HTTPException(422, f"{where or 'input'}: {said}") from exc
        try:
            inner = await _chat_turn(req, user, agui=held)
        except HTTPException as exc:
            answered = isinstance(exc.detail, dict) and exc.detail.get("code") == (
                "request_already_submitted"
            )
            # A resume run carries the message the last run answered: only decide.
            if not (answered and turn.resume):
                raise
    else:
        if not _chat_messages.check(f"user:{user.user_id}"):
            raise HTTPException(
                429,
                "Too many messages; wait a moment",
                headers=_rate_headers(_chat_messages, f"user:{user.user_id}"),
            )
        await authorize_session(turn.thread_id, user)
    encoder = EventEncoder()
    translator = agui.Translator(turn.thread_id, turn.run_id, run.messages)
    body = inner.body_iterator if inner is not None else None

    async def frames():
        try:
            for event in translator.started():
                yield encoder.encode(event)
            for entry in turn.resume:
                choice, reason, seen = agui.decision(entry)
                try:
                    outcome = await _decide_held(
                        user,
                        entry.interrupt_id,
                        choice,
                        seen=seen,
                        via="agui",
                        reason=reason or None,
                    )
                except HTTPException as exc:
                    outcome = {"status": "failed", "error": str(exc.detail)}
                for event in translator.decided(entry.interrupt_id, choice, outcome):
                    yield encoder.encode(event)
            if body is not None:
                async for frame in body:
                    if frame.startswith(":"):
                        yield frame  # heartbeat: an SSE comment every client skips
                        continue
                    for event in translator.frame(frame):
                        yield encoder.encode(event)
            for event in translator.finish(held.items):
                yield encoder.encode(event)
        except Exception:
            logger.exception("AG-UI run failed for thread %s", turn.thread_id)
            for event in translator.failed():
                yield encoder.encode(event)
        finally:
            if body is not None:
                await body.aclose()

    return ChatStreamingResponse(
        frames(),
        release_stream=inner.take_release() if inner is not None else None,
        media_type=encoder.get_content_type(),
        headers={
            "Cache-Control": "no-cache, no-store",
            "X-Accel-Buffering": "no",
            **({"X-Chat-Request-ID": str(req.request_id)} if inner is not None else {}),
        },
    )


# ── MIZAN as an MCP server: ask_mizan for any MCP client (docs/mcp-server.md) ──

_mcp_manager = mcp_server.build(sys.modules[__name__])


class _McpEndpoint:
    """MIZAN as an MCP server (Streamable HTTP, stateless): the ``ask_mizan`` tool runs the
    web chat's own turn for any MCP client signed in with an API key as ``Bearer mzn_…``.

    An exact route, not a mount: ``/api/mcp`` answers without a redirect to ``/api/mcp/``,
    which MCP clients do not follow for a POST. ``credentials_first`` has already refused a
    request with no valid credential; each call checks its own key again. A class, so the
    route passes the ASGI call through instead of wrapping it as a request handler."""

    async def __call__(self, scope, receive, send) -> None:
        await _mcp_manager.handle_request(scope, receive, send)


app.router.routes.append(Route("/api/mcp", _McpEndpoint(), methods=["GET", "POST", "DELETE"]))


# ── OpenAI-compatible API: the chat for any IDE or agent (docs/openai-api.md) ──


@app.get("/api/openai/v1/models")
async def openai_models(user: TokenPayload = Depends(require_auth)):
    """The models an OpenAI client may name: ``mizan`` (your default agent) and
    ``mizan/<agent id>`` for each agent you may use."""
    from api import openai_compat

    return openai_compat.models(
        [agent for agent in active_agents.values() if _agent_visible(user, agent)]
    )


@app.post("/api/openai/v1/chat/completions")
async def openai_chat_completions(
    body: dict[str, Any],
    user: TokenPayload = Depends(require_auth),
    x_mizan_chat_id: str | None = Header(None, alias="X-Mizan-Chat-Id"),
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
):
    """OpenAI Chat Completions over the web chat's own turn: the last user message is
    sent to the chat the conversation maps to (or ``X-Mizan-Chat-Id``); actions that
    need the person are held, never asked, and named at the end of the answer."""
    from api import agui, openai_compat

    def refused(
        status: int, code: str, message: str, headers: dict[str, str] | None = None
    ) -> JSONResponse:
        # OpenAI SDKs retry 5xx and 429 by default; a retried turn would run its tools again.
        return JSONResponse(
            openai_compat.error_body(code, message, status),
            status_code=status,
            headers={**(headers or {}), "x-should-retry": "false"},
        )

    try:
        request = openai_compat.CompletionRequest.model_validate(body)
        turn = openai_compat.read(request, user.user_id, x_mizan_chat_id, idempotency_key)
        req = StreamChatMessage.model_validate(
            {
                "session_id": turn.chat_id,
                "content": turn.text,
                "agent_id": turn.agent_id,
                "request_id": turn.request_id,
            }
        )
    except openai_compat.Refused as exc:
        return refused(exc.status, exc.code, str(exc))
    except ValidationError as exc:
        errors = exc.errors()
        where = ".".join(str(part) for part in errors[0]["loc"]) if errors else "input"
        return refused(400, "invalid_request", f"{where}: {errors[0]['msg'] if errors else ''}")
    named = active_agents.get(turn.agent_id) if turn.agent_id is not None else None
    if turn.agent_id is not None and (named is None or not _agent_visible(user, named)):
        # Another person's private agent is answered as one that does not exist.
        return refused(404, "model_not_found", f"Unknown model {request.model!r}")
    held = agui.Held()
    try:
        inner = await _chat_turn(req, user, agui=held)
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
        code = str(detail.get("code") or f"http_{exc.status_code}")
        return refused(
            exc.status_code, code, str(detail.get("message") or detail), dict(exc.headers or {})
        )
    stream = openai_compat.Stream(turn, request.model)
    body_iterator = inner.body_iterator

    if not request.stream:
        try:
            async for frame in body_iterator:
                if not frame.startswith(":"):
                    stream.deltas(frame)
        finally:
            await inner.close()  # the turn's own close frees the chat for its next message
        if stream.error is not None:
            code, message = stream.error
            return refused(402 if code == "budget_exhausted" else 502, code, message)
        return JSONResponse(stream.completion(held.items))

    async def chunks():
        try:
            yield stream.chunk({"role": "assistant", "content": ""})
            async for frame in body_iterator:
                if frame.startswith(":"):
                    yield frame  # heartbeat: an SSE comment every client skips
                    continue
                for words in stream.deltas(frame):
                    yield stream.chunk({"content": words})
                if stream.error is not None:
                    yield stream.chunk({"content": f"\n\n[{stream.error[1]}]"})
                    break
            note = openai_compat.held_note(held.items)
            if note:
                yield stream.chunk({"content": note})
            yield stream.chunk({}, finish="stop")
            yield "data: [DONE]\n\n"
        except Exception:
            logger.exception("OpenAI-compatible stream failed for chat %s", turn.chat_id)
            yield stream.chunk({"content": "\n\n[The run could not complete]"}, finish="stop")
            yield "data: [DONE]\n\n"
        finally:
            await body_iterator.aclose()

    return ChatStreamingResponse(
        chunks(),
        release_stream=inner.take_release(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-store", "X-Accel-Buffering": "no"},
    )


@app.post("/api/chat")
async def chat(
    req: ChatMessage,
    background_tasks: BackgroundTasks,
    user: TokenPayload | None = Depends(get_current_user),
):
    """Chat with an agent"""
    await authorize_session(req.session_id, user, create=True)
    session = active_sessions.get(req.session_id)

    # Auto-restore session from DB if not in memory (fixes cross-restart amnesia)
    if session is None:
        db_messages = await memory.get_messages(req.session_id, limit=50)
        restored_history = [{"role": msg["role"], "content": msg["content"]} for msg in db_messages]
        session = {"history": restored_history}
        if restored_history:
            logger.info(
                "[SESSION] Restored %d messages for session %s from DB",
                len(restored_history),
                req.session_id[:12],
            )

    active_sessions[req.session_id] = session

    await memory.save_message(req.session_id, "user", req.content)
    session["history"].append({"role": "user", "content": req.content})

    # As in the streamed chat: the agent named, else the chat's, the person's default,
    # MIZAN's own (docs/personal-agents.md).
    template, chat_agent_binding = (
        await _chat_agent(user, req.session_id, req.agent_id)
        if active_agents and user is not None
        else (None, _UNSET)
    )
    if user is not None and chat_agent_binding is not _UNSET:
        await memory.bind_session_agent(user.user_id, req.session_id, chat_agent_binding)
    agent_id = _agent_key(template)
    agent = await chat_agent_for(user, template) if template is not None else None

    # Check for in-chat commands
    cmd_result = await handle_command(
        req.content,
        agent=agent,
        session_id=req.session_id,
        sessions=active_sessions,
        memory=memory,
        active_agents=_visible_agents(user),
    )
    if cmd_result.get("is_command"):
        await manager.broadcast(
            {
                "type": "command_result",
                "session_id": req.session_id,
                "content": cmd_result["response"],
            }
        )
        return {
            "message_id": str(uuid.uuid4()),
            "session_id": req.session_id,
            "status": "command",
            "response": cmd_result["response"],
        }

    if not agent_id or agent_id not in active_agents:
        raise HTTPException(503, "No agents available")

    agent = await chat_agent_for(user, active_agents[agent_id])
    message_id = str(uuid.uuid4())
    run_key = (user.user_id if user else "", req.session_id)
    running = _stream_runs.get(run_key)
    if running is not None and not running.finished:
        raise HTTPException(
            409,
            {
                "code": "chat_stream_active",
                "message": "A chat run is still active for this session.",
                "session_id": req.session_id,
                "active_request": running.public(),
            },
        )
    lease = ChatRunLease(req.session_id, str(uuid.uuid4()), message_id)
    lease.transport_finished = True  # no stream: the run alone decides when it ends
    lease.update(status="running", phase="model")

    async def process_chat():
        # Send typing indicator before starting agent execution
        await manager.broadcast(
            {
                "type": "typing",
                "session_id": req.session_id,
                "message_id": message_id,
                "agent": agent.name,
            }
        )

        response = ""
        rest_trace = thinking_stream.create_trace(message_id)

        async def stream_cb(chunk: str, **kwargs):
            nonlocal response
            chunk_type = kwargs.get("chunk_type", "text")
            if chunk_type == "tool_use":
                await manager.broadcast(
                    {
                        "type": "tool_use",
                        "tool_name": kwargs.get("tool_name", "unknown"),
                        "session_id": req.session_id,
                        "message_id": message_id,
                    }
                )
                return
            if chunk_type == "retract":
                kept = withdrawn(response, kwargs.get("text"))
                if kept is not None:
                    response = kept
                    await manager.broadcast(
                        {
                            "type": "chat_retract",
                            "characters": len(str(kwargs.get("text"))),
                            "session_id": req.session_id,
                            "message_id": message_id,
                        }
                    )
                return
            response += chunk
            await manager.broadcast(
                {
                    "type": "chat_stream",
                    "session_id": req.session_id,
                    "message_id": message_id,
                    "chunk": chunk,
                }
            )

        async def thinking_cb(phase: str, content: str, confidence: float, metadata: dict):
            thinking_stream.add_step(
                rest_trace.request_id,
                ThinkingPhase(phase),
                content,
                confidence,
                metadata,
            )
            await manager.broadcast(
                {
                    "type": "thinking",
                    "phase": phase,
                    "content": content,
                    "confidence": confidence,
                    "message_id": message_id,
                    "session_id": req.session_id,
                    "metadata": metadata,
                }
            )

        from tadbir.waqt import bind_timezone

        try:
            with bind_timezone(req.timezone), await owner_consent(user.user_id):
                result = await agent.execute(
                    req.content,
                    await chat_context(user, req.session_id, session, agent, req.content),
                    stream_callback=stream_cb,
                    thinking_callback=thinking_cb,
                    model_override=req.model_override,
                )
        except asyncio.CancelledError:
            # Stopped (POST /api/chat/{id}/stop): what was written so far is kept.
            thinking_stream.complete(message_id)
            await memory.save_message(
                req.session_id,
                "assistant",
                response,
                agent_id,
                metadata={"status": "stopped", "completion_status": "stopped", "partial": True},
            )
            await manager.broadcast(
                {"type": "chat_stopped", "session_id": req.session_id, "message_id": message_id}
            )
            lease.update(status="cancelled", phase="delivery")
            return
        except Exception:
            logger.exception("Legacy chat execution failed for message %s", message_id)
            thinking_stream.complete(message_id)
            result = {"success": False, "completion_status": "failed", "task_verified": False}

        final_response = result.get("result", response) if result.get("success") else response
        if isinstance(final_response, dict):
            final_response = final_response.get("response", str(final_response))

        failure = chat_failure_payload(result) if not result.get("success") else {}
        await memory.save_message(
            req.session_id,
            "assistant",
            str(final_response),
            agent_id,
            metadata={
                "usage": result.get("usage", {}),
                **chat_completion_receipt(result),
                "status": "complete" if result.get("success") else "error",
                **({"partial": True, **failure} if failure else {}),
            },
        )
        session["history"].append({"role": "assistant", "content": str(final_response)})
        if not result.get("success"):
            thinking_stream.complete(message_id)
            await manager.broadcast(
                {
                    "type": "error",
                    "session_id": req.session_id,
                    "message_id": message_id,
                    **failure,
                }
            )
            return

        # Extract cognitive metadata from QALB-7 pipeline
        cognitive = {
            k: result.get(k)
            for k in (
                "nafs_level",
                "nafs_name",
                "ruh_energy",
                "qalb",
                "yaqin",
                "mizan_label",
                "cognitive_method",
                "lubb",
                "lawwama",
                "metrics_kind",
                "metric_provenance",
            )
            if result.get(k) is not None
        }

        thinking_stream.complete(message_id)
        completed_trace = thinking_stream.get_trace(message_id)
        trace_dict = None
        if completed_trace:
            trace_dict = {
                "request_id": completed_trace.request_id,
                "steps": [
                    {
                        "id": s.id,
                        "phase": s.phase.value,
                        "content": s.content,
                        "confidence": s.confidence,
                        "timestamp": s.timestamp,
                        "metadata": s.metadata,
                    }
                    for s in completed_trace.steps
                ],
                "duration_ms": completed_trace.duration_ms,
                "avg_confidence": completed_trace.avg_confidence,
            }

        await manager.broadcast(
            {
                "type": "chat_complete",
                "session_id": req.session_id,
                "message_id": message_id,
                "response": str(final_response),
                "usage": result.get("usage", {}),
                **chat_completion_receipt(result),
                "agent": agent.name,
                "cognitive": cognitive,
                "thinking_trace": trace_dict,
            }
        )

    async def run_chat() -> None:
        try:
            await process_chat()
        finally:
            if lease.status == "running":
                lease.update(status="complete", phase="delivery")
            if _stream_runs.get(run_key) is lease:
                _stream_runs.pop(run_key, None)

    lease.producer = asyncio.create_task(run_chat())
    _stream_runs[run_key] = lease
    return {
        "message_id": message_id,
        "session_id": req.session_id,
        "request_id": lease.request_id,
        "status": "processing",
    }


@app.get("/api/chat/sessions/list")
async def list_sessions(
    limit: int = Query(20, ge=1, le=200),
    offset: int = Query(0, ge=0),
    q: str | None = Query(
        None,
        max_length=200,
        description="Only chats whose title or first message contains this, in any case.",
    ),
    workspace_id: str | None = Query(
        None, min_length=1, max_length=100, description="Only the chats bound to this project."
    ),
    projects_only: bool = Query(
        False, description="Only the chats bound to a project (the coding home's sessions)."
    ),
    user: TokenPayload = Depends(require_auth),
):
    """The user's chats, newest first; ``limit``/``offset`` page through them
    and ``next_offset`` is where the next page starts (null at the end).
    ``q`` keeps the chats whose title or first message holds it (any case;
    ``%`` and ``_`` are plain characters); a blank ``q`` lists every chat."""
    search = (q or "").strip() or None
    db_sessions = await memory.list_sessions(
        limit=limit + 1,
        owner_id=user.user_id,
        offset=offset,
        q=search,
        workspace_id=workspace_id,
        projects_only=projects_only,
    )
    more = len(db_sessions) > limit
    return {
        "sessions": db_sessions[:limit],
        "limit": limit,
        "offset": offset,
        "next_offset": offset + limit if more else None,
        "q": search,
    }


class ChatPreferenceValue(BaseModel):
    value: str = Field(min_length=1, max_length=2000)


@app.get("/api/chat/capabilities")
async def chat_capabilities(user: TokenPayload = Depends(require_auth)):
    """What a chat of this person's starts with, before it sends anything: the model and
    permission mode their default agent would use, the modes a request may ask for, and the
    names of the tools that agent can call (names only; ``mizan_discover_tools`` loads their
    schemas inside a run). A chat has no project until a request names one."""
    from security.approvals import MODES

    default_id = await _default_agent_id(user.user_id)
    template = (
        (active_agents.get(default_id) if default_id else None)
        or _mizan_own_agent()
        or _fallback_agent(user.user_id)
    )
    agent = await chat_agent_for(user, template) if template is not None else None
    tools: list[str] = []
    if agent is not None:
        binding = bind_principal(user)
        try:
            tools = sorted({str(item["name"]) for item in agent.get_tool_schemas()})[:500]
        finally:
            reset_principal(binding)
    return {
        "model": agent.ai_model if agent is not None else None,
        "default_permission_mode": _permission_mode(agent),
        "permission_modes": list(MODES),
        "tools": tools,
        "workspace_bound": False,
        "version": __version__,
    }


@app.get("/api/chat/preferences")
async def get_chat_preferences(user: TokenPayload = Depends(require_auth)):
    return {"preferences": await memory.get_chat_preferences(user.user_id)}


def _consent_receipt(owner: str, key: str, value: str) -> None:
    """A change to what MIZAN may learn or keep is a Sakk receipt (docs/consent.md)."""
    if key not in CONSENT_KEYS:
        return
    from security import sakk

    sakk.record(owner, "consent", {"purpose": key, "value": value}, f"consent · {key} {value}")


@app.put("/api/chat/preferences/{key}")
async def set_chat_preference(
    key: str, req: ChatPreferenceValue, user: TokenPayload = Depends(require_auth)
):
    try:
        saved = await memory.set_chat_preference(user.user_id, key, req.value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    _consent_receipt(user.user_id, key, saved["value"])
    return saved


@app.delete("/api/chat/preferences/{key}")
async def delete_chat_preference(key: str, user: TokenPayload = Depends(require_auth)):
    try:
        deleted = await memory.delete_chat_preference(user.user_id, key)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if deleted:
        # Back to the default: learning on, training off.
        _consent_receipt(user.user_id, key, "default")
    return {"deleted": deleted}


class ApprovalDecision(BaseModel):
    decision: str = Field(..., pattern=r"^(allow|deny|always)$")
    # With a Deny: why, in the person's words; the agent reads it and changes course.
    reason: str | None = Field(None, max_length=500)


@app.post("/api/chat/approvals/{approval_id}")
async def resolve_chat_approval(
    approval_id: str,
    body: ApprovalDecision,
    user: TokenPayload = Depends(require_auth),
):
    """Answer a pending tool approval of one of the caller's own live chats."""
    import re

    from security.approvals import broker

    if not re.fullmatch(r"[0-9a-f]{32}", approval_id) or not broker.resolve(
        user.user_id, approval_id, body.decision, body.reason or ""
    ):
        raise HTTPException(404, "No pending approval with that id")
    from security import sakk

    sakk.record(
        user.user_id,
        "approval",
        {"approval": approval_id, "decision": body.decision},
        f"approval · {body.decision}",
    )
    return {"approval_id": approval_id, "decision": body.decision}


@app.delete("/api/chat/approvals/{approval_id}")
async def withdraw_chat_approval(approval_id: str, user: TokenPayload = Depends(require_auth)):
    """The app that showed an approval gives it up (its own wait ran out, it closed):
    the run stops waiting and reads it as unanswered, so no approval is left pending."""
    import re

    from security.approvals import broker

    if not re.fullmatch(r"[0-9a-f]{32}", approval_id) or not broker.withdraw(
        user.user_id, approval_id
    ):
        raise HTTPException(404, "No pending approval with that id")
    from security import sakk

    sakk.record(
        user.user_id,
        "approval",
        {"approval": approval_id, "decision": "withdrawn"},
        "approval · withdrawn",
    )
    return {"approval_id": approval_id, "decision": "withdrawn"}


@app.get("/api/chat/approvals")
async def list_chat_approvals(user: TokenPayload = Depends(require_auth)):
    from security.approvals import broker

    return {"pending": broker.pending_for(user.user_id)}


class ClientToolAnswer(BaseModel):
    """What the client's run of a client tool returned (agents/client_tools.py)."""

    output: str = Field("", max_length=262_144)
    is_error: bool = False


@app.post("/api/chat/client-tools/{call_id}")
async def answer_client_tool(
    call_id: str,
    body: ClientToolAnswer,
    user: TokenPayload = Depends(require_auth),
):
    """Answer a client_tool_call one of the caller's own live chats sent: once."""
    import re

    from agents.client_tools import broker as client_calls

    outcome = (
        client_calls.resolve(user.user_id, call_id, body.output, body.is_error)
        if re.fullmatch(r"[0-9a-f]{32}", call_id)
        else "unknown"
    )
    if outcome == "unknown":
        raise HTTPException(404, "No pending client tool call with that id")
    if outcome == "answered":
        raise HTTPException(409, {"code": "already_answered", "message": "Already answered"})
    return {"call_id": call_id, "status": "answered"}


class ElicitationAnswer(BaseModel):
    """A person's answer to a question a connected server asked during a tool call."""

    action: str = Field(..., pattern=r"^(accept|decline|cancel)$")
    content: dict[str, Any] | None = Field(default=None, max_length=100)
    # The chat the answer is given in: given, it must be the chat that asked.
    session_id: str | None = Field(default=None, min_length=1, max_length=100)


@app.post("/api/chat/elicitations/{elicitation_id}")
async def answer_chat_elicitation(
    elicitation_id: str,
    body: ElicitationAnswer,
    user: TokenPayload = Depends(require_auth),
):
    """Answer a connector's pending question in one of the caller's own live chats."""
    import re

    from connectors.elicitation import broker as elicitations

    if not re.fullmatch(r"[0-9a-f]{32}", elicitation_id) or not elicitations.resolve(
        user.user_id,
        elicitation_id,
        body.action,
        body.content if body.action == "accept" else None,
        session_id=body.session_id,
    ):
        raise HTTPException(404, "No pending question with that id")
    from security import sakk

    sakk.record(
        user.user_id,
        "elicitation",
        {"elicitation": elicitation_id, "action": body.action},
        f"elicitation · {body.action}",
    )
    return {"id": elicitation_id, "action": body.action}


class HeldDecision(BaseModel):
    decision: str = Field(..., pattern=r"^(allow|deny)$")
    # The SHA-256 (or its first 12+ characters) of the parameters you were
    # shown; given, the decision applies only to exactly those parameters.
    params_sha256: str | None = Field(None, pattern=r"^[0-9a-f]{12,64}$")
    reason: str | None = Field(None, max_length=500)


@app.get("/api/chat/held")
async def list_held_actions(user: TokenPayload = Depends(require_auth)):
    """Actions your watchers and other unattended runs held for your approval, the
    ones that expired undecided, and how many wait and since when."""
    from security.approvals import held_store

    store = held_store()
    return {
        "held": store.pending(user.user_id),
        "expired": store.expired(user.user_id),
        "backlog": store.backlog(user.user_id),
    }


async def _remind_held() -> None:
    """Once per action, at half its time: tell its owner something waits for them."""
    from security.approvals import HELD_TTL, held_store

    hours = int(HELD_TTL.total_seconds() // 7200)
    store = held_store()
    for owner, ids in (await asyncio.to_thread(store.due_reminders)).items():
        count = len(ids)
        await _bab_notify(
            owner,
            f"{count} action{'s' if count != 1 else ''} MIZAN held for you "
            f"{'are' if count != 1 else 'is'} still waiting (Held actions). Undecided, "
            f"{'they expire' if count != 1 else 'it expires'} in about {hours} hours.",
            {},
        )
        # Marked only once sent: a failed notice is tried again next minute.
        store.reminded(ids)


class RunVerdict(BaseModel):
    verdict: Literal["sound", "flawed"]
    note: str = Field("", max_length=500)


_RUN_ID = r"[0-9a-f]{32}"


@app.get("/api/runs")
async def list_runs(
    session: str | None = Query(None, max_length=100),
    verdict: Literal["sound", "flawed"] | None = None,
    limit: int = Query(50, ge=1, le=200),
    user: TokenPayload = Depends(require_auth),
):
    """Katib: your recent runs, each with its steps kept to replay and judge."""
    from security import katib

    found = await asyncio.to_thread(
        katib.runs, user.user_id, session=session, verdict=verdict, limit=limit
    )
    # The record keeps the agent's id; the list shows its name (None: no longer here, #120).
    agents = _visible_agents(user)
    for row in found:
        agent = agents.get(row.get("agent"))
        row["agent_name"] = str(getattr(agent, "name", "") or "") or None
    return {"runs": found}


class RunCohort(BaseModel):
    """Failures of one kind, counted (``security/asnaf.py``)."""

    id: str
    kind: str
    tool: str
    error_class: str
    message: str
    family: str
    count: int
    runs: int
    examples: list[str]
    first_seen: float | None
    last_seen: float | None


class RunCohorts(BaseModel):
    source: Literal["runs", "imtihan"]
    days: int | None = None
    runs: int | None = None
    changed: int | None = None
    imtihan_run: str | None = None
    rows: int | None = None
    cohorts: list[RunCohort]


# Declared before /api/runs/{run_id}, which would read "cohorts" as a run id.
@app.get("/api/runs/cohorts", response_model=RunCohorts)
async def run_cohorts(
    days: int = Query(7, ge=1, le=90), user: TokenPayload = Depends(require_auth)
):
    """Your failed runs of the last ``days`` days grouped by what went wrong, the largest
    group first, with up to five example runs each. Deterministic, no model."""
    from security import asnaf

    return await asyncio.to_thread(asnaf.of_person, user.user_id, days)


class CohortProposal(BaseModel):
    cause: str
    change: str
    where: str
    runs: list[str]


class AnalysedCohort(RunCohort):
    status: Literal["proposed", "unreadable", "unavailable"]
    proposals: list[CohortProposal]


class CohortAnalysis(BaseModel):
    days: int = Field(7, ge=1, le=90)
    imtihan_run: str | None = Field(None, pattern=r"^[0-9a-f]{32}$")


class CohortAnalysisResult(BaseModel):
    source: Literal["runs", "imtihan"]
    cohorts: list[AnalysedCohort]
    analysed: int
    proposed: int


@app.post("/api/runs/cohorts/analyze", response_model=CohortAnalysisResult)
async def analyse_run_cohorts(body: CohortAnalysis, user: TokenPayload = Depends(require_auth)):
    """Administrators: the top failure cohorts (of your own runs, or of an AGI-test run)
    read by one model call each, answered as proposals. A report only: nothing is
    applied or written, and the audit log keeps one event with counts, no text."""
    from security import asnaf
    from tadbir import tashkhis

    _require_admin(user)
    key = f"user:{user.user_id}"
    if not _chat_messages.check(key):
        raise HTTPException(
            429, "Too many messages; wait a moment", headers=_rate_headers(_chat_messages, key)
        )
    if body.imtihan_run:
        from imtihan import runner

        run = await runner.get(body.imtihan_run)
        if run is None:
            raise HTTPException(404, "Run not found")
        found = await asyncio.to_thread(asnaf.of_imtihan, run, evidence=True)
    else:
        found = await asyncio.to_thread(asnaf.of_person, user.user_id, body.days, evidence=True)
    agent = _tadbir_coordinator()
    if agent is None:
        raise HTTPException(503, "No agents available")
    report = await tashkhis.analyse(agent, found["cohorts"])
    wali.audit.log(
        "failure_cohorts_analysed",
        {
            "user_id": user.user_id,
            "source": found["source"],
            "imtihan_run": body.imtihan_run,
            "analysed": report["analysed"],
            "proposed": report["proposed"],
            "statuses": [cohort["status"] for cohort in report["cohorts"]],
        },
    )
    return {"source": found["source"], **report}


def _run_id(run_id: str) -> str:
    import re

    if not re.fullmatch(_RUN_ID, run_id):
        raise HTTPException(404, "No run with that id")
    return run_id


@app.get("/api/runs/{run_id}")
async def replay_run(run_id: str, user: TokenPayload = Depends(require_auth)):
    """One of your runs step by step, and whether its chain of steps still holds."""
    from security import katib

    _run_id(run_id)
    found = await asyncio.to_thread(katib.replay, user.user_id, run_id)
    if found is None:
        raise HTTPException(404, "No run of yours with that id")
    return found


@app.post("/api/runs/{run_id}/verdict")
async def judge_run(run_id: str, body: RunVerdict, user: TokenPayload = Depends(require_auth)):
    """Mark one of your runs sound or flawed; a flawed one teaches MIZAN (Islah)."""
    from security import katib

    _run_id(run_id)
    judged = await asyncio.to_thread(
        katib.judge, user.user_id, run_id, body.verdict, body.note, user.user_id
    )
    if judged is None:
        raise HTTPException(404, "No run of yours with that id")
    return judged


class RunRerun(BaseModel):
    history: bool = Field(True, description="Give the rerun the chat as it stood before the run")
    timezone: str | None = Field(None, max_length=64, pattern=r"^[A-Za-z0-9_+\-/]+$")


class RecordedCall(BaseModel):
    tool: str
    params_sha256: str
    ok: bool


class RerunCall(RecordedCall):
    served: bool  # answered from the record; False: refused, the tool never ran


class RerunUsage(BaseModel):
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    model_calls: int = 0
    family: str | None = None


class RecordedSide(BaseModel):
    status: str
    answer: str
    tools: list[RecordedCall]


class RerunSide(BaseModel):
    status: Literal["complete", "failed", "timed_out", "raised"]
    answer: str
    error: str = ""
    tools: list[RerunCall]
    usage: RerunUsage


class RunRerunResult(BaseModel):
    run: str
    request: str
    before: RecordedSide
    after: RerunSide
    diverged_at: int | None
    served: int
    unrecorded: int


@app.post("/api/runs/{run_id}/rerun", response_model=RunRerunResult)
async def rerun_run(run_id: str, body: RunRerun, user: TokenPayload = Depends(require_auth)):
    """Send one of your runs again through the harness as it is now, with no side
    effects: each tool call is answered from the run's record (each result once), a call
    the record does not hold never runs, and nothing is saved, learned or received.
    Model calls are real and charged to you. Open as debug mode is (MIZAN_DEBUG_MODE),
    within your chat message limit, and bounded by the chat's run clock."""
    from agents import iada
    from agents.provider_limits import chat_run_seconds
    from security import katib
    from security.approvals import ApprovalContext, bind_approvals
    from tadbir.waqt import bind_timezone

    _debug_access(user)
    _run_id(run_id)
    # The limit first: a person past it costs no read and no chain check of a record.
    key = f"user:{user.user_id}"
    if not _chat_messages.check(key):
        raise HTTPException(
            429, "Too many messages; wait a moment", headers=_rate_headers(_chat_messages, key)
        )
    try:
        record = await asyncio.to_thread(katib.rerunnable, user.user_id, run_id)
    except katib.Refused as refused:
        raise HTTPException(409, {"code": refused.code, "message": refused.message}) from None
    if record is None:
        raise HTTPException(404, "No run of yours with that id")
    # The agent that ran it, while it exists and is still this person's to use; else
    # their default agent.
    template = active_agents.get(record["agent"])
    if template is None or not _agent_visible(user, template):
        template = await _default_agent_for(user.user_id)
    if template is None:
        raise HTTPException(503, "No agents available")
    agent = await chat_agent_for(user, template)
    context: dict = {
        "history": [],
        "user_preferences": await memory.get_chat_preferences(user.user_id),
    }
    session = record["session"]
    if body.history and session and await memory.authorize_session(session, user.user_id):
        stored = await memory.get_messages(session, limit=None)
        context["history"] = iada.history(stored, record["started"], record.get("request") or "")
    # The chat's project, while it is still theirs (never unbound here: a rerun changes
    # nothing), so Tadbir chooses as it would for that chat.
    workspace_context: Any = None
    workspace_id = await memory.session_workspace(user.user_id, session) if session else None
    if workspace_id:
        try:
            from workspace import context as selected_workspace_context

            selected_workspace_context.authorize_owned_workspace(workspace_id, user.user_id)
            workspace_context = selected_workspace_context
            context["workspace_id"] = workspace_id
        except (ImportError, HTTPException):
            workspace_context = None
    binding = workspace_context.bind_workspace(workspace_id) if workspace_context else None
    approvals = ApprovalContext(user.user_id, f"rerun-{uuid.uuid4().hex}", "auto")
    try:
        with bind_approvals(approvals), bind_timezone(body.timezone):
            return await iada.rerun(agent, record, context, chat_run_seconds())
    finally:
        if workspace_context and binding is not None:
            workspace_context.reset_workspace(binding)


@app.get("/api/standup")
async def my_standup(user: TokenPayload = Depends(require_auth)):
    """Standup: your agents' runs live (needs you, blocked, waiting, working, stalled,
    done; sub-agents under their callers) and your runs of the last 12 hours."""
    from agents import standup
    from security import katib

    live = standup.view(user.user_id)
    shown = {run["record"] for run in live if run.get("record")}
    since = time.time() - 12 * 3600
    recent = [
        run
        for run in await asyncio.to_thread(katib.runs, user.user_id, limit=100)
        if float(run.get("started") or 0) >= since and run["id"] not in shown
    ]
    return {
        "now": time.time(),
        "live": live,
        "counts": standup.counts(live),
        "recent": recent,
        "external": standup.external(user.user_id),
    }


class ExternalSession(BaseModel):
    id: str = Field(..., pattern=r"^[0-9a-f]{8,64}$")
    source: Literal["claude-code", "codex"]
    project: str = Field("", max_length=120)
    title: str = Field("", max_length=200)
    status: Literal["needs_you", "blocked", "waiting", "working", "stalled", "idle"]
    tool: str = Field("", max_length=80)
    about: str = Field("", max_length=120)
    tool_seconds: float = Field(0.0, ge=0, le=1e7)
    quiet_seconds: float = Field(0.0, ge=0, le=1e8)
    subagents: int = Field(0, ge=0, le=10_000)
    subagents_live: int = Field(0, ge=0, le=10_000)


class ExternalReport(BaseModel):
    machine: str = Field(..., min_length=1, max_length=60, pattern=r"^[A-Za-z0-9 ._-]+$")
    sessions: list[ExternalSession] = Field(default_factory=list, max_length=100)


@app.post("/api/standup/external")
async def report_external_sessions(
    body: ExternalReport, user: TokenPayload = Depends(require_auth)
):
    """Your computer's Claude Code and Codex sessions, sent by scripts/standup_reporter.py:
    statuses, tool names and timings (no prompts, answers or files), shown on your
    Standup for two minutes after the last report."""
    from agents import standup

    standup.report_external(
        user.user_id, body.machine, [session.model_dump() for session in body.sessions]
    )
    return {"machine": body.machine, "sessions": len(body.sessions)}


@app.get("/api/admin/standup")
async def everyone_standup(user: TokenPayload = Depends(require_auth)):
    """Everyone's live runs: status, agent and tool names only, never their words
    (administrators)."""
    from agents import standup

    _require_admin(user)
    names = {str(person["id"]): str(person.get("username") or "") for person in auth.list_users()}
    live = [{**run, "owner_name": names.get(run["owner"], "")} for run in standup.view(None)]
    return {"now": time.time(), "live": live, "counts": standup.counts(live)}


async def _reviewable_owners() -> list[str]:
    """People who let an administrator review a sample of their runs (review: on)."""
    owners = []
    for person in auth.list_users():
        if not person.get("enabled", True):
            continue
        preferences = await memory.get_chat_preferences(str(person["id"]))
        if any(p["key"] == "review" and str(p["value"]).lower() == "on" for p in preferences):
            owners.append(str(person["id"]))
    return owners


async def _reviewable(owner: str) -> None:
    if owner not in await _reviewable_owners():
        raise HTTPException(404, "That person has not chosen to let their runs be reviewed")


@app.get("/api/admin/reviews")
async def review_queue(user: TokenPayload = Depends(require_auth)):
    """Runs sampled for review (MIZAN_REVIEW_RATE) of people who chose review: on, not
    judged yet, and the verdicts per agent across them (administrators)."""
    from security import katib

    _require_admin(user)
    owners = await _reviewable_owners()
    runs = [run for owner in owners for run in await asyncio.to_thread(katib.sampled, owner)]
    runs.sort(key=lambda run: run["started"], reverse=True)
    return {"runs": runs[:200], "scorecard": await asyncio.to_thread(katib.scorecard, owners)}


@app.get("/api/admin/reviews/{owner}/{run_id}")
async def review_run(owner: str, run_id: str, user: TokenPayload = Depends(require_auth)):
    from security import katib

    _require_admin(user)
    _run_id(run_id)
    await _reviewable(owner)
    found = await asyncio.to_thread(katib.replay, owner, run_id)
    if found is None:
        raise HTTPException(404, "No such run")
    return found


@app.post("/api/admin/reviews/{owner}/{run_id}/verdict")
async def review_verdict(
    owner: str, run_id: str, body: RunVerdict, user: TokenPayload = Depends(require_auth)
):
    from security import katib

    _require_admin(user)
    _run_id(run_id)
    await _reviewable(owner)
    judged = await asyncio.to_thread(
        katib.judge, owner, run_id, body.verdict, body.note, user.user_id
    )
    if judged is None:
        raise HTTPException(404, "No such run")
    return judged


class EscalationRequest(BaseModel):
    kind: Literal["held", "run", "chat"]
    ref: str = Field(..., min_length=1, max_length=200)
    note: str = Field("", max_length=1000)


class EscalationAnswer(BaseModel):
    answer: str = Field(..., min_length=1, max_length=2000)
    # A held action only: deny it for its person (an administrator never allows one).
    deny: bool = False


async def _escalated_chat(owner: str, kind: str, ref: str) -> str:
    """The chat a case is about, once its subject is the person's own; 404 otherwise."""
    from security import katib
    from security.approvals import held_store

    if kind == "held":
        item = await asyncio.to_thread(held_store().get, owner, ref)
        if item is None:
            raise HTTPException(404, "No action MIZAN held for you with that id")
        return str(item.get("session_id") or "")
    if kind == "run":
        _run_id(ref)
        found = await asyncio.to_thread(katib.replay, owner, ref)
        if found is None:
            raise HTTPException(404, "No run of yours with that id")
        return str(found.get("session") or "")
    if await memory.session_owner(ref) != owner:
        raise HTTPException(404, "No chat of yours with that id")
    return ref


async def _notify_admins(text: str) -> None:
    from tadbir import sijill

    sijill.note("escalation", {"detail": text}, owner=sijill.ADMINS)
    for person in auth.list_users():
        if person.get("enabled", True) and "admin" in (person.get("roles") or []):
            await _bab_notify(str(person["id"]), text, {})


@app.post("/api/escalations")
async def open_escalation(body: EscalationRequest, user: TokenPayload = Depends(require_auth)):
    """Ask an administrator about one held action, run or chat of yours, with a note.
    Opening it lets administrators see that one case: the held action's parameters, the
    run's steps or the chat's latest messages (secrets covered)."""
    from security import escalation

    chat = await _escalated_chat(user.user_id, body.kind, body.ref)
    try:
        case = await asyncio.to_thread(
            escalation.open_case, user.user_id, body.kind, body.ref, body.note, chat
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    await _notify_admins(
        f"A person asked an administrator about a {body.kind} (Settings → Oversight)."
    )
    return case


@app.get("/api/escalations")
async def my_escalations(user: TokenPayload = Depends(require_auth)):
    """The cases you handed to an administrator, and their answers."""
    from security import escalation

    return {"cases": await asyncio.to_thread(escalation.mine, user.user_id)}


def _case_id(case_id: str) -> str:
    import re

    if not re.fullmatch(_RUN_ID, case_id):
        raise HTTPException(404, "No case with that id")
    return case_id


@app.post("/api/escalations/{case_id}/close")
async def close_escalation(case_id: str, user: TokenPayload = Depends(require_auth)):
    from security import escalation

    if not await asyncio.to_thread(escalation.close, _case_id(case_id), user.user_id):
        raise HTTPException(404, "No open case of yours with that id")
    return {"id": case_id, "status": "closed"}


@app.get("/api/admin/escalations")
async def escalation_queue(user: TokenPayload = Depends(require_auth)):
    """Cases people handed up, oldest first (administrators)."""
    from security import escalation

    _require_admin(user)
    names = {str(person["id"]): str(person.get("username") or "") for person in auth.list_users()}
    cases = await asyncio.to_thread(escalation.waiting)
    return {"cases": [{**case, "owner_name": names.get(str(case["owner"]), "")} for case in cases]}


@app.get("/api/admin/escalations/{case_id}")
async def escalation_case(case_id: str, user: TokenPayload = Depends(require_auth)):
    """One case with what its person let administrators see (administrators)."""
    from security import escalation, katib, satr
    from security.approvals import held_store

    _require_admin(user)
    case = await asyncio.to_thread(escalation.get, _case_id(case_id))
    # The person's consent covers the case while it waits for an answer, no longer.
    if case is None or case["status"] != "open":
        raise HTTPException(404, "No open case with that id")
    owner, ref = str(case["owner"]), str(case["ref"])
    context: dict[str, Any] = {}
    if case["kind"] == "held":
        item = await asyncio.to_thread(held_store().get, owner, ref)
        if item is not None:
            shown = ("tool", "reason", "status", "created", "expires", "needs", "params")
            context["held"] = satr.cover({key: item.get(key) for key in shown})
    elif case["kind"] == "run":
        context["run"] = await asyncio.to_thread(katib.replay, owner, ref)
    else:
        messages = await memory.get_messages(ref, limit=30)
        context["messages"] = [
            {
                "role": message.get("role"),
                # Covered whole, then cut: a secret across the cut is still found.
                "content": satr.cover_text(str(message.get("content") or ""))[:2000],
                "created_at": message.get("created_at"),
            }
            for message in messages
        ]
        context["runs"] = await asyncio.to_thread(katib.runs, owner, session=ref, limit=20)
    return {**case, "context": context}


async def _deny_escalated(case: dict, admin: TokenPayload, words: str) -> bool:
    """Deny the held action a person asked about, for them; True once denied."""
    from security import sakk
    from security.approvals import held_store

    store = held_store()
    owner, held_id = str(case["owner"]), str(case["ref"])
    reason = f"An administrator: {words}"[:500]
    item = await asyncio.to_thread(
        store.claim, owner, held_id, "deny", via="escalation", reason=reason
    )
    if item is None:
        return False
    await asyncio.to_thread(store.finish, held_id, {"declined": True, "reason": reason})
    sakk.record(
        owner,
        "held_decision",
        {
            "held": held_id,
            "tool": item["tool"],
            "decision": "deny",
            "params": item["params_sha256"],
            "via": "escalation",
            "role": "administrator",
            "by": admin.user_id,
        },
        f"{item['tool']} · denied by an administrator you asked",
        keyed=("params",),
    )
    return True


@app.post("/api/admin/escalations/{case_id}/answer")
async def answer_escalation(
    case_id: str, body: EscalationAnswer, user: TokenPayload = Depends(require_auth)
):
    """Answer a case once, with advice; for a held action, also deny it (never allow)."""
    from security import escalation
    from security.approvals import held_store
    from tadbir import sijill

    _require_admin(user)
    case = await asyncio.to_thread(escalation.get, _case_id(case_id))
    if case is None or case["status"] != "open":
        raise HTTPException(404, "No open case with that id")
    if body.deny:
        if case["kind"] != "held":
            raise HTTPException(422, "Only a held action can be denied")
        held = await asyncio.to_thread(held_store().get, str(case["owner"]), str(case["ref"]))
        if held is None or held.get("status") != "pending":
            raise HTTPException(409, "That action is no longer waiting; answer without denying")
    # The case is claimed first (once), so a deny never happens without its answer.
    done = await asyncio.to_thread(
        escalation.answer, case_id, user.user_id, body.answer, "deny" if body.deny else ""
    )
    if done is None:
        raise HTTPException(409, "This case was answered or closed meanwhile")
    denied = body.deny and await _deny_escalated(case, user, body.answer)
    if body.deny and not denied:
        # Decided or expired between the check and the claim: the answer stands, no deny.
        await asyncio.to_thread(escalation.clear_action, case_id)
        done = {**done, "action": None, "note": "The action was no longer waiting: not denied"}
    owner = str(case["owner"])
    text = (
        "An administrator answered your question"
        + (" and denied the held action" if denied else "")
        + " (Settings → Oversight)."
    )
    sijill.note("escalation", {"detail": text}, owner=owner)
    await _bab_notify(owner, text, {})
    return done


class PauseRequest(BaseModel):
    scope: Literal["all", "user", "agent", "user_agent", "unattended"]
    # A person's user id (scope user) or an agent's id (scope agent).
    target: str = Field("", max_length=200)
    reason: str = Field(..., min_length=1, max_length=300)


@app.get("/api/admin/pause")
async def list_pauses(user: TokenPayload = Depends(require_auth)):
    """Waqf: every pause in force (administrators)."""
    from security import waqf

    _require_admin(user)
    return {"pauses": waqf.pauses()}


@app.post("/api/admin/pause")
async def add_pause(body: PauseRequest, user: TokenPayload = Depends(require_auth)):
    """Waqf: pause everything, one person's runs, one agent or every unattended run.
    Runs stop before their next step; only a person resumes them."""
    from security import waqf

    _require_admin(user)
    try:
        return waqf.pause(body.scope, body.target, body.reason, user.user_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.post("/api/admin/pause/repair")
async def repair_pauses(user: TokenPayload = Depends(require_auth)):
    """Replace an unreadable pause list with one pause of everything (audited); resume
    it once checked. Refused while the list reads fine."""
    from security import waqf

    _require_admin(user)
    if waqf.readable():
        raise HTTPException(409, "The pause list reads fine; nothing to repair")
    return waqf.repair(user.user_id)


@app.delete("/api/admin/pause/{pause_id}")
async def lift_pause(pause_id: str, user: TokenPayload = Depends(require_auth)):
    from security import waqf

    _require_admin(user)
    resumed = waqf.resume(pause_id, user.user_id)
    if resumed is None:
        raise HTTPException(404, "No pause with that id")
    return {"resumed": resumed}


class OwnPauseRequest(BaseModel):
    reason: str = Field("Paused by me", max_length=300)


@app.get("/api/me/pause")
async def my_pauses(user: TokenPayload = Depends(require_auth)):
    """The pauses that stop your runs now: your own, or an administrator's."""
    from security import waqf

    mine = []
    for item in waqf.pauses():
        scope, target = item.get("scope"), item.get("target")
        if (
            scope in {"all", "unattended"}
            or (scope in {"user", "own_unattended"} and target == user.user_id)
            or (scope == "user_agent" and str(target).startswith(f"{user.user_id}|"))
        ):
            mine.append({k: item.get(k) for k in ("id", "scope", "reason", "at", "auto")})
    return {"pauses": mine}


@app.post("/api/me/pause")
async def pause_my_unattended(body: OwnPauseRequest, user: TokenPayload = Depends(require_auth)):
    """Pause your own watchers, schedules and other unattended runs until you resume."""
    from security import waqf

    return waqf.pause("own_unattended", user.user_id, body.reason, user.user_id)


@app.delete("/api/me/pause/{pause_id}")
async def resume_my_unattended(pause_id: str, user: TokenPayload = Depends(require_auth)):
    from security import waqf

    resumed = waqf.resume(pause_id, user.user_id, owner_only=user.user_id)
    if resumed is None:
        raise HTTPException(404, "No pause of yours with that id")
    return {"resumed": resumed}


@app.get("/api/admin/held/checks")
async def held_checks(user: TokenPayload = Depends(require_auth)):
    """Dual control: other people's held actions that need an administrator's decision
    (``MIZAN_DUAL_CONTROL_TOOLS``), with their exact parameters."""
    from security.approvals import held_store

    _require_admin(user)
    return {"held": held_store().checks(user.user_id)}


@app.post("/api/admin/held/{held_id}")
async def decide_held_check(
    held_id: str, body: HeldDecision, user: TokenPayload = Depends(require_auth)
):
    """Dual control: an administrator's decision on someone else's held action. It runs
    once, as its owner, only when the owner has allowed it too."""
    _require_admin(user)
    outcome = await _decide_held(
        user, held_id, body.decision, seen=body.params_sha256, checker=True, reason=body.reason
    )
    if outcome is None:
        raise HTTPException(404, "No action is waiting for a second decision with that id")
    return outcome


@app.post("/api/chat/held/{held_id}")
async def decide_held_action(
    held_id: str, body: HeldDecision, user: TokenPayload = Depends(require_auth)
):
    """Allow or deny one held action. Allowed, it runs exactly once, as it was
    held, through your own agent and its gates; the result is posted to the chat."""
    outcome = await _decide_held(
        user, held_id, body.decision, seen=body.params_sha256, reason=body.reason
    )
    if outcome is None:
        raise HTTPException(404, "No action is waiting for you with that id and those parameters")
    return outcome


async def _decide_held(
    user: TokenPayload,
    held_id: str,
    decision: str,
    *,
    seen: str | None = None,
    via: str = "web",
    checker: bool = False,
    reason: str | None = None,
) -> dict | None:
    """Claim one held action for its owner and, if allowed, run it once.
    None when nothing is waiting for this owner under that id (or, with
    ``seen``, not with the parameters the owner was shown).

    ``checker``: ``user`` is an administrator deciding someone else's dual-control
    action; it runs, as its owner, only once the owner allowed it too."""
    import re

    from security.approvals import ApprovalContext, bind_approvals, held_store, params_digest

    store = held_store()
    item = (
        store.claim(
            user.user_id,
            held_id,
            decision,
            via=via,
            seen=seen,
            checker=user.user_id if checker else None,
            reason=reason or "",
        )
        if re.fullmatch(r"[0-9a-f]{32}", held_id)
        else None
    )
    if item is None:
        return None
    owner_id = str(item["owner_id"])
    from security import sakk

    sakk.record(
        owner_id,
        "held_decision",
        {
            "held": held_id,
            "tool": item["tool"],
            "decision": decision,
            # The receipt names exactly what was decided on (the parameters' fingerprint,
            # under the owner's key: a plain one could test a guess of them), and by whom.
            "params": item["params_sha256"],
            "via": via,
            "role": "checker" if checker else "owner",
            **({"by": user.user_id} if checker else {}),
        },
        f"{item['tool']} · {'allowed' if decision == 'allow' else 'denied'} by "
        f"{'an administrator' if checker else 'you'}",
        keyed=("params",),
    )
    if item["status"] == "waiting":
        # Dual control: one of the two allowed it; it runs after the other does.
        return {
            "held_id": held_id,
            "status": "waiting",
            "waiting_for": "an administrator" if not checker else "its owner",
        }
    session = item["session_id"]
    if session.startswith("unattended:"):
        session = muraqabah_session(owner_id)
    if decision == "deny":
        store.finish(held_id, {"declined": True, **({"reason": reason} if reason else {})})
        if not checker:
            # Islah: the person refused what the answer of that chat needed (an
            # administrator's refusal is not the person correcting MIZAN).
            from tadbir import khatimah

            khatimah.signal(user.user_id, "denied", chat=session)
        return {"held_id": held_id, "status": "denied"}
    if checker:
        owner = _owner_token(owner_id)
        if owner is None:
            store.finish(held_id, {"error": "The owner's account is not available"})
            raise HTTPException(409, "The action's owner is not available")
        user = owner  # it runs as the person it belongs to, never as the checker
    template = _tadbir_coordinator()
    if template is None:
        store.finish(held_id, {"error": "No agent available"})
        raise HTTPException(503, "No agent available")
    agent = await chat_agent_for(user, template)
    binding = bind_principal(user)
    try:
        # The owner's decision approves this one exact call; nothing else.
        context = ApprovalContext(
            user.user_id,
            session,
            "ask",
            granted=(item["tool"], params_digest(item["params"])),
        )
        with bind_approvals(context):
            result = await agent._execute_tool_safe(item["tool"], item["params"])
    except Exception as exc:  # noqa: BLE001 - reported to the owner, never re-run
        result = {"error": f"{type(exc).__name__}: {exc}"[:500]}
    finally:
        reset_principal(binding)
    outcome = result if isinstance(result, dict) else {"result": str(result)[:20000]}
    store.finish(held_id, outcome)
    shown = json.dumps(outcome, ensure_ascii=False, default=str)[:3000]
    await memory.authorize_session(session, user.user_id, create=True)
    await memory.save_message(
        session,
        "assistant",
        f"**You allowed: {item['tool']}**\n\n```json\n{shown}\n```",
        metadata={"held_result": held_id, "status": "complete"},
    )
    return {"held_id": held_id, "status": "done", "tool": item["tool"], "result": outcome}


@app.get("/api/chat/{session_id}/always")
async def list_chat_always(session_id: str, user: TokenPayload = Depends(require_auth)):
    """What the user allowed "always" in this chat; each can be revoked."""
    from security.approvals import chat_always_store

    await authorize_session(session_id, user)
    return {
        "session_id": session_id,
        "always": chat_always_store().list(user.user_id, session_id),
    }


@app.delete("/api/chat/{session_id}/always/{key:path}")
async def revoke_chat_always(session_id: str, key: str, user: TokenPayload = Depends(require_auth)):
    """Ask again before this tool (or tool action, or kind of command) in this chat,
    from now on. A command's key may hold a slash."""
    from security.approvals import chat_always_store

    await authorize_session(session_id, user)
    if not chat_always_store().remove(user.user_id, session_id, key):
        raise HTTPException(404, "Nothing was allowed always under that name in this chat")
    return {"session_id": session_id, "revoked": key}


# --- Per-chat connector switches (connectors/switches.py) ---


class ChatConnectorRow(BaseModel):
    id: str
    name: str
    transport: str
    status: str
    enabled: bool
    usable: bool
    tools: int
    on: bool


class ChatConnectorsView(BaseModel):
    session_id: str
    readable: bool
    total: int
    limit: int
    offset: int
    connectors: list[ChatConnectorRow]


class ChatConnectorsBody(BaseModel):
    off: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("off")
    @classmethod
    def _ids(cls, value: list[str]) -> list[str]:
        if any(not item or len(item) > 64 for item in value):
            raise ValueError("Each connector id is 1 to 64 characters")
        return value


@app.get("/api/chat/{session_id}/connectors", response_model=ChatConnectorsView)
async def list_chat_connectors(
    session_id: str,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: TokenPayload = Depends(require_auth),
):
    """The person's connectors and whether each is on in this chat (all on until
    switched off; ``readable`` false = the saved choices could not be read, so every
    connector is off here until they choose again)."""
    from connectors import switches

    await authorize_session(session_id, user)
    return switches.listing(user.user_id, session_id, limit=limit, offset=offset)


@app.put("/api/chat/{session_id}/connectors", response_model=ChatConnectorsView)
async def set_chat_connectors(
    session_id: str, body: ChatConnectorsBody, user: TokenPayload = Depends(require_auth)
):
    """Save the complete set of connectors switched off in this chat (idempotent).
    Every id must be one of the person's own connectors, else 422 ``unknown_connector``."""
    from connectors import switches

    await authorize_session(session_id, user)
    try:
        switches.replace(user.user_id, session_id, body.off)
    except switches.UnknownConnector as exc:
        raise HTTPException(422, {"code": exc.code, "message": str(exc)}) from exc
    return switches.listing(user.user_id, session_id)


@app.get("/api/chat/{session_id}")
async def get_chat_history(
    session_id: str,
    limit: int = 50,
    before: str | None = None,
    user: TokenPayload = Depends(require_auth),
):
    """Newest ``limit`` messages; pass ``before=<message id>`` to page further back.
    ``workspace_id`` is the project the chat is bound to and ``agent_id`` the agent that
    answers it (null when none, or when that agent is gone or no longer yours)."""
    await authorize_session(session_id, user)
    limit = max(1, min(limit, 500))
    page = await memory.get_messages(session_id, limit=limit + 1, before_id=before)
    has_more = len(page) > limit
    messages = page[1:] if has_more else page
    bound_agent = active_agents.get(await memory.session_agent(user.user_id, session_id) or "")
    return {
        "session_id": session_id,
        "messages": messages,
        "has_more": has_more,
        "workspace_id": await memory.session_workspace(user.user_id, session_id),
        "agent_id": bound_agent.id
        if bound_agent is not None and _agent_visible(user, bound_agent)
        else None,
    }


@app.get("/api/chat/memory/summary")
async def get_conversation_memory_summary(user: TokenPayload = Depends(require_auth)):
    return {
        **await memory.conversation_counts(user.user_id),
        "recall_enabled": True,
        "recall_limit": 5,
        "automatic_weight_training": False,
        "preferences": await memory.get_chat_preferences(user.user_id),
    }


# === PLANNER (Tafakkur — تفكر) ===


class PlanRequest(BaseModel):
    goal: str = Field(..., description="The complex goal to decompose")
    agent_id: str | None = None


@app.post("/api/plan")
async def create_plan(
    req: PlanRequest,
    background_tasks: BackgroundTasks,
    user: TokenPayload | None = Depends(get_current_user),
):
    """Decompose a complex goal into sub-tasks using TafakkurPlanner"""
    agent_id = req.agent_id or (list(active_agents.keys())[0] if active_agents else None)
    if not agent_id or agent_id not in active_agents:
        raise HTTPException(503, "No agents available")

    agent = active_agents[agent_id]
    plan = await planner.decompose(req.goal, agent)

    return {"plan": plan.to_dict()}


@app.post("/api/plan/{plan_id}/execute")
async def execute_plan(
    plan_id: str,
    background_tasks: BackgroundTasks,
    user: TokenPayload | None = Depends(get_current_user),
):
    """Execute a previously created plan"""
    plan = planner.get_plan(plan_id)
    if not plan:
        raise HTTPException(404, f"Plan {plan_id} not found")

    async def run_plan():
        result = await planner.execute_plan(plan, active_agents)
        await manager.broadcast(
            {
                "type": "plan_complete",
                "plan_id": plan_id,
                "result": result,
            }
        )

    background_tasks.add_task(run_plan)
    return {"status": "executing", "plan_id": plan_id}


@app.get("/api/plan/{plan_id}")
async def get_plan(plan_id: str):
    """Get status of a plan"""
    plan = planner.get_plan(plan_id)
    if not plan:
        raise HTTPException(404, f"Plan {plan_id} not found")
    return {"plan": plan.to_dict()}


# === MEMORY ===


async def _own_agent(user: TokenPayload):
    """The agent whose memory and learning belong to this user, if agents are running."""
    template = _tadbir_coordinator()
    return None if template is None else await chat_agent_for(user, template)


async def _own_memory(user: TokenPayload) -> DhikrMemorySystem:
    """This user's notes: admins share the main store, everyone else has their own."""
    agent = await _own_agent(user)
    if agent is not None:
        return cast(DhikrMemorySystem, agent.memory)
    return memory if user.has_role("admin") else _private_memory(user)


def _expiry(value: str) -> str:
    if not value:
        return ""
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(422, "expires must be an ISO date or time") from None
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).isoformat()


@app.post("/api/memory/query")
async def query_memory(req: MemoryQuery, user: TokenPayload = Depends(require_auth)):
    own = await _own_memory(user)
    memories = await own.recall(req.query, req.memory_type, req.agent_id, req.limit)
    return {
        "query": req.query,
        "results": [
            {
                "id": m.id,
                "content": str(m.content)[:500],
                "type": m.memory_type,
                "importance": m.importance,
                "agent_id": m.agent_id,
                "tags": m.tags,
                "recency": m.recency.isoformat(),
                "access_count": m.access_count,
            }
            for m in memories
        ],
    }


@app.post("/api/memory/store")
async def store_memory(req: MemoryStore, user: TokenPayload = Depends(require_auth)):
    """Save a note to this user's own memory, which their agents recall."""
    own = await _own_memory(user)
    mem_id = await own.remember(
        req.content,
        req.memory_type,
        req.importance,
        tags=req.tags,
        source="manual",
        expires=_expiry(req.expires),
    )
    return {"id": mem_id, "stored": True}


@app.post("/api/memory/consolidate")
async def consolidate_memory(user: TokenPayload = Depends(require_auth)):
    result = await (await _own_memory(user)).consolidate()
    return result


@app.get("/api/memory/list")
async def list_memories(
    memory_type: str | None = None, limit: int = 30, user: TokenPayload = Depends(require_auth)
):
    """List this user's recent memories without search filtering."""
    memory = await _own_memory(user)
    conn = memory._get_conn()
    c = conn.cursor()
    sql = "SELECT * FROM memories WHERE 1=1"
    params: list = []
    if memory_type:
        sql += " AND memory_type = ?"
        params.append(memory_type)
    sql += " ORDER BY recency DESC LIMIT ?"
    params.append(limit)
    c.execute(sql, params)
    rows = c.fetchall()
    memory._release_conn(conn)

    results = []
    for row in rows:
        try:
            content = json.loads(row[1]) if row[1] else None
        except Exception:
            content = row[1]
        results.append(
            {
                "id": row[0],
                "content": str(content)[:500] if content else "",
                "type": row[2],
                "importance": row[3] or 0,
                "recency": row[4] or "",
                "access_count": row[5] or 0,
                "agent_id": row[6],
                "tags": json.loads(row[7]) if row[7] else [],
            }
        )
    return {"results": results, "total": len(results)}


@app.get("/api/memory/tadhkir")
async def memory_tadhkir(user: TokenPayload = Depends(require_auth)):
    """The FSRS parameters memory strength is computed with (Tadhkir): FSRS's
    defaults, or parameters fitted on this memory's own review log while MIZAN
    rests, with the held-out test that earned them and the latest night's test
    (``mode``: ``shadow`` reports a passing fit without using it). ``episodes``
    pools every person's episodes (no words): whether their strength says which
    episode is needed (docs/episodic-memory.md, "Before recall")."""
    from memory import episodic, tadhkir

    own = await _own_memory(user)
    conn = own._get_conn()
    try:
        found = tadhkir.report(conn)
    finally:
        own._release_conn(conn)
    try:
        found["episodes"] = await asyncio.to_thread(episodic.strength_report)
    except Exception as exc:  # noqa: BLE001 - the report never hides Tadhkir's
        found["episodes"] = {"status": f"failed: {type(exc).__name__}"}
    return found


# === IQTISAD (اقتصاد): hard spending limits on model calls ===


class SpendingLimits(BaseModel):
    """USD limits; null removes that limit (the server or admin limit applies)."""

    daily_usd: float | None = Field(None, ge=0, le=100_000)
    monthly_usd: float | None = Field(None, ge=0, le=1_000_000)


def _iqtisad_ledger():
    from api import iqtisad

    store = iqtisad.ledger()
    if store is None:
        raise HTTPException(503, "The spending ledger is unavailable")
    return iqtisad, store


@app.get("/api/iqtisad")
async def spending_summary(user: TokenPayload = Depends(require_auth)):
    """What your model calls cost today and this month, against your limits."""
    iqtisad, _ = _iqtisad_ledger()
    return await asyncio.to_thread(iqtisad.summary, user.user_id, admin=user.has_role("admin"))


@app.put("/api/iqtisad/limits")
async def set_own_spending_limits(body: SpendingLimits, user: TokenPayload = Depends(require_auth)):
    """Set your own limits. They can only make your budget smaller: the server's
    or an administrator's limit still applies when it is lower."""
    iqtisad, store = _iqtisad_ledger()
    await asyncio.to_thread(
        store.set_limits, user.user_id, "self", body.daily_usd, body.monthly_usd
    )
    return await asyncio.to_thread(iqtisad.summary, user.user_id, admin=user.has_role("admin"))


@app.get("/api/iqtisad/all")
async def spending_by_user(user: TokenPayload = Depends(require_auth)):
    """This month's model spend for every user (administrators)."""
    _require_admin(user)
    iqtisad, store = _iqtisad_ledger()
    _, month, _ = iqtisad.periods(user.user_id)
    people = {record["id"]: record for record in auth.list_users()}
    rows = await asyncio.to_thread(store.owners, month)
    for row in rows:
        person = people.get(row["owner_id"])
        row["username"] = person["username"] if person else "system"
        row["limits_usd"] = (
            iqtisad.effective_limits(row["owner_id"], admin="admin" in person["roles"])
            if person
            else {"day": None, "month": None}
        )
    return {"month": month, "users": rows}


@app.put("/api/iqtisad/limits/{owner_id}")
async def set_user_spending_limits(
    owner_id: str, body: SpendingLimits, user: TokenPayload = Depends(require_auth)
):
    """Set one user's limits (administrators). Null for both returns that user
    to the server's default limits."""
    _require_admin(user)
    if owner_id not in {record["id"] for record in auth.list_users()}:
        raise HTTPException(404, "No such user")
    _, store = _iqtisad_ledger()
    await asyncio.to_thread(store.set_limits, owner_id, "admin", body.daily_usd, body.monthly_usd)
    return {"owner_id": owner_id, "daily_usd": body.daily_usd, "monthly_usd": body.monthly_usd}


# === DAFTAR (دفتر): everything MIZAN keeps about you, with provenance ===


@app.get("/api/daftar")
async def daftar_ledger(
    query: str = Query("", max_length=200),
    kind: str = Query("", pattern=r"^(|note|preference|summary|learned|decision|handoff|episode)$"),
    user: TokenPayload = Depends(require_auth),
):
    from memory import daftar

    agent = await _own_agent(user)
    return await daftar.ledger(
        notes_store=await _own_memory(user),
        memory=memory,
        adaptive=getattr(agent, "adaptive", None),
        owner_id=user.user_id,
        query=query,
        kind=kind,
    )


@app.post("/api/daftar")
async def daftar_add(req: MemoryStore, user: TokenPayload = Depends(require_auth)):
    """Save a note to remember; it goes to this user's own memory, which their agents recall."""
    own = await _own_memory(user)
    note = await own.remember(
        req.content,
        req.memory_type,
        req.importance,
        tags=req.tags,
        source="manual",
        expires=_expiry(req.expires),
    )
    return {"id": f"note:{note}"}


@app.patch("/api/daftar/{entry_id}")
async def daftar_edit(entry_id: str, req: DaftarEdit, user: TokenPayload = Depends(require_auth)):
    from memory import daftar

    kind, _, key = entry_id.partition(":")
    if kind == "preference":
        if req.content is None:
            raise HTTPException(422, "A preference needs its new value")
        try:
            saved = await memory.set_chat_preference(user.user_id, key, req.content)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        _consent_receipt(user.user_id, key, saved["value"])
        return saved
    if kind != "note":
        raise HTTPException(422, "Only notes and preferences can be edited")
    expires = None if req.expires is None else _expiry(req.expires)
    notes_store = await _own_memory(user)
    if not daftar.edit_note(notes_store, key, content=req.content, tags=req.tags, expires=expires):
        raise HTTPException(404, "No such note")
    return {"edited": entry_id}


@app.delete("/api/daftar/{entry_id}")
async def daftar_delete(entry_id: str, user: TokenPayload = Depends(require_auth)):
    """Forget one entry of your own memory. Another person's entry is a 404,
    never a silent no-op; the receipt (tombstone) carries no content."""
    from memory import daftar, episodic, mahw

    kind, _, key = entry_id.partition(":")
    if kind == "note":
        notes_store = await _own_memory(user)
        if not any(entry["id"] == entry_id for entry in daftar.notes(notes_store, {})):
            raise HTTPException(404, "No such note")
        receipt = await mahw.erase_notes(
            private=notes_store, owner=user.user_id, note_ids=[key], chat_db=memory.db_path
        )
        return {"forgotten": {"note": receipt["removed"].get("notes", 0)}, "receipt": receipt}
    if kind == "preference":
        chosen = {item["key"] for item in await memory.get_chat_preferences(user.user_id)}
        if key not in chosen:
            raise HTTPException(404, "No such preference")
        await memory.delete_chat_preference(user.user_id, key)
        if key in CONSENT_KEYS:
            _consent_receipt(user.user_id, key, "default")
        receipt = await asyncio.to_thread(
            mahw.tombstone, user.user_id, "preference", {"preferences": 1}
        )
        return {"forgotten": {"preference": 1}, "receipt": receipt}
    if kind == "episode":
        try:
            episode_id = int(key)
        except ValueError:
            raise HTTPException(404, "No such episode") from None
        if not await asyncio.to_thread(episodic.delete, user.user_id, episode_id):
            raise HTTPException(404, "No such episode")
        receipt = await asyncio.to_thread(mahw.tombstone, user.user_id, "episode", {"episodes": 1})
        return {"forgotten": {"episode": 1}, "receipt": receipt}
    raise HTTPException(422, "Only notes, preferences and episodes can be deleted here")


@app.post("/api/daftar/forget")
async def daftar_forget(req: DaftarForget, user: TokenPayload = Depends(require_auth)):
    """Forget chosen entries, or everything about a topic (first a preview, then confirm)."""
    from memory import daftar

    notes_store = await _own_memory(user)
    ids = list(req.ids)
    if req.topic.strip():
        found = await daftar.ledger(
            notes_store=notes_store,
            memory=memory,
            adaptive=None,
            owner_id=user.user_id,
            query=req.topic,
        )
        matches = [e for e in found["entries"] if e["kind"] in ("note", "preference")]
        if not req.confirm:
            return {"preview": matches}
        ids += [entry["id"] for entry in matches]
    if not ids:
        return {"forgotten": {"note": 0, "preference": 0}}
    from memory import azm, mahw

    planning = [entry for entry in ids if entry.startswith(("decision:", "handoff:"))]
    ids = [entry for entry in ids if entry not in planning]
    episode_ids = [entry for entry in ids if entry.startswith("episode:")]
    ids = [entry for entry in ids if entry not in episode_ids]
    notes = [entry.partition(":")[2] for entry in ids if entry.startswith("note:")]
    others = [entry for entry in ids if not entry.startswith("note:")]
    chosen = {item["key"] for item in await memory.get_chat_preferences(user.user_id)}
    forgotten = await daftar.forget(
        notes_store=notes_store, memory=memory, owner_id=user.user_id, ids=others
    )
    if planning:
        forgotten.update(await asyncio.to_thread(azm.forget_entries, user.user_id, planning))
    if episode_ids:
        from memory import episodic

        removed = 0
        for entry in episode_ids:
            try:
                removed += await asyncio.to_thread(
                    episodic.delete, user.user_id, int(entry.partition(":")[2])
                )
            except ValueError:
                continue
        forgotten["episode"] = int(removed)
    for key in CONSENT_KEYS:
        if key in chosen and f"preference:{key}" in others:
            _consent_receipt(user.user_id, key, "default")
    receipt = None
    if notes:
        # Notes live on in vectors and pathways too: Mahw removes them there.
        receipt = await mahw.erase_notes(
            private=notes_store, owner=user.user_id, note_ids=notes, chat_db=memory.db_path
        )
        forgotten["note"] = receipt["removed"].get("notes", 0)
    return {"forgotten": forgotten, **({"receipt": receipt} if receipt else {})}


@app.get("/api/daftar/receipts")
async def daftar_receipts(user: TokenPayload = Depends(require_auth)):
    """Receipts of what you asked MIZAN to forget, newest first."""
    from memory import mahw

    return {"receipts": await asyncio.to_thread(mahw.receipts, user.user_id)}


@app.get("/api/daftar/export")
async def daftar_export(
    format: str = Query("json", pattern=r"^(json|md)$"),
    user: TokenPayload = Depends(require_auth),
):
    from memory import daftar

    agent = await _own_agent(user)
    found = await daftar.ledger(
        notes_store=await _own_memory(user),
        memory=memory,
        adaptive=getattr(agent, "adaptive", None),
        owner_id=user.user_id,
    )
    if format == "md":
        return PlainTextResponse(
            daftar.to_markdown(found["entries"], user.username),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="mizan-daftar.md"'},
        )
    return JSONResponse(
        daftar.to_json(found["entries"]),
        headers={"Content-Disposition": 'attachment; filename="mizan-daftar.json"'},
    )


@app.post("/api/daftar/import")
async def daftar_import(data: dict, user: TokenPayload = Depends(require_auth)):
    from memory import daftar

    try:
        return {
            "imported": await daftar.import_entries(
                notes_store=await _own_memory(user), memory=memory, owner_id=user.user_id, data=data
            )
        }
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


# === 'AZM (عزم): the person's decisions and where the work stands ===


class DecisionCreate(BaseModel):
    """A decision, in the person's own words; scoped to a chat, a project or an agent."""

    decision: str = Field(..., min_length=1, max_length=500)
    why: str = Field("", max_length=500)
    session_id: str | None = Field(None, min_length=1, max_length=100)
    workspace_id: str | None = Field(None, min_length=1, max_length=100)
    agent_id: str | None = Field(None, min_length=1, max_length=100)
    # The message of the chat it was decided in.
    message_id: str | None = Field(None, min_length=1, max_length=100)


async def _azm_scope(
    user: TokenPayload,
    session_id: str | None,
    workspace_id: str | None,
    agent_id: str | None,
) -> None:
    """Every id a caller names must be theirs (404 otherwise, never a hint)."""
    if session_id:
        await authorize_session(session_id, user)
    if workspace_id:
        from workspace.store import WorkspaceStore

        await asyncio.to_thread(WorkspaceStore(user.user_id).project, workspace_id)
    if agent_id:
        _visible_agent(user, agent_id)


@app.get("/api/azm/decisions")
async def list_decisions(
    session_id: str | None = Query(None, max_length=100),
    workspace_id: str | None = Query(None, max_length=100),
    agent_id: str | None = Query(None, max_length=100),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user: TokenPayload = Depends(require_auth),
):
    """Your decisions, oldest first, narrowed to one of your chats, projects or agents."""
    from memory import azm

    if session_id:
        await authorize_session(session_id, user)
    found = await asyncio.to_thread(
        azm.decisions,
        user.user_id,
        chat_id=session_id,
        workspace_id=workspace_id,
        agent_id=agent_id,
        limit=limit,
        offset=offset,
    )
    return {"decisions": found, "limit": limit, "offset": offset}


@app.post("/api/azm/decisions")
async def add_decision(req: DecisionCreate, user: TokenPayload = Depends(require_auth)):
    """Record a decision of yours. It is never edited: a changed decision is a new one."""
    from memory import azm

    await _azm_scope(user, req.session_id, req.workspace_id, req.agent_id)
    if req.message_id:
        if not req.session_id:
            raise HTTPException(422, "A message is named together with its chat")
        messages = await memory.get_messages(req.session_id, limit=1000)
        if not any(str(item.get("id")) == req.message_id for item in messages):
            raise HTTPException(404, "No such message in that chat")
    try:
        decision = await asyncio.to_thread(
            azm.record,
            user.user_id,
            req.decision,
            req.why,
            chat_id=req.session_id or "",
            workspace_id=req.workspace_id or "",
            agent_id=req.agent_id or "",
            message_id=req.message_id or "",
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except azm.Unavailable as exc:
        raise HTTPException(503, "Decisions cannot be kept right now") from exc
    return {"decision": decision}


@app.delete("/api/azm/decisions/{decision_id}")
async def delete_decision(decision_id: int, user: TokenPayload = Depends(require_auth)):
    """Forget one of your decisions."""
    from memory import azm

    if not await asyncio.to_thread(azm.forget_decision, user.user_id, decision_id):
        raise HTTPException(404, "No such decision")
    return {"deleted": decision_id}


@app.get("/api/azm/handoff")
async def read_handoff(
    session_id: str | None = Query(None, max_length=100),
    workspace_id: str | None = Query(None, max_length=100),
    agent_id: str | None = Query(None, max_length=100),
    user: TokenPayload = Depends(require_auth),
):
    """The hand-off snapshot of one of your chats, projects or agents."""
    from memory import azm

    named = [
        (kind, value)
        for kind, value in (("chat", session_id), ("project", workspace_id), ("agent", agent_id))
        if value
    ]
    if len(named) != 1:
        raise HTTPException(422, "Name one chat, project or agent")
    await _azm_scope(user, session_id, workspace_id, agent_id)
    kind, value = named[0]
    found = await asyncio.to_thread(azm.handoff, user.user_id, f"{kind}:{value}")
    if found is None:
        raise HTTPException(404, "No hand-off yet")
    return {"handoff": found}


# === MURAQABAH (مراقبة): watchers that judge when to interrupt ===


def _muraqabah_store():
    from automation import muraqabah

    return muraqabah.default_store()


def _owner_token(owner_id: str) -> TokenPayload | None:
    """Who a channel message, watcher or held decision acts for. ``None`` while the
    account is being deleted: like the person's own credentials, nothing may act for
    it then (D-0217)."""
    record = auth.get_user(owner_id)
    if record is None or auth.being_deleted(owner_id):
        return None
    return TokenPayload(
        user_id=record.id,
        username=record.username,
        roles=list(record.roles),
        exp=time.time() + 600,
        iat=time.time(),
        jti="muraqabah",
    )


def _unattended_principal(owner_id: str | None) -> TokenPayload | None:
    """Who an unattended run acts for: its owner, and no one else. ``None`` when it
    has no owner or the owner's account is gone or switched off; such a run is
    refused, never handed to an administrator."""
    if not owner_id:
        return None
    record = auth.get_user(owner_id)
    if record is None or not record.enabled:
        return None
    return _owner_token(owner_id)


async def _run_unattended(
    agent,
    task: str,
    owner_id: str | None,
    origin: str,
    *,
    workspace_id: str | None = None,
    fresh_copy: bool = False,
    job_id: str | None = None,
    session_id: str | None = None,
) -> dict:
    """A run no one is watching (a schedule, a trigger, the queue): it acts as its
    owner, through that owner's own agent and gates, and every action that needs
    a person is held for them instead of run. With ``workspace_id`` it works on that
    project of the owner's (or a fresh copy of it), bound as a chat turn binds one;
    a project that is gone, not theirs or busy raises ``jobs.ProjectUnavailable``.
    With ``session_id`` (a scheduled job's own chat) it runs in that chat, and what it
    holds names it."""
    from security import approvals
    from workspace import jobs

    user = _unattended_principal(owner_id)
    if user is None:
        logger.warning("An unattended %s run has no owner to act for: not run", origin)
        return {"error": "No owner to act for"}
    own = await chat_agent_for(user, agent)
    binding = bind_principal(user)
    chat = {"session_id": session_id} if session_id else None

    async def run() -> dict:
        return cast(dict, await (own.execute(task, chat) if chat else own.execute(task)))

    try:
        with (
            approvals.unattended(user.user_id, session_id or f"unattended:{origin}", origin),
            await owner_consent(user.user_id),
        ):
            if not workspace_id:
                return await run()
            async with jobs.bound(
                user.user_id, workspace_id, fresh_copy, origin, job_id=job_id
            ) as project:
                result = await run()
            return {**result, "project": project}
    finally:
        reset_principal(binding)


AGENT_GONE_NOTE = (
    "The agent this was set to use is no longer one you may use, so MIZAN's own agent "
    "did it. Choose another agent to change that."
)


async def _chosen_agent(owner_id: str | None, agent_id: str | None) -> tuple[Any, str | None]:
    """The agent a run made for someone who is not there uses (a schedule, a watcher, a
    messaging app), and a note when it is not the one chosen. The agent it names, while
    its owner may still use it (shared or their own); MIZAN's own agent, with a note,
    once that agent is gone or no longer theirs; their default agent when it names none.
    A run with no owner gets the named agent back, and is refused where it runs."""
    if not agent_id:
        return (await _default_agent_for(owner_id or "")), None
    chosen = active_agents.get(agent_id)
    principal = _unattended_principal(owner_id)
    if chosen is not None and (principal is None or _agent_visible(principal, chosen)):
        return chosen, None
    return _tadbir_coordinator(), AGENT_GONE_NOTE


async def _automation_run(
    task: str, agent_id: str | None, owner_id: str | None, origin: str, **project
):
    """A webhook trigger's run (and any job's), as its owner (on its project)."""
    template, _note = await _chosen_agent(owner_id, agent_id)
    if template is None:
        return {"error": "No agent available"}
    return await _run_unattended(template, task, owner_id, origin, **project)


def job_session(owner_id: str, job_id: str) -> str:
    """The chat a scheduled job's runs are kept in: one per job, its owner's."""
    return "schedule-" + hashlib.sha256(f"{owner_id}:{job_id}".encode()).hexdigest()[:16]


async def _keep_job_chat(chat: str, owner_id: str) -> None:
    """A job's chat keeps its last runs only (each the task and its answer), as its run
    history does: older messages go, with their checks, so it never grows without end.
    An older run whose held action still waits keeps its card (and its task) until the
    action is decided; when the waiting list cannot be read, nothing is trimmed."""
    from automation.qadr import RUNS_KEPT
    from security.approvals import held_store

    try:
        waiting = {
            str(item.get("id"))
            for item in held_store().pending(owner_id)
            if item.get("session_id") == chat
        }
        await memory.keep_latest_messages(chat, 2 * RUNS_KEPT, waiting=waiting)
    except Exception as exc:  # noqa: BLE001 - the run itself is done and recorded
        logger.warning("A scheduled job's chat was not trimmed: %s", exc)


async def _scheduled_run(
    task: str,
    agent_id: str | None,
    owner_id: str | None,
    *,
    workspace_id: str | None = None,
    fresh_copy: bool = False,
    job_id: str | None = None,
):
    """A scheduled job's run, as its owner, with the agent it names (checked again
    now). Run by Qadr, it is kept in the job's own chat (the task as the person's
    message, the answer as MIZAN's) and returns what the run history records."""
    from automation.qadr import failure, running_job
    from security.approvals import collecting_held

    template, note = await _chosen_agent(owner_id, agent_id)
    if template is None:
        return {"error": "No agent available"}
    job = running_job()
    chat = (
        job_session(owner_id, job) if owner_id and job and _unattended_principal(owner_id) else None
    )
    if chat and owner_id:
        await memory.authorize_session(chat, owner_id, create=True)
        await memory.save_message(chat, "user", task, metadata={"schedule": job})
    try:
        with collecting_held() as found:
            result = await _run_unattended(
                template, task, owner_id, "schedule", session_id=chat,
                workspace_id=workspace_id, fresh_copy=fresh_copy, job_id=job_id,
            )  # fmt: skip
            held = list(found)
    except Exception as exc:
        if chat and owner_id:
            # Plain words and the error's code; the exception's own text is in the log
            # (Qadr logs it with the job's id).
            code, said = failure(exc)
            await memory.save_message(
                chat, "assistant", said,
                metadata={"schedule": job, "status": "error", "error_code": code},
            )  # fmt: skip
            await _keep_job_chat(chat, owner_id)
        raise
    if chat and owner_id:
        failed = bool(result.get("error"))
        text = str(result.get("result") or result.get("response") or result.get("error") or "")
        if held:
            waiting = ", ".join(sorted({str(item.get("tool")) for item in held}))
            text = (f"{text}\n\n" if text else "") + f"_Waiting for your approval: {waiting}._"
        if note:
            text = (f"{text}\n\n" if text else "") + f"_{note}_"
        await memory.save_message(
            chat, "assistant", text or "—",
            metadata={"schedule": job, "status": "error" if failed else "complete",
                      **({"held": held} if held else {}), "usage": result.get("usage") or {}},
        )  # fmt: skip
        await _keep_job_chat(chat, owner_id)
    return {
        **result,
        "chat_id": chat,
        "agent_name": getattr(template, "name", None),
        "agent_note": note,
        **({"held": held} if held else {}),
    }


async def _triggered_run(task: str, agent_id: str | None, owner_id: str | None):
    return await _automation_run(task, agent_id, owner_id, "trigger")


def _job_pacing(owner_id: str) -> int | None:
    """The fewest minutes between two runs of ``owner_id``'s job, checked again at each
    run so a minimum raised after a job was saved holds for it too; administrators'
    jobs are not held to it (as when they are saved)."""
    from automation.qadr import min_interval_minutes

    user = auth.get_user(owner_id) if owner_id else None
    if user is not None and "admin" in user.roles:
        return None
    return int(min_interval_minutes())


def _start_automation():
    """Give Qadr its executors and its saved jobs and triggers. An unwritable data
    directory leaves them in memory (the store warns); startup never fails on it."""
    from automation import store as automation_store

    store = automation_store.default_store()
    scheduler.set_executor(_scheduled_run)
    scheduler.set_pacing(_job_pacing)
    trigger_manager.set_executor(_triggered_run)
    try:
        scheduler.load(store)
        trigger_manager.load(store)
    except Exception as exc:  # noqa: BLE001 - a bad row must not stop the server
        logger.warning("Saved automations could not be loaded: %s", exc)
    return store


async def _muraqabah_pass(now: datetime) -> dict[str, int]:
    """One pass of every person's watchers (the loop runs it each minute). A watcher whose
    owner's account is gone or switched off is not run, as a scheduled job is not: it
    stays due until its owner may sign in again."""
    from automation import muraqabah

    counts = await muraqabah.tick(
        _muraqabah_store(),
        now,
        run_task=_watcher_task,
        deliver=_watcher_deliver,
        read_page=_watcher_page,
        owner_active=lambda owner: _unattended_principal(owner) is not None,
    )
    return cast(dict[str, int], counts)


async def _watcher_task(owner_id: str, task: str) -> str:
    """Run a watcher's task as its owner, through their own agent and its gates;
    actions that need a person are held for the owner (no one is watching). An owner
    whose account is gone or switched off gets nothing run."""
    from automation import muraqabah
    from security import approvals

    user = _unattended_principal(owner_id)
    if user is None:
        return ""
    # The watcher's own agent while the owner may use it (else MIZAN's own, with a
    # note in its run history); their default agent when it names none.
    template, note = await _chosen_agent(owner_id, muraqabah.current_watcher_agent())
    if note:
        muraqabah.note_run(note)
    if template is None:
        return ""

    agent = await chat_agent_for(user, template)
    binding = bind_principal(user)
    session = muraqabah_session(owner_id)
    try:
        with (
            muraqabah.running_watcher(),
            approvals.unattended(owner_id, session, "watcher"),
            await owner_consent(owner_id),
        ):
            result = await agent.execute(task, {"session_id": session})
    finally:
        reset_principal(binding)
    from tadbir import niyyah

    # Niyyah: a watcher whose runs drift from its goal says so in its notice.
    drifted = niyyah.summary_line((result.get("usage") or {}).get("niyyah"))
    text = str(result.get("result") or "")
    return f"{text}\n\n{drifted}" if text and drifted else text


async def _watcher_page(owner_id: str, url: str) -> str | None:
    """A watched page's text, read through the web tool and Amanah, as the owner (none
    for an owner whose account is gone or switched off)."""
    user = _unattended_principal(owner_id)
    template = _tadbir_coordinator()
    if user is None or template is None:
        return None
    agent = await chat_agent_for(user, template)
    binding = bind_principal(user)
    try:
        from tadbir import amanah

        page = await agent._execute_tool_safe("web_browse", {"url": url})
    finally:
        reset_principal(binding)
    if not isinstance(page, dict) or page.get("error"):
        return None
    cleaned, _found = amanah.guard_value(page, "web_browse")
    return str(cleaned.get("content") or "")[:20000]


def muraqabah_session(owner_id: str) -> str:
    from automation import muraqabah

    return str(muraqabah.session_id(owner_id))


async def _watcher_deliver(owner_id: str, text: str, metadata: dict) -> None:
    session = muraqabah_session(owner_id)
    await memory.authorize_session(session, owner_id, create=True)
    await memory.save_message(
        session,
        "assistant",
        text,
        metadata={"muraqabah": True, "status": "complete", **metadata},
    )
    await _bab_notify(owner_id, text, metadata)


def _watcher_retract(owner_id: str, watcher_id: str, notice_ids: list[str]) -> None:
    """Take an erased watcher's posted notices out of its owner's Muraqabah chat.

    Only that owner's own Muraqabah chat is read, so an erase can never reach
    another person's messages. Copies already sent to Telegram or a phone stay.
    """
    memory.forget_notice_messages(muraqabah_session(owner_id), watcher_id, notice_ids)


def _register_watcher_retract() -> None:
    from automation import muraqabah

    muraqabah.set_retract(_watcher_retract)


_register_watcher_retract()


# === BAB (باب): the user's own MIZAN from outside apps (Telegram) ===

_telegram_bot = None  # gateway.telegram.TelegramBot while the poller runs
_mail_bot = None  # gateway.mail.MailBot while MIZAN's mailbox is read
_whatsapp_bot = None  # gateway.whatsapp.WhatsAppBot when Meta's credentials are set
_slack_bot = None  # gateway.slack.SlackBot while the Socket Mode connection runs


async def _bab_turn(
    owner_id: str,
    session_id: str,
    text: str,
    channel: str = "telegram",
    live: Callable[[str, dict], Awaitable[None]] | None = None,
) -> tuple[str, list[dict]]:
    """One message from a linked outside account: the same turn as the web
    chat, as its owner, saved to their chat. Actions that need a person are
    held and come back as buttons (Telegram) or a pointer to MIZAN (email).

    With ``live`` (Slack, where the person is present), the run is the web chat's:
    its activity goes to ``live``, approvals are asked there and waited for (the
    chat's permission mode, as on the web), and it works in the chat's project."""
    from agents.events import bind_event_sink
    from memory import stateless
    from security import approvals
    from security.approvals import bind_approvals, collecting_held
    from tadbir import waqt

    user = _owner_token(owner_id)
    # The agent chosen for this app answers it (Connected apps); none chosen: the
    # person's default agent (Khalifah when they chose none either).
    template, agent_note = await _agent_for_app(owner_id, channel)
    if user is None or template is None:
        return "MIZAN cannot answer right now: no agent is running.", []
    if live is not None and not _chat_messages.check(f"user:{owner_id}"):
        return "Too many messages; wait a moment and send it again.", []
    await memory.authorize_session(session_id, owner_id, create=True)
    await memory.save_message(session_id, "user", text, metadata={"channel": channel})
    agent = await chat_agent_for(user, template)
    # The answer names the agent that answered, never this person's private copy of it.
    answering_id = str(getattr(agent, "_template_id", None) or getattr(agent, "id", "") or "")
    session = active_sessions.setdefault(session_id, {"history": []})
    workspace_id = await _chat_project(owner_id, session_id) if live is not None else None
    binding = bind_principal(user)
    held: list[dict] = []
    project = contextlib.ExitStack()
    try:
        if workspace_id:
            from workspace import context as workspace_context

            token = workspace_context.bind_workspace(workspace_id)
            project.callback(workspace_context.reset_workspace, token)
            try:
                project.enter_context(workspace_context.running_in(owner_id, workspace_id))
            except workspace_context.ProjectClaimed:
                # A background job holds the thread's project: say so, run nothing.
                reply = workspace_context.PROJECT_CLAIMED
                await memory.save_message(
                    session_id,
                    "assistant",
                    reply,
                    metadata={"status": "error", "channel": channel, "code": "project_claimed"},
                )
                return reply, []
        context = await chat_context(user, session_id, session, agent, text, workspace_id)
        zone = _remembered_zone(owner_id)
        from agents import steering

        with (
            waqt.bind_timezone(zone),
            approvals.unattended(owner_id, session_id, channel)
            if live is None
            else bind_approvals(
                approvals.chat_context(owner_id, session_id, _permission_mode(agent))
            ),
            bind_event_sink(_saving_steers(session_id, live) if live is not None else None),
            steering.bind(owner_id, session_id, keep_unread=True)
            if live is not None
            else nullcontext(),
            collecting_held() as found,
            # Meta's terms s.4.7: WhatsApp data never trains or improves a model; a
            # text's words are outside text (its sender is unproven), never training data.
            stateless.no_training(channel) if channel in {"whatsapp", "sms"} else nullcontext(),
            # A text's sender can be forged: nothing is learned or kept from its turn.
            stateless.no_learning(channel)
            if channel in approvals.UNPROVEN_CHANNELS
            else nullcontext(),
            consent_bindings(context.get("user_preferences") or []),
        ):
            result = await agent.execute(text, context)
            held = list(found)
    finally:
        project.close()
        reset_principal(binding)
    if result.get("success", True):
        reply = str(result.get("result") or "").strip() or "—"
        # A channel shows no notes under the answer: a ruling question's
        # referral to a scholar goes in the message itself, on its own line.
        usage = result.get("usage") or {}
        for note in (
            (usage.get("sidq") or {}).get("note"),
            (usage.get("ahl") or {}).get("referral"),
            agent_note,
        ):
            if note:
                reply = f"{reply}\n\n_{note}_"
        metadata: dict = {
            "status": "complete",
            "channel": channel,
            "usage": result.get("usage", {}),
        }
    else:
        failure = chat_failure_payload(result)
        reply, metadata = failure["message"], {"status": "error", "channel": channel, **failure}
    if held:
        metadata["held"] = held
    await memory.save_message(session_id, "assistant", reply, answering_id, metadata=metadata)
    return reply, held


def _remembered_zone(owner_id: str) -> str | None:
    """The user's timezone as MIZAN last saw it (chat or prayer place)."""
    try:
        from api import iqtisad

        store = iqtisad.ledger()
        remembered = store.zone(owner_id) if store is not None else None
        if remembered:
            return str(remembered)
        place = _muraqabah_store().place(owner_id)
        zone = getattr(place, "tz", None)
        return str(zone) if zone else None
    except Exception:  # noqa: BLE001
        return None


def _saving_steers(
    session_id: str, sink: Callable[[str, dict], Awaitable[None]]
) -> Callable[[str, dict], Awaitable[None]]:
    """A live sink that also keeps, in the chat, the words a person sent mid-run."""

    async def forward(kind: str, payload: dict) -> None:
        if kind == "steer_applied":
            await memory.save_message(
                session_id,
                "user",
                str(payload.get("text") or ""),
                metadata={"steer": True, "status": "complete"},
            )
        await sink(kind, payload)

    return forward


async def _bab_slack_turn(
    owner_id: str, session_id: str, text: str, live: Callable[[str, dict], Awaitable[None]]
) -> tuple[str, list[dict]]:
    """A Slack message: the person is in the thread, so the run is live (approvals asked
    and waited for there, the chat's project bound)."""
    return await _bab_turn(owner_id, session_id, text, channel="slack", live=live)


async def _bab_decide(
    owner_id: str, held_id: str, decision: str, seen: str | None, via: str = "telegram"
) -> str:
    user = _owner_token(owner_id)
    if user is None:
        return "Your MIZAN account is not available."
    try:
        outcome = await _decide_held(user, held_id, decision, seen=seen, via=via)
    except HTTPException as exc:
        return str(exc.detail)
    if outcome is None:
        return "Already decided, expired, or changed since you were shown it."
    if outcome["status"] == "denied":
        return "Denied: it will not run."
    if outcome["status"] == "waiting":
        return "Allowed by you. It runs once an administrator allows it too (two people decide it)."
    result = outcome.get("result") or {}
    if isinstance(result, dict) and result.get("error"):
        return f"Allowed, but {outcome['tool']} failed: {str(result['error'])[:300]}"
    link = result.get("url") if isinstance(result, dict) else None
    if isinstance(link, str) and link.startswith("https://"):
        return f"Allowed: {outcome['tool']} ran once: {link}"
    return f"Allowed: {outcome['tool']} ran once. The result is in your MIZAN chat."


async def _chat_project(owner_id: str, session_id: str) -> str | None:
    """The project one of the owner's chats is bound to, if it still exists."""
    workspace_id = await memory.session_workspace(owner_id, session_id)
    if not workspace_id:
        return None
    try:
        from workspace import context as workspace_context

        workspace_context.authorize_owned_workspace(workspace_id, owner_id)
    except (ImportError, HTTPException):
        # The chat's project was deleted: the chat goes on without one.
        await memory.bind_session_workspace(owner_id, session_id, None)
        return None
    return str(workspace_id)


async def _bab_project(owner_id: str, session_id: str, name: str) -> str:
    """Bind one of the owner's channel chats to a project of theirs, by name or id."""
    try:
        from workspace.store import WorkspaceStore
    except ImportError:
        return "Coding projects are not available on this MIZAN."
    await memory.authorize_session(session_id, owner_id, create=True)
    if name.casefold() in {"none", "off", "-"}:
        await memory.bind_session_workspace(owner_id, session_id, None)
        return "This conversation is no longer bound to a project."
    projects = await asyncio.to_thread(WorkspaceStore(owner_id).list)
    wanted = name.casefold()
    found = [
        item
        for item in projects
        if str(item.get("id", "")).casefold() == wanted
        or str(item.get("name", "")).casefold() == wanted
    ]
    if len(found) != 1:
        names = ", ".join(sorted(str(item.get("name", "")) for item in projects)[:20])
        return (
            f"No single project of yours is called {name!r}. Your projects: {names}."
            if names
            else "You have no projects yet. Ask me to build one, or make one in MIZAN → Code."
        )
    await memory.bind_session_workspace(owner_id, session_id, str(found[0]["id"]))
    return f"This conversation now works in your project {found[0].get('name', '')}."


async def _bab_notify(owner_id: str, text: str, metadata: dict) -> None:
    """Send a notice to the owner's devices (Web Push), linked Telegram and Slack
    (with buttons for held actions there) and linked WhatsApp."""
    from gateway import push
    from gateway import store as bab_store

    try:
        preferences = await memory.get_chat_preferences(owner_id)
        preview = any(
            item["key"] == "push_preview" and str(item["value"]).lower() == "on"
            for item in preferences
        )
        await push.notify(
            bab_store.store(),
            owner_id,
            "MIZAN",
            text,
            f"/chat/{muraqabah_session(owner_id)}",
            preview=preview,
            tag="muraqabah",
        )
    except Exception as exc:  # noqa: BLE001 - the notice is still in the MIZAN chat
        logger.warning("Push notice not sent: %s", exc)
    if _whatsapp_bot is not None:
        try:
            await _whatsapp_bot.notify(owner_id, text)
        except Exception as exc:  # noqa: BLE001 - the notice is still in the MIZAN chat
            logger.warning("WhatsApp notice not sent: %s", exc)
    slack = _slack_bot
    if slack is not None and slack.running:
        try:
            await slack.notify(owner_id, text, metadata.get("held") or [])
        except Exception as exc:  # noqa: BLE001 - the notice is still in the MIZAN chat
            logger.warning("Slack notice not sent: %s", exc)
    bot = _telegram_bot
    if bot is None or not bot.running:
        return
    link = bab_store.store().link_for_owner("telegram", owner_id)
    if link is None:
        return
    try:
        await bot.send(link["chat_id"], text)
        await bot.send_held(link["chat_id"], metadata.get("held") or [])
    except Exception as exc:  # noqa: BLE001 - the notice is still in the MIZAN chat
        logger.warning("Telegram notice not sent: %s", exc)


class PushSubscription(BaseModel):
    endpoint: str = Field(..., min_length=10, max_length=2000)
    keys: dict[str, str] = Field(default_factory=dict)


@app.get("/api/bab/push/key")
async def push_key(user: TokenPayload = Depends(require_auth)):
    """MIZAN's public key for this browser to subscribe with, and its devices."""
    from gateway import push
    from gateway import store as bab_store

    store = bab_store.store()
    return {
        "public_key": await asyncio.to_thread(push.public_key, store),
        "devices": len(push.subscriptions(store, user.user_id)),
    }


@app.post("/api/bab/push/subscription")
async def push_subscribe(body: PushSubscription, user: TokenPayload = Depends(require_auth)):
    """Turn notifications on for this browser (a known push service only)."""
    from gateway import push
    from gateway import store as bab_store

    try:
        push.subscribe(
            bab_store.store(),
            user.user_id,
            body.endpoint,
            body.keys.get("p256dh", ""),
            body.keys.get("auth", ""),
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, f"Subscription refused: {exc}") from None
    return {"subscribed": True}


@app.delete("/api/bab/push/subscription")
async def push_unsubscribe(
    endpoint: str = Query(..., min_length=10, max_length=2000),
    user: TokenPayload = Depends(require_auth),
):
    from gateway import push
    from gateway import store as bab_store

    return {"removed": push.unsubscribe(bab_store.store(), user.user_id, endpoint)}


@app.post("/api/bab/push/test")
async def push_test(user: TokenPayload = Depends(require_auth)):
    """Send yourself a test notice on every device you turned notifications on for."""
    from gateway import push
    from gateway import store as bab_store

    return await push.notify(
        bab_store.store(),
        user.user_id,
        "MIZAN",
        "Notifications work. Assalamu alaikum!",
        "/",
        preview=True,
        tag="test",
    )


# === VOICE INPUT (Sama' - سمع) ===


async def _earlier_words(session_id: str, user: TokenPayload) -> list[str]:
    """The user's own recent messages in this chat, for the hearing prior."""
    if not session_id or await memory.session_owner(session_id) is None:
        return []
    await authorize_session(session_id, user)
    messages = await memory.get_messages(session_id, limit=24)
    return [str(m["content"]) for m in messages if m.get("role") == "user"][-12:]


def _voice_left(user: TokenPayload) -> float | None:
    from gateway import store as bab_store
    from perception import sama

    return None if user.has_role("admin") else sama.left_today(bab_store.store(), user.user_id)


@app.get("/api/voice")
async def transcribe_status(user: TokenPayload = Depends(require_auth)):
    """Whether this server can turn speech into text, and today's allowance left."""
    from perception import sama

    left = _voice_left(user)
    return {
        "available": sama.available(),
        "seconds_left": None if left is None else round(left),
        "max_seconds": sama.MAX_SECONDS,
        "max_bytes": sama.MAX_BYTES,
    }


@app.post("/api/voice/transcribe")
async def transcribe(request: Request, user: TokenPayload = Depends(require_auth)):
    """A short voice recording as text for the composer (Sama'). The audio is
    heard on this server and kept nowhere; the person reads the words and sends them."""
    from gateway import store as bab_store
    from perception import sama

    if not sama.available():
        raise HTTPException(503, "Voice input is not installed on this server")
    if int(request.headers.get("content-length") or 0) > sama.MAX_BYTES + 65_536:
        raise HTTPException(413, "The recording is over 2 MB; send a shorter one")
    if not wali.check_rate_limit(f"stt:{user.user_id}")["allowed"]:
        raise HTTPException(429, "Too many recordings at once; wait a moment")
    left = _voice_left(user)
    if left is not None and left <= 0:
        raise HTTPException(
            429, "Today's voice allowance is used up; type instead, or try tomorrow"
        )
    form = await request.form()
    file = form.get("file")
    if not isinstance(file, StarletteUploadFile):
        raise HTTPException(400, "Send the recording as the 'file' field")
    audio = await file.read(sama.MAX_BYTES + 1)
    earlier = await _earlier_words(str(form.get("session_id") or "")[:100], user)
    try:
        heard = await sama.hear(
            audio,
            file.content_type or "",
            owner=user.user_id,
            store=bab_store.store(),
            earlier=earlier,
            limited=left is not None,
            language_hint=str(form.get("language_hint") or "")[:20] or None,
        )
    except sama.HearingError as exc:
        raise HTTPException(400, str(exc)) from exc
    left = _voice_left(user)
    return {
        "text": heard.text,
        "language": heard.language,
        "seconds": round(heard.seconds, 1),
        "seconds_left": None if left is None else round(left),
        "provenance": heard.provenance(),
    }


async def _bab_hear(owner_id: str, session_id: str, audio: bytes, mime: str) -> str:
    """A Telegram voice note, heard like a recording from the web composer."""
    from gateway import store as bab_store
    from perception import sama

    user = _owner_token(owner_id)
    if user is None:
        raise ValueError("MIZAN cannot hear right now.")
    if not sama.available():
        raise ValueError("This MIZAN reads text messages only; voice input is not installed.")
    try:
        earlier = await _earlier_words(session_id, user)
        heard = await sama.hear(
            audio,
            mime,
            owner=owner_id,
            store=bab_store.store(),
            earlier=earlier,
            limited=not user.has_role("admin"),
        )
    except sama.HearingError as exc:
        raise ValueError(str(exc)) from exc
    return str(heard.text)


async def _hear_attached(user: TokenPayload, session_id: str, data: dict) -> dict:
    """A recording attached in the chat by someone who is not an administrator, heard
    by Sama' as the microphone's is: on this server, within their day's seconds. The
    words are shown, never sent; the chat page shows ``batin`` as the reply."""
    import base64
    import binascii

    from gateway import store as bab_store
    from perception import sama

    encoded = str(data.get("audio_base64") or "")
    if len(encoded) > (sama.MAX_BYTES + 2) // 3 * 4:
        words = "The recording was not heard: it is over 2 MB; send a shorter one."
    elif not wali.check_rate_limit(f"stt:{user.user_id}")["allowed"]:
        words = "The recording was not heard: too many recordings at once; wait a moment."
    else:
        try:
            audio = base64.b64decode(encoded, validate=True)
            heard = await sama.hear(
                audio,
                sama.kind_of(audio),
                owner=user.user_id,
                store=bab_store.store(),
                earlier=await _earlier_words(session_id, user),
            )
            text = heard.text.strip()
            words = (
                f"Heard in your recording: {text}"
                if text
                else "No words were heard in your recording."
            )
        except (binascii.Error, ValueError) as exc:  # HearingError is a ValueError
            reason = str(exc) if isinstance(exc, sama.HearingError) else "it could not be read"
            words = f"The recording was not heard: {reason.rstrip('.')}."
    if data.get("image_base64"):
        words += " An image goes with an ordinary message: send it again on its own."
    return {
        "perception": {"sam": {}, "basar": {}, "fuad": {}, "nutq": None, "basirah": None},
        "roots_identified": {},
        "key_terms": [],
        "zahir": "",
        "batin": words,
        "has_vision": False,
        "has_audio": True,
        "heard_by": "sama",
    }


BAB_APPS = ("telegram", "slack", "email", "whatsapp")


def _app_agent_choice(owner_id: str, channel: str) -> str | None:
    """The agent this person chose for one app, from their own row in the Bab store;
    None when they chose none or it cannot be read (their default agent answers)."""
    from gateway import store as bab_store

    if channel not in BAB_APPS:
        return None
    try:
        chosen = bab_store.store().app_agent(owner_id, channel)
    except (OSError, sqlite3.Error) as exc:
        logger.warning("The agent chosen for a messaging app could not be read: %s", exc)
        return None
    return str(chosen) if chosen else None


async def _agent_for_app(owner_id: str, channel: str) -> tuple[Any, str | None]:
    """The agent that answers this person in a messaging app: the one they chose for
    it (Settings → Connected apps) while they may still use it, else MIZAN's own with
    a note; none chosen: their default agent."""
    return await _chosen_agent(owner_id, _app_agent_choice(owner_id, channel))


class AppAgentRequest(BaseModel):
    # One of your agents (shared or your own); null: your default agent answers.
    agent_id: str | None = Field(None, max_length=100)


async def _app_agent_view(user: TokenPayload, channel: str) -> dict:
    chosen = _app_agent_choice(user.user_id, channel)
    agent = active_agents.get(chosen) if chosen else None
    usable = agent is not None and _agent_visible(user, agent)
    return {
        "channel": channel,
        "agent_id": chosen or None,
        "agent_name": getattr(agent, "name", None) if usable else None,
        # A choice that no longer stands: MIZAN's own agent answers until it is changed.
        "note": AGENT_GONE_NOTE if chosen and not usable else None,
    }


@app.get("/api/bab/agents")
async def app_agents(user: TokenPayload = Depends(require_auth)):
    """The agent that answers you in each messaging app (none: your default agent)."""
    return {"agents": {channel: await _app_agent_view(user, channel) for channel in BAB_APPS}}


@app.put("/api/bab/agents/{channel}")
async def set_app_agent(
    channel: str, req: AppAgentRequest, user: TokenPayload = Depends(require_auth)
):
    """Choose the agent that answers you in one messaging app; null goes back to your
    default agent. Only an agent you may use (shared or your own) can be chosen. The
    choice is kept under your own id only: no one else's request reads or changes it."""
    from gateway import store as bab_store

    if channel not in BAB_APPS:
        raise HTTPException(404, "No such messaging app")
    if req.agent_id:
        _visible_agent(user, req.agent_id)
    try:
        bab_store.store().set_app_agent(user.user_id, channel, req.agent_id or None)
    except (OSError, sqlite3.Error) as exc:
        logger.warning("The agent chosen for a messaging app could not be saved: %s", exc)
        raise HTTPException(
            503,
            {
                "code": "store_unavailable",
                "message": "Your choice could not be saved just now. Try again in a minute.",
            },
        ) from exc
    return await _app_agent_view(user, channel)


@app.get("/api/bab/telegram")
async def telegram_status(user: TokenPayload = Depends(require_auth)):
    """Whether MIZAN runs a Telegram bot, and whether your account is linked."""
    from gateway import store as bab_store

    bot = _telegram_bot
    link = bab_store.store().link_for_owner("telegram", user.user_id)
    username = ""
    if bot is not None and bot.running:
        try:
            username = str((await bot.me()).get("username", ""))
        except Exception:  # noqa: BLE001
            username = ""
    return {
        "available": bool(bot is not None and bot.running),
        "bot": username,
        "linked": link is not None,
        "linked_at": link["linked"] if link else None,
        "error": getattr(bot, "error", "") if bot is not None else "",
    }


@app.post("/api/bab/telegram/link")
async def telegram_link(user: TokenPayload = Depends(require_auth)):
    """A one-time link (10 minutes) that ties a Telegram account to you."""
    from gateway import store as bab_store
    from gateway.store import CODE_TTL

    bot = _telegram_bot
    if bot is None or not bot.running:
        raise HTTPException(503, "MIZAN is not running a Telegram bot")
    code = bab_store.store().new_code(user.user_id, "telegram")
    return {"url": await bot.link_url(code), "expires_in": int(CODE_TTL.total_seconds())}


@app.delete("/api/bab/telegram/link")
async def telegram_unlink(user: TokenPayload = Depends(require_auth)):
    from gateway import store as bab_store

    return {"unlinked": bab_store.store().unlink("telegram", user.user_id)}


@app.get("/api/bab/slack")
async def slack_status(user: TokenPayload = Depends(require_auth)):
    """Whether MIZAN runs in a Slack workspace, and whether your Slack account is linked."""
    from gateway import store as bab_store

    bot = _slack_bot
    link = bab_store.store().link_for_owner("slack", user.user_id)
    workspace = ""
    # Which Slack account speaks for you, so a link you did not make is easy to see.
    linked_user = str(link["external_id"]).partition(":")[2] if link else None
    if bot is not None and bot.running:
        try:
            workspace = str((await bot.me()).get("team", ""))
        except Exception:  # noqa: BLE001
            workspace = ""
    return {
        "available": bool(bot is not None and bot.running),
        "workspace": workspace,
        "linked": link is not None,
        "linked_user": linked_user,
        "linked_at": link["linked"] if link else None,
        "error": getattr(bot, "error", "") if bot is not None else "",
    }


@app.post("/api/bab/slack/link")
async def slack_link(user: TokenPayload = Depends(require_auth)):
    """A one-time code (10 minutes): send "link <code>" to the MIZAN app in a Slack DM."""
    from gateway import store as bab_store
    from gateway.store import CODE_TTL

    bot = _slack_bot
    if bot is None or not bot.running:
        raise HTTPException(503, "MIZAN is not running in Slack")
    code = bab_store.store().new_code(user.user_id, "slack")
    return {"code": code, "text": f"link {code}", "expires_in": int(CODE_TTL.total_seconds())}


@app.delete("/api/bab/slack/link")
async def slack_unlink(user: TokenPayload = Depends(require_auth)):
    from gateway import store as bab_store

    return {"unlinked": bab_store.store().unlink("slack", user.user_id)}


class GitHubTokenBody(BaseModel):
    # Length is checked in the route: a validation error would echo the value back.
    token: str


@app.get("/api/github")
async def github_status(user: TokenPayload = Depends(require_auth)):
    """Which GitHub credentials MIZAN can use for you (never their values)."""
    from workspace import github

    _token, login = github.own_token(user.user_id)
    app_id, _key = github.app_config()
    return {
        "token": bool(login),
        "login": login or None,
        "connector": bool(github.connector_token(user.user_id)),
        "app": bool(app_id),
        # Which repositories the App serves is for admins to see, not every user.
        "app_for_you": "any" if user.has_role("admin") else "listed repositories only",
    }


@app.put("/api/github/token")
async def github_save_token(body: GitHubTokenBody, user: TokenPayload = Depends(require_auth)):
    """Save your own GitHub token (checked with GitHub first, sealed at rest). MIZAN uses
    it on the server only, for pull requests you allow."""
    from workspace import github

    if not 20 <= len(body.token.strip()) <= 400:
        raise HTTPException(422, "That does not look like a GitHub token (20 to 400 characters)")
    try:
        login = await github.whoami(body.token.strip())
    except github.GitHubError as exc:
        # Never a 401 here: that would read as your MIZAN session having ended.
        raise HTTPException(422, f"GitHub did not accept that token ({exc.detail})") from None
    if not login:
        raise HTTPException(422, "GitHub did not accept that token")
    github.save_token(user.user_id, body.token.strip(), login)
    return {"login": login}


@app.delete("/api/github/token")
async def github_forget_token(user: TokenPayload = Depends(require_auth)):
    from workspace import github

    return {"removed": github.forget_token(user.user_id)}


@app.get("/api/bab/email")
async def email_status(user: TokenPayload = Depends(require_auth)):
    """Whether MIZAN reads its own mailbox, its address, and whether your address is linked."""
    from gateway import store as bab_store

    bot = _mail_bot
    link = bab_store.store().link_for_owner("email", user.user_id)
    return {
        "available": bool(bot is not None and bot.running),
        "address": bot.config.address if bot is not None else "",
        "linked": link is not None,
        "linked_address": link["external_id"] if link else None,
        "linked_at": link["linked"] if link else None,
        "error": getattr(bot, "error", "") if bot is not None else "",
    }


@app.post("/api/bab/email/link")
async def email_link(user: TokenPayload = Depends(require_auth)):
    """A one-time code (10 minutes): mail "link <code>" to MIZAN from your own address."""
    from gateway import store as bab_store
    from gateway.store import CODE_TTL

    bot = _mail_bot
    if bot is None or not bot.running:
        raise HTTPException(503, "MIZAN is not reading a mailbox")
    code = bab_store.store().new_code(user.user_id, "email")
    return {
        "code": code,
        "address": bot.config.address,
        "subject": f"link {code}",
        "expires_in": int(CODE_TTL.total_seconds()),
    }


@app.delete("/api/bab/email/link")
async def email_unlink(user: TokenPayload = Depends(require_auth)):
    from gateway import store as bab_store

    return {"unlinked": bab_store.store().unlink("email", user.user_id)}


@app.get("/api/bab/whatsapp")
async def whatsapp_status(user: TokenPayload = Depends(require_auth)):
    """Whether MIZAN is on WhatsApp, your linked number, and what Meta's terms
    allow for it: assistant (compelled markets) or ancillary (notices only)."""
    from gateway import store as bab_store
    from gateway import whatsapp

    bot = _whatsapp_bot
    link = bab_store.store().link_for_owner("whatsapp", user.user_id)
    number = str(link["external_id"]) if link else ""
    return {
        "available": bot is not None,
        "number": os.getenv("MIZAN_WHATSAPP_NUMBER", ""),
        "linked": link is not None,
        "linked_number": number or None,
        "region": whatsapp.region(number) if number else None,
        "mode": whatsapp.mode(number) if number else None,
        "error": getattr(bot, "error", "") if bot is not None else "",
    }


@app.post("/api/bab/whatsapp/link")
async def whatsapp_link(user: TokenPayload = Depends(require_auth)):
    """A one-time code (10 minutes): send "link <code>" to MIZAN's WhatsApp number."""
    import urllib.parse

    from gateway import store as bab_store
    from gateway.store import CODE_TTL

    if _whatsapp_bot is None:
        raise HTTPException(503, "MIZAN is not on WhatsApp")
    code = bab_store.store().new_code(user.user_id, "whatsapp")
    number = "".join(ch for ch in os.getenv("MIZAN_WHATSAPP_NUMBER", "") if ch.isdigit())
    text = f"link {code}"
    return {
        "code": code,
        "text": text,
        "url": f"https://wa.me/{number}?text={urllib.parse.quote(text)}" if number else None,
        "expires_in": int(CODE_TTL.total_seconds()),
    }


@app.delete("/api/bab/whatsapp/link")
async def whatsapp_unlink(user: TokenPayload = Depends(require_auth)):
    from gateway import store as bab_store

    return {"unlinked": bab_store.store().unlink("whatsapp", user.user_id)}


# ── Phone: texts and scripted calls through Twilio (docs/phone.md) ──────────


class PhoneLinkIn(BaseModel):
    number: str = Field(min_length=3, max_length=40)
    region: str = Field(default="", max_length=2, pattern=r"^[A-Za-z]{0,2}$")


class PhoneCodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


async def _phone(call: Callable[[], Any]) -> Any:
    """One phone call into the service: a typed refusal as its status, storage
    trouble as a 503 (never a number or a code in the log)."""
    from phone import store as phone_store
    from phone.service import PhoneError

    try:
        found = call()
        return await found if asyncio.iscoroutine(found) else found
    except PhoneError as exc:
        raise HTTPException(exc.status, {"code": exc.code, "message": str(exc)}) from None
    except phone_store.Unavailable:
        logger.warning("[PHONE] storage unavailable")
        raise HTTPException(
            503, {"code": "unavailable", "message": "Phone storage is unavailable; try later"}
        ) from None


class PhoneNameIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class PhoneContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    number: str = Field(min_length=3, max_length=40)
    region: str = Field(default="", max_length=2, pattern=r"^[A-Za-z]{0,2}$")


def _phone_page(items: list[dict], total: int, limit: int, offset: int) -> dict[str, Any]:
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@app.get("/api/phone")
async def phone_status(user: TokenPayload = Depends(require_auth)):
    """Whether texts and calls are set up, your linked phone, the name your texts
    carry, today's count and prices."""
    from phone import service as phone
    from phone import store as phone_store

    def shown() -> dict[str, Any]:
        found = phone.status(user.user_id)
        return {
            **found,
            "name": phone_store.name_get(user.user_id),
            "name_suggested": user.username,
        }

    return await _phone(lambda: asyncio.to_thread(shown))


@app.patch("/api/phone")
async def phone_name(body: PhoneNameIn, user: TokenPayload = Depends(require_auth)):
    """Set the name your texts are signed with and your calls say they are for."""
    from phone import store as phone_store

    name = await _phone(lambda: asyncio.to_thread(phone_store.name_set, user.user_id, body.name))
    if not name:
        raise HTTPException(422, {"code": "invalid_name", "message": "Give a name to sign with"})
    return {"name": name}


@app.get("/api/phone/contacts")
async def phone_contacts(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: TokenPayload = Depends(require_auth),
):
    """Your contacts: names you may say in a chat to text or call them."""
    from phone import store as phone_store

    items, total = await _phone(
        lambda: asyncio.to_thread(phone_store.contacts, user.user_id, limit, offset)
    )
    return _phone_page(items, total, limit, offset)


@app.post("/api/phone/contacts", status_code=201)
async def phone_contact_add(body: PhoneContactIn, user: TokenPayload = Depends(require_auth)):
    """Add a contact you typed (premium-rate and emergency numbers are refused)."""
    from phone import service as phone

    return await _phone(
        lambda: asyncio.to_thread(
            phone.add_contact, user.user_id, body.name, body.number, body.region or None
        )
    )


@app.delete("/api/phone/contacts/{contact_id}")
async def phone_contact_remove(contact_id: str, user: TokenPayload = Depends(require_auth)):
    """Remove one of your contacts."""
    from phone import store as phone_store

    removed = await _phone(
        lambda: asyncio.to_thread(phone_store.contact_remove, user.user_id, contact_id[:64])
    )
    if not removed:
        raise HTTPException(404, {"code": "not_found", "message": "No such contact"})
    return {"removed": True}


@app.get("/api/phone/texts")
async def phone_texts(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: TokenPayload = Depends(require_auth),
):
    """Texts MIZAN sent for you (codes show no code), newest first, each with its cost."""
    from phone import store as phone_store

    items, total = await _phone(
        lambda: asyncio.to_thread(phone_store.texts, user.user_id, limit, offset)
    )
    return _phone_page(items, total, limit, offset)


@app.get("/api/phone/calls")
async def phone_calls(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: TokenPayload = Depends(require_auth),
):
    """Calls MIZAN placed for you, newest first: the words, the most admitted and the cost."""
    from phone import store as phone_store

    items, total = await _phone(
        lambda: asyncio.to_thread(phone_store.calls, user.user_id, limit, offset)
    )
    return _phone_page(items, total, limit, offset)


@app.get("/api/phone/calls/{call_id}")
async def phone_call(call_id: str, user: TokenPayload = Depends(require_auth)):
    """One of your calls with the callee's spoken answers as text (another's: 404)."""
    from phone import store as phone_store

    found = await _phone(lambda: asyncio.to_thread(phone_store.call, user.user_id, call_id[:64]))
    if found is None:
        raise HTTPException(404, {"code": "not_found", "message": "No such call"})
    return found


@app.post("/api/phone/link")
async def phone_link(body: PhoneLinkIn, user: TokenPayload = Depends(require_auth)):
    """Text a 6-digit code to your phone (charged as one text); it works for 10 minutes."""
    from phone import service as phone

    return await _phone(
        lambda: phone.start_link(
            user.user_id, body.number, body.region or None, admin="admin" in user.roles
        )
    )


@app.post("/api/phone/link/confirm")
async def phone_link_confirm(body: PhoneCodeIn, user: TokenPayload = Depends(require_auth)):
    """Link your phone with the code it received (five wrong codes end that code)."""
    from phone import service as phone

    return await _phone(lambda: asyncio.to_thread(phone.confirm_link, user.user_id, body.code))


@app.delete("/api/phone/link")
async def phone_unlink(user: TokenPayload = Depends(require_auth)):
    """Unlink your phone: texts from it are no longer read as yours."""
    from phone import service as phone

    return {"unlinked": await _phone(lambda: asyncio.to_thread(phone.unlink, user.user_id))}


class PlaceRequest(BaseModel):
    city: str = Field(default="", max_length=120)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    tz: str = Field(default="", max_length=64)
    method: str = Field(default="", max_length=40)
    hanafi: bool | None = None
    budget: int | None = Field(default=None, ge=0, le=50)
    digest: str = Field(default="", pattern=r"^(|[0-2]?\d:[0-5]\d)$")
    quiet: bool | None = None


class WatcherRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    trigger: dict
    task: str = Field(..., min_length=1, max_length=1000)
    priority: str = Field(default="judge", pattern=r"^(judge|always)$")
    # The agent that runs the task (one you may use); none: your default agent.
    agent_id: str | None = Field(None, max_length=100)
    # Niyyah: what its work is for; none: its task is its goal.
    goal: str | None = Field(None, max_length=1000)


class WatcherUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=120)
    trigger: dict | None = None
    task: str | None = Field(None, min_length=1, max_length=1000)
    priority: str | None = Field(None, pattern=r"^(judge|always)$")
    enabled: bool | None = None
    # "" clears it (the default agent runs the task).
    agent_id: str | None = Field(None, max_length=100)
    # Niyyah: "" clears it (the task is the goal again).
    goal: str | None = Field(None, max_length=1000)


class NoticeFeedback(BaseModel):
    useful: bool


@app.get("/api/muraqabah")
async def muraqabah_overview(user: TokenPayload = Depends(require_auth)):
    """Your watchers, your place, today's prayer times and quiet windows, and attention used."""
    from automation import muraqabah

    store = _muraqabah_store()
    place = store.place(user.user_id)
    now = datetime.now(UTC)
    today = None
    if place is not None:
        day = now.astimezone(place.zone).date()
        times = muraqabah.prayer_times(place, day)
        today = {
            "date": day.isoformat(),
            "times": {name: moment.strftime("%H:%M") for name, moment in times.items()},
            "quiet": [
                {"prayer": name, "from": start.strftime("%H:%M"), "to": end.strftime("%H:%M")}
                for name, start, end in muraqabah.quiet_windows(place, day)
            ],
            "quiet_now": muraqabah.quiet_until(place, now) is not None,
        }
    return {
        "place": place.to_dict() if place else None,
        "today": today,
        "watchers": store.watchers(user.user_id),
        "delivered_today": store.delivered_today(user.user_id, place, now),
        "budget": place.budget if place else muraqabah.DEFAULT_BUDGET,
        "attention": {
            kind: dict(zip(("useful", "not_now"), store.posterior(user.user_id, kind), strict=True))
            for kind in muraqabah.TRIGGERS
        },
        "session_id": muraqabah_session(user.user_id),
        "methods": muraqabah.METHODS,
    }


@app.put("/api/muraqabah/place")
async def muraqabah_place(req: PlaceRequest, user: TokenPayload = Depends(require_auth)):
    """Your place (for prayer times), calculation method, Asr school and attention settings."""
    from automation import muraqabah

    store = _muraqabah_store()
    current = store.place(user.user_id)
    if req.city.strip():
        place = await muraqabah.find_place(req.city)
        if place is None:
            raise HTTPException(404, "MIZAN could not find that city; enter its coordinates")
    elif req.lat is not None and req.lon is not None:
        place = muraqabah.Place("Custom place", req.lat, req.lon, req.tz or "UTC")
    elif current is not None:
        place = current
    else:
        raise HTTPException(422, "Give a city, or coordinates and a time zone")
    if current is not None and place is not current:
        # A new place keeps the user's own settings.
        place.budget, place.digest, place.quiet = current.budget, current.digest, current.quiet
    if req.method:
        if req.method not in muraqabah.METHODS:
            raise HTTPException(422, "Unknown calculation method")
        place.method = req.method
    for name in ("hanafi", "budget", "quiet"):
        if getattr(req, name) is not None:
            setattr(place, name, getattr(req, name))
    if req.digest:
        place.digest = req.digest
    store.set_place(user.user_id, place)
    for watcher in store.watchers(user.user_id):
        store.update(user.user_id, watcher["id"], enabled=watcher["enabled"])  # re-time them
    return place.to_dict()


@app.post("/api/muraqabah/watchers")
async def add_watcher(req: WatcherRequest, user: TokenPayload = Depends(require_auth)):
    if req.agent_id:
        _visible_agent(user, req.agent_id)
    try:
        store = _muraqabah_store()
        made = store.add(
            user.user_id, req.title, req.trigger, req.task, req.priority, agent_id=req.agent_id
        )
        if req.goal and made:
            made = store.update(user.user_id, made["id"], goal=req.goal) or made
        return made
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.patch("/api/muraqabah/watchers/{watcher_id}")
async def update_watcher(
    watcher_id: str, req: WatcherUpdate, user: TokenPayload = Depends(require_auth)
):
    if req.agent_id:
        _visible_agent(user, req.agent_id)
    try:
        updated = _muraqabah_store().update(
            user.user_id, watcher_id, **req.model_dump(exclude_none=True)
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if updated is None:
        raise HTTPException(404, "No such watcher")
    return updated


@app.delete("/api/muraqabah/watchers/{watcher_id}")
async def delete_watcher(watcher_id: str, user: TokenPayload = Depends(require_auth)):
    if not _muraqabah_store().remove(user.user_id, watcher_id):
        raise HTTPException(404, "No such watcher")
    return {"deleted": watcher_id}


@app.post("/api/muraqabah/watchers/{watcher_id}/run")
async def run_watcher(watcher_id: str, user: TokenPayload = Depends(require_auth)):
    """Run a watcher now; its notice is judged like any other (salah, attention)."""
    from automation import muraqabah

    store = _muraqabah_store()
    watcher = store.watcher(user.user_id, watcher_id)
    if watcher is None:
        raise HTTPException(404, "No such watcher")
    now = datetime.now(UTC)
    await muraqabah.fire(store, watcher, now, _watcher_task, _watcher_page)
    counts = await muraqabah.deliver_waiting(store, now, _watcher_deliver)
    return {"ran": watcher_id, **counts}


@app.get("/api/muraqabah/watchers/{watcher_id}/runs")
async def watcher_runs(
    watcher_id: str,
    user: TokenPayload = Depends(require_auth),
    limit: Annotated[int, Query(ge=1, le=10)] = 10,
):
    """One of your watchers' last firings, newest first: when, what came of it (a
    notice, nothing to say, held for your approval, failed), the notice it left and
    what became of that notice, and a note when its agent was not the one chosen."""
    store = _muraqabah_store()
    if store.watcher(user.user_id, watcher_id) is None:
        raise HTTPException(404, "No such watcher")
    return {
        "runs": store.runs(user.user_id, watcher_id, limit),
        "session_id": muraqabah_session(user.user_id),
    }


@app.get("/api/muraqabah/notices")
async def watcher_notices(
    status: str = Query("", pattern=r"^(|pending|held|digest|delivered|opened|dismissed)$"),
    user: TokenPayload = Depends(require_auth),
):
    return {"notices": _muraqabah_store().notices(user.user_id, status or None)}


@app.post("/api/muraqabah/notices/{notice_id}/feedback")
async def watcher_feedback(
    notice_id: str, req: NoticeFeedback, user: TokenPayload = Depends(require_auth)
):
    """Useful or not now: this teaches MIZAN when to interrupt you."""
    if not _muraqabah_store().feedback(user.user_id, notice_id, req.useful):
        raise HTTPException(404, "No such notice")
    return {"recorded": notice_id}


# === PERCEPTION (Sam' + Basar - سَمْع + بَصَر) ===


@app.post("/api/perception/analyze")
async def analyze_multimodal(
    req: MultimodalInput,
    user: TokenPayload | None = Depends(get_current_user),
):
    """Analyze multimodal input through the QCA perception pipeline.

    Accepts text, base64-encoded images, and base64-encoded audio.
    Follows Quranic ordering: Sam' (hearing) before Basar (sight).
    """
    import base64 as b64

    agent = None
    if req.agent_id and req.agent_id in active_agents:
        agent = active_agents[req.agent_id]
    elif active_agents:
        agent = next(iter(active_agents.values()))

    if not agent:
        raise HTTPException(503, "No agents available for perception analysis")

    image_bytes = b64.b64decode(req.image_base64) if req.image_base64 else None
    audio_bytes = b64.b64decode(req.audio_base64) if req.audio_base64 else None

    if not req.text and not image_bytes and not audio_bytes:
        raise HTTPException(400, "At least one of text, image_base64, or audio_base64 is required")

    result = await agent.qca.process_input_multimodal(
        text=req.text,
        image_bytes=image_bytes,
        audio_bytes=audio_bytes,
        media_type=req.media_type,
        qalb_state=req.qalb_state,
    )
    return {"result": result}


# === KNOWLEDGE INGESTION (Ilm - عِلْم) ===


class KnowledgeIngest(BaseModel):
    source: str = Field(..., min_length=1, max_length=5000)
    source_type: str = Field(default="auto", pattern=r"^(auto|url|pdf|youtube)$")


@app.post("/api/knowledge/ingest")
async def ingest_knowledge(req: KnowledgeIngest):
    """Ingest knowledge from a URL or YouTube video into memory."""
    from knowledge.ingest import (
        chunk_content,
        detect_source_type,
        extract_url,
        extract_youtube,
    )

    source_type = req.source_type
    if source_type == "auto":
        source_type = detect_source_type(req.source)

    if source_type == "youtube":
        result = await extract_youtube(req.source)
    elif source_type == "url":
        try:
            result = await extract_url(req.source)
        except (ValueError, OSError) as exc:
            raise HTTPException(422, str(exc)) from exc
    else:
        raise HTTPException(
            400, f"Use /api/knowledge/upload for file uploads. Got source_type: {source_type}"
        )

    if "error" in result:
        raise HTTPException(422, result["error"])

    content = result.get("content", "")
    if not content:
        raise HTTPException(422, "No content extracted from source")

    from tadbir import amanah

    chunks = chunk_content(content)
    stored_ids = []
    for chunk in chunks:
        # Stored text is read back into prompts later: an instruction hidden in
        # the source is neutralized now, and the note says where it came from.
        clean, _found = amanah.neutralize(chunk)
        mem_id = await memory.remember(
            content=clean,
            memory_type="semantic",
            importance=0.8,
            tags=["knowledge", source_type, result.get("title", "")[:50]],
            source=f"knowledge:{req.source[:300]}",
        )
        stored_ids.append(mem_id)

    # Encode full content into Masalik pathways
    if hasattr(memory, "masalik"):
        memory.masalik.encode(content[:5000], importance=0.8)

    return {
        "success": True,
        "title": result.get("title", ""),
        "source": req.source,
        "source_type": source_type,
        "chunks_stored": len(stored_ids),
        "char_count": result.get("char_count", len(content)),
    }


@app.post("/api/knowledge/upload")
async def upload_knowledge(request: Request):
    """Upload a PDF file and ingest its content into memory."""
    from knowledge.ingest import chunk_content, extract_pdf

    form = await request.form()
    file = form.get("file")
    if not isinstance(file, StarletteUploadFile):
        raise HTTPException(400, "No file provided. Send a multipart form with 'file' field.")

    filename = getattr(file, "filename", "upload.pdf")
    file_bytes = await file.read()

    if not filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are supported for upload")

    if len(file_bytes) > 20 * 1024 * 1024:
        raise HTTPException(400, "File too large. Maximum 20MB.")

    result = extract_pdf(file_bytes, filename)
    if "error" in result:
        raise HTTPException(422, result["error"])

    content = result.get("content", "")
    if not content:
        raise HTTPException(422, "No text content extracted from PDF")

    from tadbir import amanah

    chunks = chunk_content(content)
    stored_ids = []
    for chunk in chunks:
        clean, _found = amanah.neutralize(chunk)
        mem_id = await memory.remember(
            content=clean,
            memory_type="semantic",
            importance=0.8,
            tags=["knowledge", "pdf", filename[:50]],
            source=f"knowledge:{filename[:300]}",
        )
        stored_ids.append(mem_id)

    if hasattr(memory, "masalik"):
        memory.masalik.encode(content[:5000], importance=0.8)

    return {
        "success": True,
        "title": result.get("title", ""),
        "source": filename,
        "source_type": "pdf",
        "page_count": result.get("page_count", 0),
        "chunks_stored": len(stored_ids),
        "char_count": result.get("char_count", len(content)),
    }


@app.get("/api/knowledge/sources")
async def list_knowledge_sources():
    """List ingested knowledge sources."""
    conn = memory._get_conn()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT DISTINCT json_extract(tags, '$[2]') as source_title, "
        "json_extract(tags, '$[1]') as source_type, "
        "COUNT(*) as chunk_count, "
        "MAX(recency) as last_updated "
        "FROM memories WHERE json_extract(tags, '$[0]') = 'knowledge' "
        "GROUP BY source_title ORDER BY last_updated DESC LIMIT 50"
    )
    rows = cursor.fetchall()
    memory._release_conn(conn)

    sources = [
        {
            "title": row[0] or "Unknown",
            "type": row[1] or "unknown",
            "chunks": row[2],
            "last_updated": row[3] or "",
        }
        for row in rows
    ]
    return {"sources": sources, "total": len(sources)}


# === FILE UPLOAD (Rafi' - رافع) ===

_ALLOWED_UPLOAD_SUFFIXES = {
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".txt",
    ".md",
    ".docx",
}
_MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB


# ── Documents: files read into checked fields (docs/documents.md) ──


async def _process_document(payload: dict) -> dict:
    """One queued document, read as its owner by their own agent's model (their budget,
    their consent); MIZAN checks what the model proposes (documents/process.py)."""
    from documents import process as documents_process
    from documents import store as documents
    from perception import basar
    from tadbir.lisan import Lisan

    owner = str(payload.get("owner") or "")
    doc_id = str(payload.get("document") or "")
    user = _owner_token(owner)
    template = await _default_agent_for(owner) if user else None
    if user is None or template is None:
        error = "No agent can read documents for you now: choose a default agent, then use Read it again"
        if user is not None and len(doc_id) == 32:
            await asyncio.to_thread(documents.update, owner, doc_id, status="failed", error=error)
        return {"error": error}
    agent = await chat_agent_for(user, template)

    async def ask(system: str, text: str, images: list, task: str) -> str:
        binding = bind_principal(user)
        try:
            with await owner_consent(owner), basar.bind(images):
                return str(await Lisan(agent).ask(system, text, 3000, task=task))
        finally:
            reset_principal(binding)

    outcome: dict = await documents_process.process(owner, doc_id, ask)
    return outcome


_NOT_QUEUED = "MIZAN could not start reading it: use Read it again"


async def _queue_document(owner: str, doc: dict, again: str = "") -> None:
    from task_queue.priorities import TaskPriority as Priority

    # Safe to run twice: each attempt rewrites the same document's row. The key names
    # this row (not the file), so a file deleted and uploaded again is read again.
    await task_queue.submit(
        {"kind": "document", "owner": owner, "document": doc["id"]},
        Priority.HAJAH,
        key=f"document:{owner}:{doc['id']}{again}",
        retry_safe=True,
        max_attempts=3,
        timeout_s=600,
    )


class DocumentReview(BaseModel):
    fields: dict | None = None


@app.post("/api/documents")
async def upload_document(file: UploadFile, user: TokenPayload = Depends(require_auth)):
    """Keep a PDF, image, CSV or text file and read it into checked invoice fields in the
    background; the same file again returns its first document (``duplicate``)."""
    from documents import process as documents_process
    from documents import store as documents

    if not _chat_messages.check(f"user:{user.user_id}"):
        raise HTTPException(429, "Too many uploads; wait a moment",
                            headers=_rate_headers(_chat_messages, f"user:{user.user_id}"))  # fmt: skip
    data = await file.read(documents.MAX_BYTES + 1)
    if not data:
        raise HTTPException(422, "The file is empty")
    if len(data) > documents.MAX_BYTES:
        raise HTTPException(413, "A document may be 20 MB at most")
    name = Path(file.filename or "document").name[:200]
    try:
        kind, media_type = documents_process.kind_of(name, data)
    except documents_process.Unreadable as exc:
        raise HTTPException(415, str(exc)) from None
    doc, created = await asyncio.to_thread(
        documents.add, user.user_id, name, media_type, kind, data, "invoice"
    )
    # A row kept but never queued (a crash in between) is queued when the file comes
    # again; for a queued one the key makes this a no-op.
    if created or doc["status"] == "received":
        try:
            await _queue_document(user.user_id, doc)
        except Exception:
            logger.exception("[DOCUMENTS] could not queue %s", doc["id"])
            doc = (
                await asyncio.to_thread(
                    documents.update, user.user_id, doc["id"], status="failed", error=_NOT_QUEUED
                )
                or doc
            )
    return {**doc, "duplicate": not created}


@app.get("/api/documents")
async def list_documents(
    limit: int = 50, offset: int = 0, user: TokenPayload = Depends(require_auth)
):
    """Your documents, newest first, with their status and fields."""
    from documents import store as documents

    found = await asyncio.to_thread(documents.listing, user.user_id, limit, offset)
    return {"documents": found, "limit": max(1, min(200, limit)), "offset": max(0, offset)}


def _own_document(owner: str, doc_id: str, *, text: bool = False) -> dict:
    from documents import store as documents

    found: dict | None = documents.get(owner, doc_id, text=text) if len(doc_id) == 32 else None
    if found is None:
        raise HTTPException(404, "No such document of yours")
    return found


@app.get("/api/documents/{doc_id}")
async def get_document(doc_id: str, user: TokenPayload = Depends(require_auth)):
    """One document of yours: its fields, every check with its outcome, and the
    beginning of the text they were read from."""
    found = await asyncio.to_thread(_own_document, user.user_id, doc_id, text=True)
    found["text"] = (found.get("text") or "")[:20_000]
    return found


@app.get("/api/documents/{doc_id}/file")
async def get_document_file(doc_id: str, user: TokenPayload = Depends(require_auth)):
    """The original file, as a download (never rendered in MIZAN's own origin)."""
    from documents import store as documents

    found = await asyncio.to_thread(documents.original, user.user_id, doc_id)
    if found is None:
        raise HTTPException(404, "No such document of yours")
    doc, data = found
    return Response(
        data,
        media_type=doc["media_type"],
        headers={
            "Content-Disposition": f'attachment; filename="{doc["id"]}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.patch("/api/documents/{doc_id}")
async def correct_document(
    doc_id: str, body: DocumentReview, user: TokenPayload = Depends(require_auth)
):
    """Correct fields: they are checked again, and stay to review until every check
    passes."""
    from documents import process as documents_process

    _own_document(user.user_id, doc_id)
    try:
        return await asyncio.to_thread(
            documents_process.review, user.user_id, doc_id, body.fields, user.user_id, False
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.post("/api/documents/{doc_id}/confirm")
async def confirm_document(
    doc_id: str, body: DocumentReview, user: TokenPayload = Depends(require_auth)
):
    """You confirm the fields (with any corrections): the document is valid, and the
    checks that failed stay listed beside it."""
    from documents import process as documents_process

    _own_document(user.user_id, doc_id)
    try:
        return await asyncio.to_thread(
            documents_process.review, user.user_id, doc_id, body.fields, user.user_id, True
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.post("/api/documents/{doc_id}/retry")
async def retry_document(doc_id: str, user: TokenPayload = Depends(require_auth)):
    """Read a document that failed again."""
    from documents import store as documents

    doc = _own_document(user.user_id, doc_id)
    if doc["status"] != "failed":
        raise HTTPException(409, "Only a document that failed is read again")
    await asyncio.to_thread(documents.update, user.user_id, doc_id, status="received", error=None)
    try:
        await _queue_document(user.user_id, doc, again=f":again:{uuid.uuid4().hex[:8]}")
    except Exception:
        logger.exception("[DOCUMENTS] could not queue %s again", doc_id)
        await asyncio.to_thread(
            documents.update, user.user_id, doc_id, status="failed", error=_NOT_QUEUED
        )
        raise HTTPException(
            503, "MIZAN could not start reading it; try again in a moment"
        ) from None
    return _own_document(user.user_id, doc_id)


@app.delete("/api/documents/{doc_id}")
async def delete_document(doc_id: str, user: TokenPayload = Depends(require_auth)):
    """Forget a document and its original file."""
    from documents import store as documents

    _own_document(user.user_id, doc_id)
    removed = await asyncio.to_thread(documents.remove, user.user_id, doc_id)
    return {"id": doc_id, "removed": removed}


# ── Calendar and to-dos (Taqwim, docs/calendar.md) ───────────────────────────


class CalendarSourceIn(BaseModel):
    kind: str = Field(..., max_length=10)
    url: str = Field(..., max_length=2000)
    name: str = Field("", max_length=200)
    username: str = Field("", max_length=200)
    password: str = Field("", max_length=1000)


class TodoIn(BaseModel):
    title: str = Field(..., max_length=300)
    notes: str = Field("", max_length=4000)
    due: str | None = Field(None, max_length=40)
    remind: bool = False
    tz: str | None = Field(None, max_length=64)


class TodoPatch(BaseModel):
    title: str | None = Field(None, max_length=300)
    notes: str | None = Field(None, max_length=4000)
    due: str | None = Field(None, max_length=40)  # null clears it
    done: bool | None = None
    remind: bool | None = None
    tz: str | None = Field(None, max_length=64)


async def _taqwim(call: Callable[[], Awaitable[Any]]) -> Any:
    """Run one calendar call: its refusal as its status, storage trouble as a 503."""
    import sqlite3

    from taqwim import service as taqwim

    try:
        return await call()
    except taqwim.CalendarError as exc:
        raise HTTPException(exc.status, exc.message) from None
    except (OSError, sqlite3.Error):
        logger.exception("[CALENDAR] storage unavailable")
        raise HTTPException(503, "Calendar storage is unavailable; try again later") from None


@app.get("/api/calendar/sources")
async def list_calendar_sources(user: TokenPayload = Depends(require_auth)):
    """Your calendars (at most 5): name, host, kind and last read; never the address."""
    from taqwim import service as taqwim

    return await _taqwim(lambda: asyncio.to_thread(taqwim.sources, user.user_id))


@app.post("/api/calendar/sources", status_code=201)
async def add_calendar_source(body: CalendarSourceIn, user: TokenPayload = Depends(require_auth)):
    """Add an ICS feed (read-only) or a CalDAV calendar: read once now, kept only if it
    can be read. The address and the CalDAV password are sealed."""
    from taqwim import service as taqwim

    return await _taqwim(
        lambda: taqwim.add_source(
            user.user_id, **body.model_dump(include={"kind", "url", "name", "username", "password"})
        )
    )


@app.post("/api/calendar/sources/{source_id}/refresh")
async def refresh_calendar_source(source_id: str, user: TokenPayload = Depends(require_auth)):
    """Read one of your calendars again now."""
    from taqwim import service as taqwim

    found = await _taqwim(lambda: taqwim.refresh_source(user.user_id, source_id))
    if found is None:
        raise HTTPException(404, "No such calendar of yours")
    return found


@app.delete("/api/calendar/sources/{source_id}")
async def delete_calendar_source(source_id: str, user: TokenPayload = Depends(require_auth)):
    """Remove one of your calendars and erase the events read from it."""
    from taqwim import service as taqwim

    found = await _taqwim(lambda: taqwim.remove_source(user.user_id, source_id))
    if found is None:
        raise HTTPException(404, "No such calendar of yours")
    return found


@app.get("/api/calendar/events")
async def list_calendar_events(
    start: str | None = Query(None, alias="from", max_length=40),
    end: str | None = Query(None, alias="to", max_length=40),
    tz: str | None = Query(None, max_length=64),
    user: TokenPayload = Depends(require_auth),
):
    """Your events of [from, to) (at most 90 days; a date alone is its midnight in
    ``tz``, else your place's zone), merged from every calendar, with each day's Hijri
    date and, where you set a place, its prayer times as quiet blocks."""
    from taqwim import service as taqwim

    async def call() -> dict:
        first, last, zone = taqwim.range_of(user.user_id, start, end, tz)
        found: dict = await taqwim.events(user.user_id, first, last, zone)
        return found

    return await _taqwim(call)


@app.delete("/api/calendar/events/{event_id}")
async def delete_calendar_event(event_id: str, user: TokenPayload = Depends(require_auth)):
    """Remove an event from MIZAN's own calendar (a feed's events change at their source)."""
    from taqwim import service as taqwim

    if not await _taqwim(lambda: taqwim.remove_local_event(user.user_id, event_id)):
        raise HTTPException(404, "No such event in your MIZAN calendar")
    return {"id": event_id, "removed": True}


@app.get("/api/todos")
async def list_todos(
    done: bool | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: TokenPayload = Depends(require_auth),
):
    """Your to-dos: open ones first, then by due date (none last)."""
    from taqwim import service as taqwim

    return await _taqwim(
        lambda: asyncio.to_thread(taqwim.list_todos, user.user_id, done, limit, offset)
    )


@app.post("/api/todos", status_code=201)
async def add_todo(body: TodoIn, user: TokenPayload = Depends(require_auth)):
    """Add a to-do. ``due`` is a date or a time with its offset; ``remind`` makes a
    Muraqabah reminder holding only the title (09:00 your time for a date)."""
    from taqwim import service as taqwim

    return await _taqwim(
        lambda: asyncio.to_thread(
            lambda: taqwim.add_todo(
                user.user_id,
                title=body.title,
                notes=body.notes,
                due=body.due,
                remind=body.remind,
                tz=body.tz,
            )  # fmt: skip
        )
    )


@app.patch("/api/todos/{todo_id}")
async def update_todo(todo_id: str, body: TodoPatch, user: TokenPayload = Depends(require_auth)):
    """Change a to-do of yours; send ``due: null`` to clear its due date."""
    from taqwim import service as taqwim

    changes = {
        key: getattr(body, key)
        for key in body.model_fields_set
        if getattr(body, key) is not None or key == "due"
    }
    found = await _taqwim(
        lambda: asyncio.to_thread(taqwim.update_todo, user.user_id, todo_id, changes)
    )
    if found is None:
        raise HTTPException(404, "No such to-do of yours")
    return found


@app.delete("/api/todos/{todo_id}")
async def delete_todo(todo_id: str, user: TokenPayload = Depends(require_auth)):
    """Delete a to-do of yours and its reminder."""
    from taqwim import service as taqwim

    found = await _taqwim(lambda: asyncio.to_thread(taqwim.remove_todo, user.user_id, todo_id))
    if found is None:
        raise HTTPException(404, "No such to-do of yours")
    return {"id": todo_id, **found}


# === WRITING (docs/writing.md) ===
# A person's own documents in Markdown. No route logs a document's words (D-0051):
# failures are logged by their class only.


class WritingCreate(BaseModel):
    title: str = Field("", max_length=200)
    markdown: str = Field("", max_length=1_000_000)


class WritingChange(BaseModel):
    title: str | None = Field(None, max_length=200)
    markdown: str | None = Field(None, max_length=1_000_000)


class WritingAssist(BaseModel):
    action: Literal["continue", "rewrite", "shorten", "explain", "cite"]
    selection: str = Field(..., min_length=1, max_length=8_000)
    before: str = Field("", max_length=2_000)
    after: str = Field("", max_length=2_000)


class WritingAyah(BaseModel):
    ref: str = Field(..., min_length=1, max_length=200)


class WritingFromChat(BaseModel):
    chat_id: str = Field(..., min_length=1, max_length=100)
    message_id: str = Field(..., min_length=1, max_length=200)


def _writing_error(status: int, code: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message, **extra})


async def _writing(work: Any, *args: Any, **kwargs: Any) -> Any:
    """A Writing store call off the event loop, its refusals as clear HTTP errors."""
    from writing import store as writing

    try:
        return await asyncio.to_thread(work, *args, **kwargs)
    except writing.Unavailable as exc:
        logger.warning("[WRITING] store unavailable: %s", exc)
        raise _writing_error(
            503,
            "store_unavailable",
            "Your documents cannot be read or saved on this server right now "
            "(its data folder is not writable). Nothing was changed.",
        ) from None
    except writing.TooLarge as exc:
        raise _writing_error(413, "too_large", str(exc)) from None
    except writing.Full as exc:
        raise _writing_error(409, "document_limit", str(exc)) from None
    except writing.Stale as exc:
        raise _writing_error(
            409,
            "edited_elsewhere",
            "This document was changed elsewhere since you opened it: reload it, or keep "
            "yours by saving again over the newer text.",
            updated=exc.current["updated"],
        ) from None


async def _own_writing(owner: str, doc_id: str) -> dict:
    from writing import store as writing

    found: dict | None = await _writing(writing.get, owner, doc_id)
    if found is None:
        raise HTTPException(404, "No such document of yours")
    return found


@app.get("/api/files")
async def list_files(
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0, le=5000),
    user: TokenPayload = Depends(require_auth),
):
    """Your files, newest first: what your agents made in your chats (artifacts, with
    their versions) and the documents you saved (Writing). Each names the chat it came
    from and whether that chat can still be opened; read one through
    ``GET /api/artifacts/{id}`` or ``GET /api/writing/{id}``."""
    from api import artifacts as artifact_store
    from api import files
    from writing import store as writing

    owner, wanted = user.user_id, offset + limit + 1
    made = await asyncio.to_thread(artifact_store.list_artifacts, user_id=owner, limit=wanted)

    def saved() -> list[dict]:
        rows: list[dict] = []
        while len(rows) < wanted:
            page = writing.listing(owner, limit=200, offset=len(rows), sources=True)
            rows += page["documents"]
            if len(rows) >= page["total"] or not page["documents"]:
                break
        return rows

    documents_unavailable = False
    try:
        documents = await asyncio.to_thread(saved)
    except writing.Unavailable as exc:
        # The artifacts are still worth listing; the page says the rest is missing.
        logger.warning("[FILES] documents unavailable: %s", exc)
        documents, documents_unavailable = [], True
    page, next_offset = files.merge(made, documents, limit=limit, offset=offset)
    owners = {
        chat: await memory.session_owner(chat) for chat in {i["chat_id"] for i in page} if chat
    }
    for item in page:
        item["chat_open"] = bool(item["chat_id"]) and owners.get(item["chat_id"]) == owner
    return {
        "files": page,
        "limit": limit,
        "offset": offset,
        "next_offset": next_offset,
        **({"documents_unavailable": True} if documents_unavailable else {}),
    }


@app.get("/api/writing")
async def list_writing(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: TokenPayload = Depends(require_auth),
):
    """Your documents, last changed first: id, title and when each was changed."""
    from writing import store as writing

    return await _writing(writing.listing, user.user_id, limit=limit, offset=offset)


@app.post("/api/writing")
async def create_writing(req: WritingCreate, user: TokenPayload = Depends(require_auth)):
    """Make a new document (Markdown, 1 MB at most; 500 documents a person)."""
    from writing import store as writing

    return await _writing(writing.create, user.user_id, title=req.title, markdown=req.markdown)


@app.post("/api/writing/from-chat")
async def writing_from_chat(req: WritingFromChat, user: TokenPayload = Depends(require_auth)):
    """Save one of MIZAN's answers in your own chat as a new document: its words, the
    sources its research read, the sources asked about its claims, Sidq's checks and
    each claim's Isnad grade."""
    from writing import chat as writing_chat
    from writing import store as writing

    # Your own chat only: an administrator does not adopt an unowned chat this way.
    if not await memory.authorize_session(req.chat_id, user.user_id):
        raise HTTPException(404, "No such chat of yours")
    messages = await memory.get_messages(req.chat_id, limit=None)
    try:
        found = writing_chat.document(messages, req.message_id)
    except writing_chat.NotAnAnswer:
        raise _writing_error(
            422, "not_an_answer", "Choose one of MIZAN's answers to save as a document"
        ) from None
    if found is None:
        raise HTTPException(404, "No such message in that chat")
    title, markdown = found
    return await _writing(
        writing.create,
        user.user_id,
        title=title,
        markdown=markdown,
        source={"chat_id": req.chat_id, "message_id": req.message_id},
    )


@app.post("/api/writing/insert/quran")
async def writing_insert_ayah(req: WritingAyah, user: TokenPayload = Depends(require_auth)):
    """An ayah to insert into a document, quoted exactly from MIZAN's Quran source with
    its reference and translation. No model is asked."""
    from tadbir import quran
    from writing import assist

    try:
        return await assist.ayah(req.ref)
    except assist.NotAReference:
        raise _writing_error(
            422,
            "not_a_reference",
            "Name a surah and ayah, such as 2:255 or Surah Al-Ikhlas 112:1",
        ) from None
    except quran.QuranUnavailable:
        raise _writing_error(
            503, "quran_unavailable", "MIZAN's Quran source cannot be reached; try again soon"
        ) from None


@app.get("/api/writing/{doc_id}")
async def get_writing(doc_id: str, user: TokenPayload = Depends(require_auth)):
    """One of your documents with its Markdown."""
    return await _own_writing(user.user_id, doc_id)


@app.patch("/api/writing/{doc_id}")
async def change_writing(
    doc_id: str,
    req: WritingChange,
    if_match: str | None = Header(None),
    user: TokenPayload = Depends(require_auth),
):
    """Save a document's title or text. ``If-Match`` must hold the ``updated`` you
    read: when the document changed since, nothing is saved (409 ``edited_elsewhere``)."""
    from writing import store as writing

    expected = (if_match or "").strip().removeprefix("W/").strip('"')
    if not expected:
        raise _writing_error(
            428, "if_match_required", "Send If-Match with the document's updated time"
        )
    saved = await _writing(
        writing.update,
        user.user_id,
        doc_id,
        expected=expected,
        title=req.title,
        markdown=req.markdown,
    )
    if saved is None:
        raise HTTPException(404, "No such document of yours")
    return saved


@app.delete("/api/writing/{doc_id}")
async def delete_writing(doc_id: str, user: TokenPayload = Depends(require_auth)):
    """Delete a document and its versions."""
    from writing import store as writing

    if not await _writing(writing.delete, user.user_id, doc_id):
        raise HTTPException(404, "No such document of yours")
    return {"removed": True}


@app.get("/api/writing/{doc_id}/versions")
async def writing_versions(doc_id: str, user: TokenPayload = Depends(require_auth)):
    """A document's earlier texts, newest first (the last 50)."""
    from writing import store as writing

    found = await _writing(writing.versions, user.user_id, doc_id)
    if found is None:
        raise HTTPException(404, "No such document of yours")
    return {"versions": found}


@app.post("/api/writing/{doc_id}/versions/{version_id}/restore")
async def restore_writing(doc_id: str, version_id: str, user: TokenPayload = Depends(require_auth)):
    """Make an earlier text the document's text again; the current text is kept as a
    version first."""
    from writing import store as writing

    restored = await _writing(writing.restore, user.user_id, doc_id, version_id)
    if restored is None:
        raise HTTPException(404, "No such document or version of yours")
    return restored


@app.get("/api/writing/{doc_id}/export")
async def export_writing(
    doc_id: str,
    format: Literal["md", "html"] = Query("md"),
    user: TokenPayload = Depends(require_auth),
):
    """Download a document: its Markdown as stored, or HTML from it with every script,
    style, event attribute and non-web link removed."""
    from writing import export

    doc = await _own_writing(user.user_id, doc_id)
    headers = {
        "Content-Disposition": export.filename(doc["title"], format),
        "X-Content-Type-Options": "nosniff",
    }
    if format == "md":
        return Response(doc["markdown"], media_type="text/markdown; charset=utf-8", headers=headers)
    page = await asyncio.to_thread(export.html, doc["title"], doc["markdown"])
    return Response(
        page,
        media_type="text/html; charset=utf-8",
        headers={**headers, "Content-Security-Policy": "default-src 'none'; img-src https: http:"},
    )


@app.post("/api/writing/{doc_id}/assist")
async def writing_assist(
    doc_id: str, req: WritingAssist, user: TokenPayload = Depends(require_auth)
):
    """A suggestion for the selected passage of your document: continue, rewrite,
    shorten or explain it (one model call, its words checked by Amanah and Sidq), or
    cite (MIZAN's sources, no model). The document itself is never changed."""
    from api.iqtisad import BudgetExhausted
    from tadbir.lisan import Lisan, LisanUnavailable
    from writing import assist

    await _own_writing(user.user_id, doc_id)
    key = f"user:{user.user_id}"
    if not _chat_messages.check(key):
        raise HTTPException(429, "Too many requests; wait a moment",
                            headers=_rate_headers(_chat_messages, key))  # fmt: skip
    template = await _default_agent_for(user.user_id)
    agent = await chat_agent_for(user, template) if template is not None else None
    if agent is None:
        raise _writing_error(503, "no_agent", "No agent is set up to answer you yet")
    binding = bind_principal(user)
    try:
        with await owner_consent(user.user_id):
            if req.action == "cite":
                return await assist.cite(
                    req.selection, store=getattr(agent, "adaptive", None), user_id=user.user_id
                )
            return await assist.suggest(
                Lisan(agent), req.action, req.selection, req.before, req.after
            )
    except LisanUnavailable as exc:
        budget = exc.__cause__
        if isinstance(budget, BudgetExhausted):
            raise _writing_error(
                402, "budget_exhausted", _budget_message(budget.public()), budget=budget.public()
            ) from None
        raise _writing_error(
            503, "model_unavailable", f"The language model could not answer: {exc}"
        ) from None
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - the class only: the words are the person's
        logger.warning("[WRITING] %s failed for %s: %s", req.action, doc_id, type(exc).__name__)
        raise _writing_error(
            502, "assist_failed", "MIZAN could not make a suggestion; try again"
        ) from None
    finally:
        reset_principal(binding)


# ── Inbox: each person's own mail (docs/inbox.md) ─────────────────────────────
# Read-only IMAP, triage by MIZAN's own classifier, a summary or draft by one fenced
# model call, and sending only by the person's own click (``send_inbox_draft``). No
# agent tool, watcher or channel imports the Inbox: these routes are its only door.


class InboxAccountRequest(BaseModel):
    address: str = Field(..., min_length=3, max_length=254)
    username: str = Field("", max_length=254)
    imap_host: str = Field(..., min_length=1, max_length=260)
    imap_port: int = 993
    smtp_host: str = Field(..., min_length=1, max_length=260)
    smtp_port: int = 465
    app_password: str = Field(..., min_length=1, max_length=256)


class InboxSettingsRequest(BaseModel):
    poll: bool


class InboxRelabelRequest(BaseModel):
    triage: str = Field(..., min_length=1, max_length=20)


class InboxDraftRequest(BaseModel):
    instructions: str = Field("", max_length=2000)


class InboxDraftEdit(BaseModel):
    subject: str | None = Field(None, max_length=300)
    body: str | None = Field(None, max_length=20_000)


class InboxSendRequest(BaseModel):
    confirm_to: str = Field(..., min_length=3, max_length=254)
    # The person checked their Sent folder after an uncertain send.
    again: bool = False


class InboxRemindRequest(BaseModel):
    when: str = Field(..., min_length=10, max_length=40)


async def _inbox(awaitable: Any) -> Any:
    """An Inbox call, its typed error as the HTTP error (never a 500 for bad input)."""
    from inbox.errors import InboxError

    try:
        return await awaitable
    except InboxError as exc:
        raise HTTPException(exc.status, exc.detail()) from None


def _inbox_rate(user: TokenPayload) -> None:
    key = f"user:{user.user_id}"
    if not _chat_messages.check(key):
        raise HTTPException(429, "Too many requests; wait a moment",
                            headers=_rate_headers(_chat_messages, key))  # fmt: skip


def _inbox_ask(user: TokenPayload):
    """The person's own default agent's model, asked as them (their budget)."""
    from inbox.errors import InboxError
    from tadbir.lisan import Lisan

    async def ask(system: str, text: str, tokens: int, task: str) -> str:
        template = await _default_agent_for(user.user_id)
        if template is None:
            raise InboxError("no_agent")
        agent = await chat_agent_for(user, template)
        binding = bind_principal(user)
        try:
            return str(await Lisan(agent).ask(system, text, tokens, task=task))
        finally:
            reset_principal(binding)

    return ask


@app.get("/api/inbox/accounts")
async def list_inbox_accounts(user: TokenPayload = Depends(require_auth)):
    """Your mail accounts (never their passwords)."""
    from inbox import service as inbox_service

    return {"accounts": await _inbox(inbox_service.list_accounts(user.user_id))}


@app.post("/api/inbox/accounts")
async def add_inbox_account(req: InboxAccountRequest, user: TokenPayload = Depends(require_auth)):
    """Add a mail account (TLS only); saved only after its login worked (≤ 20 s)."""
    from inbox import service as inbox_service

    _inbox_rate(user)
    account = await _inbox(inbox_service.add_account(user.user_id, req.model_dump()))
    return {"account": account}


@app.delete("/api/inbox/accounts/{account_id}")
async def delete_inbox_account(account_id: str, user: TokenPayload = Depends(require_auth)):
    """Remove an account with every message, draft, label and reminder it had."""
    from inbox import service as inbox_service

    return {"removed": await _inbox(inbox_service.remove_account(user.user_id, account_id))}


@app.post("/api/inbox/accounts/{account_id}/refresh")
async def refresh_inbox_account(account_id: str, user: TokenPayload = Depends(require_auth)):
    """Read the account's newest mail now (read-only; at most 50 per refresh)."""
    from inbox import service as inbox_service

    _inbox_rate(user)
    return await _inbox(inbox_service.refresh(user.user_id, account_id))


@app.get("/api/inbox/settings")
async def get_inbox_settings(user: TokenPayload = Depends(require_auth)):
    """Whether MIZAN reads your accounts every 10 minutes (off until you turn it on)."""
    from inbox import service as inbox_service

    return await _inbox(inbox_service.get_settings(user.user_id))


@app.put("/api/inbox/settings")
async def put_inbox_settings(req: InboxSettingsRequest, user: TokenPayload = Depends(require_auth)):
    """Turn reading your accounts every 10 minutes on or off."""
    from inbox import service as inbox_service

    return await _inbox(inbox_service.put_settings(user.user_id, poll=req.poll))


@app.get("/api/inbox/messages")
async def list_inbox_messages(
    account: str = Query("", max_length=64),
    triage: str = Query("", max_length=20),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=1_000_000),
    user: TokenPayload = Depends(require_auth),
):
    """Your messages, newest first (envelope, snippet and triage; never a body)."""
    from inbox import service as inbox_service

    return await _inbox(
        inbox_service.list_messages(
            user.user_id, account_id=account, label=triage, limit=limit, offset=offset
        )
    )


@app.get("/api/inbox/messages/{message_id}")
async def get_inbox_message(message_id: str, user: TokenPayload = Depends(require_auth)):
    """One of your messages as kept (envelope, snippet, triage, summary; never a body)."""
    from inbox import service as inbox_service

    return await _inbox(inbox_service.get_message(user.user_id, message_id))


@app.get("/api/inbox/messages/{message_id}/body")
async def open_inbox_message(message_id: str, user: TokenPayload = Depends(require_auth)):
    """The message's text, read from your server now and kept nowhere."""
    from inbox import service as inbox_service

    _inbox_rate(user)
    return await _inbox(inbox_service.open_message(user.user_id, message_id))


@app.patch("/api/inbox/messages/{message_id}")
async def relabel_inbox_message(
    message_id: str, req: InboxRelabelRequest, user: TokenPayload = Depends(require_auth)
):
    """Your own triage label; MIZAN reads your later mail the same way (if you let it learn)."""
    from inbox import service as inbox_service
    from memory import stateless

    with await owner_consent(user.user_id):
        learn = stateless.learns()
    return await _inbox(inbox_service.relabel(user.user_id, message_id, req.triage, learn=learn))


@app.post("/api/inbox/messages/{message_id}/summary")
async def summarize_inbox_message(message_id: str, user: TokenPayload = Depends(require_auth)):
    """A short summary by one model call; the mail is fenced as data and no tool is offered."""
    from inbox import service as inbox_service

    _inbox_rate(user)
    return await _inbox(inbox_service.summarize(user.user_id, message_id, _inbox_ask(user)))


@app.post("/api/inbox/messages/{message_id}/draft")
async def draft_inbox_reply(
    message_id: str, req: InboxDraftRequest, user: TokenPayload = Depends(require_auth)
):
    """A reply draft by one model call, kept for you to edit; nothing is sent."""
    from inbox import service as inbox_service

    _inbox_rate(user)
    return await _inbox(
        inbox_service.draft(user.user_id, message_id, req.instructions, _inbox_ask(user))
    )


@app.post("/api/inbox/messages/{message_id}/remind")
async def remind_inbox_message(
    message_id: str, req: InboxRemindRequest, user: TokenPayload = Depends(require_auth)
):
    """A one-time reminder (a Muraqabah watcher) that names the subject only."""
    from inbox import service as inbox_service

    watcher = await _inbox(inbox_service.remind(user.user_id, message_id, req.when))
    return {"watcher": watcher}


@app.get("/api/inbox/drafts")
async def list_inbox_drafts(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=1_000_000),
    user: TokenPayload = Depends(require_auth),
):
    """Your reply drafts, latest first."""
    from inbox import service as inbox_service

    return await _inbox(inbox_service.list_drafts(user.user_id, limit=limit, offset=offset))


@app.get("/api/inbox/drafts/{draft_id}")
async def get_inbox_draft(draft_id: str, user: TokenPayload = Depends(require_auth)):
    """One of your drafts with its status (draft, sending, sent, failed, uncertain)."""
    from inbox import service as inbox_service

    return await _inbox(inbox_service.get_draft(user.user_id, draft_id))


@app.patch("/api/inbox/drafts/{draft_id}")
async def edit_inbox_draft(
    draft_id: str, req: InboxDraftEdit, user: TokenPayload = Depends(require_auth)
):
    """Edit a draft's subject or words (not once it is sent)."""
    from inbox import service as inbox_service

    return await _inbox(
        inbox_service.edit_draft(user.user_id, draft_id, subject=req.subject, body=req.body)
    )


@app.delete("/api/inbox/drafts/{draft_id}")
async def delete_inbox_draft(draft_id: str, user: TokenPayload = Depends(require_auth)):
    """Delete a draft (a sent one too: the mail itself is on your server)."""
    from inbox import service as inbox_service

    await _inbox(inbox_service.delete_draft(user.user_id, draft_id))
    return {"id": draft_id, "removed": True}


@app.post("/api/inbox/drafts/{draft_id}/send")
async def send_inbox_draft(
    draft_id: str, req: InboxSendRequest, user: TokenPayload = Depends(require_auth)
):
    """Send a draft, once, to the recipient you confirm: only from a signed-in session
    (an API key, a watcher or a queued task cannot), with a Sakk receipt of digests."""
    from inbox import service as inbox_service

    _inbox_rate(user)
    sent = await _inbox(inbox_service.send_draft(user, draft_id, req.confirm_to, again=req.again))
    return {"draft": sent}


@app.post("/api/upload")
async def upload_file(
    file: UploadFile,
    user: TokenPayload | None = Depends(get_current_user),
) -> dict:
    """Accept file uploads (PDF, images, docs) for processing."""
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in _ALLOWED_UPLOAD_SUFFIXES:
        raise HTTPException(
            400, f"Unsupported file type '{suffix}'. Allowed: {sorted(_ALLOWED_UPLOAD_SUFFIXES)}"
        )

    content = await file.read()
    if len(content) > _MAX_UPLOAD_BYTES:
        raise HTTPException(400, "File too large. Maximum 20 MB.")

    upload_dir = Path(os.getenv("UPLOAD_DIR", "/data/uploads"))
    upload_dir.mkdir(parents=True, exist_ok=True)

    file_id = str(uuid.uuid4())
    dest = upload_dir / f"{file_id}{suffix}"
    dest.write_bytes(content)

    wali.audit.log(
        "file_uploaded", {"file_id": file_id, "filename": file.filename, "size": len(content)}
    )
    return {"file_id": file_id, "filename": file.filename, "size": len(content), "path": str(dest)}


# === PROVIDERS (Ruh al-Ilm - روح العلم) ===


class ModelChoice(BaseModel):
    id: str
    name: str
    provider: str
    provider_name: str
    input_per_million: float | None
    output_per_million: float | None
    context: int
    vision: bool
    default: bool


class ModelChoices(BaseModel):
    default: str
    total: int
    limit: int
    offset: int
    models: list[ModelChoice]


@app.get("/api/models", response_model=ModelChoices)
async def list_model_choices(
    search: str = Query("", max_length=100),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """The models a person may pick for a chat: those of providers configured here,
    from their live lists, with price per million tokens (null when unknown)."""
    from api import model_choice

    rows = model_choice.search(await model_choice.available(), search)
    return {
        "default": str(get_provider_status().get("default_model") or ""),
        "total": len(rows),
        "limit": limit,
        "offset": offset,
        "models": rows[offset : offset + limit],
    }


@app.get("/api/providers")
async def list_providers(user: TokenPayload = Depends(require_auth)):
    """
    List all LLM providers with their status, models, and configuration.
    Inspired by OpenClaw's multi-provider architecture. A local server's address
    (``base_url``) is the server's network and shown to administrators only.
    """
    status = get_provider_status()
    if user.has_role("admin"):
        return status
    return {
        **status,
        "providers": [
            {key: value for key, value in provider.items() if key != "base_url"}
            for provider in status.get("providers", [])
        ],
    }


@app.get("/api/providers/{provider_name}/models")
async def list_provider_models(
    provider_name: str,
    limit: int = 50,
    offset: int = 0,
    search: str = "",
    free_only: bool = False,
):
    """
    List available models for a specific provider.
    For OpenRouter: fetches the live catalog with search/filter/pagination.
    For Ollama: fetches locally installed models.
    """
    if provider_name == "openrouter":
        result = await fetch_openrouter_models(
            limit=limit,
            offset=offset,
            search=search,
            free_only=free_only,
        )
        return {"provider": "openrouter", **result}
    elif provider_name == "ollama":
        models = await fetch_ollama_models()
        return {"provider": "ollama", "models": models}
    elif provider_name in COMPATIBLE_ENDPOINTS:
        # xAI (Grok) and Meta (Muse Spark): the provider's own live list.
        models = await fetch_compatible_models(provider_name)
        if search:
            needle = search.lower()
            models = [m for m in models if needle in f"{m['id']} {m['name']}".lower()]
        return {
            "provider": provider_name,
            "models": models[offset : offset + limit],
            "total": len(models),
        }
    else:
        from providers import PROVIDER_MODELS

        return {
            "provider": provider_name,
            "models": next(
                (
                    p["models"]
                    for p in get_provider_status()["providers"]
                    if p["name"] == provider_name
                ),
                PROVIDER_MODELS.get(provider_name, []),
            ),
        }


@app.get("/api/providers/{provider_name}/health")
async def provider_health(provider_name: str, user: TokenPayload = Depends(require_auth)):
    """
    Health check for a specific provider.
    Verifies API keys are valid and the provider is reachable. Anyone who is not an
    administrator reads only whether it is healthy: the rest (the account's spend
    and limit, a failure's text, an endpoint) is the server's.
    """
    result = await check_provider_health(provider_name)
    if user.has_role("admin"):
        return result
    return {
        "provider": result.get("provider", provider_name),
        "healthy": bool(result.get("healthy")),
    }


class ProviderSwitchRequest(BaseModel):
    provider: str = Field(..., pattern=AGENT_PROVIDER_PATTERN)
    model: str = Field(..., min_length=1, max_length=200)


@app.post("/api/providers/switch")
async def switch_provider(
    req: ProviderSwitchRequest, user: TokenPayload | None = Depends(get_current_user)
):
    """
    Switch the default LLM provider and model: every agent that follows the default
    moves; an agent given its own provider and model keeps them.
    Persists choice to database so it survives restarts.
    """
    provider = create_provider(provider=req.provider, model=req.model)
    if not provider:
        raise HTTPException(400, f"Cannot initialize provider '{req.provider}'. Check API key.")
    return await _switch_all_agents(provider, req.model, req.provider)


async def _switch_all_agents(provider: Any, model: str, requested: str = "") -> dict:
    """Give every agent this provider/model and remember it across restarts."""
    provider_name = str(getattr(provider, "provider_name", requested) or requested)
    model = normalize_model_for_provider(model, provider_name)

    # Move every agent that follows the default; an agent given its own provider and
    # model (provider_override) keeps them.
    switched = 0
    for agent in active_agents.values():
        if isinstance(getattr(agent, "config", {}).get("provider_override"), dict):
            continue
        async with agent_settings_lock(agent):
            agent.ai_client = provider
            agent.ai_model = model
            agent._config_revision = getattr(agent, "_config_revision", 0) + 1
            if hasattr(agent, "config"):
                agent.config["model"] = model
        switched += 1

    set_active_state(provider_name, model)

    # Persist to DB so choice survives restart
    await memory.set_preference("active_provider", provider_name)
    await memory.set_preference("active_model", model)

    await manager.broadcast(
        {
            "type": "provider_switched",
            "provider": provider_name,
            "model": model,
            "agents_updated": switched,
        }
    )

    wali.audit.log("provider_switched", {"provider": provider_name, "model": model})
    await event_bus.emit("provider.switched", {"provider": provider_name, "model": model})
    return {
        "provider": provider_name,
        "model": model,
        "agents_updated": switched,
    }


# === ADMIN RUNTIME SETTINGS ===


class RuntimeSettingsUpdate(BaseModel):
    # A value of null resets that setting to the server's own environment value.
    values: dict[str, Any] = Field(default_factory=dict, max_length=80)


async def _apply_provider_settings(model_changed: bool) -> str:
    """Rebuild the active model after a provider, model or API key change."""
    if model_changed:
        name = os.getenv("LLM_PROVIDER", "auto").strip().lower()
        model = os.getenv("DEFAULT_MODEL", "").strip()
    else:
        status = get_provider_status()
        name, model = str(status.get("active") or ""), str(status.get("default_model") or "")
    provider = create_provider(provider=None if name in {"", "auto"} else name, model=model or None)
    if provider is None:
        raise HTTPException(
            400, "No model provider can start with these settings; check the API key"
        )
    model = model or get_default_model(provider.provider_name)
    result = await _switch_all_agents(provider, model)
    return f"Agents now use {result['provider']} / {result['model']}."


@app.get("/api/settings/runtime")
async def runtime_settings_view(user: TokenPayload = Depends(require_auth)):
    """Every operator setting with its current value (secrets are never returned)."""
    if not user.has_role("admin"):
        raise HTTPException(403, "Administrator role required")
    return runtime_settings.public_view()


@app.put("/api/settings/runtime")
async def runtime_settings_update(
    req: RuntimeSettingsUpdate, user: TokenPayload = Depends(require_auth)
):
    if not user.has_role("admin"):
        raise HTTPException(403, "Administrator role required")
    try:
        change = runtime_settings.update(req.values, user.username or user.user_id)
    except KeyError as exc:
        raise HTTPException(422, f"Unknown setting: {exc.args[0]}") from None
    except ValueError as exc:
        try:
            errors = json.loads(str(exc))
        except ValueError:
            errors = {"_": str(exc)}
        raise HTTPException(422, {"message": "Some values are invalid", "errors": errors}) from None
    notes: list[str] = []
    if change.provider_changed:
        try:
            notes.append(await _apply_provider_settings(change.model_changed))
        except HTTPException as exc:
            notes.append(f"Saved, but the model could not start yet: {exc.detail}")
    if change.restart_required:
        notes.append("Restart the backend to apply: " + ", ".join(change.restart_required))
    wali.audit.log("runtime_settings_updated", {"keys": change.applied, "by": user.user_id})
    view = runtime_settings.public_view()
    return {**view, "applied": change.applied, "notes": notes}


# === COOKBOOK: which local models this server can run (docs/cookbook.md) ===

_COOKBOOK_USE_CASES = r"^(general|coding|reasoning|chat|multimodal|embedding)$"


@app.get("/api/cookbook")
async def cookbook_view(
    use_case: str | None = Query(default=None, pattern=_COOKBOOK_USE_CASES),
    fresh: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    user: TokenPayload = Depends(require_auth),
):
    """This server's memory and GPUs, the engine that judged them (llmfit when installed,
    else MIZAN's estimate) and the models that fit, best run mode first. Administrators."""
    _require_admin(user)
    from cookbook.recommend import cookbook

    result = await cookbook(use_case, fresh, limit)
    return {**result, "pull": {"available": bool(os.getenv("OLLAMA_URL", "").strip())}}


class CookbookPull(BaseModel):
    # An Ollama model tag (cookbook.recommend.OLLAMA_TAG); it goes into an HTTP body only.
    tag: str = Field(
        ..., max_length=182, pattern=r"^[a-z0-9][a-z0-9._/-]{0,120}(:[A-Za-z0-9._-]{1,60})?$"
    )


@app.post("/api/cookbook/pull", response_class=StreamingResponse)
async def cookbook_pull(req: CookbookPull, user: TokenPayload = Depends(require_auth)):
    """Ask the configured Ollama to pull a model, streaming its progress as server-sent
    events (progress, then done or error). The one thing the Cookbook does beyond
    showing commands; administrators only, and a Sakk receipt names the tag."""
    import re

    import httpx

    _require_admin(user)
    base = os.getenv("OLLAMA_URL", "").strip().rstrip("/")
    if not base or not re.fullmatch(r"https?://[^\s/$.?#][^\s]*", base):
        raise HTTPException(409, "Set OLLAMA_URL to the Ollama server first")

    from api.qwen3 import _sse_frame
    from cookbook import pull
    from security import sakk

    sakk.record(
        user.user_id,
        "system",
        {"action": "ollama_pull", "tag": req.tag},
        f"Ollama pull · {req.tag}",
        keyed=("tag",),
    )

    async def progress() -> AsyncIterator[str]:
        outcome = "incomplete"
        try:
            timeout = httpx.Timeout(30.0, read=600.0)
            async with (
                httpx.AsyncClient(timeout=timeout) as client,
                client.stream(
                    "POST",
                    f"{base}/api/pull",
                    json={"model": req.tag, "stream": True},
                    headers={"Accept-Encoding": "identity"},
                ) as response,
            ):
                if response.status_code != 200:
                    yield _sse_frame(
                        "error", {"message": f"Ollama answered {response.status_code}"}
                    )
                    return
                encoding = response.headers.get("content-encoding", "").strip().lower()
                if encoding not in ("", "identity"):
                    # Expanded, a small compressed answer could be far past any bound.
                    yield _sse_frame("error", {"message": "Ollama answered compressed; stopped"})
                    return
                # Bytes split by MIZAN (identity: nothing is expanded), at most 8 KB a line,
                # every read before one deadline: a client's own line reader would hold a
                # line with no end in memory.
                async for line in pull.lines(response.aiter_bytes(), seconds=pull.PULL_SECONDS):
                    try:
                        item = json.loads(line)
                    except (ValueError, RecursionError):
                        continue
                    if not isinstance(item, dict):
                        continue
                    if item.get("error"):
                        yield _sse_frame("error", {"message": str(item["error"])[:300]})
                        return
                    step: dict[str, Any] = {"status": str(item.get("status") or "")[:200]}
                    for key in ("total", "completed"):
                        if isinstance(item.get(key), int):
                            step[key] = item[key]
                    if step["status"] == "success":
                        outcome = "success"
                    yield _sse_frame("progress", step)
        except pull.LineTooLong:
            yield _sse_frame(
                "error",
                {"message": f"Ollama sent a line over {pull.LINE_BYTES // 1024} KB; stopped"},
            )
            return
        except TimeoutError:
            hours = pull.PULL_SECONDS / 3600
            yield _sse_frame("error", {"message": f"Stopped waiting after {hours:g} h"})
            return
        except httpx.HTTPError as exc:
            yield _sse_frame(
                "error", {"message": f"Ollama could not be reached ({type(exc).__name__})"}
            )
            return
        yield _sse_frame("done", {"status": outcome})

    return StreamingResponse(
        progress(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# === HARNESS PROFILES PER MODEL (docs/harness.md, Profiles per model) ===


class HarnessProfilesView(BaseModel):
    profiles: list[dict[str, Any]]
    readable: bool
    error: str | None = None
    # What an editor may offer: the harness toggles a profile may name, and the levels
    # its effort and sandwich take.
    settings: list[str] = Field(default_factory=list)
    levels: list[str] = Field(default_factory=list)
    # After a save that replaced an unreadable file: the name it was kept under.
    backup: str | None = None


class HarnessProfilesReplace(HarnessProfilesRegistry):
    # Replace a file that could not be read; it is kept as a dated backup first.
    replace_unreadable: bool = False


def _harness_profiles_view(backup: str | None = None) -> HarnessProfilesView:
    from typing import get_args

    from agents import harness, harness_profiles

    loaded = harness_profiles.load()
    return HarnessProfilesView(
        profiles=[harness_profiles.public(profile) for profile in loaded.profiles],
        readable=loaded.error is None,
        error=loaded.error,
        settings=list(harness.SETTINGS),
        levels=list(get_args(harness_profiles.Level)),
        backup=backup,
    )


@app.get("/api/harness/profiles", response_model=HarnessProfilesView)
async def harness_profiles_list(user: TokenPayload = Depends(require_auth)):
    """Every harness profile in the order runs try them, each with its digest."""
    _require_admin(user)
    return _harness_profiles_view()


@app.put("/api/harness/profiles", response_model=HarnessProfilesView)
async def harness_profiles_replace(
    req: HarnessProfilesReplace, user: TokenPayload = Depends(require_auth)
):
    """Replace every profile (the list is the order they are tried in). A file that
    could not be read is replaced only with ``replace_unreadable``, after it is kept
    as a dated backup; otherwise 409 ``profiles_unreadable`` and nothing changes."""
    _require_admin(user)
    from agents import harness_profiles

    try:
        backup = await asyncio.to_thread(
            harness_profiles.save,
            list(req.profiles),
            user.username or user.user_id,
            replace_unreadable=req.replace_unreadable,
        )
    except harness_profiles.Unreadable as exc:
        message = (
            f"{exc.reason}. Nothing was saved; fix the file, or send replace_unreadable "
            "to replace it (it is kept as a dated backup)"
        )
        raise HTTPException(409, {"code": "profiles_unreadable", "message": message}) from None
    except OSError as exc:
        raise HTTPException(503, "The profiles could not be saved on this server") from exc
    wali.audit.log(
        "harness_profiles_updated",
        {"count": len(req.profiles), "by": user.user_id, "kept_unreadable": backup},
    )
    return _harness_profiles_view(backup)


# === OWN ARCHITECTURE AND EXPLICIT TEACHER SUPPORT ===


@app.get("/api/owned/learning")
async def owned_learning_status():
    from mizan_owned.learning_service import learning_service

    return await learning_service.snapshot()


@app.post("/api/owned/learning/run", status_code=202)
async def owned_learning_run(req: LearningRunRequest, user: TokenPayload = Depends(require_auth)):
    from mizan_owned.learning_cycle import LearningBusy
    from mizan_owned.learning_service import learning_service

    try:
        job = await learning_service.start_cycle(req.bundle_id, requested_by=user.user_id)
    except LearningBusy as exc:
        raise HTTPException(409, "A learning cycle is already running") from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(
            422, "An approved, unprocessed local learning bundle is required"
        ) from exc
    wali.audit.log(
        "owned_learning_requested", {"user_id": user.user_id, "bundle_id": req.bundle_id}
    )
    return {"job": job, "accepted": True, "training_complete": False}


@app.post("/api/owned/learning/rollback")
async def owned_learning_rollback(
    req: LearningRollbackRequest, user: TokenPayload = Depends(require_auth)
):
    from mizan_owned.learning_cycle import LearningBusy, rollback
    from mizan_owned.learning_service import configured_root

    root = configured_root()
    if root is None:
        raise HTTPException(409, "Owned learning is not configured")
    try:
        result = await asyncio.to_thread(rollback, root, req.expected_generation)
    except LearningBusy as exc:
        raise HTTPException(409, "A learning cycle is running; rollback was not applied") from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(
            409, "Learning state changed or could not be verified; refresh first"
        ) from exc
    wali.audit.log(
        "owned_learning_rollback", {"user_id": user.user_id, "generation": req.expected_generation}
    )
    return result


@app.get("/api/owned/research/search")
async def owned_research_search(q: str = Query(min_length=1, max_length=300)):
    from mizan_owned.research import search

    try:
        return {"results": await asyncio.to_thread(search, q), "training_gold": False}
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/owned/chat")
async def owned_chat(req: OwnedRequest):
    from mizan_owned.provider import OwnedProvider

    def run():
        return OwnedProvider().create(
            "mizan-owned", 512, req.system, [m.model_dump() for m in req.messages]
        )

    response = await asyncio.to_thread(run)
    return {"text": response.content[0].text, "model": response.model, **response.usage}


@app.post("/api/owned/context/resolve")
async def owned_context(req: ContextRequest):
    try:
        return await asyncio.to_thread(resolve_context, req)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/owned/support")
async def owned_support(req: OwnedRequest, user: TokenPayload = Depends(require_auth)):
    from mizan_owned.provider import store_from_env
    from mizan_owned.support import draft_support

    try:
        return await asyncio.to_thread(
            lambda: draft_support(user.user_id, req.model_dump(), store_from_env())
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/owned/reviews")
async def owned_reviews(user: TokenPayload = Depends(require_auth)):
    from mizan_owned.provider import store_from_env

    return await asyncio.to_thread(lambda: store_from_env().list_proposals(user.user_id))


@app.post("/api/owned/reviews/{proposal_id}")
async def owned_review(
    proposal_id: str, req: ReviewRequest, user: TokenPayload = Depends(require_auth)
):
    from mizan_owned.provider import store_from_env

    try:
        return await asyncio.to_thread(
            lambda: store_from_env().review(
                user.user_id, proposal_id, reviewer=user.user_id, **req.model_dump()
            )
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/owned/retract")
async def owned_retract(req: RetractionRequest, user: TokenPayload = Depends(require_auth)):
    from mizan_owned.provider import store_from_env

    count = await asyncio.to_thread(
        lambda: store_from_env().retract(user.user_id, req.evidence, user.user_id)
    )
    return {"retracted": count}


@app.get("/api/owned/export")
async def owned_export(user: TokenPayload = Depends(require_auth)):
    from mizan_owned.provider import store_from_env

    rows = await asyncio.to_thread(lambda: store_from_env().export_reviews(user.user_id))
    return {"format": "reviewed-memory-v1", "original_training_gold": False, "records": rows}


# === PREFERENCES (persisted across restarts) ===


@app.get("/api/preferences")
async def get_preferences(user: TokenPayload = Depends(require_auth)):
    """Saved preferences. An administrator reads them all; anyone else only the keys
    that are theirs (their default agent), decided from who is signed in."""
    prefs = await memory.get_all_preferences()
    if user.has_role("admin"):
        return {"preferences": prefs}
    readable = _own_preference_keys(user.user_id) | _SHARED_PREFERENCES
    return {"preferences": {key: value for key, value in prefs.items() if key in readable}}


@app.post("/api/preferences")
async def save_preferences(req: dict):
    """Save one or more preferences. Body: {"key": "value", ...}"""
    saved = []
    for key, value in req.items():
        if not isinstance(key, str) or not isinstance(value, str):
            continue
        await memory.set_preference(key, value)
        saved.append(key)
    return {"saved": saved}


# === INTEGRATIONS ===


@app.get("/api/integrations")
async def list_integrations():
    integrations = await memory.get_integrations()
    return {"integrations": integrations}


@app.post("/api/integrations")
async def add_integration(
    req: IntegrationCreate, user: TokenPayload | None = Depends(get_current_user)
):
    int_id = await memory.save_integration(
        {
            "name": req.name,
            "type": req.type,
            "config": req.config,
            "enabled": req.enabled,
        }
    )
    return {"id": int_id, "name": req.name, "type": req.type}


@app.delete("/api/integrations/{int_id}")
async def delete_integration(int_id: str, user: TokenPayload | None = Depends(get_current_user)):
    import sqlite3

    conn = sqlite3.connect(memory.db_path)
    conn.execute("DELETE FROM integrations WHERE id = ?", (int_id,))
    conn.commit()
    conn.close()
    return {"deleted": int_id}


# === SECURITY STATUS ===


@app.get("/api/security/audit")
async def security_audit(user: TokenPayload = Depends(require_auth)):
    """View security audit log (admin only)"""
    if not user.has_role("admin"):
        raise HTTPException(403, "Admin access required")
    return wali.get_audit_summary()


@app.get("/api/security/permissions")
async def list_permissions(user: TokenPayload = Depends(require_auth)):
    """View agent permissions"""
    if not user.has_role("admin"):
        raise HTTPException(403, "Admin access required")
    return {"pending_approvals": izn.get_pending_approvals()}


# === SYSTEM STATUS ===


@app.get("/api/status")
async def system_status(detail: bool = True):
    """Full system status - Mizan dashboard; ``detail=false`` lists each agent
    in a few fields."""
    agent_stats = []
    for agent in active_agents.values():
        found = {**agent.to_dict(), "load": balancer.load_weights.get(agent.id, 0)}
        agent_stats.append(found if detail else _agent_summary(found))

    task_history = await memory.get_task_history(limit=10)

    return {
        "system": "MIZAN",
        "version": __version__,
        "status": "active",
        "timestamp": datetime.now(UTC).isoformat(),
        "agents": {
            "total": len(active_agents),
            "active": sum(1 for a in active_agents.values() if a.state == "acting"),
            "details": agent_stats,
        },
        "balancer": {
            "loads": balancer.load_weights,
        },
        "recent_tasks": task_history[:5],
        "connections": len(manager.connections),
        "sessions": len(active_sessions),
        "provider": get_provider_status(),
        "security": {
            "auth_enabled": True,
            "rate_limiting": True,
            "wali_active": True,
            "izn_active": True,
        },
    }


@app.get("/api/version")
async def version_info():
    """Version info and update check. git runs in a worker thread: a slow
    ``git fetch`` (up to 10 s) must not stall every other request."""
    return await asyncio.to_thread(_version_info)


def _version_info() -> dict:
    import subprocess

    result = {
        "version": __version__,
        "system": "MIZAN",
        "updates_available": 0,
        "latest_commit": None,
        "can_check": False,
    }

    try:
        # Check if we're in a git repo
        subprocess.run(
            ["git", "rev-parse", "--git-dir"],
            capture_output=True,
            check=True,
            cwd=str(Path(__file__).resolve().parent.parent.parent),
        )
        result["can_check"] = True

        # Fetch latest (quick, non-blocking)
        subprocess.run(
            ["git", "fetch", "origin", "--quiet"],
            capture_output=True,
            timeout=10,
            cwd=str(Path(__file__).resolve().parent.parent.parent),
        )

        # Get current branch
        branch_result = subprocess.run(
            ["git", "branch", "--show-current"],
            capture_output=True,
            text=True,
            cwd=str(Path(__file__).resolve().parent.parent.parent),
        )
        branch = branch_result.stdout.strip() or "main"

        # Count commits behind
        behind_result = subprocess.run(
            ["git", "rev-list", "--count", f"HEAD..origin/{branch}"],
            capture_output=True,
            text=True,
            cwd=str(Path(__file__).resolve().parent.parent.parent),
        )
        behind = int(behind_result.stdout.strip() or "0")
        result["updates_available"] = behind

        # Get latest remote commit message
        if behind > 0:
            log_result = subprocess.run(
                ["git", "log", "--oneline", f"origin/{branch}", "-1"],
                capture_output=True,
                text=True,
                cwd=str(Path(__file__).resolve().parent.parent.parent),
            )
            result["latest_commit"] = log_result.stdout.strip()[:80]

    except Exception:
        pass

    return result


# === HEALTH CHECK ===


@app.get("/api/health")
async def health_check(
    authorization: str | None = Header(None),
    x_api_key: str | None = Header(None, alias="X-API-Key"),
):
    """Health for monitoring and Docker: ``status`` for everyone; the version,
    uptime and each check only for a signed-in administrator."""
    import time

    checks = {
        "database": False,
        "memory": False,
        "provider": False,
    }
    try:
        # Check database
        await memory.get_all_agents()
        checks["database"] = True
        checks["memory"] = True
    except Exception:
        pass
    try:
        provider_info = get_provider_status()
        checks["provider"] = provider_info.get("active") is not None
    except Exception:
        pass

    all_healthy = all(checks.values())
    status_code = 200 if all_healthy else 503
    user = auth.extract_token(authorization, x_api_key)  # optional: health is public
    if user is None or "admin" not in user.roles:
        return JSONResponse(
            status_code=status_code, content={"status": "ok" if all_healthy else "degraded"}
        )
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ok" if all_healthy else "degraded",
            "version": __version__,
            "uptime": int(time.time() - app.state.start_time)
            if hasattr(app.state, "start_time")
            else 0,
            "checks": checks,
        },
    )


# === PUBLIC API v1 (Revenue Tier) ===


@app.post("/api/v1/root-analyze")
async def api_v1_root_analyze(request: dict) -> dict:
    """Root, pattern (wazn), part of speech and meaning of each Arabic word,
    from the Quranic Arabic Corpus (the analyzer the chat uses too)."""
    text = request.get("text", "")
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(status_code=400, detail="text field required")
    if len(text) > 2000:
        raise HTTPException(status_code=413, detail="text is limited to 2000 characters")
    from tadbir import sarf

    try:
        corpus = await sarf.corpus()
    except sarf.Unavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    analysis = sarf.analyze(corpus, text)[:200]
    return {
        "text": text,
        "analysis": analysis,
        "word_count": len(analysis),
        "token_count": len(analysis),  # kept for older clients: one entry per word
        "source": sarf.ATTRIBUTION,
    }


@app.post("/api/v1/tokenize")
async def api_v1_tokenize(request: dict) -> dict:
    """Tokenize text into (root_id, pattern_id) tuples.

    Public API endpoint for Q28-aware tokenization.
    """
    text = request.get("text", "")
    if not text:
        raise HTTPException(status_code=400, detail="text field required")

    try:
        from ruh_model.tokenizer.bayan import BOS_ID, EOS_ID, BayanTokenizer

        tokenizer = BayanTokenizer()
        tokens = tokenizer.encode(text)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    # The begin and end markers are units of the model's input, not of the text:
    # "count" is the text's own units, so "كتب" counts 1, not 3.
    kinds = {BOS_ID: "begin", EOS_ID: "end"}
    listed = [{"root_id": r, "pattern_id": p, "kind": kinds.get(r, "unit")} for r, p in tokens]
    return {
        "text": text,
        "tokens": listed,
        "count": sum(1 for item in listed if item["kind"] == "unit"),
        "count_with_markers": len(listed),
        "unit": "word" if tokenizer.version == 1 else "byte",
    }


@app.post("/api/v1/q28-features")
async def api_v1_q28_features(request: dict) -> dict:
    """Extract Q28 articulatory features for any text.

    Maps input through IPA to Q28 articulatory coordinates.
    """
    text = request.get("text", "")
    lang = request.get("lang", "en")
    if not text:
        raise HTTPException(status_code=400, detail="text field required")

    try:
        from ruh_model.tokenizer.q28_articulatory import Q28ArticulatoryBasis

        q28 = Q28ArticulatoryBasis()
        coords = q28.text_to_q28(text, lang=lang)
        root_hint = q28.q28_to_root_hint(coords) if coords else ""
        return {
            "text": text,
            "lang": lang,
            "features": [c.tolist() for c in coords],
            "root_hint": root_hint,
            "phoneme_count": len(coords),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# === DOCTOR (SELF-HEALING DIAGNOSTIC) ===


@app.get("/api/doctor")
async def doctor_check():
    """
    Self-healing diagnostic — check system health and auto-fix issues.
    "And We send down of the Quran that which is a healing (shifa)" — 17:82
    """
    try:
        from doctor import report_to_dict, run_doctor

        report = run_doctor(auto_fix=False, check_only=True)
        return report_to_dict(report)
    except Exception as e:
        return {"healthy": False, "error": str(e)}


@app.post("/api/doctor/fix")
async def doctor_fix():
    """Run doctor with auto-fix enabled."""
    try:
        from doctor import report_to_dict, run_doctor

        report = run_doctor(auto_fix=True)
        return report_to_dict(report)
    except Exception as e:
        return {"healthy": False, "error": str(e)}


# === SETTINGS API ===


class SettingsUpdate(BaseModel):
    section: str
    provider: str | None = None
    api_key: str | None = None
    key: str | None = None
    value: Any = None


@app.get("/api/settings")
async def get_settings(user: TokenPayload | None = Depends(get_current_user)):
    """Get all settings (secrets masked)"""
    get_provider_status()

    # Build providers list
    providers = []
    from providers import COMPATIBLE_ENDPOINTS, compatible_configured, compatible_key

    # A local runtime (llama.cpp, vLLM, LM Studio) is listed only once its URL is set.
    listed = [
        name
        for name, endpoint in COMPATIBLE_ENDPOINTS.items()
        if not endpoint.get("keyless") or compatible_configured(name)
    ]
    for name in ["anthropic", "openrouter", "openai", *listed, "ollama"]:
        if name in COMPATIBLE_ENDPOINTS:
            key_set = bool(compatible_key(name))
        else:
            key_set = bool(os.getenv(f"{name.upper()}_API_KEY"))
        healthy = False
        try:
            health = await check_provider_health(name)
            healthy = health.get("healthy", False) if isinstance(health, dict) else False
        except Exception:
            pass
        providers.append({"name": name, "key_set": key_set, "healthy": healthy})

    # Build channels list
    channel_tokens = {
        "telegram": "TELEGRAM_BOT_TOKEN",
        "discord": "DISCORD_BOT_TOKEN",
        "whatsapp": "WHATSAPP_TOKEN",
        "slack": "SLACK_APP_TOKEN",
    }
    channels = []
    for ch_name, env_var in channel_tokens.items():
        has_token = bool(os.getenv(env_var))
        channels.append(
            {
                "name": ch_name,
                "enabled": has_token,
                "connected": False,
                "has_token": has_token,
            }
        )

    # Vault status
    vault_status = {"encrypted": False, "secrets_count": 0, "secret_names": []}
    try:
        from security.vault import SecretVault

        vault = SecretVault()
        vault_status = vault.get_status()
    except Exception:
        pass

    return {
        "providers": providers,
        "channels": channels,
        "security": {
            "rate_limit_per_minute": wali.config.rate_limit_per_minute,
            "jwt_expiry_hours": 24,
            "audit_enabled": True,
        },
        "memory": {
            "db_path": os.getenv("MIZAN_DB_PATH", "mizan_memory.db"),
            "consolidation_enabled": True,
        },
        "vault": vault_status,
        "version": __version__,
    }


@app.post("/api/settings")
async def update_settings(
    req: SettingsUpdate, user: TokenPayload | None = Depends(get_current_user)
):
    """Update a setting (API key, config value, etc.)"""
    actor = user.user_id if user else "admin"
    token_map = {
        "telegram": "TELEGRAM_BOT_TOKEN",
        "discord": "DISCORD_BOT_TOKEN",
        "whatsapp": "WHATSAPP_TOKEN",
        "slack": "SLACK_APP_TOKEN",
    }
    if req.section == "provider" and req.provider and req.api_key:
        env_key = f"{req.provider.upper()}_API_KEY"
        if env_key not in runtime_settings.BY_KEY:
            raise HTTPException(400, f"Unknown provider: {req.provider}")
        # Saved encrypted in the data volume, so it survives redeploys.
        try:
            change = runtime_settings.update({env_key: req.api_key}, actor)
        except ValueError:
            raise HTTPException(422, "Invalid API key value") from None
        if change.provider_changed:
            try:
                await _apply_provider_settings(False)
            except HTTPException:
                pass
        wali.audit.log(
            "settings_updated",
            {"section": "provider", "provider": req.provider, "field": "api_key"},
        )
        return {"status": "saved", "message": f"API key for {req.provider} saved"}

    elif req.section == "channel" and req.provider and req.api_key:
        env_key = token_map.get(req.provider, "")
        if not env_key:
            raise HTTPException(400, f"Unknown channel: {req.provider}")
        try:
            runtime_settings.update({env_key: req.api_key}, actor)
        except ValueError:
            raise HTTPException(422, "Invalid token value") from None
        return {"status": "saved", "message": f"Token for {req.provider} saved"}

    raise HTTPException(400, "Invalid settings update request")


# === CHANNEL MANAGEMENT ===

_CHANNEL_TOKENS = {
    "telegram": "TELEGRAM_BOT_TOKEN",
    "email": "MIZAN_EMAIL_PASSWORD",
    "discord": "DISCORD_BOT_TOKEN",
    "whatsapp": "WHATSAPP_TOKEN",
    "slack": "SLACK_APP_TOKEN",
}
_CHANNEL_NAMES = {
    "telegram": "Telegram",
    "email": "Email",
    "discord": "Discord",
    "whatsapp": "WhatsApp",
    "slack": "Slack",
}


def _channel_state(name: str) -> dict:
    """What a channel really is: MIZAN reports only what it runs.

    Web chat is always on. Telegram and email are connected only while their
    poller runs; the others are never reported as connected, whatever token
    is saved."""
    if name == "webchat":
        return {
            "id": "webchat",
            "type": "webchat",
            "name": "WebChat",
            "status": "connected",
            "running": True,
            "startable": False,
            "detail": "Built in.",
            "connected_users": len(manager.connections),
            "messages_processed": 0,
        }
    has_token = bool(os.getenv(_CHANNEL_TOKENS[name]))
    if name == "telegram" and _telegram_bot is not None and _telegram_bot.running:
        return {
            "id": name,
            "type": name,
            "name": _CHANNEL_NAMES[name],
            "status": "connected",
            "running": True,
            "startable": False,
            "has_token": True,
            "detail": "Running. Each user links their own Telegram account under Link Telegram.",
        }
    if name == "whatsapp" and _whatsapp_bot is not None:
        return {
            "id": name,
            "type": name,
            "name": _CHANNEL_NAMES[name],
            "status": "connected",
            "running": True,
            "startable": False,
            "has_token": True,
            "detail": (
                "Official Cloud API. Each user links their number under Link WhatsApp; "
                "it chats only where Meta's terms allow (EEA, Brazil, Türkiye) and sends "
                "notices elsewhere."
            ),
        }
    if name == "slack" and _slack_bot is not None and _slack_bot.running:
        return {
            "id": name,
            "type": name,
            "name": _CHANNEL_NAMES[name],
            "status": "connected",
            "running": True,
            "startable": False,
            "has_token": True,
            "detail": (
                "Running (Socket Mode). Each person links their own Slack account under "
                "Link Slack; a thread runs as whoever writes in it."
            ),
        }
    if name == "email" and _mail_bot is not None and _mail_bot.running:
        return {
            "id": name,
            "type": name,
            "name": _CHANNEL_NAMES[name],
            "status": "connected",
            "running": True,
            "startable": False,
            "has_token": True,
            "detail": "Reading MIZAN's mailbox. Each user links their own address under Link email.",
        }
    return {
        "id": name,
        "type": name,
        "name": _CHANNEL_NAMES[name],
        "status": "configured" if has_token else "unavailable",
        "running": False,
        "startable": False,
        "has_token": has_token,
        "detail": (
            "Token saved, but MIZAN does not run this channel yet."
            if has_token
            else "Not available yet: MIZAN does not run this channel."
        ),
        "connected_users": 0,
        "messages_processed": 0,
    }


def _known_channel(name: str) -> None:
    if name not in _CHANNEL_TOKENS:
        raise HTTPException(404, f"Unknown channel: {name}")


@app.post("/api/channels/{name}/start")
async def start_channel(name: str, user: TokenPayload | None = Depends(get_current_user)):
    """Starting an external channel is not available: none runs yet."""
    _known_channel(name)
    raise HTTPException(501, _channel_state(name)["detail"])


@app.post("/api/channels/{name}/stop")
async def stop_channel(name: str, user: TokenPayload | None = Depends(get_current_user)):
    _known_channel(name)
    raise HTTPException(501, _channel_state(name)["detail"])


@app.get("/api/channels/{name}/status")
async def channel_status(name: str):
    """The channel's real state (never 'connected' unless MIZAN runs it)."""
    _known_channel(name)
    state = _channel_state(name)
    return {
        "channel": name,
        "has_token": state["has_token"],
        "connected": state["running"],
        "status": state["status"],
        "detail": state["detail"],
    }


@app.post("/api/channels/{name}/test")
async def test_channel(name: str, user: TokenPayload | None = Depends(get_current_user)):
    _known_channel(name)
    raise HTTPException(501, _channel_state(name)["detail"])


@app.post("/api/shura")
async def shura_consult(req: ShuraRequest, user: TokenPayload | None = Depends(get_current_user)):
    """Multi-agent Shura consultation"""
    result = await shura.consult(req.question, req.context, list(active_agents.keys()))
    return result


# === TADBIR LEARNING (Majlis routing, Ta'allum wording) ===


def _no_run_active() -> bool:
    """No request is running on any agent, shared or private."""
    agents = [*active_agents.values(), *_user_agents.values()]
    return not any(getattr(agent, "_active_runs", 0) for agent in agents)


async def nawm_night() -> dict:
    """One night of Nawm (docs/automatic-learning.md): each person whose
    agents this process holds, each administrator (whose learning lives with
    the shared agents), and each other enabled person whose learning is on
    disk (no agent of theirs has run since the server started), has their
    lapsed lessons replayed under their own choices, while no request runs and
    within the night's budget."""
    from core.adaptive import AdaptiveStateStore
    from tadbir import nawm

    deadline = time.monotonic() + nawm.SECONDS
    people: list[tuple[str, Any]] = [
        (user_id, instance.adaptive) for (user_id, _), instance in list(_user_agents.items())
    ]
    accounts = [account for account in auth.list_users() if account.get("enabled", True)]
    template = _tadbir_coordinator()
    if template is not None:
        people += [
            (account["id"], template.adaptive)
            for account in accounts
            if "admin" in (account.get("roles") or [])
        ]
    for account in accounts:
        if "admin" in (account.get("roles") or []):
            continue
        # The same file a private agent's learning opens (``_private_memory``),
        # read without building the agents; ``seen`` skips it when one is held.
        kept = _private_dir(account["id"]) / "memory.db"
        if kept.is_file():
            people.append((account["id"], AdaptiveStateStore(str(kept))))
    counted = (
        "replayed", "confirmed", "dropped", "unsettled", "sought", "corroborated", "fitted",
        "shadow", "reader_learned",
    )  # fmt: skip
    totals = {"people": 0, **dict.fromkeys(counted, 0)}
    seen: set[tuple[str, str]] = set()
    for user_id, store in people:
        place = (user_id, str(getattr(store, "db_path", id(store))))
        if store is None or place in seen:
            continue
        seen.add(place)
        if time.monotonic() > deadline or not _no_run_active():
            break
        with await owner_consent(user_id):
            report = await nawm.night(store, user_id, deadline=deadline, idle=_no_run_active)
        totals["people"] += 1
        for key in counted:
            totals[key] += report[key]
    if totals["replayed"] or totals["sought"]:
        logger.info("Nawm: %s", totals)
    return totals


def _tadbir_coordinator():
    for agent in active_agents.values():
        if getattr(agent, "role", "") == "khalifah":
            return agent
    return next(iter(active_agents.values()), None)


@app.get("/api/tadbir/learning")
async def tadbir_learning(user: TokenPayload = Depends(require_auth)):
    """What MIZAN learned from its own verified work: who does which work, and your wording."""
    from tadbir import khatimah, majlis, sullam, taallum, talaqqi

    template = _tadbir_coordinator()
    if template is None:
        raise HTTPException(503, "No agents are running")
    # A user's learning lives with that user's own agents.
    coordinator = await chat_agent_for(user, template)
    return {
        "routing": majlis.report(coordinator),
        "wording": taallum.summary(coordinator.adaptive, user.user_id),
        "answers": talaqqi.summary(coordinator.adaptive, user.user_id),
        # Report only: Majlis stays the default until a vote beats it at equal budget.
        "ladder": await asyncio.to_thread(sullam.report, sorted(majlis.ROLE_FOR)),
        **await asyncio.to_thread(khatimah.summary, user.user_id),
    }


@app.get("/api/tadbir/teacher-calls")
async def tadbir_teacher_calls(
    days: int = Query(30, ge=1, le=365),
    scope: Literal["me", "all"] = Query(
        "me", description="Your own answers, or (administrators) every user's."
    ),
    user: TokenPayload = Depends(require_auth),
):
    """How often MIZAN answered with no hosted-model call, the goal's measure: the
    share overall, per day and per (family, language), each with a Wilson 95 %
    interval, and which Lisan tasks still called the model (docs/teacher-calls.md).
    Counts and shares only; no message content."""
    from api.usage import teacher_share

    if scope == "all" and not user.has_role("admin"):
        raise HTTPException(403, "Only administrators can see every user's answers")
    since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    rows = await memory.answer_usage(None if scope == "all" else user.user_id, since)
    return {"days": days, "scope": scope, **teacher_share(rows)}


@app.get("/api/tadbir/audit")
async def tadbir_audit(
    days: int = Query(90, ge=1, le=3650), user: TokenPayload = Depends(require_auth)
):
    """Tadqiq (admin): the blinded audit of answers MIZAN gave with no model call. Per
    family: audits, agreements and disagreements with the teacher, the disagreement
    rate with a Wilson 95 % interval, spend, and the disagreement monitor (its e-value,
    threshold and alarm). Counts only; no content (docs/tadqiq.md)."""
    from tadbir import tadqiq

    _require_admin(user)
    return await asyncio.to_thread(tadqiq.report, days)


@app.get("/api/tadrib")
async def tadrib_status(user: TokenPayload = Depends(require_auth)):
    """Tadrib (admin): MIZAN's own reader learning each consented message while it
    works: lessons learned, held out and turned down, the prequential log-loss of
    the fast and the slow copy, the safety check, seconds per lesson. Counts only;
    no words (docs/tadrib.md)."""
    from tadbir import tadrib

    _require_admin(user)
    return await asyncio.to_thread(tadrib.status)


@app.get("/api/tadrib/lessons")
async def tadrib_lessons(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: TokenPayload = Depends(require_auth),
):
    """Your lessons: the words of yours MIZAN's own reader learned or holds out as
    test, newest first (docs/tadrib.md)."""
    from tadbir.tadrib import store

    found, total = await asyncio.to_thread(store.listing, user.user_id, limit, offset)
    return {
        "lessons": [lesson.view() for lesson in found],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@app.delete("/api/tadrib/lessons/{digest}")
async def tadrib_reject(digest: str, user: TokenPayload = Depends(require_auth)):
    """Take one of your lessons back: it is deleted, and every version of the
    reader that learned it is dropped (the fast copy is rebuilt without it)."""
    import re

    from tadbir import tadrib

    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise HTTPException(422, "A lesson is named by its SHA-256 (64 hex digits)")
    if not await asyncio.to_thread(tadrib.reject, user.user_id, digest):
        raise HTTPException(404, "No such lesson")
    return {"rejected": digest}


class ReaderInstall(BaseModel):
    """A version of MIZAN's own reader trained and gated elsewhere, read from a
    Hugging Face model repository at a pinned commit."""

    repo: str = Field(..., min_length=3, max_length=120)
    revision: str = Field(..., pattern=r"^[0-9a-f]{40}$")
    weights: str = Field("reader-seed0.pt", min_length=1, max_length=200)
    report: str = Field("seed0.json", min_length=1, max_length=200)
    sha256: str = Field(..., pattern=r"^[0-9a-f]{64}$")


@app.post("/api/tadrib/reader")
async def tadrib_reader_install(req: ReaderInstall, user: TokenPayload = Depends(require_auth)):
    """Install (admin) a reader version trained and gated elsewhere as the base and
    current version: its weights and report are read from Hugging Face on the server
    (the owner's token), the weights must have the SHA-256 given and have been trained
    on this server's seeds, and the gate's fit is kept. ``MIZAN_RUH_READER`` is not
    changed: in ``shadow`` the reader is read and logged and never decides
    (docs/ruh-reader.md, "Installing a version on a server")."""
    import hashlib

    from knowledge import hf_hub
    from tadbir import ruh_reader

    _require_admin(user)
    if not ruh_reader.has_torch():
        raise HTTPException(503, "This server has no torch, so it cannot read with a reader")
    try:
        weights = await hf_hub.fetch(
            req.repo, req.weights, kind="models", revision=req.revision, max_bytes=64 << 20
        )
        report = await hf_hub.fetch(
            req.repo, req.report, kind="models", revision=req.revision, max_bytes=8 << 20
        )
    except hf_hub.HubError as exc:
        raise HTTPException(502, str(exc)) from None
    if hashlib.sha256(weights["bytes"]).hexdigest() != req.sha256:
        raise HTTPException(422, "The weights' SHA-256 is not the one given")
    if report.get("sampled"):
        raise HTTPException(422, "The report is larger than 8 MB")
    try:
        parsed = json.loads(report["bytes"])
    except ValueError:
        raise HTTPException(422, "The report is not JSON") from None
    folder = ruh_reader.home()
    folder.mkdir(parents=True, exist_ok=True)
    incoming = folder / f"incoming-{req.sha256[:16]}.pt"
    incoming.write_bytes(weights["bytes"])
    source = {
        "repo": req.repo,
        "revision": req.revision,
        "weights": req.weights,
        "report": req.report,
        "by": user.username or user.user_id,
    }
    try:
        installed = await asyncio.to_thread(ruh_reader.install_trained, incoming, parsed, source)
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, f"Not installed: {exc}") from None
    finally:
        incoming.unlink(missing_ok=True)
    return {**installed, "mode": ruh_reader.mode()}


@app.get("/api/tadbir/learning/live")
async def tadbir_learning_live(
    after: int = Query(0, ge=0), user: TokenPayload = Depends(require_auth)
):
    """What MIZAN learned from your work since ``after``, as it happens (Sijill).
    Administrators also see the notes meant for every administrator (an audit
    alarm, docs/tadqiq.md)."""
    from tadbir import sijill

    notes = sijill.since(user.user_id, after)
    if user.has_role("admin"):
        notes = sorted(notes + sijill.since(sijill.ADMINS, after), key=lambda note: note["seq"])
        notes = notes[-100:]
    return {"notes": notes, "last": notes[-1]["seq"] if notes else after}


@app.delete("/api/tadbir/learning/wording")
async def forget_tadbir_wording(user: TokenPayload = Depends(require_auth)):
    """Forget the wording MIZAN learned from this user's requests."""
    from tadbir import taallum

    template = _tadbir_coordinator()
    if template is None:
        raise HTTPException(503, "No agents are running")
    coordinator = await chat_agent_for(user, template)
    taallum.forget(coordinator.adaptive, user.user_id)
    return {"forgotten": True}


def _require_admin(user: TokenPayload) -> None:
    if not user.has_role("admin"):
        raise HTTPException(403, "Administrator role required")


class TalimExample(BaseModel):
    text: str = Field(..., min_length=1, max_length=500)
    label: str = Field(..., min_length=1, max_length=40)


class TalimBatch(BaseModel):
    model: str = Field(..., max_length=60)
    examples: list[TalimExample] = Field(..., min_length=1, max_length=5000)
    source: str = Field("typed by an administrator", max_length=300)
    licence: str = Field("", max_length=120)
    language_name: str = Field("", max_length=60)


class TalimImport(BaseModel):
    model: str = Field(..., max_length=60)
    dataset: str = Field(..., max_length=200)
    config: str = Field("default", max_length=80)
    split: str = Field("train", max_length=40)
    revision: str = Field("", max_length=80)
    text_column: str = Field("text", max_length=80)
    label_column: str = Field("label", max_length=80)
    # Dataset label -> MIZAN label; rows whose label is not in the map are left out.
    label_map: dict[str, str] | None = None
    limit: int = Field(1000, ge=1, le=5000)
    licence: str = Field("", max_length=120)
    language_name: str = Field("", max_length=60)


@app.get("/api/tadbir/talim")
async def talim_view(user: TokenPayload = Depends(require_auth)):
    """Ta'lim (admin): what MIZAN can be taught, and every batch so far."""
    from tadbir import talim

    _require_admin(user)
    return await asyncio.to_thread(
        lambda: {
            "enabled": talim.enabled(),
            "models": talim.models(),
            "languages": talim.languages(),
            "batches": talim.batches(),
        }
    )


@app.post("/api/tadbir/talim")
async def talim_teach(req: TalimBatch, user: TokenPayload = Depends(require_auth)):
    """Teach a batch of examples; kept only if it does not make MIZAN worse at
    what it already knew (leave-one-out before and after, paired bootstrap)."""
    from tadbir import talim

    _require_admin(user)
    try:
        return await asyncio.to_thread(
            talim.teach,
            req.model,
            [(item.text, item.label) for item in req.examples],
            source=req.source,
            licence=req.licence,
            by=user.username or user.user_id,
            language_name=req.language_name,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.post("/api/tadbir/talim/import")
async def talim_import(req: TalimImport, user: TokenPayload = Depends(require_auth)):
    """Teach from a Hugging Face dataset split (read through the dataset viewer)."""
    from knowledge import hf_hub
    from tadbir import talim

    _require_admin(user)
    try:
        records = await hf_hub.rows(
            req.dataset, req.config, req.split, limit=req.limit, revision=req.revision
        )
    except hf_hub.HubError as exc:
        raise HTTPException(502, str(exc)) from None
    examples = talim.from_rows(records, req.text_column, req.label_column, req.label_map)
    if not examples:
        raise HTTPException(422, "No rows with those columns and labels")
    source = f"https://huggingface.co/datasets/{req.dataset} ({req.config}/{req.split}"
    source += f"@{req.revision})" if req.revision else ")"
    try:
        return await asyncio.to_thread(
            talim.teach,
            req.model,
            examples,
            source=source,
            licence=req.licence,
            by=user.username or user.user_id,
            language_name=req.language_name,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.delete("/api/tadbir/talim/{batch}")
async def talim_undo(batch: str, user: TokenPayload = Depends(require_auth)):
    from tadbir import talim

    _require_admin(user)
    if not await asyncio.to_thread(talim.undo, batch, user.username or user.user_id):
        raise HTTPException(404, "No kept batch with that id")
    return {"undone": batch}


@app.post("/api/tadbir/muhasaba")
async def run_muhasaba(hours: float = 24, user: TokenPayload = Depends(require_auth)):
    """Run MIZAN's self-review now (admin): re-check recent unverified answers."""
    from tadbir import muhasaba

    _require_admin(user)
    return await muhasaba.run(memory, hours=max(0.1, min(hours, 24 * 30)))


@app.get("/api/tadbir/programs")
async def kept_programs(user: TokenPayload = Depends(require_auth)):
    """The programs MIZAN verified for you and re-runs instead of asking the model (Hifz)."""
    from tadbir import hifz

    template = _tadbir_coordinator()
    if template is None:
        raise HTTPException(503, "No agents are running")
    coordinator = await chat_agent_for(user, template)
    return hifz.summary(coordinator.adaptive, user.user_id)


@app.delete("/api/tadbir/programs")
async def forget_programs(user: TokenPayload = Depends(require_auth)):
    from tadbir import hifz

    template = _tadbir_coordinator()
    if template is None:
        raise HTTPException(503, "No agents are running")
    coordinator = await chat_agent_for(user, template)
    hifz.forget(coordinator.adaptive, user.user_id)
    return {"forgotten": True}


@app.delete("/api/tadbir/answers")
async def forget_answers(user: TokenPayload = Depends(require_auth)):
    """Forget every answer MIZAN kept to give you again without the model (Talaqqi)."""
    from tadbir import talaqqi

    template = _tadbir_coordinator()
    if template is None:
        raise HTTPException(503, "No agents are running")
    coordinator = await chat_agent_for(user, template)
    talaqqi.forget(coordinator.adaptive, user.user_id)
    return {"forgotten": True}


@app.get("/api/tadbir/lessons")
async def repair_lessons(user: TokenPayload = Depends(require_auth)):
    """Lessons MIZAN kept from its own verified repairs of your code (Tajriba)."""
    from tadbir import tajriba

    template = _tadbir_coordinator()
    if template is None:
        raise HTTPException(503, "No agents are running")
    coordinator = await chat_agent_for(user, template)
    return tajriba.summary(coordinator.adaptive, user.user_id)


@app.delete("/api/tadbir/lessons")
async def forget_repair_lessons(user: TokenPayload = Depends(require_auth)):
    from tadbir import tajriba

    template = _tadbir_coordinator()
    if template is None:
        raise HTTPException(503, "No agents are running")
    coordinator = await chat_agent_for(user, template)
    tajriba.forget(coordinator.adaptive, user.user_id)
    return {"forgotten": True}


@app.get("/api/tadbir/harness")
async def harness_report(user: TokenPayload = Depends(require_auth)):
    """Lisan's instruction versions (Tajdid) and the models chosen for code work (Wazn), admin."""
    from tadbir import tajdid, wazn

    _require_admin(user)
    return {
        "evolution": tajdid.enabled(),
        "instructions": tajdid.report(),
        "models": wazn.models(),
        "readiness": wazn.readiness(),
        "routing": wazn.report(),
    }


@app.delete("/api/tadbir/harness/{task}")
async def reset_harness(task: str, user: TokenPayload = Depends(require_auth)):
    """Return one kind of work to MIZAN's built-in instruction (admin)."""
    from tadbir import tajdid

    _require_admin(user)
    if task not in tajdid.CONTRACTS:
        raise HTTPException(404, "Unknown kind of work")
    tajdid.reset(task)
    return {"reset": task}


# === DEBUG MODE (Muqabala: the base model alone vs MIZAN) ===


class DebugCompareRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=20000)
    agent_id: str | None = Field(None, max_length=100)
    # An existing chat whose earlier turns both arms receive; nothing is saved to it.
    session_id: str | None = Field(None, min_length=1, max_length=100)
    workspace_id: str | None = Field(None, min_length=1, max_length=100)
    timezone: str | None = Field(None, max_length=64, pattern=r"^[A-Za-z0-9_+\-/]+$")
    # auto: MIZAN runs the tools it chooses (sandboxed code, project edits); plan: read-only.
    permission_mode: str = Field("auto", pattern=r"^(auto|plan)$")


def _debug_access(user: TokenPayload) -> None:
    from tadbir import muqabala

    if not muqabala.allowed(user.has_role("admin")):
        raise HTTPException(403, "Debug mode is not enabled for this account")


@app.get("/api/debug/status")
async def debug_status(user: TokenPayload = Depends(require_auth)):
    from tadbir import muqabala

    return {"enabled": muqabala.allowed(user.has_role("admin")), "access": muqabala.access()}


@app.post("/api/debug/compare")
async def debug_compare(req: DebugCompareRequest, user: TokenPayload = Depends(require_auth)):
    """One message to the base model alone and to MIZAN, with MIZAN's full trace and checks."""
    from security.approvals import ApprovalContext, bind_approvals
    from tadbir import muqabala
    from tadbir.waqt import bind_timezone

    _debug_access(user)
    workspace_context: Any = None
    if req.workspace_id:
        try:
            from workspace import context as selected_workspace_context
        except ImportError as exc:
            raise HTTPException(503, "Coding workspaces are not available") from exc
        workspace_context = selected_workspace_context
        workspace_context.authorize_owned_workspace(req.workspace_id, user.user_id)
        # MIZAN's arm works in the project as a chat does: it waits for a job there.
        workspace_context.refuse_if_claimed(user.user_id, req.workspace_id)
    agent_id = req.agent_id or next(iter(active_agents), None)
    if agent_id not in active_agents:
        raise HTTPException(503, "No agents available")
    agent = await chat_agent_for(user, active_agents[agent_id])
    history: list[dict] = []
    if req.session_id:
        # A new id starts an empty conversation of the caller's, as for a chat.
        await authorize_session(req.session_id, user, create=True)
        stored = await memory.get_messages(req.session_id, limit=50)
        history = [
            {"role": m["role"], "content": m["content"]}
            for m in stored
            if m["role"] in {"user", "assistant"} and str(m["content"]).strip()
        ]
    context = {
        "history": history,
        "user_preferences": await memory.get_chat_preferences(user.user_id),
        **({"workspace_id": req.workspace_id} if req.workspace_id else {}),
    }
    approvals = ApprovalContext(user.user_id, f"debug-{uuid.uuid4().hex}", req.permission_mode)
    workspace_binding = (
        workspace_context.bind_workspace(req.workspace_id) if workspace_context else None
    )
    try:
        with contextlib.ExitStack() as busy:
            if workspace_context:
                # Counted in while it runs, so a job, delete or restore waits for it.
                busy.enter_context(workspace_context.running_in(user.user_id, req.workspace_id))
            with bind_approvals(approvals), bind_timezone(req.timezone):
                run = await muqabala.compare(agent, req.prompt, context, history)
    finally:
        if workspace_context and workspace_binding is not None:
            workspace_context.reset_workspace(workspace_binding)
    run["permission_mode"] = req.permission_mode
    try:
        await muqabala.save(user.user_id, run)
    except Exception:  # noqa: BLE001 - the comparison is still returned
        logger.warning("Debug comparison could not be saved")
    return run


@app.get("/api/debug/runs")
async def debug_runs(user: TokenPayload = Depends(require_auth)):
    from tadbir import muqabala

    _debug_access(user)
    return {"runs": await muqabala.runs(user.user_id)}


@app.get("/api/debug/runs/{run_id}")
async def debug_run(run_id: str, user: TokenPayload = Depends(require_auth)):
    from tadbir import muqabala

    _debug_access(user)
    if len(run_id) != 32 or not all(char in "0123456789abcdef" for char in run_id):
        raise HTTPException(400, "Invalid run id")
    run = await muqabala.get(user.user_id, run_id)
    if run is None:
        raise HTTPException(404, "Comparison not found")
    return run


@app.delete("/api/debug/runs")
async def clear_debug_runs(user: TokenPayload = Depends(require_auth)):
    from tadbir import muqabala

    _debug_access(user)
    await muqabala.clear(user.user_id)
    return {"cleared": True}


# === IMTIHAN (AGI test: the base model alone vs MIZAN, scored by rule) ===


class ImtihanRunRequest(BaseModel):
    blocks: list[str] | None = Field(None, max_length=20)
    repeats: int = Field(1, ge=1, le=5)
    agent_id: str | None = Field(None, max_length=100)
    # Only the frozen lite set (imtihan/lite.py); refused while one of its tasks changed.
    lite: bool = False


@app.get("/api/imtihan/tasks")
async def imtihan_tasks(user: TokenPayload = Depends(require_auth)):
    from imtihan import lite, runner

    _require_admin(user)
    try:
        lite_ids = [entry["id"] for entry in lite.frozen()["tasks"]]
    except (OSError, ValueError, KeyError, TypeError):
        lite_ids = []  # no frozen lite set: the lite option is not offered
    # Loading the tasks may download the locked eval once: never on the event loop.
    blocks, every = await asyncio.to_thread(lambda: (runner.catalog(), runner.load_tasks()))
    return {
        "blocks": blocks,
        "lite": lite_ids,
        "tasks": [
            {
                "id": task["id"],
                "block": task["block"],
                "prompt": str(task.get("prompt") or task.get("instructions") or "")[:400],
                "agentic": "instructions" in task,
                "source": task.get("source"),
            }
            for task in every
        ],
    }


@app.post("/api/imtihan/run")
async def imtihan_run(req: ImtihanRunRequest, user: TokenPayload = Depends(require_auth)):
    """Start the AGI test in the background: every task to the base model and to MIZAN."""
    from imtihan import runner

    _require_admin(user)
    known = {entry["block"] for entry in await asyncio.to_thread(runner.catalog)}
    if req.blocks and not set(req.blocks) <= known:
        raise HTTPException(400, f"Unknown blocks: {sorted(set(req.blocks) - known)}")
    agent = active_agents.get(req.agent_id) if req.agent_id else _tadbir_coordinator()
    if agent is None:
        raise HTTPException(503, "No agents available")
    try:
        return runner.start(
            agent, owner=user.user_id, blocks=req.blocks, repeats=req.repeats, lite_set=req.lite
        )
    except RuntimeError as exc:  # a run in progress, or a lite task that changed (LiteChanged)
        raise HTTPException(409, str(exc)) from exc


class ImtihanABRequest(BaseModel):
    """Two harness profiles (saved names, or ``current``) on one model, MIZAN only."""

    a: str = Field(..., min_length=1, max_length=64)
    b: str = Field(..., min_length=1, max_length=64)
    blocks: list[str] | None = Field(None, max_length=64)
    repeats: int = Field(1, ge=1, le=5)
    agent_id: str | None = Field(None, max_length=100)


async def _ab_blocks(blocks: list[str] | None) -> list[str] | None:
    from imtihan import runner

    known = {entry["block"] for entry in await asyncio.to_thread(runner.catalog)}
    if blocks and not set(blocks) <= known:
        raise HTTPException(400, f"Unknown blocks: {sorted(set(blocks) - known)}")
    return blocks or None


@app.get("/api/imtihan/ab/estimate")
async def imtihan_ab_estimate(
    blocks: str = "",
    repeats: int = Query(1, ge=1, le=5),
    user: TokenPayload = Depends(require_auth),
):
    """How many MIZAN runs an A/B test makes and, from the latest run, what it may cost."""
    from imtihan import ab

    _require_admin(user)
    chosen = await _ab_blocks([part.strip() for part in blocks.split(",") if part.strip()])
    try:
        return await ab.estimate(blocks=chosen, repeats=repeats)
    except RuntimeError as exc:  # a lite task that changed (LiteChanged)
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/imtihan/ab")
async def imtihan_ab_start(req: ImtihanABRequest, user: TokenPayload = Depends(require_auth)):
    """Start a harness A/B test in the background: each task under both profiles."""
    from imtihan import ab

    _require_admin(user)
    chosen = await _ab_blocks(req.blocks)
    agent = active_agents.get(req.agent_id) if req.agent_id else _tadbir_coordinator()
    if agent is None:
        raise HTTPException(503, "No agents available")
    try:
        return ab.start(
            agent, owner=user.user_id, a=req.a, b=req.b, blocks=chosen, repeats=req.repeats
        )
    except ValueError as exc:  # no profile of that name
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:  # a test in progress, or a lite task that changed
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/imtihan/ab/runs")
async def imtihan_ab_runs(user: TokenPayload = Depends(require_auth)):
    """Harness A/B tests, newest first (the last 20 are kept)."""
    from imtihan import ab

    _require_admin(user)
    return {"runs": await ab.runs()}


@app.get("/api/imtihan/ab/runs/{run_id}")
async def imtihan_ab_run(run_id: str, user: TokenPayload = Depends(require_auth)):
    """One harness A/B test: both arms, the pairs, the e-values and the decision."""
    from imtihan import ab

    _require_admin(user)
    found = await ab.get(run_id)
    if found is None:
        raise HTTPException(404, "No such A/B test")
    return found


@app.post("/api/imtihan/ab/runs/{run_id}/cancel")
async def imtihan_ab_cancel(run_id: str, user: TokenPayload = Depends(require_auth)):
    """Stop a harness A/B test in progress."""
    from imtihan import ab

    _require_admin(user)
    if not ab.cancel(run_id):
        raise HTTPException(404, "No A/B test in progress with that id")
    return {"cancelled": run_id}


class IbrahTaskRequest(BaseModel):
    """A failed answer of yours, and what it should have done (imtihan/ibrah.py)."""

    session_id: str = Field(..., min_length=1, max_length=100)
    # The answer: its stored id or the message id the chat stream gave it.
    message_id: str = Field(..., min_length=1, max_length=100)
    kind: Literal["complaint", "sidq", "check"]
    expected: str = Field(..., min_length=1, max_length=1000)
    say_any: list[str] = Field(default_factory=list, max_length=10)
    say_none: list[str] = Field(default_factory=list, max_length=10)
    source: Literal["quran", "hadith"] | None = None
    reference: str | None = Field(None, max_length=60)
    faculty: str | None = Field(None, max_length=40)


@app.post("/api/imtihan/ibrah")
async def imtihan_ibrah(req: IbrahTaskRequest, user: TokenPayload = Depends(require_auth)):
    """Turn a failed answer in one of your chats into a regression task of the AGI test
    (Ibrah): the request before it, your expectation and the failure's kind are appended
    to ``$MIZAN_DATA_DIR/imtihan/ibrah.jsonl``. 503 when the data folder cannot be
    written."""
    from imtihan import ibrah

    _require_admin(user)
    await authorize_session(req.session_id, user)
    messages = await memory.get_messages(req.session_id, limit=None)
    index = next(
        (
            i
            for i, item in enumerate(messages)
            if req.message_id
            in (str(item.get("id")), str((item.get("metadata") or {}).get("message_id") or ""))
        ),
        None,
    )
    if index is None:
        raise HTTPException(404, "No such message in that chat")
    answer = messages[index]
    if answer.get("role") != "assistant":
        raise HTTPException(422, "Name an answer: the request before it becomes the task")
    asked = next((m for m in reversed(messages[:index]) if m.get("role") == "user"), None)
    if asked is None or not str(asked.get("content") or "").strip():
        raise HTTPException(422, "This answer has no request before it to test")
    if req.kind == "sidq":
        report = ((answer.get("metadata") or {}).get("usage") or {}).get("sidq") or {}
        if not any(report.get(key) for key in ("corrected", "removed", "flagged")):
            raise HTTPException(
                422, "This answer has no Truth Gate correction; choose the kind that fits"
            )
    try:
        task = await asyncio.to_thread(
            ibrah.build,
            str(asked["content"]),
            req.expected,
            req.kind,
            say_any=req.say_any,
            say_none=req.say_none,
            source=req.source,
            reference=req.reference,
            faculty=req.faculty,
            origin={"chat": req.session_id, "message": req.message_id},
        )
    except ibrah.Refused as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        await asyncio.to_thread(ibrah.add, task)
    except ibrah.Duplicate as exc:
        raise HTTPException(409, str(exc)) from exc
    except OSError as exc:
        logger.warning("Ibrah task not written: %s", exc)
        raise HTTPException(
            503,
            "The regression suite could not be written: MIZAN's data folder "
            "(MIZAN_DATA_DIR) is not writable on this server. Nothing was kept.",
        ) from exc
    wali.audit.log(
        "ibrah_task_added", {"user_id": user.user_id, "task_id": task["id"], "kind": req.kind}
    )
    return {"task": task}


@app.get("/api/imtihan/runs")
async def imtihan_runs(user: TokenPayload = Depends(require_auth)):
    from imtihan import runner, scorecard

    _require_admin(user)
    found = await runner.runs()
    published = await asyncio.to_thread(scorecard.published_ids)
    return {"runs": [{**run, "published": run["id"] in published} for run in found]}


@app.get("/api/imtihan/runs/{run_id}")
async def imtihan_run_detail(run_id: str, user: TokenPayload = Depends(require_auth)):
    from imtihan import runner

    _require_admin(user)
    run = await runner.get(run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    if run.get("status") != "complete":
        return run
    from imtihan import quwa

    # The faculty profile is read against the human panel as it is now.
    return await asyncio.to_thread(quwa.with_panel, run)


@app.get("/api/imtihan/runs/{run_id}/cohorts", response_model=RunCohorts)
async def imtihan_run_cohorts(run_id: str, user: TokenPayload = Depends(require_auth)):
    """An AGI-test run's failed rows of MIZAN's arm grouped by what went wrong."""
    from imtihan import runner
    from security import asnaf

    _require_admin(user)
    run = await runner.get(_run_id(run_id))
    if run is None:
        raise HTTPException(404, "Run not found")
    return await asyncio.to_thread(asnaf.of_imtihan, run)


@app.post("/api/imtihan/runs/{run_id}/cancel")
async def imtihan_cancel(run_id: str, user: TokenPayload = Depends(require_auth)):
    from imtihan import runner

    _require_admin(user)
    if not runner.cancel(run_id):
        raise HTTPException(404, "No running test with that id")
    return {"cancelled": True}


@app.post("/api/imtihan/runs/{run_id}/publish")
async def imtihan_publish(run_id: str, user: TokenPayload = Depends(require_auth)):
    """Publish a finished run's aggregate report on the public reliability page."""
    from imtihan import runner, scorecard

    _require_admin(user)
    run = await runner.get(run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    from imtihan import quwa

    try:
        entry = await asyncio.to_thread(lambda: scorecard.publish(quwa.with_panel(run)))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    wali.audit.log("scorecard_published", {"run": run_id, "by": user.user_id})
    return entry


@app.delete("/api/imtihan/runs/{run_id}/publish")
async def imtihan_unpublish(run_id: str, user: TokenPayload = Depends(require_auth)):
    from imtihan import scorecard

    _require_admin(user)
    return {"removed": await asyncio.to_thread(scorecard.unpublish, run_id)}


class ImtihanPanelAnswers(BaseModel):
    person: str = Field(..., min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$")
    answers: dict[str, str] = Field(..., min_length=1, max_length=300)


@app.get("/api/imtihan/panel")
async def imtihan_panel(user: TokenPayload = Depends(require_auth)):
    """The human panel (imtihan/quwa.py): the text items people can answer, and who has."""
    from imtihan import quwa

    _require_admin(user)
    return {
        "faculties": quwa.faculties(),
        "tasks": await asyncio.to_thread(quwa.panel_tasks),
        "people": await asyncio.to_thread(quwa.people),
    }


@app.post("/api/imtihan/panel")
async def imtihan_panel_answer(
    req: ImtihanPanelAnswers, user: TokenPayload = Depends(require_auth)
):
    """A panel member's answers (under a pseudonym), scored by the items' own rules."""
    from imtihan import quwa

    _require_admin(user)
    if any(len(answer) > 4000 for answer in req.answers.values()):
        raise HTTPException(422, "An answer is longer than 4000 characters")
    scored = await quwa.record(req.person, req.answers, by=user.user_id)
    return {"person": req.person, "scored": scored}


@app.delete("/api/imtihan/panel/{person}")
async def imtihan_panel_forget(person: str, user: TokenPayload = Depends(require_auth)):
    """Erase every answer a panel member gave."""
    from imtihan import quwa

    _require_admin(user)
    return {"removed": await asyncio.to_thread(quwa.forget, person)}


class ImtihanPanelInvite(BaseModel):
    person: str | None = Field(None, min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$")
    days: float = Field(14, gt=0, le=60)


@app.post("/api/imtihan/panel/invites")
async def imtihan_panel_invite(req: ImtihanPanelInvite, user: TokenPayload = Depends(require_auth)):
    """A link one person opens to answer the panel's items with no account. The
    code is shown once: only its SHA-256 is kept."""
    from imtihan import quwa

    _require_admin(user)
    made = await asyncio.to_thread(quwa.invite, req.person, user.user_id, req.days)
    return {**made, "path": f"/panel/{made['code']}"}


@app.get("/api/imtihan/panel/invites")
async def imtihan_panel_invites(user: TokenPayload = Depends(require_auth)):
    """Every invite link (never its code), whether it is active and how much was answered."""
    from imtihan import quwa

    _require_admin(user)
    return {"invites": await asyncio.to_thread(quwa.invites)}


@app.delete("/api/imtihan/panel/invites/{invite_id}")
async def imtihan_panel_revoke(invite_id: str, user: TokenPayload = Depends(require_auth)):
    """Close an invite link; the answers given through it are kept."""
    from imtihan import quwa

    _require_admin(user)
    if not await asyncio.to_thread(quwa.revoke, invite_id[:32]):
        raise HTTPException(404, "No invite with that id")
    return {"revoked": invite_id}


class PanelSelfAnswers(BaseModel):
    answers: dict[str, str] = Field(..., min_length=1, max_length=300)


async def _invited(code: str, request: Request) -> dict:
    from imtihan import quwa

    _open_rate_limit(request)
    found: dict | None = await asyncio.to_thread(quwa.invited, code)
    if found is None:
        raise HTTPException(404, "This link is not valid or has expired")
    return found


@app.get("/api/public/panel/{code}")
async def public_panel(code: str, request: Request):
    """The items an invited person answers, and which they already have (no verdicts)."""
    from imtihan import quwa

    found = await _invited(code, request)
    return {
        "person": found["person"],
        "expires": found["expires"],
        "faculties": quwa.faculties(),
        "tasks": await asyncio.to_thread(quwa.panel_tasks),
        "answered": await asyncio.to_thread(quwa.answered_by, found["person"]),
    }


@app.post("/api/public/panel/{code}")
async def public_panel_answer(code: str, req: PanelSelfAnswers, request: Request):
    """An invited person's answers: scored by the items' own rules and kept. The
    first answer to an item is final and no verdict is returned."""
    from imtihan import quwa

    found = await _invited(code, request)
    if any(len(answer) > 4000 for answer in req.answers.values()):
        raise HTTPException(422, "An answer is longer than 4000 characters")
    saved = await quwa.record(found["person"], req.answers, by=f"invite:{found['id']}", final=True)
    return {
        "saved": len(saved),
        "answered": await asyncio.to_thread(quwa.answered_by, found["person"]),
    }


def _open_rate_limit(
    request: Request, scope: str = "public", headers: dict[str, str] | None = None
) -> None:
    client = request.client.host if request.client else "unknown"
    found = wali.check_rate_limit(f"{scope}:{client}")
    if not found["allowed"]:
        raise HTTPException(
            429,
            "Too many requests; try again in a minute",
            headers={
                **(headers or {}),
                "Retry-After": str(found["retry_after"]),
                "RateLimit-Limit": str(found["limit"]),
                "RateLimit-Remaining": "0",
            },
        )


@app.get("/api/public/whatsapp")
async def whatsapp_verify(request: Request):
    """Meta's webhook subscription check (hub.mode, hub.verify_token, hub.challenge)."""
    from gateway import whatsapp

    _open_rate_limit(request)
    bot = _whatsapp_bot
    answer = (
        whatsapp.challenge(dict(request.query_params), bot.config.verify_token) if bot else None
    )
    if answer is None:
        raise HTTPException(403, "Verification failed")
    return Response(content=answer, media_type="text/plain")


@app.post("/api/public/whatsapp")
async def whatsapp_webhook(request: Request):
    """Meta's webhook: accepted only when signed with the app secret."""
    from gateway import whatsapp

    bot = _whatsapp_bot
    if bot is None:
        raise HTTPException(404, "MIZAN is not on WhatsApp")
    body = await _webhook_body(request)  # streamed, capped at 1 MB, before the signature
    if not whatsapp.signed(
        body, request.headers.get("x-hub-signature-256", ""), bot.config.app_secret
    ):
        _open_rate_limit(request)  # unsigned callers are limited; Meta is not
        raise HTTPException(401, "Not signed by Meta")
    try:
        payload = json.loads(body)
    except ValueError:
        raise HTTPException(400, "Not JSON") from None
    return {"accepted": bot.accept(payload) if isinstance(payload, dict) else 0}


_phone_locks: dict[str, asyncio.Lock] = {}


async def _phone_text_turn(found: Any) -> None:
    """One text from a linked phone: a turn of the owner's chat (its words as data),
    answered by a text the owner pays for. Never logs the number or the words."""
    from phone import inbound

    try:
        if not _chat_messages.check(f"user:{found.owner}"):
            return  # a flood of texts (or forged ones) costs the owner nothing more
        user = _owner_token(found.owner)
        admin = bool(user is not None and "admin" in user.roles)
        lock = _phone_locks.setdefault(found.owner, asyncio.Lock())
        async with lock:
            # Counted toward the daily limit before any turn: past it, no turn, no reply.
            refused = await asyncio.to_thread(inbound.admit, found.owner, admin=admin)
            if refused:
                note = await asyncio.to_thread(inbound.notice, found.owner, refused)
                if note:
                    await memory.authorize_session(found.session_id, found.owner, create=True)
                    await memory.save_message(
                        found.session_id,
                        "assistant",
                        note,
                        metadata={"channel": "sms", "status": "notice", "code": refused},
                    )
                return
            answer, held = await _bab_turn(found.owner, found.session_id, found.text, "sms")
        await inbound.reply(
            found.owner, found.sender, answer, held, chat_id=found.session_id, admin=admin
        )
    except Exception:  # noqa: BLE001 - one text must not stop the channel
        logger.exception("[PHONE] text not answered")


@app.post("/api/public/twilio/sms")
async def twilio_sms(request: Request, background_tasks: BackgroundTasks):
    """Twilio's webhook for a text to MIZAN's number: read only when Twilio signed it
    for MIZAN's public address with the account's token (docs/phone.md)."""
    from phone import inbound
    from phone import service as phone

    cfg = phone.config()
    if not cfg.texts():
        raise HTTPException(404, "Texts are not set up on this MIZAN")
    body = await _webhook_body(request)  # streamed, capped at 1 MB, before the signature
    fields = inbound.form(body)
    if not inbound.signed(fields, request.headers.get("x-twilio-signature"), cfg) or not (
        inbound.ours(fields, cfg)
    ):
        _open_rate_limit(request)  # unsigned callers are limited; Twilio is not
        raise HTTPException(403, "Not signed by Twilio for this MIZAN")
    try:
        found = await asyncio.to_thread(inbound.read, fields)
    except Exception:  # noqa: BLE001 - the phone store; Twilio retries a 5xx
        logger.warning("[PHONE] inbound text not read")
        raise HTTPException(503, "Try again later") from None
    if found.kind == "turn":
        # Twilio waits 15 s for this answer; the turn and its reply run after it.
        background_tasks.add_task(_phone_text_turn, found)
    return Response(content=inbound.EMPTY_TWIML, media_type="text/xml")


def _call_ref(ref: str) -> bool:
    """A call's webhook reference as MIZAN makes them (``secrets.token_urlsafe``)."""
    return 16 <= len(ref) <= 64 and ref.isascii() and all(c.isalnum() or c in "-_" for c in ref)


async def _twilio_voice(request: Request, path: str, ref: str) -> tuple[Any, dict[str, list[str]]]:
    """A voice webhook's fields, only when Twilio signed them for MIZAN's address of
    this call with the account's token; 404 while calls are off."""
    from phone import inbound
    from phone import service as phone

    cfg = phone.config()
    if not cfg.calls() or not _call_ref(ref):
        raise HTTPException(404, "Calls are not set up on this MIZAN")
    fields = inbound.form(await _webhook_body(request))
    if not inbound.signed(
        fields, request.headers.get("x-twilio-signature"), cfg, path=path
    ) or not inbound.ours(fields, cfg):
        _open_rate_limit(request)
        raise HTTPException(403, "Not signed by Twilio for this MIZAN")
    return cfg, fields


async def _twiml(make: Callable[[], str]) -> Response:
    try:
        document = await asyncio.to_thread(make)
    except Exception:  # noqa: BLE001 - the phone store; never a number or words in the log
        logger.warning("[PHONE] call words not read")
        from phone import calls

        document = calls.HANGUP
    return Response(content=document, media_type="text/xml")


@app.post("/api/public/twilio/voice/{ref}")
async def twilio_voice(request: Request, ref: str):
    """Twilio asks what a call MIZAN placed says: first that an AI assistant is calling
    for the person and nothing is recorded, then the script and the first question."""
    from phone import calls

    cfg, _ = await _twilio_voice(request, f"{calls.VOICE_PATH}/{ref}", ref)
    return await _twiml(lambda: calls.start(cfg, ref))


@app.post("/api/public/twilio/voice/{ref}/answer/{step}")
async def twilio_voice_answer(request: Request, ref: str, step: int):
    """The callee's spoken answer to one question, as Twilio's words: kept, then the
    next question (or thanks and goodbye)."""
    from phone import calls

    if not 0 <= step < calls.MAX_QUESTIONS:
        raise HTTPException(404, "No such question")
    cfg, fields = await _twilio_voice(request, f"{calls.VOICE_PATH}/{ref}/answer/{step}", ref)
    return await _twiml(lambda: calls.answered(cfg, ref, step, fields))


@app.post("/api/public/twilio/voice/{ref}/status", status_code=204)
async def twilio_voice_status(request: Request, ref: str):
    """Twilio's report of a call's state; when it ends, its cost is settled once."""
    from phone import calls

    cfg, fields = await _twilio_voice(request, f"{calls.VOICE_PATH}/{ref}/status", ref)
    try:
        await asyncio.to_thread(calls.ended, cfg, ref, fields)
    except Exception:  # noqa: BLE001 - Twilio retries a 5xx; the charge is claimed once
        logger.warning("[PHONE] call status not kept")
        raise HTTPException(503, "Try again later") from None
    return Response(status_code=204)


@app.post("/api/public/webhooks/{webhook_id}", status_code=202)
async def public_webhook(webhook_id: str, request: Request, background_tasks: BackgroundTasks):
    """A webhook call from outside (GitHub, a CI, a form): accepted only when the raw
    body is signed with the webhook's secret (`X-Mizan-Signature` or GitHub's
    `X-Hub-Signature-256`, `sha256=<hex HMAC-SHA256>`); runs as its owner, after the answer."""
    from automation.triggers import WebhookRefused

    body = await _webhook_body(request)
    try:
        trigger, payload = trigger_manager.accept(
            webhook_id[:64], body, request.headers, public=True
        )
    except WebhookRefused as refused:
        if refused.status == 401:
            _open_rate_limit(request)  # unsigned callers are limited per address
        raise HTTPException(refused.status, refused.detail) from None
    # A leaked secret still cannot start runs without limit.
    found = wali.check_rate_limit(f"webhook:{trigger.id}")
    if not found["allowed"]:
        raise HTTPException(
            429,
            "Too many calls to this webhook; try again in a minute",
            headers={"Retry-After": str(found["retry_after"])},
        )
    # The run's answer belongs to the owner, not to the caller: it is not returned.
    background_tasks.add_task(trigger_manager.fire, trigger, payload)
    return {"accepted": True, "webhook_id": trigger.id}


@app.get("/api/public/reliability")
async def public_reliability(request: Request):
    """MIZAN's published AGI-test results (aggregates only) and its signed Sakk roots."""
    from imtihan import scorecard

    _open_rate_limit(request)
    return await asyncio.to_thread(scorecard.view)


@app.get("/api/public/reliability/{run_id}")
async def public_reliability_run(run_id: str, request: Request):
    from imtihan import scorecard

    _open_rate_limit(request)
    entry = await asyncio.to_thread(scorecard.get, run_id[:64])
    if entry is None:
        raise HTTPException(404, "No published result with that id")
    return entry


@app.get("/api/public/sakk")
async def public_sakk(request: Request):
    """MIZAN's receipt-signing public key and its recent signed daily roots."""
    from security import sakk

    _open_rate_limit(request)
    store = sakk.store()
    return {"public_key": store.public_key(), "roots": store.roots(30)}


# === SHARE LINKS (docs/sharing.md) ===
# A read-only snapshot of a chat, one answer or a file, opened by anyone with the
# link and no account. The code is shown once and kept only as its SHA-256.

_SHARE_HEADERS = {
    "X-Robots-Tag": "noindex, nofollow",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def _share_code_filter() -> None:
    from sharing import store as share_store

    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(found, share_store.CodeFilter) for found in access.filters):
        access.addFilter(share_store.CodeFilter())


_share_code_filter()


class ShareCreate(BaseModel):
    """A link to one of your chats, to one answer in it (``message_id``) or to one of
    its files (``file_id``): at most one of the two."""

    chat_id: str = Field(..., min_length=1, max_length=100)
    message_id: str | None = Field(None, min_length=1, max_length=100)
    file_id: str | None = Field(None, min_length=1, max_length=100)
    expires_in_days: Literal[1, 7, 30] | None = Field(
        7, description="The link stops opening after 1, 7 or 30 days; null: never."
    )
    title: str | None = Field(None, max_length=120, description="A name for the link.")

    @model_validator(mode="after")
    def _one_thing(self) -> "ShareCreate":
        if self.message_id and self.file_id:
            raise ValueError("Share one answer or one file, not both")
        return self


class ShareUpdate(BaseModel):
    """Take a new snapshot for the same link (``refresh``), set a new expiry counted
    from now (``expires_in_days``), or both."""

    refresh: bool = False
    expires_in_days: Literal[1, 7, 30] | None = None

    @model_validator(mode="after")
    def _something_to_change(self) -> "ShareUpdate":
        if not self.refresh and "expires_in_days" not in self.model_fields_set:
            raise ValueError("Send refresh: true, an expires_in_days, or both")
        return self


def _share_build(
    owner: str, chat_id: str, messages: list[dict], message_id: str | None, title: str
) -> dict | None:
    """A chat or answer snapshot, each answer's tool steps read from its own run record
    (Katib) as plain words. Runs in a thread: the records are read from disk."""
    from security import katib
    from sharing import snapshot as share_snapshot

    def steps_for(run: str) -> list[dict]:
        if not run:
            return []
        try:
            record = katib.replay(owner, run)
        except Exception:  # noqa: BLE001 - no record, no steps; the words are still shared
            return []
        steps: list[dict] = share_snapshot.steps_from_record(record, chat_id)
        return steps

    built: dict | None
    if message_id:
        built = share_snapshot.build_message(messages, message_id, steps_for, title)
    else:
        built = share_snapshot.build_chat(messages, steps_for, title)
    return built


async def _share_snapshot(
    user: TokenPayload,
    chat_id: str,
    message_id: str | None,
    file_id: str | None,
    title: str,
) -> tuple[str, str, dict]:
    """(kind, ref, snapshot) of what a person asks to share. Anything that is not
    theirs, or not in that chat, is 404."""
    from sharing import snapshot as share_snapshot

    await authorize_session(chat_id, user)
    if file_id:
        from api.artifacts import get_artifact

        artifact = await asyncio.to_thread(get_artifact, user_id=user.user_id, artifact_id=file_id)
        if artifact is None or artifact.get("session_id") != chat_id:
            raise HTTPException(404, "No file with that id in this chat")
        built = share_snapshot.build_file(artifact)
        if title.strip():
            built["title"] = share_snapshot.title_from([], title)
        return "file", file_id, built
    messages = await memory.get_messages(chat_id, limit=None)
    found = await asyncio.to_thread(
        _share_build, user.user_id, chat_id, messages, message_id, title
    )
    if found is None:
        raise HTTPException(404, "No answer with that id in this chat")
    if not found.get("messages"):
        raise HTTPException(
            422, {"code": "nothing_to_share", "message": "This chat has no messages yet"}
        )
    return ("message", str(message_id), found) if message_id else ("chat", "", found)


class _NoReceipt(Exception):
    """A share's Sakk receipt could not be written."""


async def _share_receipt(owner: str, kind: str, row: dict, display: str) -> None:
    """A Sakk receipt naming the share and its chat by keyed digests only. No receipt,
    no live link: a failure raises, and the caller undoes or refuses the change."""
    from security import sakk

    def write() -> None:
        mac = sakk.store().mac
        fields = {
            "share": mac(owner, row["id"]),
            "chat": mac(owner, row["chat_id"]),
            "shares": row["kind"],  # chat | message | file ("kind" is the receipt's own)
            "expires": row.get("expires"),
        }
        sakk.record(owner, kind, fields, display)

    try:
        await asyncio.to_thread(write)
    except Exception as exc:
        logger.warning("[SHARE] %s receipt not written: %s", kind, type(exc).__name__)
        raise _NoReceipt from exc


def _receipt_failed(message: str) -> HTTPException:
    return HTTPException(503, {"code": "receipt_failed", "message": message})


@app.post("/api/shares/preview")
async def preview_share(req: ShareCreate, user: TokenPayload = Depends(require_auth)):
    """What a link made now would show, exactly as a reader sees it. Nothing is kept."""
    from sharing import snapshot as share_snapshot

    _, _, built = await _share_snapshot(
        user, req.chat_id, req.message_id, req.file_id, req.title or ""
    )
    view = share_snapshot.public_view({**built, "taken": datetime.now(UTC).isoformat()})
    # For the person only: how many values Satr and the capability-link mask hid.
    return {**view, "hidden": int(built.get("hidden") or 0)}


@app.post("/api/shares", status_code=201)
async def create_share(req: ShareCreate, user: TokenPayload = Depends(require_auth)):
    """A new read-only link. ``code`` is returned this once and kept only as its
    SHA-256: a lost link is revoked and made again."""
    from sharing import store as share_store

    kind, ref, built = await _share_snapshot(
        user, req.chat_id, req.message_id, req.file_id, req.title or ""
    )
    try:
        row, code = await asyncio.to_thread(
            share_store.create,
            user.user_id,
            kind=kind,
            chat_id=req.chat_id,
            ref=ref,
            snapshot=built,
            days=req.expires_in_days,
        )
    except share_store.Full:
        raise HTTPException(
            409,
            {
                "code": "too_many_shares",
                "message": f"You keep {share_store.MAX_SHARES} links; revoke one first",
            },
        ) from None
    try:
        await _share_receipt(user.user_id, "share", row, f"{kind} shared by link")
    except _NoReceipt:
        await asyncio.to_thread(share_store.revoke, user.user_id, row["id"])
        raise _receipt_failed(
            "The link was not made: its receipt could not be written. Try again later."
        ) from None
    return {"share": row, "code": code, "path": f"/s/{code}"}


@app.get("/api/shares")
async def list_shares(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: TokenPayload = Depends(require_auth),
):
    """Your links, newest first, with views and expiry; never their codes."""
    from sharing import store as share_store

    rows, total = await asyncio.to_thread(share_store.listing, user.user_id, limit, offset)
    return {"shares": rows, "total": total, "limit": limit, "offset": offset}


@app.patch("/api/shares/{share_id}")
async def update_share(share_id: str, req: ShareUpdate, user: TokenPayload = Depends(require_auth)):
    """A new snapshot of the same chat, answer or file for the same link, and/or a new
    expiry counted from now. Another person's link is 404."""
    from sharing import store as share_store

    current = await asyncio.to_thread(share_store.get, user.user_id, share_id[:64])
    if current is None:
        raise HTTPException(404, "No link with that id")
    built = None
    if req.refresh:
        _, _, built = await _share_snapshot(
            user, current["chat_id"], current["message_id"], current["file_id"], current["title"]
        )
    expires = (
        share_store.expiry(req.expires_in_days)
        if "expires_in_days" in req.model_fields_set
        else share_store.KEEP
    )
    # The receipt comes first: a change no receipt records is never made.
    try:
        await _share_receipt(
            user.user_id,
            "share_update",
            {**current, "expires": current["expires"] if expires is share_store.KEEP else expires},
            "shared link updated",
        )
    except _NoReceipt:
        raise _receipt_failed(
            "The link was not changed: its receipt could not be written. Try again later."
        ) from None
    row = await asyncio.to_thread(
        share_store.update, user.user_id, current["id"], snapshot=built, expires=expires
    )
    if row is None:
        raise HTTPException(404, "No link with that id")
    return row


@app.delete("/api/shares/{share_id}")
async def revoke_share(share_id: str, user: TokenPayload = Depends(require_auth)):
    """Turn a link off for good: its snapshot and code are deleted."""
    from sharing import store as share_store

    # Off first, then the receipt: a missing receipt must never keep a link open.
    row = await asyncio.to_thread(share_store.revoke, user.user_id, share_id[:64])
    if row is None:
        raise HTTPException(404, "No link with that id")
    try:
        await _share_receipt(user.user_id, "share_revoke", row, "shared link revoked")
    except _NoReceipt:
        raise _receipt_failed(
            "The link is turned off, but its receipt could not be written."
        ) from None
    return {"revoked": row["id"]}


async def _shared(code: str, request: Request, *, count: bool = False) -> tuple[str, dict]:
    """(owner, snapshot) a live code opens. Expired, revoked and unknown codes are the
    same 404, so a reader cannot tell which."""
    from sharing import store as share_store

    _open_rate_limit(request, "public", _SHARE_HEADERS)
    found: tuple[str, dict] | None = await asyncio.to_thread(share_store.opened, code, count=count)
    if found is None:
        raise HTTPException(404, "This link is not valid or was turned off", headers=_SHARE_HEADERS)
    return found


@app.get("/api/public/share/{code}")
async def public_share(code: str, request: Request):
    """A shared snapshot, read with no account. Each answered request counts one view."""
    from sharing import snapshot as share_snapshot

    _, snapshot = await _shared(code, request, count=True)
    return JSONResponse(share_snapshot.public_view(snapshot), headers=_SHARE_HEADERS)


@app.get("/api/public/share/{code}/images/{sha}")
async def public_share_image(code: str, sha: str, request: Request):
    """An image a shared snapshot shows, only through its code; no other image. A live
    code's pictures have their own budget (``store.PictureBudget``), so a page of them
    loads whole; a wrong code counts against the address's public bucket."""
    from sharing import store as share_store

    found = await asyncio.to_thread(share_store.pictures, code)
    if found is None:
        _open_rate_limit(request, "public", _SHARE_HEADERS)
        raise HTTPException(404, "This link is not valid or was turned off", headers=_SHARE_HEADERS)
    owner, shown = found
    client = request.client.host if request.client else "unknown"
    wait = share_store.picture_budget.take(share_store.digest(code), client, len(shown))
    if wait:
        raise HTTPException(
            429,
            "Too many requests; try again in a minute",
            headers={**_SHARE_HEADERS, "Retry-After": str(wait)},
        )
    image = await asyncio.to_thread(basar.load, owner, sha) if sha in shown else None
    if image is None:
        raise HTTPException(404, "Image not found", headers=_SHARE_HEADERS)
    return Response(
        content=image.data,
        media_type=image.media_type,
        headers={**_SHARE_HEADERS, "X-Content-Type-Options": "nosniff"},
    )


@app.get("/api/public/share/{code}/file")
async def public_share_file(code: str, request: Request):
    """A shared file as a download with its name. Text is sent as plain text, so a
    shared page or script never runs on MIZAN's own address."""
    from urllib.parse import quote

    from sharing import snapshot as share_snapshot

    _, snapshot = await _shared(code, request)
    if snapshot.get("kind") != "file":
        raise HTTPException(404, "This link has no file", headers=_SHARE_HEADERS)
    data, media, name = share_snapshot.download(snapshot)
    plain = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\' else "_" for ch in name)
    return Response(
        content=data,
        media_type=media,
        headers={
            **_SHARE_HEADERS,
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": (
                f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"
            ),
        },
    )


# === SAKK (صك) — tamper-evident action receipts ===


async def _sakk_daily() -> None:
    """Sign a checkpoint of every chain's head: each day, and within ten
    minutes of any chain moving (nothing is signed when nothing changed)."""
    from security import katib, sakk

    last_prune = 0.0
    while True:
        try:
            await asyncio.to_thread(sakk.store().sign_day)
        except Exception:  # noqa: BLE001 - signing is retried at the next check
            logger.warning("[SAKK] checkpoint not signed", exc_info=True)
        if time.time() - last_prune > 86400:
            # Katib: every person's run records past MIZAN_RUN_RECORD_DAYS, once a day.
            last_prune = time.time()
            try:
                await asyncio.to_thread(katib.prune_all)
            except Exception:  # noqa: BLE001 - tried again tomorrow
                logger.warning("[KATIB] run records not pruned", exc_info=True)
            from security import escalation

            try:
                # Answered and closed escalations past their 90 days.
                await asyncio.to_thread(escalation.prune)
            except Exception:  # noqa: BLE001 - tried again tomorrow
                logger.warning("[ESCALATION] old cases not pruned", exc_info=True)
        await asyncio.sleep(600)


@app.get("/api/sakk")
async def sakk_receipts(
    limit: int = 50, before: int | None = None, user: TokenPayload = Depends(require_auth)
):
    """Your action receipts, newest first: tool, outcome, time and chain hash."""
    from security import sakk

    store = sakk.store()
    return {
        "receipts": await asyncio.to_thread(store.receipts, user.user_id, limit, before),
        "public_key": await asyncio.to_thread(store.public_key),
    }


@app.get("/api/sakk/verify")
async def sakk_verify(user: TokenPayload = Depends(require_auth)):
    """Recompute your whole chain and say whether every receipt still holds."""
    from security import sakk

    return await asyncio.to_thread(sakk.store().verify, user.user_id)


@app.get("/api/sakk/verify/all")
async def sakk_verify_all(user: TokenPayload = Depends(require_auth)):
    from security import sakk

    _require_admin(user)
    store = sakk.store()

    def check() -> dict:
        results = {owner: store.verify(owner) for owner in store.owners()}
        return {
            "chains": len(results),
            "ok": all(item["ok"] for item in results.values()),
            "broken": {owner: item for owner, item in results.items() if not item["ok"]},
        }

    return await asyncio.to_thread(check)


@app.get("/api/sakk/export")
async def sakk_export(user: TokenPayload = Depends(require_auth)):
    """Your chain, your digest key and MIZAN's signed proof, to check anywhere
    with scripts/verify_sakk.py."""
    from security import sakk

    data = await asyncio.to_thread(sakk.store().export, user.user_id)
    return JSONResponse(
        data, headers={"Content-Disposition": 'attachment; filename="mizan-sakk.json"'}
    )


class Arc3PlayRequest(BaseModel):
    game_id: str | None = Field(None, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    max_actions: int = Field(400, ge=10, le=2000)


@app.get("/api/imtihan/arc3")
async def imtihan_arc3_status(user: TokenPayload = Depends(require_auth)):
    from imtihan.games import arc3

    _require_admin(user)
    return {"configured": arc3.configured(), "api": arc3.BASE_URL}


@app.post("/api/imtihan/arc3")
async def imtihan_arc3_play(req: Arc3PlayRequest, user: TokenPayload = Depends(require_auth)):
    """MIZAN's explorer plays one official ARC-AGI-3 game (needs ARC_API_KEY)."""
    import httpx

    from imtihan.games import arc3

    _require_admin(user)
    if not arc3.configured():
        raise HTTPException(409, "Set ARC_API_KEY to play ARC-AGI-3 games")
    try:
        return await arc3.play(req.game_id, req.max_actions)
    except (arc3.Arc3Error, httpx.HTTPError) as exc:
        raise HTTPException(502, str(exc)[:300]) from exc


# === AUTOMATION (Qadr) ===


def _automation_visible(user: TokenPayload, owner_id: str | None) -> bool:
    """A job or trigger is its owner's; administrators see and change every one."""
    return user.has_role("admin") or (bool(owner_id) and owner_id == user.user_id)


def _owned_job(user: TokenPayload, job_id: str):
    job = scheduler.get_job(job_id)
    if job is None or not _automation_visible(user, job.owner_id):
        raise HTTPException(404, "Job not found")
    return job


def _owned_trigger(user: TokenPayload, webhook_id: str):
    trigger = trigger_manager.get(webhook_id)
    if trigger is None or not _automation_visible(user, trigger.owner_id):
        raise HTTPException(404, "Webhook not found")
    return trigger


def _checked_cron(cron: str, user: TokenPayload) -> str:
    """A schedule that can be kept: 5 cron fields, a day that exists, and, for everyone
    but administrators, no two runs closer than ``min_interval_minutes()``."""
    from automation import qadr

    if not qadr.valid_cron(cron):
        raise HTTPException(
            422, "Enter 5 cron fields: minute hour day month weekday (for example 0 9 * * *)"
        )
    if qadr.never_runs(cron):
        raise HTTPException(
            422,
            {
                "code": "schedule_never_runs",
                "message": "This schedule would never run: it names a day that does not "
                "exist (such as 31 February). Choose another day.",
            },
        )
    if not user.has_role("admin"):
        least = qadr.min_interval_minutes()
        gap = qadr.shortest_gap(cron)
        if gap is not None and gap < least:
            raise HTTPException(
                422,
                {
                    "code": "schedule_too_often",
                    "message": f"Schedules can run at most {qadr.interval_words(least)}. "
                    "Choose a schedule with more time between runs.",
                },
            )
    return cron


_WEBHOOK_MAX_BODY = 1_000_000


async def _webhook_body(request: Request) -> bytes:
    """The raw bytes, exactly as sent: the signature covers these, not a re-encoding."""
    try:
        declared = int(request.headers.get("content-length") or 0)
    except ValueError:
        declared = 0
    if declared > _WEBHOOK_MAX_BODY:
        raise HTTPException(413, "Webhook payloads are limited to 1 MB")
    # Read as a stream and stop at the cap: a chunked upload sends no
    # Content-Length, and buffering it whole first would let anyone fill memory.
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > _WEBHOOK_MAX_BODY:
            raise HTTPException(413, "Webhook payloads are limited to 1 MB")
        chunks.append(chunk)
    return b"".join(chunks)


def max_jobs() -> int:
    """Scheduled jobs one person may keep (``MIZAN_AUTOMATION_MAX_JOBS``, 1-500, default
    20), read on each save so an administrator's change applies without a restart."""
    try:
        value = int(os.getenv("MIZAN_AUTOMATION_MAX_JOBS", "") or 20)
    except ValueError:
        value = 20
    return max(1, min(value, 500))


def _min_interval() -> int:
    from automation.qadr import min_interval_minutes

    return int(min_interval_minutes())


@app.get("/api/automation/jobs")
async def list_jobs(
    user: TokenPayload = Depends(require_auth),
    # Annotated keeps the defaults plain ints, so the route is still callable directly.
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Your scheduled jobs (administrators: everyone's), each with its owner, a page at
    a time (oldest first)."""
    visible = [job for job in scheduler.list_jobs() if _automation_visible(user, job["owner_id"])]
    return {
        "jobs": visible[offset : offset + limit],
        "total": len(visible),
        "limit": limit,
        "offset": offset,
        "max_jobs": max_jobs(),
        # The least time between two runs of your jobs (none for administrators): the
        # schedule picker offers nothing closer.
        "min_interval_minutes": None if user.has_role("admin") else _min_interval(),
    }


@app.get("/api/automation/jobs/{job_id}/runs")
async def list_job_runs(
    job_id: str,
    user: TokenPayload = Depends(require_auth),
    limit: Annotated[int, Query(ge=1, le=10)] = 10,
):
    """One of your jobs' last runs, newest first: when, how it ended (done, held,
    failed), its chat, its run record and the agent that ran it (with a note when it
    was not the one chosen)."""
    _owned_job(user, job_id)
    return {"runs": scheduler.runs(job_id, limit)}


@app.post("/api/automation/jobs")
async def create_job(req: ScheduleJobRequest, user: TokenPayload = Depends(require_auth)):
    """Create a scheduled job; it runs as you, and what needs you is held for you.
    On one of your projects (``workspace_id``), checked now and at each run, or on a
    fresh copy of it each run (``fresh_copy``, counted against your project quota)."""
    from workspace import jobs

    _checked_cron(req.cron, user)
    if req.agent_id:
        _visible_agent(user, req.agent_id)
    limit = max_jobs()
    kept = sum(1 for job in scheduler.list_jobs() if job.get("owner_id") == user.user_id)
    if kept >= limit:
        raise HTTPException(
            409,
            {
                "code": "job_limit",
                "message": f"You have {kept} scheduled jobs, the most one person may keep "
                f"({limit}). Delete one you no longer need, then save this one.",
            },
        )
    jobs.check_saved(user.user_id, req.workspace_id, req.fresh_copy)
    job = await scheduler.add_job(
        req.name,
        req.cron,
        req.task,
        req.agent_id,
        owner_id=user.user_id,
        workspace_id=req.workspace_id,
        fresh_copy=req.fresh_copy,
        tz=req.tz,
    )
    wali.audit.log("job_created", {"name": req.name, "cron": req.cron, "owner": user.user_id})
    return job.to_dict()


@app.patch("/api/automation/jobs/{job_id}")
async def update_job(
    job_id: str, req: JobUpdateRequest, user: TokenPayload = Depends(require_auth)
):
    """Change or pause one of your jobs. An administrator saving a job that has no
    owner (made before jobs had owners) becomes its owner. Its project (or a fresh copy
    of it) is changed only by the job's owner, checked as when the job is saved."""
    from workspace import jobs

    job = _owned_job(user, job_id)
    changes = req.model_dump(exclude_none=True, exclude={"workspace_id", "fresh_copy"})
    if "tz" in req.model_fields_set:
        changes["tz"] = req.tz  # sent as null: back to UTC
    if "cron" in changes:
        _checked_cron(changes["cron"], user)
    if changes.get("agent_id"):
        _visible_agent(user, changes["agent_id"])
    if job.owner_id is None:
        changes["owner_id"] = user.user_id  # only an administrator reaches an ownerless job
    project_sent = {"workspace_id", "fresh_copy"} & req.model_fields_set
    if project_sent:
        owner = changes.get("owner_id") or job.owner_id
        if owner != user.user_id:
            # Projects are in their owner's own space: another person, an administrator
            # included, cannot point someone's job at one.
            raise HTTPException(403, "Only the job's owner can change its project")
        workspace_id = req.workspace_id if "workspace_id" in project_sent else job.workspace_id
        fresh_copy = req.fresh_copy if req.fresh_copy is not None else job.fresh_copy
        if "workspace_id" in project_sent and req.workspace_id is None and req.fresh_copy is None:
            fresh_copy = False  # no project, so no copy of one
        jobs.check_saved(owner, workspace_id, bool(fresh_copy))
        changes["workspace_id"] = workspace_id
        changes["fresh_copy"] = bool(fresh_copy and workspace_id)
    updated = await scheduler.update_job(job_id, **changes)
    if updated is None:
        raise HTTPException(404, "Job not found")
    wali.audit.log(
        "job_updated",
        {
            "id": job_id,
            "owner": updated.owner_id,
            **(
                {"workspace_id": updated.workspace_id, "fresh_copy": updated.fresh_copy}
                if project_sent
                else {}
            ),
        },
    )
    return updated.to_dict()


@app.delete("/api/automation/jobs/{job_id}")
async def delete_job(job_id: str, user: TokenPayload = Depends(require_auth)):
    """Remove one of your scheduled jobs"""
    _owned_job(user, job_id)
    removed = await scheduler.remove_job(job_id)
    if not removed:
        raise HTTPException(404, "Job not found")
    return {"deleted": job_id}


def _job_copies(user: TokenPayload, job_id: str) -> list[dict]:
    """The copies one of your own jobs made, newest first. Copies are projects in the
    owner's own space, so only the owner sees them: an administrator who can see the
    job gets 403, not someone else's projects."""
    from workspace import jobs

    job = _owned_job(user, job_id)
    if job.owner_id != user.user_id:
        raise HTTPException(403, "Only the job's owner can see or delete its copies")
    # A copy made before copies named their job could be any fresh-copy job's on the
    # project: it counts only when this is the owner's only one (D-0080).
    alike = [
        other
        for other in scheduler.list_jobs()
        if other.get("owner_id") == user.user_id
        and other.get("fresh_copy")
        and other.get("workspace_id") == job.workspace_id
    ]
    legacy = bool(job.fresh_copy and job.workspace_id) and len(alike) == 1
    return cast(list[dict], jobs.job_copies(user.user_id, job.id, job.workspace_id, legacy))


def _copy_item(item: dict) -> dict:
    return {"id": item["id"], "name": item.get("name"), "created_at": item.get("created_at")}


@app.get("/api/automation/jobs/{job_id}/copies")
async def list_job_copies(job_id: str, user: TokenPayload = Depends(require_auth)):
    """The projects one of your fresh-copy jobs made, newest first, and the one that
    "Delete old copies" keeps (the newest)."""
    copies = await asyncio.to_thread(_job_copies, user, job_id)
    return {
        "copies": [_copy_item(item) for item in copies],
        "kept": copies[0]["id"] if copies else None,
    }


@app.delete("/api/automation/jobs/{job_id}/copies")
async def delete_job_copies(job_id: str, user: TokenPayload = Depends(require_auth)):
    """Delete every copy one of your jobs made except the newest, as the Code page
    deletes a project (its sandbox session stopped first). A copy a run is working in
    is skipped (``busy``); running it again deletes nothing more."""
    from api.coding_workspace import remove_project

    if not user.has_min_role("user"):
        raise HTTPException(403, "Project editing requires the user or administrator role")
    copies = await asyncio.to_thread(_job_copies, user, job_id)
    deleted: list[str] = []
    busy: list[str] = []
    failed: list[str] = []
    for item in copies[1:]:
        try:
            await remove_project(user.user_id, item["id"])
        except HTTPException as exc:
            if exc.status_code == 409:
                busy.append(item["id"])
            elif exc.status_code == 404:
                continue  # deleted meanwhile: nothing left to do
            else:
                failed.append(item["id"])
        except OSError:
            failed.append(item["id"])
        else:
            deleted.append(item["id"])
    wali.audit.log(
        "job_copies_deleted",
        {"id": job_id, "owner": user.user_id, "deleted": len(deleted), "busy": len(busy),
         "failed": len(failed)},
    )  # fmt: skip
    return {
        "deleted": deleted,
        "kept": copies[0]["id"] if copies else None,
        "busy": busy,
        "failed": failed,
    }


@app.get("/api/automation/webhooks")
async def list_webhooks(user: TokenPayload = Depends(require_auth)):
    """Your webhook triggers (administrators: everyone's); secrets are masked"""
    return {
        "webhooks": [
            hook
            for hook in trigger_manager.list_webhooks()
            if _automation_visible(user, hook["owner_id"])
        ]
    }


@app.post("/api/automation/webhooks")
async def create_webhook(req: WebhookCreateRequest, user: TokenPayload = Depends(require_auth)):
    """Create a webhook trigger that runs as you. With a secret (yours, or
    `signed: true` for a new one) it is called at /api/public/webhooks/{id} and
    accepts only calls signed with it; the secret is in this answer only."""
    from automation import webhooks

    if req.agent_id:
        _visible_agent(user, req.agent_id)
    secret = req.secret or (webhooks.new_secret() if req.signed else None)
    webhook = await trigger_manager.register_webhook(
        req.name, req.task_template, req.agent_id, secret, owner_id=user.user_id
    )
    wali.audit.log(
        "webhook_created", {"name": req.name, "signed": webhook.signed, "owner": user.user_id}
    )
    return {**webhook.to_dict(), "secret": secret}


@app.patch("/api/automation/webhooks/{webhook_id}")
async def update_webhook(
    webhook_id: str, req: WebhookUpdateRequest, user: TokenPayload = Depends(require_auth)
):
    """Change or pause one of your webhooks. An administrator saving one that has
    no owner becomes its owner."""
    trigger = _owned_trigger(user, webhook_id)
    changes = req.model_dump(exclude_none=True)
    if changes.get("agent_id"):
        _visible_agent(user, changes["agent_id"])
    if trigger.owner_id is None:
        changes["owner_id"] = user.user_id
    updated = trigger_manager.update(webhook_id, **changes)
    if updated is None:
        raise HTTPException(404, "Webhook not found")
    wali.audit.log("webhook_updated", {"id": webhook_id, "owner": updated.owner_id})
    return updated.to_dict()


@app.delete("/api/automation/webhooks/{webhook_id}")
async def delete_webhook(webhook_id: str, user: TokenPayload = Depends(require_auth)):
    """Remove one of your webhooks"""
    _owned_trigger(user, webhook_id)
    if not trigger_manager.remove(webhook_id):
        raise HTTPException(404, "Webhook not found")
    return {"deleted": webhook_id}


@app.post("/api/automation/webhooks/{webhook_id}/trigger")
async def trigger_webhook(
    webhook_id: str, request: Request, user: TokenPayload = Depends(require_auth)
):
    """Run one of your webhooks now, as its owner (a signed one still needs its signature)"""
    from automation.triggers import WebhookRefused

    _owned_trigger(user, webhook_id)
    body = await _webhook_body(request)
    try:
        trigger, payload = trigger_manager.accept(webhook_id, body, request.headers, public=False)
    except WebhookRefused as refused:
        raise HTTPException(refused.status, refused.detail) from None
    return await trigger_manager.fire(trigger, payload)


# === SKILLS (Hikmah) ===


@app.get("/api/skills")
async def list_skills(user: TokenPayload | None = Depends(get_current_user)):
    """List all available skills"""
    return {"skills": skill_registry.list_skills()}


@app.post("/api/skills/install")
async def install_skill(
    req: SkillInstallRequest, user: TokenPayload | None = Depends(get_current_user)
):
    """Install a skill"""
    result = skill_registry.install_skill(req.name)
    if result:
        wali.audit.log("skill_installed", {"name": req.name})
        return {"installed": True, "name": req.name}
    raise HTTPException(404, "Skill not found")


@app.post("/api/skills/uninstall")
async def uninstall_skill(
    req: SkillInstallRequest, user: TokenPayload | None = Depends(get_current_user)
):
    """Uninstall a skill"""
    result = skill_registry.uninstall_skill(req.name)
    if result:
        wali.audit.log("skill_uninstalled", {"name": req.name})
        return {"uninstalled": True, "name": req.name}
    raise HTTPException(404, "Skill not found")


class SkillExecuteRequest(BaseModel):
    model_config = {"extra": "allow"}

    skill: str = Field(..., min_length=1, max_length=200)
    action: str | None = None


@app.post("/api/skills/execute")
async def execute_skill(
    req: SkillExecuteRequest, user: TokenPayload | None = Depends(get_current_user)
):
    """Execute a skill action — routes to the appropriate built-in skill"""
    skill = skill_registry.get_skill(req.skill)
    if not skill:
        raise HTTPException(404, f"Skill '{req.skill}' not found")

    # Build params from request (exclude 'skill' key)
    params = req.model_dump(exclude={"skill"})
    try:
        result = await skill.execute(params)
        return result
    except Exception as e:
        raise HTTPException(500, f"Skill execution error: {str(e)}") from e


# === SKILL RECORDER (Tadwin): a run or a browser recording into a reviewed skill ===
# docs/skill-recorder.md. Every route is the caller's own (another person's run or draft
# is a 404), open to every signed-in person (``_OWNER_WRITES``). A draft is not a skill
# until its person saves it.

from agent_skills.recorder import Recording as SkillRecording  # noqa: E402


class SkillDraftFromRun(BaseModel):
    model_config = {"extra": "forbid"}

    run_id: str = Field(pattern=r"^[0-9a-f]{32}$")


class SkillDraftInputChange(BaseModel):
    model_config = {"extra": "forbid"}

    name: str = Field(min_length=1, max_length=40)
    rename: str | None = Field(None, max_length=40)
    label: str | None = Field(None, max_length=80)
    remove: bool = False


class SkillDraftStepChange(BaseModel):
    model_config = {"extra": "forbid"}

    n: int = Field(ge=1, le=100)
    asks_first: bool | None = None
    remove: bool = False


class SkillDraftChange(BaseModel):
    model_config = {"extra": "forbid"}

    name: str | None = Field(None, max_length=64)
    description: str | None = Field(None, max_length=1024)
    when_to_use: str | None = Field(None, max_length=500)
    parameters: list[SkillDraftInputChange] | None = Field(None, max_length=40)
    steps: list[SkillDraftStepChange] | None = Field(None, max_length=100)


class SkillDraftOut(BaseModel):
    id: str
    name: str
    description: str
    when_to_use: str
    source: dict
    request: str
    parameters: list[dict]
    steps: list[dict]
    preview: dict
    findings: list[dict]
    created: float
    updated: float


class SkillDraftPage(BaseModel):
    items: list[SkillDraftOut]
    total: int
    limit: int
    offset: int


class SkillDraftSaved(BaseModel):
    name: str
    digest: str
    held: bool


class SkillDraftDeleted(BaseModel):
    deleted: bool


def _draft_error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


def _draft_id(draft_id: str) -> str:
    import re

    if not re.fullmatch(r"[0-9a-f]{32}", draft_id):
        raise HTTPException(404, "Draft not found")
    return draft_id


async def _skill_drafts(work: Any, *args: Any, **kwargs: Any) -> Any:
    """A draft-store call off the event loop, its refusals as typed errors."""
    import sqlite3

    from agent_skills import drafts

    try:
        return await asyncio.to_thread(work, *args, **kwargs)
    except drafts.DraftError as exc:
        status = 409 if exc.code in {"name_taken", "too_many_drafts"} else 422
        raise _draft_error(status, exc.code, exc.message) from None
    except (sqlite3.Error, OSError, ValueError) as exc:
        logger.warning("[RECORDER] draft store unavailable: %s", type(exc).__name__)
        raise _draft_error(
            503, "store_unavailable", "Your skill drafts cannot be read right now; try again."
        ) from None


def _skill_prose(user: TokenPayload):
    """The person's own default agent's model names the skill (their budget); a model
    that cannot answer leaves the prose MIZAN made from their words."""
    from tadbir.lisan import Lisan

    async def ask(system: str, text: str, tokens: int, task: str) -> str:
        template = await _default_agent_for(user.user_id)
        if template is None:
            raise RuntimeError("no agent")
        agent = await chat_agent_for(user, template)
        binding = bind_principal(user)
        try:
            return str(await Lisan(agent).ask(system, text, tokens, task=task))
        finally:
            reset_principal(binding)

    return ask


def _recorder_rate(user: TokenPayload) -> None:
    key = f"user:{user.user_id}"
    if not _chat_messages.check(key):
        raise HTTPException(429, "Too many requests; wait a moment",
                            headers=_rate_headers(_chat_messages, key))  # fmt: skip


@app.post("/api/skills/drafts", response_model=SkillDraftOut)
async def create_skill_draft(req: SkillDraftFromRun, user: TokenPayload = Depends(require_auth)):
    """A draft skill from one of the caller's finished runs (its Katib record)."""
    from agent_skills import drafts, recorder
    from memory import stateless

    _recorder_rate(user)
    with await owner_consent(user.user_id):
        learns = stateless.learns()
    if not learns:
        raise _draft_error(
            409, "learning_off", "Learning is off for you, so MIZAN keeps nothing from your runs."
        )
    try:
        draft = await asyncio.to_thread(recorder.from_run, user.user_id, req.run_id)
    except recorder.NotRecordable as exc:
        raise _draft_error(409, exc.code, exc.message) from None
    if draft is None:
        raise HTTPException(404, "Run not found")
    draft = await recorder.with_prose(draft, _skill_prose(user))
    return await _skill_drafts(drafts.create, user.user_id, draft)


@app.post("/api/skills/recordings", response_model=SkillDraftOut)
async def record_skill(req: SkillRecording, user: TokenPayload = Depends(require_auth)):
    """A draft skill from browser steps the caller's paired device recorded: a field
    names its parameter, never what was typed (a ``value`` is refused, 422)."""
    from agent_skills import drafts, recorder

    _recorder_rate(user)
    try:
        draft = recorder.from_recording(req)
    except recorder.NotRecordable as exc:
        raise _draft_error(422, exc.code, exc.message) from None
    draft = await recorder.with_prose(draft, _skill_prose(user))
    return await _skill_drafts(drafts.create, user.user_id, draft)


@app.get("/api/skills/drafts", response_model=SkillDraftPage)
async def list_skill_drafts(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0, le=10_000),
    user: TokenPayload = Depends(require_auth),
):
    from agent_skills import drafts

    items, total = await _skill_drafts(drafts.page, user.user_id, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@app.get("/api/skills/drafts/{draft_id}", response_model=SkillDraftOut)
async def get_skill_draft(draft_id: str, user: TokenPayload = Depends(require_auth)):
    from agent_skills import drafts

    found = await _skill_drafts(drafts.get, user.user_id, _draft_id(draft_id))
    if found is None:
        raise HTTPException(404, "Draft not found")
    return found


@app.patch("/api/skills/drafts/{draft_id}", response_model=SkillDraftOut)
async def change_skill_draft(
    draft_id: str, req: SkillDraftChange, user: TokenPayload = Depends(require_auth)
):
    """The caller's edits: name, description, when to use it, inputs (rename, label,
    remove) and steps (remove; a step that changes something always asks first)."""
    from agent_skills import drafts

    changes = req.model_dump(exclude_none=True)
    changed = await _skill_drafts(drafts.update, user.user_id, _draft_id(draft_id), changes)
    if changed is None:
        raise HTTPException(404, "Draft not found")
    return changed


@app.post("/api/skills/drafts/{draft_id}/save", response_model=SkillDraftSaved)
async def save_skill_draft(draft_id: str, user: TokenPayload = Depends(require_auth)):
    """Write the draft as the caller's skill. One Amanah finds an instruction in waits
    for their Trust, as any such skill does."""
    from agent_skills import drafts

    saved = await _skill_drafts(drafts.save, user.user_id, _draft_id(draft_id))
    if saved is None:
        raise HTTPException(404, "Draft not found")
    wali.audit.log("skill_recorded", {"name": saved["name"], "held": saved["held"]})
    return saved


@app.delete("/api/skills/drafts/{draft_id}", response_model=SkillDraftDeleted)
async def delete_skill_draft(draft_id: str, user: TokenPayload = Depends(require_auth)):
    from agent_skills import drafts

    if not await _skill_drafts(drafts.delete, user.user_id, _draft_id(draft_id)):
        raise HTTPException(404, "Draft not found")
    return {"deleted": True}


# === GATEWAY (Bab) ===


@app.get("/api/gateway/status")
async def gateway_status(user: TokenPayload | None = Depends(get_current_user)):
    """Get gateway status"""
    return {
        "status": "online",
        "channels": 1,  # WebChat always active
        "sessions": len(active_sessions),
        "connections": len(manager.connections),
    }


@app.get("/api/gateway/channels")
async def list_channels(user: TokenPayload | None = Depends(get_current_user)):
    """Every channel with its real state."""
    return {"channels": [_channel_state(name) for name in ("webchat", *_CHANNEL_TOKENS)]}


# ===== NAFS 7-LEVEL ENDPOINTS =====


@app.get("/api/nafs/tiers")
async def get_nafs_tiers():
    """Get all 7 Nafs tiers and their permission mappings."""
    tiers = []
    for level in range(1, 8):
        tiers.append(izn.get_nafs_tier_info(level))
    return {"tiers": tiers}


@app.get("/api/nafs/{agent_id}")
async def get_nafs_status(agent_id: str):
    """Get 7-level Nafs status for an agent."""
    if agent_id not in active_agents:
        raise HTTPException(404, "Agent not found")
    agent = active_agents[agent_id]
    names = {
        1: "Ammara",
        2: "Lawwama",
        3: "Mulhama",
        4: "Mutmainna",
        5: "Radiya",
        6: "Mardiyya",
        7: "Kamila",
    }
    return {
        "agent_id": agent_id,
        "nafs_level": agent.nafs_level,
        "nafs_name": names.get(agent.nafs_level, "Ammara"),
        "success_rate": round(agent.success_rate, 3),
        "total_tasks": agent.total_tasks,
        "ruh_energy": agent.ruh.get_state(agent_id).energy,
        "ihsan_eligible": agent.ihsan.is_eligible(agent.nafs_level),
        "permissions": izn.check_nafs_permission(agent.nafs_level, "bash"),
    }


@app.get("/api/nafs/{agent_id}/faculties")
async def get_agent_faculties(agent_id: str):
    """Get al-Insan faculty state for an agent: Hikmah wisdom and principles.

    Basira (insight) and Hawa (restraint) are per-task signals returned in the
    /api/chat and task results; this endpoint surfaces the persistent faculties.
    """
    if agent_id not in active_agents:
        raise HTTPException(404, "Agent not found")
    agent = active_agents[agent_id]
    hikmah_stats = {}
    principles = []
    try:
        hikmah_stats = agent.hikmah_engine.stats()
        principles = [p.to_dict() for p in agent.hikmah_engine.distill()[:10]]
    except Exception:
        pass
    return {
        "agent_id": agent_id,
        "hikmah": hikmah_stats,
        "applicable_principles": principles,
    }


# ===== YAQIN CERTAINTY ENDPOINTS =====


class YaqinTagRequest(BaseModel):
    content: str
    source: str = "inference"  # inference | observation | proven
    confidence: float = 0.5
    pattern_id: str = ""


@app.post("/api/yaqin/tag")
async def tag_with_yaqin(req: YaqinTagRequest):
    """Tag a piece of knowledge with its Yaqin certainty level."""
    if req.source == "proven":
        tag = yaqin_engine.tag_proven(
            req.content, req.pattern_id or "api", confidence=req.confidence
        )
    elif req.source == "observation":
        tag = yaqin_engine.tag_observation(req.content, confidence=req.confidence)
    else:
        tag = yaqin_engine.tag_inference(req.content, confidence=req.confidence)
    return {"tag": tag.to_dict()}


@app.get("/api/yaqin/stats")
async def yaqin_stats():
    """Get Yaqin engine statistics."""
    return {"stats": yaqin_engine.stats()}


# ===== COGNITIVE METHOD ENDPOINTS =====


class CognitiveRouteRequest(BaseModel):
    query: str
    context: str = ""


@app.post("/api/cognitive/route")
async def route_cognitive_method(req: CognitiveRouteRequest):
    """Route a query to the best Quranic cognitive method."""
    method = select_method(req.query)
    return {
        "method": method.value,
        "description": {
            "tafakkur": "Deep analytical thinking",
            "tadabbur": "Contextual contemplation",
            "istidlal": "Logical deduction",
            "qiyas": "Analogical reasoning",
            "ijma": "Consensus building",
        }.get(method.value, "Unknown"),
    }


# ===== QALB EMOTIONAL INTELLIGENCE ENDPOINTS =====


class QalbAnalyzeRequest(BaseModel):
    message: str
    user_id: str = ""


@app.post("/api/qalb/analyze")
async def analyze_emotion(req: QalbAnalyzeRequest, user: TokenPayload = Depends(require_auth)):
    """Analyze emotional state from a message."""
    reading = qalb_engine.analyze(req.message)
    if req.user_id and req.user_id != user.user_id and not user.has_role("admin"):
        raise HTTPException(403, "Cannot modify another user's emotional history")
    qalb_engine.record(req.user_id or user.user_id, reading)
    return {"reading": reading.to_dict()}


@app.get("/api/qalb/trend/{user_id}")
async def emotional_trend(user_id: str, user: TokenPayload = Depends(require_auth)):
    """Get emotional trend for a user."""
    if user_id != user.user_id and not user.has_role("admin"):
        raise HTTPException(403, "Cannot read another user's emotional history")
    trend = qalb_engine.get_trend(user_id)
    return {"trend": trend}


# ===== FEDERATION ENDPOINTS =====


@app.get("/api/federation/status")
async def federation_status():
    """Get federation network status."""
    # Register active agents with federation
    for aid, agent in active_agents.items():
        federation.register_agent(
            aid,
            agent.name,
            agent.role,
            list(agent.tools.keys()),
            agent.nafs_level,
            agent.success_rate,
        )
    return federation.get_status()


class DiscoverRequest(BaseModel):
    capabilities: list[str] = []


@app.post("/api/federation/discover")
async def discover_agents(req: DiscoverRequest):
    """Discover agents by capability."""
    matches = federation.discover(req.capabilities)
    return {"agents": [m.to_dict() for m in matches]}


class FederationTaskRequest(BaseModel):
    task: str = Field(..., description="Task to route to best agent")
    session_id: str = ""


@app.post("/api/federation/route")
async def federation_route_task(
    req: FederationTaskRequest,
    background_tasks: BackgroundTasks,
    user: TokenPayload | None = Depends(get_current_user),
):
    """Route a task to the best agent via Federation intelligence.

    Uses agent capabilities, success rates, and energy levels to select
    the optimal agent, then executes the task.
    """
    # Register all agents with federation first
    for aid, agent in active_agents.items():
        federation.register_agent(
            aid,
            agent.name,
            agent.role,
            list(agent.tools.keys()),
            agent.nafs_level,
            agent.success_rate,
        )

    # Discover best agent for this task
    task_lower = req.task.lower()
    capabilities = []
    if any(w in task_lower for w in ["code", "script", "python"]):
        capabilities = ["python_exec", "write_file", "bash"]
    elif any(w in task_lower for w in ["search", "browse", "web"]):
        capabilities = ["web_search", "web_browse", "http_get"]
    elif any(w in task_lower for w in ["analyze", "research"]):
        capabilities = ["web_search", "read_file", "python_exec"]
    else:
        capabilities = ["bash", "http_get"]

    matches = federation.discover(capabilities)
    if not matches:
        # Fallback to first available agent
        agent_id = list(active_agents.keys())[0] if active_agents else None
    else:
        agent_id = matches[0].agent_id

    if not agent_id or agent_id not in active_agents:
        raise HTTPException(503, "No suitable agent found")

    agent = active_agents[agent_id]
    session_id = req.session_id or str(uuid.uuid4())
    await authorize_session(session_id, user, create=True)

    with await owner_consent(user.user_id if user else None):
        result = await agent.execute(req.task, {"history": []})
    if result.get("success"):
        await memory.save_message(session_id, "user", req.task)
        await memory.save_message(
            session_id, "assistant", str(result.get("result", ""))[:5000], agent_id
        )

    return {
        "routed_to": agent.name,
        "agent_id": agent_id,
        "session_id": session_id,
        "result": result,
    }


# ===== RUH ENERGY ENDPOINTS =====


# ===== RŪḤ MODEL ENDPOINTS =====


class RuhGenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=10000)
    max_tokens: int = Field(default=256, ge=1, le=2048)
    temperature: float = Field(default=1.0, ge=0.0, le=2.0)


class RuhTokenizeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=10000)
    detailed: bool = Field(default=False)


@app.get("/api/ruh/status")
async def get_ruh_model_status(user: TokenPayload = Depends(require_auth)):
    """Get Rūḥ Model availability and configuration. The chat models are those of the
    agents the caller may see; the checkpoint's path is shown to administrators only."""
    ruh_enabled = os.getenv("RUH_ENABLED", "").lower() in ("true", "1", "yes")
    ruh_path = os.getenv("RUH_MODEL_PATH", "")
    agents = [*active_agents.values(), *_user_agents.values()]
    local_providers = [
        a.ai_client for a in agents if getattr(a.ai_client, "provider_name", "") == "ruh"
    ]
    return {
        "enabled": ruh_enabled,
        "model_path": ruh_path if user.has_role("admin") else "",
        "device": os.getenv("RUH_DEVICE", "cpu"),
        "loaded": any(getattr(p, "_loaded", False) for p in local_providers),
        "checkpoint_exists": bool(ruh_path and Path(ruh_path).exists()),
        "remote_configured": bool(
            os.getenv("RUNPOD_ENDPOINT_ID")
            and (os.getenv("RUNPOD_API_KEY") or os.getenv("RUNPOD_API_TOKEN"))
        ),
        "active_chat_models": sorted(
            {
                f"{getattr(a.ai_client, 'provider_name', 'unavailable')}: {a.ai_model}"
                for a in _visible_agents(user).values()
            }
        ),
        "automatic_weight_training": False,
        "training_running": training_manager.get_status()["running"],
    }


@app.post("/api/ruh/generate")
async def ruh_generate(
    req: RuhGenerateRequest,
    user: TokenPayload | None = Depends(get_current_user),
):
    """Generate text with the Rūḥ Model.

    On the RunPod endpoint when one is configured: a paid job, admitted by
    Iqtisad like any model call (402 `budget_exhausted` when the money is used
    up or the job has no price for someone not an administrator); otherwise on
    the local checkpoint.
    """
    from api.iqtisad import BudgetExhausted

    ruh_enabled = os.getenv("RUH_ENABLED", "").lower() in ("true", "1", "yes")
    if not ruh_enabled:
        raise HTTPException(503, "Rūḥ Model is not enabled")

    try:
        # Prefer RunPod remote when configured (avoids CPU freeze on VPS)
        remote = bool(
            os.getenv("RUNPOD_ENDPOINT_ID")
            and (os.getenv("RUNPOD_API_KEY") or os.getenv("RUNPOD_API_TOKEN"))
        )
        if remote:
            provider = create_provider(provider="ruh", model="ruh-remote")
        else:
            provider = create_provider(provider="ruh")
        if not provider:
            raise HTTPException(503, "Rūḥ Model provider not available")

        response = await asyncio.to_thread(
            provider.create,
            model="ruh-remote" if remote else "ruh-local",
            max_tokens=req.max_tokens,
            system="",
            messages=[{"role": "user", "content": req.prompt}],
            temperature=req.temperature,
        )
        return {
            "text": response.content[0].text if response.content else "",
            "usage": response.usage,
            "model": response.model,
        }
    except HTTPException:
        raise
    except BudgetExhausted as exc:
        raise HTTPException(
            402, {"code": "budget_exhausted", "detail": str(exc), "budget": exc.public()}
        ) from None
    except Exception as exc:
        logger.error("Rūḥ generation failed: %s", exc)
        raise HTTPException(500, f"Generation failed: {exc}") from exc


@app.post("/api/ruh/tokenize")
async def ruh_tokenize(req: RuhTokenizeRequest):
    """Tokenize text using the Bayān tokenizer and return analysis."""
    try:
        from ruh_model.tokenizer.bayan import BayanTokenizer

        tokenizer = BayanTokenizer()
        tokens = tokenizer.encode(req.text)
        analysis = tokenizer.analyze(req.text)

        result: dict[str, Any] = {
            "tokens": tokens,
            "token_count": len(tokens),
            "analysis": analysis,
        }

        # Detailed pipeline trace
        if req.detailed:
            result["pipeline"] = _build_tokenizer_pipeline_trace(req.text, tokenizer)

        return result
    except ImportError as exc:
        raise HTTPException(503, "Rūḥ Model package not installed") from exc
    except Exception as exc:
        logger.error("Tokenization failed: %s", exc)
        raise HTTPException(500, f"Tokenization failed: {exc}") from exc


def _build_tokenizer_pipeline_trace(text: str, tokenizer: Any) -> list[dict[str, Any]]:
    """Build a step-by-step pipeline trace for detailed tokenization."""
    steps: list[dict[str, Any]] = []

    # Step 1: Language detection per word
    from ruh_model.tokenizer.bayan import (
        _contains_arabic,
        _is_stopword,
        _tokenize_text,
    )

    words = _tokenize_text(text)
    lang_detections = []
    for word in words:
        is_ar = _contains_arabic(word)
        lang_detections.append(
            {
                "word": word,
                "language": "arabic" if is_ar else "english",
                "is_stopword": _is_stopword(word),
            }
        )
    steps.append(
        {
            "phase": "language_detection",
            "description": "Detect language per word (Arabic vs English)",
            "output": lang_detections,
        }
    )

    # Step 2: Morphological analysis
    morph_results = []
    for info in lang_detections:
        word = str(info["word"])
        if info["is_stopword"]:
            morph_results.append(
                {"word": word, "type": "stopword", "root": "", "pattern": "STOPWORD"}
            )
            continue
        if info["language"] == "arabic":
            root_str, pattern_name = tokenizer._arabic_analyzer.analyze(word)
            morph_results.append(
                {
                    "word": word,
                    "type": "arabic_morphology",
                    "root": root_str,
                    "pattern": pattern_name,
                }
            )
        else:
            root_str, pattern_name = tokenizer._english_bridge.to_root(word)
            morph_results.append(
                {
                    "word": word,
                    "type": "english_bridge",
                    "root": root_str,
                    "pattern": pattern_name,
                }
            )
    steps.append(
        {
            "phase": "morphology",
            "description": "Extract roots and patterns via morphological analysis",
            "output": morph_results,
        }
    )

    # Step 3: Root/pattern ID mapping
    id_results = []
    for morph in morph_results:
        root_id = tokenizer._vocab.get_root_id(morph["root"]) if morph["root"] else 0
        pattern_id = tokenizer._vocab.get_pattern_id(morph["pattern"])
        id_results.append(
            {
                "word": morph["word"],
                "root": morph["root"],
                "pattern": morph["pattern"],
                "root_id": root_id,
                "pattern_id": pattern_id,
            }
        )
    steps.append(
        {
            "phase": "id_mapping",
            "description": "Map roots and patterns to integer IDs",
            "output": id_results,
        }
    )

    # Step 4: Q28 articulatory features (sample for first few words)
    q28_results = []
    for info in lang_detections[:5]:  # Limit to first 5 words
        word = str(info["word"])
        if info["is_stopword"]:
            continue
        try:
            coords = tokenizer._q28.text_to_q28(
                word, lang="ar" if info["language"] == "arabic" else "en"
            )
            q28_results.append(
                {
                    "word": word,
                    "features": [c.tolist() if hasattr(c, "tolist") else list(c) for c in coords]
                    if coords
                    else [],
                    "dimensions": ["place", "manner", "voicing", "nasality", "emphasis", "length"],
                }
            )
        except Exception:
            q28_results.append({"word": word, "features": [], "error": "Q28 analysis unavailable"})
    steps.append(
        {
            "phase": "articulatory_features",
            "description": "Q28 articulatory basis: 6D feature vectors per phoneme",
            "output": q28_results,
        }
    )

    # Step 5: Final token pairs
    tokens = tokenizer.encode(text)
    steps.append(
        {
            "phase": "final_tokens",
            "description": "Final (root_id, pattern_id) pairs with BOS/EOS",
            "output": [{"root_id": r, "pattern_id": p} for r, p in tokens],
        }
    )

    return steps


class TasrifDemoRequest(BaseModel):
    features: list[float] = Field(..., min_length=6, max_length=6)
    operators: list[str] = Field(..., min_length=1)


@app.post("/api/ruh/tasrif-demo")
async def tasrif_demo(req: TasrifDemoRequest):
    """Apply tasrif morphophonemic operators to articulatory feature vectors."""
    try:
        import numpy as np
        from ruh_model.tokenizer.tasrif_ops import TasrifEngine

        engine = TasrifEngine()
        available_ops = engine.get_operator_names()

        invalid = [op for op in req.operators if op not in available_ops]
        if invalid:
            raise HTTPException(
                400,
                f"Unknown operators: {invalid}. Valid: {available_ops}",
            )

        features = np.array(req.features, dtype=np.float64)
        results = []
        current = features.copy()

        for op_name in req.operators:
            prev = current.copy()
            current = engine.apply(op_name, current)
            results.append(
                {
                    "operator": op_name,
                    "input": prev.tolist(),
                    "output": current.tolist(),
                    "changed_dims": [i for i in range(6) if abs(prev[i] - current[i]) > 0.001],
                }
            )

        return {
            "original": features.tolist(),
            "final": current.tolist(),
            "steps": results,
            "dimensions": ["place", "manner", "voicing", "nasality", "emphasis", "length"],
            "available_operators": available_ops,
        }
    except HTTPException:
        raise
    except ImportError as exc:
        raise HTTPException(503, "Rūḥ Model package not installed") from exc
    except Exception as exc:
        logger.error("Tasrif demo failed: %s", exc)
        raise HTTPException(500, f"Tasrif demo failed: {exc}") from exc


# ===== TASK QUEUE ENDPOINTS =====

PRIORITY_MAP = {
    "dharurah": TaskPriority.DHARURAH,
    "hajah": TaskPriority.HAJAH,
    "tahsiniyyah": TaskPriority.TAHSINIYYAH,
    "takmiliyyah": TaskPriority.TAKMILIYYAH,
}

PRIORITY_NAMES = {v: k for k, v in PRIORITY_MAP.items()}


def _task_to_dict(task: QueuedTask) -> dict:
    """Serialize a QueuedTask to a JSON-safe dict."""
    return {
        "task_id": task.task_id,
        "status": task.status,
        "priority": PRIORITY_NAMES.get(task.priority, str(task.priority)),
        "payload": task.payload,
        "agent_id": task.agent_id,
        "created_at": task.created_at,
        "result": task.result,
        "error": task.error,
        "attempts": task.attempts,
        "max_attempts": task.max_attempts,
    }


class QueueTaskRequest(BaseModel):
    task: str = Field(..., min_length=1)
    priority: str = Field(default="tahsiniyyah")
    agent_id: str | None = Field(default=None)
    metadata: dict = Field(default_factory=dict)
    # The same key submitted again returns the same task: a retried request never
    # queues the work twice (docs/task-queue.md).
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)
    # One of your coding projects the task works on (checked now and when it runs),
    # or a fresh copy of it (docs/task-queue.md).
    workspace_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    fresh_copy: bool = False


@app.post("/api/queue/tasks")
async def enqueue_task(
    req: QueueTaskRequest,
    user: TokenPayload | None = Depends(get_current_user),
):
    """Add a task to the priority queue (on one of your projects, or a fresh copy)."""
    from workspace import jobs

    priority = PRIORITY_MAP.get(req.priority.lower(), TaskPriority.TAHSINIYYAH)
    if (req.workspace_id or req.fresh_copy) and user is None:
        raise HTTPException(401, "Sign in to run a task on a project")
    jobs.check_saved(user.user_id if user else "", req.workspace_id, req.fresh_copy)
    if req.agent_id:
        # Checked now, so an unknown agent is a 404 here and not a failure in the worker.
        _visible_agent(user, req.agent_id)
    # These keys name MIZAN's own document tasks, which run as the person they name,
    # and the project a task works on: set only in code or from the checked fields,
    # never from metadata.
    metadata = {
        k: v
        for k, v in req.metadata.items()
        if k not in {"kind", "owner", "document", "workspace_id", "fresh_copy"}
    }
    # The checked fields come after metadata, so metadata cannot replace them.
    payload = {
        **metadata,
        "task": req.task,
        "agent_id": req.agent_id,
        "owner_id": user.user_id if user else None,
        "workspace_id": req.workspace_id,
        "fresh_copy": bool(req.fresh_copy and req.workspace_id),
    }
    # An agent's task may act on the world: it runs once and is never retried by itself.
    key = f"{user.user_id if user else ''}:{req.idempotency_key}" if req.idempotency_key else None
    task_id, created = await task_queue.submit(payload, priority, req.agent_id, key=key)
    if created:
        await manager.broadcast(
            {
                "type": "queue_update",
                "action": "enqueued",
                "task_id": task_id,
                "pending": task_queue.pending_count,
            }
        )
    return {
        "task_id": task_id,
        "priority": req.priority,
        "status": "queued" if created else "already_submitted",
    }


@app.get("/api/queue/tasks")
async def list_queued_tasks(status: str | None = None, limit: int = 50):
    """List tasks in the queue, optionally filtered by status."""
    tasks = await task_queue.list_tasks(status=status)
    tasks = tasks[: min(limit, 200)]
    return {"tasks": [_task_to_dict(t) for t in tasks], "count": len(tasks)}


@app.get("/api/queue/status")
async def get_queue_status():
    """Get overall queue status with counts and worker state."""
    all_tasks = await task_queue.list_tasks()
    counts: dict[str, int] = {}
    for t in all_tasks:
        counts[t.status] = counts.get(t.status, 0) + 1
    return {
        "pending": counts.get("pending", 0),
        "running": counts.get("running", 0),
        "complete": counts.get("complete", 0),
        "failed": counts.get("failed", 0),
        "cancelled": counts.get("cancelled", 0),
        "total": len(all_tasks),
        "worker": {
            "running": task_worker.is_running if task_worker else False,
            "active_tasks": task_worker.active_count if task_worker else 0,
        },
        "tasks": [_task_to_dict(t) for t in all_tasks[:20]],
    }


@app.get("/api/queue/tasks/{task_id}")
async def get_queued_task(task_id: str) -> dict:
    """Get status and details of a specific queued task."""
    task = await task_queue.get_task(task_id)
    if not task:
        raise HTTPException(404, f"Task '{task_id}' not found")
    return _task_to_dict(task)


@app.delete("/api/queue/tasks/{task_id}")
async def cancel_queued_task(
    task_id: str,
    user: TokenPayload | None = Depends(get_current_user),
) -> dict:
    """Cancel a pending queued task."""
    cancelled = await task_queue.cancel(task_id)
    if not cancelled:
        raise HTTPException(404, f"Task '{task_id}' not found or not cancellable")
    wali.audit.log("task_cancelled", {"task_id": task_id})
    await manager.broadcast(
        {
            "type": "queue_update",
            "action": "cancelled",
            "task_id": task_id,
            "pending": task_queue.pending_count,
        }
    )
    return {"task_id": task_id, "status": "cancelled"}


# ===== LEARNER ENDPOINTS =====


@app.get("/api/learner/stats")
async def get_learner_stats(user: TokenPayload = Depends(require_auth)):
    """Get learning data capture statistics."""
    try:
        from learner.ruh_learner import RuhLearner

        learner = RuhLearner.for_owner(user.user_id)
        await learner.initialize()
        stats = await learner.get_stats()
        return stats
    except ImportError as exc:
        raise HTTPException(503, "Learner module not available") from exc
    except Exception as exc:
        logger.error("Learner stats failed: %s", exc)
        raise HTTPException(500, "Learner statistics are unavailable") from exc


@app.post("/api/learner/export")
async def export_learner_data(
    user: TokenPayload = Depends(require_auth),
):
    """Download the caller's reviewed candidates with model authorship intact."""
    try:
        from learner.data_export import DataExporter
        from learner.ruh_learner import RuhLearner

        learner = RuhLearner.for_owner(user.user_id)
        await learner.initialize()
        exporter = DataExporter(learner.db_path)

        async def records():
            async for record in exporter.records():
                yield json.dumps(record, ensure_ascii=False) + "\n"

        return StreamingResponse(
            records(),
            media_type="application/x-ndjson",
            headers={
                "Content-Disposition": 'attachment; filename="mizan-reviewed-candidates.jsonl"'
            },
        )
    except ImportError as exc:
        raise HTTPException(503, "Learner module not available") from exc
    except Exception as exc:
        logger.error("Export failed: %s", exc)
        raise HTTPException(500, "Reviewed candidates export is unavailable") from exc


@app.get("/api/learner/recent")
async def get_recent_learning_candidates(
    limit: int = Query(default=20, ge=1, le=50), user: TokenPayload = Depends(require_auth)
):
    from learner.ruh_learner import RuhLearner

    learner = RuhLearner.for_owner(user.user_id)
    await learner.initialize()
    return {"interactions": await learner.get_recent(limit)}


class LearningCandidateReview(BaseModel):
    expected_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    accepted: bool = Field(strict=True)
    evidence: str = Field(min_length=1, max_length=4000)
    quality_score: float = Field(ge=0, le=1)


@app.post("/api/learner/review/{interaction_id}")
async def review_learning_candidate(
    interaction_id: int,
    req: LearningCandidateReview,
    user: TokenPayload = Depends(require_auth),
):
    from learner.ruh_learner import RuhLearner

    learner = RuhLearner.for_owner(user.user_id)
    await learner.initialize()
    try:
        return await learner.review_interaction(
            interaction_id,
            reviewer_id=user.user_id,
            expected_hash=req.expected_hash,
            accepted=req.accepted,
            evidence=req.evidence,
            quality_score=req.quality_score,
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


# ===== TRAINING ENDPOINTS =====


@app.get("/api/training/status")
async def get_training_status():
    """Get current Rūḥ Model training status."""
    return training_manager.get_status()


@app.get("/api/training/history")
async def get_training_history():
    """Get history of past training runs."""
    return {"runs": training_manager.get_history()}


class TrainingStartRequest(BaseModel):
    stage: str = Field(default="nutfah", pattern="^(nutfah|alaqah|mudghah|khalq_akhar)$")
    config_path: str | None = None
    data_dir: str = Field(default="ruh_model/data/training")
    checkpoint_dir: str = Field(default="ruh_model/checkpoints")
    log_every: int = Field(default=10, ge=1, le=1000)
    generate_seed_data: bool = False


@app.post("/api/training/start")
async def start_training(
    req: TrainingStartRequest,
    user: TokenPayload | None = Depends(get_current_user),
):
    """Start a Rūḥ Model training run."""
    ruh_enabled = os.getenv("RUH_ENABLED", "").lower() in ("true", "1", "yes")
    if not ruh_enabled:
        raise HTTPException(503, "Rūḥ Model is not enabled. Set RUH_ENABLED=true in .env")

    try:
        result = await training_manager.start_training(
            stage=req.stage,
            config_path=req.config_path,
            data_dir=req.data_dir,
            checkpoint_dir=req.checkpoint_dir,
            log_every=req.log_every,
            generate_seed_data=req.generate_seed_data,
        )
        return result
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except Exception as exc:
        logger.error("Failed to start training: %s", exc)
        raise HTTPException(500, f"Failed to start training: {exc}") from exc


@app.post("/api/training/stop")
async def stop_training(
    user: TokenPayload | None = Depends(get_current_user),
):
    """Stop the currently running training."""
    try:
        result = await training_manager.stop_training()
        return result
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except Exception as exc:
        logger.error("Failed to stop training: %s", exc)
        raise HTTPException(500, f"Failed to stop training: {exc}") from exc


@app.get("/api/ruh/checkpoints")
async def list_checkpoints():
    """List available model checkpoints with metadata."""
    checkpoint_dir = Path("ruh_model/checkpoints")
    if not checkpoint_dir.exists():
        return {"checkpoints": []}

    checkpoints = []
    for entry in sorted(checkpoint_dir.iterdir()):
        if not entry.is_dir():
            continue
        # Compute size
        total_size = sum(f.stat().st_size for f in entry.rglob("*") if f.is_file())
        # Look for config to determine stage
        config_file = entry / "config.json"
        config_data = {}
        if config_file.exists():
            try:
                with open(config_file, encoding="utf-8") as fh:
                    config_data = json.load(fh)
            except (json.JSONDecodeError, OSError):
                pass

        checkpoints.append(
            {
                "name": entry.name,
                "created_at": entry.stat().st_mtime,
                "size_mb": round(total_size / (1024 * 1024), 2),
                "max_seq_len": config_data.get("max_seq_len"),
                "config": config_data,
            }
        )

    return {"checkpoints": checkpoints}


@app.get("/api/ruh/data-stats")
async def get_data_stats():
    """Get training data composition and statistics."""
    data_dir = Path("ruh_model/data/training")
    sources = []

    # Check on-disk seed data
    if data_dir.exists():
        for fpath in data_dir.glob("*.jsonl"):
            line_count = sum(1 for _ in open(fpath, encoding="utf-8"))
            sources.append(
                {
                    "name": fpath.stem,
                    "type": "seed",
                    "samples": line_count,
                    "size_mb": round(fpath.stat().st_size / (1024 * 1024), 2),
                    "available": True,
                }
            )

    # The pipeline's own default sources (ruh_model/data/pipeline.py), equally
    # weighted as the pipeline weighs them. The Quran and hadith are never a
    # training target, so they are never listed as training data here.
    try:
        from ruh_model.data.pipeline import DEFAULT_SOURCES
    except Exception:  # noqa: BLE001 - the Ruh package is optional at runtime
        DEFAULT_SOURCES = {}
    hf_datasets = [
        {
            "name": name,
            "weight": round(1 / len(DEFAULT_SOURCES), 4),
            "hf_id": "/".join(str(part) for part in (spec.get("path"), spec.get("name")) if part),
        }
        for name, spec in DEFAULT_SOURCES.items()
    ]
    for ds in hf_datasets:
        sources.append(
            {
                "name": ds["name"],
                "type": "huggingface",
                "weight": ds["weight"],
                "hf_id": ds["hf_id"],
                "samples": 0,
                "size_mb": 0,
                "available": False,  # Would check actual availability
            }
        )

    total_samples = sum(s["samples"] for s in sources)
    total_size = sum(s["size_mb"] for s in sources)

    return {
        "sources": sources,
        "total_samples": total_samples,
        "total_size_mb": round(total_size, 2),
        "scripture_policy": (
            "The Quran and hadith text are never a training target of Ruh; they are "
            "inputs, retrieval sources or an evaluation set (docs/quranic_training_paths.md)."
        ),
    }


@app.get("/api/ruh/architecture")
async def get_model_architecture():
    """Get model architecture info and parameter counts."""
    try:
        # Default config values (from RuhConfig) - used if import fails
        config_values = {
            "n_layers": 12,
            "d_model": 768,
            "d_root": 256,
            "d_pattern": 256,
            "n_heads": 12,
            "n_roots": 5000,
            "n_patterns": 500,
            "max_seq_len": 512,
        }
        try:
            from ruh_model.config import RuhConfig

            config = RuhConfig()
            config_values = {
                "n_layers": config.n_layers,
                "d_model": config.d_model,
                "d_root": config.d_root,
                "d_pattern": config.d_pattern,
                "n_heads": config.n_heads,
                "n_roots": config.n_roots,
                "n_patterns": config.n_patterns,
                "max_seq_len": config.max_seq_len,
            }
        except ImportError:
            # Use defaults if ruh_model not available
            pass

        # Try to count actual parameters
        total_params = 0
        components = []
        try:
            from ruh_model.config import RuhConfig as RC
            from ruh_model.model import RuhModel

            model = RuhModel(RC())
            total_params = model.count_parameters()

            # Per-module parameter counts
            for name, module in model.named_children():
                param_count = sum(p.numel() for p in module.parameters())
                components.append(
                    {
                        "name": name,
                        "type": type(module).__name__,
                        "params": param_count,
                    }
                )
        except Exception:
            total_params = 0

        return {
            "total_params": total_params,
            "n_layers": config_values["n_layers"],
            "d_model": config_values["d_model"],
            "d_root": config_values["d_root"],
            "d_pattern": config_values["d_pattern"],
            "n_heads": config_values["n_heads"],
            "n_roots": config_values["n_roots"],
            "n_patterns": config_values["n_patterns"],
            "max_seq_len": config_values["max_seq_len"],
            "components": components,
            "architecture_layers": [
                {"name": "ISMEmbedding", "desc": "Factored (root, pattern) → d_model embedding"},
                {
                    "name": "SamBasarDual",
                    "desc": "Dual attention: causal (Sam') + bidirectional (Basar)",
                },
                {"name": "QalbAttention ×7", "desc": "Cardiac-oscillation modulated attention"},
                {
                    "name": "ISMFFN / ShuraMoE",
                    "desc": "SwiGLU FFN or Mixture-of-Experts (every 2 blocks)",
                },
                {"name": "LubbMetacognition", "desc": "Confidence estimation layer"},
                {"name": "AdaptiveDepth", "desc": "Early exit based on confidence threshold"},
                {
                    "name": "MizanLoss",
                    "desc": "5-component loss: CE + Calibration + Consistency + Fitrah + Hisbah",
                },
            ],
        }
    except Exception as exc:
        logger.error("Architecture query failed: %s", exc)
        raise HTTPException(500, f"Failed to get architecture: {exc}") from exc


# Declared after every fixed /api/ruh/... route: a path parameter here would
# otherwise answer /api/ruh/checkpoints and /api/ruh/architecture as an agent id.
@app.get("/api/ruh/{agent_id}")
async def get_ruh_energy(agent_id: str, user: TokenPayload = Depends(require_auth)):
    """Get Ruh energy state for an agent you may use."""
    agent = _visible_agent(user, agent_id)
    state = agent.ruh.get_state(agent_id)
    return {
        "agent_id": agent_id,
        "energy": state.energy,
        "max_energy": state.max_energy,
        "label": agent.ruh.get_fatigue_label(agent_id),
    }


# === PLUGINS (Wasilah - وسيلة) ===


@app.get("/api/plugins")
async def list_plugins(user: TokenPayload | None = Depends(get_current_user)):
    """List all discovered plugins with their status."""
    return {"plugins": plugin_manager.list_plugins()}


@app.post("/api/plugins/{name}/load")
async def load_plugin(name: str, user: TokenPayload | None = Depends(get_current_user)):
    """Load (activate) a plugin."""
    result = await plugin_manager.load(name)
    if result:
        return {"loaded": True, "name": name}
    raise HTTPException(404, f"Plugin '{name}' not found or failed to load")


@app.post("/api/plugins/{name}/unload")
async def unload_plugin(name: str, user: TokenPayload | None = Depends(get_current_user)):
    """Unload (deactivate) a plugin."""
    result = await plugin_manager.unload(name)
    if result:
        return {"unloaded": True, "name": name}
    raise HTTPException(404, f"Plugin '{name}' not found or not loaded")


@app.post("/api/plugins/{name}/reload")
async def reload_plugin(name: str, user: TokenPayload | None = Depends(get_current_user)):
    """Reload a plugin (unload + load)."""
    result = await plugin_manager.reload(name)
    if result:
        return {"reloaded": True, "name": name}
    raise HTTPException(500, f"Failed to reload plugin '{name}'")


@app.get("/api/plugins/tools")
async def list_plugin_tools():
    """List all tools provided by loaded plugins."""
    tools = []
    for plugin in plugin_manager._loaded.values():
        for name, info in plugin.get_tools().items():
            tools.append(
                {
                    "name": name,
                    "plugin": plugin.manifest.name,
                    "schema": info["schema"],
                }
            )
    return {"tools": tools}


# === EVENTS (Nida' - نداء) ===


@app.get("/api/events")
async def list_events():
    """List all standard events and registered handlers."""
    return {
        "standard_events": EVENTS,
        "handlers": event_bus.list_handlers(),
        "history": event_bus.get_history(limit=50),
    }


@app.get("/api/events/history")
async def event_history(event_name: str | None = None, limit: int = 50):
    """Get recent event history."""
    limit = min(limit, 200)
    return {"history": event_bus.get_history(event_name, limit)}


# === HOOKS (Ta'liq - تعليق) ===


@app.get("/api/hooks")
async def list_hooks():
    """List all standard hooks and registered handlers."""
    return {
        "standard_hooks": HOOKS,
        "registered": hook_registry.list_hooks(),
    }


# === MIDDLEWARE (Silsilah - سلسلة) ===


@app.get("/api/middleware")
async def list_middleware():
    """List all registered middleware pipelines."""
    return {"pipelines": middleware_pipeline.list_middleware()}


# === EXTENSIBILITY STATUS ===


@app.get("/api/extensibility")
async def extensibility_status():
    """
    Overview of all extensibility points in MIZAN.
    Useful for developers who want to build plugins.
    """
    return {
        "plugins": {
            "loaded": len(plugin_manager._loaded),
            "available": len(plugin_manager._manifests),
            "directory": plugin_manager.plugins_dir,
            "list": plugin_manager.list_plugins(),
        },
        "events": {
            "standard": list(EVENTS.keys()),
            "handlers_count": len(event_bus.list_handlers()),
        },
        "hooks": {
            "standard": list(HOOKS.keys()),
            "registered_count": len(hook_registry.list_hooks()),
        },
        "skills": {
            "count": len(skill_registry.list_skills()),
        },
        "middleware": middleware_pipeline.list_middleware(),
    }


# === WEBSOCKET ===


@app.websocket("/ws/{client_id}")
async def websocket_endpoint(websocket: WebSocket, client_id: str, token: str | None = None):
    user = auth.verify_token(token) if token else None
    if not user:
        await websocket.close(code=4401, reason=_credential_refusal(f"Bearer {token}", None))
        return
    principal_binding = bind_principal(user)
    # The path label is only a client hint; never use it as a routing key.
    client_id = str(uuid.uuid4())
    if not await manager.connect(client_id, websocket):
        reset_principal(principal_binding)
        return
    manager.owners[client_id] = user.user_id

    wali.audit.log(
        "ws_connected",
        {
            "client_id": client_id,
            "authenticated": user is not None,
            "user_id": user.user_id if user else None,
        },
    )

    provider_info = get_provider_status()
    await manager.send(
        client_id,
        {
            "type": "connected",
            "message": "بسم الله - Connected to MIZAN",
            "agents": len(active_agents),
            "authenticated": user is not None,
            "provider": provider_info["active"],
            "model": provider_info["default_model"],
            "timestamp": datetime.now(UTC).isoformat(),
        },
    )

    try:
        while True:
            data = await websocket.receive_json()
            # The token is read again for every message: a revoked token, or an account
            # whose deletion has begun, ends an open socket too.
            if not auth.verify_token(token or ""):
                await websocket.close(
                    code=4401, reason=_credential_refusal(f"Bearer {token}", None)
                )
                break

            # Rate limit WebSocket messages
            rl = wali.check_rate_limit(f"ws:{client_id}")
            if not rl["allowed"]:
                await manager.send_required(
                    client_id,
                    {
                        "type": "error",
                        "message": f"Rate limit exceeded. Retry in {rl['retry_after']}s",
                    },
                )
                continue

            msg_type = data.get("type", "chat")
            # A recording attached in the chat is heard by Sama' for everyone (below).
            recording = msg_type == "multimodal" and bool(data.get("audio_base64"))
            if msg_type in {"task", "multimodal"} and not user.has_role("admin") and not recording:
                await manager.send_required(
                    client_id, {"type": "error", "message": "Administrator role required"}
                )
                continue

            if msg_type == "ping":
                await manager.send_required(client_id, {"type": "pong"})

            elif msg_type == "chat":
                session_id = data.get("session_id", client_id)
                try:
                    await authorize_session(session_id, user, create=True)
                except HTTPException:
                    await manager.send_required(
                        client_id, {"type": "error", "message": "Session not found"}
                    )
                    continue
                content = data.get("content", "")
                agent_id = data.get("agent_id")

                # Validate input
                if not content or len(content) > 50000:
                    await manager.send_required(
                        client_id,
                        {
                            "type": "error",
                            "message": "Invalid message content",
                        },
                    )
                    continue

                # Check for in-chat commands
                agent_for_cmd = None
                if agent_id and agent_id in active_agents:
                    agent_for_cmd = active_agents[agent_id]
                elif active_agents:
                    agent_for_cmd = list(active_agents.values())[0]

                if agent_for_cmd:
                    agent_for_cmd = await chat_agent_for(user, agent_for_cmd)
                cmd_result = await handle_command(
                    content,
                    agent=agent_for_cmd,
                    session_id=session_id,
                    sessions=active_sessions,
                    memory=memory,
                    active_agents=_visible_agents(user),
                )
                if cmd_result.get("is_command"):
                    await manager.send_required(
                        client_id,
                        {
                            "type": "command_result",
                            "session_id": session_id,
                            "content": cmd_result["response"],
                        },
                    )
                    continue

                agent = None
                if active_agents:
                    # As in the web chat: the agent named, else the chat's, the
                    # person's default, MIZAN's own (docs/personal-agents.md).
                    agent, chat_agent_binding = await _chat_agent(user, session_id, agent_id)
                    if chat_agent_binding is not _UNSET:
                        await memory.bind_session_agent(
                            user.user_id, session_id, chat_agent_binding
                        )

                if agent:
                    # Saved answers name the agent itself, never this person's copy.
                    answering_id = agent.id
                    agent = await chat_agent_for(user, agent)
                    session = active_sessions.get(session_id)
                    if session is None:
                        stored = await memory.get_messages(session_id, limit=50)
                        session = {
                            "history": [
                                {"role": m["role"], "content": m["content"]} for m in stored
                            ]
                        }
                    active_sessions[session_id] = session

                    await memory.save_message(session_id, "user", content, answering_id)
                    session["history"].append({"role": "user", "content": content})

                    message_id = str(uuid.uuid4())

                    # Send typing indicator before starting
                    await manager.send_required(
                        client_id,
                        {
                            "type": "typing",
                            "agent": agent.name,
                            "agent_id": answering_id,
                            "session_id": session_id,
                            "message_id": message_id,
                        },
                    )

                    # Create thinking trace for this message
                    trace = thinking_stream.create_trace(message_id)

                    response_text = ""

                    async def ws_stream(chunk, _sid=session_id, _mid=message_id, **kwargs):
                        nonlocal response_text
                        chunk_type = kwargs.get("chunk_type", "text")
                        if chunk_type == "tool_use":
                            await manager.send_required(
                                client_id,
                                {
                                    "type": "tool_use",
                                    "tool_name": kwargs.get("tool_name", "unknown"),
                                    "session_id": _sid,
                                    "message_id": _mid,
                                },
                            )
                            return
                        if chunk_type == "retract":
                            kept = withdrawn(response_text, kwargs.get("text"))
                            if kept is not None:
                                response_text = kept
                                await manager.send_required(
                                    client_id,
                                    {
                                        "type": "chat_retract",
                                        "characters": len(str(kwargs.get("text"))),
                                        "session_id": _sid,
                                        "message_id": _mid,
                                    },
                                )
                            return
                        response_text += chunk
                        await manager.send_required(
                            client_id,
                            {
                                "type": "chat_stream",
                                "chunk": chunk,
                                "session_id": _sid,
                                "message_id": _mid,
                            },
                        )

                    async def ws_thinking(
                        phase: str,
                        content: str,
                        confidence: float,
                        metadata: dict,
                        _trace=trace,
                        _mid=message_id,
                        _sid=session_id,
                    ):
                        thinking_stream.add_step(
                            _trace.request_id,
                            ThinkingPhase(phase),
                            content,
                            confidence,
                            metadata,
                        )
                        await manager.send_required(
                            client_id,
                            {
                                "type": "thinking",
                                "phase": phase,
                                "content": content,
                                "confidence": confidence,
                                "message_id": _mid,
                                "session_id": _sid,
                                "metadata": metadata,
                            },
                        )

                    from agents.events import bind_event_sink
                    from security.approvals import MODES as PERMISSION_MODES
                    from security.approvals import bind_approvals
                    from security.approvals import chat_context as approvals_for_chat
                    from tadbir.waqt import bind_timezone

                    async def ws_activity(
                        kind: str, payload: dict, _sid=session_id, _mid=message_id
                    ):
                        # Tool, plan and approval frames; an approval is answered with
                        # POST /api/chat/approvals/{approval_id}, as in the web chat.
                        await manager.send_required(
                            client_id,
                            {"type": kind, **payload, "session_id": _sid, "message_id": _mid},
                        )

                    asked = data.get("permission_mode")
                    zone = data.get("timezone")
                    try:
                        # Inside the try: a failure here is this message's error frame, not
                        # a socket that goes quiet.
                        ws_approvals = approvals_for_chat(
                            user.user_id,
                            session_id,
                            asked if asked in PERMISSION_MODES else _permission_mode(agent),
                        )
                        with (
                            bind_timezone(
                                zone if isinstance(zone, str) and len(zone) <= 64 else None
                            ),
                            bind_event_sink(ws_activity),
                            bind_approvals(ws_approvals),
                            await owner_consent(user.user_id),
                        ):
                            result = await agent.execute(
                                content,
                                await chat_context(user, session_id, session, agent, content),
                                stream_callback=ws_stream,
                                thinking_callback=ws_thinking,
                            )
                    except asyncio.CancelledError:
                        await memory.save_message(
                            session_id,
                            "assistant",
                            response_text,
                            answering_id,
                            metadata={
                                "status": "cancelled",
                                "completion_status": "incomplete",
                                "task_verified": False,
                            },
                        )
                        thinking_stream.complete(message_id)
                        raise
                    except Exception:
                        logger.exception(
                            "WebSocket chat execution failed for message %s", message_id
                        )
                        thinking_stream.complete(message_id)
                        result = {
                            "success": False,
                            "completion_status": "failed",
                            "task_verified": False,
                        }

                    final = (
                        result.get("result", response_text)
                        if result.get("success")
                        else response_text
                    )
                    if isinstance(final, dict):
                        final = final.get("response", str(final))

                    failure = chat_failure_payload(result) if not result.get("success") else {}
                    await memory.save_message(
                        session_id,
                        "assistant",
                        str(final),
                        answering_id,
                        metadata={
                            "usage": result.get("usage", {}),
                            **chat_completion_receipt(result),
                            "status": "complete" if result.get("success") else "error",
                            **({"partial": True, **failure} if failure else {}),
                        },
                    )
                    session["history"].append({"role": "assistant", "content": str(final)})
                    if not result.get("success"):
                        thinking_stream.complete(message_id)
                        await manager.send_required(
                            client_id,
                            {
                                "type": "error",
                                "session_id": session_id,
                                "message_id": message_id,
                                **failure,
                            },
                        )
                        continue

                    # Extract cognitive metadata from QALB-7 pipeline
                    cognitive = {
                        k: result.get(k)
                        for k in (
                            "nafs_level",
                            "nafs_name",
                            "ruh_energy",
                            "qalb",
                            "yaqin",
                            "mizan_label",
                            "cognitive_method",
                            "lubb",
                            "lawwama",
                            "metrics_kind",
                            "metric_provenance",
                        )
                        if result.get(k) is not None
                    }

                    # Complete thinking trace and include in response
                    thinking_stream.complete(message_id)
                    completed_trace = thinking_stream.get_trace(message_id)
                    trace_dict = None
                    if completed_trace:
                        trace_dict = {
                            "request_id": completed_trace.request_id,
                            "steps": [
                                {
                                    "id": s.id,
                                    "phase": s.phase.value,
                                    "content": s.content,
                                    "confidence": s.confidence,
                                    "timestamp": s.timestamp,
                                    "metadata": s.metadata,
                                }
                                for s in completed_trace.steps
                            ],
                            "duration_ms": completed_trace.duration_ms,
                            "avg_confidence": completed_trace.avg_confidence,
                        }

                    await manager.send_required(
                        client_id,
                        {
                            "type": "chat_complete",
                            "response": str(final),
                            "usage": result.get("usage", {}),
                            **chat_completion_receipt(result),
                            "content": str(final),
                            "agent": agent.name,
                            "agent_id": answering_id,
                            "session_id": session_id,
                            "message_id": message_id,
                            "success": result.get("success", True),
                            "cognitive": cognitive,
                            "thinking_trace": trace_dict,
                        },
                    )

            elif msg_type == "task":
                task = data.get("task", "")
                agent_id = data.get("agent_id")

                if not task or len(task) > 50000:
                    await manager.send_required(
                        client_id,
                        {
                            "type": "error",
                            "message": "Invalid task",
                        },
                    )
                    continue

                agent_id = agent_id or balancer.select_agent()
                if agent_id and agent_id in active_agents:
                    agent = active_agents[agent_id]

                    await manager.send_required(
                        client_id,
                        {
                            "type": "task_started",
                            "task": task,
                            "agent": agent.name,
                        },
                    )

                    async def task_stream(chunk, **kwargs):
                        # Tool frames are not task text; a withdrawn draft is said as such.
                        kind = kwargs.get("chunk_type", "text")
                        if kind == "retract":
                            text = str(kwargs.get("text") or "")
                            await manager.send_required(
                                client_id, {"type": "task_retract", "characters": len(text)}
                            )
                        if kind != "text":
                            return
                        await manager.send_required(
                            client_id, {"type": "task_stream", "chunk": chunk}
                        )

                    with await owner_consent(user.user_id):
                        result = await agent.execute(task, stream_callback=task_stream)

                    await manager.send_required(
                        client_id,
                        {
                            "type": "task_done",
                            "result": result,
                        },
                    )

            elif msg_type == "multimodal":
                import base64 as b64

                session_id = data.get("session_id", client_id)
                try:
                    await authorize_session(session_id, user, create=True)
                except HTTPException:
                    await manager.send_required(
                        client_id, {"type": "error", "message": "Session not found"}
                    )
                    continue
                if not user.has_role("admin"):
                    # The shared agent's perception and the paid speech services stay
                    # administrators'; anyone else's recording is heard on this server.
                    await manager.send_required(
                        client_id,
                        {
                            "type": "perception_result",
                            "session_id": session_id,
                            "result": await _hear_attached(user, session_id, data),
                        },
                    )
                    continue
                text = data.get("content", "")
                image_b64 = data.get("image_base64")
                audio_b64 = data.get("audio_base64")
                media_type = data.get("media_type", "image/png")
                qalb_state = data.get("qalb_state", "")

                image_bytes = b64.b64decode(image_b64) if image_b64 else None
                audio_bytes = b64.b64decode(audio_b64) if audio_b64 else None

                agent = next(iter(active_agents.values()), None) if active_agents else None
                if agent:
                    try:
                        result = await agent.qca.process_input_multimodal(
                            text=text,
                            image_bytes=image_bytes,
                            audio_bytes=audio_bytes,
                            media_type=media_type,
                            qalb_state=qalb_state,
                        )
                        await manager.send_required(
                            client_id,
                            {
                                "type": "perception_result",
                                "session_id": session_id,
                                "result": result,
                            },
                        )
                    except Exception as e:
                        await manager.send_required(
                            client_id,
                            {
                                "type": "error",
                                "message": f"Multimodal processing failed: {e}",
                            },
                        )
                else:
                    await manager.send_required(
                        client_id,
                        {"type": "error", "message": "No agents available"},
                    )

            elif msg_type == "command":
                cmd = data.get("command", "").strip()
                if cmd == "/status" or cmd == "status":
                    provider_info = get_provider_status()
                    await manager.send_required(
                        client_id,
                        {
                            "type": "command_result",
                            "command": cmd,
                            "result": f"Agents: {len(active_agents)} | Provider: {provider_info['active']} | Model: {provider_info['default_model']}",
                        },
                    )
                elif cmd == "/new" or cmd == "new":
                    session_id = data.get("session_id", client_id)
                    try:
                        await authorize_session(session_id, user, create=True)
                    except HTTPException:
                        await manager.send_required(
                            client_id, {"type": "error", "message": "Session not found"}
                        )
                        continue
                    active_sessions[session_id] = {"history": []}
                    await manager.send_required(
                        client_id,
                        {
                            "type": "command_result",
                            "command": cmd,
                            "result": "New session started",
                        },
                    )
                elif cmd == "/help" or cmd == "help":
                    await manager.send_required(
                        client_id,
                        {
                            "type": "command_result",
                            "command": cmd,
                            "result": "Commands: /status, /new, /help",
                        },
                    )
                else:
                    await manager.send_required(
                        client_id,
                        {
                            "type": "command_result",
                            "command": cmd,
                            "result": f"Unknown command: {cmd}. Try /help",
                        },
                    )

    except WebSocketDisconnect:
        manager.disconnect(client_id)
        wali.audit.log("ws_disconnected", {"client_id": client_id})
    except RuntimeError:
        # Client disconnected before receive_json could read
        manager.disconnect(client_id)
    except Exception as e:
        logger.error(f"WebSocket error for {client_id}: {e}")
        manager.disconnect(client_id)
        # Close it so the client learns the socket is gone instead of waiting for a frame.
        with contextlib.suppress(Exception):
            await websocket.close(code=1011)
    finally:
        manager.disconnect(client_id)
        reset_principal(principal_binding)


# Imported after shared dependencies to keep deferred auth imports cycle safe.
from api import (  # noqa: E402
    agent_skills,
    artifacts,
    byo,
    coding_workspace,
    connectors,
    modes,
    needs_you,
    observability,
    qwen3,
    ruh_dialect,
    ruh_disambiguate,
    ruh_embeddings,
    ruh_morphology,
    ruh_reader,
    ruh_screening,
    ruh_tajwid,
    sandbox,
    search_citations,
    verifier_demo,
    verifier_inspect,
    voice_tts,
    workspace_sessions,
)


async def _deep_research_via_chat(user: TokenPayload, req: modes.DeepResearchRequest) -> dict:
    """POST /api/modes/deep-research on the chat turn's own pipeline (FR-009): every
    gate of ``_chat_turn`` applies, the run is saved in the caller's chat, and the
    old response fields come back with ``chat_id`` and ``sources``."""
    from api.agui import _frame

    if req.session_id:
        await authorize_session(req.session_id, user)  # 404 unless it is the caller's
    session_id = req.session_id or str(uuid.uuid4())
    turn = StreamChatMessage(
        session_id=session_id,
        content=req.query,
        research=True,
        research_confirmed=True,
        research_max_angles=req.max_subquestions,
        **({"model_override": req.model} if req.model else {}),
    )
    inner = await _chat_turn(turn, user)
    final: dict | None = None
    failure: dict | None = None
    buffer = ""
    async for chunk in inner.body_iterator:
        buffer += chunk.decode() if isinstance(chunk, bytes) else str(chunk)
        while "\n\n" in buffer:
            raw, buffer = buffer.split("\n\n", 1)
            kind, payload = _frame(raw)
            if kind == "chat_complete":
                final = payload
            elif kind == "error":
                failure = payload
    if final is None:
        code = str((failure or {}).get("code") or "agent_failed")
        message = str((failure or {}).get("message") or "Deep research did not finish")
        raise HTTPException(
            402 if code == "budget_exhausted" else 502,
            {"code": code, "message": message, "chat_id": session_id},
        )
    raw_usage = final.get("usage")
    usage: dict = raw_usage if isinstance(raw_usage, dict) else {}
    raw_found = usage.get("research")
    found: dict = raw_found if isinstance(raw_found, dict) else {}
    angles = [a for a in found.get("angles") or [] if isinstance(a, dict)]
    raw_isnad = usage.get("isnad")
    ledger = raw_isnad.get("ledger") if isinstance(raw_isnad, dict) else []
    unsupported = [
        str(unit.get("text", ""))
        for unit in ledger or []
        if isinstance(unit, dict) and unit.get("grade") in ("daif", "mawdu")
    ]
    lead_cost = usage.get("cost_usd") if isinstance(usage.get("cost_usd"), int | float) else 0.0
    lead_tokens = sum(
        value
        for key in ("input_tokens", "output_tokens")
        if isinstance(value := usage.get(key), int)
    )
    return {
        "run_id": str(turn.request_id),
        "query": req.query,
        "answer": str(final.get("response") or ""),
        "subquestions": [str(a.get("objective", "")) for a in angles],
        "worker_outputs": [
            {
                "subquestion": str(a.get("objective", "")),
                "answer": str(a.get("report", "")),
                "ok": a.get("status") == "done",
                **({"error": a["error"]} if a.get("error") else {}),
            }
            for a in angles
        ],
        "unsupported_claims": unsupported,
        "tokens_used": int(found.get("tokens") or 0) + lead_tokens,
        "cost_usd": round(float(found.get("cost_usd") or 0.0) + float(lead_cost or 0.0), 6),
        "chat_id": session_id,
        "sources": [s for s in found.get("sources") or [] if isinstance(s, dict)],
    }


modes.set_research_runner(_deep_research_via_chat)

# Session routes first: the public preview path must win over /{workspace_id}/...
for feature in (
    artifacts,
    byo,
    modes,
    sandbox,
    workspace_sessions,
    coding_workspace,
    agent_skills,
    connectors,
    needs_you,
    observability,
    search_citations,
    verifier_demo,
    verifier_inspect,
    voice_tts,
):
    app.include_router(feature.router)
app.include_router(workspace_sessions.ws_router)

for feature in (
    ruh_reader,
    ruh_dialect,
    ruh_embeddings,
    ruh_disambiguate,
    ruh_morphology,
    ruh_screening,
    ruh_tajwid,
    qwen3,
):
    # Production forwards /api/ to the backend; expose versioned features
    # there while retaining direct-app clients' existing /v1/ paths.
    app.include_router(feature.router, prefix="/api")
    app.include_router(feature.router, include_in_schema=False)

# Added last so this pure ASGI layer surrounds the security HTTP middleware.
# The response wrapper inside that middleware cannot bypass transport deadlines.
app.add_middleware(ChatTransportGuard)
# Outermost: every limit counted per client address reads request.client, so it is set
# from a trusted proxy's own headers before anything else runs (docs/accounts.md).
app.add_middleware(ClientAddress)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)
