"""Live emulation gateway for the dos workbench ("Open live", spec §6.5).

  Xvfb :1 → DOSBox-X → x11vnc (localhost:5900) → websockify + noVNC (localhost:6080)

This process owns the Sprite's HTTP port (8080) and sits in front of websockify:
  POST /session   signed with the door code by Home: stores the file, (re)starts
                  the emulator with it, returns a one-time viewer URL
  GET  /health    liveness
  /websockify?token=…  WebSocket, only with the current session token
  everything else is proxied to websockify's static noVNC files
Sessions end after ATTIC_LIVE_IDLE_S (default 600) without a viewer, and the
Sprite restores its pristine checkpoint so nothing from the file persists.
"""

from __future__ import annotations

import asyncio
import base64
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from workbench.bench_server import door, pristine_id, schedule_restore, sign  # noqa: E402

LIVE = Path(os.environ.get("ATTIC_LIVE_DIR", Path.home() / "live"))
UPSTREAM = ("127.0.0.1", 6080)
IDLE_S = int(os.environ.get("ATTIC_LIVE_IDLE_S", "600"))
MAX_BODY = 16 * 1024 * 1024
STATE = {"token": None, "procs": [], "last_seen": time.time(), "started": None, "viewers": 0}


def live_tools():
    versions = {}
    for name, argv in (("dosbox-x", ["dosbox-x", "-version"]), ("x11vnc", ["x11vnc", "-version"]), ("websockify", ["websockify", "--help"])):
        try:
            out = subprocess.run(argv, capture_output=True, text=True, timeout=5)
            line = next((l for l in (out.stdout + out.stderr).splitlines() if l.strip()), "installed")
            versions[name] = line.strip()[:120]
        except (OSError, subprocess.TimeoutExpired):
            pass
    return versions


def stop_emulator():
    for proc in reversed(STATE["procs"]):
        proc.terminate()
    for proc in STATE["procs"]:
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    STATE["procs"] = []


def start_emulator(program: str):
    stop_emulator()
    env = {**os.environ, "DISPLAY": ":1", "SDL_AUDIODRIVER": "dummy"}
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    procs = [subprocess.Popen(["Xvfb", ":1", "-screen", "0", "800x600x24", "-nolisten", "tcp"], **quiet)]
    time.sleep(1.0)
    run = ["-c", program] if program.lower().endswith((".com", ".exe", ".bat")) else []
    procs.append(subprocess.Popen(["dosbox-x", "-fastlaunch", "-nopromptfolder", "-set", "sdl output=surface",
                                   "-c", f"mount c {LIVE}", "-c", "c:", *run], env=env, cwd=LIVE, **quiet))
    time.sleep(1.5)
    procs.append(subprocess.Popen(["x11vnc", "-display", ":1", "-rfbport", "5900", "-localhost", "-forever",
                                   "-shared", "-nopw", "-quiet"], env=env, **quiet))
    novnc = os.environ.get("NOVNC_DIR", "/usr/share/novnc")
    procs.append(subprocess.Popen(["websockify", "--web", novnc, f"{UPSTREAM[0]}:{UPSTREAM[1]}", "localhost:5900"], **quiet))
    STATE["procs"] = procs
    time.sleep(1.0)


async def read_head(reader):
    head = await reader.readuntil(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    method, target, _ = lines[0].split(" ", 2)
    headers = {k.strip().lower(): v.strip() for k, v in (l.split(":", 1) for l in lines[1:] if ":" in l)}
    return head, method, target, headers


def respond(writer, status, payload, ctype="application/json"):
    body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    writer.write(f"HTTP/1.1 {status} OK\r\nContent-Type: {ctype}\r\nContent-Length: {len(body)}\r\n"
                 "Cache-Control: no-store\r\nConnection: close\r\n\r\n".encode() + body)


async def pipe(src, dst):
    try:
        while chunk := await src.read(65536):
            dst.write(chunk)
            await dst.drain()
    except (ConnectionError, asyncio.IncompleteReadError):
        pass
    finally:
        dst.close()


async def proxy(head, reader, writer):
    try:
        up_reader, up_writer = await asyncio.open_connection(*UPSTREAM)
    except OSError:
        respond(writer, 503, {"error": "emulator not running"})
        await writer.drain()
        writer.close()
        return
    up_writer.write(head)
    await up_writer.drain()
    await asyncio.gather(pipe(reader, up_writer), pipe(up_reader, writer))


async def handle(reader, writer):
    try:
        head, method, target, headers = await read_head(reader)
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ValueError):
        writer.close()
        return
    path = urlsplit(target).path
    query = parse_qs(urlsplit(target).query)
    if path == "/health":
        respond(writer, 200, {"ok": True, "session": bool(STATE["token"]), "viewers": STATE["viewers"],
                              "pristine_checkpoint": pristine_id()})
    elif path == "/session" and method == "POST":
        length = int(headers.get("content-length") or 0)
        body = await reader.readexactly(length) if 0 < length <= MAX_BODY else b""
        ts, sig = headers.get("x-attic-ts", ""), headers.get("x-attic-sig", "")
        fresh = ts.isdigit() and abs(time.time() - int(ts)) <= 300
        if not (fresh and body and hmac.compare_digest(sign(door(), ts, "POST", "/session", body), sig)):
            respond(writer, 401, {"error": "bad door code"})
        else:
            request = json.loads(body)
            name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(str(request.get("name", "FILE.BIN"))).name).upper()[:12] or "FILE.BIN"
            LIVE.mkdir(parents=True, exist_ok=True)
            for old in LIVE.iterdir():
                if old.is_file():
                    old.unlink()
            (LIVE / name).write_bytes(base64.b64decode(request["data_b64"]))
            await asyncio.to_thread(start_emulator, name)
            STATE.update(token=secrets.token_urlsafe(24), last_seen=time.time(), started=time.time())
            view = f"/vnc.html?autoconnect=1&resize=scale&path=websockify%3Ftoken%3D{STATE['token']}"
            respond(writer, 200, {"view_path": view, "expires_in_s": IDLE_S, "program": name,
                                  "pristine_checkpoint": pristine_id(), "tools": live_tools()})
    elif path == "/websockify":
        token = (query.get("token") or [""])[0]
        if not STATE["token"] or not hmac.compare_digest(token, STATE["token"]):
            respond(writer, 403, {"error": "invalid or expired session"})
        else:
            STATE["viewers"] += 1
            STATE["last_seen"] = time.time()
            try:
                await proxy(head, reader, writer)
            finally:
                STATE["viewers"] -= 1
                STATE["last_seen"] = time.time()
            return
    elif method == "GET" and re.fullmatch(r"/[A-Za-z0-9._/-]*", path) and ".." not in path:
        await proxy(head, reader, writer)  # static noVNC files
        return
    else:
        respond(writer, 404, {"error": "not found"})
    try:
        await writer.drain()
    finally:
        writer.close()


async def reaper():
    while True:
        await asyncio.sleep(15)
        if STATE["token"] and STATE["viewers"] == 0 and time.time() - STATE["last_seen"] > IDLE_S:
            STATE["token"] = None
            stop_emulator()
            schedule_restore()  # leave nothing from the session behind


async def main():
    server = await asyncio.start_server(handle, "0.0.0.0", int(os.environ.get("PORT", 8080)), limit=1 << 20)
    asyncio.create_task(reaper())
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    if not shutil.which("dosbox-x"):
        print("dosbox-x is not installed", file=sys.stderr)
    asyncio.run(main())
