# SPDX-License-Identifier: GPL-3.0-or-later
"""Uniform read-only access to extraction containers: ZIP, Cellebrite UFDR, TAR, TAR.GZ and folders.

Members are addressed by their device-style path (forward slashes, no leading './' or '/').
Nothing here ever opens a container for writing.
"""
from __future__ import annotations

import hashlib
import io
import logging
import os
import re
import tarfile
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, Iterator, Protocol
from xml.etree.ElementTree import iterparse

from ..core.models import Hashes
from . import tar_index

log = logging.getLogger(__name__)
COPY = 1 << 20


@dataclass(frozen=True)
class Member:
    path: str
    size: int
    mtime: datetime | None


@dataclass
class CopiedMember:
    member: Member
    local: Path
    hashes: Hashes


class Container(Protocol):
    kind: str
    source: Path

    def members(self) -> Iterator[Member]: ...
    def find_suffix(self, suffix: str) -> list[Member]: ...
    def open(self, m: Member) -> BinaryIO: ...
    def close(self) -> None: ...


from .tar_index import norm_path as _norm  # noqa: E402


class _Base:
    kind = "base"

    def key(self) -> str:
        """Identity of this source, used to keep copies from different sources apart."""
        src = Path(self.source)
        if src.is_file():
            return tar_index.container_key(src)[:16]
        return hashlib.sha256(str(src.resolve()).encode()).hexdigest()[:16]

    def expected_crc(self, m: "Member") -> int | None:
        return None

    def find_suffix(self, suffix: str) -> list[Member]:
        suffix = suffix.lstrip("/")
        return [m for m in self.members() if m.path == suffix or m.path.endswith("/" + suffix)]

    def find_glob(self, pattern: str) -> list[Member]:
        rx = re.compile(pattern)
        return [m for m in self.members() if rx.search(m.path)]

    def close(self) -> None:
        pass


class ZipContainer(_Base):
    """ZIP read through a streamed central directory and an on-disk index (bounded memory for huge archives)."""
    kind = "zip"

    def __init__(self, path: Path, index_dir: Path | None = None):
        from . import zip_index
        self.source = Path(path)
        self._zi = zip_index
        self._con = zip_index.open_index(self.source, index_dir)

    def _row(self, path: str):
        return self._con.execute("SELECT method, csize, size, offset, flags FROM members WHERE path = ?",
                                 (path,)).fetchone()

    def expected_crc(self, m: Member) -> int | None:
        local = self._local_name(m)
        row = self._con.execute("SELECT crc FROM members WHERE path = ?", (local,)).fetchone()
        return row[0] if row else None

    def _local_name(self, m: Member) -> str:
        return m.path

    def members(self) -> Iterator[Member]:
        for path, size, mt in self._con.execute("SELECT path, size, mtime FROM members"):
            yield Member(path, size, datetime.fromisoformat(mt) if mt else None)

    def find_suffix(self, suffix: str) -> list[Member]:
        suffix = suffix.lstrip("/")
        rows = self._con.execute("SELECT path, size, mtime FROM members WHERE path = ? OR path LIKE ? ESCAPE '\\'",
                                 (suffix, "%/" + suffix.replace("%", "\\%").replace("_", "\\_")))
        return [Member(p, s, datetime.fromisoformat(t) if t else None) for p, s, t in rows]

    def open(self, m: Member) -> BinaryIO:
        return self._open_path(m.path)

    def _open_path(self, path: str) -> BinaryIO:
        row = self._row(path)
        if row is None:
            raise KeyError(path)
        return self._zi.open_member(self.source, *row)

    def close(self):
        self._con.close()


