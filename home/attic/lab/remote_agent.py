"""ATTIC_LAB_AGENT bridge: send a prepared Lab workspace to the bench's /agent endpoint.

  ATTIC_LAB_AGENT='["/home/sprite/attic/.venv/bin/python", "/home/sprite/attic/home/attic/lab/remote_agent.py", "{workspace}"]'

The bench (gateway-only egress, label attic-lab) runs Claude Code against the
Anthropic connector, returns decode.py, then restores its pristine checkpoint.
"""

import base64
import io
import json
import os
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "home")]

from attic.clients.bench import BenchClient  # noqa: E402


def main(workspace: str) -> int:
    workspace = Path(workspace)
    url = os.environ.get("ATTIC_LAB_URL") or os.environ["ATTIC_BENCH_URL"]
    bench = BenchClient(url, os.environ.get("ATTIC_LAB_NAME", os.environ.get("ATTIC_BENCH_NAME", "attic-shelf-general")))
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name in ("TASK.md", "dossier.md", "samples", "hexdumps"):
            if (workspace / name).exists():
                archive.add(workspace / name, arcname=name)
    bench.wait_pristine()
    job = bench._call("POST", "/agent", {"tar_b64": base64.b64encode(buffer.getvalue()).decode()}, timeout=60)
    print(f"agent job {job['id']} started on {bench.workbench}", flush=True)
    deadline = time.time() + 22 * 60
    while time.time() < deadline:
        time.sleep(10)
        state = bench._call("GET", f"/agent/{job['id']}", timeout=60)
        if state["status"] != "running":
            print(state.get("log", "")[-4000:])
            for name in ("decode.py", "test_decode.py"):
                if state.get(name):
                    (workspace / name).write_text(state[name], encoding="utf-8")
            print(f"agent finished: {state['status']}")
            return 0 if state.get("decode.py") else 1
    print("agent did not finish in time")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
