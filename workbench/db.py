"""dBASE III/IV table rescue to CSV with row counts and per-column checksums."""

from __future__ import annotations

import csv
import hashlib
import io
import struct
from pathlib import Path

from .common import ConversionError, MAX_FILE_BYTES, Workbench

MAX_RECORDS = 1_000_000


def read_dbf(data: bytes) -> tuple[list[str], list[list[str]], dict]:
    if len(data) < 33 or data[0] not in (0x02, 0x03, 0x83, 0x8B, 0xF5, 0x30, 0x31):
        raise ConversionError("This is not a dBASE table the portable reader understands.")
    records, header_len, record_len = struct.unpack_from("<IHH", data, 4)
    if records > MAX_RECORDS or header_len < 33 or record_len < 1:
        raise ConversionError("The dBASE header describes an implausible table.")
    if header_len + records * record_len > len(data):
        raise ConversionError("The dBASE table ends before its declared records.")
    fields = []
    offset = 32
    while offset + 32 <= header_len and data[offset] != 0x0D:
        name = data[offset:offset + 11].split(b"\0", 1)[0].decode("cp437", "replace").strip()
        kind = chr(data[offset + 11])
        length = data[offset + 16]
        fields.append((name or f"FIELD{len(fields) + 1}", kind, length))
        offset += 32
    if not fields or sum(length for *_, length in fields) + 1 != record_len:
        raise ConversionError("The dBASE field descriptors disagree with the record length.")
    rows, deleted = [], 0
    for index in range(records):
        start = header_len + index * record_len
        record = data[start:start + record_len]
        if record[:1] == b"*":
            deleted += 1
            continue
        cursor, row = 1, []
        for _, kind, length in fields:
            raw = record[cursor:cursor + length].decode("cp437", "replace")
            cursor += length
            row.append(raw.strip() if kind in "CNFDL" else raw)
        rows.append(row)
    return [name for name, *_ in fields], rows, {"declared_records": records, "deleted_records": deleted,
                                                 "field_types": "".join(kind for _, kind, _ in fields)}


def canonical_csv(header: list[str], rows: list[list[str]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def rescue_db(source: Path, out: Path, name: str, expected: str | None, bench: Workbench) -> tuple:
    if source.stat().st_size > MAX_FILE_BYTES:
        raise ConversionError("The table exceeds the workbench size limit.")
    if name == "Microsoft Access":
        return _rescue_mdb(source, out, bench)
    header, rows, info = read_dbf(source.read_bytes())
    bench.builtin("ATTIC dBASE reader")
    payload = canonical_csv(header, rows)
    target = out / "table.csv"
    target.write_bytes(payload)
    reread = list(csv.reader(io.StringIO(target.read_text(encoding="utf-8"))))
    columns = {col: hashlib.sha256("\n".join(r[i] for r in rows).encode()).hexdigest()[:16] for i, col in enumerate(header)}
    metrics = {
        "columns": len(header), "rows": len(rows), **info,
        "row_count_matches_header": len(rows) + info["deleted_records"] == info["declared_records"],
        "csv_round_trip": reread == [header, *rows], "column_sha256_16": columns,
        "csv_sha256": hashlib.sha256(payload).hexdigest(),
        "reference_basis": "author-supplied CSV hash" if expected else None,
    }
    if expected is not None:
        metrics["csv_match"] = metrics["csv_sha256"] == expected.removeprefix("sha256:")
    hard = metrics["row_count_matches_header"] and metrics["csv_round_trip"]
    if hard and metrics.get("csv_match"):
        return "rescued", [(target, "migration", "text/csv")], metrics, "Every row and column matches the reference table."
    return "partial", [(target, "migration", "text/csv")], metrics, (
        "The table was exported to CSV and its row count checked. Without a reference export, cell values are unverified."
        if hard else "The table was exported, but its row count disagrees with the dBASE header."
    )


def _rescue_mdb(source: Path, out: Path, bench: Workbench) -> tuple:
    tables = bench.run("mdb-tables", ["-1", str(source)])
    if not tables:
        raise ConversionError("mdbtools is not installed or could not read this Access database.")
    renditions, counts = [], {}
    for table in tables.decode("utf-8", "replace").split("\n")[:50]:
        table = table.strip()
        if not table:
            continue
        exported = bench.run("mdb-export", [str(source), table])
        if exported is None:
            continue
        safe = "".join(c if c.isalnum() else "_" for c in table)[:60] or "table"
        target = out / f"{safe}.csv"
        target.write_bytes(exported)
        counts[table] = max(0, exported.count(b"\n") - 1)
        renditions.append((target, "migration", "text/csv"))
    if not renditions:
        raise ConversionError("No Access table could be exported.")
    return "partial", renditions, {"tables": len(renditions), "row_counts": counts}, (
        "Tables were exported with mdbtools. A second reader is needed to verify cell values."
    )