class UfdrContainer(ZipContainer):
    """Cellebrite UFDR: a ZIP with report.xml mapping each device path to a 'Local Path' inside the package
    (structure as documented by UFDR2DIR, MIT licence, tested on Josh Hickman's public data).
    report.xml is streamed once and the mapping is kept in an on-disk index, so multi-GB reports stay bounded."""
    kind = "ufdr"

    def __init__(self, path: Path, index_dir: Path | None = None):
        super().__init__(path, index_dir)
        idx = Path(index_dir or tar_index.default_index_dir())
        db = idx / f"ufdr_{tar_index.container_key(self.source)[:24]}.sqlite"
        if not db.exists():
            self._build_map(db)
        import sqlite3
        self._map = sqlite3.connect(f"file:{db}?mode=ro", uri=True, check_same_thread=False)
        self._has_map = self._map.execute("SELECT COUNT(*) FROM map").fetchone()[0] > 0

    def _build_map(self, db: Path):
        import sqlite3
        tmp = db.with_suffix(".partial")
        if tmp.exists():
            tmp.unlink()
        con = sqlite3.connect(tmp)
        con.execute("CREATE TABLE map(dev TEXT PRIMARY KEY, local TEXT, size INTEGER, mtime TEXT)")
        batch = []
        try:
            with self._open_path("report.xml") as f:
                current = None
                ctx = iterparse(f, events=("start", "end"))
                _, root = next(ctx)
                n = 0
                for event, el in ctx:
                    tag = el.tag.rsplit("}", 1)[-1]
                    if event == "start":
                        if tag == "file":
                            current = el.get("path")
                        continue
                    if tag == "item" and el.get("name") == "Local Path" and current:
                        local = _norm(el.text or "")
                        row = self._con.execute("SELECT size, mtime FROM members WHERE path = ?", (local,)).fetchone()
                        if local and row:
                            # first occurrence wins; later duplicates (e.g. carved copies) do not replace it
                            batch.append((_norm(current), local, row[0], row[1]))
                    if tag == "file":
                        current = None
                    el.clear()
                    n += 1
                    if n % 2000 == 0:
                        root.clear()
                        if batch:
                            con.executemany("INSERT OR IGNORE INTO map VALUES (?,?,?,?)", batch)
                            batch = []
        except KeyError:
            log.warning("UFDR has no report.xml; using package paths")
        con.executemany("INSERT OR IGNORE INTO map VALUES (?,?,?,?)", batch)
        con.commit()
        con.close()
        tmp.replace(db)

    def members(self) -> Iterator[Member]:
        if not self._has_map:
            yield from super().members()
            return
        for dev, size, mt in self._map.execute("SELECT dev, size, mtime FROM map"):
            yield Member(dev, size, datetime.fromisoformat(mt) if mt else None)

    def find_suffix(self, suffix: str) -> list[Member]:
        if not self._has_map:
            return super().find_suffix(suffix)
        suffix = suffix.lstrip("/")
        rows = self._map.execute("SELECT dev, size, mtime FROM map WHERE dev = ? OR dev LIKE ? ESCAPE '\\'",
                                 (suffix, "%/" + suffix.replace("%", "\\%").replace("_", "\\_")))
        return [Member(p, s, datetime.fromisoformat(t) if t else None) for p, s, t in rows]

    def _local_name(self, m: Member) -> str:
        row = self._map.execute("SELECT local FROM map WHERE dev = ?", (m.path,)).fetchone() if self._has_map else None
        return row[0] if row else m.path

    def open(self, m: Member) -> BinaryIO:
        return self._open_path(self._local_name(m))

    def close(self):
        self._map.close()
        super().close()


