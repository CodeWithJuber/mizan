"""Shared phone test helpers: a fake Twilio and a configured data directory.

No Twilio account exists here: credentials are built at run time and every
request goes to ``httpx.MockTransport``."""

from __future__ import annotations

import re
import secrets
import sqlite3
from urllib.parse import parse_qs

import httpx
import pytest

from phone import service, store

PK_MOBILE = "+923001234567"


class FakeTwilio:
    def __init__(self, status: int = 201, body: dict | None = None):
        self.sent: list[dict] = []
        self.asked: list[str] = []  # calls whose status was fetched (GET Calls/{sid}.json)
        self.calls: dict[str, dict] = {}  # what a fetch of each call answers
        self.status = status
        self.body = body

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            sid = request.url.path.rsplit("/", 1)[-1].removesuffix(".json")
            self.asked.append(sid)
            found = self.calls.get(sid)
            if found is None:
                return httpx.Response(404, json={"code": 20404})
            return httpx.Response(200, json={"sid": sid, **found})
        form = {key: values[0] for key, values in parse_qs(request.content.decode()).items()}
        self.sent.append({"path": request.url.path, **form})
        if self.body is not None:
            return httpx.Response(self.status, json=self.body)
        kind = "CA" if request.url.path.endswith("/Calls.json") else "SM"
        return httpx.Response(201, json={"sid": kind + secrets.token_hex(16), "status": "queued"})

    def code(self) -> str:
        match = re.match(r"(\d{6}) is your MIZAN code", self.sent[-1]["Body"])
        assert match is not None
        return match.group(1)


@pytest.fixture
def phone_env(tmp_path, monkeypatch):
    from api import iqtisad
    from connectors import secrets as sealed
    from gateway import store as bab_store
    from security import sakk

    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("MIZAN_CONNECTORS_KEY", raising=False)
    monkeypatch.setenv("MIZAN_PHONE", "on")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC" + secrets.token_hex(16))
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", secrets.token_hex(16))
    monkeypatch.setenv("MIZAN_PHONE_NUMBER", "+14155550100")
    monkeypatch.setenv("MIZAN_PHONE_SMS_USD", "0.01")
    monkeypatch.setenv("MIZAN_PHONE_CALL_MINUTE_USD", "0.02")
    monkeypatch.setenv("MIZAN_PUBLIC_URL", "https://mizan.example.org")
    monkeypatch.delenv("MIZAN_PHONE_MESSAGING_SERVICE_SID", raising=False)
    monkeypatch.delenv("MIZAN_BUDGET_DAILY_USD", raising=False)
    monkeypatch.delenv("MIZAN_BUDGET_MONTHLY_USD", raising=False)
    sealed.reset_cache()
    store.reset()
    iqtisad._LEDGERS.clear()
    bab_store._STORES.clear()
    sakk._STORES.clear()
    fake = FakeTwilio()
    monkeypatch.setattr(service, "TRANSPORT", httpx.MockTransport(fake))
    yield fake
    sealed.reset_cache()
    store.reset()
    iqtisad._LEDGERS.clear()
    bab_store._STORES.clear()
    sakk._STORES.clear()


def spend(owner: str) -> list[float]:
    from api import iqtisad

    ledger = iqtisad.ledger()
    assert ledger is not None
    with sqlite3.connect(ledger.path) as conn:
        return [
            row[0]
            for row in conn.execute(
                "SELECT cost_usd FROM spend WHERE owner_id = ? ORDER BY created", (owner,)
            )
        ]
