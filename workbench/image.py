from __future__ import annotations

import hashlib
import struct
import warnings
import zlib
from pathlib import Path

from .common import ConversionError, MAX_FILE_BYTES, Workbench

MAX_PIXELS = 4_000_000


def png_chunk(kind: bytes, value: bytes) -> bytes:
    return struct.pack(">I", len(value)) + kind + value + struct.pack(">I", zlib.crc32(kind + value))


def write_png(output: Path, width: int, height: int, pixels: bytes, rgba: bool = False) -> None:
    stride = width * (4 if rgba else 3)
    scanlines = b"".join(b"\0" + pixels[i:i + stride] for i in range(0, len(pixels), stride))
    header = struct.pack(">IIBBBBB", width, height, 8, 6 if rgba else 2, 0, 0, 0)
    output.write_bytes(b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", header)
                       + png_chunk(b"IDAT", zlib.compress(scanlines, 6)) + png_chunk(b"IEND", b""))


def verify_generated_png(output: Path, width: int, height: int, pixels: bytes, rgba: bool) -> bool:
    encoded = output.read_bytes()
    if encoded[:8] != b"\x89PNG\r\n\x1a\n" or encoded[12:16] != b"IHDR":
        return False
    if struct.unpack_from(">II", encoded, 16) != (width, height) or encoded[37:41] != b"IDAT":
        return False
    length = struct.unpack_from(">I", encoded, 33)[0]
    raster = zlib.decompress(encoded[41:41 + length])
    stride = width * (4 if rgba else 3) + 1
    return len(raster) == stride * height and all(
        raster[row * stride] == 0 for row in range(height)
    ) and b"".join(raster[row * stride + 1:(row + 1) * stride] for row in range(height)) == pixels


def dimensions(width: int, height: int) -> None:
    if width <= 0 or height <= 0 or width * height > MAX_PIXELS:
        raise ConversionError("Image dimensions are outside the conversion limit.")


def decode_pcx(data: bytes) -> tuple[int, int, bytes, bool]:
    if len(data) < 128 or data[0] != 10 or data[3] != 8 or data[65] not in (1, 3):
        raise ConversionError("The portable PCX reader supports 8-bit indexed or 24-bit planar files.")
    left, top, right, bottom = struct.unpack_from("<HHHH", data, 4)
    width, height = right - left + 1, bottom - top + 1
    dimensions(width, height)
    planes = data[65]
    stride = struct.unpack_from("<H", data, 66)[0]
    if not width <= stride <= width + 8:
        raise ConversionError("PCX row padding is inconsistent with its dimensions.")
    limit = stride * height * planes
    if limit > MAX_PIXELS * 3:
        raise ConversionError("PCX row storage exceeds the conversion limit.")
    body = memoryview(data)[128:]
    palette = None
    if planes == 1:
        if len(body) < 769 or body[-769] != 12:
            raise ConversionError("The indexed PCX palette is missing.")
        palette = bytes(body[-768:])
        body = body[:-769]
    if data[2] == 0:
        decoded = bytes(body)
    else:
        unpacked = bytearray()
        cursor = 0
        while cursor < len(body) and len(unpacked) < limit:
            value = body[cursor]
            cursor += 1
            if value >= 192:
                count = value & 63
                if not count or cursor == len(body) or len(unpacked) + count > limit:
                    raise ConversionError("The PCX run ends outside its pixel data.")
                unpacked.extend(bytes([body[cursor]]) * count)
                cursor += 1
            else:
                unpacked.append(value)
        decoded = unpacked
    if len(decoded) != limit:
        raise ConversionError("The PCX pixel data is incomplete.")
    pixels = bytearray(width * height * 3)
    if palette is not None:
        for row in range(height):
            for column, index in enumerate(decoded[row * stride:row * stride + width]):
                position = (row * width + column) * 3
                pixels[position:position + 3] = palette[index * 3:index * 3 + 3]
    else:
        for row in range(height):
            start = row * stride * 3
            for plane in range(3):
                channel = start + plane * stride
                pixels[row * width * 3 + plane:(row + 1) * width * 3:3] = decoded[channel:channel + width]
    return width, height, bytes(pixels), False


