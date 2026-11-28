# VERIFY_LOG

Every **VERIFY** item from the spec, how it was checked, and the result. "Live" means it was checked
against the real Fly.io platform (org `yarra-vivek`, Sprites CLI 2026-11-03) on 2026-11-28/29.

| # | Item | How it was checked | Result |
|---|---|---|---|
| 1 | `GET /v1/gateway/list` shape | `curl` from inside `attic-home` | **Live ✓** Top-level keys `connections` and `available`. A connection has `provider`, `gateway_base_url`, `scopes`, `usage_snippet`. `gateway_base_url` may omit a connection id, and the parser accepts both forms. |
| 2 | Connector provider slugs | same listing (`available`) | **Live ✓** `box`, `typesafe`, `pinecone`, `apify`, `ollama`, `anthropic`, `agentmail`, `assemblyai`, `deepgram` and `huggingface` all exist. |
| 3 | Box limits and routing | Fly dashboard Box connector page | **Live ✓** Uploads max 50 MiB, no chunked upload. Downloads max 64 MiB per response (use Range). Deletion and sharing are not forwarded. |
| 4 | Sprites REST: exec exit frame `03 <code>` | docs + unit tests on recorded frames | ✓ `01` stdout, `02` stderr, `03` exit. HTTP 200 alone is not success. |
| 5 | REST checkpoints / restore / fs / network policy | Fly API docs + `sprite api` | **Live ✓** Create is `POST /v1/sprites/{n}/checkpoint`, restore is `POST …/checkpoints/{id}/restore` (NDJSON `info/complete/error`). `fs/read` and `fs/write` need `workingDir`. Network policy is `POST …/policy/network` with `{"rules":[{"action","domain"}]}`. |
| 6 | **Does restoring vN delete newer checkpoints?** | create v3, v4 → restore v3 → list | **Live ✓ No.** v4 survives, and Fly adds an automatic `pre-restore` checkpoint. Per-family pristine checkpoints work in compact mode. |
| 7 | Restore restores the sentinel | sentinel file A/B test | **Live ✓** A full CLI restore took about 20 s. |
| 8 | **`/tmp` is outside the checkpoint** | a file written to `/tmp` survived a restore | **Live ✓ (gotcha)** Jobs are staged in `~/jobs`, inside the overlay. |
| 9 | Self-restore from inside a Sprite | `sprite-env checkpoints restore vN` from exec | **Live ✓** It returns immediately and restarts the environment on the checkpoint. This is the basis of the bench model. |
| 10 | Network policy enforcement | `/proof` probe from the workbench | **Live ✓** With deny `*`: external DNS and TCP fail. With allow `api.sprites.dev` + deny `*`: the gateway answers 200 and external hosts stay blocked. |
| 11 | `sprite-env services create` flags | used in `deploy/deploy.sh` | **Live ✓** `--cmd`, comma-separated `--args`/`--env`, `--dir`, `--http-port`, `--duration`. Only one HTTP-port service per Sprite. |
| 12 | CLI: `create --skip-console`, `config update --label/--clear-labels/--url-auth public`, `--json list`, `exec --stdin/--no-stdin`, `api <path> -- <curl args>` | `deploy/deploy.sh` run | **Live ✓** On Git Bash, set `MSYS_NO_PATHCONV=1` or `sprite api` paths get mangled. |
| 13 | Package names on the image (Ubuntu 26.04) | `apt-cache policy` on the workbench | **Live ✓** All exist except `p7zip-full`, which is replaced by `7zip`. LibreOffice 26.2, libwpd/libwps/libmwaw tools, tesseract 5.5, ffmpeg 8, mdbtools, unar, dosbox-x, xvfb, x11vnc, novnc, websockify. |
| 14 | Python on the image | `python3 --version` | **Live ✓** `python3` on PATH is pyenv 3.13 without Pillow; `/usr/bin/python3` is 3.14 with python3-pil. Services use `/usr/bin/python3`, and the eval now fails loudly if Pillow is missing. |
| 15 | Free-plan Sprite limit | Fly dashboard | **Live ✓** 3 Sprites: `attic-home`, `attic-shelf-general` (also the Lab), `attic-shelf-dos`. |
| 16 | Claude Code on Sprites | `which claude` | **Live ✓** 2.1.319 is preinstalled at `~/.local/bin/claude`. |
| 17 | Live emulation through the Sprite proxy | WebSocket handshake + browser | **Live ✓** `101 Switching Protocols` through `fly.io` and DOSBox-X rendered in noVNC. |
| 24 | **Box connector end to end** | free personal Box account, granted by label `attic-home` | **Live ✓** Home gets 200 and the workbench 403 (least privilege). The usage snippet documents `2.0/folders/{id}/items`, `2.0/files/{id}/content` and `upload/files/content`. A live intake of 5 files from `Okafor Attic (ATTIC demo)` delivered to `ATTIC — Rescued/<source>/<file>/`, and all 12 delivered files matched their sidecar hashes after downloading them back. |
| 18 | TypeSafe `/v1/systemone` schema | needs a TypeSafe connector | **Pending connector.** The client parses defensively and raises `JevUnavailable` on any unknown shape. |
| 19 | Pinecone data-plane routing | needs a Pinecone connector | **Pending connector.** FTS5 fallback is always on. |
| 20 | Apify / Ollama via gateway | needs connectors | **Pending connector.** |
| 21 | Claude Code via the Anthropic connector | needs an Anthropic connector | **Pending connector.** The bench sets `ANTHROPIC_BASE_URL=<gateway_base_url>` and a placeholder key. |
| 22 | siegfried | not installed | Identification uses magic bytes + `file(1)`; the PUID stays null. |
| 23 | Keep-awake (Tasks API) | docs: `POST /v1/tasks` on `/.sprite/api.sock` | Documented. Not needed yet: jobs are short and inbound HTTP keeps Home awake. |

## Live results

- Home: https://attic-home-b64rk.sprites.app (mode `sprite`). `/proof` passes every check, Box connector included.
- A demo rescue of `VOICEMAIL_BROKEN.WAV` ran Home → `attic-shelf-general` → Home and came back `rescued`, with every PCM sample verified. The bench restored pristine afterwards.
- `make eval` on the live workbench with real LibreOffice: ATTIC faithful 82%, **false-faithful 0**. soffice-on-everything managed 27%; the naive script 55% with 5 false-faithful.
- Open live: `OKAFOR.COM` (a real 16-bit DOS program from the corpus) runs in DOSBox-X on `attic-shelf-dos`, viewed in the browser.
- 48 offline tests pass, including learned decoders travelling with bench jobs, Home ↔ bench over real HTTP with a simulated self-restore and the Lab agent round trip.
- Live rescue run across families on `attic-shelf-general` (2026-11-28): WordPerfect letter, 24-bit PCX, dBASE table and corrupted voicemail all came back `rescued`. The bold RTF and both ZIP children came back `partial` (no reference), the mystery format `could_not_rescue`, and the DOS program `kept_as_is`. `/proof` integrity re-hash passed for all 10 items.
- Cost guard: `/shelf` no longer wakes workbenches (it renders from Home's ledger), and the `/proof` egress probe is cached for 10 minutes. Recorded Sprite usage after a full day of building: 0 CPU-seconds billed.