class TarContainer(_Base):
    kind = "tar"

    def __init__(self, path: Path, index_dir: Path | None):
        self.source = Path(path)
        self._con = tar_index.open_index(self.source, Path(index_dir or tar_index.default_index_dir()))
        self._f = open(self.source, "rb")

    def members(self) -> Iterator[Member]:
        for path, _, size, mtime in self._con.execute("SELECT path, offset, size, mtime FROM members"):
            yield Member(path, size, datetime.fromtimestamp(mtime, tz=timezone.utc) if mtime else None)

    def find_suffix(self, suffix: str) -> list[Member]:
        suffix = suffix.lstrip("/")
        rows = self._con.execute("SELECT path, size, mtime FROM members WHERE path = ? OR path LIKE ?",
                                 (suffix, "%/" + suffix))
        return [Member(p, s, datetime.fromtimestamp(t, tz=timezone.utc) if t else None) for p, s, t in rows]

    def open(self, m: Member) -> BinaryIO:
        row = self._con.execute("SELECT offset, size FROM members WHERE path = ?", (m.path,)).fetchone()
        if row is None:
            raise KeyError(m.path)
        return _Slice(self.source, row[0], row[1])

    def close(self):
        self._con.close()
        self._f.close()


class _Slice(io.RawIOBase):
    """Read-only window onto part of a file."""

    def __init__(self, path: Path, offset: int, size: int):
        self._f = open(path, "rb")
        self._off, self._size, self._pos = offset, size, 0

    def readable(self):
        return True

    def readinto(self, b):
        n = min(len(b), self._size - self._pos)
        if n <= 0:
            return 0
        self._f.seek(self._off + self._pos)
        data = self._f.read(n)
        b[:len(data)] = data
        self._pos += len(data)
        return len(data)

    def close(self):
        self._f.close()
        super().close()


class TgzContainer(_Base):
    """Compressed TAR: no random access; listing and reading each need a sequential pass."""
    kind = "tgz"

    def __init__(self, path: Path):
        self.source = Path(path)
        self._list: list[Member] | None = None
        log.warning("Compressed TAR: every file read needs a pass through the archive; this is slow for large files")

    def members(self) -> Iterator[Member]:
        if self._list is None:
            out = []
            with tarfile.open(self.source, "r|*") as t:
                for ti in t:
                    if ti.isfile():
                        out.append(Member(_norm(ti.name), ti.size, datetime.fromtimestamp(ti.mtime, tz=timezone.utc)))
            self._list = out
        return iter(self._list)

    def open(self, m: Member) -> BinaryIO:
        tmp = tempfile.SpooledTemporaryFile(max_size=64 << 20)
        with tarfile.open(self.source, "r|*") as t:
            for ti in t:
                if ti.isfile() and _norm(ti.name) == m.path:
                    src = t.extractfile(ti)
                    for b in iter(lambda: src.read(COPY), b""):
                        tmp.write(b)
                    tmp.seek(0)
                    return tmp
        raise KeyError(m.path)


class FolderContainer(_Base):
    kind = "folder"

    def __init__(self, path: Path):
        self.source = Path(path)
        self._cache: list[Member] | None = None

    def members(self) -> Iterator[Member]:
        if self._cache is None:
            import stat as _stat
            out = []
            for root, _, files in os.walk(self.source):
                for n in files:
                    p = Path(root) / n
                    try:
                        st = os.lstat(p)
                    except OSError:
                        continue
                    if _stat.S_ISLNK(st.st_mode) or not _stat.S_ISREG(st.st_mode):
                        continue   # symlinks in unpacked extractions often point outside it or nowhere
                    out.append(Member(p.relative_to(self.source).as_posix(), st.st_size,
                                      datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)))
            self._cache = out
        return iter(self._cache)

    def open(self, m: Member) -> BinaryIO:
        return open(self.source / m.path, "rb")


def origin_of(c: Container, m: Member) -> dict:
    """Provenance of an item read from a container, recorded with its examination result."""
    o = {"container": str(c.source), "container_key": c.key(), "member": m.path,
         "member_mtime": m.mtime.isoformat() if m.mtime else None}
    if getattr(c, "index_dir", None):
        o["index_dir"] = str(c.index_dir)
    return o


def open_container(path: Path, index_dir: Path | None) -> Container:
    path = Path(path)
    c = _open(path, index_dir)
    c.index_dir = Path(index_dir) if index_dir else None
    return c


