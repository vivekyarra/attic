"""Sound rescue: RIFF/WAVE header repair, PCM fingerprinting, FLAC via ffmpeg."""

from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

from .common import ConversionError, MAX_FILE_BYTES, Workbench
from .image import write_png

WAVEFORM_W, WAVEFORM_H = 640, 120


def _find_chunk(data: bytes, tag: bytes, start: int = 12) -> int:
    """Return the offset of a chunk tag, scanning byte-wise so broken sizes cannot hide it."""
    return data.find(tag, start)


def parse_wav(data: bytes) -> dict:
    """Read PCM WAV, repairing RIFF/data sizes that disagree with the bytes on disk."""
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ConversionError("This is not a RIFF/WAVE file.")
    repairs = []
    fmt = _find_chunk(data, b"fmt ")
    if fmt < 0 or fmt + 24 > len(data):
        raise ConversionError("The WAV format chunk is missing.")
    audio_format, channels, rate, byte_rate, align, bits = struct.unpack_from("<HHIIHH", data, fmt + 8)
    if audio_format not in (1, 0xFFFE) or bits not in (8, 16, 24, 32) or not 1 <= channels <= 8:
        raise ConversionError("Only integer PCM WAV audio is supported by the portable reader.")
    if not 1000 <= rate <= 384000:
        raise ConversionError("The WAV sample rate is outside a plausible range.")
    expected_align = channels * bits // 8
    if align != expected_align:
        repairs.append(f"block align {align} → {expected_align}")
        align = expected_align
    if byte_rate != rate * align:
        repairs.append(f"byte rate {byte_rate} → {rate * align}")
    marker = _find_chunk(data, b"data", fmt + 8)
    if marker < 0:
        raise ConversionError("The WAV data chunk is missing.")
    declared = struct.unpack_from("<I", data, marker + 4)[0]
    available = len(data) - (marker + 8)
    size = declared
    if declared == 0 or declared > available:
        size = available - available % align
        repairs.append(f"data size {declared} → {size}")
    riff = struct.unpack_from("<I", data, 4)[0]
    if riff != len(data) - 8:
        repairs.append(f"RIFF size {riff} → {len(data) - 8}")
    pcm = data[marker + 8: marker + 8 + size]
    if not pcm:
        raise ConversionError("The WAV file contains no audio samples.")
    return {"channels": channels, "sample_rate_hz": rate, "bits": bits, "pcm": pcm, "repairs": repairs}


def write_wav(path: Path, channels: int, rate: int, bits: int, pcm: bytes) -> None:
    align = channels * bits // 8
    header = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE"
    header += b"fmt " + struct.pack("<IHHIIHH", 16, 1, channels, rate, rate * align, align, bits)
    path.write_bytes(header + b"data" + struct.pack("<I", len(pcm)) + pcm)


