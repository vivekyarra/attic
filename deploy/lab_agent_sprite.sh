#!/usr/bin/env bash
# ATTIC_LAB_AGENT bridge: run Claude Code on the attic-lab Sprite against a prepared workspace.
#   ATTIC_LAB_AGENT='["/home/sprite/attic/deploy/lab_agent_sprite.sh", "{workspace}"]'
# The Lab Sprite's network policy allows only the gateway; Claude Code reaches Anthropic
# through the Anthropic connector. VERIFY the env var names the gateway docs give for
# Claude Code's base URL, and the `sprite` copy/exec flags, before first use.
set -euo pipefail
WORKSPACE="$1"
RUN="lab-$(basename "$(dirname "$WORKSPACE")")"
LAB=attic-lab

checkpoint=$(sprite exec -s "$LAB" -- sprite-env checkpoints create --comment "before $RUN" | tail -n1)
tar -C "$WORKSPACE" -czf - . | sprite exec -s "$LAB" -- bash -c "rm -rf /tmp/$RUN && mkdir -p /tmp/$RUN && tar -C /tmp/$RUN -xzf -"
sprite exec -s "$LAB" -- bash -lc "cd /tmp/$RUN && timeout 1200 claude -p \"\$(cat TASK.md)\" --allowedTools 'Read,Write,Edit,Bash(python3:*)' || true"
sprite exec -s "$LAB" -- bash -c "cd /tmp/$RUN && test -f decode.py && cat decode.py" > "$WORKSPACE/decode.py" || rm -f "$WORKSPACE/decode.py"
sprite exec -s "$LAB" -- bash -c "cd /tmp/$RUN && test -f test_decode.py && cat test_decode.py" > "$WORKSPACE/test_decode.py" || true
# Put the lab back exactly as it was (spec §5.6 step 3).
sprite exec -s "$LAB" -- sprite-env checkpoints restore "$checkpoint" || true
