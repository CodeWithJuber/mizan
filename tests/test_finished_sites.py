"""Finished files, step 5: hosted sites (docs/coding-workspaces.md#publishing-a-site).
A project's built ``dist/`` becomes an immutable, content-addressed snapshot served at
``/sites/<capability>/`` under a sandbox CSP that never allows the same origin. The
person sees a draft first and publishes exactly that one by its digest; each publish
and unpublish is a Sakk receipt; another person can neither see nor revoke it; a
revoked site, an expired draft and a deleted project's site are 404."""

from __future__ import annotations

import pytest

from tests.finished_files import signed_in_api

PAGE = b"<!doctype html><title>Hello</title><script type=module src=./assets/app.js></script>"
SCRIPT = b"document.title = 'Hello from the site';"


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("MIZAN_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("MIZAN_WORKSPACE_ROOT", raising=False)
    monkeypatch.delenv("MIZAN_SITE_MAX_MB", raising=False)
    return signed_in_api(tmp_path, monkeypatch)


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
    assert len(site["digest"]) == 64 and site["url"].startswith("/sites/")
    # A later build changes the project, never the snapshot.
    WorkspaceStore(api.users["alice"].id).write_bytes(
        workspace_id, "dist/index.html", b"<!doctype html><title>Changed</title>"
    )
    served = api.client.get(site["url"])
    assert served.status_code == 200 and served.content == PAGE


def test_a_site_is_served_sandboxed_without_the_same_origin_and_not_indexed(api):
    workspace_id = project(api)
    site = draft(api, workspace_id).json()["site"]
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
    published = done.json()["site"]
    assert published["status"] == "published" and published["url"] == site["url"]
    assert published["expires_at"] is None
    (receipt,) = receipts(api, "site_publish")
    assert receipt["site"] == site["id"] and receipt["digest"] == site["digest"]
    assert receipt["project"] == workspace_id and receipt["indexable"] is False
    assert site["url"] not in str(receipt)  # the link is the credential: never in a receipt
    again = publish(api, workspace_id, site)
    assert again.status_code == 409 and code(again) == "site_not_draft"


def test_a_person_may_let_search_engines_index_their_site(api):
    workspace_id = project(api)
    site = draft(api, workspace_id).json()["site"]
    assert publish(api, workspace_id, site, indexable=True).status_code == 200
    page = api.client.get(site["url"])
    assert "x-robots-tag" not in page.headers
    assert (
        page.headers["content-security-policy"] == "sandbox allow-scripts allow-forms allow-popups"
    )


def test_a_draft_not_published_in_time_expires(api, monkeypatch):
    from sinaah import sites

    workspace_id = project(api)
    site = draft(api, workspace_id).json()["site"]
    monkeypatch.setattr(sites, "now", lambda: sites.time.time() + sites.DRAFT_SECONDS + 1)
    assert api.client.get(site["url"]).status_code == 404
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
    assert api.client.get(site["url"]).status_code == 200


def test_a_revoked_site_is_404_and_leaves_a_receipt(api, tmp_path):
    workspace_id = project(api)
    site = draft(api, workspace_id).json()["site"]
    publish(api, workspace_id, site)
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
    site = draft(api, workspace_id).json()["site"]
    publish(api, workspace_id, site)
    deleted = api.client.delete(f"/api/workspaces/{workspace_id}", headers=api.headers["alice"])
    assert deleted.status_code in (200, 204), deleted.text
    assert api.client.get(site["url"]).status_code == 404
    (receipt,) = receipts(api, "site_unpublish")
    assert receipt["site"] == site["id"] and receipt["why"] == "project_deleted"


def test_erasing_a_person_removes_every_site_of_theirs(api):
    from sinaah import sites

    site = draft(api, project(api)).json()["site"]
    sites.erase_owner(api.users["alice"].id)
    assert api.client.get(site["url"]).status_code == 404


@pytest.mark.parametrize(
    "path",
    ["/sites/not-a-capability/", "/sites/" + "a" * 64 + "/", "/sites/" + "A" * 64 + "/index.html"],
)
def test_a_link_that_is_not_a_live_site_is_404(api, path):
    assert api.client.get(path).status_code == 404


def test_a_path_outside_the_snapshot_is_404(api):
    site = draft(api, project(api)).json()["site"]
    assert api.client.get(site["url"] + "..%2F..%2Fsakk.db").status_code == 404
    assert api.client.get(site["url"] + "assets/..%2Findex.html").status_code == 404


def test_the_link_never_reaches_the_access_log(api):
    import logging

    from sinaah import sites

    site = draft(api, project(api)).json()["site"]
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
