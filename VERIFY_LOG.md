# VERIFY_LOG

Every **VERIFY** item from the spec, what was checked, and the result. "Not run" means it
needs the live Fly account and has not been checked yet. Code that depends on it degrades
honestly until it is checked.

| # | Item | How to check | Status |
|---|---|---|---|
| 1 | `GET /v1/gateway/list` shape (`gateway_base_url`, `provider`, `scopes`) | `curl` from attic-home | Not run. The parser walks any JSON and accepts only `https://api.sprites.dev/v1/gateway/<p>/<id>` URLs |
| 2 | Box `GET /2.0/folders/{id}/items`, `/files/{id}/content` via connector | `/api/sources/box` with a test folder | Not run |
| 3 | Box upload host routing (`upload.box.com`) | connector detail page | Not run. Upload disabled (DECISIONS) |
| 4 | TypeSafe `/v1/systemone` request/answer schema, choice and score types | `GET /v1/models`, then one call | Not run. The client parses defensively and raises `JevUnavailable` on any unknown shape |
| 5 | Pinecone data-plane path through the gateway; hosted embedding model; rerank | list indexes, upsert one record | Not run. FTS5 fallback is always on |
| 6 | Apify `run-sync-get-dataset-items` via connector within 120 s | one research query | Not run |
| 7 | Ollama `/v1/models`, `/v1/chat/completions` | list models | Not run |
| 8 | Claude Code base-URL env vars for the Anthropic connector | gateway docs | Not run |
| 9 | Sprites REST: exec exit frame `03 <code>` | unit-tested against recorded frames (`tests/test_security.py`) | Logic verified offline; live not run |
| 10 | Sprites REST: `checkpoints/{id}/restore` stream, `fs/write`, `fs/read`, `policy/network` | Phase 0 spike | Not run |
| 11 | Does restoring vN delete newer checkpoints? (decides compact mode) | create v1, v2, restore v1, list | Not run. Compact mode uses one pristine checkpoint either way |
| 12 | Network policy API/CLI | set deny `*` on a bench, run `SpriteClient.probe` | Not run. Remote rescue refuses unless the policy reads deny-all |
| 13 | `sprite create/exec/labels/config` CLI flags used in `deploy/deploy.sh` | `sprite --help` | Not run |
| 14 | Ubuntu package names in `workbench/bootstrap/general.sh` | `apt-cache policy` on the image | Not run |
| 15 | siegfried install (.deb from GitHub releases) | install on a bench | Not run. Identification uses magic bytes + `file(1)` without it |
| 16 | LibreOffice macro-security config keys | open a macro document headless | Profile written (`DisableMacrosExecution`, `MacroSecurityLevel=3`); not tested live |
| 17 | Keep-awake lease while jobs run | Tasks API docs | Not run, not implemented |
| 18 | Ruffle headless export | Ruffle docs | Not run. `flash` returns could-not-rescue |
| 19 | Python version on the Sprite image | `python3 --version` | Not run. Code targets 3.11+ (tested on 3.11.6) |
| 20 | Sprite usage/cost API for `/proof` | API docs | Not run. `/proof` shows the asleep count from the Sprite list |

## Verified offline (this repo)

- 42 tests: corpus outcomes, false-faithful guard (no reference → never `rescued`), WAV header repair, ZIP traversal and bomb limits, owner/demo isolation, rate limits, Jev outage backoff, Lab evaluate → promote → re-rescue → warm rescue, keyscan, exec exit-frame parsing.
- `make eval`: ATTIC false-faithful = 0 on 11 ground-truth files; naive baseline = 5.
- `make keyscan`: 0 findings in the source tree.
