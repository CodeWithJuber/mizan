"""Finished files, step 5: hosted sites (docs/coding-workspaces.md#publishing-a-site).
A project's built ``dist/`` becomes an immutable, content-addressed snapshot. A draft is
never served publicly: its owner sees it at ``/sites/preview/<id>/`` with a cookie a
signed-in session was given. Publishing (only a signed-in person's click) takes exactly
the draft they saw by its digest, checks each file once, and mints a new capability
served at ``/sites/<capability>/`` under a sandbox CSP that never allows the same
origin, with Wali's per-address limit. Each publish and unpublish is a Sakk receipt;
another person can neither see nor revoke it; a revoked site, an expired draft and a
deleted project's site are 404."""

from __future__ import annotations

import pytest

from tests.finished_files import scripture_sources, signed_in_api

PAGE = b"<!doctype html><title>Hello</title><script type=module src=./assets/app.js></script>"
SCRIPT = b"document.title = 'Hello from the site';"


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("MIZAN_WORKSPACE_ROOT", raising=False)
    monkeypatch.delenv("MIZAN_SITE_MAX_MB", raising=False)
    # Publishing checks every page's scripture and fails closed without the indexes, so the
    # suite gives the app a tiny stub of them (tests/finished_files.py).
    scripture_sources(monkeypatch)
    found = signed_in_api(tmp_path, monkeypatch)
    # Wali's buckets live as long as the process: each test is a fresh server, so
    # one test's requests never spend the next one's (the limit has its own test).
    from security.wali import RateLimiter

    wali = found.main.wali
    fresh = RateLimiter(wali.config.rate_limit_per_minute, wali.config.rate_limit_burst)
    monkeypatch.setattr(wali, "rate_limiter", fresh)
    return found


def project(api, owner: str = "alice", files: dict[str, bytes] | None = None) -> str:
    from workspace.store import WorkspaceStore

    store = WorkspaceStore(api.users[owner].id)
    made = store.create("Landing page")
    built = {
        "src/main.js": b"console.log('source, not published')",
        "dist/index.html": PAGE,
        "dist/assets/app.js": SCRIPT,
    }
    for path, data in (built if files is None else files).items():
        store.write_bytes(made["id"], path, data)
    return made["id"]


def draft(api, workspace_id: str, owner: str = "alice"):
    return api.client.post(f"/api/workspaces/{workspace_id}/sites", headers=api.headers[owner])


def publish(api, workspace_id: str, site: dict, owner: str = "alice", **extra):
    return api.client.post(
        f"/api/workspaces/{workspace_id}/sites/{site['id']}/publish",
        json={"digest": site["digest"], **extra},
        headers=api.headers[owner],
    )


def published(api, workspace_id: str, owner: str = "alice", **extra) -> dict:
    """A draft of the project, published by its owner's click: the site as listed."""
    site = draft(api, workspace_id, owner).json()["site"]
    done = publish(api, workspace_id, site, owner, **extra)
    assert done.status_code == 200, done.text
    return done.json()["site"]


def look(api, workspace_id: str, site: dict, owner: str = "alice", **extra):
    """Ask, signed in, to look at a draft; the response carries its preview cookie."""
    return api.client.post(
        f"/api/workspaces/{workspace_id}/sites/{site['id']}/preview",
        headers={**api.headers[owner], **extra},
    )


def cookie_of(response) -> str:
    """The preview cookie's value as the browser would keep it."""
    from sinaah import sites

    head = response.headers["set-cookie"].split(";", 1)[0]
    name, _, value = head.partition("=")
    assert name == sites.PREVIEW_COOKIE
    return value


def as_browser(token: str) -> dict:
    from sinaah import sites

    return {"Cookie": f"{sites.PREVIEW_COOKIE}={token}"}


def receipts(api, kind: str, owner: str = "alice") -> list[dict]:
    from security import sakk

    return sakk.store().receipts(api.users[owner].id, kind=kind)


def code(response) -> str:
    return response.json()["detail"]["code"]


