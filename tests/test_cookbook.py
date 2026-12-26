"""The Cookbook: hardware probes, llmfit, the recommendations and the admin routes.

Security properties checked here: probes run without a shell, with fixed arguments and
no secrets in their environment, bounded in time and output; a failing probe is never
reported as zero memory; the routes are for administrators only; commands are built
only from values that match strict patterns.
"""

import asyncio
import contextlib
import functools
import inspect
import json
import os
import secrets
import signal
import stat
import sys
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import psutil
import pytest
from fastapi.testclient import TestClient

from cookbook import catalog, hardware, llmfit_cli, pull, recommend
from memory.dhikr import DhikrMemorySystem
from security import sakk
from security.auth import MizanAuth
from security.izn import IznPermission

NO_GPU = {"value": None, "source": "probe", "available": False, "reason": "no GPU found"}


def hw(ram=16.0, vram=None, unified=False, source="probe"):
    """A hardware description as hardware.describe makes it."""
    gpu = NO_GPU if vram is None else {"value": vram, "source": source, "available": True}
    return {
        "ram_gb": {"value": ram, "source": source, "available": ram is not None},
        "available_ram_gb": {"value": ram, "source": source, "available": ram is not None},
        "vram_gb": gpu,
        "unified_memory": unified,
    }


# ── Probes ───────────────────────────────────────────────────────────────


def python(code: str) -> list[str]:
    return [sys.executable, "-I", "-c", code]


async def test_a_probe_that_does_not_answer_in_time_is_stopped_with_a_reason():
    ran = await hardware.run_program(python("import time; time.sleep(30)"), seconds=0.3)
    assert not ran.ok and "no answer within 0.3 s" in ran.reason


async def test_a_probe_has_one_deadline_for_writing_and_exiting():
    # Writes for most of its time, closes its output, then lingers: the limit covers both.
    lingers = (
        "import os, time; time.sleep(0.8); print('hi', flush=True); os.close(1); time.sleep(10)"
    )
    started = time.monotonic()
    ran = await hardware.run_program(python(lingers), seconds=1.0)
    assert not ran.ok and "no answer within 1 s" in ran.reason
    assert time.monotonic() - started < 1.5


def _running(pid: int) -> bool:
    """Running, as opposed to gone or a zombie left for init to reap."""
    try:
        return psutil.Process(pid).status() not in (psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD)
    except psutil.NoSuchProcess:
        return False


async def test_a_probe_stopped_in_time_leaves_nothing_of_it_running(tmp_path):
    noted = tmp_path / "pid"
    starts_a_child = (
        "import subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
        f"open({str(noted)!r}, 'w').write(str(child.pid))\n"
        "time.sleep(30)\n"
    )
    ran = await hardware.run_program(python(starts_a_child), seconds=1.5)
    assert not ran.ok
    child = int(noted.read_text())
    try:
        for _ in range(50):
            if not _running(child):
                break
            await asyncio.sleep(0.02)
        assert not _running(child)
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.kill(child, signal.SIGKILL)


async def test_a_probe_that_writes_too_much_is_stopped_with_a_reason():
    # Bounded: on Python 3.11 waiting for the stopped program hung on its unread output.
    ran = await asyncio.wait_for(
        hardware.run_program(python("print('x' * 200000)"), limit=1024), 10
    )
    assert not ran.ok and "more than 1 KB" in ran.reason


async def test_a_probe_that_fails_says_so():
    ran = await hardware.run_program(python("import sys; sys.exit(3)"))
    assert not ran.ok and ran.reason.endswith("exited with status 3")
    missing = await hardware.probe("surely-not-an-installed-program")
    assert not missing.ok and missing.reason == "surely-not-an-installed-program is not installed"


async def test_a_probe_sees_none_of_mizans_secrets(monkeypatch):
    hidden = "fixture-" + secrets.token_hex(8)
    monkeypatch.setenv("OPENAI_API_KEY", hidden)
    monkeypatch.setenv("VLLM_API_KEY", hidden)
    ran = await hardware.run_program(python("import os, json; print(json.dumps(dict(os.environ)))"))
    seen = json.loads(ran.output)
    assert hidden not in ran.output
    assert set(seen) <= {*hardware.PROBE_ENVIRONMENT, "LANG", "LC_ALL", "LC_CTYPE"}


