"""
Chat Reliability Tests — production bug-hunt fixes (2026-09-30)
================================================================

Covers the backend fixes for the user's 9 chat issues:
  - Issue 5: tool calls within a turn execute CONCURRENTLY (not sequentially)
  - Issue 9: true token streaming without replaying an ambiguous failure
  - Issue 9: max_tokens truncation → bounded auto-continue, then honest notice
  - Bonus:   empty model output → summarize tool results (no Hindi filler)
  - Providers: Anthropic/OpenAI stream wrappers accumulate tool_use blocks
"""

import asyncio
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from agents.specialized import create_agent
from providers import (
    BaseLLMProvider,
    ContentBlock,
    LLMResponse,
    _AnthropicStreamWrapper,
    _OpenAIStreamWrapper,
)

# ═══════════════════════════════════════════════════════════════════════════════
# FAKES
# ═══════════════════════════════════════════════════════════════════════════════


class FakeProvider(BaseLLMProvider):
    """Deterministic create()-only provider returning scripted responses."""

    provider_name = "fake"

    def __init__(self, responses):
        self._responses = list(responses)
        self.create_calls = 0

    def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
        self.create_calls += 1
        return self._responses.pop(0)


class FakeStreamWrapper:
    """Minimal wrapper honoring the provider streaming contract."""

    def __init__(self, chunks, final):
        self._chunks = list(chunks)
        self._final = final

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    @property
    def text_stream(self):
        yield from self._chunks

    def get_final_response(self):
        return self._final


class FakeStreamingProvider(FakeProvider):
    def __init__(self, responses, stream_chunks=None, final=None):
        super().__init__(responses)
        self._stream_chunks = stream_chunks or []
        self._final = final
        self.stream_calls = 0
        self.stream_tools = "unset"

    def stream(self, model, max_tokens, system, messages, tools=None, temperature=None):
        self.stream_calls += 1
        self.stream_tools = tools
        return FakeStreamWrapper(self._stream_chunks, self._final)


def make_test_agent():
    wali = MagicMock()
    wali.check_rate_limit.return_value = True
    wali.validate_command.return_value = True
    wali.validate_url.return_value = True
    wali.validate_file_path.return_value = True
    wali.audit = MagicMock()
    izn = MagicMock()
    izn.check_permission.return_value = {
        "allowed": True,
        "reason": "Test",
        "requires_approval": False,
    }
    agent = create_agent("general", name="TestAgent", wali=wali, izn=izn)
    agent.ai_model = "fake-model"
    return agent


def text_resp(text, stop="end_turn"):
    return LLMResponse(
        content=[ContentBlock(type="text", text=text)],
        stop_reason=stop,
        model="fake-model",
    )


async def collect(agen):
    return [c async for c in agen]


# ═══════════════════════════════════════════════════════════════════════════════
# ISSUE 5 — PARALLEL TOOL EXECUTION
# ═══════════════════════════════════════════════════════════════════════════════


class TestParallelTools:
    async def test_tool_calls_in_one_turn_run_concurrently(self):
        agent = make_test_agent()
        events = []

        async def tool_a():
            events.append(("a_start", time.monotonic()))
            await asyncio.sleep(0.4)
            events.append(("a_end", time.monotonic()))
            return {"ok": "a"}

        async def tool_b():
            events.append(("b_start", time.monotonic()))
            await asyncio.sleep(0.4)
            events.append(("b_end", time.monotonic()))
            return {"ok": "b"}

        agent.tools["tool_a"] = tool_a
        agent.tools["tool_b"] = tool_b
        # Calls that only observe run together; one that may change something runs alone.
        agent._read_only_hint = lambda name: name in {"tool_a", "tool_b"}
        agent.ai_client = FakeProvider(
            [
                LLMResponse(
                    content=[
                        ContentBlock(type="tool_use", id="t1", name="tool_a", input={}),
                        ContentBlock(type="tool_use", id="t2", name="tool_b", input={}),
                    ],
                    stop_reason="tool_use",
                ),
                text_resp("done"),
            ]
        )

        chunks = await collect(
            agent._agentic_loop("sys", [{"role": "user", "content": "go"}], [], False, "go")
        )
        full = "".join(chunks)
        assert "done" in full

        starts = {name: ts for name, ts in events if name.endswith("_start")}
        ends = {name: ts for name, ts in events if name.endswith("_end")}
        # Overlap: the second tool started before the first finished.
        # Sequential execution could never satisfy this.
        assert max(starts.values()) < min(ends.values())

    async def test_tool_results_fed_back_in_order(self):
        agent = make_test_agent()

        async def tool_a():
            return {"n": 1}

        async def tool_b():
            return {"n": 2}

        agent.tools["tool_a"] = tool_a
        agent.tools["tool_b"] = tool_b
        provider = FakeProvider(
            [
                LLMResponse(
                    content=[
                        ContentBlock(type="tool_use", id="t1", name="tool_a", input={}),
                        ContentBlock(type="tool_use", id="t2", name="tool_b", input={}),
                    ],
                    stop_reason="tool_use",
                ),
                text_resp("done"),
            ]
        )
        agent.ai_client = provider
        await collect(
            agent._agentic_loop("sys", [{"role": "user", "content": "go"}], [], False, "go")
        )
        # Both tool results were recorded for the summary path, in order.
        assert [tr["name"] for tr in agent._last_tool_results] == ["tool_a", "tool_b"]


