"""Finished files, step 2: a workbook spec becomes an .xlsx with formulas and native
charts (docs/files.md). Formulas come from an allow-list MIZAN parses and computes
itself; outside text that looks like a formula is written as text."""

from __future__ import annotations

import asyncio
import io
import re
import zipfile
from pathlib import Path

import pytest

from tests.finished_files import IKHLAS_1, offline_quran, scripture_sources, signed_in_api

ROOT = Path(__file__).parent.parent


@pytest.fixture(autouse=True)
def _scripture_sources(monkeypatch):
    """The scripture check's sources, read (``tests/finished_files.py``): without
    them nothing is made (``scripture.sources``)."""
    scripture_sources(monkeypatch)


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "artifacts.db"))
    return tmp_path


def book_spec(**extra) -> dict:
    return {
        "title": "Q3 sales",
        "sheets": [
            {
                "name": "Sales",
                "columns": ["Region", "2025", "2026", "Note"],
                "rows": [
                    ["East", 19.2, 21.4, '=HYPERLINK("http://evil.example","open")'],
                    ["West", 17.5, 22.1, "+1 call back"],
                    ["North", 3, 0, "-2+3"],
                    [
                        "Total",
                        {"formula": "=SUM(B2:B4)"},
                        {"formula": "SUM(C2:C4)"},
                        "@SUM(A1)",
                    ],
                    [
                        "Growth",
                        {"formula": "=ROUND((C5-B5)/B5*100, 1)"},
                        {"formula": '=IF(C5>B5,"up","down")'},
                        None,
                    ],
                ],
                "chart": {
                    "kind": "column",
                    "title": "Sales by region",
                    "categories": "Region",
                    "series": ["2025", "2026"],
                    "rows": 3,
                },
            }
        ],
        **extra,
    }


def make(owner: str, spec: dict, session_id: str = "") -> dict:
    from sinaah import service
    from sinaah import spec as specs

    return asyncio.run(
        service.make_spreadsheet(owner, specs.Workbook.model_validate(spec), session_id=session_id)
    )


def saved(owner: str, made: dict) -> bytes:
    from sinaah import store

    return store.read(owner, made["id"], "xlsx")


def reopen(data: bytes):
    from openpyxl import load_workbook

    return load_workbook(io.BytesIO(data))


# ── the formula allow-list ───────────────────────────────────────────────


@pytest.mark.parametrize(
    "written",
    [
        "=SUM(B2:B4)",
        "SUM(B2:B4)",
        "=AVERAGE(B2:B4)+MIN(B2,C2)-MAX($B$2:C4)/COUNT(B2:C4)",
        "=ROUND(-B2^2, 2)",
        '=IF(B2>0,"a","b")',
        "=IF(B2<>C2, B2*2, 0)",
        "=(B2+C2)*-1",
        "=TRUE",
    ],
)
def test_an_allowed_formula_is_parsed(written):
    from sinaah import formulas

    assert formulas.parse(written) is not None


@pytest.mark.parametrize(
    ("written", "why"),
    [
        ('=HYPERLINK("http://evil.example")', "HYPERLINK"),
        ('=WEBSERVICE("http://evil.example")', "WEBSERVICE"),
        ('=INDIRECT("A1")', "INDIRECT"),
        ("=cmd|' /C calc'!A0", "|"),
        ("='[book.xlsx]Sheet1'!A1", "'"),
        ("=[1]Sheet1!A1", "["),
        ("=Sheet2!A1", "!"),
        ("=A1:B2", "range"),
        ("=1+", "end"),
        ("=SUM(", "end"),
        ("=ROUND(B2)", "ROUND"),
        ("=" + "(" * 40 + "1" + ")" * 40, "deep"),
        ("=XFE1", "XFE1"),
        ("=A1048577", "A1048577"),
        ('="unclosed', "quote"),
        ("=1&2", "&"),
        ("={1,2}", "{"),
        ("=SUM(B2:B4" + ",B2" * 40 + ")", "arguments"),
    ],
)
def test_a_formula_outside_the_allow_list_is_refused_with_its_reason(written, why):
    from sinaah import formulas

    with pytest.raises(formulas.FormulaError) as refused:
        formulas.parse(written)
    assert why.lower() in refused.value.message.lower()


