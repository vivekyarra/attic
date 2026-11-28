from __future__ import annotations

import re
import shutil
import struct
import subprocess
from pathlib import Path

FORMAT_LOOKUP = {
    ".doc": ("office-legacy", "Microsoft Word binary", "application/msword"),
    ".wps": ("office-legacy", "Microsoft Works", "application/vnd.ms-works"),
    ".cwk": ("office-legacy", "ClarisWorks / AppleWorks", "application/x-appleworks"),
    ".mcw": ("office-legacy", "MacWrite", "application/x-macwrite"),
    ".wri": ("office-legacy", "Microsoft Write", "application/x-mswrite"),
    ".pcd": ("image-legacy", "Kodak Photo CD", "image/x-photo-cd"),
    ".crw": ("image-legacy", "Canon Camera RAW", "image/x-canon-crw"),
    ".nef": ("image-legacy", "Nikon Camera RAW", "image/x-nikon-nef"),
    ".pict": ("image-legacy", "Macintosh PICT", "image/x-pict"),
    ".pct": ("image-legacy", "Macintosh PICT", "image/x-pict"),
    ".mac": ("image-legacy", "MacPaint", "image/x-macpaint"),
    ".wmf": ("image-legacy", "Windows Metafile", "image/wmf"),
    ".emf": ("image-legacy", "Enhanced Metafile", "image/emf"),
    ".dv": ("av-legacy", "Digital Video", "video/dv"),
    ".mid": ("av-legacy", "MIDI", "audio/midi"),
    ".swf": ("flash", "Shockwave Flash", "application/x-shockwave-flash"),
    ".img": ("dos", "Disk image", "application/octet-stream"),
    ".com": ("dos", "DOS program (.COM)", "application/x-dosexec"),
    ".ima": ("dos", "Floppy disk image", "application/octet-stream"),
    ".sit": ("archive-legacy", "StuffIt", "application/x-stuffit"),
    ".hqx": ("archive-legacy", "BinHex", "application/mac-binhex40"),
    ".dbf": ("db-legacy", "dBASE", "application/x-dbf"),
    ".mdb": ("db-legacy", "Microsoft Access", "application/x-msaccess"),
}

MIME_HINTS = {
    "application/x-amiga-disk-format",
    "application/x-ole-storage",
    "application/cdfv2",
    "application/octet-stream",
}

def tool_output(args: list[str], *, timeout: int = 6) -> str | None:
    if not shutil.which(args[0]):
        return None
    try:
        result = subprocess.run(args, capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    return result.stdout.decode("utf-8", errors="replace").strip()


def signature(header: bytes, suffix: str, size: int) -> tuple[str, str, str, str]:
    candidates = (
        (b"{\\rtf", "office-legacy", "Rich Text Format", "application/rtf"),
        (b"\xffWPC", "office-legacy", "WordPerfect", "application/vnd.wordperfect"),
        (b"#!AMR-WB\n", "av-legacy", "AMR-WB", "audio/amr-wb"),
        (b"#!AMR\n", "av-legacy", "AMR-NB", "audio/amr"),
        (b".ra\xfd", "av-legacy", "RealAudio", "audio/vnd.rn-realaudio"),
        (b".RMF", "av-legacy", "RealMedia", "application/vnd.rn-realmedia"),
        (b"MThd", "av-legacy", "MIDI", "audio/midi"),
        (b"BM", "image-legacy", "Windows bitmap", "image/bmp"),
        (b"GIF87a", "image-legacy", "GIF87a", "image/gif"),
        (b"GIF89a", "image-legacy", "GIF89a", "image/gif"),
        (b"\x89PNG\r\n\x1a\n", "image-legacy", "PNG", "image/png"),
        (b"\xff\xd8\xff", "image-legacy", "JPEG", "image/jpeg"),
        (b"PK\x03\x04", "archive-legacy", "ZIP archive", "application/zip"),
        (b"MSCF", "archive-legacy", "Microsoft Cabinet", "application/vnd.ms-cab-compressed"),
        (b"FWS", "flash", "Shockwave Flash", "application/x-shockwave-flash"),
        (b"CWS", "flash", "Compressed Shockwave Flash", "application/x-shockwave-flash"),
        (b"ZWS", "flash", "LZMA-compressed Shockwave Flash", "application/x-shockwave-flash"),
        (b"ATTIC-NOTE\x1a", "unknown-lab", "ATTIC Note container", "application/octet-stream"),
    )
    for magic, family, name, mime in candidates:
        if header.startswith(magic):
            if magic == b"\xffWPC" and header[8:12] == b"\x01\x0a\x00\x01":
                name = "WordPerfect 5.1"
            return family, name, mime, "magic bytes"

    if header.startswith(b"RIFF") and header[8:12] in (b"WAVE", b"AVI "):
        if header[8:12] == b"WAVE":
            return "av-legacy", "RIFF/WAVE", "audio/wav", "RIFF + WAVE signature"
        return "av-legacy", "AVI", "video/x-msvideo", "RIFF + AVI signature"
    if header.startswith(b"FORM") and header[8:12] in (b"AIFF", b"AIFC"):
        return "av-legacy", "AIFF audio", "audio/aiff", "FORM + AIFF signature"
    if header.startswith(b"FORM") and header[8:12] in (b"ILBM", b"PBM "):
        return "image-legacy", "IFF bitmap", "image/x-ilbm", "FORM + bitmap signature"
    if header[2048:2055] == b"PCD_IPI":
        return "image-legacy", "Kodak Photo CD", "image/x-photo-cd", "Photo CD signature"
    if header.startswith((b"II*\x00", b"MM\x00*")):
        family, name, mime = FORMAT_LOOKUP.get(suffix, ("image-legacy", "TIFF", "image/tiff"))
        return family, name, mime, "TIFF signature and extension"
    if len(header) >= 128 and header[0] == 10 and header[1] in (0, 2, 3, 4, 5):
        if header[2] in (0, 1) and header[3] in (1, 2, 4, 8) and header[65] in (1, 2, 3, 4):
            return "image-legacy", "ZSoft PCX", "image/x-pcx", "PCX header fields"
    if suffix == ".tga" and len(header) >= 18:
        width, height, depth = struct.unpack_from("<HHB", header, 12)
        if header[2] in (1, 2, 3, 9, 10, 11) and width and height and depth in (8, 15, 16, 24, 32):
            return "image-legacy", "Truevision TGA", "image/x-tga", "TGA header fields and extension"
    if header.startswith(b"MZ"):
        return "dos", "DOS / Windows executable", "application/x-dosexec", "MZ signature"
    if suffix in FORMAT_LOOKUP:
        return *FORMAT_LOOKUP[suffix], "extension hint"
    return "unknown-lab", "Unidentified", "application/octet-stream", "no recognized signature"


def identify_file(input_path: str | Path) -> dict:
    path = Path(input_path).resolve(strict=True)
    with path.open("rb") as handle:
        header = handle.read(2060)
    suffix = path.suffix.lower()
    family, name, mime, basis = signature(header, suffix, path.stat().st_size)
    detected_mime = tool_output(["file", "--brief", "--mime-type", "--", str(path)])
    if detected_mime and not re.fullmatch(r"[\w.+-]+/[\w.+-]+", detected_mime):
        detected_mime = None
    comparison = None
    if detected_mime and detected_mime not in MIME_HINTS:
        comparison = "agree" if detected_mime == mime else "different MIME labels"
    return {
        "family": family, "format": name, "mime": mime, "extension": suffix,
        "basis": basis, "magic_hex": header[:64].hex(), "puid": None,
        "file_mime": detected_mime, "agreement": comparison,
    }