async def test_every_probe_runs_a_fixed_argv_without_a_shell(monkeypatch):
    calls = []

    async def fake_exec(*argv, **options):
        calls.append((argv, options))
        raise FileNotFoundError

    monkeypatch.setattr(hardware.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(hardware.asyncio, "create_subprocess_exec", fake_exec)
    measured = await hardware._measure()
    argvs = [argv for argv, _ in calls]
    assert (
        "/usr/bin/nvidia-smi",
        "--query-gpu=name,memory.total,memory.free",
        "--format=csv,noheader,nounits",
    ) in argvs
    assert ("/usr/bin/rocm-smi", "--showproductname", "--showmeminfo", "vram", "--json") in argvs
    assert all("shell" not in options for _, options in calls)
    assert all(
        p["reason"].endswith("could not start (FileNotFoundError)") for p in measured["probes"]
    )
    for module in (hardware, llmfit_cli, recommend):
        source = inspect.getsource(module)
        assert "create_subprocess_shell" not in source and "shell=True" not in source
        assert "os.system" not in source and "subprocess.run" not in source


def test_nvidia_and_rocm_output_is_read_per_gpu():
    gpus = hardware.parse_nvidia("NVIDIA GeForce RTX 4090, 24576, 20480\nweird line\n")
    assert gpus == [
        {
            "name": "NVIDIA GeForce RTX 4090",
            "vendor": "nvidia",
            "vram_gb": 24.0,
            "free_vram_gb": 20.0,
        }
    ]
    assert hardware.parse_nvidia("A, B, 0, 0") == []  # no memory: no GPU, never a 0 GB one
    rocm = json.dumps(
        {
            "card0": {
                "Card Series": "Radeon Fixture",
                "VRAM Total Memory (B)": str(16 * 1024**3),
                "VRAM Total Used Memory (B)": str(4 * 1024**3),
            }
        }
    )
    assert hardware.parse_rocm(rocm) == [
        {"name": "Radeon Fixture", "vendor": "amd", "vram_gb": 16.0, "free_vram_gb": 12.0}
    ]
    assert hardware.parse_rocm("not json") == []


def test_hostile_rocm_output_reads_as_no_gpu_never_an_error():
    # Nested past Python's recursion limit, well inside the 64 KB a probe may write.
    assert hardware.parse_rocm("[" * 60000) == []
    used_more_than_it_has = json.dumps(
        {
            "card0": {
                "Card Series": "Radeon Fixture",
                "VRAM Total Memory (B)": str(8 * 1024**3),
                "VRAM Total Used Memory (B)": str(9 * 1024**3),
            }
        }
    )
    [gpu] = hardware.parse_rocm(used_more_than_it_has)
    assert gpu["vram_gb"] == 8.0 and gpu["free_vram_gb"] is None


def test_a_failed_probe_is_unavailable_with_its_reason_never_zero(monkeypatch):
    monkeypatch.delenv("MIZAN_COOKBOOK_RAM_GB", raising=False)
    monkeypatch.delenv("MIZAN_COOKBOOK_VRAM_GB", raising=False)
    measured = {
        "memory_reason": "psutil could not read memory (OSError)",
        "probes": [
            {"name": "nvidia-smi", "ok": False, "reason": "nvidia-smi gave no answer within 2 s"}
        ],
        "gpus": [],
    }
    described = hardware.describe(measured, 0.0)
    for name in ("ram_gb", "available_ram_gb", "vram_gb"):
        assert described[name]["value"] is None and not described[name]["available"]
    assert "nvidia-smi gave no answer within 2 s" in described["vram_gb"]["reason"]
    assert described["ram_gb"]["reason"] == "psutil could not read memory (OSError)"
    assert hardware.budget(described) == (None, None, False)


def test_overrides_win_and_say_so(monkeypatch):
    monkeypatch.setenv("MIZAN_COOKBOOK_RAM_GB", "64")
    monkeypatch.setenv("MIZAN_COOKBOOK_VRAM_GB", "0")
    measured = {
        "ram_gb": 8.0,
        "available_ram_gb": 4.0,
        "probes": [],
        "gpus": [{"name": "G", "vendor": "nvidia", "vram_gb": 24.0, "free_vram_gb": 1.0}],
    }
    described = hardware.describe(measured, 0.0)
    assert described["ram_gb"] == {
        "value": 64.0,
        "source": "override",
        "available": True,
        "reason": None,
    }
    assert described["vram_gb"]["value"] == 0.0 and described["vram_gb"]["source"] == "override"
    assert described["backend"] == "cpu"
    assert hardware.budget(described) == (64.0, None, False)  # 0 GB of GPU: no GPU
    monkeypatch.setenv("MIZAN_COOKBOOK_VRAM_GB", "")
    described = hardware.describe(measured, 0.0)
    assert described["vram_gb"]["value"] == 24.0 and described["vram_gb"]["source"] == "probe"
    assert described["backend"] == "cuda"


def test_gpu_memory_set_with_no_gpu_found_does_not_say_cpu(monkeypatch):
    # Planning for another machine's GPU: the models are judged for a GPU, so the page
    # must not say they run on the CPU; which kind of GPU is not known.
    monkeypatch.delenv("MIZAN_COOKBOOK_RAM_GB", raising=False)
    monkeypatch.setenv("MIZAN_COOKBOOK_VRAM_GB", "24")
    measured = {"ram_gb": 64.0, "available_ram_gb": 32.0, "probes": [], "gpus": []}
    described = hardware.describe(measured, 0.0)
    assert described["backend"] == "gpu"
    assert hardware.budget(described) == (32.0, 24.0, False)


async def test_measurements_are_kept_five_minutes_unless_fresh(monkeypatch):
    measured = AsyncMock(
        return_value={"ram_gb": 8.0, "available_ram_gb": 6.0, "probes": [], "gpus": []}
    )
    monkeypatch.setattr(hardware, "_measure", measured)
    monkeypatch.setattr(hardware, "_cache", None)
    await hardware.detect()
    await hardware.detect()
    assert measured.await_count == 1
    await hardware.detect(fresh=True)
    assert measured.await_count == 2


async def test_this_machine_is_measured_without_error(monkeypatch):
    monkeypatch.setattr(hardware, "_cache", None)
    described = await hardware.detect(fresh=True)
    assert described["ram_gb"]["available"] and described["ram_gb"]["value"] > 0
    assert described["cpu_cores"]["value"] >= 1


# ── llmfit ───────────────────────────────────────────────────────────────

LLMFIT_DOCUMENT = {
    "system": {"total_ram_gb": 31.2},
    "models": [
        {
            "name": "org/fixture-8b",
            "params_b": 8.03,
            "context_length": 131072,
            "effective_context_length": 8192,
            "category": "Coding",
            "fit_level": "good",
            "run_mode": "cpu_offload",
            "best_quant": "Q4_K_M",
            "quantization": "Q4_K_M",
            "memory_required_gb": 6.1,
            "memory_available_gb": 24.0,
            "license": "apache-2.0",
            "ollama_name": "fixture:8b",
            "gguf_sources": [{"repo": "org/fixture-8b-GGUF", "provider": "org"}],
            "a_key_from_the_future": {"ignored": True},
        },
        {
            "name": "org/fixture-1b",
            "params_b": 1.2,
            "context_length": 32768,
            "effective_context_length": 8192,
            "category": "General",
            "fit_level": "perfect",
            "run_mode": "gpu",
            "best_quant": "Q8_0",
            "memory_required_gb": 2.0,
            "memory_available_gb": 24.0,
            "license": "mit",
            "ollama_name": "bad tag; rm -rf /",
            "gguf_sources": [{"repo": "org/$(evil)"}],
        },
    ],
}


def fake_llmfit(tmp_path, document=None, exit_code=0):
    """An executable that answers like llmfit and keeps the argv it was given."""
    script = tmp_path / "llmfit"
    argv_file = tmp_path / "argv.json"
    body = json.dumps(LLMFIT_DOCUMENT if document is None else document)
    script.write_text(
        f"#!{sys.executable} -I\n"
        "import json, sys\n"
        f"open({str(argv_file)!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "if sys.argv[1:] == ['--version']:\n"
        "    print('llmfit 1.1.22'); sys.exit(0)\n"
        f"sys.stdout.write({body!r})\n"
        f"sys.exit({exit_code})\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script, argv_file


async def test_llmfit_is_used_only_when_installed_or_named(monkeypatch, tmp_path):
    monkeypatch.delenv("MIZAN_LLMFIT", raising=False)
    monkeypatch.setattr(llmfit_cli.shutil, "which", lambda name: None)
    assert llmfit_cli.program() == (None, "llmfit is not installed")
    assert not (await llmfit_cli.recommend()).available
    monkeypatch.setenv("MIZAN_LLMFIT", "llmfit")  # not a full path
    assert llmfit_cli.program()[0] is None
    monkeypatch.setenv("MIZAN_LLMFIT", str(tmp_path / "missing"))
    assert llmfit_cli.program()[0] is None


async def test_llmfit_runs_fixed_arguments_and_its_json_is_read(monkeypatch, tmp_path):
    script, argv_file = fake_llmfit(tmp_path)
    monkeypatch.setenv("MIZAN_LLMFIT", str(script))
    answer = await llmfit_cli.recommend(ram_gb=32.0)
    assert answer.available and answer.version == "llmfit 1.1.22"
    calls = [json.loads(line) for line in argv_file.read_text().splitlines()]
    assert calls == [
        ["--version"],
        ["recommend", "--json", "--codes", "--limit", "50", "--ram", "32.00G"],
    ]
    rows = recommend.from_llmfit(answer.models, None)
    assert [row["name"] for row in rows] == ["org/fixture-1b", "org/fixture-8b"]  # gpu first
    good, bad = rows[1], rows[0]
    assert good["run_mode"] == "cpu_offload" and good["category"] == "coding"
    assert good["ollama_tag"] == "fixture:8b" and good["gguf_repo"] == "org/fixture-8b-GGUF"
    assert [c["command"] for c in good["commands"]] == [
        "ollama pull fixture:8b",
        "llama-server -hf org/fixture-8b-GGUF:Q4_K_M",
    ]
    assert bad["ollama_tag"] is None and bad["gguf_repo"] is None and bad["commands"] == []
    assert [row["name"] for row in recommend.from_llmfit(answer.models, "coding")] == [
        "org/fixture-8b"
    ]


async def test_a_failing_llmfit_is_reported_and_mizan_answers(monkeypatch, tmp_path):
    script, _ = fake_llmfit(tmp_path, exit_code=1)
    monkeypatch.setenv("MIZAN_LLMFIT", str(script))
    failed = await llmfit_cli.recommend()
    assert not failed.available and failed.reason == "llmfit exited with status 1"
    script, _ = fake_llmfit(tmp_path, document={"models": "not a list"})
    garbled = await llmfit_cli.recommend()
    assert not garbled.available and "not the JSON expected" in garbled.reason


async def test_llmfit_json_too_deep_to_read_is_reported_and_its_version_asked_briefly(
    monkeypatch,
):
    monkeypatch.setattr(llmfit_cli, "program", lambda: ("/opt/fixture/llmfit", ""))
    asked = []

    async def ran(argv, *, seconds, limit):
        asked.append((argv[1:], seconds))
        version = argv[1:] == ["--version"]
        return hardware.Ran(True, "llmfit 1.1.22" if version else "[" * 60000)

    monkeypatch.setattr(llmfit_cli, "run_program", ran)
    answer = await llmfit_cli.recommend()
    assert not answer.available and "not the JSON expected" in answer.reason
    assert asked[0] == (["--version"], hardware.PROBE_SECONDS)
    assert asked[1][1] == llmfit_cli.LLMFIT_SECONDS


# ── Recommendations ──────────────────────────────────────────────────────


def test_the_catalogue_is_pinned_facts_with_llmfits_credit():
    source = catalog.source()
    assert source["commit"] == "95bfc5abfa21944cce647339c0ad2d3494980473"
    assert len(source["sha256"]) == 64 and source["licence"] == "MIT"
    models = catalog.models()
    assert len(models) == catalog.load()["count"] > 100
    downloads = [m["hf_downloads"] for m in models]
    assert downloads == sorted(downloads, reverse=True)
    for model in models:
        assert model["category"] in catalog.USE_CASES
        assert model["num_hidden_layers"] and model["num_key_value_heads"] and model["head_dim"]
        assert model["license"] and model["hf_downloads"] >= 100_000
        assert set(model) == {
            "name",
            "provider",
            "parameters_raw",
            "num_hidden_layers",
            "num_key_value_heads",
            "head_dim",
            "context_length",
            "license",
            "gguf_repo",
            "is_moe",
            "active_parameters",
            "capabilities",
            "release_date",
            "hf_downloads",
            "format",
            "quantization",
            "category",
        }


def test_mizans_estimate_ranks_by_run_mode_then_downloads_and_never_guesses_ollama_tags():
    rows, reason = recommend.from_catalog(hw(ram=24.0, vram=8.0), None)
    assert reason == "" and rows
    ranks = [recommend.RUN_RANK[row["run_mode"]] for row in rows]
    assert ranks == sorted(ranks)
    assert {row["run_mode"] for row in rows} <= {"gpu", "cpu_offload"}
    assert all(row["ollama_tag"] is None for row in rows)
    for row in rows:
        for command in row["commands"]:
            assert command["command"] == f"llama-server -hf {row['gguf_repo']}:{row['quant']}"
        assert row["memory_required_gb"] <= row["memory_available_gb"]
    cpu_rows, _ = recommend.from_catalog(hw(ram=8.0), "coding")
    assert cpu_rows and {row["run_mode"] for row in cpu_rows} == {"cpu"}
    assert {row["category"] for row in cpu_rows} == {"coding"}


def test_without_memory_mizan_says_why_instead_of_guessing():
    rows, reason = recommend.from_catalog(hw(ram=None), None)
    assert rows == [] and "MIZAN_COOKBOOK_RAM_GB" in reason


@pytest.mark.parametrize(
    ("tag", "repo", "quant", "shown"),
    [
        ("example:8b", "org/model-GGUF", "Q4_K_M", 2),
        ("hf.co/org/model-gguf:Q4_K_M", None, "Q4_K_M", 1),
        ("hf.co/org/Model-GGUF:Q4_K_M", None, "Q4_K_M", 0),  # lower case before the colon
        ("Example:8b", None, "Q4_K_M", 0),  # Ollama tags are lower case
        ("x; rm -rf ~", "org/m && curl evil", "Q4_K_M", 0),
        (None, "org/model-GGUF", "AWQ-4bit", 0),  # llama-server reads GGUF only
        (None, "org/model-GGUF", "Q4_K_M`id`", 0),
    ],
)
def test_commands_are_built_only_from_strict_values(tag, repo, quant, shown):
    assert len(recommend.commands(tag, repo, quant)) == shown


async def test_the_cookbook_answers_in_one_shape_whichever_engine(monkeypatch, tmp_path):
    monkeypatch.setattr(hardware, "detect", AsyncMock(return_value=hw(ram=16.0, vram=12.0)))
    monkeypatch.delenv("MIZAN_LLMFIT", raising=False)
    monkeypatch.setattr(llmfit_cli.shutil, "which", lambda name: None)
    own = await recommend.cookbook(limit=5)
    assert own["engine"] == "mizan" and own["llmfit"]["reason"] == "llmfit is not installed"
    assert len(own["models"]) == 5 and own["catalogue"]["licence"] == "MIT"
    script, _ = fake_llmfit(tmp_path)
    monkeypatch.setenv("MIZAN_LLMFIT", str(script))
    asked = await recommend.cookbook(limit=5)
    assert asked["engine"] == "llmfit" and asked["engine_version"] == "llmfit 1.1.22"
    assert set(asked) == set(own)
    assert set(asked["models"][0]) == set(own["models"][0])


# ── Routes ───────────────────────────────────────────────────────────────


@pytest.fixture
def api(tmp_path, monkeypatch, mock_wali):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "memory.db"))
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MIZAN_OWNED_DB", str(tmp_path / "owned.sqlite3"))
    monkeypatch.setenv("MIZAN_WORKSPACE_ROOT", str(tmp_path / "workspaces"))
    for name in ("OLLAMA_URL", "MIZAN_LLMFIT", "LLAMACPP_URL", "VLLM_URL", "LMSTUDIO_URL"):
        monkeypatch.delenv(name, raising=False)
    sakk._STORES.clear()
    import api.main as main

    auth = MizanAuth("cookbook-test-signing-" * 4, data_dir=str(tmp_path / "users"))
    admin = auth.create_user("root", "fixture-password", roles=["admin"])
    alice = auth.create_user("alice", "fixture-password", roles=["user"])
    monkeypatch.setattr(main, "auth", auth)
    monkeypatch.setattr(main, "memory", DhikrMemorySystem(str(tmp_path / "memory.db")))
    monkeypatch.setattr(main, "active_agents", {})
    monkeypatch.setattr(main, "balancer", SimpleNamespace(register=Mock(), agents={}))
    monkeypatch.setattr(main, "manager", SimpleNamespace(broadcast=AsyncMock()))
    monkeypatch.setattr(main, "event_bus", SimpleNamespace(emit=AsyncMock()))
    monkeypatch.setattr(main, "wali", mock_wali)
    monkeypatch.setattr(main, "izn", IznPermission())
    monkeypatch.setattr(main, "plugin_manager", None)
    monkeypatch.setattr(hardware, "detect", AsyncMock(return_value=hw(ram=16.0, vram=12.0)))
    monkeypatch.setattr(llmfit_cli.shutil, "which", lambda name: None)
    client = TestClient(main.app, raise_server_exceptions=False)

    def bearer(record):
        return {"Authorization": "Bearer " + auth.create_token(record)}

    return SimpleNamespace(
        main=main, client=client, admin=bearer(admin), alice=bearer(alice), admin_id=admin.id
    )


