import csv
import hashlib
import json
import logging
import os
import re
from pathlib import Path
from shutil import copyfile
from threading import Event, Lock, Thread
from uuid import uuid4

from . import policy
from .db import Ledger

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "corpus"
DATA = Path(os.environ.get("ATTIC_DATA_DIR", ROOT / ".attic")).resolve()
MAX_BOX_FILE = 12 * 1024 * 1024
LOG = logging.getLogger("attic")
TERMINAL = {"rescued", "partial", "could_not_rescue", "kept_as_is", "expanded"}
TEXT_KINDS = {"transcript", "migration"}
TEXT_MIMES = {"text/plain", "text/csv"}


def corpus_samples():
    path = CORPUS / "MANIFEST.csv"
    if not path.is_file():
        return {}
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            source = (CORPUS / row["file"]).resolve()
            if not source.is_relative_to(CORPUS.resolve()) or not source.is_file():
                continue
            result[row["id"]] = {
                "id": row["id"], "file": source, "name": source.name, "format": row["format"],
                "family": family_for(source.suffix.lower()),
                "description": row.get("description") or f"{row['format']} · {row.get('license', 'demo fixture')}",
                "expected": row.get("expected_text_or_hash") or None, "license": row.get("license"),
            }
    return result


def family_for(extension):
    if extension in {".wpd", ".wp5", ".wps", ".doc", ".cwk", ".rtf", ".wri", ".mcw"}:
        return "office-legacy"
    if extension in {".pcd", ".pict", ".pct", ".pcx", ".tga", ".iff", ".crw", ".nef", ".bmp", ".mac"}:
        return "image-legacy"
    if extension in {".amr", ".rm", ".ra", ".avi", ".dv", ".mid", ".wav", ".au", ".aiff"}:
        return "av-legacy"
    if extension in {".zip", ".sit", ".hqx", ".lzh", ".arj", ".cab", ".iso"}:
        return "archive-legacy"
    if extension in {".dbf", ".mdb", ".wk1", ".wk3"}:
        return "db-legacy"
    if extension in {".exe", ".com", ".img", ".ima"}:
        return "dos"
    return "unknown-lab"