# ═══════════════════════════════════════════════════════════════════════════════
# PRECOMPLETION — one checklist turn before a run that changed something ends
# ═══════════════════════════════════════════════════════════════════════════════


class RecordingProvider(FakeProvider):
    """Keeps a copy of every request's messages and tools."""

    def __init__(self, responses):
        super().__init__(responses)
        self.requests: list[dict] = []

    def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
        import copy

        self.requests.append({"messages": copy.deepcopy(messages), "tools": tools})
        return super().create(model, max_tokens, system, messages, tools, temperature)


def tool_resp(n, name):
    return LLMResponse(
        content=[ContentBlock(type="tool_use", id=f"p{n}", name=name, input={"path": "a.py"})],
        stop_reason="tool_use",
    )


SCHEMAS = [
    {"name": name, "description": "d", "input_schema": {"type": "object"}}
    for name in ("workspace_edit", "workspace_read", "bash", "workspace_verify", "workspace_run")
]


class TestPreCompletion:
    @pytest.fixture(autouse=True)
    def on(self, monkeypatch):
        monkeypatch.setenv("MIZAN_PRECOMPLETION", "on")
        monkeypatch.setenv("MIZAN_BUDGET_WARNINGS", "off")

    async def run(self, agent, task="fix a.py", results=None):
        answers = iter(results or [])

        async def run_tool(name, params):
            return next(answers, {"ok": True, "path": params.get("path")})

        agent._execute_tool_safe = run_tool
        return await collect(
            agent._agentic_loop("sys", [{"role": "user", "content": task}], SCHEMAS, False, task)
        )

    async def test_a_run_that_changed_code_checks_its_work_once_before_answering(self):
        from agents.base import _RETRACT_MARKER

        agent = make_test_agent()
        provider = RecordingProvider(
            [tool_resp(1, "workspace_edit"), text_resp("Fixed."), text_resp("Checked: fixed.")]
        )
        agent.ai_client = provider
        chunks = await self.run(agent)
        assert provider.create_calls == 3
        assert _RETRACT_MARKER in chunks  # the draft is withdrawn
        assert "".join(chunks).split(_RETRACT_MARKER)[-1].endswith("Checked: fixed.")
        last = provider.requests[-1]["messages"]
        assert last[-2]["role"] == "assistant"  # the draft, kept as history
        assert last[-1]["role"] == "user"
        assert last[-1]["content"].startswith("[System: Before you finish: re-read the request")
        assert "workspace_verify" in last[-1]["content"]
        assert provider.requests[-1]["tools"]  # it may still run the tests

    async def test_an_execute_tool_counts_and_a_read_only_run_is_never_checked(self):
        agent = make_test_agent()
        agent.ai_client = RecordingProvider(
            [tool_resp(1, "bash"), text_resp("Ran."), text_resp("Checked.")]
        )
        await self.run(agent)
        assert agent.ai_client.create_calls == 3
        reader = make_test_agent()
        reader.ai_client = RecordingProvider(
            [tool_resp(1, "workspace_read"), text_resp("It says x.")]
        )
        chunks = await self.run(reader)
        assert reader.ai_client.create_calls == 2
        assert "".join(chunks).endswith("It says x.")

    async def test_a_failed_or_declined_change_needs_no_check(self):
        agent = make_test_agent()
        agent.ai_client = RecordingProvider(
            [tool_resp(1, "workspace_edit"), tool_resp(2, "bash"), text_resp("Could not.")]
        )
        refused = [{"error": "old_string not found"}, {"error": "The user declined this action"}]
        chunks = await self.run(agent, results=refused)
        assert agent.ai_client.create_calls == 3
        assert "".join(chunks).endswith("Could not.")

    async def test_a_passing_verify_after_the_last_change_is_the_check(self):
        agent = make_test_agent()
        agent.ai_client = RecordingProvider(
            [
                tool_resp(1, "workspace_edit"),
                tool_resp(2, "workspace_verify"),
                text_resp("Fixed; the tests pass."),
            ]
        )
        passed = [{"path": "a.py", "diff": "+x"}, {"verdict": "PASS", "passed": True}]
        chunks = await self.run(agent, results=passed)
        assert agent.ai_client.create_calls == 3  # no checklist: it already verified
        assert "".join(chunks).endswith("Fixed; the tests pass.")

    async def test_a_test_run_that_passed_counts_as_the_check_too(self):
        agent = make_test_agent()
        test_run = LLMResponse(
            content=[
                ContentBlock(
                    type="tool_use", id="r1", name="workspace_run", input={"command": "pytest -q"}
                )
            ],
            stop_reason="tool_use",
        )
        agent.ai_client = RecordingProvider(
            [tool_resp(1, "workspace_edit"), test_run, text_resp("Fixed; 12 passed.")]
        )
        ran = [{"path": "a.py", "diff": "+x"}, {"stdout": "12 passed", "exit_code": 0}]
        await self.run(agent, results=ran)
        assert agent.ai_client.create_calls == 3

    async def test_a_change_after_the_verify_needs_the_check_again(self):
        agent = make_test_agent()
        agent.ai_client = RecordingProvider(
            [
                tool_resp(1, "workspace_edit"),
                tool_resp(2, "workspace_verify"),
                tool_resp(3, "workspace_edit"),
                text_resp("Fixed."),
                text_resp("Checked: fixed."),
            ]
        )
        steps = [{"path": "a.py"}, {"verdict": "PASS", "passed": True}, {"path": "a.py"}]
        chunks = await self.run(agent, results=steps)
        assert agent.ai_client.create_calls == 5
        assert "".join(chunks).endswith("Checked: fixed.")

    async def test_a_failing_verify_or_a_verify_alone_is_not_a_change(self):
        agent = make_test_agent()
        agent.ai_client = RecordingProvider(
            [tool_resp(1, "workspace_verify"), text_resp("The tests fail: 2 failures.")]
        )
        await self.run(agent, results=[{"verdict": "FAIL", "passed": False}])
        assert agent.ai_client.create_calls == 2  # it changed nothing

    async def test_never_twice_in_one_run(self):
        agent = make_test_agent()
        agent.ai_client = RecordingProvider(
            [
                tool_resp(1, "workspace_edit"),
                text_resp("Fixed."),
                tool_resp(2, "workspace_edit"),
                text_resp("Fixed again, checked."),
            ]
        )
        chunks = await self.run(agent)
        assert agent.ai_client.create_calls == 4
        assert "".join(chunks).endswith("Fixed again, checked.")

    async def test_never_while_wrapping_up_at_the_step_budget(self):
        agent = make_test_agent()
        agent.config["max_steps"] = 1
        agent.ai_client = RecordingProvider(
            [tool_resp(1, "workspace_edit"), text_resp("Partial: edited a.py.")]
        )
        chunks = await self.run(agent)
        assert agent.ai_client.create_calls == 2
        assert "Partial: edited a.py." in "".join(chunks)

    async def test_the_withdrawn_draft_is_retracted_from_the_stream(self):
        agent = make_test_agent()
        # A bash call with a command (its schema requires one; a call without is refused
        # before it runs, and a refused call changes nothing).
        edit = LLMResponse(
            content=[
                ContentBlock(
                    type="tool_use", id="p1", name="bash", input={"command": "sed -i s/x/y/ a.py"}
                )
            ],
            stop_reason="tool_use",
        )
        agent.ai_client = RecordingProvider(
            [edit, text_resp("Fixed."), text_resp("Checked: fixed.")]
        )
        frames: list[tuple[str, dict]] = []

        async def stream(chunk="", **kwargs):
            frames.append((chunk, kwargs))

        async def run_tool(name, params):
            return {"ok": True}

        agent._execute_tool_safe = run_tool
        answer = await agent._model_turn("use bash to fix a.py", None, stream)
        assert answer == "Checked: fixed."
        texts = [chunk for chunk, kwargs in frames if not kwargs]
        retracts = [kwargs for _chunk, kwargs in frames if kwargs.get("chunk_type") == "retract"]
        assert retracts == [{"chunk_type": "retract", "text": "Fixed."}]
        # The draft streamed, was withdrawn, then the checked answer streamed.
        order = [kwargs.get("chunk_type", chunk) for chunk, kwargs in frames]
        assert order.index("retract") > order.index("Fixed.")
        assert texts[-1] == "Checked: fixed."

    async def test_only_the_draft_is_withdrawn_and_the_steps_before_it_stay(self):
        agent = make_test_agent()
        # The model says what it will do, changes the file, then drafts its answer.
        narrated = LLMResponse(
            content=[
                ContentBlock(type="text", text="I will fix a.py."),
                ContentBlock(
                    type="tool_use", id="p1", name="bash", input={"command": "sed -i s/x/y/ a.py"}
                ),
            ],
            stop_reason="tool_use",
        )
        agent.ai_client = RecordingProvider(
            [narrated, text_resp("Fixed."), text_resp("Checked: fixed.")]
        )
        frames: list[tuple[str, dict]] = []

        async def stream(chunk="", **kwargs):
            frames.append((chunk, kwargs))

        async def run_tool(name, params):
            return {"ok": True}

        agent._execute_tool_safe = run_tool
        answer = await agent._model_turn("use bash to fix a.py", None, stream)
        # Only the draft leaves the reply: what the person read before the tool ran stays,
        # and the checked answer starts its own paragraph after it.
        retracts = [kwargs for _chunk, kwargs in frames if kwargs.get("chunk_type") == "retract"]
        assert retracts == [{"chunk_type": "retract", "text": "\n\nFixed."}]
        assert answer == "I will fix a.py.\n\nChecked: fixed."
        shown = ""
        for chunk, kwargs in frames:
            if kwargs.get("chunk_type") == "retract":
                assert shown.endswith(kwargs["text"])  # a transport drops exactly this
                shown = shown[: len(shown) - len(kwargs["text"])]
            elif not kwargs:
                shown += chunk
        assert shown == answer

    async def test_the_loop_keeps_the_steps_before_a_withdrawn_draft(self):
        agent = make_test_agent()
        narrated = LLMResponse(
            content=[
                ContentBlock(type="text", text="I will fix a.py."),
                ContentBlock(
                    type="tool_use", id="p1", name="workspace_edit", input={"path": "a.py"}
                ),
            ],
            stop_reason="tool_use",
        )
        agent.ai_client = RecordingProvider(
            [narrated, text_resp("Fixed."), text_resp("Checked: fixed.")]
        )
        from agents.base import _RETRACT_MARKER

        chunks = await self.run(agent)
        # The marker withdraws only what the last model call wrote: its length is the
        # loop's to say, so a reader never has to guess where the draft began.
        kept = ""
        for chunk in chunks:
            if chunk == _RETRACT_MARKER:
                kept = kept[: len(kept) - agent._withdrawn_chars]
            elif not chunk.startswith("\n[Tool:"):
                kept += chunk
        assert agent._withdrawn_chars == len("Fixed.")
        assert kept == "I will fix a.py.Checked: fixed."

    async def test_a_retract_without_its_own_length_never_reuses_an_earlier_one(self):
        from agents.base import _RETRACT_MARKER

        agent = make_test_agent()

        async def think(task, context, stream=False, qalb_reading=None):
            yield "Draft."
            agent._withdrawn_chars = len("Draft.")
            yield _RETRACT_MARKER
            yield "Step one. "
            yield "Draft!"  # as long as the first draft: a stale length would fit it
            yield _RETRACT_MARKER  # names no length of its own
            agent._last_llm_call = {"response": text_resp("Answer.")}
            yield "Answer."

        agent.think = think
        frames: list[tuple[str, dict]] = []

        async def stream(chunk="", **kwargs):
            frames.append((chunk, kwargs))

        assert await agent._model_turn("fix a.py", None, stream) == "Answer."
        retracts = [
            kwargs["text"] for _c, kwargs in frames if kwargs.get("chunk_type") == "retract"
        ]
        # The second retract withdraws the whole turn, as before the loop gave lengths,
        # never only the earlier draft's length of it.
        assert retracts == ["Draft.", "Step one. Draft!"]

    async def test_a_capability_nudge_retracts_its_draft_from_the_stream_too(self):
        agent = make_test_agent()
        agent.ai_client = RecordingProvider(
            [text_resp("I cannot run code."), text_resp("Here is the answer.")]
        )
        frames: list[tuple[str, dict]] = []

        async def stream(chunk="", **kwargs):
            frames.append((chunk, kwargs))

        answer = await agent._model_turn("Hello there", None, stream)
        assert answer == "Here is the answer."
        assert ("", {"chunk_type": "retract", "text": "I cannot run code."}) in frames

    async def test_conversational_runs_and_the_setting_off_are_untouched(self, monkeypatch):
        agent = make_test_agent()
        agent.ai_client = RecordingProvider([text_resp("Salaam!")])
        await self.run(agent, task="salaam")
        assert agent.ai_client.create_calls == 1
        monkeypatch.setenv("MIZAN_PRECOMPLETION", "off")
        agent.ai_client = RecordingProvider([tool_resp(1, "workspace_edit"), text_resp("Fixed.")])
        chunks = await self.run(agent)
        assert agent.ai_client.create_calls == 2 and "".join(chunks).endswith("Fixed.")