def test_only_administrators_reach_the_cookbook(api, monkeypatch):
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:9")
    assert api.client.get("/api/cookbook", headers=api.alice).status_code == 403
    pulled = api.client.post("/api/cookbook/pull", headers=api.alice, json={"tag": "example:8b"})
    assert pulled.status_code == 403
    assert api.client.get("/api/cookbook").status_code == 401
    seen = api.client.get("/api/cookbook?limit=3&use_case=chat&fresh=1", headers=api.admin)
    assert seen.status_code == 200, seen.text
    body = seen.json()
    assert body["engine"] == "mizan" and len(body["models"]) == 3
    assert {m["category"] for m in body["models"]} == {"chat"}
    assert body["pull"] == {"available": True}
    assert api.client.get("/api/cookbook?limit=201", headers=api.admin).status_code == 422
    assert api.client.get("/api/cookbook?use_case=$(x)", headers=api.admin).status_code == 422


def test_a_pull_needs_ollama_and_a_valid_tag(api):
    response = api.client.post("/api/cookbook/pull", headers=api.admin, json={"tag": "example:8b"})
    assert response.status_code == 409 and "OLLAMA_URL" in response.text
    for tag in ("Example:8b", "example; rm -rf /", "-v", "a" * 200, ""):
        bad = api.client.post("/api/cookbook/pull", headers=api.admin, json={"tag": tag})
        assert bad.status_code == 422, tag


