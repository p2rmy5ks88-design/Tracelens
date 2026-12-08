# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-format header signatures and structure-aware end finders (modelled on PhotoRec's approach)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

WINDOW = 1024 * 1024
MB = 1024 * 1024


@dataclass
class EndResult:
    length: int | None
    complete: bool
    ext: str | None = None


@dataclass
class FormatSpec:
    name: str
    ext: str
    headers: list[tuple[int, bytes]]
    max_size: int
    find_end: Callable[..., EndResult]
    validate: Callable[[bytes], bool] | None = None
    video: bool = False


class Cursor:
    """Random access to a Source through a single bounded window (<= WINDOW bytes)."""

    def __init__(self, src, start: int, limit: int):
        self.src = src
        self.start = start
        self.end = min(src.size, start + limit)
        self._wstart = -1
        self._w = b""

    def get(self, off: int, n: int) -> bytes:
        if off < 0 or off >= self.end:
            return b""
        n = min(n, self.end - off)
        if not (self._wstart <= off and off + n <= self._wstart + len(self._w)):
            self._wstart = off
            self._w = self.src.read(off, max(n, WINDOW) if off + max(n, WINDOW) <= self.end else self.end - off)
        return self._w[off - self._wstart: off - self._wstart + n]


def _load() -> dict[str, FormatSpec]:
    from . import bmp, gif, isobmff, jpeg, png, raf, tiff, webp
    specs = [jpeg.SPEC, png.SPEC, gif.SPEC, bmp.SPEC, tiff.SPEC, raf.SPEC, webp.SPEC, isobmff.SPEC]
    return {s.name: s for s in specs}


FORMATS: dict[str, FormatSpec] = _load()
