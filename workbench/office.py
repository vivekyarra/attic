from __future__ import annotations

import re
import shutil
import struct
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from .common import ConversionError, MAX_FILE_BYTES, MAX_TEXT_BYTES, Workbench

TEXT_NS = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
OFFICE_NS = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
ODT_MIME = "application/vnd.oasis.opendocument.text"

_RTF_TOKEN = re.compile(rb"\\([a-z]+)(-?\d{1,9})? ?|\\'([0-9a-fA-F]{2})|\\([^a-z])|([{}])|([^\\{}\r\n]+)|([\r\n])")
_SKIP_GROUPS = {
    "fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "objdata",
    "header", "footer", "footnote", "annotation", "field", "fldinst", "filetbl",
    "listtable", "listoverridetable", "generator", "nonshppict", "shppict",
}
_PLAIN_RTF = {"rtf", "ansi", "ansicpg", "uc", "u", "pard", "plain", "par", "line", "tab"}
_SPECIAL_RTF = {"emdash": "—", "endash": "–", "bullet": "•", "lquote": "‘", "rquote": "’", "ldblquote": "“", "rdblquote": "”"}
_LO_PROFILE = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry">
 <item oor:path="/org.openoffice.Office.Common/Security/Scripting">
  <prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop>
  <prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop>
 </item>
 <item oor:path="/org.openoffice.Office.Writer/Content/Update">
  <prop oor:name="Link" oor:op="fuse"><value>2</value></prop>
 </item>
