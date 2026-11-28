"""Archive expansion. Children are returned to Home and re-enter intake."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path, PurePosixPath

from .common import ConversionError, MAX_FILE_BYTES, Workbench

MAX_MEMBERS = 50
MAX_TOTAL = 64 * 1024 * 1024
MAX_RATIO = 200
JUNK = re.compile(r"(^|/)(__MACOSX/|\.DS_Store$|Thumbs\.db$)", re.I)


def _safe_member(name: str) -> str | None:
    path = PurePosixPath(name.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or not path.name or JUNK.search(str(path)):
        return None
    return re.sub(r"[^A-Za-z0-9._-]", "_", path.name)[:100]


def rescue_archive(source: Path, out: Path, name: str, expected: str | None, bench: Workbench) -> tuple:
    if name == "ZIP archive":
        return _expand_zip(source, out, bench)
    return _expand_tool(source, out, name, bench)


def _expand_zip(source: Path, out: Path, bench: Workbench) -> tuple:
    try:
        archive = zipfile.ZipFile(source)
    except zipfile.BadZipFile:
        raise ConversionError("The ZIP directory is damaged.") from None
    bench.builtin("ATTIC bounded ZIP expander")
    children, total, skipped, used = [], 0, 0, set()
    with archive:
        members = [m for m in archive.infolist() if not m.is_dir()]
        if len(members) > MAX_MEMBERS:
            raise ConversionError(f"The archive holds more than {MAX_MEMBERS} files.")
        for member in members:
            safe = _safe_member(member.filename)
            if safe is None or member.flag_bits & 0x1:
                skipped += 1
                continue
            if member.file_size > MAX_FILE_BYTES or member.file_size > max(1, member.compress_size) * MAX_RATIO:
                raise ConversionError("An archive member exceeds the expansion limits.")
            total += member.file_size
            if total > MAX_TOTAL:
                raise ConversionError("The archive expands past the workbench limit.")
            while safe in used:
                safe = "_" + safe
            used.add(safe)
            target = out / f"child-{len(children):02d}-{safe}"
            with archive.open(member) as handle:
                data = handle.read(member.file_size + 1)
            if len(data) != member.file_size:
                raise ConversionError("An archive member's size disagrees with its directory entry.")
            target.write_bytes(data)
            children.append((target, "child", "application/octet-stream"))
        crc_ok = archive.testzip() is None
    metrics = {"members": len(members), "extracted": len(children), "skipped_junk_or_encrypted": skipped,
               "expanded_bytes": total, "crc_verified": crc_ok}
    if not crc_ok:
        return "partial", children, metrics, "Files were extracted, but at least one failed its CRC check."
    return "expanded", children, metrics, f"Extracted {len(children)} files with verified CRCs. Each one now gets its own rescue."


def _expand_tool(source: Path, out: Path, name: str, bench: Workbench) -> tuple:
    staging = bench.scratch / "expanded"
    staging.mkdir(exist_ok=True)
    if bench.run("unar", ["-q", "-no-directory", "-o", str(staging), str(source)], timeout=120) is None:
        if bench.run("7z", ["x", "-y", f"-o{staging}", str(source)], timeout=120) is None:
            raise ConversionError(f"No installed expander could open this {name}.")
    children = []
    for path in sorted(p for p in staging.rglob("*") if p.is_file() and not p.is_symlink()):
        safe = _safe_member(path.relative_to(staging).as_posix())
        if safe is None:
            continue
        if len(children) >= MAX_MEMBERS:
            raise ConversionError(f"The archive holds more than {MAX_MEMBERS} files.")
        target = out / f"child-{len(children):02d}-{safe}"
        path.replace(target)
        children.append((target, "child", "application/octet-stream"))
    if not children:
        raise ConversionError("The archive expanded to nothing.")
    return "expanded", children, {"extracted": len(children)}, f"Extracted {len(children)} files. Each one now gets its own rescue."