def test_a_spec_with_a_refused_formula_is_invalid():
    from pydantic import ValidationError

    from sinaah import spec as specs

    bad = book_spec()
    bad["sheets"][0]["rows"][3][1] = {"formula": '=WEBSERVICE("http://x")'}
    with pytest.raises(ValidationError) as refused:
        specs.Workbook.model_validate(bad)
    assert "WEBSERVICE" in str(refused.value)


def test_a_workbook_spec_is_bounded():
    from pydantic import ValidationError

    from sinaah import spec as specs

    def refused(change) -> None:
        bad = book_spec()
        change(bad)
        with pytest.raises(ValidationError):
            specs.Workbook.model_validate(bad)

    refused(lambda s: s["sheets"][0]["rows"].append(["a", 1, 2, "x", "one too many"]))
    refused(lambda s: s["sheets"][0].update(name="a/b"))
    refused(lambda s: s["sheets"][0].update(name="x" * 32))
    refused(lambda s: s["sheets"].append(dict(s["sheets"][0])))  # the same name twice
    refused(lambda s: s["sheets"][0]["chart"].update(series=["Missing"]))
    refused(lambda s: s["sheets"][0]["rows"][0].__setitem__(1, float("inf")))
    refused(lambda s: s["sheets"][0].update(rows=[["x"]] * 2001))
    refused(lambda s: s.update(macro="Sub x()"))
    refused(lambda s: s["sheets"][0]["rows"][0].__setitem__(0, "bell\x07"))

    wide = {"columns": [f"c{n}" for n in range(26)], "rows": [[1] * 26] * 2000}
    refused(lambda s: s.update(sheets=[{"name": "One", **wide}, {"name": "Two", **wide}]))


# ── computed by MIZAN ─────────────────────────────────────────────────────


def test_mizan_computes_every_formula_as_a_spreadsheet_would():
    from sinaah import formulas
    from sinaah import spec as specs

    book = specs.Workbook.model_validate(book_spec())
    computed = formulas.compute(book.sheets[0])
    assert computed["B5"] == 39.7  # 19.2 + 17.5 + 3, to 15 significant digits
    assert computed["C5"] == 43.5
    assert computed["B6"] == 9.6  # ROUND((43.5-39.7)/39.7*100, 1)
    assert computed["C6"] == "up"


@pytest.mark.parametrize(
    ("written", "value"),
    [
        ("=ROUND(2.5, 0)", 3.0),  # half away from zero, as a spreadsheet rounds
        ("=ROUND(-2.5, 0)", -3.0),
        ("=0.1+0.2", 0.3),
        ("=1/0", "#DIV/0!"),
        ("=AVERAGE(C2:C3)", "#DIV/0!"),  # text and empty cells are left out
        ('=B2+"x"', "#VALUE!"),
        ("=-2^2", 4.0),
        ("=2^3^2", 64.0),
        ("=COUNT(A2:C2)", 2.0),
        ("=SUM(A2:C2)", 7.0),  # text in a range is left out
        ("=IF(0,1)", False),
    ],
)
def test_a_formula_computes_as_written(written, value):
    from sinaah import formulas
    from sinaah import spec as specs

    sheet = specs.Sheet.model_validate(
        {"name": "S", "columns": ["a", "b", "c", "d"], "rows": [[3, 4, "t", {"formula": written}]]}
    )
    assert formulas.compute(sheet)["D2"] == value


def test_a_circular_reference_is_refused():
    from sinaah import formulas
    from sinaah import spec as specs
    from sinaah.spec import SpecError

    sheet = specs.Sheet.model_validate(
        {
            "name": "S",
            "columns": ["a", "b"],
            "rows": [[{"formula": "=B2+1"}, {"formula": "=A2*2"}]],
        }
    )
    with pytest.raises(SpecError) as refused:
        formulas.compute(sheet)
    assert refused.value.code == "formula_cycle" and "A2" in refused.value.message


