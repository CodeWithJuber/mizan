"""Documents: a file read into invoice fields that MIZAN checks against the document's
own text and by arithmetic, kept once per person, processed safely on the queue."""

import io
import json
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from documents import invoice, process, store

TEXT = """ACME Trading LLC
Invoice No: INV-1042
Date: 12/11/2026
Description          Qty   Unit price   Amount
Printer paper A4      10      25.00      250.00
Toner cartridge        2     310.50      621.00
Subtotal: 871.00
VAT 5%: 43.55
Total: AED 914.55
"""


def field(value, quote):
    return {"value": value, "quote": quote}


def fields(**changes):
    base = {
        "vendor": field("ACME Trading LLC", "ACME Trading LLC"),
        "invoice_number": field("INV-1042", "Invoice No: INV-1042"),
        "date": field("2026-11-12", "Date: 12/11/2026"),
        "currency": field("AED", "Total: AED 914.55"),
        "subtotal": field(871.0, "Subtotal: 871.00"),
        "tax": field(43.55, "VAT 5%: 43.55"),
        "total": field(914.55, "Total: AED 914.55"),
        "lines": [
            {
                "description": field("Printer paper A4", "Printer paper A4"),
                "quantity": field(10, "Printer paper A4      10"),
                "unit_price": field(25.0, "25.00      250.00"),
                "amount": field(250.0, "25.00      250.00"),
            },
            {
                "description": field("Toner cartridge", "Toner cartridge"),
                "quantity": field(2, "Toner cartridge        2"),
                "unit_price": field(310.5, "310.50      621.00"),
                "amount": field(621.0, "310.50      621.00"),
            },
        ],
    }
    base.update(changes)
    return base


def failed(checks):
    return [c["check"] for c in checks if not c["ok"]]


# ── the checks ─────────────────────────────────────────────────────────────


def test_a_correct_invoice_passes_every_check():
    checks = invoice.check(fields(), TEXT, today=date(2026, 11, 30))
    assert failed(checks) == [] and len(checks) > 15


def test_a_value_the_document_does_not_say_is_caught():
    made_up = fields(total=field(9145.5, "Total: AED 9145.50"))  # the quote is not there
    assert "total is in the document" in failed(invoice.check(made_up, TEXT))
    misread = fields(total=field(941.55, "Total: AED 914.55"))  # the quote says otherwise
    out = failed(invoice.check(misread, TEXT))
    assert "total is in the document" in out and "subtotal + tax = total" in out


def test_the_arithmetic_must_add_up():
    wrong_line = fields()
    wrong_line["lines"][1]["amount"] = field(612.0, "Toner cartridge")
    out = failed(invoice.check(wrong_line, TEXT))
    assert "line 2: quantity × unit price = amount" in out
    assert "the lines add up to the subtotal" in out


def test_dates_and_currency_are_real():
    future = fields(date=field("2027-03-01", "Date: 12/11/2026"))
    out = failed(invoice.check(future, TEXT, today=date(2026, 11, 30)))
    assert "the date is a real day, not in the future" in out
    assert "date is in the document" in out
    assert "the currency is a three-letter code" in failed(
        invoice.check(fields(currency=field("aed", "Total: AED 914.55")), TEXT)
    )
    missing = fields()
    del missing["vendor"]
    assert "vendor is given" in failed(invoice.check(missing, TEXT))


@pytest.mark.parametrize(
    "written, value",
    [("1,234.50", "1234.5"), ("1.234,50", "1234.5"), ("914,55", "914.55"), ("1,000", "1000")],
)
def test_numbers_are_read_in_their_common_writings(written, value):
    from decimal import Decimal

    assert invoice.number(written) == Decimal(value)


def test_an_ambiguous_date_is_read_both_ways():
    found = invoice.dates_in("03/04/2026 and 5 Nov 2026 and Dec 1, 2026")
    assert {date(2026, 4, 3), date(2026, 3, 4), date(2026, 11, 5), date(2026, 12, 1)} <= found


# ── processing ─────────────────────────────────────────────────────────────


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    store._ready.clear()
    return tmp_path


def fake_ask(reply, transcript=TEXT):
    calls = []

    async def ask(system, text, images, task):
        calls.append(task)
        return transcript if task == "transcribe" else reply

    return ask, calls


def add(name, data, owner="alice"):
    kind, media_type = process.kind_of(name, data)
    doc, _created = store.add(owner, name, media_type, kind, data, "invoice")
    return doc


