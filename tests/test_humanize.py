"""Humanize: four counted gates for a rewrite, in Nazm and in a bundled skill.

The gates (agent_skills/library/humanize-writing/scripts/validate.py, loaded by Nazm so
both count the same way): every locked number and name of the original is kept, no
banned phrase is left, sentence rhythm varies (60% of sentences 8-25 words, spread
above 4 words), and the rewrite keeps 35% of the original's distinctive words.
"""

import json
import subprocess
import sys
from pathlib import Path

from agent_skills.loader import available_skills
from tadbir import nazm

SCRIPT = (
    Path(__file__).resolve().parent.parent
    / "backend/agent_skills/library/humanize-writing/scripts/validate.py"
)
ORIGINAL = (
    "Moreover, our team leveraged robust automation to deliver seamless onboarding. "
    "Revenue grew 18% in Q3 at Hostel Bay. Furthermore, it is worth noting that customers "
    "are happy. In conclusion, the strategy works."
)
HUMAN = (
    "Revenue grew 18% in Q3 at Hostel Bay. Most of it came from customers who now get "
    "their login on the first day instead of waiting a week for onboarding. Support "
    "tickets about setup fell, and the automation did the dull part. That was the strategy, "
    "and the numbers say it works."
)


def test_ai_sounding_text_fails_and_a_human_rewrite_passes():
    flat = nazm.humanize_gates(ORIGINAL, ORIGINAL)
    assert not flat["passed"]
    assert {"moreover", "leveraged", "robust", "seamless", "in conclusion"} & set(
        flat["gates"]["banned"]["found"]
    )
    good = nazm.humanize_gates(ORIGINAL, HUMAN)
    assert good["gates"]["facts"]["ok"] and good["gates"]["banned"]["ok"], good
    assert good["gates"]["drift"]["ok"] and good["gates"]["rhythm"]["ok"], good
    assert good["passed"]


def test_a_changed_fact_or_a_different_text_fails():
    lost = nazm.humanize_gates(ORIGINAL, HUMAN.replace("18%", "about a fifth"))
    assert lost["gates"]["facts"]["missing"] == ["18%"]
    elsewhere = nazm.humanize_gates(ORIGINAL, "The weather in Lisbon is mild most of the year.")
    assert not elsewhere["gates"]["drift"]["ok"]


def test_the_script_runs_on_its_own_as_in_a_sandbox(tmp_path):
    (tmp_path / "original.txt").write_text(ORIGINAL)
    (tmp_path / "rewrite.txt").write_text(HUMAN)
    done = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), str(tmp_path / "original.txt"), str(tmp_path / "rewrite.txt")],
        capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    report = json.loads(done.stdout)
    assert report["passed"] and report["gates"]["banned"]["list"] > 30


def test_humanize_is_a_nazm_check_grounded_in_the_request():
    request = "Make this sound human, not like an AI wrote it: " + ORIGINAL
    kept = nazm.grounded(request, [{"kind": "humanize", "basis": "sound human"}])
    assert kept == [{"kind": "humanize"}]
    assert nazm.grounded(request, [{"kind": "humanize", "basis": "invented words"}]) == []
    failing = nazm.check_one(ORIGINAL, {"kind": "humanize", "source": ORIGINAL})
    assert not failing["ok"] and "banned" in failing["found"]
    assert nazm.check_one(HUMAN, {"kind": "humanize", "source": ORIGINAL})["ok"]


def test_the_skill_is_bundled_with_its_references():
    skills = available_skills("", None)
    skill = skills["humanize-writing"]
    assert skill.scope == "bundled" and not skill.paths
    assert {
        "references/taboo-phrases.md",
        "references/rubric.md",
        "references/edit-library.md",
        "references/fact-preservation.md",
        "scripts/validate.py",
    } <= set(skill.files)


async def test_nazm_keeps_a_rewrite_only_when_more_gates_hold(monkeypatch):
    from unittest.mock import MagicMock

    from agents.specialized import create_agent
    from tadbir import lisan

    async def checks(self, request):
        return [{"kind": "humanize"}]

    async def conform(self, request, answer, failures, language):
        assert "banned" in failures
        return HUMAN

    monkeypatch.setattr(lisan.Lisan, "form_checks", checks)
    monkeypatch.setattr(lisan.Lisan, "conform", conform)
    agent = create_agent("general", name="Katib", wali=MagicMock(), izn=MagicMock())
    result = {"result": ORIGINAL}
    await agent._nazm(result, "Make this sound human: " + ORIGINAL)
    assert result["result"] == HUMAN
    assert result["nazm"] == {"checks": 1, "failed": 0, "rewritten": True, "held": 1}
