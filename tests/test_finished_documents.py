"""Finished files, step 3: a person's Writing document exported as .docx and .pdf
(docs/writing.md, docs/files.md). Arabic and Urdu read right to left in both, tested with
a real ayah as MIZAN's Quran source gives it; the PDF is laid out in a process of its
own, bounded in time, memory and pages; the .docx is made in one too."""

from __future__ import annotations

import asyncio
import io
import unicodedata
import zipfile

import pytest

from tests.finished_files import IKHLAS_1, signed_in_api

URDU = "یہ ایک جملہ ہے جس میں ٹ اور ڑ اور ے ہیں۔"
DOC = f"""# Plan

An English paragraph with **bold**, *italic* and `code`, and a [link](https://example.org/a).

{IKHLAS_1}

{URDU}

- first point
- second point
  - nested point

3. three
4. four

> A quoted line.

| Region | Total |
|---|---:|
| East | 21 |

```
print("hi")
```

![a chart of sales](https://example.org/chart.png)

[x](javascript:alert(1)) <script>alert(2)</script>
"""
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "artifacts.db"))
    return tmp_path


def word(markdown: str, title: str = "Plan"):
    from docx import Document

    from writing import word as writer

    return Document(io.BytesIO(writer.docx(title, markdown)))


def printed(markdown: str, title: str = "Plan", form: str = "pdf") -> bytes:
    from writing import printer

    return asyncio.run(printer.made(form, title, markdown))