# ═══════════════════════════════════════════════════════════════════════════════
# ISSUE 9 — TRUE STREAMING + FALLBACK
# ═══════════════════════════════════════════════════════════════════════════════


class TestTrueStreaming:
    async def test_tokens_arrive_incrementally(self):
        agent = make_test_agent()
        final = text_resp("hello world")
        provider = FakeStreamingProvider([], stream_chunks=["hello ", "world"], final=final)
        agent.ai_client = provider

        received = await collect(
            agent._agentic_loop("sys", [{"role": "user", "content": "hi"}], [], True, "hi")
        )
        # Incremental chunks — not a single post-hoc blob.
        assert received == ["hello ", "world"]
        assert provider.stream_calls == 1
        assert provider.create_calls == 0

    async def test_streaming_passes_tools_to_provider(self):
        agent = make_test_agent()
        final = text_resp("ok")
        provider = FakeStreamingProvider([], stream_chunks=["ok"], final=final)
        agent.ai_client = provider
        schemas = [{"name": "tool_a"}]

        await collect(
            agent._agentic_loop("sys", [{"role": "user", "content": "hi"}], schemas, True, "hi")
        )
        assert provider.stream_tools == schemas

    async def test_streaming_failure_does_not_replay_create(self):
        agent = make_test_agent()

        class BrokenStreamProvider(FakeProvider):
            def stream(self, *a, **k):
                raise RuntimeError("streaming not supported")

        provider = BrokenStreamProvider([text_resp("fallback ok")])
        agent.ai_client = provider

        with pytest.raises(RuntimeError, match="streaming not supported"):
            await collect(
                agent._agentic_loop("sys", [{"role": "user", "content": "hi"}], [], True, "hi")
            )
        assert provider.create_calls == 0


