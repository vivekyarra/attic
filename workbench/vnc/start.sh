#!/usr/bin/env bash
# Live emulation service for the dos workbench (spec §6.5):
#   Xvfb :1 → DOSBox-X (FreeDOS) → x11vnc → websockify + noVNC on :8080
# Register on the workbench (VERIFY flags with `sprite-env services --help`):
#   sprite-env services create vnc --cmd /home/sprite/attic/workbench/vnc/start.sh --http-port 8080
# The file to open is mounted at /home/sprite/live/ by Home's "Open live" before this starts.
set -euo pipefail
LIVE=/home/sprite/live
mkdir -p "$LIVE"
Xvfb :1 -screen 0 1024x768x16 -nolisten tcp &
export DISPLAY=:1
sleep 1
dosbox-x -fastlaunch -c "mount c $LIVE" -c "c:" &
x11vnc -display :1 -localhost -forever -shared -nopw -quiet &
NOVNC_DIR="${NOVNC_DIR:-/usr/share/novnc}"
exec websockify --web "$NOVNC_DIR" 8080 localhost:5900
