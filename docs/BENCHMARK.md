# Benchmark

ATTIC is measured against two common approaches on the ground-truth demo collection
(`corpus/MANIFEST.csv`). Ground truth is re-checked independently by `eval/run_eval.py`:
exact text, RGB pixel SHA-256, PCM sample SHA-256 and canonical CSV SHA-256.

Run on the live `attic-shelf-general` Sprite (Ubuntu 26.04, LibreOffice 26.2) · 2026-11-28T20:40:32Z

| System | Files | Open rate | Verified faithful | False claims | Median s/file |
|---|---|---|---|---|---|
| **ATTIC** | 11 | 91% | 82% | **0** | 0.1431 |
| LibreOffice on every file | 11 | 27% | 27% | **0** | 0.6023 |
| Naive conversion script | 11 | 100% | 55% | **5** | 0.0005 |

**ATTIC: 82% verified faithful with zero false claims.** Every result ATTIC marks
*rescued* is proven against ground truth, and anything it cannot prove is reported as *partial*.

- **Open rate:** produced an output file.
- **Verified faithful:** marked successful *and* the output matches ground truth exactly.
- **False claims:** marked successful while the output does not match ground truth.

## Per file

| Sample | ATTIC outcome | ATTIC verified | Naive script verified |
|---|---|---|---|
| letter-wpd | rescued | ✓ | ✗ |
| recipe-rtf | rescued | ✓ | ✗ |
| note-rtf-bold | partial | ✓ | ✗ |
| photo-pcx24 | rescued | ✓ | ✓ |
| photo-pcx8 | rescued | ✓ | ✓ |
| scan-tga | rescued | ✓ | ✓ |
| scan-tga-rle | rescued | ✓ | ✓ |
| voicemail-wav | rescued | ✓ | ✓ |
| voicemail-broken | rescued | ✓ | ✓ |
| family-dbf | rescued | ✓ | ✗ |
| mystery-note | could_not_rescue | — | ✗ |

## Reproduce

```bash
python corpus/build_corpus.py
python eval/run_eval.py   # writes eval/results.json and docs/BENCHMARK.md
```