async def test_a_text_invoice_is_validated_and_a_repeat_changes_nothing(data_dir):
    doc = add("acme.txt", TEXT.encode())
    ask, calls = fake_ask(json.dumps(fields()))
    outcome = await process.process("alice", doc["id"], ask)
    assert outcome["status"] == "validated"
    saved = store.get("alice", doc["id"], text=True)
    assert saved["fields"]["total"]["value"] == 914.55 and saved["text_source"] == "document"
    assert (await process.process("alice", doc["id"], ask)) == {"status": "validated"}
    assert calls == ["extract"]  # the repeated task asked nothing again


async def test_a_wrong_reading_goes_to_review_with_the_reason(data_dir):
    doc = add("acme.txt", TEXT.encode())
    ask, _ = fake_ask(
        "Here it is:\n" + json.dumps(fields(total=field(941.55, "Total: AED 914.55")))
    )
    outcome = await process.process("alice", doc["id"], ask)
    assert outcome["status"] == "needs_review" and "subtotal + tax = total" in outcome["failed"]


async def test_an_image_is_transcribed_by_a_model_and_always_confirmed(data_dir):
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(buffer, format="PNG")
    doc = add("scan.png", buffer.getvalue())
    assert doc["kind"] == "image"
    ask, calls = fake_ask(json.dumps(fields()))
    outcome = await process.process("alice", doc["id"], ask)
    assert calls == ["transcribe", "extract"]
    assert outcome["status"] == "needs_review"
    assert outcome["failed"] == ["read from the document's own text"]


async def test_a_pdf_is_read_from_its_text_and_a_scan_says_why_not(data_dir):
    fitz = pytest.importorskip("fitz")
    pdf = fitz.open()
    page = pdf.new_page()
    y = 72
    for line in TEXT.splitlines():
        page.insert_text((72, y), line)
        y += 14
    doc = add("acme.pdf", pdf.tobytes())
    ask, _ = fake_ask(json.dumps(fields()))
    assert (await process.process("alice", doc["id"], ask))["status"] in (
        "validated",
        "needs_review",
    )
    assert "Invoice No: INV-1042" in store.get("alice", doc["id"], text=True)["text"]
    blank = fitz.open()
    blank.new_page()
    scan = add("scan.pdf", blank.tobytes())
    outcome = await process.process("alice", scan["id"], ask)
    assert outcome["status"] == "failed" and "as an image" in outcome["error"]


async def test_a_reply_that_is_no_invoice_fails_and_is_retried_by_the_queue(data_dir):
    doc = add("acme.txt", TEXT.encode())
    ask, _ = fake_ask("I cannot help with that.")
    with pytest.raises(RuntimeError):
        await process.process("alice", doc["id"], ask)
    assert store.get("alice", doc["id"])["status"] == "failed"


def test_a_file_is_kept_once_per_person_and_only_for_them(data_dir):
    first = add("acme.txt", TEXT.encode())
    again, created = store.add("alice", "copy.txt", "text/plain", "text", TEXT.encode(), "invoice")
    assert not created and again["id"] == first["id"]
    assert store.get("bob", first["id"]) is None
    with pytest.raises(process.Unreadable):
        process.kind_of("x.bin", bytes(range(256)))


def test_a_persons_corrections_are_checked_and_confirming_keeps_the_failures(data_dir):
    doc = add("acme.txt", TEXT.encode())
    store.update("alice", doc["id"], text=TEXT, text_source="document",
                 fields=fields(total=field(941.55, "Total: AED 914.55")))  # fmt: skip
    fixed = process.review("alice", doc["id"], fields(), "alice", confirm=False)
    assert fixed["status"] == "validated" and fixed["reviewed_by"] is None
    wrong = fields(tax=field(40, "VAT 5%: 43.55"))
    kept = process.review("alice", doc["id"], wrong, "alice", confirm=True)
    assert kept["status"] == "validated" and kept["reviewed_by"] == "alice"
    assert "subtotal + tax = total" in failed(kept["checks"])
    with pytest.raises(ValueError):
        process.review("alice", doc["id"], {"lines": "not a list"}, "alice", confirm=False)


# ── the routes and the queue ──────────────────────────────────────────────