def test_a_built_project_becomes_an_immutable_snapshot_of_its_dist_folder(api):
    from workspace.store import WorkspaceStore

    workspace_id = project(api)
    made = draft(api, workspace_id)
    assert made.status_code == 201, made.text
    site = made.json()["site"]
    assert site["status"] == "draft" and site["indexable"] is False
    assert site["paths"] == ["assets/app.js", "index.html"]  # the source is not published
    assert site["files"] == 2 and site["bytes"] == len(PAGE) + len(SCRIPT)
    assert len(site["digest"]) == 64 and site["url"] is None
    assert site["preview_url"] == f"/sites/preview/{site['id']}/"
    # A later build changes the project, never the snapshot.
    WorkspaceStore(api.users["alice"].id).write_bytes(
        workspace_id, "dist/index.html", b"<!doctype html><title>Changed</title>"
    )
    seen = as_browser(cookie_of(look(api, workspace_id, site)))
    assert api.client.get(site["preview_url"], headers=seen).content == PAGE
    live = publish(api, workspace_id, site).json()["site"]
    served = api.client.get(live["url"])
    assert served.status_code == 200 and served.content == PAGE


def test_a_site_is_served_sandboxed_without_the_same_origin_and_not_indexed(api):
    workspace_id = project(api)
    site = published(api, workspace_id)
    page = api.client.get(site["url"])  # no credential: the capability is the link
    assert page.status_code == 200
    policy = page.headers["content-security-policy"]
    assert policy == "sandbox allow-scripts allow-forms allow-popups"
    assert "allow-same-origin" not in policy
    assert page.headers["x-robots-tag"] == "noindex"
    assert page.headers["referrer-policy"] == "no-referrer"
    assert page.headers["x-content-type-options"] == "nosniff"
    assert page.headers["x-frame-options"] == "SAMEORIGIN"
    # A module script from an opaque origin is a CORS request.
    assert page.headers["access-control-allow-origin"] == "*"
    assert page.headers["content-type"] == "text/html; charset=utf-8"
    script = api.client.get(site["url"] + "assets/app.js")
    assert script.status_code == 200 and script.content == SCRIPT
    assert script.headers["content-type"].startswith("text/javascript")
    assert script.headers["content-security-policy"] == policy
    # Revalidated every time (a revoked site must be gone), cheap when unchanged.
    assert script.headers["cache-control"] == "no-cache"
    again = api.client.get(
        site["url"] + "assets/app.js", headers={"If-None-Match": script.headers["etag"]}
    )
    assert again.status_code == 304
    # A path a single-page app routes itself gets the page; a missing file does not.
    assert api.client.get(site["url"] + "about").content == PAGE
    assert api.client.get(site["url"] + "missing.png").status_code == 404
    assert api.client.head(site["url"] + "assets/app.js").status_code == 200
    bare = api.client.get(site["url"].rstrip("/"), follow_redirects=False)
    assert bare.status_code == 307 and bare.headers["location"] == site["url"]


def test_publishing_is_the_persons_own_click_on_the_draft_they_saw(api):
    workspace_id = project(api)
    site = draft(api, workspace_id).json()["site"]
    wrong = publish(api, workspace_id, {**site, "digest": "0" * 64})
    assert wrong.status_code == 409 and code(wrong) == "site_changed"
    key = api.main.auth.create_api_key(api.users["alice"].id)
    by_key = api.client.post(
        f"/api/workspaces/{workspace_id}/sites/{site['id']}/publish",
        json={"digest": site["digest"]},
        headers={"X-API-Key": key},
    )
    assert by_key.status_code == 403 and code(by_key) == "click_required"
    assert receipts(api, "site_publish") == []

    done = publish(api, workspace_id, site)
    assert done.status_code == 200, done.text
    live = done.json()["site"]
    assert live["status"] == "published" and live["preview_url"] is None
    assert live["url"].startswith("/sites/") and live["url"] != site["url"]
    assert live["expires_at"] is None
    (receipt,) = receipts(api, "site_publish")
    assert receipt["site"] == site["id"] and receipt["digest"] == site["digest"]
    assert receipt["project"] == workspace_id and receipt["indexable"] is False
    assert live["url"].split("/")[2] not in str(receipt)  # the link is the credential
    again = publish(api, workspace_id, site)
    assert again.status_code == 409 and code(again) == "site_not_draft"


