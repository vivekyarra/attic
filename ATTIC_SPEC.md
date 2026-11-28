# ATTIC — Product & Build Specification

> **Every file your family can't open anymore gets a computer that can still open it.**

Fly.io Hacksgiving 2026 entry. Target: Grand Prize.
This document is the single source of truth for autonomous coding agents (Codex, Claude Code). Read it top to bottom before writing code. Where this spec says **VERIFY**, you must confirm the fact against live docs or a live call before relying on it. Never invent an endpoint, flag, package name or SDK class. If something marked VERIFY turns out to be false, adapt the design and record the change in `DECISIONS.md`.

---

## 0. Instructions to the building agent

1. Read, in order: this file, `https://fly.io/sprites/agent-ready.md`, `https://docs.fly.io/sprites/concepts/connectors.md`, `https://docs.fly.io/llms.txt` (Sprites sections: services, checkpoints, network policy, API).
2. Never put an API key, OAuth token or password into the repo, the Sprite's environment, or a log. All outside services go through the Sprites connector gateway: `https://api.sprites.dev/v1/gateway/<provider>/<connection_id>/<path>`, with **no** Authorization header. The single exception is the Sprites API token (see §6.3), and it is handled exactly as specified there.
3. Discover connectors at runtime with `GET https://api.sprites.dev/v1/gateway/list` from inside a Sprite. Do not hardcode connection IDs; read them from that list and cache them in SQLite.
4. Work in the phase order of §14. Each phase has acceptance tests. Do not start a phase until the previous one passes.
5. Ambition rule: P0 must ship. P1 should ship. P2 is the moonshot — attempt it only after P0+P1 pass, and never let it break P0.
6. Honesty rule: the product never claims a rescue is faithful unless it measured it. "Could not rescue" is a first-class, well-designed result, not an error page.
7. Keep a `DECISIONS.md` (every deviation from this spec, one line each, with reason) and a `VERIFY_LOG.md` (each VERIFY item, what you checked, result).

---

## 1. The vision

Somewhere in every family there is a shoebox of floppies, a burned CD labeled "PHOTOS 2001", a folder of `.wpd` letters, a dead relative's ClarisWorks recipes, a voicemail saved as `.amr`, a kid's Flash animation from 2006. The files still exist. Nothing can open them. This is the **digital dark age**, and it is happening to ordinary people right now, one format at a time.

