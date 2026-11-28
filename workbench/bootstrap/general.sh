#!/usr/bin/env bash
# Idempotent toolchain install for an ATTIC workbench Sprite. Prints tool versions as JSON.
# Usage: bootstrap/general.sh [office|image|av|db|archive|dos|all]   (default: all = compact-mode general bench)
# VERIFY each package name with `apt-cache policy <pkg>` on the Sprite image (see VERIFY_LOG.md).
set -euo pipefail
family="${1:-all}"
export DEBIAN_FRONTEND=noninteractive

office=(libreoffice-writer-nogui libwpd-tools libwps-tools libmwaw-tools poppler-utils tesseract-ocr)
image=(imagemagick libraw-bin netpbm python3-pil)
av=(ffmpeg fluidsynth fluid-soundfont-gm)
db=(mdbtools)
archive=(unar p7zip-full hfsutils bchunk mtools)
dos=(dosbox-x xvfb x11vnc novnc websockify)

case "$family" in
  office) pkgs=("${office[@]}") ;;
  image) pkgs=("${image[@]}") ;;
  av) pkgs=("${av[@]}") ;;
  db) pkgs=("${db[@]}") ;;
  archive) pkgs=("${archive[@]}") ;;
  dos) pkgs=("${dos[@]}") ;;
  all) pkgs=("${office[@]}" "${image[@]}" "${av[@]}" "${db[@]}" "${archive[@]}") ;;
  *) echo "unknown family $family" >&2; exit 2 ;;
esac

sudo apt-get update -qq
sudo apt-get install -y -qq --no-install-recommends file python3 "${pkgs[@]}"

# siegfried (PRONOM identification): GitHub release .deb. VERIFY the current release asset name.
if ! command -v sf >/dev/null 2>&1 && [ -n "${SIEGFRIED_DEB_URL:-}" ]; then
  curl -fsSL "$SIEGFRIED_DEB_URL" -o /tmp/siegfried.deb && sudo apt-get install -y /tmp/siegfried.deb
fi

# Learned decoders live here; Home pushes promoted decoders before taking a new checkpoint.
mkdir -p /home/sprite/learned /home/sprite/attic

python3 - <<'PY'
import json, shutil, subprocess
tools = ["soffice", "wpd2text", "wps2text", "mwaw2text", "pdftotext", "tesseract", "magick", "convert",
         "dcraw_emu", "ffmpeg", "fluidsynth", "mdb-export", "unar", "7z", "sf", "file", "python3", "dosbox-x"]
out = {}
for tool in tools:
    path = shutil.which(tool)
    if not path:
        continue
    flag = "-version" if tool == "ffmpeg" else "--version"
    try:
        line = subprocess.run([tool, flag], capture_output=True, text=True, timeout=10).stdout.splitlines()
        out[tool] = (line[0] if line else "installed")[:160]
    except Exception:
        out[tool] = "installed"
print(json.dumps(out, indent=2))
PY
