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
    """Physical drive / card opened read-only. Reads are aligned to the device's sector size."""

    def __init__(self, device: str):
        self.device = device
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
        self._fd = os.open(device, flags)
        self.sector = self._sector_size()
        self.size = self._device_size()
        self.description = f"Device {device}"

    def _ioctl_int(self, req: int, fmt: str) -> int | None:
        try:
            import fcntl
            import struct
            buf = fcntl.ioctl(self._fd, req, b"\x00" * struct.calcsize(fmt))
            return struct.unpack(fmt, buf)[0]
        except Exception:
            return None

    def _sector_size(self) -> int:
        system = platform.system()
        if system == "Darwin":
            v = self._ioctl_int(0x40046418, "I")  # DKIOCGETBLOCKSIZE
        elif system == "Linux":
            v = self._ioctl_int(0x1268, "i")  # BLKSSZGET
        elif system == "Windows":
            v = self._win_geometry()[1]
        else:
            v = None
        return v if v and v >= 512 and v % 512 == 0 else SECTOR

    def _win_geometry(self) -> tuple[int | None, int | None]:
        try:
            import ctypes
            import msvcrt
            from ctypes import wintypes
            h = msvcrt.get_osfhandle(self._fd)
            buf = ctypes.create_string_buffer(256)
            ret = wintypes.DWORD()
            IOCTL_DISK_GET_DRIVE_GEOMETRY_EX = 0x700A0
            if ctypes.windll.kernel32.DeviceIoControl(h, IOCTL_DISK_GET_DRIVE_GEOMETRY_EX, None, 0, buf, 256,
                                                      ctypes.byref(ret), None):
                import struct
                # DISK_GEOMETRY (24 bytes): Cylinders(8) MediaType(4) TracksPerCyl(4) SectorsPerTrack(4) BytesPerSector(4)
                bps = struct.unpack_from("<I", buf.raw, 20)[0]
                size = struct.unpack_from("<q", buf.raw, 24)[0]
                return size, bps
        except Exception:
            pass
        return None, None

    def _device_size(self) -> int:
        system = platform.system()
        if system == "Darwin":
            count = self._ioctl_int(0x40086419, "Q")  # DKIOCGETBLOCKCOUNT
            if count:
                return count * self.sector
        if system == "Linux":
            v = self._ioctl_int(0x80081272, "Q")  # BLKGETSIZE64
            if v:
                return v
        try:
            end = os.lseek(self._fd, 0, os.SEEK_END)
            if end > 0:
                return end
        except OSError:
            pass
        if system == "Windows":
            size, _ = self._win_geometry()
            if size:
                return size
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
        sec = self.sector
        a0 = offset - offset % sec
        a1 = -(-(offset + length) // sec) * sec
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


def _linux_disk_from_devnum(major: int, minor: int) -> str | None:
    p = Path(f"/sys/dev/block/{major}:{minor}")
    if not p.exists():
        return None
    real = p.resolve()
    if (real / "partition").exists():
        real = real.parent
    return f"/dev/{real.name}"


def whole_disk(device: str) -> str | None:
    """Normalise a device path to its whole-disk identifier (partition -> disk, raw -> block)."""
    system = platform.system()
    try:
        if system == "Linux":
            st = os.stat(device)
            return _linux_disk_from_devnum(os.major(st.st_rdev), os.minor(st.st_rdev)) or device
        if system == "Darwin":
            import re
            m = re.match(r"/dev/r?(disk\d+)", device)
            return f"/dev/{m.group(1)}" if m else device
        if system == "Windows":
            return device.lower()
    except OSError:
        return None
    return device


def disk_for_path(path: Path) -> str | None:
    """The whole physical disk holding `path`, in the same form whole_disk() returns, or None."""
    path = Path(path)
    while not path.exists() and path.parent != path:
        path = path.parent
    system = platform.system()
    try:
        if system == "Linux":
            st = os.stat(path)
            return _linux_disk_from_devnum(os.major(st.st_dev), os.minor(st.st_dev))
        if system == "Darwin":
            import plistlib
            out = subprocess.run(["diskutil", "info", "-plist", str(path)], capture_output=True, timeout=10).stdout
            parent = plistlib.loads(out).get("ParentWholeDisk")
            return f"/dev/{parent}" if parent else None
        if system == "Windows":
            import ctypes
            from ctypes import wintypes
            drive = os.path.splitdrive(str(path.resolve()))[0]
            if not drive:
                return None
            k32 = ctypes.windll.kernel32
            h = k32.CreateFileW(f"\\\\.\\{drive}", 0, 3, None, 3, 0, None)
            if h in (-1, 0):
                return None
            buf = ctypes.create_string_buffer(64)
            ret = wintypes.DWORD()
            ok = k32.DeviceIoControl(h, 0x560000, None, 0, buf, 64, ctypes.byref(ret), None)  # VOLUME_DISK_EXTENTS
            k32.CloseHandle(h)
            if ok:
                import struct
                disk = struct.unpack_from("<I", buf.raw, 8)[0]
                return f"\\\\.\\physicaldrive{disk}"
    except Exception:
        return None
    return None


def source_disk(source) -> str | None:
    """Whole disk being read when the source is a device; None for image files."""
    dev = getattr(source, "device", None)
    return whole_disk(dev) if dev else None


def output_conflict(source_path: str, outdir: Path) -> str | None:
    """Message if writing to outdir could overwrite data on the source drive, else None."""
    if not is_device_path(source_path):
        return None
    a, b = whole_disk(source_path), disk_for_path(outdir)
    if a and b and a.lower() == b.lower():
        return "Choose an output folder on a different drive from the one you are scanning."
    return None