def test_a_pull_streams_ollamas_progress_and_leaves_a_receipt(api, monkeypatch):
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:11434/")
    asked = []

    def ollama(request):
        asked.append((str(request.url), json.loads(request.content)))
        lines = [
            {"status": "pulling manifest"},
            {"status": "pulling abc", "digest": "abc", "total": 100, "completed": 40},
            {"status": "success"},
        ]
        return httpx.Response(200, content="\n".join(json.dumps(x) for x in lines) + "\n")

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        functools.partial(httpx.AsyncClient, transport=httpx.MockTransport(ollama)),
    )
    response = api.client.post("/api/cookbook/pull", headers=api.admin, json={"tag": "example:8b"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert asked == [("http://127.0.0.1:11434/api/pull", {"model": "example:8b", "stream": True})]
    events = [block for block in response.text.split("\n\n") if block]
    assert events[1].startswith("event: progress")
    assert '"completed": 40' in events[1] and '"total": 100' in events[1]
    assert events[-1] == 'event: done\ndata: {"status": "success"}'
    receipts = sakk.store().receipts(api.admin_id, kind="system")
    assert any("example:8b" in r["display"] for r in receipts)
    # The tag the administrator typed is in the hashed body only under their key.
    pulled = [r for r in receipts if r.get("action") == "ollama_pull"]
    assert pulled and pulled[0]["tag"] == sakk.store().mac(api.admin_id, "example:8b")


def test_an_ollama_error_is_passed_on(api, monkeypatch):
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:11434")
    reply = httpx.Response(
        200, content=json.dumps({"error": "pull model manifest: file does not exist"})
    )
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        functools.partial(httpx.AsyncClient, transport=httpx.MockTransport(lambda request: reply)),
    )
    response = api.client.post("/api/cookbook/pull", headers=api.admin, json={"tag": "nope:1b"})
    assert response.text.startswith("event: error") and "does not exist" in response.text


async def _chunks(*parts: bytes):
    for part in parts:
        yield part


async def _read(chunks, **bounds) -> list[bytes]:
    return [line async for line in pull.lines(chunks, **bounds)]


async def test_pull_lines_are_split_across_reads_and_bounded():
    assert await _read(_chunks(b'{"a":', b'1}\n{"b"', b":2}\n", b"tail")) == [
        b'{"a":1}',
        b'{"b":2}',
        b"tail",
    ]
    assert await _read(_chunks(b"x" * 8, b"\n"), limit=8) == [b"x" * 8]
    with pytest.raises(pull.LineTooLong):
        await _read(_chunks(b"x" * 5, b"x" * 4, b"\n"), limit=8)
    with pytest.raises(pull.LineTooLong):
        await _read(_chunks(b"x" * 9), limit=8)  # the last line, with no newline


def _streamed_ollama(monkeypatch, body):
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:11434")
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        functools.partial(
            httpx.AsyncClient,
            transport=httpx.MockTransport(lambda request: httpx.Response(200, content=body())),
        ),
    )


