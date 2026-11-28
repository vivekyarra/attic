import csv
import zipfile
from pathlib import Path

import pytest

from workbench.av import parse_wav
from workbench.common import ConversionError
from workbench.runner import rescue_file

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "letter-wpd": "rescued", "recipe-rtf": "rescued", "note-rtf-bold": "partial", "photo-pcx24": "rescued",
    "photo-pcx8": "rescued", "scan-tga": "rescued", "scan-tga-rle": "rescued", "voicemail-wav": "rescued",
    "voicemail-broken": "rescued", "family-dbf": "rescued", "floppy-zip": "expanded",
    "mystery-note": "could_not_rescue", "dos-program": "kept_as_is", "dos-hello": "kept_as_is", "unknown-blob": "could_not_rescue",
}


def manifest():
    with (ROOT / "corpus" / "MANIFEST.csv").open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


@pytest.mark.parametrize("row", manifest(), ids=lambda r: r["id"])
def test_corpus_outcome(row, tmp_path):
    source = ROOT / "corpus" / row["file"]
    before = source.read_bytes()
    result = rescue_file(source, tmp_path, row["expected_text_or_hash"] or None)
    assert result["outcome"] == EXPECTED[row["id"]], result["explanation"]
    assert source.read_bytes() == before
    for rendition in result["renditions"]:
        assert (tmp_path / rendition["path"]).is_file()


def test_rescued_requires_ground_truth(tmp_path):
    """Without a reference, nothing is ever called rescued (false-faithful guard)."""
    for row in manifest():
        result = rescue_file(ROOT / "corpus" / row["file"], tmp_path / row["id"], None)
        assert result["outcome"] != "rescued", row["id"]


def test_wrong_reference_is_not_rescued(tmp_path):
    result = rescue_file(ROOT / "corpus/files/LETTER_TO_RUTH.WPD", tmp_path, "A different letter entirely")
    assert result["outcome"] == "partial"
    assert result["metrics"]["text_match"] is False and result["metrics"]["cer"] > 0


def test_wav_header_repair_reports_changes():
    data = (ROOT / "corpus/files/VOICEMAIL_BROKEN.WAV").read_bytes()
    parsed = parse_wav(data)
    assert parsed["repairs"] and len(parsed["pcm"]) == len(data) - 44


def test_wav_rejects_non_wave():
    with pytest.raises(ConversionError):
        parse_wav(b"RIFF" + bytes(60))


def test_zip_traversal_members_are_skipped(tmp_path):
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("../../escape.txt", "x")
        handle.writestr("ok.txt", "hello")
    result = rescue_file(archive, tmp_path / "out", None)
    names = [r["path"] for r in result["renditions"]]
    assert result["outcome"] == "expanded" and names == ["child-00-ok.txt"]
    assert not (tmp_path.parent / "escape.txt").exists()


def test_zip_bomb_is_refused(tmp_path):
    archive = tmp_path / "bomb.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as handle:
        handle.writestr("zeros.bin", bytes(5_000_000))
    assert rescue_file(archive, tmp_path / "out", None)["outcome"] == "could_not_rescue"


def test_crashing_input_does_not_poison_next(tmp_path):
    bad = tmp_path / "bad.pcx"
    bad.write_bytes(bytes((10, 5, 1, 8)) + bytes(61) + b"\x03" + bytes(62) + b"\xff" * 10)
    assert rescue_file(bad, tmp_path / "a", None)["outcome"] in {"could_not_rescue", "partial"}
    good = rescue_file(ROOT / "corpus/files/QUILT.PCX", tmp_path / "b", None)
    assert good["outcome"] == "partial" and good["metrics"]["independent_decoders_agree"]
