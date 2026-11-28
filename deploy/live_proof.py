"""Live break tests (spec §12.3) against a deployed ATTIC. `make proof`.

ATTIC_URL=https://attic-home-xxxx.sprites.app ATTIC_OWNER=<token> python deploy/live_proof.py
Writes proof/live-<timestamp>.json (gitignored) and exits non-zero on any failure.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = os.environ.get("ATTIC_URL", "").rstrip("/")
OWNER = os.environ.get("ATTIC_OWNER", "")


def call(path, body=None, owner=False):
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if owner:
        headers["Authorization"] = f"Bearer {OWNER}"
    request = urllib.request.Request(BASE + path, json.dumps(body).encode() if body is not None else None, headers,
                                     method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, {}


def main():
    if not BASE:
        print("Set ATTIC_URL (and ATTIC_OWNER for owner checks).")
        return 2
    results = {}
    status, proof = call("/api/proof")
    checks = {c["id"]: c for c in proof.get("checks", [])}
    results["proof_reachable"] = status == 200
    results["workbench_egress_blocked"] = checks.get("network", {}).get("status") == "pass"
    results["no_secrets"] = all(checks.get(k, {}).get("status") == "pass" for k in ("keyscan_repo", "keyscan_data"))
    results["integrity"] = checks.get("integrity", {}).get("status") == "pass"
    results["connectors_live"] = checks.get("connectors", {}).get("status") == "pass"
    status, _ = call("/api/items?scope=owner")
    results["demo_cannot_list_owner"] = status == 401
    status, started = call("/api/demo/rescue", {"sample_id": "voicemail-broken"}, owner=bool(OWNER))
    if status == 200:
        deadline = time.time() + 240
        while time.time() < deadline:
            _, item = call(f"/api/items/{started['id']}")
            if item.get("state") in ("rescued", "partial", "could_not_rescue"):
                break
            time.sleep(3)
        results["sprite_rescue_rescued"] = item.get("state") == "rescued"
        results["sprite_rescue_ran_on_sprite"] = (item.get("decision") or {}) and "sprite" in json.dumps(item)
    out = Path("proof")
    out.mkdir(exist_ok=True)
    (out / f"live-{int(time.time())}.json").write_text(json.dumps({"base": BASE, "results": results}, indent=2))
    for name, ok in results.items():
        print(("PASS " if ok else "FAIL ") + name)
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
