"""Curated connector presets: each official, on its vendor's own host, dated.

The hosts below are the ones each vendor documents for its own remote MCP server
(``docs_url``); a preset that moves to another host must be checked again and the
table changed with it.
"""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import urlparse

from connectors.presets import presets

VENDOR_HOSTS = {
    "github": "api.githubcopilot.com",
    "notion": "mcp.notion.com",
    "linear": "mcp.linear.app",
    "atlassian": "mcp.atlassian.com",
    "sentry": "mcp.sentry.dev",
    "stripe": "mcp.stripe.com",
    "huggingface": "huggingface.co",
    "cloudflare-docs": "docs.mcp.cloudflare.com",
    "vercel": "mcp.vercel.com",
    "gmail": "gmailmcp.googleapis.com",
    "google-calendar": "calendarmcp.googleapis.com",
    "google-drive": "drivemcp.googleapis.com",
    "slack": "mcp.slack.com",
    "asana": "mcp.asana.com",
    "zapier": "mcp.zapier.com",
    "canva": "api.canva.com",
    "hubspot": "mcp.hubspot.com",
    "box": "mcp.box.com",
    "dropbox": "mcp.dropbox.com",
}
# RFC 6749 scope-token, as api/connectors.py accepts it
SCOPE = re.compile(r"^[\x21\x23-\x5B\x5D-\x7E]{1,200}$")


def _by_id() -> dict[str, dict]:
    return {preset["id"]: preset for preset in presets()}


def test_every_remote_preset_is_on_its_vendors_own_host():
    found = _by_id()
    remote = {key: preset for key, preset in found.items() if preset["transport"] != "stdio"}
    assert set(remote) == set(VENDOR_HOSTS)
    for key, preset in remote.items():
        parsed = urlparse(preset["url"])
        assert parsed.scheme == "https", key
        assert parsed.hostname == VENDOR_HOSTS[key], key
        assert preset["official"] is True, key


def test_the_apps_people_ask_for_are_there():
    found = _by_id()
    for key in (
        "gmail",
        "google-calendar",
        "google-drive",
        "slack",
        "asana",
        "zapier",
        "canva",
        "hubspot",
        "box",
        "dropbox",
        "notion",
        "linear",
        "atlassian",
        "stripe",
    ):
        assert key in found, key


def test_each_preset_says_when_it_was_checked():
    for preset in presets():
        checked = date.fromisoformat(preset["checked"])
        assert date(2026, 11, 1) <= checked <= date(2026, 12, 31), preset["id"]


def test_oauth_presets_say_how_mizan_is_registered():
    for preset in presets():
        if preset["auth"] != "oauth":
            assert "registration" not in preset, preset["id"]
            continue
        assert preset["registration"] in {"dcr", "cimd", "client"}, preset["id"]
        if preset["registration"] == "client":
            # the person registers MIZAN with the vendor first: say where, in plain words
            assert len(preset["client_setup"]) > 40, preset["id"]
        for scope in preset.get("scopes", []):
            assert SCOPE.match(scope), (preset["id"], scope)


def test_vendors_without_dynamic_registration_ask_for_a_client():
    found = _by_id()
    for key in (
        "gmail",
        "google-calendar",
        "google-drive",
        "slack",
        "asana",
        "canva",
        "hubspot",
        "box",
    ):
        assert found[key]["registration"] == "client", key
    for key in ("notion", "linear", "atlassian", "sentry", "stripe", "zapier"):
        assert found[key]["registration"] == "dcr", key
    assert found["vercel"]["registration"] == "cimd"
    assert "gmail.readonly" in " ".join(found["gmail"]["scopes"])


def test_presets_are_copies():
    first = presets()
    gmail = next(preset for preset in first if preset["id"] == "gmail")
    gmail["scopes"].append("everything")
    gmail["url"] = "https://example.com"
    again = _by_id()["gmail"]
    assert "everything" not in again["scopes"]
    assert again["url"].startswith("https://gmailmcp.googleapis.com/")
