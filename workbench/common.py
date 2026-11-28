from __future__ import annotations

import functools
import platform
import shutil
import subprocess
from pathlib import Path

MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_TEXT_BYTES = 1024 * 1024


class ConversionError(ValueError):
    """A bounded converter could not interpret the source."""


@functools.lru_cache(maxsize=24)
def tool_version(name: str) -> str:
    try:
        flag = "-version" if name in {"ffmpeg", "ffprobe"} else "--version"
        result = subprocess.run([name, flag], capture_output=True, timeout=6, check=False)
        lines = (result.stdout or result.stderr).decode("utf-8", errors="replace").splitlines()
        return lines[0][:180] if lines and result.returncode == 0 else "version unavailable"
    except (OSError, subprocess.TimeoutExpired):
        return "version unavailable"


class Workbench:
    def __init__(self, scratch: Path):
        self.scratch = scratch
        self.tools = []
        self.log = []

    def record(self, name: str, version: str) -> None:
        entry = {"name": name, "version": version}
        if entry not in self.tools:
            self.tools.append(entry)

    def builtin(self, name: str) -> None:
        self.record(name, "1.0 / Python " + platform.python_version())

    def run(self, name: str, args: list[str], *, timeout: int = 35) -> bytes | None:
        binary = shutil.which(name)
        if binary is None:
            self.log.append({"tool": name, "status": "unavailable"})
            return None
        self.record(name, tool_version(name))
        command = [binary, *args]
        invocation = {"tool": name, "args": [Path(arg).name if str(self.scratch) in arg else arg for arg in args]}
        try:
            with (self.scratch / "converter.stdout").open("w+b") as output:
                subprocess.run(
                    command, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL,
                    cwd=self.scratch, timeout=timeout, check=True,
                )
                output.seek(0)
                captured = output.read(MAX_TEXT_BYTES + 1)
            if len(captured) > MAX_TEXT_BYTES:
                self.log.append({**invocation, "status": "output limit"})
                return None
        except subprocess.TimeoutExpired:
            self.log.append({**invocation, "status": "time limit"})
            return None
        except (OSError, subprocess.CalledProcessError):
            self.log.append({**invocation, "status": "error"})
            return None
        self.log.append({**invocation, "status": "ok"})
        return captured