# ── the file ──────────────────────────────────────────────────────────────


def test_a_workbook_renders_to_xlsx_with_its_formulas_and_a_native_chart(data_dir):
    made = make("alice", book_spec())
    assert made["format"] == "spreadsheet" and made["forms"] == ["xlsx"]
    assert made["filename"] == "Q3-sales.xlsx"
    assert made["computed"]["Sales"]["B5"] == 39.7
    book = reopen(saved("alice", made))
    sheet = book["Sales"]
    assert [cell.value for cell in sheet[1]] == ["Region", "2025", "2026", "Note"]
    assert sheet["B2"].value == 19.2 and sheet["C4"].value == 0
    assert sheet["B5"].value == "=SUM(B2:B4)" and sheet["C5"].value == "=SUM(C2:C4)"
    assert sheet["B6"].value == "=ROUND((C5-B5)/B5*100,1)"
    assert sheet["C6"].value == '=IF(C5>B5,"up","down")'
    charts = sheet._charts
    assert len(charts) == 1 and charts[0].tagname == "barChart"
    assert book.calculation.fullCalcOnLoad is True  # opened, it computes the formulas


def test_outside_text_that_looks_like_a_formula_is_written_as_text(data_dir):
    made = make("alice", book_spec())
    data = saved("alice", made)
    sheet = reopen(data)["Sales"]
    for where, text in (
        ("D2", '=HYPERLINK("http://evil.example","open")'),
        ("D3", "+1 call back"),
        ("D4", "-2+3"),
        ("D5", "@SUM(A1)"),
    ):
        assert sheet[where].value == text and sheet[where].data_type == "s"
        assert sheet[where].quotePrefix is True  # edited later, it stays text
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        xml = archive.read("xl/worksheets/sheet1.xml").decode()
    written = re.findall(r"<f>([^<]*)</f>", xml)
    assert len(written) == 4  # only MIZAN's own four formulas
    assert not [formula for formula in written if "HYPERLINK" in formula]


def test_the_file_holds_no_macro_external_link_or_connection(data_dir):
    made = make("alice", book_spec())
    with zipfile.ZipFile(io.BytesIO(saved("alice", made))) as archive:
        names = archive.namelist()
        types = archive.read("[Content_Types].xml").decode()
    assert not [name for name in names if "vba" in name.lower() or "external" in name.lower()]
    assert "connections" not in " ".join(names) and "macroEnabled" not in types


def test_a_right_to_left_workbook_reads_right_to_left(data_dir):
    spec = book_spec(lang="ur")
    spec["sheets"][0]["columns"][0] = "علاقہ"
    spec["sheets"][0]["chart"]["categories"] = "علاقہ"
    book = reopen(saved("alice", make("alice", spec)))
    assert book["Sales"].sheet_view.rightToLeft is True
    assert book["Sales"]["A1"].value == "علاقہ"


def test_an_ayah_the_model_wrote_into_a_cell_is_refused(data_dir, monkeypatch):
    from sinaah.spec import SpecError

    offline_quran(monkeypatch)
    spec = book_spec()
    spec["sheets"][0]["rows"][0][3] = "112:1"
    spec["sheets"][0]["rows"][1][3] = IKHLAS_1
    with pytest.raises(SpecError) as refused:
        make("alice", spec)
    assert refused.value.code == "scripture_written"


# ── the route and the tool ────────────────────────────────────────────────


@pytest.fixture
def api(data_dir, monkeypatch):
    return signed_in_api(data_dir, monkeypatch)


def test_the_route_makes_a_workbook_and_only_its_owner_downloads_it(api):
    alice, bob = api.headers["alice"], api.headers["bob"]
    out = api.client.post("/api/files/spreadsheet", json={"spec": book_spec()}, headers=alice)
    assert out.status_code == 201, out.text
    made = out.json()["file"]
    got = api.client.get(f"/api/files/{made['id']}/download", headers=alice)
    assert got.status_code == 200
    assert got.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert got.headers["content-disposition"].startswith('attachment; filename="Q3-sales.xlsx"')
    assert reopen(got.content)["Sales"]["B5"].value == "=SUM(B2:B4)"
    assert api.client.get(f"/api/files/{made['id']}/download", headers=bob).status_code == 404
    bad = book_spec()
    bad["sheets"][0]["rows"][3][1] = {"formula": "=B5"}
    out = api.client.post("/api/files/spreadsheet", json={"spec": bad}, headers=alice)
    assert out.status_code == 422 and out.json()["detail"]["code"] == "formula_cycle"


