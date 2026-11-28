"""Home → workbench over the bench's Sprite URL, signed with a shared door code.

No Sprites API token is needed on Home: the bench restores its own pristine
checkpoint after every job, and Home waits for it to report pristine again.

Configuration on Home:
  ATTIC_BENCH_URL     e.g. https://attic-shelf-general-xxxx.sprites.app
  ATTIC_BENCH_NAME    e.g. attic-shelf-general
  ~/.attic/workbench_door   door code (mode 0600), same value as the bench's ~/.attic/door
"""

import base64
import json
import os
import re
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request

from .gateway import open_request

DOOR = Path(os.environ.get("ATTIC_DOOR_FILE", Path.home() / ".attic" / "workbench_door"))
MAX_INPUT = 12 * 1024 * 1024
_NAME = re.compile(r"attic-shelf-[a-z0-9]+(?:-[a-z0-9]+)*")


class BenchError(RuntimeError):
    pass


def _sign(secret, ts, method, path, body):
    from workbench.bench_server import sign
    return sign(secret, ts, method, path, body)


class BenchClient:
    def __init__(self, url, name, door_path=DOOR):
        parts = urlsplit(url)
        if parts.scheme not in ("https", "http") or not parts.netloc:
            raise BenchError("ATTIC_BENCH_URL must be an absolute URL.")
        if parts.scheme == "http" and parts.hostname not in ("127.0.0.1", "localhost"):
            raise BenchError("The bench must be reached over HTTPS.")
        if not _NAME.fullmatch(name):
            raise BenchError("Invalid workbench name.")
        self.url = url.rstrip("/")
        self.workbench = name
        self._door_path = Path(door_path)
        self._token_path = self._door_path  # proof excludes this path from the keyscan by path
        self._door = self._door_path.read_text(encoding="ascii").strip().encode()
        if len(self._door) < 32:
            raise BenchError("The workbench door code is too short.")

    @classmethod
    def from_env(cls):
        url, name = os.environ.get("ATTIC_BENCH_URL"), os.environ.get("ATTIC_BENCH_NAME", "attic-shelf-general")
        if not url or not DOOR.exists():
            return None
        return cls(url, name)

    def _call(self, method, path, payload=None, timeout=60):
        body = json.dumps(payload).encode() if payload is not None else b""
        ts = str(int(time.time()))
        headers = {"X-Attic-Ts": ts, "X-Attic-Sig": _sign(self._door, ts, method, path, body), "Accept": "application/json"}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        try:
            with open_request(Request(self.url + path, data=body if payload is not None else None, method=method, headers=headers), timeout=timeout) as response:
                return json.loads(response.read(64 * 1024 * 1024))
        except HTTPError as exc:
            raise BenchError(f"Workbench returned HTTP {exc.code}.", exc.code) from None
        except (URLError, OSError, ValueError):
            raise BenchError("The workbench did not answer.") from None

    def health(self, timeout=30):
        try:
            with open_request(Request(self.url + "/health"), timeout=timeout) as response:
                return json.loads(response.read(65536))
        except (HTTPError, URLError, OSError, ValueError):
            return None

    def wait_pristine(self, deadline_s=120):
        """After a job the bench restarts; wait until it is back and pristine."""
        end = time.time() + deadline_s
        time.sleep(1.5)
        while time.time() < end:
            state = self.health(timeout=15)
            if state and state.get("pristine") and not state.get("busy"):
                return state
            time.sleep(2)
        raise BenchError("The workbench did not return to its pristine checkpoint in time.")

    supports_learned = True

    @staticmethod
    def _learned_bundle(learned_dir):
        if not learned_dir or not any(Path(learned_dir).glob("*/manifest.json")):
            return None
        import io
        import tarfile
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            for manifest in Path(learned_dir).glob("*/manifest.json"):
                for name in ("manifest.json", "decode.py"):
                    archive.add(manifest.parent / name, arcname=f"{manifest.parent.name}/{name}")
        return base64.b64encode(buffer.getvalue()).decode()

    def rescue(self, input_path, output_dir, expected=None, learned_dir=None):
        source = Path(input_path)
        data = source.read_bytes()
        if len(data) > MAX_INPUT:
            raise BenchError("This file exceeds the remote conversion byte limit.")
        self.wait_pristine()
        payload = {"name": source.name, "data_b64": base64.b64encode(data).decode(), "expected": expected}
        bundle = self._learned_bundle(learned_dir)
        if bundle:
            payload["learned_tar_b64"] = bundle
        reply = self._call("POST", "/rescue", payload, timeout=330)
        result, files = reply["result"], reply.get("files", {})
        destination = Path(output_dir)
        destination.mkdir(parents=True, exist_ok=True)
        names = set()
        for rendition in result.get("renditions", []):
            name = rendition["path"]
            if not re.fullmatch(r"[A-Za-z0-9._-]{1,120}", name) or name.startswith(".") or name in names or name not in files:
                raise BenchError("The workbench returned an unexpected artifact.")
            names.add(name)
            (destination / name).write_bytes(base64.b64decode(files[name]))
        result["mode"] = "sprite"
        return result

    def probe(self, name=None):
        observed = self._call("GET", "/probe", timeout=60)
        return {"name": self.workbench, "status": "observed", **{k: observed.get(k) for k in ("external_dns", "external_tcp", "gateway_http_status")}}

    def info(self):
        return self._call("GET", "/info", timeout=60)

    def shelves(self):
        state = self.health()
        return [{"name": self.workbench, "family": self.workbench.removeprefix("attic-shelf-"),
                 "status": "running" if state else "unknown"}]

    def checkpoint_list(self, name=None):
        records = self.info().get("checkpoints", [])
        return [{"id": r.get("id"), "created_at": r.get("create_time"), "comment": r.get("comment")}
                for r in records if isinstance(r, dict) and r.get("id")]

    def wake(self, name=None):
        state = self.health(timeout=60)
        if not state:
            raise BenchError("The workbench did not wake.")
        return {"name": self.workbench, "status": "woke", "pristine": state.get("pristine")}


class LiveClient:
    """Starts an "Open live" emulator session on the dos workbench (workbench/live_server.py)."""

    def __init__(self, url, door_path=DOOR):
        self.url = url.rstrip("/")
        self._door = Path(door_path).read_text(encoding="ascii").strip().encode()

    @classmethod
    def from_env(cls):
        url = os.environ.get("ATTIC_LIVE_URL")
        return cls(url) if url and DOOR.exists() else None

    def session(self, original: Path):
        body = json.dumps({"name": original.name, "data_b64": base64.b64encode(original.read_bytes()).decode()}).encode()
        ts = str(int(time.time()))
        request = Request(self.url + "/session", data=body, method="POST", headers={
            "Content-Type": "application/json", "X-Attic-Ts": ts, "X-Attic-Sig": _sign(self._door, ts, "POST", "/session", body)})
        try:
            with open_request(request, timeout=90) as response:
                data = json.loads(response.read(65536))
        except (HTTPError, URLError, OSError, ValueError):
            raise BenchError("The live workbench did not start a session.") from None
        return {"url": self.url + data["view_path"], "expires_in_s": data.get("expires_in_s"), "program": data.get("program"),
                "tools": data.get("tools"), "pristine_checkpoint": data.get("pristine_checkpoint")}
