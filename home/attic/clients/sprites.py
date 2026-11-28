"""Restricted Sprites management and one-job-at-a-time remote conversion."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
from tempfile import TemporaryDirectory
from threading import RLock
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request
from uuid import uuid4

from .gateway import API_ORIGIN, open_request


_SHELF = re.compile(r"attic-shelf-[a-z0-9]+(?:-[a-z0-9]+)*")
_CHECKPOINT = re.compile(r"[A-Za-z0-9_-]{1,100}")
_ARTIFACT = re.compile(r"[A-Za-z0-9._-]{1,120}")
_CHECKPOINT_COMMENT = re.compile(r"[A-Za-z0-9 :|,@._/+-]{1,200}")
_REMOTE_REPO = "/home/sprite/attic"
_STATE_DIR = Path.home() / ".attic"
_MAX_INPUT = 12 * 1024 * 1024
_MAX_RESULT = 1024 * 1024
_MAX_OUTPUT = 32 * 1024 * 1024
_LOCK = RLock()

# All arguments are fixed or generated locally. The expected text stays out
# of URL query parameters and is read from the same ephemeral job directory.
_RUNNER = """
import json, runpy, sys
from pathlib import Path
args = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
sys.argv = ['workbench.runner', args['input'], args['output']]
if args['expected'] is not None:
    sys.argv += ['--expected', args['expected']]
runpy.run_module('workbench.runner', run_name='__main__')
"""

_PROBE = """
import json, socket, urllib.error, urllib.request
socket.setdefaulttimeout(3)
try:
    addresses = socket.getaddrinfo('example.com', 443)
    external_dns = bool(addresses)
except OSError:
    external_dns = False
try:
    with socket.create_connection(('example.com', 443), timeout=3):
        external_tcp = True
except OSError:
    external_tcp = False
gateway_status = None
try:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open('https://api.sprites.dev/v1/gateway/list', timeout=4) as response:
        gateway_status = response.status
except urllib.error.HTTPError as error:
    gateway_status = error.code
except OSError:
    pass
print(json.dumps({'external_dns': external_dns, 'external_tcp': external_tcp,
                  'gateway_http_status': gateway_status}))