@pytest.fixture
def api(data_dir, monkeypatch):
    from fastapi.testclient import TestClient

    import api.main as main
    from security.auth import MizanAuth
    from task_queue.task_queue import MizanTaskQueue

    auth = MizanAuth("documents-test-signing-key-" * 3, data_dir=str(data_dir / "users"))
    alice = auth.create_user("alice", "test-password", roles=["user"])
    bob = auth.create_user("bob", "test-password", roles=["user"])
    monkeypatch.setattr(main, "auth", auth)
    queue = MizanTaskQueue(str(data_dir / "queue.db"))
    import asyncio

    asyncio.run(queue.initialize())
    monkeypatch.setattr(main, "task_queue", queue)
    headers = {
        u.username: {"Authorization": "Bearer " + auth.create_token(u)} for u in (alice, bob)
    }
    return main, TestClient(main.app), headers, alice, queue


def test_an_upload_is_queued_once_and_read_as_its_owner(api, monkeypatch):
    main, client, headers, alice, queue = api
    upload = {"file": ("acme.txt", TEXT.encode(), "text/plain")}
    first = client.post("/api/documents", files=upload, headers=headers["alice"]).json()
    again = client.post("/api/documents", files=upload, headers=headers["alice"]).json()
    assert first["status"] == "received" and again == {**first, "duplicate": True}
    [task] = queue._tasks.values()
    assert task.payload == {"kind": "document", "owner": alice.id, "document": first["id"]}
    assert task.retry_safe and task.max_attempts == 3

    import tadbir.lisan as lisan

    seen = []

    async def ask(self, system, text, max_tokens=1500, *, task=None, attempt=0, model=None):
        from security.auth import current_user_id

        seen.append((task, current_user_id()))
        return json.dumps(fields())

    monkeypatch.setattr(lisan.Lisan, "ask", ask)
    monkeypatch.setattr(main, "_default_agent_for", AsyncMock(return_value=SimpleNamespace()))
    monkeypatch.setattr(main, "chat_agent_for", AsyncMock(side_effect=lambda user, agent: agent))
    import asyncio

    outcome = asyncio.run(main._process_document(task.payload))
    assert outcome["status"] == "validated" and seen == [("extract", alice.id)]
    shown = client.get(f"/api/documents/{first['id']}", headers=headers["alice"]).json()
    assert (
        shown["status"] == "validated" and shown["fields"]["vendor"]["value"] == "ACME Trading LLC"
    )
    assert client.get(f"/api/documents/{first['id']}", headers=headers["bob"]).status_code == 404
    listed = client.get("/api/documents", headers=headers["alice"]).json()["documents"]
    assert [d["id"] for d in listed] == [first["id"]]
    original = client.get(f"/api/documents/{first['id']}/file", headers=headers["alice"])
    assert original.content == TEXT.encode()
    assert original.headers["content-disposition"].startswith("attachment")


def test_the_routes_refuse_what_they_cannot_read_and_let_a_person_decide(api):
    main, client, headers, _alice, _queue = api
    junk = {"file": ("x.bin", bytes(range(256)), "application/octet-stream")}
    assert client.post("/api/documents", files=junk, headers=headers["alice"]).status_code == 415
    empty = {"file": ("x.txt", b"", "text/plain")}
    assert client.post("/api/documents", files=empty, headers=headers["alice"]).status_code == 422
    doc = client.post(
        "/api/documents", files={"file": ("acme.txt", TEXT.encode(), "text/plain")},
        headers=headers["alice"],
    ).json()  # fmt: skip
    assert (
        client.post(
            f"/api/documents/{doc['id']}/confirm", json={}, headers=headers["alice"]
        ).status_code
        == 422
    )
    store.update(_alice_id(main, headers), doc["id"], text=TEXT, text_source="document",
                 fields=fields())  # fmt: skip
    confirmed = client.post(
        f"/api/documents/{doc['id']}/confirm", json={}, headers=headers["alice"]
    )
    assert confirmed.json()["status"] == "validated"
    assert (
        client.post(f"/api/documents/{doc['id']}/retry", headers=headers["alice"]).status_code
        == 409
    )
    assert client.delete(f"/api/documents/{doc['id']}", headers=headers["bob"]).status_code == 404
    assert client.delete(f"/api/documents/{doc['id']}", headers=headers["alice"]).json()["removed"]
    assert client.get(f"/api/documents/{doc['id']}", headers=headers["alice"]).status_code == 404


def _alice_id(main, headers):
    token = headers["alice"]["Authorization"].removeprefix("Bearer ")
    return main.auth.verify_token(token).user_id


# ── what an independent review found: each test fails without its fix ─────


def check_named(checks, name):
    return [c for c in checks if c["check"] == name]


