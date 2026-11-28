# Submission kit

## Blurb (2 sentences)

ATTIC is a personal digital archivist that gives obsolete file formats working computers on
Fly.io Sprites. It opens your family's old files in hardware isolation, migrates them to open
formats with measured fidelity, restores each workbench to a pristine checkpoint after every file,
and even runs 1991 DOS programs live in your browser, with zero API keys on any Sprite.

## Links

- Live: https://attic-home-b64rk.sprites.app ([demo](https://attic-home-b64rk.sprites.app/demo) · [shelf](https://attic-home-b64rk.sprites.app/shelf) · [proof](https://attic-home-b64rk.sprites.app/proof))
- Code: https://github.com/vivekyarra/attic (MIT). Benchmark: `EVAL.md`. Platform facts verified live: `VERIFY_LOG.md`.

## 90-second video: shot list

Record the screen at 1080p. Use the phone for shots 4 and 6 if you can: judges look for mobile.

| Time | Screen | Say |
|---|---|---|
| 0–8 s | `/` landing page, hero image | "My grandfather's files still exist. Nothing can open them anymore." |
| 8–20 s | `/demo` → tap **VOICEMAIL_BROKEN.WAV** | "This voicemail's header is corrupted. Most players refuse it. ATTIC sends it to a real Linux computer on Fly.io…" |
| 20–35 s | the item page timeline filling in, then the Fidelity Card | "…that repairs the header and proves every single audio sample survived. Rescued, with measured fidelity, not a guess." Press play on the audio. |
| 35–45 s | `/demo` → **REUNION_NOTE.RTF** → card says *partial* | "When ATTIC can't prove something, it says so. Text verified, styling not, so: partial." |
| 45–60 s | `/demo` → **OKAFOR.COM** → **Open live** → DOSBox in the browser | "A 1991 DOS program, running live in DOSBox on a Sprite, in my browser." |
| 60–75 s | `/proof`: scroll the green checks | "Zero API keys on any Sprite. Workbenches can't reach the internet: this probe runs live. Originals re-hashed. Benchmark: zero false claims, against five for a naive script." |
| 72–78 s | Box web app: `ATTIC — Rescued/Okafor Attic/LETTER_TO_RUTH.WPD/` | "And it all lands back in your Box, with a provenance sidecar next to every file." |
| 78–85 s | `/shelf` | "Every format family gets a computer, checkpointed and asleep, costing nothing until the next file arrives." |
| 85–90 s | logo | "ATTIC. Every file your family can't open anymore gets a computer that can still open it. #Hacksgiving @flydotio" |

Tip: open each demo item once before recording, so the Sprites are warm and the shots are snappy.

## Post (X / Bluesky / LinkedIn)

> Built ATTIC for #Hacksgiving: a digital archivist that gives every obsolete file format its own
> @flydotio Sprite. Corrupted 1999 voicemails repaired and verified sample-for-sample, WordPerfect
> letters migrated with proof, and 1991 DOS programs running live in the browser. Zero API keys on
> any Sprite. 🦃💾 https://attic-home-b64rk.sprites.app

## Judge checklist (5 minutes)

1. `/demo` → rescue any file → watch the timeline → read the Fidelity Card → download the sidecar.
2. `/proof` → every check is live; open the JSON at the bottom.
3. `/shelf` → the workbenches, their tools and checkpoints.
4. `EVAL.md` → re-run with `python corpus/build_corpus.py && python eval/run_eval.py`.
5. `DECISIONS.md` / `VERIFY_LOG.md` → every deviation and every platform fact, with how it was checked.
