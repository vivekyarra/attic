"""Home ↔ bench over real HTTP, with a simulated self-restore."""

import sys
import threading
from http.server import ThreadingHTTPServer

import pytest

from attic.clients.bench import BenchClient, BenchError
from workbench import bench_server

DOOR = "d" * 40


@pytest.fixture
def bench(tmp_path, monkeypatch):
    door = tmp_path / "door"
    door.write_text(DOOR)
    jobs = tmp_path / "jobs"
    monkeypatch.setenv("ATTIC_DOOR_FILE", str(door))
    monkeypatch.setenv("ATTIC_JOBS_DIR", str(jobs))
    # The "restore" clears the dirty marker, the way a checkpoint restore would.
    monkeypatch.setenv("ATTIC_PRISTINE", "v9")
    clear = f"import pathlib; pathlib.Path(r'{jobs / '.dirty'}').unlink(missing_ok=True)"
    monkeypatch.setenv("ATTIC_RESTORE_CMD", f'"{sys.executable}" -c "{clear}"')
    server = ThreadingHTTPServer(("127.0.0.1", 0), bench_server.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client_door = tmp_path / "workbench_door"
    client_door.write_text(DOOR)
    yield BenchClient(f"http://127.0.0.1:{server.server_port}", "attic-shelf-general", client_door), jobs
    server.shutdown()


def test_bench_rescue_and_self_restore(bench, tmp_path):
    from pathlib import Path
    client, jobs = bench
    corpus = Path(__file__).resolve().parents[1] / "corpus" / "files"
    result = client.rescue(corpus / "VOICEMAIL_BROKEN.WAV", tmp_path / "out", None)
    assert result["outcome"] == "partial" and result["metrics"]["header_repaired"]
    assert result["execution"]["restoring_after_job"] is True
    assert (tmp_path / "out" / "audio.wav").is_file()
    assert client.wait_pristine(20)["pristine"]  # the simulated restore cleared the marker
    second = client.rescue(corpus / "QUILT.PCX", tmp_path / "out2", None)
    assert second["renditions"][0]["path"] == "image.png"


def test_bench_rejects_bad_signature(bench, tmp_path):
    client, _ = bench
    client._door = b"x" * 40
    with pytest.raises(BenchError):
        client.probe()


def test_dirty_bench_refuses_jobs(bench, tmp_path):
    client, jobs = bench
    jobs.mkdir(exist_ok=True)
    (jobs / ".dirty").write_text("1")
    assert client.health()["pristine"] is False
    with pytest.raises(BenchError):
        client._call("POST", "/rescue", {"name": "x.txt", "data_b64": ""})


def test_bench_agent_round_trip(bench, tmp_path, monkeypatch):
    import base64
    import io
    import tarfile
    import time
    from pathlib import Path
    agent = Path(__file__).parent / "fixtures" / "reference_agent.py"
    monkeypatch.setenv("ATTIC_AGENT_CMD", f'"{sys.executable}" "{agent}" {{workspace}}')
    client, jobs = bench
    (tmp_path / "ws").mkdir()
    (tmp_path / "ws" / "TASK.md").write_text("decode it")
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        archive.add(tmp_path / "ws" / "TASK.md", arcname="TASK.md")
    job = client._call("POST", "/agent", {"tar_b64": base64.b64encode(buffer.getvalue()).decode()})
    for _ in range(50):
        state = client._call("GET", f"/agent/{job['id']}")
        if state["status"] != "running":
            break
        time.sleep(0.2)
    assert state["status"] == "done" and "ATTIC-NOTE" in state["decode.py"]
    assert client.wait_pristine(20)["pristine"]  # collected → bench restored itself


def test_learned_decoder_travels_with_job(bench, tmp_path):
    import json as _json
    from pathlib import Path
    fixtures = Path(__file__).parent / "fixtures"
    learned = tmp_path / "learned" / "lab-415454"
    learned.mkdir(parents=True)
    import subprocess
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "TASK.md").write_text("x")
    subprocess.run([sys.executable, str(fixtures / "reference_agent.py"), str(ws)], check=True, capture_output=True)
    (learned / "decode.py").write_text((ws / "decode.py").read_text())
    (learned / "manifest.json").write_text(_json.dumps({"key": "lab-415454", "magic_hex": "415454", "version": 1}))
    client, _ = bench
    corpus = Path(__file__).resolve().parents[1] / "corpus" / "files"
    result = client.rescue(corpus / "MYSTERY.ANT", tmp_path / "out", None, learned_dir=tmp_path / "learned")
    assert result["outcome"] == "partial" and "reunion" in (tmp_path / "out" / "decoded.txt").read_text()
