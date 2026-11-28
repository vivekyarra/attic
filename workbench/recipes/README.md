# Recipes

The spec (§8.3) describes recipes as YAML lists of commands. In this build each
family's recipe is a Python function, because every method needs measurement code
next to it (a recipe that only runs a converter cannot tell you what survived).
The ordered methods, cheapest and most faithful first:

| Family | Module | Methods, in order |
|---|---|---|
| office-legacy | `workbench/office.py` | ATTIC RTF / WordPerfect 5.1 plain-text reader → LibreOffice headless (macros disabled) → `wpd2text`/`wps2text`/`mwaw2text` as an independent second reader → `pdftotext` on the LibreOffice PDF render |
| image-legacy | `workbench/image.py` | ATTIC PCX/TGA decoders + Pillow as two independent decoders (must agree) → ImageMagick for PhotoCD/PICT/IFF → ATTIC PNG encoder with pixel round-trip check |
| av-legacy | `workbench/av.py` | ATTIC WAV reader with header repair → FLAC via ffmpeg with decode-back PCM hash check; other formats via ffprobe/ffmpeg with duration check |
| db-legacy | `workbench/db.py` | ATTIC dBASE reader → canonical CSV with row count + per-column checksums; Access via mdbtools |
| archive-legacy | `workbench/archive.py` | bounded ZIP expander (traversal, bomb, junk filters, CRC) → `unar` → `7z`; children re-enter intake |
| unknown-lab | `workbench/learned.py` | decoders promoted from the Unknown Lab, matched by magic-byte prefix |

The shelf ledger records the tool names and versions each method actually used
(`tools` on every item and shelf row), so a checkpoint comment can be rebuilt from it.
