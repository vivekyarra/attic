# ATTIC

> **Every file your family can't open anymore gets a computer that can still open it.**

ATTIC is a personal digital archivist built on Fly.io Sprites. Point it at a Box folder of old
files. For each obsolete format it uses a workbench Sprite that can open it: the workbench opens
the file in hardware isolation, migrates it to an open format, **measures** what survived, and
leaves the original byte-identical. Formats nothing understands go to the **Unknown Lab**, where
a coding agent writes a decoder in a sandbox. Code tests the decoder, and one human click puts it
on the shelf.

*Hacksgiving 2026 entry. Built during Hacksgiving week; first commit 2026-11-29 (`b7f9ad8`).*

## Try it locally (2 minutes)

```bash
pip install -r requirements-dev.txt
make corpus          # builds the synthetic "Okafor Attic" demo corpus (CC0)
make run             # http://localhost:8080  → Demo attic → rescue any sample
make test            # 42 tests
make eval            # benchmark vs two naive baselines → EVAL.md
```

On Windows PowerShell: `$env:ATTIC_GATEWAY="off"; python -m uvicorn --app-dir home attic.server:app --port 8080`.

The owner token is printed once on first start (`ATTIC owner token (shown once): …`). Use it at `/attic`.

## What is real today

| | Local (`make run`) | Sprites deployment |
|---|---|---|
| Identify → rescue → measure → Fidelity Card | ✅ office, image, audio, dBASE, ZIP expansion, programs kept as-is | same runner, executed on the workbench via the Sprites exec/fs API |
| Pristine checkpoint restore before *and* after every file | — (subprocesses, no isolation claimed) | ✅ `SpriteClient.rescue` refuses to run unless egress is deny-all |
| Jev triage + faithful verdict | "Jev: not connected" shown honestly | via TypeSafe connector (**schema VERIFY**) |
| Search | SQLite FTS5 | Pinecone via connector (**routing VERIFY**), FTS5 fallback |
| Unknown Lab | prepares task + samples; runs any agent set in `ATTIC_LAB_AGENT`; deterministic evaluation, human promotion, re-rescue of matching items | Claude Code on `attic-lab` via `deploy/lab_agent_sprite.sh` |
| `/proof` | keyscan, integrity re-hash, eval, credentials statement | + live connector list, workbench egress probe, checkpoint ledger, sleep state |

Live platform checks (Phase 0 in the spec) need a Fly account, connectors and a scoped token.
They have **not** been run from this repository yet. `VERIFY_LOG.md` lists each one with its status.

## Benchmark

See [EVAL.md](EVAL.md). On the ground-truth corpus ATTIC has **0 false-faithful** results. The
naive script claims success on everything it touches and is wrong 5 times. Every `rescued` needs
ground truth that code checked; without a reference, the most ATTIC will say is `partial`.

## How it works

```mermaid
flowchart LR
  Box[(Box folder)] -->|connector| Home
  Demo[(corpus/)] --> Home
  subgraph Home[attic-home Sprite]
    Q[SQLite ledger + queue] --> ID[identify + Jev triage]
    ID --> V[verify: Jev can only lower outcomes]
    V --> IDX[FTS5 / Pinecone]
    V --> SH[shelf ledger]
  end
  ID -->|restore pristine, write file, exec runner, read outputs, restore| WB[attic-shelf-* workbench<br/>deny-all egress, no connectors]
  WB --> V
  Home -->|unreadable| LAB[attic-lab<br/>gateway only]
  LAB -->|decode.py → tests → human click| SH
```

- `workbench/` runs on workbench Sprites: `runner.py` dispatches to `office.py`, `image.py`,
  `av.py`, `db.py`, `archive.py` and `learned.py`. Every method produces measurements, not just files.
- `home/attic/` is the Home app: `server.py` (API + UI), `worker.py` (pipeline), `policy.py` (every
  threshold), `lab/`, `proof.py`, `keyscan.py`, `clients/` (gateway, Box, Jev, Ollama/Pinecone/Apify, Sprites).
- `deploy/` holds the Sprite creation script, connector checklist, Lab bridge and live break tests.

## Why only on a Sprite

Old files are untrusted input. A workbench is a full Linux computer with real toolchains, isolated
in its own microVM. It is restored to a pristine checkpoint before every file, has no network
egress and holds no secrets, and it sleeps at near-zero cost between visits. The Home Sprite holds
no API keys: every outside service goes through the connector gateway. The one exception is a
Sprites token limited to `attic-*` names, which `/proof` reports by path and scope, never by value.

## Honest limitations

- Not yet run against live Sprites from this repo. See `VERIFY_LOG.md`.
- LibreOffice is not on the dev machine that produced `EVAL.md`, so the `soffice` baseline shows 0%.
  Re-run `make eval` on the office workbench image.
- The waveform image stands in for a spectrogram (`DECISIONS.md`).
- Live emulation (`Open live`) needs a `dos` workbench with the VNC service and `ATTIC_LIVE_URL` set.
  Until then the button is hidden.
- AgentMail summaries, transcripts, `mac-classic`, recipe commons and Box webhooks (P1/P2) are not built.

## AI assistance

The spec and code were written with AI coding agents (Codex, Claude Code) under human direction.
Everything a Fidelity Card shows is computed by code. Any AI-written prose is labelled.

MIT licensed.