def test_a_person_may_let_search_engines_index_their_site(api):
    workspace_id = project(api)
    site = published(api, workspace_id, indexable=True)
    page = api.client.get(site["url"])
    assert "x-robots-tag" not in page.headers
    assert (
        page.headers["content-security-policy"] == "sandbox allow-scripts allow-forms allow-popups"
    )


def test_a_draft_not_published_in_time_expires(api, monkeypatch):
    from sinaah import sites

    workspace_id = project(api)
    site = draft(api, workspace_id).json()["site"]
    seen = as_browser(cookie_of(look(api, workspace_id, site)))
    monkeypatch.setattr(sites, "now", lambda: sites.time.time() + sites.DRAFT_SECONDS + 1)
    assert api.client.get(site["preview_url"], headers=seen).status_code == 404
    gone = look(api, workspace_id, site)
    assert gone.status_code == 409 and code(gone) == "site_expired"
    late = publish(api, workspace_id, site)
    assert late.status_code == 409 and code(late) == "site_expired"


def test_another_person_can_neither_see_publish_nor_revoke_a_site(api):
    workspace_id = project(api)
    site = draft(api, workspace_id).json()["site"]
    bob = api.headers["bob"]
    base = f"/api/workspaces/{workspace_id}/sites"
    assert api.client.get(base, headers=bob).status_code == 404
    assert api.client.post(base, headers=bob).status_code == 404
    stolen = api.client.post(
        f"{base}/{site['id']}/publish", json={"digest": site["digest"]}, headers=bob
    )
    assert stolen.status_code == 404
    assert api.client.delete(f"{base}/{site['id']}", headers=bob).status_code == 404
    # Bob's own project does not reach Alice's site either.
    own = project(api, "bob")
    assert (
        api.client.delete(f"/api/workspaces/{own}/sites/{site['id']}", headers=bob).status_code
        == 404
    )
    assert look(api, workspace_id, site, owner="bob").status_code == 404
    assert look(api, own, site, owner="bob").status_code == 404
    # Alice's draft is still hers to look at and publish.
    seen = as_browser(cookie_of(look(api, workspace_id, site)))
    assert api.client.get(site["preview_url"], headers=seen).status_code == 200


def test_a_revoked_site_is_404_and_leaves_a_receipt(api, tmp_path):
    workspace_id = project(api)
    site = published(api, workspace_id)
    gone = api.client.delete(
        f"/api/workspaces/{workspace_id}/sites/{site['id']}", headers=api.headers["alice"]
    )
    assert gone.status_code == 200, gone.text
    assert api.client.get(site["url"]).status_code == 404
    assert api.client.get(site["url"] + "assets/app.js").status_code == 404
    (receipt,) = receipts(api, "site_unpublish")
    assert receipt["site"] == site["id"] and receipt["was"] == "published"
    listed = api.client.get(
        f"/api/workspaces/{workspace_id}/sites", headers=api.headers["alice"]
    ).json()
    assert listed["sites"] == [] and listed["total"] == 0
    # Bytes no live site names are removed.
    assert not [path for path in tmp_path.rglob("sites/blobs/*") if path.is_file()]


def test_the_sites_of_a_project_are_listed_a_page_at_a_time(api):
    workspace_id = project(api)
    made = [draft(api, workspace_id).json()["site"] for _ in range(3)]
    publish(api, workspace_id, made[0])
    base = f"/api/workspaces/{workspace_id}/sites"
    first = api.client.get(f"{base}?limit=2&offset=0", headers=api.headers["alice"]).json()
    rest = api.client.get(f"{base}?limit=2&offset=2", headers=api.headers["alice"]).json()
    assert first["total"] == 3 and len(first["sites"]) == 2 and len(rest["sites"]) == 1
    listed = {site["id"] for site in first["sites"] + rest["sites"]}
    assert listed == {site["id"] for site in made}
    assert api.client.get(f"{base}?limit=0", headers=api.headers["alice"]).status_code == 422