# ═══════════════════════════════════════════════════════════════════════════════
# ISSUE 9 — MAX_TOKENS AUTO-CONTINUE
# ═══════════════════════════════════════════════════════════════════════════════


class TestMaxTokensContinue:
    async def test_truncated_turn_auto_continues(self):
        agent = make_test_agent()
        provider = FakeProvider(
            [
                text_resp("part1 ", stop="max_tokens"),
                text_resp("part2"),
            ]
        )
        agent.ai_client = provider

        chunks = await collect(
            agent._agentic_loop("sys", [{"role": "user", "content": "hi"}], [], False, "hi")
        )
        full = "".join(chunks)
        assert "part1" in full and "part2" in full
        assert provider.create_calls == 2

    async def test_bounded_continue_then_honest_notice(self):
        agent = make_test_agent()
        agent.config["max_continuations"] = 2
        provider = FakeProvider([text_resp(f"p{i} ", stop="max_tokens") for i in range(5)])
        agent.ai_client = provider

        chunks = await collect(
            agent._agentic_loop("sys", [{"role": "user", "content": "hi"}], [], False, "hi")
        )
        full = "".join(chunks)
        # 1 initial + 2 configured continuations, then an honest notice.
        assert provider.create_calls == 3
        assert "length limit" in full

    async def test_long_answers_continue_well_past_two_cutoffs(self):
        agent = make_test_agent()
        parts = [text_resp(f"section {i} body text. ", stop="max_tokens") for i in range(6)]
        provider = FakeProvider([*parts, text_resp("the end")])
        agent.ai_client = provider

        full = "".join(
            await collect(
                agent._agentic_loop("sys", [{"role": "user", "content": "hi"}], [], False, "hi")
            )
        )
        assert provider.create_calls == 7
        assert "section 5" in full and full.endswith("the end")
        assert "length limit" not in full

    async def test_repeating_continuation_stops_with_notice(self):
        agent = make_test_agent()
        looping = " ".join(f"word{i}" for i in range(40))
        provider = FakeProvider([text_resp(looping, stop="max_tokens")] * 3)
        agent.ai_client = provider

        full = "".join(
            await collect(
                agent._agentic_loop("sys", [{"role": "user", "content": "hi"}], [], False, "hi")
            )
        )
        # The second turn only repeats the first: stop instead of looping.
        assert provider.create_calls == 2
        assert "length limit" in full