def _open(path: Path, index_dir: Path | None) -> Container:
    if path.is_dir():
        return FolderContainer(path)
    name = path.name.lower()
    if name.endswith(".ufdr"):
        return UfdrContainer(path, index_dir)
    if name.endswith((".tar.gz", ".tgz", ".tar.bz2", ".tar.xz")):
        return TgzContainer(path)
    if name.endswith(".tar"):
        return TarContainer(path, index_dir)
    if zipfile.is_zipfile(path):
        return ZipContainer(path, index_dir)
    if tarfile.is_tarfile(path):
        return TarContainer(path, index_dir)
    raise ValueError(f"Unsupported container: {path.name}")


_BAD = re.compile(r'[<>:"|?*\x00-\x1f]')


def local_name(member_path: str) -> Path:
    """A valid Windows/macOS relative path for a member (tree kept, components and total length capped)."""
    parts = [(_BAD.sub("_", p).rstrip(" .") or "_")[:120] for p in member_path.split("/") if p not in ("", ".", "..")]
    rel = "/".join(parts)
    if len(rel) > 240:
        tail = hashlib.sha256(member_path.encode()).hexdigest()[:16]
        last = parts[-1]
        stem, dot, ext = last.rpartition(".")
        keep = (stem if dot else last)[:40] + f"_{tail}" + (f".{ext[:10]}" if dot else "")
        head = "/".join(parts[:-1])[: 240 - len(keep) - 1].rstrip("/")
        rel = f"{head}/{keep}" if head else keep
    return Path(rel)


def copy_out(c: Container, m: Member, dest_dir: Path, audit=None) -> CopiedMember:
    """Copy a member into dest_dir/<source key>/<sanitised member path>, hashing while copying.
    Never overwrites a different file; checks the ZIP CRC-32 and the recorded size."""
    import zlib
    base = Path(dest_dir) / c.key() / local_name(m.path)
    base.parent.mkdir(parents=True, exist_ok=True)
    md5, sha1, sha256 = hashlib.md5(), hashlib.sha1(), hashlib.sha256()
    crc, n = 0, 0
    tmp = base.with_name(base.name + ".partial")
    with c.open(m) as src, open(tmp, "wb") as out:
        for b in iter(lambda: src.read(COPY), b""):
            md5.update(b), sha1.update(b), sha256.update(b)
            crc = zlib.crc32(b, crc)
            n += len(b)
            out.write(b)
    want = c.expected_crc(m)
    if want is not None and crc != want:
        tmp.unlink(missing_ok=True)
        raise IOError(f"CRC-32 mismatch for {m.path}: the container entry is damaged")
    if m.size and n != m.size:
        tmp.unlink(missing_ok=True)
        raise IOError(f"Size mismatch for {m.path}: read {n} bytes, container records {m.size}")
    hashes = Hashes(md5.hexdigest(), sha1.hexdigest(), sha256.hexdigest())
    dest, k = base, 1
    while dest.exists():
        if _sha256_file(dest) == hashes.sha256:
            break
        k += 1
        dest = base.with_name(f"{base.stem}__{k}{base.suffix}")
    if dest.exists():
        tmp.unlink()
    else:
        tmp.replace(dest)
    if _sha256_file(dest) != hashes.sha256:
        raise IOError(f"Copy of {m.path} does not match the source")
    if audit:
        audit.write("copied_out", container=str(c.source), kind=c.kind, member=m.path, size=m.size,
                    local=str(dest), md5=hashes.md5, sha1=hashes.sha1, sha256=hashes.sha256)
    return CopiedMember(m, dest, hashes)


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(COPY), b""):
            h.update(b)
    return h.hexdigest()


def container_hash(path: Path, progress=None, cancel=None) -> Hashes | None:
    from ..core.evidence import hash_stream
    with open(path, "rb") as f:
        return hash_stream(f, progress=progress)