@pytest.mark.parametrize(
    ("files", "status", "expected"),
    [
        ({"src/main.js": b"x"}, 422, "site_not_built"),
        ({"dist/app.js": SCRIPT}, 422, "site_no_index"),
        ({"dist/index.html": PAGE, "dist/big.js": b"x" * 4096}, 413, "site_too_large"),
    ],
)
def test_only_a_built_site_within_the_size_cap_is_made(api, monkeypatch, files, status, expected):
    monkeypatch.setenv("MIZAN_SITE_MAX_MB", str(2048 / (1024 * 1024)))
    refused = draft(api, project(api, files=files))
    assert refused.status_code == status and code(refused) == expected


def test_deleting_the_project_removes_its_sites(api):
    workspace_id = project(api)
    site = published(api, workspace_id)
    deleted = api.client.delete(f"/api/workspaces/{workspace_id}", headers=api.headers["alice"])
    assert deleted.status_code in (200, 204), deleted.text
    assert api.client.get(site["url"]).status_code == 404
    (receipt,) = receipts(api, "site_unpublish")
    assert receipt["site"] == site["id"] and receipt["why"] == "project_deleted"


def test_erasing_a_person_removes_every_site_of_theirs(api):
    from sinaah import sites

    workspace_id = project(api)
    site = published(api, workspace_id)
    unpublished = draft(api, workspace_id).json()["site"]
    seen = as_browser(cookie_of(look(api, workspace_id, unpublished)))
    sites.erase_owner(api.users["alice"].id)
    assert api.client.get(site["url"]).status_code == 404
    assert api.client.get(unpublished["preview_url"], headers=seen).status_code == 404


@pytest.mark.parametrize(
    "path",
    ["/sites/not-a-capability/", "/sites/" + "a" * 64 + "/", "/sites/" + "A" * 64 + "/index.html"],
)
def test_a_link_that_is_not_a_live_site_is_404(api, path):
    assert api.client.get(path).status_code == 404


def test_a_path_outside_the_snapshot_is_404(api):
    site = published(api, project(api))
    assert api.client.get(site["url"] + "..%2F..%2Fsakk.db").status_code == 404
    assert api.client.get(site["url"] + "assets/..%2Findex.html").status_code == 404


def test_the_link_never_reaches_the_access_log(api):
    import logging

    from sinaah import sites

    site = published(api, project(api))
    cap = site["url"].split("/")[2]
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5000", "GET", site["url"] + "assets/app.js?x=1", "1.1", 200),
        None,
    )
    installed = [
        kept
        for kept in logging.getLogger("uvicorn.access").filters
        if isinstance(kept, sites.LinkFilter)
    ]
    assert installed, "the access log's filter is installed with the routes"
    assert installed[0].filter(record) is True
    assert cap not in record.getMessage() and "/sites/[link]/assets/app.js" in record.getMessage()


# ── a draft is seen only by its owner; publishing mints a new link ───────


def test_a_draft_is_never_served_publicly(api):
    workspace_id = project(api)
    site = draft(api, workspace_id).json()["site"]
    assert site["url"] is None  # no capability until it is published
    key = api.main.auth.create_api_key(api.users["alice"].id)
    for headers in ({}, api.headers["alice"], {"X-API-Key": key}, as_browser("0" * 64)):
        for path in ("", "index.html", "assets/app.js", "about"):
            served = api.client.get(site["preview_url"] + path, headers=headers)
            assert served.status_code == 404, (headers, path)
    # Nor under any link: the index holds no capability for a draft.
    from contextlib import closing

    from sinaah import sites

    with closing(sites._index()) as index:
        assert index.execute("SELECT COUNT(*) FROM links").fetchone() == (0,)


