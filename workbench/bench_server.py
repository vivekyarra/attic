"""Workbench rescue service ("the bench"). Runs on every attic-shelf-* Sprite.

Home controls the bench over the Sprite's URL instead of holding a Sprites API
token. One job at a time; every request is HMAC-signed with a door code shared
with Home; after each job the bench restores its own pristine checkpoint
(`sprite-env checkpoints restore`), which restarts the environment clean.

  python3 -m workbench.bench_server        (service on :8080)

Environment:
  ATTIC_DOOR_FILE      door code file (default ~/.attic/door, mode 0600)
  ATTIC_PRISTINE       pristine checkpoint id, e.g. v6 (no restore if unset: dev only)
  ATTIC_RESTORE_CMD    restore command template (default: sprite-env checkpoints restore {id})
  ATTIC_JOBS_DIR       job directory inside the checkpointed overlay (default ~/jobs)
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import platform
import shlex
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MAX_BODY = 24 * 1024 * 1024
MAX_SKEW = 300
LOCK = threading.Lock()

PROBE = r"""
import json, socket, urllib.request, urllib.error
socket.setdefaulttimeout(3)
def dns():
    try: return bool(socket.getaddrinfo('example.com', 443))
    except OSError: return False
def tcp():
    try:
        socket.create_connection(('93.184.215.14', 443), timeout=3).close(); return True
    except OSError: return False
def gateway():
    try:
        with urllib.request.urlopen('https://api.sprites.dev/v1/gateway/list', timeout=4) as r: return r.status
    except urllib.error.HTTPError as e: return e.code
    except OSError: return None