def digest(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


class RescueService:
    def __init__(self, root=DATA):
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        self.root = root
        self.learned = root / "learned"
        self.learned.mkdir(exist_ok=True)
        self.ledger = Ledger(root / "attic.db")
        self.stop = Event()
        self.wake = Event()
        self.thread = None
        self.discovery_lock = Lock()
        self.discovery = None
        self.remote = None
        self.remote_config_error = False
        self.use_gateway = os.environ.get("ATTIC_GATEWAY", "auto") != "off"

    @property
    def mode(self):
        return "sprite" if self.remote else "local-fixtures"

    def launch(self):
        self.ledger.recover()
        self.stop.clear()
        try:
            from .clients.sprites import SpriteClient
            self.remote = SpriteClient.from_env()
            if self.remote is None:
                from .clients.bench import BenchClient
                self.remote = BenchClient.from_env()
        except Exception:
            self.remote = None
            self.remote_config_error = True
            LOG.warning("Remote workbench configuration did not pass validation")
        self.thread = Thread(target=self.loop, name="attic-queue", daemon=True)
        self.thread.start()

    def shutdown(self):
        self.stop.set()
        self.wake.set()
        if self.thread:
            self.thread.join(timeout=5)

    def notify(self):
        self.wake.set()

    def loop(self):
        while not self.stop.is_set():
            job = self.ledger.claim()
            if job:
                try:
                    self.process(job)
                except Exception:
                    LOG.exception("Unhandled failure while processing %s", job["id"])
                    self.ledger.progress(job["id"], "could_not_rescue", "ATTIC hit an internal error. The original is safe.")
            else:
                self.wake.wait(0.5)
                self.wake.clear()

    def drain(self, limit=200):
        """Process the queue synchronously (tests, eval)."""
        for _ in range(limit):
            job = self.ledger.claim(now=float("inf"))
            if not job:
                return
            self.process(job)

    # ---- connectors -----------------------------------------------------
    def get_discovery(self, refresh=False):
        if not self.use_gateway:
            return None
        with self.discovery_lock:
            if self.discovery is None or refresh:
                from .clients.gateway import discover
                self.discovery = discover(self.root / "attic.db")
            return self.discovery

    def jev(self):
        from .clients.jev import Jev
        discovery = self.get_discovery()
        return Jev.from_discovery(discovery) if discovery and discovery.status == "live" else None

    def connector(self, cls_name):
        from .clients import models
        discovery = self.get_discovery()
        if not discovery or discovery.status != "live":
            return None
        return getattr(models, cls_name).from_discovery(discovery)

    # ---- pipeline -------------------------------------------------------
    def _fetch_original(self, job, original):
        if job["source"] == "demo" and job["sample_id"]:
            sample = corpus_samples()[job["sample_id"]]
            if not original.exists():
                copyfile(sample["file"], original)
            return sample["expected"]
        if job["local_path"]:
            path = Path(job["local_path"]).resolve()
            if not path.is_relative_to(self.root.resolve()):
                raise ValueError("Child path escaped the data directory.")
            if not original.exists():
                copyfile(path, original)
            return None
        if not original.exists():
            from .clients.box import BoxClient
            candidate = original.with_suffix(original.suffix + ".part")
            BoxClient.from_discovery(self.get_discovery()).download(job["file_id"], candidate, max_bytes=MAX_BOX_FILE)
            candidate.replace(original)
        return None

    def _identify_and_triage(self, job, original):
        from workbench.identify import identify_file
        ident = identify_file(original)
        self.ledger.annotate(job["id"], magic_hex=ident["magic_hex"], mime=ident["mime"], family=ident["family"],
                             format=ident["format"], size=original.stat().st_size)
        agreement = f", file(1) says {ident['file_mime']}" if ident.get("file_mime") else ""
        self.ledger.progress(job["id"], "identified", f"Identified as {ident['format']} by {ident['basis']}{agreement}")
        triage = {"route": ident["family"], "basis": "signature"}
        jev = self.jev()
        if jev:
            try:
                answer = jev.triage(ident, job["name"])
                route = answer.get("route", {})
                triage.update(jev=answer)
                if route.get("p", 0) >= policy.ROUTE_MIN_CONFIDENCE and route.get("choice") not in (None, "skip"):
                    triage.update(route=route["choice"], basis="jev")
                priority = round(answer.get("priority", {}).get("p", 3))
                self.ledger.annotate(job["id"], priority=max(1, min(5, priority)))
                self.ledger.note(job["id"], f"Jev routed to {triage['route']} (p={route.get('p', 0):.2f})")
            except Exception as error:
                self.ledger.note(job["id"], f"Jev triage unavailable ({type(error).__name__}); routed by signature")
        return ident, triage

    def _rescue(self, job, original, attempt, expected, triage):
        os.environ["ATTIC_LEARNED_DIR"] = str(self.learned)
        if self.remote:
            self.ledger.note(job["id"], f"Waiting for {self.remote.workbench} to report its pristine checkpoint; "
                                        "it restores itself again after this job")
            if getattr(self.remote, "supports_learned", False):
                measured = self.remote.rescue(original, attempt, expected, learned_dir=self.learned)
            else:
                measured = self.remote.rescue(original, attempt, expected)
            measured.setdefault("mode", "sprite")
            return measured
        from workbench.runner import rescue_file
        if job["source"] != "demo" and not job["parent_id"] and os.environ.get("ATTIC_ALLOW_LOCAL_OWNER") != "1":
            raise ValueError("Owner files are only opened on an isolated Sprite workbench.")
        measured = rescue_file(original, attempt, expected, family_hint=triage["route"])
        measured["mode"] = "local-fixtures"
        return measured

    def _verdict(self, job, result):
        jev = self.jev()
        if not jev:
            return policy.decide(result["outcome"], None, "not_connected"), None, "not_connected"
        try:
            answer = jev.verdict(result["metrics"], result["family"], result["explanation"])
        except Exception as error:
            status = getattr(error, "status", None)
            if job["attempts"] < policy.JEV_MAX_ATTEMPTS and status in (429, 529, 503, None):
                raise JevRetry(policy.JEV_BACKOFF_S[min(job["attempts"], len(policy.JEV_BACKOFF_S)) - 1]) from None
            return policy.decide(result["outcome"], None, "failed"), None, "failed"
        return policy.decide(result["outcome"], answer, "answered"), answer, "answered"

    def process(self, job):
        item_id = job["id"]
        root = self.root / "items" / item_id
        root.mkdir(parents=True, exist_ok=True)
        original = root / "original" / job["name"]
        original.parent.mkdir(exist_ok=True)
        attempt = root / ("run-" + uuid4().hex[:12])
        attempt.mkdir()
        result = {
            "outcome": "could_not_rescue", "family": job["family"], "format": job["format"],
            "original_sha256": None, "metrics": {}, "renditions": [], "tools": {},
            "explanation": "The workbench could not complete this rescue. No fidelity claim was made.",
        }
        try:
            expected = self._fetch_original(job, original)
            original_sha = digest(original)
            result["original_sha256"] = original_sha
            self.ledger.annotate(item_id, sha256=original_sha)
            self.ledger.note(item_id, f"Original preserved · sha256 {original_sha[:12]}…")
            ident, triage = self._identify_and_triage(job, original)
            result.update(family=ident["family"], format=ident["format"], identification=ident, triage=triage)
            where = (f"on the isolated workbench {self.remote.workbench}" if self.remote
                     else "on the local fixture workbench (not isolated; demo files only)")
            self.ledger.progress(item_id, "rescuing", f"Running the {triage['route']} recipe {where}")
            measured = self._rescue(job, original, attempt, expected, triage)
            if measured.get("original_sha256") != original_sha or digest(original) != original_sha:
                raise ValueError("Original hash verification failed.")
            result.update(measured)
            result["renditions"] = self._collect(root, attempt, result.get("renditions", ()))
            if result["outcome"] not in TERMINAL:
                raise ValueError("Workbench returned an invalid verdict.")
            (outcome, note), answer, jev_status = self._verdict(job, result)
            result["decision"] = {"workbench_outcome": result["outcome"], "jev_status": jev_status, "jev": answer, "note": note}
            if note:
                result["explanation"] = f"{result['explanation']} {note}"
            result["outcome"] = outcome
        except JevRetry as retry:
            self.ledger.defer(item_id, retry.seconds, f"Jev is busy; retrying in {retry.seconds}s. Nothing is marked faithful without a verdict.")
            return
        except Exception as error:
            LOG.warning("Rescue %s failed (%s: %s)", item_id, type(error).__name__, error)
            result.update(outcome="could_not_rescue", metrics={}, renditions=[], tools={},
                          explanation="The workbench could not complete this rescue. The original is safe and unchanged.")
        self._write_sidecar(root, job, result, original)
        self.ledger.finish(item_id, result)
        self._after(job, result, root)
        self._deliver(job, result, root)

    def _collect(self, root, attempt, renditions):
        output = []
        for index, rendition in enumerate(renditions):
            path = Path(rendition["path"])
            path = (path if path.is_absolute() else attempt / path).resolve()
            if not path.is_relative_to(attempt.resolve()) or not path.is_file():
                raise ValueError("Workbench emitted an invalid rendition path.")
            if rendition.get("sha256") != digest(path):
                raise ValueError("Rendition hash verification failed.")
            data = {k: v for k, v in rendition.items() if k != "path"}
            data.update({"id": str(index), "name": path.name, "storage": path.relative_to(root).as_posix()})
            output.append(data)
        return output

    def _write_sidecar(self, root, job, result, original):
        sidecar = {
            "attic_version": "1.0",
            "original": {"name": job["name"], "sha256": result["original_sha256"],
                         "size": original.stat().st_size if original.is_file() else None, "box_file_id": job["file_id"]},
            "identification": result.get("identification"),
            "renditions": [{k: v for k, v in r.items() if k != "storage"} for r in result["renditions"]],
            "fidelity": result.get("metrics", {}),
            "decision": {**result.get("decision", {}), "outcome": result["outcome"]},
            "provenance": {"mode": result.get("mode"), "execution": result.get("execution"), "tools": result.get("tools")},
            "notes": "Metrics are computed by code. Any prose labelled 'explanation' may be AI-written.",
        }
        temporary = root / "attic.json.tmp"
        temporary.write_text(json.dumps(sidecar, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        temporary.replace(root / "attic.json")

    def _after(self, job, result, root):
        """Children, search index, shelf ledger. Failures here never change the outcome."""
        try:
            if result["outcome"] == "expanded":
                for rendition in result["renditions"]:
                    if rendition.get("kind") != "child":
                        continue
                    name = re.sub(r"^child-\d+-", "", rendition["name"])
                    self.ledger.enqueue(uuid4().hex, name, job["source"], family_for(Path(name).suffix.lower()),
                                        "Pending identification", parent_id=job["id"],
                                        local_path=str(root / rendition["storage"]), priority=job["priority"],
                                        box_root=job.get("box_root"))
                self.notify()
            text = self._text_of(root, result)
            if text:
                self.ledger.index(job["id"], job["source"], job["name"], text)
                pinecone = self.connector("Pinecone")
                if pinecone:
                    from .clients.models import chunks
                    namespace = "demo" if job["source"] == "demo" else "family-owner"
                    pinecone.upsert(namespace, [{"_id": f"{job['id']}-{i}", "chunk_text": c, "item_id": job["id"],
                                                 "family": result["family"], "original_name": job["name"]}
                                                for i, c in enumerate(chunks(text))])
            if result["outcome"] in ("rescued", "partial", "expanded") and result.get("tools"):
                execution = result.get("execution") or {}
                self.ledger.shelve(execution.get("sprite", "local-workbench"), result["family"], result.get("mode", "local-fixtures"),
                                   result["tools"], checkpoint_id=execution.get("checkpoint"))
        except Exception as error:
            LOG.warning("Post-rescue step for %s failed (%s)", job["id"], type(error).__name__)

    def _deliver(self, job, result, root):
        """Upload the original copy, renditions and sidecar to Box under ATTIC — Rescued/<source>/<name>/."""
        if job["source"] != "box" or result["outcome"] == "could_not_rescue":
            return
        from .clients import box
        try:
            client = box.BoxClient.from_discovery(self.get_discovery())
            folder = box.ensure_folder(client, "0", box.RESCUED_ROOT)
            folder = box.ensure_folder(client, folder, job.get("box_root") or "Box intake")
            folder = box.ensure_folder(client, folder, job["name"])
            delivered = {}
            files = [(root / "original" / job["name"], job["name"])]
            files += [(root / r["storage"], r["name"]) for r in result["renditions"] if r.get("kind") != "child"]
            files.append((root / "attic.json", "attic.json"))
            for path, name in files:
                delivered[name] = box.upload(client, folder, name, path.read_bytes())
            result["delivery"] = {"box_folder_id": folder, "files": delivered}
            self.ledger.update_result(job["id"], result)
            self.ledger.note(job["id"], f"Delivered {len(delivered)} files to Box: {box.RESCUED_ROOT}/{job.get('box_root') or 'Box intake'}/{job['name']}/")
        except Exception as error:
            self.ledger.note(job["id"], f"Box delivery did not finish ({type(error).__name__}: {error}); the rescue itself is unaffected")

    @staticmethod
    def _text_of(root, result):
        for rendition in result["renditions"]:
            if rendition.get("mime") in TEXT_MIMES and rendition.get("kind") in TEXT_KINDS:
                path = root / rendition["storage"]
                if path.stat().st_size <= 1_000_000:
                    return path.read_text(encoding="utf-8", errors="replace")
        return None


class JevRetry(Exception):
    def __init__(self, seconds):
        super().__init__(seconds)
        self.seconds = seconds


def safe_name(name):
    name = str(name).replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip(" .")[:180]
    if not name:
        return "original.bin"
    if name.split(".", 1)[0].upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        name = "_" + name
    return name