async def test_a_number_too_big_or_not_finite_never_breaks_the_checks(data_dir):
    lines = fields()["lines"]
    lines[0]["quantity"] = field(1e30, "Printer paper A4      10")
    doc = add("acme.txt", TEXT.encode())
    ask, _ = fake_ask(json.dumps(fields(lines=lines)))
    assert (await process.process("alice", doc["id"], ask))["status"] == "needs_review"
    assert invoice.number(float("nan")) is None and invoice.number(float("inf")) is None
    other = add("other.txt", (TEXT + "\n").encode())
    ask, _ = fake_ask(
        '{"vendor": {"value": "ACME", "quote": "ACME"}, "total": {"value": NaN, "quote": "Total"}}'
    )
    with pytest.raises(RuntimeError):
        await process.process("alice", other["id"], ask)
    assert store.get("alice", other["id"])["status"] == "failed"


async def test_every_failure_once_reading_starts_ends_in_a_status_the_person_sees(data_dir):
    import asyncio

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(buffer, format="PNG")
    image = add("scan.png", buffer.getvalue())

    async def broken(system, text, images, task):
        raise ConnectionError("provider down")

    with pytest.raises(RuntimeError):
        await process.process("alice", image["id"], broken)
    assert store.get("alice", image["id"])["status"] == "failed"

    doc = add("acme.txt", TEXT.encode())

    async def forever(system, text, images, task):
        await asyncio.sleep(3600)

    with pytest.raises(TimeoutError):
        await asyncio.wait_for(process.process("alice", doc["id"], forever), 0.05)
    assert store.get("alice", doc["id"])["status"] == "failed"  # not "extracting" for ever


async def test_one_document_is_read_by_one_attempt_at_a_time(data_dir):
    import asyncio

    doc = add("acme.txt", TEXT.encode())
    started = asyncio.Event()
    calls = []

    async def slow(system, text, images, task):
        calls.append(task)
        started.set()
        await asyncio.sleep(0.05)
        return json.dumps(fields())

    first = asyncio.create_task(process.process("alice", doc["id"], slow))
    await started.wait()
    assert await process.process("alice", doc["id"], slow) == {"status": "busy"}
    assert (await first)["status"] == "validated" and calls == ["extract"]


def test_the_total_is_always_checked_against_something(data_dir):
    bare = {k: v for k, v in fields().items() if k in ("vendor", "date", "total")}
    assert "the total is checked against the subtotal or the lines" in failed(
        invoice.check(bare, TEXT, today=date(2026, 11, 30))
    )
    no_subtotal = {k: v for k, v in fields().items() if k != "subtotal"}
    checks = invoice.check(no_subtotal, TEXT, today=date(2026, 11, 30))
    assert check_named(checks, "the lines + tax = total") and not failed(checks)
    lines = fields()["lines"]
    del lines[1]["amount"]
    assert "the lines add up to the subtotal" in failed(
        invoice.check(fields(lines=lines), TEXT, today=date(2026, 11, 30))
    )
    off = fields(subtotal=field(871.02, "Subtotal: 871.00"))
    assert "the lines add up to the subtotal" in failed(
        invoice.check(off, TEXT, today=date(2026, 11, 30))
    )  # two lines may round by a cent between them, not two


def test_a_quote_must_show_its_value_and_not_just_contain_it(data_dir):
    today = date(2026, 11, 30)
    unlabelled = fields(total=field(914.55, "914.55"))
    assert "total is in the document" in failed(invoice.check(unlabelled, TEXT, today))
    everything = fields(total=field(914.55, TEXT.strip()[-300:]))
    assert "total is in the document" in failed(invoice.check(everything, TEXT, today))
    assert "vendor is in the document" in failed(
        invoice.check(fields(vendor=field("A", "A")), TEXT, today)
    )
    assert "currency is in the document" in failed(
        invoice.check(fields(currency=field("", "AED")), TEXT, today)
    )
    cadence = "Cadence Systems\nTotal 10.00"
    assert not invoice._ground("currency", field("CAD", "Cadence Systems"), cadence, "currency")[
        "ok"
    ]
    assert not invoice._ground("currency", field("USD", "$10.00"), "$10.00", "currency")["ok"]
    assert invoice._ground("currency", field("EUR", "€10.00"), "€10.00", "currency")["ok"]
    assert not invoice._ground("currency", field("TRY", "please try"), "please try", "currency")[
        "ok"
    ]
    assert invoice.number("١٢٣٫٥٠") == invoice.Decimal("123.50")
    assert invoice.number("1e30") is None  # not 130


