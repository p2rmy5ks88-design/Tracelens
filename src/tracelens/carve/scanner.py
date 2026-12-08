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
from .sources import DeviceSource, Source

CHUNK = 8 * 1024 * 1024
COPY = 1024 * 1024
IMAGE_FORMATS = ["jpeg", "png", "gif", "bmp", "tiff", "webp", "isobmff"]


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
    if isinstance(source, DeviceSource) and os.name != "nt":
        try:
            if os.stat(outdir).st_dev == os.stat(source.device).st_rdev:
                raise ValueError("Output folder must be on a different drive than the source")
        except FileNotFoundError:
            pass


def _decodes(path: Path, fmt: str) -> bool:
    if fmt == "isobmff":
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
          cancel: threading.Event | None = None, audit: AuditLog | None = None) -> list[CarvedFile]:
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    _check_output(source, outdir)
    specs = [FORMATS[f] for f in (formats or IMAGE_FORMATS) if f in FORMATS]
    overlap = max(len(s) + o for sp in specs for o, s in sp.headers)
    found: list[CarvedFile] = []
    if audit:
        audit.write("carve_started", source=source.description, size=source.size,
                    formats=[s.name for s in specs], block_size=block_size)
    pos = 0
    total = source.size
    while pos < total:
        if cancel is not None and cancel.is_set():
            break
        buf = source.read(pos, CHUNK + overlap)
        if not buf:
            break
        limit = min(pos + CHUNK, total)
        next_pos = limit
        for start, spec in _candidates(buf, pos, specs, block_size, limit):
            if found and start < found[-1].offset + found[-1].length:
                continue
            res = spec.find_end(source, start, spec.max_size)
            if not res.length:
                continue
            cf = _write(source, outdir, len(found) + 1, start, res, spec)
            found.append(cf)
            if audit:
                audit.write("carved", offset=start, length=res.length, format=spec.name,
                            file=cf.path.name, sha256=cf.sha256, complete=cf.complete)
            if cancel is not None and cancel.is_set():
                break
        if found and found[-1].offset + found[-1].length > next_pos:
            end = found[-1].offset + found[-1].length
            next_pos = -(-end // block_size) * block_size
        pos = next_pos
        if progress:
            progress(min(pos, total), total, len(found))
    _write_csv(outdir, found)
    if audit:
        audit.write("carve_finished", files=len(found), cancelled=bool(cancel and cancel.is_set()))
    return found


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