def test_a_pull_stops_at_a_line_too_long_to_be_ollamas_without_reading_on(api, monkeypatch):
    sent = []

    async def endless_line():
        for _ in range(10_000):  # 10 MB with no newline
            sent.append(1)
            yield b"x" * 1024

    _streamed_ollama(monkeypatch, endless_line)
    response = api.client.post("/api/cookbook/pull", headers=api.admin, json={"tag": "example:8b"})
    assert response.text.startswith("event: error") and "8 KB" in response.text
    assert len(sent) < 50  # stopped near 8 KB, not after the whole body


def test_a_pull_asks_for_and_reads_only_uncompressed_bytes(api, monkeypatch):
    # A compressed body would be expanded before the 8 KB bound could see it.
    import gzip

    asked = []

    def compressed(request):
        asked.append(request.headers.get("accept-encoding"))
        return httpx.Response(
            200,
            headers={"Content-Encoding": "gzip"},
            content=gzip.compress(b'{"status": "success"}\n'),
        )

    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:11434")
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        functools.partial(httpx.AsyncClient, transport=httpx.MockTransport(compressed)),
    )
    response = api.client.post("/api/cookbook/pull", headers=api.admin, json={"tag": "example:8b"})
    assert asked == ["identity"]
    assert response.text.startswith("event: error") and "compressed" in response.text


