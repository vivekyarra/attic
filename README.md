<div align="center">

<img src="docs/assets/hero.png" alt="ATTIC landing page" width="860">

# ATTIC

### Every file your family can't open anymore gets a computer that can still open it.

A personal digital archivist that gives every obsolete file format its own working computer on **Fly.io Sprites**:
it opens old files in hardware isolation, migrates them to open formats, **proves** what survived, and keeps each
working computer checkpointed on a shelf that sleeps for free.

[![Live demo](https://img.shields.io/badge/Live_demo-attic--home.sprites.app-476344?style=for-the-badge)](https://attic-home-b64rk.sprites.app/demo)
[![Demo video](https://img.shields.io/badge/Demo_video-90s-a0472c?style=for-the-badge)](docs/assets/attic-demo.mp4)
[![Proof](https://img.shields.io/badge/Live_proof-all_green-243e2e?style=for-the-badge)](https://attic-home-b64rk.sprites.app/proof)

![Built on Fly.io Sprites](https://img.shields.io/badge/Built_on-Fly.io_Sprites-8b5cf6)
![Connector](https://img.shields.io/badge/Connector-Box-0061d5)
![Tests](https://img.shields.io/badge/tests-50_passing-2ea44f)
![Benchmark](https://img.shields.io/badge/false_claims-0-2ea44f)
![License](https://img.shields.io/badge/license-MIT-blue)

**Hacksgiving 2026 · Fly.io**

</div>

---

## The problem

Every family has a box of files that still exist but no longer open: a grandparent's WordPerfect letters, a
voicemail saved in 1999, paint-program pictures, a dBASE family tree, a floppy backup, a DOS program a parent
wrote. Vint Cerf calls it the **digital dark age**. Institutions answer it with emulation services and full-time
archivists. Families have had nothing.

## What ATTIC does

| | |
|---|---|
| 📥 **Bring files in** | Point ATTIC at a Box folder, or try the public demo attic. Archives expand, and every file inside gets its own rescue. |
| 🔎 **Identify** | Magic bytes, signatures and `file(1)` decide what each file really is, whatever its name says. |
| 🖥️ **Rescue on a real computer** | Each file opens on an isolated **workbench Sprite** with LibreOffice, libwpd, ImageMagick, ffmpeg, mdbtools and unar, then migrates to ODT/PDF, PNG, FLAC/WAV or CSV. |
| 🔬 **Prove it** | A **Fidelity Card** shows measured results: exact text match, pixel-exact images, sample-exact audio, row-exact tables. *Rescued* only when proven. |
| 🧼 **Start clean, every time** | After every file the workbench restores its pristine checkpoint, so each file opens on a fresh machine. |
| 🕹️ **Open live** | Programs run as they did in 1991: DOSBox-X on a Sprite, streamed to your browser over noVNC. |
| 📦 **Deliver** | Original copy, open-format renditions and an `attic.json` provenance sidecar land in Box under `ATTIC — Rescued/`. |
| 🔍 **Find** | Everything rescued becomes searchable. |
| 🧪 **Unknown Lab** | Unrecognised formats go to a lab where a coding agent writes a decoder. Code tests it, one human click promotes it, and the shelf learns the format. |

<table>
<tr>
<td><img src="docs/assets/fidelity-card.png" alt="Fidelity card"></td>
<td><img src="docs/assets/open-live.png" alt="Open live: DOSBox-X in the browser"></td>
</tr>
<tr>
<td align="center"><b>Fidelity Card</b>: every number is computed by code</td>
<td align="center"><b>Open live</b>: a 1991 DOS program running on a Sprite</td>
</tr>
<tr>
<td><img src="docs/assets/proof.png" alt="Live proof page"></td>
<td><img src="docs/assets/shelf.png" alt="The shelf"></td>
</tr>
<tr>
<td align="center"><b>/proof</b>: live checks, not screenshots</td>
<td align="center"><b>/shelf</b>: the museum of working computers</td>
</tr>
</table>

## Architecture

```mermaid
flowchart LR
  Box[(Box folder)] -->|Box connector| Home
  Demo[(Demo attic)] --> Home
  subgraph Home["attic-home Sprite · zero API keys"]
    Q[Ledger + job queue] --> ID[Identify + triage]
    ID --> V[Verify + decide]
    V --> D[Deliver to Box]
    V --> S[Search index]
    V --> L[Shelf ledger]
  end
  ID -->|signed job| WB["attic-shelf-general<br/>workbench Sprite<br/>LibreOffice · ffmpeg · ImageMagick"]
  WB -->|renditions + measurements| V
  WB -.->|self-restore| CP[(Pristine checkpoint)]
  Home -->|Open live| DOS["attic-shelf-dos<br/>DOSBox-X → noVNC"]
  Home -->|unknown format| LAB["Unknown Lab<br/>agent writes decode.py"]
```

1. **Home** (`home/attic/`) is the web app, job queue and ledger. It holds no API keys: every outside service goes through the Sprites connector gateway.
2. Home sends each file to a **workbench Sprite** (`workbench/bench_server.py`) as an HMAC-signed job. The workbench runs the family recipe, measures the result and returns renditions with SHA-256 hashes.
3. The workbench **restores its pristine checkpoint** after every job (`sprite-env checkpoints restore`). Home waits for it to report pristine before sending the next file.
4. Home re-hashes everything, applies the deterministic outcome policy (`home/attic/policy.py`), writes the sidecar, delivers to Box, indexes the text and records the workbench on the shelf.

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## How the agent works

```
INTAKE → IDENTIFY → TRIAGE → RESCUE → VERIFY → DELIVER → INDEX → SHELVE → sleep
                                 │
                       unknown format → UNKNOWN LAB → human promotes → shelf learns
```

- **Recipes per format family** (`workbench/`): `office.py`, `image.py`, `av.py` (with WAV header repair), `db.py`, `archive.py`, `learned.py`. Each method ships with its own measurement code.
- **Two independent readers** where possible: the ATTIC PCX/TGA decoders cross-check Pillow, ATTIC's WordPerfect reader cross-checks LibreOffice and `wpd2text`, and every FLAC is decoded back and compared sample for sample.
- **Deterministic decisions**: thresholds live in `policy.py`. A model verdict (TypeSafe Jev) can lower an outcome but never raise it.
- **The Unknown Lab** (`home/attic/lab/`) prepares samples, hexdumps and a research dossier, runs a coding agent in the Lab bench, scores the decoder, and waits for one human click. Promoted decoders travel with every later job, so the next file of that format rescues warm on the workbench.

## Built on Fly.io Sprites

| Sprites feature | How ATTIC uses it | Where |
|---|---|---|
| Full persistent Linux computers | Real toolchains installed once per workbench | `workbench/bootstrap/general.sh` |
| Hardware isolation | Old, untrusted files open on a microVM that holds nothing of yours | `workbench/bench_server.py` |
| Checkpoints and restore | Pristine checkpoint per family, self-restored after every file | `bench_server.schedule_restore` |
| Network policy | Workbenches: deny-all, or gateway-only for the Lab. Home: gateway plus its benches | `deploy/deploy.sh` |
| Services and wake-on-HTTP | Home app, bench and live gateway run as services and wake on request | `deploy/deploy.sh` |
| Public URLs | Open live streams DOSBox-X to the browser through the Sprite URL | `workbench/live_server.py` |
| Labels and connectors | Box granted only to `attic-home`; workbenches get nothing | `home/attic/clients/` |
| Sleep | The whole museum sleeps between visits | `/shelf` |

## Connectors

| Connector | Role in ATTIC |
|---|---|
| **Box** (live) | Intake from any Box folder, and delivery of rescued copies plus provenance sidecars to `ATTIC — Rescued/` |
| TypeSafe Jev | Calibrated triage and fidelity verdicts |
| Pinecone | Semantic search across rescued content |
| Apify | Format research for the Unknown Lab |
| Ollama Cloud | Dossier summaries for the Unknown Lab |
| Anthropic | Claude Code as the Unknown Lab's decoder-writing agent |

Connectors are discovered at runtime from the gateway (`GET /v1/gateway/list`) and granted by Sprite label, so a new
grant in the Fly dashboard switches the matching feature on with no redeploy. Setup: [deploy/connectors.md](deploy/connectors.md).

## Benchmark

Measured on the live workbench Sprite against two common approaches, with ground truth re-checked independently:

| System | Verified faithful | False claims |
|---|---|---|
| **ATTIC** | **82%** | **0** |
| LibreOffice on every file | 27% | 0 |
| Naive conversion script | 55% | 5 |

Full table and per-file results: [docs/BENCHMARK.md](docs/BENCHMARK.md).

## Verify it yourself

1. Open the [demo attic](https://attic-home-b64rk.sprites.app/demo), rescue any file and watch the live timeline.
2. Read its Fidelity Card, then download the `attic.json` sidecar and compare the hashes.
3. Rescue **OKAFOR.COM** and press **Open live**.
4. Open [/proof](https://attic-home-b64rk.sprites.app/proof): it runs a secret scan, a workbench egress probe, connector discovery and a re-hash of every original right now.
5. Re-run the benchmark: `python corpus/build_corpus.py && python eval/run_eval.py`.

## Tech stack

**Platform:** Fly.io Sprites (services, checkpoints, network policy, labels, connectors) · **Backend:** Python, FastAPI, SQLite (WAL, FTS5) ·
**Workbench:** LibreOffice 26.2, libwpd/libwps/libmwaw, ImageMagick, Pillow, ffmpeg, mdbtools, unar, DOSBox-X, Xvfb, x11vnc, noVNC ·
**Frontend:** vanilla JS + CSS, Server-Sent Events, light/dark themes · **Connectors:** Box

## Quick start

```bash
git clone https://github.com/vivekyarra/attic && cd attic
pip install -r requirements-dev.txt
make corpus            # builds the demo collection
make run               # http://localhost:8080 → Demo attic
make test              # 50 tests
```

Deploy to your own Sprites (after `sprite login`):

```bash
./deploy/deploy.sh     # creates attic-home, attic-shelf-general, attic-shelf-dos
```

The owner token prints once in the Home service log. Use it at `/attic` to bring in your own Box folder.

## Project structure

```
home/attic/        Home Sprite: FastAPI app, pipeline, policy, proof, Unknown Lab, connector clients, UI
workbench/         Workbench Sprites: recipes per format family, bench service, live DOS gateway, bootstrap
corpus/            Demo collection builder with exact ground truth (CC0)
eval/              Benchmark against baselines
deploy/            One-command Sprites deployment and connector setup
tests/             50 tests: recipes, pipeline, bench protocol, Lab, security
docs/              Architecture, benchmark, screenshots and demo video
```

## License

MIT. Built for Hacksgiving 2026 on Fly.io Sprites.
