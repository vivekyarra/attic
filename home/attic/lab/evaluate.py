"""Deterministic evaluation of an agent-written decoder, then an optional Jev opinion."""

from pathlib import Path

from workbench.common import ConversionError
from workbench.learned import run_decoder, text_quality

from .. import policy


def evaluate(decoder_dir: Path, samples: list[Path], scratch: Path, jev=None):
    results, passed = [], 0
    for index, sample in enumerate(samples):
        out = scratch / f"eval-{index}"
        out.mkdir(parents=True, exist_ok=True)
        try:
            text = run_decoder(decoder_dir, sample, out)
            quality = text_quality(text)
            ok = policy.lab_passes(quality)
            results.append({"sample": sample.name, "ok": ok, **quality, "preview": text[:400]})
            passed += ok
        except ConversionError as exc:
            results.append({"sample": sample.name, "ok": False, "error": str(exc)})
    summary = {"samples": len(samples), "passed": passed, "all_passed": passed == len(samples) and passed > 0,
               "thresholds": {"printable": policy.LAB_MIN_PRINTABLE, "word_shaped": policy.LAB_MIN_WORD_SHAPED,
                              "common_words": policy.LAB_MIN_COMMON_WORDS}}
    verdict = None
    if jev and summary["all_passed"]:
        try:
            verdict = jev.ask({"decoded_previews": [r.get("preview") for r in results], "metrics": results}, {
                "is_meaningful_content": ("noul", "Is the decoded output meaningful human content?"),
                "is_complete": ("score", "How complete does the decoding look, 1 to 5?"),
            })
        except Exception as exc:
            verdict = {"unavailable": type(exc).__name__}
    return summary, results, verdict
