# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only data sources for carving: raw images, E01 evidence files, physical devices."""
from __future__ import annotations

import os
import platform
import subprocess
from pathlib import Path
from typing import Protocol

SECTOR = 512


class Source(Protocol):
    size: int
    description: str

    def read(self, offset: int, length: int) -> bytes: ...
    def close(self) -> None: ...


class RawSource:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._f = open(self.path, "rb")
        self.size = os.fstat(self._f.fileno()).st_size
        self.description = f"Raw image {self.path.name}"

    def read(self, offset: int, length: int) -> bytes:
        if offset >= self.size or length <= 0:
            return b""
        self._f.seek(offset)
        return self._f.read(min(length, self.size - offset))

    def close(self) -> None:
        self._f.close()


class EwfSource:
    def __init__(self, paths: list[Path]):
        try:
            import pyewf  # type: ignore
            if pyewf is None:
                raise ImportError
        except ImportError as e:
            raise ImportError("E01 support requires libewf-python (pip install libewf-python)") from e
        self._h = pyewf.handle()
        self._h.open([str(p) for p in paths])
        self.size = self._h.get_media_size()
        self.description = f"E01 evidence {Path(paths[0]).name}"

    def read(self, offset: int, length: int) -> bytes:
        if offset >= self.size or length <= 0:
            return b""
        return self._h.read_buffer_at_offset(min(length, self.size - offset), offset)

    def close(self) -> None:
        self._h.close()


class DeviceSource:
    """Physical drive / card opened read-only. Reads are aligned to whole sectors."""

    def __init__(self, device: str):
        self.device = device
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
        self._fd = os.open(device, flags)
        self.size = self._device_size()
        self.description = f"Device {device}"

    def _device_size(self) -> int:
        try:
            end = os.lseek(self._fd, 0, os.SEEK_END)
            if end > 0:
                return end
        except OSError:
            pass
        if platform.system() == "Windows":
            import ctypes
            import msvcrt
            from ctypes import wintypes
            h = msvcrt.get_osfhandle(self._fd)
            out = ctypes.c_longlong()
            ret = wintypes.DWORD()
            IOCTL_DISK_GET_LENGTH_INFO = 0x7405C
            ok = ctypes.windll.kernel32.DeviceIoControl(h, IOCTL_DISK_GET_LENGTH_INFO, None, 0,
                                                        ctypes.byref(out), 8, ctypes.byref(ret), None)
            if ok:
                return out.value
        raise OSError(f"Cannot determine size of {self.device}")

    def read(self, offset: int, length: int) -> bytes:
        if offset >= self.size or length <= 0:
            return b""
        length = min(length, self.size - offset)
        a0 = offset - offset % SECTOR
        a1 = -(-(offset + length) // SECTOR) * SECTOR
        os.lseek(self._fd, a0, os.SEEK_SET)
        buf = os.read(self._fd, a1 - a0)
        return buf[offset - a0: offset - a0 + length]

    def close(self) -> None:
        os.close(self._fd)


def _ewf_segments(first: Path) -> list[Path]:
    try:
        import pyewf  # type: ignore
        if pyewf is not None:
            return [Path(p) for p in pyewf.glob(str(first))]
    except (ImportError, AttributeError):
        pass
    return [first]


def is_device_path(p: str) -> bool:
    return p.startswith("\\\\.\\") or p.startswith("/dev/")


def open_source(path_or_device: str) -> Source:
    if is_device_path(path_or_device):
        return DeviceSource(path_or_device)
    p = Path(path_or_device)
    if p.suffix.lower() in (".e01", ".ex01", ".l01"):
        return EwfSource(_ewf_segments(p) if _has_pyewf() else [p])
    return RawSource(p)


def _has_pyewf() -> bool:
    try:
        import pyewf  # type: ignore
        return pyewf is not None
    except ImportError:
        return False


def list_devices() -> list[dict]:
    """Best-effort list of physical drives: [{"path", "label", "size"}]."""
    out: list[dict] = []
    system = platform.system()
    try:
        if system == "Linux":
            for d in sorted(Path("/sys/block").iterdir()):
                if d.name.startswith(("loop", "ram", "zram", "dm-")):
                    continue
                size = int((d / "size").read_text()) * 512
                model = (d / "device" / "model").read_text().strip() if (d / "device" / "model").exists() else ""
                out.append({"path": f"/dev/{d.name}", "label": model or d.name, "size": size})
        elif system == "Darwin":
            import plistlib
            pl = plistlib.loads(subprocess.run(["diskutil", "list", "-plist", "physical"],
                                               capture_output=True, timeout=10).stdout)
            for disk in pl.get("AllDisksAndPartitions", []):
                out.append({"path": f"/dev/r{disk['DeviceIdentifier']}", "label": disk["DeviceIdentifier"],
                            "size": disk.get("Size", 0)})
        elif system == "Windows":
            r = subprocess.run(["powershell", "-NoProfile", "-Command",
                                "Get-Disk | ForEach-Object { \"$($_.Number)|$($_.FriendlyName)|$($_.Size)\" }"],
                               capture_output=True, text=True, timeout=15,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            for line in r.stdout.splitlines():
                parts = line.strip().split("|")
                if len(parts) == 3:
                    out.append({"path": f"\\\\.\\PhysicalDrive{parts[0]}", "label": parts[1],
                                "size": int(parts[2] or 0)})
    except Exception:
        return out
    return out
