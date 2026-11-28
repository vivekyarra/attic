"""Promotion: one human click moves a passing decoder onto the shelf and re-queues matching items."""

import json
import shutil
from pathlib import Path


def promote(service, run, decided_by="owner"):
    learned = service.learned
    key = f"lab-{run['magic_hex'][:16]}"
    target = learned / key
    version = 1
    if target.exists():
        old = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
        version = int(old.get("version", 1)) + 1
        shutil.rmtree(target)
    target.mkdir(parents=True)
    source = service.root / "lab" / run["id"] / "workspace" / "decode.py"
    shutil.copyfile(source, target / "decode.py")
    format_name = f"Learned format {run['magic_hex'][:16]}"
    (target / "manifest.json").write_text(json.dumps({
        "key": key, "format": format_name, "magic_hex": run["magic_hex"], "version": version, "lab_run": run["id"],
    }, indent=2), encoding="utf-8")
    service.ledger.add_method("unknown-lab", f"{key}-v{version}", "decode.py", "learned", decided_by, run["magic_hex"])
    service.ledger.shelve("local-workbench" if not service.remote else service.remote.workbench, "unknown-lab",
                          service.mode, {f"learned:{key}": f"v{version} (Unknown Lab, human-promoted)"},
                          comment=f"learned: {format_name} decoder v{version}", rescued=False)
    requeued = []
    for item in service.ledger.all_items():
        if item["state"] == "could_not_rescue" and (item["magic_hex"] or "").startswith(run["magic_hex"]):
            service.ledger.requeue(item["id"], f"The shelf learned a new decoder ({key} v{version}); trying again")
            requeued.append(item["id"])
    service.ledger.lab_update(run["id"], status="promoted", human_decision=f"promoted by {decided_by}")
    service.ledger.lab_append(run["id"], f"Promoted as {key} v{version}; re-queued {len(requeued)} item(s)")
    service.notify()
    return {"key": key, "version": version, "requeued": requeued}
