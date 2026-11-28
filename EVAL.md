# EVAL — rescue benchmark

Generated 2026-11-28T20:40:32Z on the live `attic-shelf-general` Sprite (Ubuntu 26.04, LibreOffice 26.2, Python 3.14) by `python eval/run_eval.py` on the synthetic ground-truth corpus (`corpus/MANIFEST.csv`, rows with an expected value). Ground truth is re-checked by `eval/run_eval.py` itself, not taken from the workbench's own metrics.

| System | Files | Open rate | Faithful rate | False-faithful | Median s/file |
|---|---|---|---|---|---|
| attic | 11 | 91% | 82% | **0** | 0.1431 |
| soffice_everything | 11 | 27% | 27% | **0** | 0.6023 |
| naive_script | 11 | 100% | 55% | **5** | 0.0005 |

- **Open rate**: produced any output. **Faithful rate**: claimed success *and* the output matches ground truth.
- **False-faithful**: claimed success but ground truth fails — the number ATTIC must keep at 0. Naive baselines claim success for any output, so every wrong output counts against them.
- LibreOffice available on the machine that produced this table: **True**. Without it, baseline (a) opens nothing; re-run on the office workbench image for the full comparison.

## Per file

| Sample | ATTIC outcome | ATTIC verified | Naive verified |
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
| mystery-note | could_not_rescue | ✗ | ✗ |

## Reproduce

```
python corpus/build_corpus.py
python eval/run_eval.py
```