def nfkc(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def rtl_marks(paragraph) -> tuple[bool, list[bool]]:
    """(the paragraph is right to left, each run is a right-to-left run)."""
    from docx.oxml.ns import qn

    p_pr = paragraph._p.pPr
    runs = [r._r.rPr is not None and r._r.rPr.find(qn("w:rtl")) is not None for r in paragraph.runs]
    return p_pr is not None and p_pr.find(qn("w:bidi")) is not None, runs


# ── .docx ─────────────────────────────────────────────────────────────────


def test_docx_keeps_headings_paragraphs_lists_quotes_tables_and_code():
    doc = word(DOC)
    paragraphs = [(p.style.name, p.text) for p in doc.paragraphs]
    assert ("Heading 1", "Plan") in paragraphs
    assert (
        "Normal",
        "An English paragraph with bold, italic and code, and a link (https://example.org/a).",
    ) in paragraphs
    assert [p for p in paragraphs if p[0].startswith("List Bullet")] == [
        ("List Bullet", "first point"),
        ("List Bullet", "second point"),
        ("List Bullet 2", "nested point"),
    ]
    # Numbers are written as the document gives them, so a second list never
    # continues the first one's count.
    assert ("List", "3. three") in paragraphs and ("List", "4. four") in paragraphs
    assert ("Quote", "A quoted line.") in paragraphs
    [code] = [p for p in doc.paragraphs if p.text == 'print("hi")']
    assert {run.font.name for run in code.runs} == {"Courier New"}
    [table] = doc.tables
    assert [[cell.text for cell in row.cells] for row in table.rows] == [
        ["Region", "Total"],
        ["East", "21"],
    ]
    assert all(run.bold for run in table.rows[0].cells[0].paragraphs[0].runs)
    assert table.rows[1].cells[1].paragraphs[0].alignment == 2  # right, as :---: asked
    [english] = [p for p in doc.paragraphs if p.text.startswith("An English")]
    styled = {run.text: (run.bold, run.italic, run.font.name) for run in english.runs}
    assert styled["bold"][0] and styled["italic"][1] and styled["code"][2] == "Courier New"
    # An image is never fetched or embedded: its words stand in its place.
    [image] = [p for p in doc.paragraphs if "a chart of sales" in p.text]
    assert image.text == "Image: a chart of sales" and all(run.italic for run in image.runs)
    # Raw HTML and a script link are words, as the HTML export shows them.
    assert any("<script>alert(2)</script>" in p.text for p in doc.paragraphs)
    assert doc.core_properties.title == "Plan"
    assert doc.core_properties.author == ""


def test_docx_reads_the_ayah_and_urdu_right_to_left_and_keeps_the_ayah_verbatim():
    doc = word(f"# خطة العمل\n\n{DOC}")
    [ayah] = [p for p in doc.paragraphs if p.text == IKHLAS_1]  # the source's code points
    assert rtl_marks(ayah) == (True, [True] * len(ayah.runs))
    [urdu] = [p for p in doc.paragraphs if p.text == URDU]
    assert rtl_marks(urdu)[0] and all(rtl_marks(urdu)[1])
    [heading] = [p for p in doc.paragraphs if p.text == "خطة العمل"]
    assert heading.style.name == "Heading 1" and rtl_marks(heading)[0]
    [english] = [p for p in doc.paragraphs if p.text.startswith("An English")]
    assert rtl_marks(english) == (False, [False] * len(english.runs))
    # Bold Arabic is bold in Word too: the complex-script bold goes with it.
    bold = word("**ٱللَّهُ أَحَدٌ**").paragraphs[0].runs[0]
    from docx.oxml.ns import qn

    assert bold._r.rPr.find(qn("w:bCs")) is not None


def test_docx_carries_no_macro_embedded_image_or_outside_link():
    from writing import word as writer

    data = writer.docx("Plan", DOC)
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        names = package.namelist()
        rels = "".join(package.read(name).decode() for name in names if name.endswith(".rels"))
    assert not [name for name in names if "vba" in name.lower() or "/media/" in name]
    assert 'TargetMode="External"' not in rels
    assert "javascript" not in rels


def test_an_empty_document_is_still_a_document():
    assert word("").paragraphs is not None
    assert printed("").startswith(b"%PDF-")


# ── .pdf ──────────────────────────────────────────────────────────────────


def _lines(page) -> list[tuple[tuple[float, float, float, float], str, set[str]]]:
    found = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = "".join(span["text"] for span in line["spans"])
            fonts = {span["font"] for span in line["spans"]}
            found.append((tuple(line["bbox"]), text, fonts))
    return found


def test_pdf_draws_the_ayah_and_urdu_right_to_left_in_an_arabic_font():
    import pymupdf

    document = pymupdf.open(stream=printed(DOC), filetype="pdf")
    assert document.metadata["title"] == "Plan"
    page = document[0]
    width = page.rect.width
    lines = _lines(page)
    [(box, text, _fonts)] = [line for line in lines if nfkc(line[1]).startswith("قُلْ هُوَ")]
    # In reading order (right to left: the first word first) and drawn against the
    # right margin.
    assert nfkc(text).endswith("أَحَدٌ")
    assert box[2] > width * 0.8 and box[0] > width / 2
    chars = [
        char
        for block in page.get_text("rawdict")["blocks"]
        for line in block.get("lines", [])
        if tuple(line["bbox"]) == box
        for span in line["spans"]
        for char in span["chars"]
    ]
    first = next(c for c in chars if nfkc(c["c"]) == "ق")
    last = next(c for c in chars if nfkc(c["c"]) == "د")
    assert first["bbox"][0] > last["bbox"][0]
    arabic = [line for line in lines if any("NotoNaskhArabic" in f for f in line[2])]
    assert len(arabic) >= 2  # the ayah and the Urdu line
    assert all(line[0][2] > width * 0.8 for line in arabic)
    [english] = [line for line in lines if line[1].startswith("An English")]
    assert english[0][0] < width * 0.2


def test_pdf_shows_link_addresses_and_image_words_and_holds_no_action():
    import pymupdf

    document = pymupdf.open(stream=printed(DOC), filetype="pdf")
    text = "".join(page.get_text() for page in document)
    assert "https://example.org/a" in text
    assert "Image: a chart of sales" in text
    assert "<script>alert(2)</script>" in text  # shown as words
    assert document.embfile_count() == 0
    for xref in range(1, document.xref_length()):
        found = document.xref_object(xref)
        for key in ("/JavaScript", "/JS", "/Launch", "/OpenAction", "/AA", "/EmbeddedFile"):
            assert key not in found, (xref, key)


def test_a_document_longer_than_the_page_limit_is_refused_clearly(monkeypatch):
    from writing import printer

    monkeypatch.setattr(printer, "MAX_PAGES", 2)
    with pytest.raises(printer.TooLong) as refused:
        printed("\n\n".join(["A paragraph of plain words."] * 400))
    assert "2 pages" in str(refused.value)
    monkeypatch.setattr(printer, "MAX_BYTES", 2_000)
    with pytest.raises(printer.TooLong) as refused:
        printed("\n\n".join(["A paragraph of plain words."] * 400), form="docx")
    assert "larger than 2,000 bytes" in str(refused.value)


@pytest.mark.parametrize("form", ["pdf", "docx"])
def test_both_forms_are_made_in_a_bounded_process_of_their_own(monkeypatch, form):
    from writing import printer

    made = printed(DOC, form=form)
    assert made.startswith(b"%PDF-" if form == "pdf" else b"PK\x03\x04")
    # Past its memory bound the process fails, and the server says so: no crash, no
    # partial file. (Too small to load the libraries: the bound is the process's own.)
    monkeypatch.setattr(printer, "MEMORY_BYTES", 64 * 1024 * 1024)
    with pytest.raises(printer.Unavailable):
        printed("Some words.", form=form)


# ── the export route ──────────────────────────────────────────────────────


def test_the_export_route_gives_docx_and_pdf_to_the_owner_only(data_dir, monkeypatch):
    from docx import Document

    from writing import printer

    api = signed_in_api(data_dir, monkeypatch)
    alice, bob = api.headers["alice"], api.headers["bob"]
    made = api.client.post(
        "/api/writing", json={"title": "Plan: خطة", "markdown": DOC}, headers=alice
    )
    assert made.status_code == 200, made.text
    url = f"/api/writing/{made.json()['id']}/export"

    as_docx = api.client.get(f"{url}?format=docx", headers=alice)
    assert as_docx.status_code == 200, as_docx.text
    assert as_docx.headers["content-type"] == DOCX_TYPE
    assert as_docx.headers["content-disposition"].startswith('attachment; filename="Plan')
    assert ".docx" in as_docx.headers["content-disposition"]
    assert as_docx.headers["x-content-type-options"] == "nosniff"
    assert IKHLAS_1 in [p.text for p in Document(io.BytesIO(as_docx.content)).paragraphs]

    as_pdf = api.client.get(f"{url}?format=pdf", headers=alice)
    assert as_pdf.status_code == 200, as_pdf.text
    assert as_pdf.headers["content-type"] == "application/pdf"
    assert as_pdf.content.startswith(b"%PDF-")
    assert ".pdf" in as_pdf.headers["content-disposition"]

    for kind in ("docx", "pdf"):
        assert api.client.get(f"{url}?format={kind}", headers=bob).status_code == 404
    assert api.client.get(f"{url}?format=exe", headers=alice).status_code == 422

    monkeypatch.setattr(printer, "MAX_PAGES", 1)
    long = api.client.post(
        "/api/writing",
        json={"title": "Long", "markdown": "\n\n".join(["Plain words here."] * 300)},
        headers=alice,
    ).json()
    refused = api.client.get(f"/api/writing/{long['id']}/export?format=pdf", headers=alice)
    assert refused.status_code == 413
    assert refused.json()["detail"]["code"] == "document_too_long"

    monkeypatch.setattr(printer, "MEMORY_BYTES", 64 * 1024 * 1024)
    down = api.client.get(f"{url}?format=pdf", headers=alice)
    assert down.status_code == 503 and down.json()["detail"]["code"] == "print_unavailable"


def test_characters_xml_cannot_hold_are_dropped_not_an_error():
    doc = word("a\x00b\x0bc\x1fd and \ufffe e")
    # CommonMark itself reads NUL as U+FFFD; the rest are dropped.
    assert doc.paragraphs[0].text == "a\ufffdbcd and  e"