# ═══════════════════════════════════════════════════════════════════════════════
# BONUS — EMPTY OUTPUT → TOOL-RESULT SUMMARY (NO FILLER)
# ═══════════════════════════════════════════════════════════════════════════════


class TestEmptyOutputSummary:
    def test_no_hindi_filler_string_in_codebase(self):
        src = (Path(__file__).parent.parent / "backend" / "agents" / "base.py").read_text()
        assert "saransh" not in src

    async def test_summarize_tool_results_yields_summary(self):
        agent = make_test_agent()
        final = text_resp("Summary: all good")
        provider = FakeStreamingProvider([], stream_chunks=["Summary: ", "all good"], final=final)
        agent.ai_client = provider

        out = await collect(
            agent._summarize_tool_results("do things", [{"name": "tool_a", "result": {"ok": 1}}])
        )
        assert "".join(out) == "Summary: all good"

    async def test_summarize_failure_is_not_replayed_after_tool_execution(self):
        agent = make_test_agent()

        class BrokenStreamProvider(FakeProvider):
            def stream(self, *a, **k):
                raise RuntimeError("no stream")

        provider = BrokenStreamProvider([text_resp("created summary")])
        agent.ai_client = provider

        with pytest.raises(RuntimeError, match="no stream"):
            await collect(
                agent._summarize_tool_results(
                    "do things", [{"name": "tool_a", "result": {"ok": 1}}]
                )
            )
        assert provider.create_calls == 0