Institutions solve this with "emulation as a service" and full-time digital archivists (e.g. Yale's EaaS deployment for library CD-ROMs). Individuals have nothing. The closest thing today is one determined person sitting with an AI for weeks, reverse-engineering MacWrite by hand.

**ATTIC is a personal digital archivist that owns a museum of working computers.**

- Point it at a Box folder of old stuff.
- For every format it meets, ATTIC builds a **Sprite that can open it** — installs converters or emulators, opens the file in hardware isolation, migrates it to an open format, and **proves** what survived and what was lost.
- It then **checkpoints that working computer onto a shelf and lets it sleep**. A computer that can open 1996 WordPerfect now costs almost nothing to keep forever, and wakes in under a second the next time a `.wpd` arrives.
- For formats no tool understands, ATTIC opens an **Unknown Lab**: an agent researches the format, writes a decoder inside a sandbox, tests it, and — if it works — adds that decoder to the shelf as a new skill.
- You can always go back to the **original experience**: open the old file live in your browser, running in its emulated machine, from the Sprite's URL.
- Everything rescued becomes **searchable by meaning**: "the letters grandpa wrote about the farm."

### Why this can only exist on a Sprite

| Sprite primitive | What ATTIC uses it for |
|---|---|
| Full persistent Linux computer | `apt install` arbitrary converters/emulators; keep them installed |
| Hardware isolation (Firecracker microVM) | Old files are untrusted (Word 97 macro viruses, malformed headers); open them on a box holding nothing of yours |
| ~1s whole-filesystem checkpoint/restore | Each verified "computer that opens format X" is a checkpoint. Restore to a pristine opener before every file |
| Sleep to ~$0, wake on HTTP | A museum of computers that costs nothing between visits |
| Public URL per Sprite | Live emulator in the browser via noVNC |
| Network policy set from outside | Workbenches can reach only the gateway; a malicious old file has nowhere to phone home |
| Connectors | Box, Pinecone, Apify, TypeSafe Jev, Ollama, Anthropic — zero keys on any Sprite |

The pitch line for judges: **"Most agents use a Sprite as a server. ATTIC uses Sprites as what they are: computers. It collects them."**

### The Thanksgiving story

Thanksgiving is when people go home, open the closet, and find the box of disks. ATTIC is built for that moment: you photograph nothing, upload the disk images and files to Box from Mom's house, and by the time pie is served the family is reading Grandpa's letters again.

---

## 2. Users and jobs to be done

**Primary persona — "The family archivist" (Priya, 38).** Inherited her late father's files: a Zip of `.wpd` letters, `.pcd` PhotoCD images, a `.cwk` recipe book, a few `.amr` voicemails, a `.dsk` floppy image. She is technical enough to use Box, not to configure DOSBox.

Jobs:
1. "Tell me what's in here and what's at risk." (inventory + triage)
2. "Make it openable on my phone today." (migration to open formats)
3. "Show me it's really all there." (fidelity proof)
4. "Let me see it the way Dad saw it." (live emulation)
5. "Help me find things." (semantic search)
6. "Keep it that way." (shelf persists; re-rescue when better tools appear)

**Secondary persona — the judge.** Must understand the whole thing in 90 seconds and verify the claims in 5 minutes on `/proof`.

Non-goals: reading physical media (we accept disk *images*), DRM circumvention, recovering deleted data, pirated software/ROMs.

---

## 3. Product surface (what the user sees)

A single web app served by the Home Sprite. Aesthetic: warm, archival, "museum label" — off-white cards, serif headings, small-caps metadata, a subtle wood/attic palette. Must support light and dark mode. Mobile-friendly.

### 3.1 Pages

| Route | Auth | Purpose |
|---|---|---|
| `/` | public | Landing: tagline, 30-second loop video/GIF, "Try the demo attic", how it works, link to `/proof` |
| `/demo` | public, rate-limited | A shared **demo attic** with the sample corpus (§11). Visitors can trigger a real rescue of a sample file and watch it live. Never touches the owner's Box |
| `/attic` | owner | Grid of all items: thumbnail, original name, detected format, state chip (`found → identified → rescuing → rescued / partial / could-not-rescue`), risk badge |
| `/item/:id` | owner (demo items public) | Side-by-side: **Original (in its machine)** vs **Rescued (open format)**. Fidelity card. Downloads. "Open live" button |
| `/shelf` | public (read-only) | **The Museum of Working Computers.** One card per workbench Sprite: what formats it opens, toolchain versions, checkpoint list with comments, last woken, total files rescued, cost asleep. Button "Wake it" opens a live noVNC session (demo shelf only for public) |
| `/lab/:id` | owner | Unknown Lab transcript: research notes, decoder code, test results, Jev verdicts |
| `/search` | owner (demo index public) | Semantic search over rescued content with snippets and links back to items |
| `/proof` | public | Machine-verifiable claims: connector list (from gateway), keyscan result (0 secrets), network policies per Sprite, checkpoint ledger with hashes, eval results, cost meter |
| `/api/*` | token | JSON API (§9) |

### 3.2 The Fidelity Card (signature UI element)

```
┌──────────────────────────────────────────────────────────┐
│ LETTER_TO_RUTH.WPD                     WordPerfect 5.1    │
│ Identified by: siegfried (PRONOM x-fmt/44) + magic bytes  │
├──────────────────────────────────────────────────────────┤
│ RESCUED AS   letter_to_ruth.odt · .pdf · .txt             │
│ METHOD       migration: libwpd 0.10.x  (workbench: office)│
│ GROUND TRUTH emulation: WordPerfect render in DOSBox-X     │
├──────────────────────────────────────────────────────────┤
│ Text preserved      99.6%   (CER 0.4% vs emulator OCR)    │
│ Layout preserved    0.91    (SSIM, page 1)                │
│ Footnotes           2 of 2  ✓                             │
│ Lost in migration   underline style on 3 words            │
│ Jev: faithful?      0.94  (confidence 0.88)               │
├──────────────────────────────────────────────────────────┤
│ Original untouched · sha256 3f2a…  · checkpoint v7        │
│ [Open live in 1991]  [Download]  [Re-run]  [Why?]         │
└──────────────────────────────────────────────────────────┘
```

Rules: every number on the card is computed by code, never generated by an LLM. Jev gives probabilities; LLMs only write prose explanations, and those are labeled "explanation".

### 3.3 Notifications
When a batch finishes, email a summary through the **AgentMail** connector (P1): "47 files found · 41 rescued · 4 partial · 2 could not be rescued (here's why)".

---

## 4. Supported formats

Families map 1:1 to workbench Sprites. Tool and package names marked VERIFY must be confirmed with `apt-cache policy <pkg>` / upstream releases on the target Sprite image (Ubuntu-based; VERIFY version).

| Family / Workbench | Formats (examples) | Migration path | Ground-truth / emulation path | Priority |
|---|---|---|---|---|
| `office-legacy` | WordPerfect `.wpd/.wp5`, MS Works `.wps`, old Word `.doc` (incl. Word 95/97), ClarisWorks/AppleWorks `.cwk`, MacWrite, WriteNow, RTF variants | libwpd (`wpd2odt`/`wpd2html`/`wpd2text`), libwps (`wps2*`), libmwaw (`mwaw2*`), LibreOffice headless `soffice --convert-to odt,pdf` (VERIFY each binary name) | DOSBox-X + FreeDOS for DOS-era docs only where a freely licensed viewer exists; otherwise LibreOffice PDF render as the reference | **P0** |
| `image-legacy` | Kodak PhotoCD `.pcd`, old camera RAW (`.crw`, early `.nef`), PICT, MacPaint, PCX, TGA, IFF/ILBM, WMF/EMF | ImageMagick / GraphicsMagick, LibRaw `dcraw_emu`, netpbm; output PNG + JPEG + TIFF master | Render at native resolution; compare against reference decoders (two independent decoders must agree) | **P0** |
| `av-legacy` | `.amr` voicemails, RealMedia `.rm/.ra`, old `.avi` codecs (Indeo, Cinepak), MiniDV `.dv`, `.wav` with broken headers, `.mid` | ffmpeg (→ FLAC/Opus, MP4/H.264), fluidsynth + free SoundFont for MIDI; header repair tool written by ATTIC for broken WAV | Duration/sample-count checks, spectrogram PNG for visual diff | **P0** |
| `dos` | DOS executables, `.img`/`.ima` floppy images, DOS-era data files | mtools / `7z` to extract floppy contents | DOSBox-X + **FreeDOS** (legally redistributable), Xvfb + x11vnc + noVNC for live view | **P1** |
| `archive-legacy` | `.sit`/`.hqx`/`.bin` (StuffIt/BinHex/MacBinary), `.arj`, `.lzh`, `.zoo`, `.cab`, ISO/HFS CD images | `unar`/`lsar` (The Unarchiver CLI), `hfsutils`/`hfsprogs`, `7z`, `bchunk` (VERIFY) | n/a — extracted children re-enter the pipeline | **P1** |
| `flash` | `.swf` | Ruffle: render frames to PNG/MP4 (VERIFY Ruffle exporter/headless capability; fallback: run Ruffle desktop under Xvfb and record with ffmpeg x11grab) | Same as migration | **P1** |
| `db-legacy` | MS Access `.mdb`, dBase `.dbf`, Lotus 1-2-3 `.wk1/.wk3`, Quattro `.wb1` | mdbtools → CSV/SQLite; LibreOffice for `.wk*`/`.dbf` → ODS/CSV | Row counts, column checksums | **P1** |
| `mac-classic` | HyperCard stacks, classic Mac apps/documents needing the original app | stack extraction (VERIFY: `stackimport` or equivalent) → HTML/JSON | Basilisk II / SheepShaver **only with user-supplied ROM and OS** (BYO-ROM in a Box folder named `ATTIC-BYO`). Never bundle Apple ROMs | **P2** |
| `unknown-lab` | Anything unidentified | Agent-written decoder (§5.6) | Agent-written renderer + human confirmation | **P1 (basic) / P2 (full)** |

**Original files are never modified.** Every rescue produces: the original (byte-identical, hash-verified), one or more open-format renditions, a PDF/A or PNG "reference render" where meaningful, and a sidecar `attic.json` (§8.4).

---

## 5. The agent loop

ATTIC is an agent, not a converter: it decides what a file is, how to rescue it, whether the rescue is good enough, when to escalate to emulation or the Unknown Lab, and what to tell the human.

```
 Box folder ──► INTAKE ──► IDENTIFY ──► TRIAGE ──► RESCUE ──► VERIFY ──► DELIVER ──► INDEX ──► SHELVE ──► sleep
                  │            │           │          │          │          │                       │
               hash,dedupe  siegfried   Jev route   workbench  measure,   Box upload,            checkpoint
               expand       + magic     + priority  Sprite     Jev verdict sidecar               "opener vN"
               archives     + Apify                  (restore              
                            research                 pristine              
                            if unknown               first)                
                                                        │
                                              fails / low confidence
                                                        ▼
                                              ESCALATE: other method → emulation → Unknown Lab → "could not rescue"
```

### 5.1 Intake
- List the chosen Box folder recursively (`GET /2.0/folders/{id}/items`, paginated — VERIFY path shape through the Box connector).
- For each file: record Box file ID, name, size, modified time. Download via `GET /2.0/files/{id}/content`. Downloads are capped at 64 MiB per response; use HTTP `Range` for larger files and reassemble. Compute sha256. Deduplicate by hash.
- Archives and disk images are expanded on the `archive-legacy` workbench (never on Home); children re-enter Intake with `parent_id` set.
- Skip obvious system junk (`.DS_Store`, `Thumbs.db`, `__MACOSX/`, resource-fork `._*` files — but keep `._*` alongside its data fork for Mac formats that need it).

### 5.2 Identify
- Run `siegfried` (`sf -json`, PRONOM signatures) and `file --mime --brief` on the workbench. VERIFY siegfried install method (GitHub release `.deb` is expected; record exact version).
- Record PUID, MIME, extension, magic bytes (first 64 bytes hex), and agreement/disagreement between tools.
- If unidentified or tools disagree: **research** (§5.5) before triage.

### 5.3 Triage (Jev)
One Jev call per item with state = JSON of identification results + filename + parent context. Questions:
- **route** (one-of-N): `office-legacy | image-legacy | av-legacy | dos | archive-legacy | flash | db-legacy | mac-classic | unknown-lab | skip`
- **is_personal_content** (yes/no): likely made by a person (letter, photo, recording) vs. program/system file.
- **priority** (score 1–5): rescue urgency (personal + rare format + no current reader = 5).

Policy (deterministic, in code):
- If route confidence < 0.6 → run research (§5.5) and ask again once; if still < 0.6 → `unknown-lab`.
- If `is_personal_content` < 0.3 and route is `dos`/`archive-legacy` executable → mark "program, kept as-is", still preserved, lower priority.
- Process queue ordered by priority desc.

**VERIFY:** the TypeSafe Python SDK class names. The docs show `TypeSafeClient`, `client.system_one(state=..., questions={...})` and the yes/no type `Noul`, read via `.answers[key].noul`. Find the correct classes for one-of-N and score questions in the SDK/docs before coding; do not guess.

### 5.4 Rescue
On the target workbench Sprite:
1. **Restore the family's pristine checkpoint** (`sprite-env checkpoints restore <shelf-ready id>` — VERIFY restore semantics, §6.4). Every file starts on a clean machine: a malicious or malformed file can't poison the next one.
2. Copy the file in (via `sprite exec` / Sprites API file transfer — VERIFY mechanism; fallback: exec `curl` against a short-lived signed URL served by Home on the private path).
3. Run the family's **recipe** (§8.3): an ordered list of methods, cheapest/most-faithful first. Each method has a timeout (default 120 s; emulation 300 s).
4. Collect outputs into `/home/sprite/out/<item_id>/`, pull them back to Home.
5. Record tool names + exact versions + command lines into the item's provenance.

### 5.5 Research (Apify + LLM)
For unidentified or disputed formats:
- Run Apify actor `apify/rag-web-browser` through the Apify connector (`POST /v2/acts/apify~rag-web-browser/run-sync-get-dataset-items` — VERIFY path via the connector; keep under the gateway's 120 s timeout by setting `maxResults` ≤ 3 and the actor's wait/timeouts accordingly). Queries: `"<ext> file format"`, `"<magic bytes hex> file signature"`, `"<ext> site:fileformat.archiveteam.org"`.
- Summarize findings with the LLM into a **format dossier** (origin app, era, structure hints, known open-source readers). Store the dossier in SQLite and in Pinecone namespace `format-knowledge` so future identification gets smarter.

### 5.6 Unknown Lab (the moonshot inside the product)
For files no tool can read:
1. Create/restore the `attic-lab` Sprite (network policy: gateway only).
2. Give a coding agent (Claude Code is preinstalled on every Sprite; point it at the **Anthropic connector** via base-URL env vars — VERIFY the env var names the gateway docs specify for Claude Code) a bounded task:
   *"Here are N sample files of the same unknown format, their hexdumps, and a format dossier. Write `decode.py` that extracts any human-meaningful content (text, images, audio). Write `test_decode.py`. You may not access the network except the gateway. You have 20 minutes."*
3. Take a checkpoint before the agent starts. If it wrecks the machine, restore.
4. Evaluate output deterministically: extracted text must be valid UTF-8 with dictionary-word ratio above threshold; images must decode; then ask Jev `is_meaningful_content` (yes/no) and `is_complete` (score 1–5).
5. Show the human the result on `/lab/:id` and require **one click of human confirmation** before the decoder is promoted.
6. Promoted decoder → saved as a new recipe method + checkpoint comment `"learned: <format> decoder v1"`. The shelf literally learns.

Demo target for the Lab (P1): a WAV file with a corrupted header (fixable deterministically, great on camera) and a simple proprietary text container from the sample corpus. P2: a genuinely undocumented format.

### 5.7 Verify (fidelity measurement)
Per family, deterministic metrics computed on the workbench:

| Family | Metrics |
|---|---|
| office | Text CER/WER between migrated text and **reference text** (OCR of the reference render via `tesseract`, and/or text from a second independent converter). Page count match. Footnote/endnote count match. SSIM of page-1 render (migrated PDF vs reference render) |
| image | Dimensions match; two independent decoders' outputs agree (PSNR/SSIM above threshold); color profile noted; EXIF/metadata carried into sidecar |
| av | Duration within 0.5%; sample-rate/channels recorded; non-silence ratio; spectrogram image produced for the card |
| db | Table count, row counts, per-column checksum vs. second reader |
| dos/flash/mac | Screenshot(s) captured; Ollama vision description; human "looks right" button |

Then one Jev call: state = metrics JSON + a short structured description (from the Ollama vision model for visual items); questions: `faithful` (yes/no), `loss_severity` (score 1–5), `needs_emulation` (yes/no).

Deterministic outcome policy:
- `rescued`: all hard checks pass AND `faithful ≥ 0.8`.
- `partial`: content extracted but some check fails or `faithful` in [0.5, 0.8) → card lists exactly what failed.
- escalate to next method / emulation if `needs_emulation ≥ 0.6` or `faithful < 0.5`.
- `could-not-rescue` after all methods + Lab: card explains what was tried, what was learned, and keeps the original safe. Offer "notify me if a new tool can open this" (P2: re-run when the shelf learns a new recipe).

### 5.8 Deliver
Upload to Box under `ATTIC — Rescued/<source folder name>/` mirroring the source tree:
- `<name>/<original file>` (copy; source folder untouched)
- `<name>/<name>.odt|.png|.flac|...` renditions
- `<name>/<name>.reference.pdf|.png` where applicable
- `<name>/attic.json` sidecar
Box upload limit through the connector is 50 MiB including multipart overhead and chunked upload is not supported: split large renditions or keep them on Tigris/S3 (P2) and link from the sidecar. **VERIFY** how the connector routes the upload host (`upload.box.com`) — check the connector detail page / gateway list example.

### 5.9 Index (Pinecone)
- Index name `attic`, integrated embedding model (VERIFY available hosted model names via the connector, e.g. `llama-text-embed-v2` or `multilingual-e5-large`). Namespaces: `family-<owner>`, `demo`, `format-knowledge`.
- Records: text chunks (~800 chars, 100 overlap) from rescued documents; captions from the vision model for images and video keyframes; transcripts for audio (P1: transcribe `.amr`/`.ra` voice via the **AssemblyAI** or **Deepgram** connector).
- Metadata: item_id, family, original_name, year (best guess from metadata), people/places (extracted by the LLM, labeled as guesses).
- `/search` uses Pinecone search with rerank (VERIFY rerank model availability) and shows snippets with links.

### 5.10 Shelve
After a workbench has successfully rescued a new format or learned a recipe: `sprite-env checkpoints create` with comment `opener: <family> | recipes: <list> | tools: <name@version,...>`. Record the checkpoint ID in the `shelves` table. The shelf page renders straight from this ledger plus `checkpoints list`.

---

## 6. Architecture

### 6.1 Sprites

| Sprite | Role | Network policy | Labels |
|---|---|---|---|
| `attic-home` | Web app, orchestrator, SQLite ledger, queue, Jev/LLM calls, Box/Pinecone/Apify calls | gateway + Sprites API (`api.sprites.dev`) only | `attic`, `attic-home` |
| `attic-shelf-<family>` | Workbench per format family (§4). Toolchain installed, recipes on disk, pristine checkpoint | **gateway only** (or no egress at all where the family needs none) | `attic`, `attic-shelf` |
| `attic-lab` | Unknown Lab | gateway only (Anthropic + Ollama connectors) | `attic`, `attic-lab` |
| `attic-demo` (P1) | Public demo attic, isolated from owner data | gateway only | `attic`, `attic-demo` |

**Plan constraint.** The Free plan allows 3 Sprites total. Implement two modes, selected by config:
- **Museum mode (canonical, paid):** one Sprite per family as above. This is what the demo shows.
- **Compact mode (free plan):** `attic-home` + one `attic-shelf-general` + `attic-lab`. The general workbench holds all toolchains; per-family "pristine" states are separate checkpoints. **VERIFY** whether restoring checkpoint vN deletes checkpoints newer than vN. If it does, compact mode keeps a single pristine checkpoint and records recipes on Home instead.

Connector access policies: grant each connector by **label**, least privilege:
- Box, Pinecone, Apify, AgentMail → label `attic-home` only.
- TypeSafe (Jev), Ollama → `attic-home`, `attic-lab`.
- Anthropic → `attic-lab` (and `attic-home` if used for explanations).
- Workbenches get **no** connectors: they compute, they don't talk.

### 6.2 Process model on Home
- One service: `sprite-env services create attic --cmd <python> --args "-m,attic.server" --dir /home/sprite/attic --http-port 8080`.
- A background worker thread/process inside the same service drains the job queue (SQLite table `jobs`).
- While jobs are running, hold a keep-awake lease (VERIFY the Tasks API / lease mechanism other entrants used) so the Sprite doesn't sleep mid-batch; release when the queue empties.
- **Sprites cannot wake themselves on a schedule.** All work is event-driven: user action, or an inbound HTTP request (Box webhook — P2; or an external cron such as a GitHub Actions workflow hitting a signed `/tick` endpoint — P2).
- URL auth: `sprite config update --url-auth public` for Home; the app itself enforces owner auth (§10).

### 6.3 Controlling workbench Sprites from Home
The connector gateway **cannot** point at the Sprites API (blocked by design). So Home needs a Sprites API token to create/exec/checkpoint workbenches:
- Create a dashboard token **scoped to name prefix `attic-` with a creation cap** (e.g. 12). Store it at `/home/sprite/.attic/sprites_token`, mode `0600`, owned by the service user, never in env, never logged.
- `/proof` states this honestly: "One credential exists on one Sprite: a Sprites token limited to `attic-*` names and N Sprites. Everything else is a connector."
- P1 hardening (seagulled pattern): move the token to a tiny `attic-foreman` Sprite whose only job is create/exec/checkpoint for `attic-shelf-*`/`attic-lab`, reachable from Home through a **Custom API connector** pointing at the foreman's Sprite URL with a door-code token. Then Home holds zero secrets.
- Use the official Python SDK `sprites-py` for exec/checkpoint where possible (VERIFY API surface); otherwise raw REST: `POST /v1/sprites` to create, `POST /v1/sprites/{name}/exec?cmd=..&cmd=..` (binary frames: `01` stdout, `02` stderr, final `03 <code>` exit — **HTTP 200 does not mean success; check the exit frame**).

### 6.4 Known platform gotchas (from other entrants and docs)
- Restore rewinds the **whole** filesystem and discards everything newer. Keep the ledger on Home, never on a workbench.
- One entrant found the checkpoint mount empty after creating a checkpoint, so verifying a checkpoint's content required restore → read → restore (4–11 s). Do not depend on reading checkpoint contents in place.
- Gateway upstream timeout is 120 s; long Apify/LLM calls must be designed to finish inside it.
- `sprite-env services create`: `--cmd` is the binary only; args comma-separated in `--args`. Only one service can own the HTTP port.
- Anything started via `sprite exec --tty` dies when the Sprite sleeps; long-lived things must be services.

### 6.5 Live emulation ("Open live")
On `dos` / `flash` / `mac-classic` workbenches:
- Service `vnc` (not on 8080 unless it's the only HTTP service on that Sprite): Xvfb `:1` → emulator → `x11vnc` → `websockify` + noVNC static files on 8080.
- Home's "Open live" does: restore pristine checkpoint → copy file → start emulator with the file mounted → return the workbench URL with a short-lived one-time token (the workbench validates it; workbench URL auth stays `sprite` unless a token-proxy design is simpler — choose and record in DECISIONS.md).
- Session auto-ends after 10 minutes idle; workbench restores pristine and sleeps.

---

## 7. Tech stack

- **Language:** Python 3.12 (VERIFY version on Sprite image) for Home and workbench runners. Keep dependencies minimal: `fastapi`, `uvicorn`, `jinja2`, `httpx`, `typesafe_sdk` (VERIFY package name), `sprites-py`, `pillow`, `scikit-image` (SSIM), `rapidfuzz` (CER/WER). Pin everything.
- **Frontend:** server-rendered Jinja + HTMX (VERIFY CDN availability) + one CSS file. No build step. Live progress via Server-Sent Events.
- **DB:** SQLite on Home's disk (`/home/sprite/attic/attic.db`), WAL mode.
- **LLM:** Ollama Cloud connector (OpenAI-compatible base URL `/v1` on the gateway) for vision descriptions and prose explanations; Anthropic connector for the Unknown Lab coding agent. Model names: discover via `GET .../v1/models` (or Ollama's tags endpoint) at startup — **do not hardcode**.
- **Decisions:** TypeSafe Jev via connector (`TYPESAFE_BASE_URL=https://api.sprites.dev/v1/gateway/typesafe/<connection_id>`, `TYPESAFE_API_KEY=sprites` placeholder). Only `POST /v1/systemone` and `GET /v1/models` are forwarded.
- **Tests:** `pytest`; a `make proof` target that runs the live break tests (§12).

---

## 8. Data model

### 8.1 SQLite tables
```sql
items(
  id TEXT PRIMARY KEY,           -- ulid
  owner TEXT, source TEXT,       -- 'box' | 'demo'
  box_file_id TEXT, parent_id TEXT,
  path TEXT, name TEXT, size INTEGER, mtime TEXT,
  sha256 TEXT, magic_hex TEXT,
  puid TEXT, mime TEXT, ident_json TEXT,
  family TEXT, route_conf REAL, is_personal REAL, priority INTEGER,
  state TEXT,                    -- found|identified|queued|rescuing|rescued|partial|could_not_rescue|kept_as_is
  created_at TEXT, updated_at TEXT
);
renditions(id, item_id, kind, -- 'migration'|'reference'|'transcript'|'caption'|'spectrogram'
  path, box_file_id, mime, sha256, method_id, created_at);
verdicts(id, item_id, method_id, metrics_json, jev_json, outcome, explanation, created_at);
methods(id, family, name, tool, tool_version, cmdline_template, timeout_s, origin -- 'builtin'|'learned'
  , promoted_by, created_at);
recipes(family, method_id, position);            -- ordered methods per family
shelves(id, sprite_name, family, checkpoint_id, comment, tools_json, created_at, files_rescued INTEGER);
dossiers(id, key, -- ext or magic prefix
  summary, sources_json, created_at);
lab_runs(id, item_ids_json, sprite_name, checkpoint_before, transcript_path, decoder_path,
  test_result_json, jev_json, status, human_decision, created_at);
jobs(id, kind, payload_json, status, attempts, last_error, created_at, updated_at);
events(id, item_id, ts, level, message);         -- feeds the live timeline (SSE)
connectors(provider, connection_id, base_url, scopes_json, discovered_at);
```

### 8.2 Item state machine
`found → identified → queued → rescuing → {rescued | partial | could_not_rescue}`; side exits: `kept_as_is` (programs/system files), `expanded` (archives, children created). Every transition writes an `events` row. Re-run moves `rescued|partial|could_not_rescue → queued`.

### 8.3 Recipe file (on each workbench, `/home/sprite/recipes/<family>.yaml`, mirrored in DB)
```yaml
family: office-legacy
methods:
  - name: libwpd-odt
    when: { puid_in: ["x-fmt/44", "x-fmt/393"] }   # examples, VERIFY PUIDs
    cmd: ["wpd2odt", "{in}", "{out}/{stem}.odt"]
    timeout_s: 60
  - name: soffice-pdf-reference
    cmd: ["soffice", "--headless", "--convert-to", "pdf", "--outdir", "{out}", "{in}"]
    produces: reference
    timeout_s: 120
  - name: soffice-odt
    cmd: ["soffice", "--headless", "--convert-to", "odt", "--outdir", "{out}", "{in}"]
    timeout_s: 120
```

### 8.4 Sidecar `attic.json`
```json
{
  "attic_version": "1.0",
  "original": {"name": "LETTER_TO_RUTH.WPD", "sha256": "…", "size": 18432, "box_file_id": "…"},
  "identification": {"puid": "x-fmt/44", "mime": "…", "tools": {"siegfried": "1.x", "file": "5.x"}},
  "renditions": [{"path": "letter_to_ruth.odt", "sha256": "…", "method": "libwpd-odt", "tool": "libwpd 0.10.x"}],
  "fidelity": {"cer": 0.004, "ssim_p1": 0.91, "footnotes": [2, 2], "lost": ["underline on 3 words"]},
  "decision": {"jev": {"faithful": {"p": 0.94, "confidence": 0.88}}, "outcome": "rescued"},
  "provenance": {"workbench": "attic-shelf-office", "checkpoint": "v7", "rescued_at": "2026-11-29T…Z"},
  "notes": "Explanations are AI-written; metrics are computed."
}
```

---

## 9. Home HTTP API

All JSON. Owner endpoints require session cookie or `Authorization: Bearer <owner token>`.

| Method & path | Purpose |
|---|---|
| `POST /api/sources/box` `{folder_id}` | Register a Box folder and start intake |
| `GET /api/items?state=&family=&q=` | List items |
| `GET /api/items/:id` | Item + renditions + verdicts + events |
| `POST /api/items/:id/rerun` | Re-queue |
| `POST /api/items/:id/open-live` | Start live emulation; returns URL + expiry |
| `GET /api/stream` | SSE: events for the timeline |
| `GET /api/shelf` | Shelves with checkpoints, tools, counts |
| `POST /api/shelf/:family/wake` | Wake workbench (demo shelf public, rate-limited) |
| `GET /api/lab/:id` / `POST /api/lab/:id/promote` | Lab result / human promotion |
| `GET /api/search?q=` | Pinecone search |
| `GET /api/proof` | Everything `/proof` shows, machine-readable |
| `POST /api/demo/rescue` `{sample_id}` | Public demo: rescue one sample file live (rate-limit: 1/min/IP, 30/hour global) |
| `GET /healthz` | Liveness |

---

## 10. Security, privacy, safety

- **Zero keys on disk except the scoped Sprites token** (§6.3), and P1 removes that too. CI + `/proof` run a keyscan (regexes for common key formats + entropy check) over the repo and the live Sprite filesystem; result must be 0 hits (excluding the documented token path, which is reported by path and scope, never by value).
- **Workbenches are hostile zones.** Gateway-only or no egress; no connectors; pristine restore before each item; no owner data persists on them after a job (outputs pulled to Home, then restore).
- **Network policy is set from outside** (dashboard/API) and verified on `/proof` by a live probe from each workbench: resolve/connect to `example.com` must fail; gateway must answer. VERIFY the network policy API/CLI.
- **Macros never execute.** LibreOffice runs headless with macro security at maximum (VERIFY config key); emulators run without network.
- **Owner auth:** single-owner app. Owner token generated at first boot, shown once in the Sprite logs, exchanged for a session cookie at `/login`. Demo routes never read owner data.
- **Prompt injection:** file contents are data. Any text extracted from a file that reaches an LLM or Jev is wrapped and labeled as untrusted; decisions that cause side effects (Box writes, emails, promoting a decoder) are gated by deterministic policy and, for promotion, a human click.
- **Legal:** no Apple ROMs, no Windows images, no commercial DOS software bundled. FreeDOS only. BYO-ROM folder for `mac-classic`, documented. Demo corpus only from openly licensed sources (§11), each file's license recorded.
- **Privacy:** owner files go only to Box (owner's own account), Pinecone (owner's index), and the model connectors. `/proof` states which providers see content. Delete-my-data button wipes DB rows, Pinecone namespace and ATTIC-created Box folder (asks first).

---

## 11. Demo corpus

Build `corpus/` with a manifest `corpus/MANIFEST.csv` (`id, file, format, source_url, license, expected_text_or_hash`). Candidate sources (VERIFY license of each file before use):
- `openpreserve/format-corpus` (GitHub) — openly licensed test files across many legacy formats.
- libmwaw / libwpd / libwps project test documents where licensed for redistribution.
- Public-domain media from the Internet Archive with explicit PD/CC0 marks.
- Self-made files: a WAV with a deliberately corrupted header (from a CC0 recording); a tiny "mystery format" container ATTIC's own script generates (for a reproducible Unknown Lab demo — label it as synthetic).

A "family" narrative overlay for the demo (synthetic, labeled): "The Okafor Attic — 1991–2007", with 12–20 files spanning all P0/P1 families. Never use real people's private files in the public demo.

---

## 12. Proof & evaluation (how we beat polished competitors)

### 12.1 `/proof` page (live, not screenshots)
1. Connectors: live `GET /v1/gateway/list` output (provider, scopes) — shows Box, Pinecone, Apify, TypeSafe, Ollama, Anthropic, AgentMail.
2. Keyscan: count of secrets found on Home and each workbench (expected 0 + the documented scoped token).
3. Network: per-Sprite probe results (external host blocked, gateway reachable), policy JSON as read from inside (read-only).
4. Checkpoint ledger: every shelf checkpoint with comment, created time, and the sha256 of the recipe file it contains.
5. Isolation test: button runs a canned "hostile" sample (a harmless file that tries to write outside its dir and phone home) on a workbench; shows it failing, then the restore.
6. Cost: Sprite usage as reported by the platform (VERIFY an API exists; otherwise show `sprite list` states asleep/awake and explain).
7. Eval: latest `EVAL.md` numbers (below).

### 12.2 Rescue benchmark (`eval/`)
- Corpus with ground truth (expected text, image hashes from a trusted decoder, durations).
- Metrics: **open rate** (% files producing any valid rendition), **faithful rate** (% `rescued` with verified metrics), mean CER for text formats, **false-faithful rate** (items marked `rescued` whose ground-truth check fails — the number we must drive to ~0), median time per file, cold vs warm (restore-from-shelf) time.
- Baselines: (a) `soffice --headless --convert-to` on everything; (b) `file` + ImageMagick + ffmpeg naive script. ATTIC must beat both on faithful rate and have lower false-faithful rate.
- Publish `EVAL.md` with a table and the exact commands to reproduce.

### 12.3 Break tests (`make proof`, run against live Sprites)
- Workbench cannot resolve/connect to non-gateway hosts.
- Workbench cannot reach any connector (no grants).
- A file that crashes a converter does not affect the next item (pristine restore verified by hashing a sentinel file).
- Home rejects demo users reading owner items.
- Sidecar hashes match Box copies (download back and verify).
- Jev unavailable (simulate 429/529) → items queue with backoff, never marked faithful without a verdict.

---

## 13. Judging alignment (no rubric is published; this is our map)

| Signal | Evidence in ATTIC |
|---|---|
| Runs on a Sprite; uses ≥1 connector | Home + workbenches + lab are Sprites; 6–8 connectors |
| Sprite is load-bearing | Real Linux toolchains, isolation, checkpoint shelf, sleep economics, live emulator URLs — §1 table |
| Fly.io (Scott Johnston) | Uses checkpoints, network policy, labels, services, wake-on-HTTP, URL auth, connectors — the full platform story |
| Box (Carter Rabasa) | Box is the archive: source, destination, sidecars; preservation is Box's own domain |
| Pinecone (Asaf Ashirov) | Semantic memory of a family's history + format-knowledge namespace |
| Apify (Robert-George Crupa) | Format research via `rag-web-browser` when the agent meets the unknown |
| TypeSafe (Daniel Gafni) | Jev makes every routing and fidelity decision as calibrated probabilities; LLMs never decide |
| Ollama (Michael Chiang) | Vision model describes renders for verification and search captions |
| Weird Uncle eligibility | "An agent that collects old computers" is delightfully strange — bonus chance |
| Real-world pain | Digital dark age; personal archives; one-click instead of weeks of reverse engineering |

---

## 14. Build plan (phases with acceptance criteria)

### Phase 0 — Platform spike (must pass first)
- Create `attic-home` and one workbench via CLI and via REST from Home with the scoped token.
- Exec a command on the workbench from Home; parse exit frame correctly.
- Create checkpoint, modify a sentinel file, restore, confirm sentinel restored. **Record whether newer checkpoints survive a restore** (decides compact mode).
- Set network policy on the workbench to gateway-only; prove external fetch fails.
- Call each connector once from Home through the gateway: Box list root folder, Pinecone list indexes, Apify list actors, Jev `GET /v1/models`, Ollama list models.
**Accept:** `VERIFY_LOG.md` filled for every item above, all green or with documented workaround.

### Phase 1 — P0 vertical slice (one family end-to-end)
- `office-legacy` workbench with libwpd + LibreOffice + tesseract; siegfried installed; pristine checkpoint.
- Intake from a Box folder → identify → Jev triage → rescue `.wpd` → verify (CER vs reference render) → Jev faithful → Box upload with sidecar → Pinecone index → `/item/:id` with Fidelity Card → `/search` finds it.
**Accept:** 5 corpus `.wpd`/`.wps`/`.cwk` files reach `rescued` or honest `partial`; metrics on the card match `eval/` recomputation.

### Phase 2 — P0 breadth
- `image-legacy` (PhotoCD, PICT, PCX, early RAW) and `av-legacy` (AMR, RealAudio, broken WAV repair, MIDI).
- `/attic` grid, SSE live timeline, `/shelf` from the checkpoint ledger, `/proof` v1 (connectors, keyscan, network, checkpoints).
**Accept:** ≥ 20 corpus files across 3 families; false-faithful rate 0 on the corpus; `/proof` all green.

### Phase 3 — P1
- `archive-legacy` (StuffIt/BinHex/floppy/ISO expansion with children), `db-legacy`, `flash`.
- `dos` workbench with DOSBox-X + FreeDOS + noVNC **Open live**.
- Research via Apify; format dossiers into Pinecone.
- Unknown Lab basic: corrupted-WAV + synthetic mystery format, human promotion, learned recipe + checkpoint.
- AgentMail batch summary; audio transcripts via AssemblyAI/Deepgram connector.
- Public `/demo` attic on `attic-demo`; foreman Sprite (zero secrets on Home).
- `EVAL.md` with baselines.
**Accept:** live "Open live" session works from a phone browser; Lab promotes a decoder that then rescues a second file of that format warm from the shelf in < 5 s.

### Phase 4 — P2 moonshots (only after P0+P1 green)
- `mac-classic` with BYO-ROM; HyperCard stack extraction.
- Lab on a genuinely undocumented format from the wild, with transcript published.
- **Re-rescue on learn:** when the shelf learns a recipe, automatically re-try every `could_not_rescue` item of that format and notify the owner. (The archive gets better while you sleep.)
- **Recipe commons:** publish learned recipes (never user files) as an open dataset to a Hugging Face Hub repo via the Hugging Face connector — every ATTIC makes every other ATTIC smarter.
- Box webhook → wake Home on new uploads to the source folder (VERIFY Box webhook setup outside the connector).
- Tigris/S3 connector for renditions > 50 MiB.

---

## 15. Repository layout

```
attic/
  README.md                 # judge-facing: 1-line pitch, 90s video, live links, proof, how to run
  ATTIC_SPEC.md             # this file
  DECISIONS.md  VERIFY_LOG.md  EVAL.md  LICENSE (MIT)
  home/
    attic/
      server.py             # FastAPI app, routes, SSE
      worker.py             # job queue loop
      pipeline/{intake,identify,triage,rescue,verify,deliver,index,shelve,research}.py
      lab/{run_lab.py,evaluate.py,promote.py}
      clients/{gateway.py,box.py,pinecone.py,apify.py,jev.py,ollama.py,anthropic.py,agentmail.py,sprites.py}
      policy.py             # all deterministic thresholds in one place
      db.py  models.py  auth.py  proof.py  keyscan.py
      templates/  static/
  workbench/
    bootstrap/<family>.sh   # idempotent toolchain install, prints tool versions as JSON
    runner.py               # executes recipe methods, timeouts, collects outputs
    measure/{text.py,image.py,av.py,db.py}
    recipes/<family>.yaml
    vnc/                    # Xvfb/x11vnc/noVNC service scripts
  corpus/  MANIFEST.csv
  eval/  run_eval.py  baselines/
  deploy/
    deploy.sh               # create Sprites, labels, services, url-auth, network policy (print manual dashboard steps for connectors)
    connectors.md           # exact dashboard steps per connector + label grants
  tests/  (unit + live break tests)
  .github/workflows/ci.yml  # unit tests + keyscan on repo
```

---

## 16. Connector setup checklist (human does this once in the Fly dashboard)

Sprites → Connectors → Add connector, then Access Configuration by **label**:
| Connector | Grant to label | Notes |
|---|---|---|
| Box (OAuth) | `attic-home` | Requires root read/write; ATTIC only writes under `ATTIC — Rescued/` |
| Pinecone (API key) | `attic-home` | Create index `attic` via connector or console |
| Apify (API key) | `attic-home` | Scoped token: run `apify/rag-web-browser`, read its datasets |
| TypeSafeAI (API key) | `attic-home`, `attic-lab` | |
| Ollama Cloud (API key) | `attic-home`, `attic-lab` | |
| Anthropic (API key) | `attic-lab` | Unknown Lab coding agent |
| AgentMail (API key) | `attic-home` | P1 |
| AssemblyAI or Deepgram | `attic-home` | P1 transcripts |
| Hugging Face | `attic-home` | P2 recipe commons |

Also create in the dashboard: a Sprites token scoped to prefix `attic-`, creation cap 12.

---

## 17. Submission package

- **Public repo** (MIT) with judge-first README: pitch, live links (`/demo`, `/shelf`, `/proof`), 90 s video, architecture diagram (Mermaid), "Why only on a Sprite", eval table, honest limitations, "built during Hacksgiving week" statement with first-commit date, AI-assistance note.
- **90-second video script:**
  1. (0–10s) A shoebox of disks. "My dad's files still exist. Nothing can open them."
  2. (10–25s) Box folder → ATTIC `/attic`: 18 files appear, formats identified, risk badges.
  3. (25–45s) Live timeline: workbench Sprites wake, the office shelf restores in ~1s, the WordPerfect letter becomes ODT. Fidelity Card: 99.6% text, 2/2 footnotes, "lost: underline on 3 words".
  4. (45–60s) "Open live in 1991" → DOSBox screen in the phone browser.
  5. (60–75s) Unknown Lab: a corrupted voicemail; agent writes a fix, Jev says meaningful 0.97, one tap to promote; Grandma's voice plays.
  6. (75–85s) `/search` "letters about the farm" → results. `/shelf`: the museum of computers, all asleep, $0.
  7. (85–90s) "ATTIC. Every file your family can't open anymore gets a computer that can still open it." Tag @flydotio.
- **Post** on X/Bluesky/LinkedIn/Reddit with the video, tag `@flydotio`.
- **Submission blurb (≤2 sentences):** "ATTIC is a personal digital archivist that gives every obsolete file format its own Fly.io Sprite: it opens your family's old files in hardware isolation, migrates them to open formats with measured fidelity, and checkpoints each working computer onto a shelf that sleeps for free. Unknown formats go to a lab where an agent writes and tests a decoder, so the museum of computers keeps learning."

---

## 18. Definition of done (Grand Prize bar)

- A judge opens `/demo` on a phone, taps a 1990s file, watches a real Sprite rescue it live, and sees a Fidelity Card whose numbers they can recompute from `EVAL.md` commands.
- `/shelf` shows ≥ 5 working computers, each with real checkpoints and toolchain versions.
- `/proof` is all green from live probes, not screenshots.
- At least one format was learned by the Unknown Lab and then rescued warm from the shelf.
- False-faithful rate on the corpus is 0, and every `could_not_rescue` card tells the truth about why.
- Zero API keys on any Sprite except the documented scoped token (or zero, with the foreman).

**Aim for the moon. If the Lab or live emulation falls short, P0 alone is still a complete, honest, Sprite-native product. Ship P0 no matter what.**