def test_the_owner_looks_at_a_draft_through_a_signed_in_route(api):
    from sinaah import sites

    workspace_id = project(api)
    site = draft(api, workspace_id).json()["site"]
    seen = look(api, workspace_id, site)
    assert seen.status_code == 200, seen.text
    assert seen.json()["site"]["id"] == site["id"] and seen.headers["cache-control"] == "no-store"
    cookie = seen.headers["set-cookie"]
    for part in (
        f"Path=/sites/preview/{site['id']}/",
        "HttpOnly",
        "Secure",
        "SameSite=None",
    ):
        assert part in cookie
    age = int(cookie.split("Max-Age=")[1].split(";")[0])
    assert 0 < age <= sites.DRAFT_SECONDS
    browser = as_browser(cookie_of(seen))
    page = api.client.get(site["preview_url"], headers=browser)
    assert page.status_code == 200 and page.content == PAGE
    assert page.headers["content-security-policy"] == sites.CSP
    assert page.headers["x-robots-tag"] == "noindex"
    script = api.client.get(site["preview_url"] + "assets/app.js", headers=browser)
    assert script.status_code == 200 and script.content == SCRIPT
    again = api.client.get(
        site["preview_url"] + "assets/app.js",
        headers={**browser, "If-None-Match": script.headers["etag"]},
    )
    assert again.status_code == 304
    assert api.client.get(site["preview_url"] + "about", headers=browser).content == PAGE
    bare = api.client.get(site["preview_url"].rstrip("/"), follow_redirects=False)
    assert bare.status_code == 307 and bare.headers["location"] == site["preview_url"]
    # Looking again gives a new cookie; the old one no longer shows the draft.
    newer = as_browser(cookie_of(look(api, workspace_id, site)))
    assert api.client.get(site["preview_url"], headers=browser).status_code == 404
    assert api.client.get(site["preview_url"], headers=newer).status_code == 200
    # The cookie is the draft's own: another draft's path does not take it.
    other = draft(api, workspace_id).json()["site"]
    assert api.client.get(other["preview_url"], headers=newer).status_code == 404


def test_only_a_signed_in_person_may_look_at_a_draft(api, monkeypatch):
    from automation import muraqabah

    workspace_id = project(api)
    site = draft(api, workspace_id).json()["site"]
    key = api.main.auth.create_api_key(api.users["alice"].id)
    by_key = api.client.post(
        f"/api/workspaces/{workspace_id}/sites/{site['id']}/preview", headers={"X-API-Key": key}
    )
    assert by_key.status_code == 403 and code(by_key) == "click_required"
    assert "set-cookie" not in by_key.headers
    monkeypatch.setattr(muraqabah, "inside_watcher", lambda: True)
    in_watcher = look(api, workspace_id, site)
    assert in_watcher.status_code == 403 and code(in_watcher) == "click_required"


def test_publishing_mints_a_new_link_and_ends_the_draft_preview(api):
    from contextlib import closing

    from sinaah import sites

    workspace_id = project(api)
    site = draft(api, workspace_id).json()["site"]
    seen = cookie_of(look(api, workspace_id, site))
    live = publish(api, workspace_id, site).json()["site"]
    cap = live["url"].split("/")[2]
    assert sites.well_formed(cap) and cap != seen
    # The preview's cookie is no link to the site, before or after publishing.
    assert api.client.get(f"/sites/{seen}/").status_code == 404
    assert api.client.get(site["preview_url"], headers=as_browser(seen)).status_code == 404
    assert api.client.get(live["url"]).status_code == 200
    with closing(sites._index()) as index:
        (held,) = index.execute("SELECT COUNT(*) FROM links").fetchone()
    assert held == 1  # the published link only; the preview is gone from the index


def test_publishing_is_refused_inside_a_watcher(api, monkeypatch):
    from automation import muraqabah

    workspace_id = project(api)
    site = draft(api, workspace_id).json()["site"]
    monkeypatch.setattr(muraqabah, "inside_watcher", lambda: True)
    refused = publish(api, workspace_id, site)
    assert refused.status_code == 403 and code(refused) == "click_required"
    assert receipts(api, "site_publish") == []