def _samples(pcm: bytes, bits: int):
    if bits == 16:
        count = len(pcm) // 2
        return struct.unpack(f"<{count}h", pcm[:count * 2]), 32768
    if bits == 8:
        return [b - 128 for b in pcm], 128
    width = bits // 8
    values = []
    for offset in range(0, len(pcm) - width + 1, width * max(1, len(pcm) // width // 200_000)):
        values.append(int.from_bytes(pcm[offset:offset + width], "little", signed=True))
    return values, 1 << (bits - 1)


def waveform(path: Path, pcm: bytes, bits: int, channels: int) -> float:
    """Draw a min/max envelope PNG and return the non-silence ratio (|s| > 1% full scale)."""
    samples, full = _samples(pcm, bits)
    frames = samples[::channels] if channels > 1 else samples
    threshold = full * 0.01
    loud = sum(1 for value in frames if abs(value) > threshold)
    ratio = round(loud / max(1, len(frames)), 4)
    pixels = bytearray(b"\xf3\xf0\xe7" * WAVEFORM_W * WAVEFORM_H)
    middle = WAVEFORM_H // 2
    per_column = max(1, len(frames) // WAVEFORM_W)
    for column in range(WAVEFORM_W):
        chunk = frames[column * per_column:(column + 1) * per_column]
        if not chunk:
            break
        top = middle - int(max(chunk) / full * (middle - 2))
        bottom = middle - int(min(chunk) / full * (middle - 2))
        for row in range(max(0, min(top, bottom)), min(WAVEFORM_H, max(top, bottom) + 1)):
            position = (row * WAVEFORM_W + column) * 3
            pixels[position:position + 3] = b"\x47\x63\x44"
    write_png(path, WAVEFORM_W, WAVEFORM_H, bytes(pixels))
    return ratio


def _ffmpeg_pcm(bench: Workbench, source: Path, bits: int) -> bytes | None:
    codec = {8: "u8", 16: "s16le", 24: "s24le", 32: "s32le"}[bits]
    return bench.run("ffmpeg", ["-v", "error", "-nostdin", "-i", str(source), "-f", codec, "-"], timeout=60)


def rescue_av(source: Path, out: Path, name: str, expected: str | None, bench: Workbench) -> tuple:
    if source.stat().st_size > MAX_FILE_BYTES:
        raise ConversionError("The recording exceeds the workbench size limit.")
    data = source.read_bytes()
    if name == "RIFF/WAVE":
        return _rescue_wav(data, out, expected, bench)
    return _rescue_ffmpeg(source, out, name, expected, bench)


def _rescue_wav(data: bytes, out: Path, expected: str | None, bench: Workbench) -> tuple:
    parsed = parse_wav(data)
    bench.builtin("ATTIC WAV header reader/repair")
    channels, rate, bits, pcm = parsed["channels"], parsed["sample_rate_hz"], parsed["bits"], parsed["pcm"]
    frames = len(pcm) // (channels * bits // 8)
    pcm_hash = hashlib.sha256(pcm).hexdigest()
    repaired = out / "audio.wav"
    write_wav(repaired, channels, rate, bits, pcm)
    renditions = [(repaired, "migration", "audio/wav")]
    picture = out / "waveform.png"
    metrics = {
        "sample_rate_hz": rate, "channels": channels, "bits_per_sample": bits, "frames": frames,
        "duration_s": round(frames / rate, 4), "pcm_sha256": pcm_hash,
        "header_repaired": bool(parsed["repairs"]), "repairs": parsed["repairs"],
        "non_silence_ratio": waveform(picture, pcm, bits, channels),
        "reference_basis": "author-supplied PCM hash" if expected else None,
    }
    renditions.append((picture, "spectrogram", "image/png"))
    flac = out / "audio.flac"
    if bench.run("ffmpeg", ["-v", "error", "-nostdin", "-y", "-i", str(repaired), "-c:a", "flac", str(flac)], timeout=60) is not None and flac.is_file():
        decoded = _ffmpeg_pcm(bench, flac, bits)
        metrics["flac_round_trip"] = decoded is not None and hashlib.sha256(decoded).hexdigest() == pcm_hash
        if metrics["flac_round_trip"]:
            renditions.insert(0, (flac, "migration", "audio/flac"))
        else:
            flac.unlink(missing_ok=True)
    if expected is not None:
        metrics["pcm_match"] = pcm_hash == expected.removeprefix("sha256:")
    if metrics.get("pcm_match") and metrics["non_silence_ratio"] > 0:
        note = " after repairing its header" if parsed["repairs"] else ""
        return "rescued", renditions, metrics, f"Every audio sample matches the reference recording{note}. The WAV copy plays in any modern player."
    if metrics.get("pcm_match") is False:
        return "partial", renditions, metrics, "Audio was recovered, but its samples differ from the reference recording."
    return "partial", renditions, metrics, "Audio was recovered and plays. No reference recording was available to prove every sample survived."


def _rescue_ffmpeg(source: Path, out: Path, name: str, expected: str | None, bench: Workbench) -> tuple:
    probe = bench.run("ffprobe", ["-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(source)])
    if probe is None:
        raise ConversionError(f"No installed decoder could read this {name} recording.")
    info = json.loads(probe)
    streams = info.get("streams") or []
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    duration = float((info.get("format") or {}).get("duration") or 0)
    metrics = {"codec": (audio or video or {}).get("codec_name"), "duration_s": round(duration, 3)}
    renditions = []
    if video:
        target = out / "video.mp4"
        args = ["-v", "error", "-nostdin", "-y", "-i", str(source), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(target)]
        mime = "video/mp4"
    else:
        target = out / "audio.flac"
        args = ["-v", "error", "-nostdin", "-y", "-i", str(source), "-c:a", "flac", str(target)]
        mime = "audio/flac"
    if bench.run("ffmpeg", args, timeout=120) is None or not target.is_file():
        raise ConversionError(f"ffmpeg could not migrate this {name} recording.")
    renditions.append((target, "migration", mime))
    check = bench.run("ffprobe", ["-v", "error", "-print_format", "json", "-show_format", str(target)])
    migrated = float((json.loads(check).get("format") or {}).get("duration") or 0) if check else 0
    metrics["migrated_duration_s"] = round(migrated, 3)
    metrics["duration_within_0_5pct"] = duration > 0 and abs(migrated - duration) / duration <= 0.005
    if audio:
        metrics.update(sample_rate_hz=int(audio.get("sample_rate") or 0), channels=audio.get("channels"))
    return "partial", renditions, metrics, (
        "The recording was migrated and its duration checked. Without a reference recording, individual samples are unverified."
    )
