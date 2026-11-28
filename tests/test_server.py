import json


def rescue(client, app, sample):
    item_id = client.post("/api/demo/rescue", json={"sample_id": sample}).json()["id"]
    app.state.service.drain()
    return client.get(f"/api/items/{item_id}").json()


def test_demo_rescue_shows_fidelity_card(client, app):
    item = rescue(client, app, "letter-wpd")
    assert item["state"] == "rescued"
    assert item["metrics"]["text_match"] is True
    assert item["decision"]["jev_status"] == "not_connected"
    sidecar = client.get(item["sidecar_url"]).json()
    assert sidecar["original"]["sha256"] == item["sha256"]
    assert {r["sha256"] for r in sidecar["renditions"]} == {r["sha256"] for r in item["renditions"]}
    assert client.get(item["original_url"]).content.startswith(b"\xffWPC")


def test_archive_children_are_rescued(client, app):
    parent = rescue(client, app, "floppy-zip")
    assert parent["state"] == "expanded"
    children = [i for i in client.get("/api/items?scope=demo").json()["items"] if i["parent_id"] == parent["id"]]
    assert sorted(c["name"] for c in children) == ["PIE_RECIPE.RTF", "QUILT.PCX"]
    assert all(c["state"] == "partial" for c in children)  # no reference -> never "rescued"


def test_owner_routes_need_auth(client):
    assert client.get("/api/items?scope=owner").status_code == 401
    assert client.post("/api/sources/box", json={"folder_id": "0"}).status_code == 401
    assert client.post("/api/login", json={"token": "nope"}).status_code == 401
    assert client.post("/api/login", json={"token": "test-owner-token"}).status_code == 200
    assert client.get("/api/items?scope=owner").status_code == 200


def test_demo_visitor_cannot_read_owner_item(client, app):
    private = "ab" * 16
    app.state.service.ledger.enqueue(private, "PRIVATE.WPD", "box", "office-legacy", "x", file_id="1")
    assert client.get(f"/api/items/{private}").status_code == 403
    assert client.get(f"/files/{private}/original").status_code == 403
    assert client.get(f"/api/stream?item_id={private}").status_code == 403
    ok = client.get(f"/api/items/{private}", headers={"Authorization": "Bearer test-owner-token"})
    assert ok.status_code == 200


def test_owner_files_never_open_locally(app):
    service = app.state.service
    service.ledger.enqueue("cd" * 16, "LETTER.WPD", "box", "office-legacy", "x", file_id="1")
    service.drain()
    assert service.ledger.get("cd" * 16)["state"] == "could_not_rescue"


def test_rate_limit(client, monkeypatch):
    monkeypatch.setenv("ATTIC_DEMO_PER_MINUTE", "1")
    assert client.post("/api/demo/rescue", json={"sample_id": "recipe-rtf"}).status_code == 200
    assert client.post("/api/demo/rescue", json={"sample_id": "recipe-rtf"}).status_code == 429


def test_search_finds_rescued_text(client, app):
    rescue(client, app, "letter-wpd")
    results = client.get("/api/search?q=farm tractor").json()["items"]
    assert results and results[0]["name"] == "LETTER_TO_RUTH.WPD" and "farm" in results[0]["snippet"]


def test_proof_is_green(client, app):
    rescue(client, app, "photo-pcx24")
    proof = client.get("/api/proof").json()
    statuses = {c["id"]: c["status"] for c in proof["checks"]}
    assert statuses["keyscan_repo"] == "pass" and statuses["integrity"] == "pass"
    assert proof["stats"]["rescued"] == 1


def test_tampered_rendition_shows_in_proof(client, app):
    item = rescue(client, app, "photo-pcx24")
    root = app.state.service.root / "items" / item["id"]
    stored = json.loads(app.state.service.ledger.get(item["id"])["result"])["renditions"][0]["storage"]
    (root / stored).write_bytes(b"tampered")
    statuses = {c["id"]: c["status"] for c in client.get("/api/proof").json()["checks"]}
    assert statuses["integrity"] == "fail"


def test_pages_render(client):
    for path in ("/", "/demo", "/shelf", "/proof", "/search", "/attic", "/item/abc", "/lab/abc"):
        response = client.get(path)
        assert response.status_code == 200 and "<main" in response.text
    assert client.get("/healthz").json()["ok"]