def test_no_tool_or_channel_reaches_publishing():
    """Publishing and the draft's preview are only the two signed-in routes: no tool,
    watcher, queue or channel module calls them."""
    from pathlib import Path

    backend = Path(__file__).resolve().parents[1] / "backend"
    callers = sorted(
        str(path.relative_to(backend))
        for path in backend.rglob("*.py")
        if any(
            call in path.read_text(encoding="utf-8", errors="replace")
            for call in ("sites.publish", "sites.preview")
        )
    )
    assert callers == ["api/main.py"]


def test_each_file_is_checked_against_its_digest_once_when_published(api, monkeypatch, tmp_path):
    from sinaah import sites

    workspace_id = project(api)
    site = draft(api, workspace_id).json()["site"]
    (blob,) = [
        path
        for path in tmp_path.rglob("sites/blobs/*")
        if path.is_file() and path.read_bytes() == SCRIPT
    ]
    blob.write_bytes(b"alert('changed on the server')")
    refused = publish(api, workspace_id, site)
    assert refused.status_code == 409 and code(refused) == "site_changed"
    blob.write_bytes(SCRIPT)
    live = publish(api, workspace_id, site).json()["site"]

    # Served from then on by the digest kept at publishing: no file is hashed per
    # request (only the 64-character link, to find it in the index), and an unchanged
    # file is answered without reading it.
    import hashlib
    from types import SimpleNamespace

    def link_only(data=b"", *args, **kwargs):
        assert len(data) <= 64, "a file was hashed while serving"
        return hashlib.sha256(data, *args, **kwargs)

    reads: list[str] = []
    real = sites.Found.read
    monkeypatch.setattr(sites, "hashlib", SimpleNamespace(sha256=link_only))
    monkeypatch.setattr(sites.Found, "read", lambda found: reads.append(found.sha) or real(found))
    script = api.client.get(live["url"] + "assets/app.js")
    assert script.status_code == 200 and script.content == SCRIPT and len(reads) == 1
    again = api.client.get(
        live["url"] + "assets/app.js", headers={"If-None-Match": script.headers["etag"]}
    )
    assert again.status_code == 304 and len(reads) == 1


def test_serving_sites_is_limited_per_address(api, monkeypatch):
    from security.wali import RateLimiter

    workspace_id = project(api)
    site = published(api, workspace_id)
    unpublished = draft(api, workspace_id).json()["site"]
    seen = as_browser(cookie_of(look(api, workspace_id, unpublished)))
    wali = api.main.wali
    monkeypatch.setattr(wali, "rate_limiter", RateLimiter(per_minute=6, burst=3))
    monkeypatch.setattr(wali.config, "rate_limit_per_minute", 6)
    answers = [api.client.get(site["url"]).status_code for _ in range(3)]
    assert answers == [200, 200, 200]
    for path, headers in (
        (site["url"], {}),
        (site["url"].rstrip("/"), {}),
        (unpublished["preview_url"], seen),
    ):
        limited = api.client.get(path, headers=headers, follow_redirects=False)
        assert limited.status_code == 429, path
        assert int(limited.headers["retry-after"]) >= 1
        assert limited.headers["ratelimit-limit"] == "6"
        assert limited.headers["ratelimit-remaining"] == "0"
        assert (
            limited.headers["content-security-policy"]
            == "sandbox allow-scripts allow-forms allow-popups"
        )


def test_publishing_without_the_scripture_indexes_is_a_503_and_publishes_nothing(api, monkeypatch):
    from sinaah import scripture

    async def none():
        return None

    monkeypatch.setattr(scripture, "sources", none)
    workspace = project(api)
    site = draft(api, workspace).json()["site"]
    refused = publish(api, workspace, site)
    assert refused.status_code == 503 and code(refused) == "scripture_check_unavailable"
    assert receipts(api, "site_publish") == []
