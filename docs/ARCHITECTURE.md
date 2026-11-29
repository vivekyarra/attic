# ATTIC architecture

ATTIC runs on three Fly.io Sprites, each with one job.

| Sprite | Role | Network policy | Labels |
|---|---|---|---|
| `attic-home` | Web app, job queue, SQLite ledger, decisions, Box delivery, search | `api.sprites.dev` (gateway) plus its two workbenches | `attic`, `attic-home` |
| `attic-shelf-general` | Workbench for office, image, audio, database and archive formats; also hosts the Unknown Lab agent | gateway only | `attic`, `attic-shelf`, `attic-lab` |
| `attic-shelf-dos` | Live emulation: DOSBox-X → x11vnc → websockify → noVNC | deny all | `attic`, `attic-shelf` |

## The rescue pipeline

```
INTAKE → IDENTIFY → TRIAGE → RESCUE → VERIFY → DELIVER → INDEX → SHELVE
```

1. **Intake.** Files come from the demo attic or from a Box folder through the Box connector
   (`GET 2.0/folders/{id}/items`, then `GET 2.0/files/{id}/content`). Each original is hashed and kept byte-identical.
2. **Identify.** Magic bytes and signatures (`workbench/identify.py`), cross-checked against `file(1)`.
3. **Triage.** The format family picks the recipe. When the TypeSafe connector is granted, Jev adds a calibrated route and priority.
4. **Rescue.** Home sends the file to the workbench as an HMAC-signed job. The workbench runs the family recipe
   (`workbench/runner.py`), measures the result, and returns renditions with SHA-256 hashes.
5. **Verify.** Home re-hashes the original and every rendition, then applies the deterministic policy in `home/attic/policy.py`.
   A file is *rescued* only when its measured checks prove it.
6. **Deliver.** The original copy, renditions and `attic.json` go to `ATTIC — Rescued/<source folder>/<file>/` in Box
   (`upload/files/content`, multipart). A re-run uploads a new version of the same file.
7. **Index.** Rescued text goes into SQLite FTS5, and into Pinecone when that connector is granted.
8. **Shelve.** The shelf ledger records which workbench, tools and checkpoint opened each format.

## The bench protocol: zero secrets on Home

Home drives each workbench through `workbench/bench_server.py` on the workbench's Sprite URL.

- Every request is signed: `HMAC-SHA256(door, timestamp ‖ method ‖ path ‖ sha256(body))`, with a 5-minute window.
- One job runs at a time. A dirty marker is written when a job starts.
- After each job the bench calls `sprite-env checkpoints restore <pristine>`, which restarts the environment on the
  pristine checkpoint. Home polls `/health` until the bench reports *pristine* before it sends the next file.
- The bench finds its pristine checkpoint by comment (`ATTIC pristine <family>`), so the service definition lives
  inside the checkpoint it restores to.
- Job files are staged in `~/jobs`, inside the checkpointed overlay, so a restore removes every trace of them.

Home therefore holds no API keys and no Sprites token. `/proof` reports the one door-code file by path, never by value.

## Measurements per family

| Family | Recipe | What the Fidelity Card measures |
|---|---|---|
| Office | ATTIC RTF / WordPerfect 5.1 readers, LibreOffice headless (macros disabled), `wpd2text`/`wps2text`/`mwaw2text`, `pdftotext` | exact normalised text match, character error rate, agreement between independent readers |
| Image | ATTIC PCX/TGA decoders, Pillow, ImageMagick | pixel SHA-256, two-decoder agreement, lossless PNG round trip |
| Audio | ATTIC WAV reader with header repair, ffmpeg FLAC | PCM SHA-256, FLAC decode-back match, duration, sample rate, non-silence ratio, waveform |
| Database | ATTIC dBASE reader, mdbtools | row count against header, CSV round trip, per-column checksums |
| Archive | bounded ZIP expander (traversal, zip-bomb and junk filters, CRC check), unar, 7z | CRC verification; each child re-enters intake |
| Programs | kept byte-for-byte | Open live in DOSBox-X |
| Unknown | decoders promoted from the Unknown Lab | printable ratio, word-shape ratio, common-word ratio, exact match against a reference |

## Live emulation

`workbench/live_server.py` owns the DOS workbench's HTTP port and sits in front of websockify.

1. Home starts a session with a signed `POST /session`, which carries the file.
2. The gateway restarts DOSBox-X with that file and returns a one-time viewer URL.
3. The WebSocket opens only with that session's token.
4. After 10 idle minutes the session ends and the Sprite restores its pristine checkpoint.

## The Unknown Lab

1. `home/attic/lab/run_lab.py` gathers the unrecognised samples, hexdumps and a research dossier
   (Apify `rag-web-browser` plus an Ollama summary when those connectors are granted).
2. The workspace goes to the Lab bench's `/agent` endpoint. There, Claude Code writes `decode.py` against the
   Anthropic connector, inside a gateway-only sandbox.
3. `lab/evaluate.py` scores the decoder on every sample. A passing decoder waits for one owner click
   (`lab/promote.py`), which adds it to the shelf and re-queues every matching file.
4. Promoted decoders travel with each later job, so the next file of that format rescues on the workbench.

## Connectors

Connectors are discovered at runtime from `GET https://api.sprites.dev/v1/gateway/list` and granted by Sprite label.
Box is granted only to `attic-home`: from Home the gateway answers 200, from a workbench 403.

## Platform facts ATTIC builds on

All of these were checked on the live platform:

- Restoring an older checkpoint keeps newer checkpoints, so per-family pristine checkpoints coexist on one workbench.
- `sprite-env checkpoints restore` works from inside a Sprite and restarts it on the checkpoint.
- `/tmp` lives outside the checkpointed overlay, so ATTIC stages jobs in `~/jobs`.
- Network policy (`POST /v1/sprites/{name}/policy/network`) blocks external DNS and TCP. The gateway stays reachable when `api.sprites.dev` is allowed.
- The Sprite proxy carries WebSockets end to end, which is what Open live relies on.