# ═══════════════════════════════════════════════════════════════════════════════
# ISSUE 6 — MEMORY INJECTION (REGRESSION)
# ═══════════════════════════════════════════════════════════════════════════════


class TestMemoryInjection:
    """Issue 6 regression: think() must inject Dhikr memories into the prompt.

    Root cause (2026-09-30): think() called ``memory.recall(task, top_k=3)``
    but DhikrMemorySystem.recall() takes ``limit`` — TypeError on every chat
    turn, swallowed by a bare ``except: pass``, so memory injection silently
    never happened.
    """

    async def test_think_injects_recalled_memories(self, tmp_path):
        from memory.dhikr import DhikrMemorySystem
        from reasoning.context_manager import ContextManager

        mem = DhikrMemorySystem(db_path=str(tmp_path / "mem.db"))
        await mem.remember(
            "The user prefers concise answers with bullet points",
            memory_type="preference",
            importance=0.9,
            tags=["preference"],
        )

        agent = make_test_agent()
        agent.memory = mem
        agent.context_manager = ContextManager()

        captured = {}

        class CapturingProvider(FakeProvider):
            def create(self, model, max_tokens, system, messages, tools=None, temperature=None):
                captured["messages"] = messages
                return super().create(model, max_tokens, system, messages, tools, temperature)

        agent.ai_client = CapturingProvider([text_resp("ok")])

        chunks = [c async for c in agent.think("give me concise answers")]
        assert "ok" in "".join(chunks)

        all_content = " ".join(
            m.get("content", "") for m in captured["messages"] if isinstance(m.get("content"), str)
        )
        assert "[Context from Dhikr memory]" in all_content
        assert "bullet points" in all_content


