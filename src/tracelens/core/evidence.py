# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only evidence intake: streaming hashes, file-type sniffing, timestamps."""
from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, Callable

from .models import EvidenceItem, Hashes

BLOCK = 4 * 1024 * 1024

_BMFF_BRANDS = {
    b"heic": "heic", b"heix": "heic", b"heim": "heic", b"heis": "heic", b"hevc": "heic",
    b"mif1": "heic", b"msf1": "heic", b"avif": "avif", b"avis": "avif",
    b"crx ": "cr3", b"qt  ": "mov",
}


def hash_stream(fp: BinaryIO, block: int = BLOCK,
                progress: Callable[[int], None] | None = None) -> Hashes:
    md5, sha1, sha256 = hashlib.md5(), hashlib.sha1(), hashlib.sha256()
    buf = bytearray(block)
    view = memoryview(buf)
    done = 0
    while True:
        n = fp.readinto(buf) if hasattr(fp, "readinto") else None
        if n is None:
            chunk = fp.read(block)
            n = len(chunk)
            view = memoryview(chunk)
        if not n:
            break
        part = view[:n]
        md5.update(part); sha1.update(part); sha256.update(part)
        done += n
        if progress:
            progress(done)
    return Hashes(md5.hexdigest(), sha1.hexdigest(), sha256.hexdigest())


def hash_file(path: Path, progress: Callable[[int], None] | None = None) -> Hashes:
    with open(path, "rb") as fp:
        return hash_stream(fp, progress=progress)


def sniff_type(head: bytes) -> str:
    """Identify the real file type from its first bytes (at least 32 recommended)."""
    h = head
    if h.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if h.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if h[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if h.startswith(b"FUJIFILMCCD-RAW"):
        return "raf"
    if h.startswith(b"IIRO") or h.startswith(b"IIRS"):
        return "orf"
    if h.startswith(b"IIU\x00"):
        return "rw2"
    if h.startswith(b"II*\x00") or h.startswith(b"MM\x00*"):
        if h[8:10] == b"CR":
            return "cr2"
        return "tiff"
    if h.startswith(b"RIFF") and h[8:12] == b"WEBP":
        return "webp"
    if len(h) >= 12 and h[4:8] == b"ftyp":
        brand = h[8:12]
        return _BMFF_BRANDS.get(brand, "mp4")
    if h.startswith(b"PK\x03\x04"):
        return "zip"
    if h.startswith(b"BM") and len(h) >= 2:
        return "bmp"
    return "unknown"


def _ts(v: float) -> datetime:
    return datetime.fromtimestamp(v, tz=timezone.utc)


def intake(path: Path) -> EvidenceItem:
    """Open an evidence file read-only, hash it and record its file-system times."""
    path = Path(path)
    st = os.stat(path)
    with open(path, "rb") as fp:
        head = fp.read(64)
        fp.seek(0)
        hashes = hash_stream(fp)
    birth = getattr(st, "st_birthtime", st.st_ctime)
    return EvidenceItem(
        path=path.resolve(), size=st.st_size, hashes=hashes,
        detected_type=sniff_type(head), extension=path.suffix.lower().lstrip("."),
        mtime=_ts(st.st_mtime), ctime=_ts(birth), atime=_ts(st.st_atime),
        intake_time=datetime.now(timezone.utc))