def decode_tga(data: bytes) -> tuple[int, int, bytes, bool]:
    if len(data) < 18 or data[1] or data[2] not in (2, 10) or data[16] not in (24, 32):
        raise ConversionError("The portable TGA reader supports uncompressed or RLE true-color files.")
    width, height = struct.unpack_from("<HH", data, 12)
    dimensions(width, height)
    stride = data[16] // 8
    position = 18 + data[0]
    size = width * height * stride
    if data[2] == 10:
        decoded = bytearray()
        while position < len(data) and len(decoded) < size:
            header = data[position]
            position += 1
            count = (header & 127) + 1
            is_repeat = header & 128
            length = stride if is_repeat else count * stride
            if position + length > len(data) or len(decoded) + count * stride > size:
                raise ConversionError("The TGA run exceeds the available raster.")
            packet = data[position:position + length]
            decoded.extend(packet * count if is_repeat else packet)
            position += length
    else:
        decoded = data[position:position + size]
    if len(decoded) != size:
        raise ConversionError("The TGA pixel data is incomplete.")
    top_down = bool(data[17] & 32)
    right_to_left = bool(data[17] & 16)
    rows = range(height) if top_down else range(height - 1, -1, -1)
    pixels = bytearray(size)
    for target_row, source_row in enumerate(rows):
        source_start = source_row * width * stride
        target_start = target_row * width * stride
        indices = range(width - 1, -1, -1) if right_to_left else range(width)
        for target_column, source_column in enumerate(indices):
            rgb = source_start + source_column * stride
            start = target_start + target_column * stride
            pixels[start:start + stride] = decoded[rgb + 2:rgb + 3] + decoded[rgb + 1:rgb + 2] + decoded[rgb:rgb + 1] + decoded[rgb + 3:rgb + stride]
    return width, height, bytes(pixels), stride == 4


def decode_pillow(source: Path) -> tuple[int, int, bytes, bool, dict, str]:
    from PIL import Image, __version__

    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(source) as image:
            dimensions(*image.size)
            info = {
                "source_frames": getattr(image, "n_frames", 1),
                "source_mode": image.mode,
                "source_has_icc_profile": bool(image.info.get("icc_profile")),
                "exif_field_count": len(image.getexif()),
            }
            rgba = "A" in image.getbands() or "transparency" in image.info
            converted = image.convert("RGBA" if rgba else "RGB")
            return converted.width, converted.height, converted.tobytes(), rgba, info, __version__


def rescue_image(source: Path, out: Path, name: str, expected: str | None, bench: Workbench) -> tuple:
    portable = None
    secondary = None
    meta = {}
    decoders = {"ZSoft PCX": decode_pcx, "Truevision TGA": decode_tga}
    decoder = decoders.get(name)
    if decoder:
        try:
            portable = decoder(source.read_bytes())
            bench.builtin(f"ATTIC {name} decoder")
        except ConversionError:
            pass
    try:
        width, height, pixels, rgba, meta, version = decode_pillow(source)
        secondary = width, height, pixels, rgba
        bench.record("Pillow", version)
    except ImportError:
        pass
    except (OSError, ValueError, SyntaxError, Warning):
        pass
    except Exception as exc:
        if exc.__class__.__name__ != "DecompressionBombError":
            raise

    chosen = portable or secondary
    if chosen is None:
        intermediate = bench.scratch / "image.png"
        args = ["-limit", "memory", "128MiB", "-limit", "map", "128MiB", "-limit", "disk", "128MiB",
                "-limit", "area", str(MAX_PIXELS), "-limit", "time", "15", str(source) + "[0]", str(intermediate)]
        command = bench.run("magick", args) if name in {"Kodak Photo CD", "Macintosh PICT", "IFF bitmap"} else None
        if command is None and name in {"Kodak Photo CD", "Macintosh PICT", "IFF bitmap"}:
            command = bench.run("convert", args)
        if command is not None and intermediate.is_file() and intermediate.stat().st_size <= MAX_FILE_BYTES:
            try:
                width, height, pixels, rgba, meta, version = decode_pillow(intermediate)
                chosen = (width, height, pixels, rgba)
                bench.record("Pillow", version)
            except (ImportError, OSError, ConversionError, Warning):
                pass
    if chosen is None:
        raise ConversionError("No installed image decoder produced a bounded raster for this format.")

    width, height, pixels, rgba = chosen
    digest = hashlib.sha256(pixels).hexdigest()
    output = out / "image.png"
    write_png(output, width, height, pixels, rgba)
    bench.builtin("ATTIC PNG encoder")
    metrics = {
        "width": width, "height": height, "pixel_mode": "RGBA" if rgba else "RGB", "pixel_sha256": digest,
        "png_pixel_round_trip": verify_generated_png(output, width, height, pixels, rgba),
        "independent_decoders_agree": portable == secondary if portable is not None and secondary is not None else None,
        "reference_basis": "author-supplied source pixel hash" if expected is not None else None,
        **meta,
    }
    if expected is not None:
        metrics["pixel_match"] = digest == expected.removeprefix("sha256:")
    if metrics.get("pixel_match") and metrics["png_pixel_round_trip"] and metrics["independent_decoders_agree"] is not False:
        if metrics.get("source_frames", 1) == 1 and not metrics.get("source_has_icc_profile"):
            return "rescued", [(output, "migration", "image/png")], metrics, "The PNG round trip preserves every channel of the supplied reference raster."
    return "partial", [(output, "migration", "image/png")], metrics, "A PNG raster was produced. The available checks leave source pixels, profiles, or additional frames unverified."

