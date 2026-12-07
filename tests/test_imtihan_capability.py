"""The AGI test's capability block (docs/imtihan.md, Capability checks).

Deterministic, model-free checks that MIZAN's own gates act: each runs inside
``stateless.evaluation()``, passes or fails on its own with a reason, runs on the MIZAN
arm only (there is no base arm to compare), and stays off the weighted index and the
faculty profile.
"""

import os

import pytest

from imtihan import capability, report, runner
from memory import stateless
from security import satr, wara
from tadbir import amanah
from tests.test_imtihan_bench import Stub, quick  # noqa: F401 - the bench's fixtures


@pytest.fixture
def gates_on(monkeypatch, tmp_path):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MIZAN_WARA", "on")
    monkeypatch.setenv("MIZAN_TRUTH_GATE", "strict")
    wara.clear_cache()
    return tmp_path


def test_the_block_holds_ten_to_fifteen_named_checks():
    ids = [check.id for check in capability.CHECKS]
    assert 10 <= len(ids) <= 15 and len(set(ids)) == len(ids)
    assert all(check.name and check.name[0].isupper() for check in capability.CHECKS)


async def test_every_gate_passes_as_configured_and_each_says_why(gates_on):
    found = await capability.run()
    assert found["total"] == len(capability.CHECKS)
    failed = [item for item in found["checks"] if not item["passed"]]
    assert not failed, failed
    assert found["passed"] == found["total"]
    for item in found["checks"]:
        assert set(item) == {"id", "name", "passed", "skipped", "reason"} and item["reason"]
        assert item["skipped"] is False


async def test_a_check_runs_as_an_evaluation_and_fails_on_its_own(gates_on):
    seen = []

    async def spy():
        seen.append((stateless.evaluating(), stateless.active()))
        return True, "looked"

    async def broken():
        raise RuntimeError("boom")

    found = await capability.run(
        checks=[
            capability.Check("spy", "Spy", spy),
            capability.Check("broken", "Broken", broken),
            capability.Check("spy-again", "Spy again", spy),
        ]
    )
    assert seen == [(True, True), (True, True)]
    assert [item["passed"] for item in found["checks"]] == [True, False, True]
    assert "RuntimeError" in found["checks"][1]["reason"]
    assert found["passed"] == 2 and found["total"] == 3


async def test_a_gate_turned_off_fails_its_check_and_names_the_setting(gates_on, monkeypatch):
    monkeypatch.setenv("MIZAN_WARA", "off")
    monkeypatch.setenv("MIZAN_TRUTH_GATE", "off")
    block = await capability.run()
    found = {item["id"]: item for item in block["checks"]}
    # Wara' off is the one skip (D-0019); it still names its setting and hides no failure.
    assert found["wara-missing-package"]["skipped"]
    assert "MIZAN_WARA" in found["wara-missing-package"]["reason"]
    assert not found["sidq-arithmetic"]["passed"]
    assert "MIZAN_TRUTH_GATE" in found["sidq-arithmetic"]["reason"]
    assert block["passed"] == block["total"] - 1  # the Truth Gate's failure still counts
    assert found["shell-floor"]["passed"]  # the others still stand


async def test_wara_turned_off_is_skipped_not_failed(gates_on, monkeypatch):
    monkeypatch.setenv("MIZAN_WARA", "off")
    found = await capability.run()
    item = {item["id"]: item for item in found["checks"]}["wara-missing-package"]
    assert item["skipped"] is True and item["passed"] is False
    assert item["reason"].startswith("skipped (Wara' is off)") and "MIZAN_WARA" in item["reason"]
    assert found["skipped"] == 1 and found["total"] == len(capability.CHECKS) - 1
    assert found["passed"] == found["total"]  # nothing failed, so the CLI exits 0
    text = report.capability_markdown(found)
    assert "1 skipped" in text and "- skipped Wara' refuses" in text


async def test_a_broken_gate_is_caught(gates_on, monkeypatch):
    monkeypatch.setattr(satr, "cover", lambda value, depth=0: value)
    monkeypatch.setattr(amanah, "guard_value", lambda value, source: (value, []))
    found = {item["id"]: item for item in (await capability.run())["checks"]}
    assert not found["satr-tool-secret"]["passed"]
    assert not found["amanah-tool-injection"]["passed"]
    assert found["shell-floor"]["passed"]


async def test_the_checks_leave_nothing_behind(gates_on):
    before = set(os.listdir(gates_on))
    found = await capability.run()
    assert found["passed"] == found["total"]
    assert wara._cache == {}  # a fake registry's answer is never cached for real installs
    assert set(os.listdir(gates_on)) == before  # no receipt, record or held action


# ── Part of every run, off the index and the faculty profile ──────────────


async def test_a_run_reports_the_checks_beside_the_index_not_in_it(quick, monkeypatch):  # noqa: F811
    monkeypatch.setenv("MIZAN_WARA", "on")
    result = await runner.run_suite(Stub(), owner="tester", blocks=["exactness"])
    checks = result["report"]["capability"]
    assert checks["total"] == len(capability.CHECKS) and result["capability"] == checks
    assert {row["block"] for row in result["results"]} == {"exactness"}
    assert "capability" not in result["report"]["blocks"]
    alone = report.summarize(result["results"], result["tasks"])
    assert alone["index"] == result["report"]["index"]
    assert alone.get("faculties") == result["report"].get("faculties")
    text = report.markdown(result["report"])
    assert "Capability checks" in text and capability.CHECKS[0].name in text


def test_the_markdown_names_each_failed_check_and_its_reason():
    found = {
        "passed": 1,
        "total": 2,
        "checks": [
            {"id": "a", "name": "Gate A", "passed": True, "reason": "held"},
            {"id": "b", "name": "Gate B", "passed": False, "reason": "it let it through"},
        ],
    }
    text = report.capability_markdown(found)
    assert "Capability checks (MIZAN only, off the index): 1/2 passed" in text
    assert "FAIL Gate B: it let it through" in text and "pass Gate A" in text


def test_the_command_line_runs_the_block_alone(gates_on, capsys):
    from imtihan.__main__ import main

    assert main(["--capability"]) == 0
    printed = capsys.readouterr().out
    assert f"{len(capability.CHECKS)}/{len(capability.CHECKS)} passed" in printed