"""


class SpriteError(RuntimeError):
    pass


def _name(name):
    if not isinstance(name, str) or len(name) > 63 or not _SHELF.fullmatch(name):
        raise SpriteError("Invalid ATTIC workbench Sprite name.")
    return name


def _checkpoint(value):
    if not isinstance(value, str) or not _CHECKPOINT.fullmatch(value):
        raise SpriteError("Set an explicit ATTIC pristine checkpoint ID before remote conversion.")
    return value


def _token_path():
    return Path(os.environ.get("ATTIC_SPRITES_TOKEN_FILE", _STATE_DIR / "sprites_token"))


def _token_from_file(path):
    try:
        # O_NOFOLLOW closes the symlink swap window on the Linux deployment.
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except FileNotFoundError:
        raise
    except OSError:
        raise SpriteError("Could not open the restricted Sprites token file.") from None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise SpriteError("The Sprites credential path must be a regular file.")
        if os.name == "posix" and (
            stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != os.geteuid()
        ):
            raise SpriteError("The Sprites token file must be owned by the service user with mode 0600.")
        raw = stream.read(2049).strip()
    if not re.fullmatch(rb"[!-~]{1,2048}", raw):
        raise SpriteError("The restricted Sprites token file is empty or invalid.")
    return raw.decode("ascii")


@contextmanager
def _workbench_lock(token_path):
    """Serialize restores both in the app process and across processes on Home."""
    with _LOCK:
        if os.name != "posix":
            yield
            return
        import fcntl
        lock_path = token_path.parent / "workbench.lock"
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "rb+") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            yield


def _read(response, maximum):
    payload = response.read(maximum + 1)
    if len(payload) > maximum:
        raise SpriteError("The Sprite response exceeded its byte limit.")
    return payload


def _json(payload):
    try:
        return json.loads(payload)
    except (ValueError, RecursionError):
        raise SpriteError("The Sprite returned unreadable JSON.") from None


def _result_artifacts(result, remote_output, checkpoint_id, workbench):
    if not isinstance(result, dict) or not isinstance(result.get("artifacts"), list):
        raise SpriteError("The workbench did not return a valid rescue result.")
    if len(result["artifacts"]) > 12:
        raise SpriteError("The workbench returned too many artifacts.")
    artifact_names = set()
    for artifact in result["artifacts"]:
        path = artifact.get("path") if isinstance(artifact, dict) else None
        if not isinstance(path, str):
            raise SpriteError("The workbench returned an invalid artifact path.")
        relative = PurePosixPath(path)
        name = relative.name
        if (
            relative.parent != remote_output or not _ARTIFACT.fullmatch(name)
            or name.startswith(".") or name == "attic.json" or name in artifact_names
        ):
            raise SpriteError("The workbench returned an unexpected artifact path.")
        artifact_names.add(name)
        artifact["path"] = name
    result["execution"] = {"kind": "fly-sprite", "sprite": workbench, "checkpoint": checkpoint_id}
    return result


class SpriteClient:
    def __init__(self, token_path=None):
        self._token_path = Path(token_path) if token_path is not None else _token_path()
        try:
            self._token = _token_from_file(self._token_path)
        except FileNotFoundError:
            raise SpriteError("The restricted Sprites token file is missing.") from None
        self.workbench = _name(os.environ.get("ATTIC_SPRITE_WORKBENCH", "attic-shelf-general"))
        self.checkpoint = os.environ.get("ATTIC_SPRITE_CHECKPOINT")

    @classmethod
    def from_env(cls):
        path = _token_path()
        if not os.path.lexists(path):
            return None
        return cls(path)

    def _request(self, method, path, *, query=None, data=None, maximum=1024 * 1024, timeout=20):
        url = f"{API_ORIGIN}/v1{path}"
        if query:
            url += "?" + urlencode(query)
        headers = {"Authorization": f"Bearer {self._token}"}
        if data is not None:
            headers["Content-Type"] = "application/octet-stream"
        try:
            with open_request(Request(url, data=data, headers=headers, method=method), timeout=timeout) as response:
                return _read(response, maximum)
        except HTTPError as exc:
            raise SpriteError(f"Sprites API returned HTTP {exc.code}.") from None
        except (URLError, OSError):
            raise SpriteError("The Sprites API request timed out or was unavailable.") from None

    def _exec(self, name, command, *, repo_dir=None, timeout=25):
        query = [("cmd", str(arg)) for arg in command]
        if repo_dir:
            query.append(("dir", repo_dir))
        payload = self._request("POST", f"/sprites/{_name(name)}/exec", query=query, timeout=timeout)
        if len(payload) < 2 or payload[-2] != 3:
            raise SpriteError("Remote execution ended without a Sprite exit frame.")
        if payload[-1]:
            raise SpriteError(f"Remote execution exited with code {payload[-1]}.")
        return payload[:-2]

    def _restore(self, name, checkpoint_id):
        payload = self._request(
            "POST", f"/sprites/{_name(name)}/checkpoints/{_checkpoint(checkpoint_id)}/restore", timeout=100
        )
        events = [_json(line) for line in payload.splitlines() if line.strip()]
        event_types = [event.get("type") for event in events if isinstance(event, dict)]
        terminal = [kind for kind in event_types if kind in {"error", "complete"}]
        if terminal != ["complete"]:
            raise SpriteError("Fly did not confirm that the workbench checkpoint restored.")

    def _policy(self, name):
        result = _json(self._request("GET", f"/sprites/{_name(name)}/policy/network"))
        rules = result.get("rules") if isinstance(result, dict) else None
        if not isinstance(rules, list) or any(not isinstance(rule, dict) for rule in rules):
            raise SpriteError("Fly did not return a readable workbench network policy.")
        return rules

    def _verify_isolation(self, name):
        rules = self._policy(name)
        if not rules or not any(rule.get("domain") == "*" for rule in rules) or any(
            rule.get("action") != "deny" or rule.get("include") for rule in rules
        ):
            raise SpriteError("Remote conversion requires a workbench with deny-all egress.")

    def shelves(self):
        query = {"prefix": "attic-shelf-", "max_results": 100}
        result = []
        for _ in range(5):
            payload = _json(self._request("GET", "/sprites", query=query))
            if not isinstance(payload, dict) or not isinstance(payload.get("sprites"), list):
                raise SpriteError("Fly returned an unreadable Sprite list.")
            for sprite in payload["sprites"]:
                name = sprite.get("name", "") if isinstance(sprite, dict) else ""
                if not isinstance(name, str) or not _SHELF.fullmatch(name):
                    continue
                status = sprite.get("status")
                result.append({
                    "name": name, "family": name.removeprefix("attic-shelf-"),
                    "status": status if status in ("cold", "warm", "running") else "unknown",
                })
            if not payload.get("has_more"):
                return result
            continuation = payload.get("next_continuation_token")
            if not isinstance(continuation, str) or not continuation or continuation == query.get("continuation_token"):
                break
            query["continuation_token"] = continuation
        raise SpriteError("Fly Sprite listing exceeded its pagination budget.")

    def checkpoint_list(self, name):
        payload = _json(self._request("GET", f"/sprites/{_name(name)}/checkpoints"))
        if not isinstance(payload, list):
            raise SpriteError("Fly returned an unreadable checkpoint list.")
        checkpoints = []
        for record in payload:
            if not isinstance(record, dict) or not _CHECKPOINT.fullmatch(str(record.get("id", ""))):
                continue
            comment = record.get("comment")
            if not isinstance(comment, str) or not _CHECKPOINT_COMMENT.fullmatch(comment):
                comment = None
            created = record.get("create_time")
            if isinstance(created, str):
                try:
                    datetime.fromisoformat(created.replace("Z", "+00:00"))
                except ValueError:
                    created = None
            else:
                created = None
            checkpoints.append({
                "id": record["id"], "created_at": created, "comment": comment,
                "recipe_sha256": comment.split("sha256:", 1)[-1] if comment and "sha256:" in comment else None,
                "health": "mount_failed" if record.get("health") == "mount_failed" else "reported",
            })
        return checkpoints

    def probe(self, name):
        name = _name(name)
        observed_at = datetime.now(timezone.utc).isoformat()
        # Proof exposes policy categories and no private allowlisted hostnames.
        policy = self._policy(name)
        payload = self._exec(name, ["python3", "-c", _PROBE])
        if not payload.startswith(b"\x01"):
            raise SpriteError("The workbench did not return probe observations.")
        observation = _json(payload[1:])
        if not isinstance(observation, dict):
            raise SpriteError("The workbench returned unreadable probe observations.")
        return {
            "name": name,
            "checked_at": observed_at,
            "status": "observed",
            "external_dns": observation.get("external_dns") is True,
            "external_tcp": observation.get("external_tcp") is True,
            "gateway_http_status": (
                observation["gateway_http_status"]
                if type(observation.get("gateway_http_status")) is int else None
            ),
            "policy": [
                {"domain": rule["domain"], "action": rule["action"]}
                for rule in policy
                if rule.get("domain") in ("*", "api.sprites.dev")
                and rule.get("action") in ("deny", "allow")
            ],
            "other_policy_rules": sum(
                rule.get("domain") not in ("*", "api.sprites.dev") for rule in policy
            ),
        }

    def wake(self, name):
        name = _name(name)
        with _workbench_lock(self._token_path):
            self._exec(name, ["true"])
        return {"name": name, "status": "woke", "checked_at": datetime.now(timezone.utc).isoformat()}

    def rescue(self, input_path, output_dir, expected=None):
        name = self.workbench
        checkpoint_id = _checkpoint(self.checkpoint)
        source = Path(input_path)
        with source.open("rb") as handle:
            source_data = handle.read(_MAX_INPUT + 1)
        if len(source_data) > _MAX_INPUT:
            raise SpriteError("This file exceeds the remote conversion byte limit.")
        ext = source.suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,10}", ext):
            ext = ".bin"
        # /tmp is outside the checkpointed overlay (verified live), so jobs live in ~/jobs.
        job = PurePosixPath(f"/home/sprite/jobs/attic-{uuid4().hex}")
        remote_input = str(job / f"original{ext}")
        remote_output = job / "output"
        controls = json.dumps({
            "input": remote_input, "output": str(remote_output), "expected": expected,
        }, ensure_ascii=True).encode("ascii")
        if len(controls) > _MAX_RESULT:
            raise SpriteError("The remote verification reference is too large.")

        destination = Path(output_dir)
        destination.mkdir(parents=True, exist_ok=True)
        with _workbench_lock(self._token_path), TemporaryDirectory(dir=destination) as temporary:
            staging = Path(temporary)
            self._verify_isolation(name)
            self._restore(name, checkpoint_id)
            try:
                self._exec(name, ["mkdir", "-p", "-m", "0700", str(job)])
                for path, data in [(remote_input, source_data), (str(job / "request.json"), controls)]:
                    self._request(
                        "PUT", f"/sprites/{name}/fs/write", query={"path": path, "mode": "0600", "workingDir": "/home/sprite"}, data=data
                    )
                self._exec(name, ["python3", "-c", _RUNNER, str(job / "request.json")],
                           repo_dir=_REMOTE_REPO, timeout=180)
                outcome = _json(self._request(
                    "GET", f"/sprites/{name}/fs/read",
                    query={"path": str(remote_output / "attic.json"), "workingDir": "/home/sprite"}, maximum=_MAX_RESULT,
                ))
                result = _result_artifacts(outcome, remote_output, checkpoint_id, name)
                remaining = _MAX_OUTPUT
                for artifact in result["artifacts"]:
                    filename = artifact["path"]
                    data = self._request(
                        "GET", f"/sprites/{name}/fs/read",
                        query={"path": str(remote_output / filename), "workingDir": "/home/sprite"}, maximum=remaining,
                    )
                    remaining -= len(data)
                    (staging / filename).write_bytes(data)
                    artifact["path"] = str(destination / filename)
            finally:
                self._restore(name, checkpoint_id)

            (staging / "attic.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            for file in staging.iterdir():
                file.replace(destination / file.name)
        return result

