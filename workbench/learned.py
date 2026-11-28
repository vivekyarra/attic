"""Decoders the Unknown Lab wrote and a human promoted onto the shelf.

Contract for a learned decoder directory:
  manifest.json  {"key": str, "format": str, "magic_hex": hex prefix, "version": int}
  decode.py      python3 decode.py <input> <outdir>  → writes <outdir>/decoded.txt (UTF-8)
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from .common import ConversionError, MAX_TEXT_BYTES, Workbench

COMMON_WORDS = set("""
a about after again all also an and any are as at back be because been before being but by can come could
day dear did do down each even every first for from get give go good great had has have he her here him his
home how i if in into is it its just know last let like little long look love made make many may me more most
much must my never new no not now of off old on one only or other our out over own people said same say see
she should so some still such take than that the their them then there these they thing think this those
through time to too two up us very was way we well were what when where which while who will with work would
year years you your
""".split())


def manifests(root: Path):
    if not root or not root.is_dir():
        return
    for manifest in sorted(root.glob("*/manifest.json")):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and re.fullmatch(r"[0-9a-f]{2,128}", str(data.get("magic_hex", ""))):
            yield manifest.parent, data


def match(root: Path | None, magic_hex: str):
    for folder, data in manifests(root) if root else ():
        if magic_hex.startswith(data["magic_hex"]):
            return folder, data
    return None


def text_quality(text: str) -> dict:
    words = re.findall(r"[A-Za-z']+", text)
    tokens = text.split()
    common = sum(1 for w in words if w.lower() in COMMON_WORDS)
    printable = sum(1 for c in text if c.isprintable() or c in "\n\t")
    return {
        "characters": len(text),
        "printable_ratio": round(printable / max(1, len(text)), 4),
        "word_shaped_ratio": round(len(words) / max(1, len(tokens)), 4),
        "common_word_ratio": round(common / max(1, len(words)), 4),
    }


def run_decoder(folder: Path, source: Path, out: Path, timeout: int = 60) -> str:
    """Run a decoder in an isolated interpreter with a minimal environment."""
    work = out / "decoder-run"
    work.mkdir(exist_ok=True)
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1", "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
    try:
        subprocess.run([sys.executable, "-I", str(folder / "decode.py"), str(source), str(work)],
                       cwd=work, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, check=True)
    except subprocess.TimeoutExpired:
        raise ConversionError("The learned decoder exceeded its time limit.") from None
    except (OSError, subprocess.CalledProcessError):
        raise ConversionError("The learned decoder failed on this file.") from None
    decoded = work / "decoded.txt"
    if not decoded.is_file() or decoded.stat().st_size > MAX_TEXT_BYTES:
        raise ConversionError("The learned decoder produced no bounded text.")
    try:
        return decoded.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise ConversionError("The learned decoder produced invalid UTF-8.") from None


def rescue_learned(source: Path, out: Path, magic_hex: str, root: Path | None, expected: str | None, bench: Workbench) -> tuple:
    found = match(root, magic_hex)
    if not found:
        raise ConversionError("No tool or learned decoder on the shelf recognizes this format. It can go to the Unknown Lab.")
    folder, manifest = found
    bench.record(f"learned:{manifest.get('key')}", f"v{manifest.get('version', 1)} (Unknown Lab, human-promoted)")
    text = run_decoder(folder, source, out)
    target = out / "decoded.txt"
    target.write_text(text, encoding="utf-8")
    metrics = {**text_quality(text), "decoder": manifest.get("key"), "decoder_version": manifest.get("version", 1)}
    if expected is not None:
        from .office import normalize
        metrics["text_match"] = normalize(text) == normalize(expected)
        metrics["reference_basis"] = "author-supplied fixture text"
    if metrics.get("text_match"):
        return "rescued", [(target, "migration", "text/plain")], metrics, "A decoder learned by the Unknown Lab recovered text that matches the reference."
    return "partial", [(target, "migration", "text/plain")], metrics, "A learned decoder recovered text. No reference was available to prove nothing was lost."
