PY ?= python3

.PHONY: run corpus test eval keyscan proof

run: corpus
	ATTIC_GATEWAY=off $(PY) -m uvicorn --app-dir home attic.server:app --port 8080

corpus:
	$(PY) corpus/build_corpus.py

test: corpus
	$(PY) -m pytest -q

eval: corpus
	$(PY) eval/run_eval.py

keyscan:
	PYTHONPATH=home $(PY) -m attic.keyscan home workbench deploy eval tests corpus/build_corpus.py

# Live break tests against the deployed Sprites (§12.3). Needs ATTIC_URL and the owner token.
proof:
	$(PY) deploy/live_proof.py