print(json.dumps({'external_dns': dns(), 'external_tcp': tcp(), 'gateway_http_status': gateway()}))
"""


def door() -> bytes:
    path = Path(os.environ.get("ATTIC_DOOR_FILE", Path.home() / ".attic" / "door"))
    value = path.read_text(encoding="ascii").strip()
    if len(value) < 32:
        raise RuntimeError("door code too short")
    return value.encode()


def sign(secret: bytes, ts: str, method: str, path: str, body: bytes) -> str:
    message = b"\n".join([ts.encode(), method.encode(), path.encode(), hashlib.sha256(body).hexdigest().encode()])
    return hmac.new(secret, message, "sha256").hexdigest()


def jobs_dir() -> Path:
    path = Path(os.environ.get("ATTIC_JOBS_DIR", Path.home() / "jobs"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def dirty_marker() -> Path:
    return jobs_dir() / ".dirty"


_PRISTINE = None


def pristine_id():
    """ATTIC_PRISTINE, or the newest checkpoint whose comment equals ATTIC_PRISTINE_COMMENT.

    The comment form lets the service definition live inside the pristine checkpoint
    itself without knowing that checkpoint's version id in advance.
    """
    global _PRISTINE
    if os.environ.get("ATTIC_PRISTINE"):
        return os.environ["ATTIC_PRISTINE"]
    comment = os.environ.get("ATTIC_PRISTINE_COMMENT")
    if comment and _PRISTINE is None:
        matches = [c for c in checkpoints() if isinstance(c, dict) and c.get("comment") == comment]
        if matches:
            _PRISTINE = max(matches, key=lambda c: c.get("create_time", ""))["id"]
    return _PRISTINE


def schedule_restore(delay=0.5):
    checkpoint = pristine_id()
    if not checkpoint:
        return False
    template = os.environ.get("ATTIC_RESTORE_CMD", "sprite-env checkpoints restore {id}")
    argv = [part.replace("{id}", checkpoint) for part in shlex.split(template)]

    def run():
        time.sleep(delay)
        subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    threading.Thread(target=run, daemon=True).start()
    return True


def checkpoints():
    try:
        out = subprocess.run(["sprite-env", "checkpoints", "list"], capture_output=True, text=True, timeout=20).stdout
        data = json.loads(out)
        return data if isinstance(data, list) else data.get("checkpoints", [])
    except Exception:
        return []


def tools():
    from workbench.common import tool_version
    names = ["soffice", "wpd2text", "wps2text", "mwaw2text", "pdftotext", "tesseract", "magick", "ffmpeg", "mdb-export", "unar", "7z", "file"]
    import shutil
    return {name: tool_version(name) for name in names if shutil.which(name)}


AGENTS: dict[str, dict] = {}
AGENT_TIMEOUT_S = int(os.environ.get("ATTIC_AGENT_TIMEOUT_S", 20 * 60))


def anthropic_env():
    """Point Claude Code at the Anthropic connector: base URL from the gateway list; the gateway supplies the credential."""
    import urllib.request
    try:
        with urllib.request.urlopen("https://api.sprites.dev/v1/gateway/list", timeout=10) as response:
            listing = json.loads(response.read())
    except Exception:
        return None
    for connection in listing.get("connections", []):
        if connection.get("provider") == "anthropic" and str(connection.get("gateway_base_url", "")).startswith("https://api.sprites.dev/v1/gateway/"):
            return {"ANTHROPIC_BASE_URL": connection["gateway_base_url"], "ANTHROPIC_API_KEY": "sprites-gateway"}
    return None


def run_agent(job_id: str, workspace: Path):
    state = AGENTS[job_id]
    try:
        env = anthropic_env()
        if env is None and not os.environ.get("ATTIC_AGENT_CMD"):
            state.update(status="agent_unavailable", log="No Anthropic connector is granted to this Sprite.")
            return
        task = (workspace / "TASK.md").read_text(encoding="utf-8")
        template = os.environ.get("ATTIC_AGENT_CMD")
        argv = ([part.replace("{workspace}", str(workspace)) for part in shlex.split(template)] if template else
                ["claude", "-p", task, "--allowedTools", "Read,Write,Edit,Bash(python3:*)", "--max-turns", "40"])
        done = subprocess.run(argv, cwd=workspace, env={**os.environ, **(env or {})}, capture_output=True, text=True,
                              errors="replace", timeout=AGENT_TIMEOUT_S, stdin=subprocess.DEVNULL)
        state["log"] = (done.stdout or "")[-6000:] + (chr(10) + "[stderr]" + chr(10) + done.stderr[-2000:] if done.stderr else "")
        for name in ("decode.py", "test_decode.py"):
            path = workspace / name
            if path.is_file() and path.stat().st_size < 200_000:
                state[name] = path.read_text(encoding="utf-8", errors="replace")
        state["status"] = "done" if "decode.py" in state else "no_decoder"
    except subprocess.TimeoutExpired:
        state.update(status="timeout", log="The agent exceeded its time limit.")
    except Exception as exc:
        state.update(status="failed", log=type(exc).__name__)
    finally:
        LOCK.release()  # held since the job was accepted; the bench restores once the result is collected


class Handler(BaseHTTPRequestHandler):
    server_version = "attic-bench/1"

    def log_message(self, fmt, *args):  # never log bodies or headers
        sys.stderr.write("bench %s %s\n" % (self.command, self.path.split("?")[0]))

    def reply(self, status, payload):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def authorized(self, body: bytes) -> bool:
        ts = self.headers.get("X-Attic-Ts", "")
        signature = self.headers.get("X-Attic-Sig", "")
        try:
            fresh = abs(time.time() - int(ts)) <= MAX_SKEW
        except ValueError:
            return False
        expected = sign(door(), ts, self.command, self.path, body)
        return fresh and hmac.compare_digest(expected, signature)

    def body(self) -> bytes | None:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            self.reply(413, {"error": "body too large"})
            return None
        return self.rfile.read(length) if length else b""

    def do_GET(self):
        if self.path == "/health":
            return self.reply(200, {"ok": True, "pristine": not dirty_marker().exists(), "busy": LOCK.locked(),
                                    "pristine_checkpoint": pristine_id()})
        body = b""
        if not self.authorized(body):
            return self.reply(401, {"error": "bad door code"})
        if self.path == "/info":
            return self.reply(200, {"tools": tools(), "checkpoints": checkpoints(),
                                    "pristine_checkpoint": pristine_id(), "python": sys.version.split()[0]})
        if self.path.startswith("/agent/"):
            state = AGENTS.get(self.path.removeprefix("/agent/"))
            if not state:
                return self.reply(404, {"error": "no such agent job"})
            if state["status"] not in ("running",):
                state["collected"] = True
                schedule_restore(delay=2)  # agent-written files never outlive the job
            return self.reply(200, state)
        if self.path == "/probe":
            out = subprocess.run([sys.executable, "-c", PROBE], capture_output=True, text=True, timeout=30).stdout
            return self.reply(200, json.loads(out))
        self.reply(404, {"error": "not found"})

    def do_POST(self):
        body = self.body()
        if body is None:
            return
        if not self.authorized(body):
            return self.reply(401, {"error": "bad door code"})
        if self.path == "/agent":
            if dirty_marker().exists():
                schedule_restore()
                return self.reply(503, {"error": "bench is not pristine; restoring"})
            if not LOCK.acquire(blocking=False):
                return self.reply(409, {"error": "bench busy"})
            import io
            import tarfile
            dirty_marker().write_text(str(time.time()))
            job_id = uuid4().hex[:16]
            workspace = jobs_dir() / f"agent-{job_id}"
            workspace.mkdir(parents=True)
            with tarfile.open(fileobj=io.BytesIO(base64.b64decode(json.loads(body)["tar_b64"])), mode="r:gz") as archive:
                archive.extractall(workspace, filter="data")
            AGENTS[job_id] = {"id": job_id, "status": "running", "started": time.time()}
            threading.Thread(target=run_agent, args=(job_id, workspace), daemon=True).start()
            return self.reply(202, {"id": job_id})
        if self.path != "/rescue":
            return self.reply(404, {"error": "not found"})
        if dirty_marker().exists():
            schedule_restore()
            return self.reply(503, {"error": "bench is not pristine; restoring"})
        if not LOCK.acquire(blocking=False):
            return self.reply(409, {"error": "bench busy"})
        try:
            dirty_marker().write_text(str(time.time()))
            request = json.loads(body)
            job = jobs_dir() / uuid4().hex
            out = job / "out"
            out.mkdir(parents=True)
            ext = "".join(c for c in Path(str(request.get("name", "file.bin"))).suffix.lower() if c.isalnum() or c == ".")[:11] or ".bin"
            source = job / f"original{ext}"
            source.write_bytes(base64.b64decode(request["data_b64"]))
            argv = [sys.executable, "-m", "workbench.runner", str(source), str(out)]
            if request.get("expected") is not None:
                argv += ["--expected", str(request["expected"])]
            learned = Path.home() / "learned"
            if request.get("learned_tar_b64"):
                # Decoders promoted on Home travel with the job; the self-restore removes them afterwards.
                import io
                import tarfile
                learned = job / "learned"
                learned.mkdir()
                with tarfile.open(fileobj=io.BytesIO(base64.b64decode(request["learned_tar_b64"])), mode="r:gz") as archive:
                    archive.extractall(learned, filter="data")
            env = {**os.environ, "ATTIC_LEARNED_DIR": str(learned)}
            started = time.time()
            subprocess.run(argv, cwd=ROOT, env=env, capture_output=True, timeout=300, stdin=subprocess.DEVNULL)
            result = json.loads((out / "attic.json").read_text(encoding="utf-8"))
            files = {}
            for rendition in result.get("renditions", []):
                files[rendition["path"]] = base64.b64encode((out / rendition["path"]).read_bytes()).decode()
            result.pop("artifacts", None)
            result["execution"] = {"kind": "fly-sprite-bench", "sprite": os.environ.get("SPRITE_NAME") or platform.node(),
                                   "checkpoint": pristine_id(), "seconds": round(time.time() - started, 3)}
            restoring = schedule_restore()
            result["execution"]["restoring_after_job"] = restoring
            self.reply(200, {"result": result, "files": files})
        except subprocess.TimeoutExpired:
            schedule_restore()
            self.reply(200, {"result": {"outcome": "could_not_rescue", "renditions": [], "metrics": {}, "tools": {},
                                        "explanation": "The workbench exceeded its time limit."}, "files": {}})
        except Exception as exc:
            schedule_restore()
            self.reply(500, {"error": type(exc).__name__})
        finally:
            if not pristine_id():
                dirty_marker().unlink(missing_ok=True)  # dev mode: no restore, so clear the marker
            LOCK.release()


def main(port=None):
    if dirty_marker().exists() and pristine_id():
        schedule_restore(delay=2)  # a previous job never got its restore; never serve on a dirty machine
    server = ThreadingHTTPServer(("0.0.0.0", int(port or os.environ.get("PORT", 8080))), Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
