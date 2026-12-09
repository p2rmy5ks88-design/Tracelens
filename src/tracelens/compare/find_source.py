# SPDX-License-Identifier: GPL-3.0-or-later
"""Find the probable source of a suspect image in a pool, by perceptual hash then alignment."""
from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image, ImageOps

from .align import Alignment, align
from .phash import hamming, image_hashes


@dataclass
class SourceMatch:
    path: Path
    distance: int
    alignment: Alignment | None
    score: float


def _key(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return f"{h.hexdigest()}:{p.stat().st_size}"


def _small(p: Path, side: int = 1024) -> Image.Image:
    from ..checks.imaging import open_working_image, pil_limit
    with open(p, "rb") as f:
        data = f.read()
    with pil_limit():
        im, _ = open_working_image(data)
        im = ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((side, side))
    return im


def find_source(suspect: Path, pool: list[Path], cache: dict | None = None, top: int = 20,
                progress: Callable[[int, int], None] | None = None,
                cancel: threading.Event | None = None) -> list[SourceMatch]:
    cache = {} if cache is None else cache
    sd, sp = image_hashes(Path(suspect))
    scored = []
    for i, p in enumerate(pool):
        if cancel is not None and cancel.is_set():
            break
        try:
            k = _key(p)
            if k not in cache:
                cache[k] = list(image_hashes(p))
            d, ph = cache[k]
        except Exception:
            continue
        scored.append((hamming(sd, d) + hamming(sp, ph), Path(p)))
        if progress:
            progress(i + 1, len(pool))
    scored.sort(key=lambda t: t[0])
    s_img = _small(Path(suspect))
    out = []
    for dist, p in scored[:top]:
        try:
            al = align(_small(p), s_img)
        except Exception:
            al = None
        score = (al.confidence if al else 0.0) + max(0.0, 1 - dist / 64) * 0.2
        out.append(SourceMatch(p, dist, al, round(score, 3)))
    out.sort(key=lambda m: -m.score)
    return out