</oor:items>"""


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def text_measure(text: str, reference: str | None) -> dict:
    measured = normalize(text)
    target = normalize(reference) if reference is not None else None
    result = {"text_characters": len(measured), "reference_basis": "author-supplied fixture text" if target is not None else None}
    if target is None:
        return result
    match = measured == target
    result.update({"text_match": match, "reference_characters": len(target)})
    if match:
        result["cer"] = 0.0
    elif len(measured) * len(target) <= 4_000_000:
        previous = list(range(len(target) + 1))
        for row, left in enumerate(measured, 1):
            next_row = [row]
            for col, right in enumerate(target, 1):
                next_row.append(min(next_row[-1] + 1, previous[col] + 1, previous[col - 1] + (left != right)))
            previous = next_row
        result["cer"] = round(previous[-1] / max(1, len(target)), 6)
    return result


def parse_rtf(data: bytes) -> tuple[str, bool]:
    if not data.startswith(b"{\\rtf") or len(data) > MAX_TEXT_BYTES:
        raise ConversionError("The RTF text is outside the portable reader's limits.")
    stack = []
    skip_group = False
    unicode_skip = 1
    remaining_fallback = 0
    rich = False
    output = []
    position = 0
    while position < len(data):
        match = _RTF_TOKEN.match(data, position)
        if match is None:
            raise ConversionError("An incomplete RTF control was found.")
        position = match.end()
        word, digits, hex_byte, symbol, delimiter, literal, _ = match.groups()
        if delimiter == b"{":
            stack.append((skip_group, unicode_skip))
            if len(stack) > 128:
                raise ConversionError("The RTF group nesting limit was reached.")
        elif delimiter == b"}":
            if not stack:
                raise ConversionError("The RTF group delimiters are unbalanced.")
            skip_group, unicode_skip = stack.pop()
        elif not stack:
            if literal is not None and literal.strip():
                raise ConversionError("Data follows the RTF root group.")
        elif word is not None:
            control = word.decode("ascii")
            amount = int(digits or b"0")
            if control == "bin":
                if amount < 0 or position + amount > len(data):
                    raise ConversionError("The RTF binary group is incomplete.")
                position += amount
                rich = True
            elif control in _SKIP_GROUPS:
                skip_group = True
                rich |= control not in {"fonttbl", "colortbl", "info", "generator"}
            elif not skip_group:
                if control == "u":
                    output.append(chr(amount & 0xFFFF))
                    remaining_fallback = unicode_skip
                elif control == "uc":
                    unicode_skip = min(max(0, amount), 32)
                elif control == "ansicpg" and amount != 1252:
                    raise ConversionError("This RTF code page requires an external reader.")
                elif control in {"par", "line", "tab"}:
                    output.append("\t" if control == "tab" else "\n")
                elif control in _SPECIAL_RTF:
                    output.append(_SPECIAL_RTF[control])
                else:
                    rich |= control not in _PLAIN_RTF
        elif symbol == b"*":
            skip_group = True
            rich = True
        elif not skip_group and any(value is not None for value in (hex_byte, symbol, literal)):
            if hex_byte is not None:
                token = bytes.fromhex(hex_byte.decode("ascii")).decode("cp1252", errors="replace")
            elif symbol is not None:
                token = {b"~": "\xa0", b"_": "‑", b"-": ""}.get(symbol, symbol.decode("cp1252", errors="replace"))
            else:
                token = literal.decode("cp1252", errors="replace")
            removed = min(remaining_fallback, len(token))
            remaining_fallback -= removed
            output.append(token[removed:])
    if stack:
        raise ConversionError("The RTF root group is incomplete.")
    text = "".join(output).encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    return text, rich


def plain_wordperfect(data: bytes) -> str:
    if len(data) < 66 or data[8:14] != b"\x01\x0a\x00\x01\x00\x00":
        raise ConversionError("This WordPerfect document requires libwpd or LibreOffice.")
    offset = struct.unpack_from("<I", data, 4)[0]
    prefix = struct.pack("<HHHI", 0xFFFB, 5, 50, 0) + bytes(40)
    if not 66 <= offset <= len(data) or data[16:offset] != prefix:
        raise ConversionError("The WordPerfect prefix needs the full importer.")
    body = data[offset:]
    if not re.fullmatch(rb"[\t\n\x20-\x7e]{1,1048576}", body):
        raise ConversionError("The WordPerfect document uses controls outside the plain-text subset.")
    return body.decode("ascii")


def make_odt(text: str, output: Path) -> None:
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "\ufffd", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    content = "".join(f"<text:p>{escape(line).replace(chr(9), '<text:tab/>')}</text:p>" for line in text.split("\n"))
    manifest_ns = "urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"
    manifest = (
        f'<manifest:manifest xmlns:manifest="{manifest_ns}" manifest:version="1.2">'
        f'<manifest:file-entry manifest:full-path="/" manifest:media-type="{ODT_MIME}" manifest:version="1.2"/>'
        '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
        '</manifest:manifest>'
    )
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", ODT_MIME, compress_type=ZIP_STORED)
        archive.writestr("content.xml", (
            f'<office:document-content xmlns:office="{OFFICE_NS}" xmlns:text="{TEXT_NS}" office:version="1.2">'
            f'<office:body><office:text>{content}</office:text></office:body></office:document-content>'
        ))
        archive.writestr("META-INF/manifest.xml", manifest)


def read_odt(path: Path) -> str:
    def element_text(element: ET.Element) -> str:
        if element.tag in {f"{{{TEXT_NS}}}tab", f"{{{TEXT_NS}}}line-break"}:
            return " "
        if element.tag == f"{{{TEXT_NS}}}s":
            return " " * min(256, int(element.get(f"{{{TEXT_NS}}}c", "1")))
        fragments = [element.text or ""]
        for child in element:
            fragments.extend([element_text(child), child.tail or ""])
        return "".join(fragments)

    with ZipFile(path) as archive:
        with archive.open("content.xml") as handle:
            data = handle.read(2 * MAX_TEXT_BYTES + 1)
    if len(data) > 2 * MAX_TEXT_BYTES:
        raise ConversionError("The migrated document exceeds the text verification limit.")
    root = ET.fromstring(data)
    text = root.find(f"./{{{OFFICE_NS}}}body/{{{OFFICE_NS}}}text")
    if text is None:
        return ""
    paragraph_tags = {f"{{{TEXT_NS}}}p", f"{{{TEXT_NS}}}h"}
    return "\n".join(element_text(node) for node in text.iter() if node.tag in paragraph_tags)


def libreoffice(source: Path, bench: Workbench, file_format: str) -> Path | None:
    app = "soffice" if shutil.which("soffice") else "libreoffice"
    profile = bench.scratch / "profile" / "user"
    profile.mkdir(parents=True, exist_ok=True)
    (profile / "registrymodifications.xcu").write_text(_LO_PROFILE, encoding="utf-8")
    results = bench.scratch / "office"
    results.mkdir(exist_ok=True)
    output = results / f"{source.stem}.{file_format}"
    export_filter = file_format
    if file_format == "pdf":
        export_filter = 'pdf:writer_pdf_Export:{"SelectPdfVersion":{"type":"long","value":"2"}}'
    converted = bench.run(app, [
        f"-env:UserInstallation={profile.parent.as_uri()}",
        "--headless", "--norestore", "--nodefault", "--nolockcheck",
        "--convert-to", export_filter, "--outdir", str(results), str(source),
    ], timeout=50)
    return output if converted is not None and output.is_file() and 0 < output.stat().st_size <= MAX_FILE_BYTES else None


def rescue_office(source: Path, out: Path, name: str, expected: str | None, bench: Workbench) -> tuple:
    source_text = None
    rich = True
    issue = None
    if name == "Rich Text Format" or name.startswith("WordPerfect"):
        if source.stat().st_size <= MAX_TEXT_BYTES:
            data = source.read_bytes()
            try:
                if name == "Rich Text Format":
                    source_text, rich = parse_rtf(data)
                    bench.builtin("ATTIC RTF text reader")
                else:
                    source_text, rich = plain_wordperfect(data), False
                    bench.builtin("ATTIC WordPerfect 5.1 plain-text reader")
            except ConversionError as exc:
                issue = str(exc)

    office_path = libreoffice(source, bench, "odt")
    target = out / "document.odt"
    if office_path is not None:
        shutil.copyfile(office_path, target)
    elif source_text:
        make_odt(source_text, target)
        bench.builtin("ATTIC OpenDocument text exporter")

    text_tool = next(
        (tool for names, tool in (
            (("WordPerfect", "WordPerfect 5.1"), "wpd2text"),
            (("Microsoft Works",), "wps2text"),
            (("ClarisWorks / AppleWorks", "MacWrite", "Microsoft Write"), "mwaw2text"),
        ) if name in names), None,
    )
    independent_text = None
    if text_tool:
        decoded = bench.run(text_tool, [str(source)])
        if decoded and decoded.strip():
            independent_text = decoded.decode("utf-8", errors="replace")

    if not target.exists() and independent_text:
        make_odt(independent_text, target)
        bench.builtin("ATTIC OpenDocument text exporter")

    if not target.is_file():
        raise ConversionError(issue or "No installed office converter produced an open document.")

    migrated_text = read_odt(target)
    renditions = [(target, "migration", ODT_MIME)]
    if migrated_text.strip():
        transcript = out / "transcript.txt"
        transcript.write_text(migrated_text.strip() + "\n", encoding="utf-8")
        renditions.append((transcript, "transcript", "text/plain"))

    metrics = text_measure(migrated_text, expected)
    if independent_text is not None:
        metrics["converter_text_agreement"] = normalize(independent_text) == normalize(migrated_text)
    if source_text is not None:
        metrics["portable_reader_text_agreement"] = normalize(source_text) == normalize(migrated_text)
    metrics["layout_verified"] = False
    if office_path is not None:
        pdf = libreoffice(source, bench, "pdf")
        if pdf:
            preview = out / "reference.pdf"
            shutil.copyfile(pdf, preview)
            renditions.append((preview, "reference", "application/pdf"))
            command_text = bench.run("pdftotext", ["-enc", "UTF-8", str(pdf), "-"])
            if command_text is not None:
                metrics["writer_render_text_agreement"] = normalize(command_text.decode("utf-8", "replace")) == normalize(migrated_text)

    if metrics.get("text_match") and not rich:
        return "rescued", renditions, metrics, "The migrated document’s normalized text matches the supplied reference. The archival check covers text."
    if metrics.get("text_match"):
        explanation = "The migrated document’s normalized text matches the reference. Original layout and styling were unverified."
    elif expected is None:
        explanation = "An open document was produced. An independent source reference is needed to verify preservation."
    else:
        explanation = "An open document was produced and its text differs from the supplied reference."
    return "partial", renditions, metrics, explanation

