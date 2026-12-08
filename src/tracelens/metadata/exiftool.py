# SPDX-License-Identifier: GPL-3.0-or-later
"""Wrapper around the bundled ExifTool (by Phil Harvey) running as a persistent process."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

COMMON = ["-charset", "filename=utf8", "-api", "LargeFileSupport=1"]


def vendor_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "vendor"
    return Path(__file__).resolve().parents[3] / "vendor"


def find_exiftool() -> list[str]:
    """Command prefix that runs the bundled ExifTool on this platform."""
    v = vendor_dir()
    if os.name == "nt":
        base = v / "exiftool-win" / "exiftool_files"
        return [str(base / "perl.exe"), str(base / "exiftool.pl")]
    return ["perl", str(v / "exiftool" / "exiftool")]


class ExifToolError(RuntimeError):
    pass


class ExifTool:
    """Persistent `-stay_open` ExifTool process. Thread-safe; one request at a time."""

    def __init__(self, cmd: list[str] | None = None):
        self.cmd = cmd or find_exiftool()
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._n = 0
        self._stderr: list[bytes] = []
        self.version = ""

    # -- lifecycle --------------------------------------------------------
    def start(self) -> "ExifTool":
        if self._proc:
            return self
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._proc = subprocess.Popen(
            self.cmd + ["-stay_open", "True", "-@", "-"], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags)
        threading.Thread(target=self._drain, daemon=True).start()
        self.version = self._execute(["-ver"]).decode().strip()
        return self

    def _drain(self) -> None:
        assert self._proc and self._proc.stderr
        for line in self._proc.stderr:
            self._stderr.append(line)
            del self._stderr[:-200]

    def stop(self) -> None:
        if not self._proc:
            return
        try:
            self._proc.stdin.write(b"-stay_open\nFalse\n")
            self._proc.stdin.flush()
            self._proc.wait(timeout=5)
        except Exception:
            self._proc.kill()
        self._proc = None

    def __enter__(self) -> "ExifTool":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()

    # -- requests ---------------------------------------------------------
    def _execute(self, args: list[str]) -> bytes:
        if not self._proc:
            self.start()
        with self._lock:
            self._n += 1
            marker = f"{{ready{self._n}}}".encode()
            payload = "\n".join(args + [f"-execute{self._n}"]) + "\n"
            self._proc.stdin.write(payload.encode("utf-8"))
            self._proc.stdin.flush()
            out = bytearray()
            fd = self._proc.stdout
            while True:
                chunk = os.read(fd.fileno(), 65536)
                if not chunk:
                    raise ExifToolError("ExifTool process ended unexpectedly")
                out += chunk
                idx = out.rfind(marker)
                if idx != -1 and out[idx:].rstrip(b"\r\n") == marker:
                    return bytes(out[:idx])

    def read(self, path: Path) -> dict[str, Any]:
        """All metadata as {"Group:Tag": value}, numeric values unformatted (-n)."""
        raw = self._execute(["-json", "-G1", "-a", "-u", "-n", *COMMON,
                             "-api", "RequestTags=JPEGDigest,JPEGQualityEstimate", str(path)])
        try:
            data = json.loads(raw.decode("utf-8", "replace") or "[]")
        except json.JSONDecodeError:
            return {"ExifTool:Error": "Unreadable ExifTool output"}
        return data[0] if data else {}

    def read_text(self, path: Path) -> dict[str, Any]:
        """Human-readable (print-converted) values, same keys as read()."""
        raw = self._execute(["-json", "-G1", "-a", "-u", *COMMON, str(path)])
        try:
            data = json.loads(raw.decode("utf-8", "replace") or "[]")
        except json.JSONDecodeError:
            return {}
        return data[0] if data else {}

    def read_binary(self, path: Path, tag: str) -> bytes | None:
        out = self._execute(["-b", f"-{tag}", *COMMON, str(path)])
        return out or None

    def write_for_tests(self, path: Path, args: list[str]) -> None:
        """One-shot write used only to build test fixtures; never used on evidence."""
        r = subprocess.run(self.cmd + ["-overwrite_original", *COMMON, *args, str(path)],
                           capture_output=True)
        if r.returncode != 0:
            raise ExifToolError(r.stderr.decode(errors="replace"))
