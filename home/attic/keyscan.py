"""Secret scanner used by CI and /proof. Reports locations and rule names, never values.

python -m attic.keyscan <path> [<path> ...]   (exit 1 if anything is found)
"""

import math
import os
import re
import sys
from collections import Counter
from pathlib import Path

RULES = {
    "aws-access-key": re.compile(rb"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    "github-token": re.compile(rb"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{60,}\b"),
    "anthropic-key": re.compile(rb"\bsk-ant-[A-Za-z0-9_-]{20,}"),
    "openai-style-key": re.compile(rb"\bsk-(proj-)?[A-Za-z0-9]{32,}\b"),
    "slack-token": re.compile(rb"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    "google-api-key": re.compile(rb"\bAIza[0-9A-Za-z_-]{35}\b"),
    "stripe-key": re.compile(rb"\b(sk|rk)_live_[0-9A-Za-z]{20,}\b"),
    "private-key": re.compile(rb"-----BEGIN (RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"),
    "pinecone-key": re.compile(rb"\bpcsk_[A-Za-z0-9_]{40,}\b"),
    "bearer-literal": re.compile(rb"Authorization['\"]?\s*[:=]\s*['\"]Bearer [A-Za-z0-9._-]{24,}['\"]"),
}
ASSIGN = re.compile(rb"(?i)(api[_-]?key|secret|token|password)['\"]?\s*[:=]\s*['\"]([A-Za-z0-9+/_.=-]{24,})['\"]")
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv", "items", "learned", "lab"}
SKIP_SUFFIX = {".png", ".webp", ".jpg", ".pdf", ".odt", ".flac", ".wav", ".pcx", ".tga", ".zip", ".db", ".db-wal", ".db-shm", ".dbf", ".exe"}
MAX_BYTES = 2 * 1024 * 1024


def entropy(value: bytes) -> float:
    counts = Counter(value)
    return -sum(c / len(value) * math.log2(c / len(value)) for c in counts.values())


def scan(paths, exclude=()):
    excluded = {Path(p).resolve() for p in exclude}
    findings, scanned = [], 0
    for base in map(Path, paths):
        if not base.exists():
            continue
        files = [base] if base.is_file() else (Path(d) / f for d, dirs, fs in os.walk(base)
                                                 if not dirs.__setitem__(slice(None), [x for x in dirs if x not in SKIP_DIRS])
                                                 for f in fs)
        for path in files:
            if path.suffix.lower() in SKIP_SUFFIX or path.resolve() in excluded or path.is_symlink():
                continue
            try:
                if path.stat().st_size > MAX_BYTES:
                    continue
                data = path.read_bytes()
            except OSError:
                continue
            scanned += 1
            for rule, pattern in RULES.items():
                for match in pattern.finditer(data):
                    findings.append({"path": str(path), "line": data.count(b"\n", 0, match.start()) + 1, "rule": rule})
            for match in ASSIGN.finditer(data):
                if entropy(match.group(2)) >= 4.0:
                    findings.append({"path": str(path), "line": data.count(b"\n", 0, match.start()) + 1, "rule": "high-entropy-assignment"})
    return {"files_scanned": scanned, "findings": findings}


if __name__ == "__main__":
    report = scan(sys.argv[1:] or ["."])
    for finding in report["findings"]:
        print(f"{finding['path']}:{finding['line']}: {finding['rule']}")
    print(f"{report['files_scanned']} files scanned, {len(report['findings'])} findings")
    sys.exit(1 if report["findings"] else 0)