def test_the_make_spreadsheet_tool_saves_the_workbook_in_the_bound_chat(data_dir):
    from security.auth import TokenPayload, bind_principal, reset_principal
    from skills.builtin.sinaah_files import SinaahFilesSkill
    from workspace import context

    skill = SinaahFilesSkill()
    assert "make_spreadsheet" in {schema["name"] for schema in skill.get_tool_schemas()}
    binding = bind_principal(TokenPayload("alice", "alice", ["user"], 0, 0, ""))
    chat = context._chat_session.set("chat-9")
    try:
        result = asyncio.run(skill.make_spreadsheet(book_spec()))
        refused = asyncio.run(skill.make_spreadsheet({"title": "x", "sheets": []}))
    finally:
        context._chat_session.reset(chat)
        reset_principal(binding)
    assert result["artifact"]["kind"] == "file" and result["artifact"]["session_id"] == "chat-9"
    # The numbers the answer states are the ones MIZAN computed.
    assert result["file"]["computed"]["Sales"]["C6"] == "up"
    assert refused["code"] == "invalid_spec"


def test_making_a_workbook_is_an_edit_and_open_to_every_user():
    from security.approvals import tool_category
    from sinaah import FILE_TOOLS
    from skills.builtin.sinaah_files import allows_user_files_tool
    from skills.registry import SkillRegistry

    registry = SkillRegistry()
    registry.load_builtin_skills()
    assert "make_spreadsheet" in FILE_TOOLS
    assert tool_category("make_spreadsheet") == "edit"
    assert allows_user_files_tool("make_spreadsheet", registry)


def test_the_sandbox_image_pins_pandas_and_openpyxl_and_checks_their_versions():
    pins = dict(
        line.split("==", 1)
        for line in (ROOT / "docker" / "workspace-runtime-requirements.txt")
        .read_text()
        .splitlines()
        if "==" in line and not line.startswith("#")
    )
    assert {"pandas", "openpyxl", "et-xmlfile"} <= set(pins)
    dockerfile = (ROOT / "docker" / "Dockerfile.workspace-runtime").read_text()
    assert f"pandas.__version__ == '{pins['pandas']}'" in dockerfile
    assert f"openpyxl.__version__ == '{pins['openpyxl']}'" in dockerfile


def test_a_running_total_down_two_thousand_rows_is_computed():
    """A long chain of formulas is computed in dependency order, not by recursion."""
    from sinaah import formulas
    from sinaah import spec as specs

    rows: list[list] = [[1, {"formula": "=A2"}]]
    rows += [[1, {"formula": f"=B{row - 1}+A{row}"}] for row in range(3, 2001)]
    sheet = specs.Sheet.model_validate({"name": "S", "columns": ["a", "total"], "rows": rows})
    assert formulas.compute(sheet)["B2000"] == 1999.0


def test_a_spec_that_would_take_too_long_to_compute_is_refused():
    from sinaah import formulas
    from sinaah import spec as specs
    from sinaah.spec import SpecError

    whole = specs.Sheet.model_validate(
        {"name": "S", "columns": ["a"], "rows": [[{"formula": "=SUM(B1:XFD1048576)"}]]}
    )
    assert formulas.compute(whole)["A2"] == 0.0  # only the sheet's own cells are read
    rows = [[{"formula": "=SUM(AX1:AX2000)"}] * 49 + [1] for _ in range(2000)]
    heavy = specs.Sheet.model_validate(
        {"name": "S", "columns": [f"c{n}" for n in range(50)], "rows": rows}
    )
    with pytest.raises(SpecError) as refused:
        formulas.compute(heavy)
    assert refused.value.code == "formula_too_large"
