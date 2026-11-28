#!/usr/bin/env bash
# Create ATTIC's Sprites, install toolchains, take pristine checkpoints, start Home.
# Every `sprite` invocation here follows the forms named in ATTIC_SPEC.md; lines marked
# VERIFY must be checked against `sprite --help` / docs.fly.io before the first run.
#
#   MODE=compact ./deploy/deploy.sh   # Free plan: attic-home + attic-shelf-general + attic-lab
#   MODE=museum  ./deploy/deploy.sh   # one Sprite per family
set -euo pipefail
MODE="${MODE:-compact}"
REPO_URL="${REPO_URL:-https://github.com/vivekyarra/attic}"

if [ "$MODE" = museum ]; then
  BENCHES=(office image av db archive dos)
else
  BENCHES=(general)
fi

say() { printf '\n== %s\n' "$*"; }

create() {  # name label...
  local name="$1"; shift
  sprite list 2>/dev/null | grep -qw "$name" || sprite create "$name"          # VERIFY create syntax
  for label in "$@"; do sprite labels add "$name" "$label" || true; done       # VERIFY label command
}

say "Home Sprite"
create attic-home attic attic-home
sprite exec -s attic-home -- bash -lc "test -d attic || git clone $REPO_URL attic; cd attic && git pull --ff-only && pip install --user -r requirements.txt && python3 corpus/build_corpus.py"
sprite exec -s attic-home -- bash -lc "sprite-env services create attic --cmd python3 --args '-m,attic.server' --dir /home/sprite/attic/home --http-port 8080"
sprite config update -s attic-home --url-auth public                            # VERIFY -s flag

for bench in "${BENCHES[@]}"; do
  name="attic-shelf-$bench"
  family="$bench"; [ "$bench" = general ] && family=all
  say "Workbench $name"
  create "$name" attic attic-shelf
  sprite exec -s "$name" -- bash -lc "test -d attic || git clone $REPO_URL attic; cd attic && git pull --ff-only && bash workbench/bootstrap/general.sh $family" | tee "/tmp/$name.tools.json"
  # Deny all egress (workbenches compute, they don't talk). VERIFY the policy endpoint/CLI.
  echo "Set network policy for $name to deny '*' (dashboard → Sprite → Network, or the policy API)."
  sprite exec -s "$name" -- sprite-env checkpoints create --comment "ATTIC pristine $bench"
done

say "Unknown Lab Sprite"
create attic-lab attic attic-lab
sprite exec -s attic-lab -- bash -lc "test -d attic || git clone $REPO_URL attic"
echo "Set network policy for attic-lab to gateway only (api.sprites.dev allow, '*' deny)."

cat <<EOF

Manual steps left (they need the Fly dashboard):
  1. Connectors + label grants: see deploy/connectors.md
  2. A Sprites API token scoped to name prefix attic-, creation cap 12. On attic-home:
       mkdir -p ~/.attic && umask 077 && cat > ~/.attic/sprites_token   # paste, Ctrl-D
       chmod 600 ~/.attic/sprites_token
  3. On attic-home set ATTIC_SPRITE_WORKBENCH=attic-shelf-${BENCHES[0]} and ATTIC_SPRITE_CHECKPOINT=<pristine id
     from 'sprite-env checkpoints list' on that bench> in the service environment, then restart the service.
  4. Read the owner token once from the attic service log.
EOF
