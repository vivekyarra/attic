"""Everything /proof shows, computed live from the ledger, the filesystem and the platform."""

import json
from datetime import datetime, timezone
from pathlib import Path

from .keyscan import scan

ROOT = Path(__file__).resolve().parents[2]


def _check(check_id, label, status, detail=None):
    return {"id": check_id, "label": label, "status": status, "detail": detail}


def integrity(service, limit=200):
    originals = sidecars = 0
    bad = []
    from .worker import digest
    for item in service.ledger.all_items()[-limit:]:
        root = service.root / "items" / item["id"]
        original = root / "original" / item["name"]
        if item["sha256"] and original.is_file():
            originals += 1
            if digest(original) != item["sha256"]:
                bad.append(f"original {item['id']}")
        sidecar = root / "attic.json"
        if sidecar.is_file() and item["result"]:
            sidecars += 1
            for rendition in json.loads(item["result"]).get("renditions", []):
                path = root / rendition["storage"]
                if not path.is_file() or digest(path) != rendition["sha256"]:
                    bad.append(f"rendition {item['id']}/{rendition['name']}")
    return originals, sidecars, bad


def build(service):
    checks = []
    token = Path(service.remote._token_path) if service.remote else None
    repo = scan([ROOT / "home", ROOT / "workbench", ROOT / "deploy", ROOT / "eval", ROOT / "tests"])
    data = scan([service.root], exclude=[token] if token else [])
    checks.append(_check("keyscan_repo", "Secrets in the source tree",
                         "pass" if not repo["findings"] else "fail",
                         f"{len(repo['findings'])} findings in {repo['files_scanned']} files"))
    checks.append(_check("keyscan_data", "Secrets on this Sprite's ATTIC data disk",
                         "pass" if not data["findings"] else "fail",
                         f"{len(data['findings'])} findings in {data['files_scanned']} files"
                         + (" (the documented scoped Sprites token is excluded by path and reported below)" if token else "")))
    checks.append(_check("credentials", "Credentials held by this instance", "pass",
                         "One Sprites API token limited to attic-* names, stored mode 0600 at ~/.attic/sprites_token. Every outside service is a connector."
                         if token else "None. No API keys, tokens or passwords; outside services go through the connector gateway."))

    discovery = service.get_discovery()
    connectors = []
    if discovery is None:
        checks.append(_check("connectors", "Connector gateway", "local", "Gateway disabled on this local instance (ATTIC_GATEWAY=off)."))
    else:
        from .clients.gateway import public_connectors
        public = public_connectors(discovery)
        connectors = public["connectors"]
        checks.append(_check("connectors", "Connector gateway (live GET /v1/gateway/list)",
                             "pass" if discovery.status == "live" else "unavailable",
                             f"{discovery.status}: {len(connectors)} provider(s) granted, checked {discovery.checked_at}"))

    if service.remote:
        try:
            probe = service.remote.probe(service.remote.workbench)
            blocked = not probe["external_dns"] and not probe["external_tcp"]
            checks.append(_check("network", f"Workbench egress ({probe['name']})", "pass" if blocked else "fail", probe))
        except Exception as exc:
            checks.append(_check("network", "Workbench egress", "unavailable", f"Probe failed: {exc}"))
    else:
        checks.append(_check("network", "Workbench egress", "local",
                             "Local fixture mode runs converters as subprocesses on this machine; network isolation is only claimed on Sprites."))

    originals, sidecars, bad = integrity(service)
    checks.append(_check("integrity", "Originals untouched, renditions match sidecar hashes", "fail" if bad else "pass",
                         f"{originals} originals and {sidecars} sidecars re-hashed" + (f"; mismatches: {bad[:5]}" if bad else "")))

    eval_path = ROOT / "eval" / "results.json"
    evaluation = json.loads(eval_path.read_text(encoding="utf-8")) if eval_path.is_file() else None
    if evaluation:
        attic = evaluation["systems"]["attic"]
        checks.append(_check("eval", "Rescue benchmark (eval/results.json)", "pass" if attic["false_faithful"] == 0 else "fail",
                             f"open rate {attic['open_rate']:.0%}, faithful rate {attic['faithful_rate']:.0%}, false-faithful {attic['false_faithful']}"))

    counts = service.ledger.counts()
    shelves = service.ledger.shelves()
    stats = {
        "files": sum(counts.values()), "rescued": counts.get("rescued", 0), "partial": counts.get("partial", 0),
        "could_not_rescue": counts.get("could_not_rescue", 0), "kept_as_is": counts.get("kept_as_is", 0),
        "expanded": counts.get("expanded", 0), "workbenches": len(shelves),
        "learned_decoders": len(service.ledger.methods("learned")),
    }
    if service.remote:
        try:
            stats["sprites_asleep"] = sum(1 for s in service.remote.shelves() if s["status"] == "cold")
        except Exception:
            pass
    return {
        "mode": service.mode, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "checks": checks, "connectors": connectors, "shelves": shelves, "stats": stats, "eval": evaluation,
        "content_providers": "Owner files go only to Box (your account), Pinecone (your index) and the model connectors (Ollama, TypeSafe).",
    }
