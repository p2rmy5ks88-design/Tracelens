# SPDX-License-Identifier: GPL-3.0-or-later
"""Signature + structure carving across a read-only source (modelled on PhotoRec's approach)."""
from __future__ import annotations

import csv
import hashlib
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..core.audit import AuditLog
from .formats import FORMATS, FormatSpec
from .sources import DeviceSource, Source, disk_for_path, source_disk

CHUNK = 8 * 1024 * 1024
COPY = 1024 * 1024
IMAGE_FORMATS = ["jpeg", "png", "gif", "bmp", "tiff", "raf", "webp", "isobmff"]


@dataclass
class CarvedFile:
    index: int
    offset: int
    length: int
    format: str
    path: Path
    sha256: str
    complete: bool
    decodes: bool


def _check_output(source: Source, outdir: Path) -> None:
    src = source_disk(source)
    if not src:
        return
    out = disk_for_path(outdir)
    if out and out.lower() == src.lower():
        raise ValueError("Output folder must be on a different drive than the source, "
                         "or recovered files could overwrite the deleted data being recovered")


def _decodes(path: Path, fmt: str) -> bool:
    if fmt in ("isobmff", "raf"):
        return False
    try:
        from PIL import Image
        with Image.open(path) as im:
            im.verify()
        return True
    except Exception:
        return False


def _candidates(buf: bytes, base: int, specs: list[FormatSpec], block: int, limit: int):
    out = []
    for spec in specs:
        for hoff, sig in spec.headers:
            i = buf.find(sig)
            while i != -1:
                start = base + i - hoff
                if start % block == 0 and base <= start < limit:
                    out.append((start, spec))
                i = buf.find(sig, i + 1)
    out.sort(key=lambda x: x[0])
    return out


def carve(source: Source, outdir: Path, formats: list[str] | None = None, block_size: int = 512,
          progress: Callable[[int, int, int], None] | None = None,
          cancel: threading.Event | None = None, audit: AuditLog | None = None,
          hash_source: bool | None = None) -> list[CarvedFile]:
    """Scan `source` for files. Complete, decodable files are skipped over; partial ones are not, so an
    intact file that follows a truncated one is still found. The source is hashed during the same pass
    (default: on for image files, off for devices)."""
    outdir = Path(outdir)
    _check_output(source, outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    if hash_source is None:
        hash_source = not isinstance(source, DeviceSource)
    hashers = [hashlib.md5(), hashlib.sha1(), hashlib.sha256()] if hash_source else []
    specs = [FORMATS[f] for f in (formats or IMAGE_FORMATS) if f in FORMATS]
    overlap = max(len(s) + o for sp in specs for o, s in sp.headers)
    found: list[CarvedFile] = []
    if audit:
        audit.write("carve_started", source=source.description, size=source.size,
                    formats=[s.name for s in specs], block_size=block_size)
    pos, skip_until, total = 0, 0, source.size
    while pos < total:
        if cancel is not None and cancel.is_set():
            break
        buf = source.read(pos, CHUNK + overlap)
        if not buf:
            break
        limit = min(pos + CHUNK, total)
        for h in hashers:
            h.update(memoryview(buf)[:limit - pos])
        for start, spec in _candidates(buf, pos, specs, block_size, limit):
            if start < skip_until:
                continue
            res = spec.find_end(source, start, spec.max_size)
            if not res.length:
                continue
            cf = _write(source, outdir, len(found) + 1, start, res, spec)
            found.append(cf)
            if audit:
                audit.write("carved", offset=start, length=res.length, format=spec.name,
                            file=cf.path.name, sha256=cf.sha256, complete=cf.complete)
            if cf.complete and (cf.decodes or spec.name == "isobmff"):
                skip_until = start + cf.length
            if cancel is not None and cancel.is_set():
                break
        pos = limit
        if progress:
            progress(pos, total, len(found))
    _write_csv(outdir, found)
    complete_scan = pos >= total and not (cancel is not None and cancel.is_set())
    if hashers:
        _write_source_hashes(outdir, source, hashers, complete_scan, audit)
    if audit:
        audit.write("carve_finished", files=len(found), cancelled=not complete_scan)
    return found


def _write_source_hashes(outdir: Path, source, hashers, complete: bool, audit) -> None:
    names = ("MD5", "SHA-1", "SHA-256")
    with open(outdir / "source_hashes.txt", "w", encoding="utf-8") as f:
        f.write(f"Source: {source.description}\nSize: {source.size} bytes\n")
        if complete:
            for n, h in zip(names, hashers):
                f.write(f"{n}: {h.hexdigest()}\n")
        else:
            f.write("Scan was stopped before the end; the source hash is incomplete and not recorded.\n")
    if audit and complete:
        audit.write("source_hashed", **{n.lower().replace("-", ""): h.hexdigest() for n, h in zip(names, hashers)})


def _write(source, outdir: Path, index: int, start: int, res, spec: FormatSpec) -> CarvedFile:
    ext = res.ext or spec.ext
    name = f"{start:012d}_{index}" + (".partial" if not res.complete else "") + f".{ext}"
    path = outdir / name
    h = hashlib.sha256()
    with open(path, "wb") as f:
        done = 0
        while done < res.length:
            b = source.read(start + done, min(COPY, res.length - done))
            if not b:
                break
            f.write(b)
            h.update(b)
            done += len(b)
    return CarvedFile(index, start, res.length, spec.name, path, h.hexdigest(), res.complete,
                      _decodes(path, spec.name))


def _write_csv(outdir: Path, found: list[CarvedFile]) -> None:
    with open(outdir / "recovery.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["index", "offset", "length", "format", "file", "sha256", "complete", "decodes"])
        for c in found:
            w.writerow([c.index, c.offset, c.length, c.format, c.path.name, c.sha256, c.complete, c.decodes])