# ═══════════════════════════════════════════════════════════════════════════════
# PROVIDER STREAM WRAPPERS
# ═══════════════════════════════════════════════════════════════════════════════


class TestStreamWrappers:
    def test_anthropic_wrapper_final_response(self):
        fake_msg = SimpleNamespace(
            content=[
                SimpleNamespace(type="text", text="hi"),
                SimpleNamespace(type="tool_use", id="t1", name="search", input={"q": "x"}),
            ],
            stop_reason="tool_use",
            model="claude-x",
            usage=SimpleNamespace(input_tokens=5, output_tokens=7),
        )

        class FakeAnthropicStream:
            def __iter__(self):
                yield SimpleNamespace(
                    type="content_block_delta", delta=SimpleNamespace(type="text_delta", text="hi")
                )

            def get_final_message(self):
                return fake_msg

        fake_stream = FakeAnthropicStream()
        mgr = SimpleNamespace()
        mgr.__enter__ = lambda: fake_stream
        mgr.__exit__ = lambda *a: False

        with _AnthropicStreamWrapper(mgr) as s:
            assert list(s.text_stream) == ["hi"]
            resp = s.get_final_response()

        assert resp.stop_reason == "tool_use"
        assert resp.usage == {"input": 5, "output": 7}
        tool_blocks = [b for b in resp.content if b.type == "tool_use"]
        assert len(tool_blocks) == 1
        assert tool_blocks[0].name == "search"
        assert tool_blocks[0].input == {"q": "x"}

    def test_openai_wrapper_accumulates_tool_calls(self):
        def delta(content=None, tool_calls=None):
            return SimpleNamespace(content=content, tool_calls=tool_calls)

        def chunk(d, finish=None):
            return SimpleNamespace(choices=[SimpleNamespace(delta=d, finish_reason=finish)])

        tc1 = SimpleNamespace(
            index=0,
            id="call_1",
            function=SimpleNamespace(name="search", arguments='{"q":'),
        )
        tc2 = SimpleNamespace(
            index=0,
            id="",
            function=SimpleNamespace(name="", arguments='"x"}'),
        )
        w = _OpenAIStreamWrapper(None, "m", 10, [])
        w._stream = [
            chunk(delta(content="hi")),
            chunk(delta(tool_calls=[tc1])),
            chunk(delta(tool_calls=[tc2]), finish="tool_calls"),
        ]

        assert list(w.text_stream) == ["hi"]
        resp = w.get_final_response()
        assert resp.stop_reason == "tool_use"
        tool_blocks = [b for b in resp.content if b.type == "tool_use"]
        assert len(tool_blocks) == 1
        assert tool_blocks[0].id == "call_1"
        assert tool_blocks[0].name == "search"
        assert tool_blocks[0].input == {"q": "x"}

    def test_openai_wrapper_finish_reason_mapping(self):
        def chunk(finish):
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        delta=SimpleNamespace(content="x", tool_calls=None),
                        finish_reason=finish,
                    )
                ]
            )

        for finish, expected in [("stop", "end_turn"), ("length", "max_tokens")]:
            w = _OpenAIStreamWrapper(None, "m", 10, [])
            w._stream = [chunk(finish)]
            list(w.text_stream)
            assert w.get_final_response().stop_reason == expected