def test_corrections_that_cannot_be_stored_or_shown_are_refused(data_dir):
    doc = add("acme.txt", TEXT.encode())
    store.update("alice", doc["id"], text=TEXT, text_source="document", fields=fields())
    with pytest.raises(ValueError):
        process.review(
            "alice", doc["id"], fields(total=field(float("nan"), "Total")), "alice", confirm=False
        )
    with pytest.raises(ValueError):
        process.review(
            "alice", doc["id"], fields(vendor=field("x" * 500, "x")), "alice", confirm=False
        )
    kept = process.review(
        "alice", doc["id"], {**fields(), "notes": "kept out"}, "alice", confirm=False
    )
    assert "notes" not in kept["fields"]


def test_a_file_deleted_and_uploaded_again_is_read_again(api):
    main, client, headers, _alice, queue = api
    upload = {"file": ("acme.txt", TEXT.encode(), "text/plain")}
    first = client.post("/api/documents", files=upload, headers=headers["alice"]).json()
    client.delete(f"/api/documents/{first['id']}", headers=headers["alice"])
    second = client.post("/api/documents", files=upload, headers=headers["alice"]).json()
    assert second["id"] != first["id"]
    assert sorted(t.payload["document"] for t in queue._tasks.values()) == sorted(
        [first["id"], second["id"]]
    )


def test_a_document_the_queue_could_not_take_is_never_left_waiting(api, monkeypatch):
    main, client, headers, alice, queue = api
    original = queue.submit
    monkeypatch.setattr(queue, "submit", AsyncMock(side_effect=OSError("disk full")))
    upload = {"file": ("acme.txt", TEXT.encode(), "text/plain")}
    doc = client.post("/api/documents", files=upload, headers=headers["alice"]).json()
    assert doc["status"] == "failed" and "Read it again" in doc["error"]
    monkeypatch.setattr(queue, "submit", original)
    again = client.post(f"/api/documents/{doc['id']}/retry", headers=headers["alice"]).json()
    assert again["status"] == "received" and len(queue._tasks) == 1
    # A row left "received" with no task (a crash between keeping it and queueing it)
    # is queued when the same file is uploaded again.
    other, _ = store.add(alice.id, "b.txt", "text/plain", "text", b"Total 5.00", "invoice")
    client.post(
        "/api/documents",
        files={"file": ("b.txt", b"Total 5.00", "text/plain")},
        headers=headers["alice"],
    )
    assert other["id"] in {t.payload["document"] for t in queue._tasks.values()}


def test_a_document_with_no_agent_to_read_it_fails_in_words(api, monkeypatch):
    main, client, headers, alice, _queue = api
    doc = client.post(
        "/api/documents",
        files={"file": ("acme.txt", TEXT.encode(), "text/plain")},
        headers=headers["alice"],
    ).json()
    monkeypatch.setattr(main, "_default_agent_for", AsyncMock(return_value=None))
    import asyncio

    asyncio.run(
        main._process_document({"kind": "document", "owner": alice.id, "document": doc["id"]})
    )
    shown = client.get(f"/api/documents/{doc['id']}", headers=headers["alice"]).json()
    assert shown["status"] == "failed" and shown["error"]


def test_a_correction_with_no_number_is_refused_not_a_server_error(api):
    main, client, headers, _alice, _queue = api
    doc = client.post(
        "/api/documents",
        files={"file": ("acme.txt", TEXT.encode(), "text/plain")},
        headers=headers["alice"],
    ).json()
    store.update(
        _alice_id(main, headers), doc["id"], text=TEXT, text_source="document", fields=fields()
    )
    response = client.patch(
        f"/api/documents/{doc['id']}",
        content='{"fields": {"total": {"value": NaN, "quote": "Total"}}}',
        headers={**headers["alice"], "Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert client.get(f"/api/documents/{doc['id']}", headers=headers["alice"]).status_code == 200


def test_a_queued_task_cannot_pose_as_a_document_of_someone_else(api):
    main, client, headers, alice, queue = api
    root = main.auth.create_user("root", "test-password", roles=["admin"])
    admin = {"Authorization": "Bearer " + main.auth.create_token(root)}
    response = client.post(
        "/api/queue/tasks",
        json={
            "task": "anything",
            "metadata": {
                "kind": "document",
                "owner": alice.id,
                "document": "x" * 32,
                "note": "kept",
            },
        },
        headers=admin,
    )
    assert response.status_code == 200
    [task] = queue._tasks.values()
    assert (
        "kind" not in task.payload
        and "owner" not in task.payload
        and "document" not in task.payload
    )
    assert task.payload["note"] == "kept" and task.payload["owner_id"] == root.id
