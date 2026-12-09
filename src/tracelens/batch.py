# SPDX-License-Identifier: GPL-3.0-or-later
"""Examine many files: expand folders, run examinations one by one, save each result as it finishes."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

from .core.models import ExamResult
from .examine import examine

IMAGE_EXT = {".jpg", ".jpeg", ".jpe", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".heic", ".heif", ".hif",
             ".avif", ".mpo", ".dng", ".cr2", ".cr3", ".nef", ".arw", ".orf", ".rw2", ".raf", ".mp4", ".mov"}


@dataclass
class BatchRow:
    path: Path
    result: ExamResult | None
    error: str | None


def expand_inputs(paths: list[Path]) -> list[Path]:
    """Files are kept as given; folders are walked recursively for image/video files."""
    out, seen = [], set()
    for p in map(Path, paths):
        items = sorted(x for x in p.rglob("*") if x.is_file() and x.suffix.lower() in IMAGE_EXT) \
            if p.is_dir() else [p]
        for x in items:
            key = x.resolve()
            if key not in seen:
                seen.add(key)
                out.append(x)
    return out


def run_batch(paths: list[Path], exiftool, workdir: Path, audit=None, case=None,
              progress: Callable[[int, int], None] | None = None,
              cancel: threading.Event | None = None) -> Iterator[BatchRow]:
    files = expand_inputs(paths)
    audit = audit or (case.audit if case else None)
    for i, p in enumerate(files):
        if cancel is not None and cancel.is_set():
            return
        try:
            r = examine(p, exiftool, workdir, audit=audit)
        except Exception as e:  # one unreadable file must not stop the batch
            row = BatchRow(p, None, f"{type(e).__name__}: {e}")
        else:
            if case:
                case.add_result(r)
            row = BatchRow(p, r, None)
        if progress:
            progress(i + 1, len(files))
        yield row
