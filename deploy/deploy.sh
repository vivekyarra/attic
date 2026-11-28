#!/usr/bin/env bash
# Deploy ATTIC to Fly.io Sprites from a machine where `sprite login` has been done.
# Every command here was run against the live platform (see VERIFY_LOG.md).
#
#   ./deploy/deploy.sh            # compact mode: attic-home + attic-shelf-general
#   BENCHES="general dos" ./deploy/deploy.sh
#
# Security model: Home holds no Sprites token and no API keys. It drives each
# workbench through the bench service on the workbench's URL, signing every
# request with a door code. Workbenches have deny-all egress and restore their
# own pristine checkpoint after every job.
set -euo pipefail
export MSYS_NO_PATHCONV=1
SPRITE="${SPRITE:-sprite}"
PY="${PYTHON:-python3}"
BENCHES="${BENCHES:-general dos}"
HOME_SPRITE=attic-home
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

say() { printf '\n== %s\n' "$*"; }
run() { "$SPRITE" exec --no-stdin -s "$1" -- bash -c "$2"; }
push_code() {
  tar -C "$ROOT" -czf - --exclude=__pycache__ --exclude=.attic --exclude=.git --exclude=.pytest_cache --exclude=.venv \
      home workbench corpus eval requirements.txt Makefile README.md EVAL.md |
    "$SPRITE" exec --stdin -s "$1" -- bash -c 'mkdir -p ~/attic && tar xzf - -C ~/attic'
}
ensure() {  # name label...
  local name="$1"; shift
  "$SPRITE" list 2>/dev/null | grep -qx "$name" || "$SPRITE" create --skip-console "$name"
  local labels=(); for l in "$@"; do labels+=(--label "$l"); done
  "$SPRITE" config update -s "$name" --clear-labels "${labels[@]}" >/dev/null
}
policy() {  # name json
  "$SPRITE" api "/sprites/$1/policy/network" -- -s -X POST -H 'Content-Type: application/json' -d "$2" >/dev/null
}
url_of() { "$SPRITE" --json list | "$PY" -c "import sys,json;print(next(s['url'] for s in json.load(sys.stdin)['sprites'] if s['name']=='$1'))"; }

DOOR="$("$PY" -c 'import secrets;print(secrets.token_urlsafe(32))')"

for bench in $BENCHES; do
  name="attic-shelf-$bench"
  say "Workbench $name"
  if [ "$bench" = general ]; then ensure "$name" attic attic-shelf attic-lab; else ensure "$name" attic attic-shelf; fi
  policy "$name" '{"rules":[]}'   # egress open only while installing
  family=all; [ "$bench" != general ] && family="$bench"
  push_code "$name"
  run "$name" "cd ~/attic && bash workbench/bootstrap/general.sh $family > ~/tools.json"
  printf '%s' "$DOOR" | "$SPRITE" exec --stdin -s "$name" -- bash -c 'umask 077; mkdir -p ~/.attic ~/learned; cat > ~/.attic/door'
  service=attic-bench; module=workbench.bench_server
  [ "$bench" = dos ] && { service=attic-live; module=workbench.live_server; }
  run "$name" "sprite-env services delete $service >/dev/null 2>&1; true"
  run "$name" "sprite-env services create $service --cmd /usr/bin/python3 --args -m,$module --dir /home/sprite/attic --http-port 8080 --env 'ATTIC_PRISTINE_COMMENT=ATTIC pristine $bench' --duration 3s"
  if [ "$bench" = general ]; then  # also the Unknown Lab: gateway only, for the Anthropic connector
    policy "$name" '{"rules":[{"action":"allow","domain":"api.sprites.dev"},{"action":"deny","domain":"*"}]}'
  else
    policy "$name" '{"rules":[{"action":"deny","domain":"*"}]}'
  fi
  "$SPRITE" config update -s "$name" --url-auth public >/dev/null
  run "$name" "sprite-env checkpoints create --comment 'ATTIC pristine $bench'"
done

say "Home $HOME_SPRITE"
ensure "$HOME_SPRITE" attic attic-home
policy "$HOME_SPRITE" '{"rules":[]}'
push_code "$HOME_SPRITE"
run "$HOME_SPRITE" "cd ~/attic && python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt"
printf '%s' "$DOOR" | "$SPRITE" exec --stdin -s "$HOME_SPRITE" -- bash -c 'umask 077; mkdir -p ~/.attic; cat > ~/.attic/workbench_door'
first="$(echo "$BENCHES" | awk '{print $1}')"
bench_url="$(url_of "attic-shelf-$first")"
bench_host="${bench_url#https://}"
live_env=""; live_rule=""
if echo "$BENCHES" | grep -qw dos; then
  live_url="$(url_of attic-shelf-dos)"; live_env=",ATTIC_LIVE_URL=$live_url"
  live_rule="{\"action\":\"allow\",\"domain\":\"${live_url#https://}\"},"
fi
lab_env=",ATTIC_LAB_AGENT=/home/sprite/attic/.venv/bin/python /home/sprite/attic/home/attic/lab/remote_agent.py {workspace}"
run "$HOME_SPRITE" "sprite-env services delete attic >/dev/null 2>&1; true"
run "$HOME_SPRITE" "sprite-env services create attic --cmd /home/sprite/attic/.venv/bin/python --args -m,attic.server --dir /home/sprite/attic/home --http-port 8080 --env 'ATTIC_BENCH_URL=$bench_url,ATTIC_BENCH_NAME=attic-shelf-$first,ATTIC_DATA_DIR=/home/sprite/attic-data$live_env$lab_env' --duration 3s"
# Home may reach only the Sprites API (gateway) and its workbench.
policy "$HOME_SPRITE" "{\"rules\":[{\"action\":\"allow\",\"domain\":\"api.sprites.dev\"},{\"action\":\"allow\",\"domain\":\"$bench_host\"},$live_rule{\"action\":\"deny\",\"domain\":\"*\"}]}"
"$SPRITE" config update -s "$HOME_SPRITE" --url-auth public >/dev/null

say "Done"
echo "Home:      $(url_of "$HOME_SPRITE")"
echo "Workbench: $bench_url"
echo "Owner token: sprite exec -s $HOME_SPRITE -- grep 'owner token' /.sprite/logs/services/attic.log"
echo "Connectors: grant them by label in the dashboard (deploy/connectors.md)."