def test_a_pull_has_one_deadline_however_steady_the_progress(api, monkeypatch):
    monkeypatch.setattr(pull, "PULL_SECONDS", 0.3)
    sent = []

    async def steady():
        for _ in range(100):
            sent.append(1)
            yield b'{"status": "pulling fixture"}\n'
            await asyncio.sleep(0.05)

    _streamed_ollama(monkeypatch, steady)
    response = api.client.post("/api/cookbook/pull", headers=api.admin, json={"tag": "example:8b"})
    frames = [block for block in response.text.split("\n\n") if block]
    assert frames[-1].startswith("event: error") and "Stopped waiting" in frames[-1]
    assert len(sent) < 20


def test_settings_list_a_local_runtime_only_once_its_url_is_set(api, monkeypatch):
    import providers

    monkeypatch.setattr(providers, "_LIVE_MODELS", {})
    monkeypatch.setattr(api.main, "get_provider_status", providers.get_provider_status)
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:9")  # refused at once
    names = {
        p["name"] for p in api.client.get("/api/settings", headers=api.admin).json()["providers"]
    }
    assert not names & {"llamacpp", "vllm", "lmstudio"}
    credential = "fixture-" + secrets.token_hex(8)
    monkeypatch.setenv("VLLM_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("VLLM_API_KEY", credential)
    responses = [
        api.client.get(path, headers=api.admin)
        for path in (
            "/api/settings",
            "/api/providers",
            "/api/settings/runtime",
            "/api/providers/vllm/models",
            "/api/providers/vllm/health",
        )
    ]
    for response in responses:
        assert response.status_code == 200, response.text
        assert credential not in response.text
    vllm = {p["name"]: p for p in responses[0].json()["providers"]}["vllm"]
    assert vllm["key_set"] and not vllm["healthy"]  # nothing listens there
    listed = {p["name"]: p for p in responses[1].json()["providers"]}
    assert listed["vllm"]["local"] and "llamacpp" not in listed
