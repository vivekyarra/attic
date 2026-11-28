"""Box Deliver step: owner items go to ATTIC — Rescued/<source>/<name>/, demo items never touch Box."""

from attic.clients import box
from attic.worker import RescueService


def test_deliver_uploads_original_renditions_and_sidecar(tmp_path, monkeypatch):
    calls = {"folders": [], "uploads": []}
    monkeypatch.setattr(box.BoxClient, "from_discovery", classmethod(lambda cls, d: object()))
    monkeypatch.setattr(box, "ensure_folder", lambda c, parent, name: calls["folders"].append((parent, name)) or f"f{len(calls['folders'])}")
    monkeypatch.setattr(box, "upload", lambda c, folder, name, data: calls["uploads"].append((folder, name)) or "1")
    service = RescueService(tmp_path)
    monkeypatch.setattr(service, "get_discovery", lambda refresh=False: None)
    root = tmp_path / "items" / "a1"
    (root / "original").mkdir(parents=True)
    (root / "original" / "LETTER.WPD").write_bytes(b"x")
    (root / "run").mkdir()
    (root / "run" / "document.odt").write_bytes(b"y")
    (root / "attic.json").write_text("{}")
    service.ledger.enqueue("a1" * 8, "LETTER.WPD", "box", "office-legacy", "x", file_id="7", box_root="Dad's disks")
    job = service.ledger.get("a1" * 8)
    result = {"outcome": "rescued", "renditions": [{"storage": "run/document.odt", "name": "document.odt", "kind": "migration"}]}
    service._deliver(job, result, root)
    assert [n for _, n in calls["folders"]] == ["ATTIC — Rescued", "Dad's disks", "LETTER.WPD"]
    assert [n for _, n in calls["uploads"]] == ["LETTER.WPD", "document.odt", "attic.json"]
    assert result["delivery"]["box_folder_id"] == "f3"


def test_demo_items_never_go_to_box(tmp_path, monkeypatch):
    monkeypatch.setattr(box.BoxClient, "from_discovery", classmethod(lambda cls, d: (_ for _ in ()).throw(AssertionError("touched Box"))))
    service = RescueService(tmp_path)
    service._deliver({"source": "demo"}, {"outcome": "rescued", "renditions": []}, tmp_path)
