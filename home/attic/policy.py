"""Every deterministic threshold ATTIC uses, in one place. LLMs never decide outcomes."""

ROUTE_MIN_CONFIDENCE = 0.6
PROGRAM_PERSONAL_MAX = 0.3
FAITHFUL_RESCUED = 0.8
FAITHFUL_PARTIAL = 0.5
NEEDS_EMULATION = 0.6
JEV_MAX_ATTEMPTS = 3
JEV_BACKOFF_S = (15, 60, 240)

LAB_MIN_PRINTABLE = 0.98
LAB_MIN_WORD_SHAPED = 0.6
LAB_MIN_COMMON_WORDS = 0.15
LAB_MEANINGFUL = 0.7
LAB_TIMEOUT_S = 20 * 60

DEMO_PER_MINUTE = 1
DEMO_PER_HOUR = 30


def decide(workbench_outcome, jev, jev_status):
    """Combine the workbench's measured outcome with Jev's verdict.

    workbench_outcome is what the deterministic checks support. Jev can only
    lower it, never raise it. jev_status is 'answered', 'not_connected' or 'failed'.
    Returns (outcome, note).
    """
    if workbench_outcome != "rescued":
        return workbench_outcome, None
    if jev_status == "not_connected":
        return "rescued", "Jev is not connected on this instance; the outcome rests on the measured checks alone."
    if jev_status != "answered":
        return "partial", "Measured checks passed, but no Jev verdict was recorded, so ATTIC does not call this faithful."
    faithful = jev.get("faithful", {}).get("p", 0)
    if faithful >= FAITHFUL_RESCUED and jev.get("needs_emulation", {}).get("p", 0) < NEEDS_EMULATION:
        return "rescued", None
    if faithful >= FAITHFUL_PARTIAL:
        return "partial", f"Jev rated faithfulness {faithful:.2f}, below the {FAITHFUL_RESCUED} bar for 'rescued'."
    return "partial", f"Jev rated faithfulness {faithful:.2f}; this item should be escalated to emulation."


def lab_passes(quality):
    return (quality["printable_ratio"] >= LAB_MIN_PRINTABLE and quality["word_shaped_ratio"] >= LAB_MIN_WORD_SHAPED
            and quality["common_word_ratio"] >= LAB_MIN_COMMON_WORDS and quality["characters"] > 0)
