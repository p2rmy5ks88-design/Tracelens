# SPDX-License-Identifier: GPL-3.0-or-later
"""Streaming ZIP central-directory reader (ZIP64 aware) with an on-disk SQLite index, so archives with
hundreds of thousands of entries are listed and read with bounded memory."""
from __future__ import annotations

import io
import sqlite3
import struct
import zlib
from datetime import datetime
from pathlib import Path

from .tar_index import container_key, default_index_dir

EOCD = b"PK\x05\x06"
EOCD64 = b"PK\x06\x06"
LOC64 = b"PK\x06\x07"
CDH = b"PK\x01\x02"
LFH = b"PK\x03\x04"


def _find_cd(f) -> tuple[int, int, int]:
    """(offset, size, entries) of the central directory."""
    f.seek(0, io.SEEK_END)
    end = f.tell()
    tail_len = min(end, 65557 + 20)
    f.seek(end - tail_len)
    tail = f.read(tail_len)
    i = tail.rfind(EOCD)
    if i < 0:
        raise ValueError("Not a ZIP archive (no end-of-central-directory record)")
    n, size, off = struct.unpack_from("<HII", tail, i + 10)
    if n == 0xFFFF or size == 0xFFFFFFFF or off == 0xFFFFFFFF:
        j = tail.rfind(LOC64, 0, i)
        if j >= 0:
            eocd64_off = struct.unpack_from("<Q", tail, j + 8)[0]
            f.seek(eocd64_off)
            rec = f.read(56)
            if rec[:4] == EOCD64:
                n, size, off = struct.unpack_from("<QQQ", rec, 32)
    return off, size, n


def _dos_time(d: int, t: int) -> datetime | None:
    try:
        return datetime(1980 + (d >> 9), (d >> 5) & 15, d & 31, t >> 11, (t >> 5) & 63, (t & 31) * 2)
    except ValueError:
        return None


def iter_central_directory(path: Path):
    """Yield (name, method, comp_size, size, local_header_offset, mtime, flags, crc) per entry, streaming."""
    with open(path, "rb") as f:
        off, size, _ = _find_cd(f)
        f.seek(off)
        r = f
        read = 0
        while read < size:
            hdr = r.read(46)
            if len(hdr) < 46 or hdr[:4] != CDH:
                break
            (flags, method, mtime, mdate, crc, csize, usize, nlen, elen, clen, _d, _ia, _ea,
             lho) = struct.unpack_from("<HHHHIIIHHHHHII", hdr, 8)
            name_b = r.read(nlen)
            extra = r.read(elen)
            r.read(clen)
            read += 46 + nlen + elen + clen
            if usize == 0xFFFFFFFF or csize == 0xFFFFFFFF or lho == 0xFFFFFFFF:
                p = 0
                while p + 4 <= len(extra):
                    hid, hlen = struct.unpack_from("<HH", extra, p)
                    if hid == 1:
                        vals = list(struct.unpack_from("<" + "Q" * (hlen // 8), extra, p + 4))
                        if usize == 0xFFFFFFFF and vals:
                            usize = vals.pop(0)
                        if csize == 0xFFFFFFFF and vals:
                            csize = vals.pop(0)
                        if lho == 0xFFFFFFFF and vals:
                            lho = vals.pop(0)
                        break
                    p += 4 + hlen
            name = name_b.decode("utf-8" if flags & 0x800 else "cp437", "replace")
            if name.endswith("/"):
                continue
            yield name, method, csize, usize, lho, _dos_time(mdate, mtime), flags, crc


def build_index(zip_path: Path, db_path: Path) -> None:
    tmp = db_path.with_suffix(".partial")
    if tmp.exists():
        tmp.unlink()
    con = sqlite3.connect(tmp)
    con.execute("CREATE TABLE members(path TEXT PRIMARY KEY, name TEXT, method INTEGER, csize INTEGER, "
                "size INTEGER, offset INTEGER, mtime TEXT, flags INTEGER, crc INTEGER)")
    batch = []
    for name, method, csize, size, off, mt, flags, crc in iter_central_directory(zip_path):
        norm = name.replace("\\", "/")
        while norm.startswith("./"):
            norm = norm[2:]
        batch.append((norm.lstrip("/"), name, method, csize, size, off, mt.isoformat() if mt else None, flags, crc))
        if len(batch) >= 5000:
            con.executemany("INSERT OR REPLACE INTO members VALUES (?,?,?,?,?,?,?,?,?)", batch)
            batch = []
    con.executemany("INSERT OR REPLACE INTO members VALUES (?,?,?,?,?,?,?,?,?)", batch)
    con.commit()
    con.close()
    tmp.replace(db_path)


def open_index(zip_path: Path, index_dir: Path | None) -> sqlite3.Connection:
    index_dir = Path(index_dir or default_index_dir())
    index_dir.mkdir(parents=True, exist_ok=True)
    db = index_dir / f"zip2_{container_key(zip_path)[:24]}.sqlite"
    if not db.exists():
        build_index(zip_path, db)
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True, check_same_thread=False)


class _Inflate(io.RawIOBase):
    def __init__(self, f, start: int, csize: int):
        self._f, self._pos, self._left = f, start, csize
        self._d = zlib.decompressobj(-15)
        self._buf = b""

    def readable(self):
        return True

    def readinto(self, b):
        while not self._buf and (self._left > 0 or self._d.unconsumed_tail):
            chunk = b""
            if self._left > 0:
                self._f.seek(self._pos)
                chunk = self._f.read(min(1 << 20, self._left))
                self._pos += len(chunk)
                self._left -= len(chunk)
                if not chunk:
                    self._left = 0
            self._buf = self._d.decompress(self._d.unconsumed_tail + chunk, 1 << 20)
            if self._left <= 0 and not self._d.unconsumed_tail:
                self._buf += self._d.flush()
                break
        n = min(len(b), len(self._buf))
        b[:n] = self._buf[:n]
        self._buf = self._buf[n:]
        return n

    def close(self):
        self._f.close()
        super().close()


def open_member(zip_path: Path, method: int, csize: int, size: int, offset: int, flags: int = 0):
    from .container import _Slice
    if flags & 1:
        raise IOError("This ZIP entry is encrypted; TraceLens does not decrypt containers")
    f = open(zip_path, "rb")
    f.seek(offset)
    lh = f.read(30)
    if lh[:4] != LFH:
        f.close()
        raise IOError("Bad local file header")
    nlen, elen = struct.unpack_from("<HH", lh, 26)
    start = offset + 30 + nlen + elen
    if method == 0:
        f.close()
        return io.BufferedReader(_Slice(zip_path, start, size), buffer_size=1 << 20)
    if method == 8:
        return io.BufferedReader(_Inflate(f, start, csize), buffer_size=1 << 20)
    f.close()
    raise IOError(f"Unsupported ZIP compression method {method}")
