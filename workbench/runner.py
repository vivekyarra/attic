"""Workbench entry point: identify a file, run its family recipe, measure, and report.

python3 -m workbench.runner <input> <output_dir> [--expected TEXT_OR_HASH]
writes <output_dir>/attic.json and the renditions it lists.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

from .common import ConversionError, MAX_FILE_BYTES, Workbench
from .identify import identify_file

RECIPES = {
    "office-legacy": ("workbench.office", "rescue_office"),
    "image-legacy": ("workbench.image", "rescue_image"),
    "av-legacy": ("workbench.av", "rescue_av"),
    "db-legacy": ("workbench.db", "rescue_db"),
    "archive-legacy": ("workbench.archive", "rescue_archive"),
}
KEPT = {"DOS / Windows executable", "DOS program (.COM)"}
OUTCOMES = {"rescued", "partial", "could_not_rescue", "kept_as_is", "expanded"}


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def learned_root() -> Path | None:
    value = os.environ.get("ATTIC_LEARNED_DIR")
    if value:
        return Path(value)
    default = Path("/home/sprite/learned")
    return default if default.is_dir() else None


def rescue_file(input_path, output_dir, expected: str | None = None, family_hint: str | None = None) -> dict:
    source = Path(input_path).resolve(strict=True)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    if source.stat().st_size > MAX_FILE_BYTES:
        raise ConversionError("The file exceeds the workbench size limit.")
    before = sha256(source)
    ident = identify_file(source)
    family = ident["family"] if ident["family"] != "unknown-lab" or not family_hint else family_hint
    result = {
        "outcome": "could_not_rescue", "family": family, "format": ident["format"],
        "original_sha256": before, "identification": ident, "metrics": {}, "renditions": [],
        "tools": {}, "attempts": [], "explanation": "",
    }
    with tempfile.TemporaryDirectory(prefix="attic-scratch-") as scratch:
        bench = Workbench(Path(scratch))
        try:
            if ident["format"] in KEPT:
                outcome, renditions, metrics, explanation = (
                    "kept_as_is", [], {}, "This is a program, not a document. The original is preserved byte-for-byte; open it live on the DOS workbench to see it run.")
            elif family in RECIPES:
                module_name, function = RECIPES[family]
                module = __import__(module_name, fromlist=[function])
                outcome, renditions, metrics, explanation = getattr(module, function)(source, out, ident["format"], expected, bench)
            else:
                from .learned import rescue_learned
                outcome, renditions, metrics, explanation = rescue_learned(
                    source, out, ident["magic_hex"], learned_root(), expected, bench)
                result["family"] = family = "unknown-lab"
        except ConversionError as exc:
            outcome, renditions, metrics, explanation = "could_not_rescue", [], {}, str(exc)
        result["attempts"] = bench.log
        result["tools"] = {tool["name"]: tool["version"] for tool in bench.tools}
    if outcome not in OUTCOMES:
        raise RuntimeError(f"recipe returned unknown outcome {outcome!r}")
    if sha256(source) != before:
        raise RuntimeError("The original changed during rescue.")
    listed = []
    for path, kind, mime in renditions:
        path = Path(path)
        listed.append({"path": path.name, "kind": kind, "mime": mime, "sha256": sha256(path), "size": path.stat().st_size})
    result.update(outcome=outcome, renditions=listed, metrics=metrics, explanation=explanation)
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input")
    parser.add_argument("output")
    parser.add_argument("--expected")
    args = parser.parse_args(argv)
    out = Path(args.output)
    try:
        result = rescue_file(args.input, out, args.expected)
    except Exception as exc:  # report, never crash silently
        out.mkdir(parents=True, exist_ok=True)
        result = {"outcome": "could_not_rescue", "renditions": [], "metrics": {}, "tools": {},
                  "explanation": f"The workbench stopped: {type(exc).__name__}."}
    # Absolute paths for the Sprites client, which only accepts files directly under <output>.
    result["artifacts"] = [{**r, "path": (out / r["path"]).as_posix()} for r in result.get("renditions", [])]
    (out / "attic.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"outcome": result["outcome"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
