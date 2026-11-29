import json
import sys
from pathlib import Path

from attic.lab.run_lab import start

AGENT = Path(__file__).parent / "fixtures" / "reference_agent.py"


def setup(client, app, monkeypatch, bad=False):
    argv = [sys.executable, str(AGENT), "{workspace}"] + (["--bad"] if bad else [])
    monkeypatch.setenv("ATTIC_LAB_AGENT", json.dumps(argv))
    item_id = client.post("/api/demo/rescue", json={"sample_id": "mystery-note"}).json()["id"]
    app.state.service.drain()
    assert client.get(f"/api/items/{item_id}").json()["lab_available"]
    return item_id


def test_lab_learns_and_rescues_warm(client, app, monkeypatch):
    item_id = setup(client, app, monkeypatch)
    client.post("/api/login", json={"token": "test-owner-token"})
    run_id = start(app.state.service, item_id, background=False)
    run = client.get(f"/api/lab/{run_id}").json()
    assert run["status"] == "awaiting_human" and run["can_promote"]
    assert run["test_results"]["all_passed"]
    promoted = client.post(f"/api/lab/{run_id}/promote").json()
    assert item_id in promoted["requeued"]
    app.state.service.drain()
    item = client.get(f"/api/items/{item_id}").json()
    assert item["state"] == "rescued"  # demo sample keeps its ground truth, so the learned decoder is verified
    assert "reunion" in client.get(item["renditions"][0]["url"]).text
    second = client.post("/api/demo/rescue", json={"sample_id": "mystery-note"}).json()["id"]
    app.state.service.drain()
    assert client.get(f"/api/items/{second}").json()["state"] == "rescued"
    shelves = client.get("/api/shelf").json()["shelves"]
    assert any((s["comment"] or "").startswith("learned:") for s in shelves)


def test_bad_decoder_is_never_offered(client, app, monkeypatch):
    item_id = setup(client, app, monkeypatch, bad=True)
    run_id = start(app.state.service, item_id, background=False)
    run = client.get(f"/api/lab/{run_id}").json()
    assert run["status"] == "failed" and not run["can_promote"]


def test_promotion_requires_owner(client, app, monkeypatch):
    item_id = setup(client, app, monkeypatch)
    run_id = start(app.state.service, item_id, background=False)
    assert client.post(f"/api/lab/{run_id}/promote").status_code == 401


def test_no_agent_reports_unavailable(client, app, monkeypatch):
    item_id = setup(client, app, monkeypatch)
    monkeypatch.delenv("ATTIC_LAB_AGENT")
    run_id = start(app.state.service, item_id, background=False)
    assert client.get(f"/api/lab/{run_id}").json()["status"] == "agent_unavailable"
