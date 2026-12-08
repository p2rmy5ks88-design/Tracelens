# SPDX-License-Identifier: GPL-3.0-or-later
"""Minimal JPEG segment walker shared by checks and the carver."""
from __future__ import annotations

from dataclasses import dataclass, field

STANDALONE = {0x01, *range(0xD0, 0xD8)}


@dataclass
class JpegLayout:
    end: int | None                    # offset just after the primary image's EOI, None if truncated
    segments: list[tuple[int, int, int]] = field(default_factory=list)  # (marker, offset, length)
    error: str = ""


def walk_jpeg(data: bytes | memoryview, start: int = 0) -> JpegLayout:
    """Walk segments from SOI at `start` to the matching EOI of the primary image."""
    n = len(data)
    lay = JpegLayout(None)
    if data[start:start + 2] != b"\xff\xd8":
        lay.error = "no SOI"
        return lay
    i = start + 2
    while i < n:
        if data[i] != 0xFF:
            lay.error = f"expected marker at {i}"
            return lay
        while i < n and data[i] == 0xFF:  # fill bytes
            i += 1
        if i >= n:
            break
        m = data[i]
        i += 1
        if m == 0xD9:
            lay.segments.append((m, i - 2, 0))
            lay.end = i
            return lay
        if m in STANDALONE:
            continue
        if i + 2 > n:
            break
        seglen = (data[i] << 8) | data[i + 1]
        if seglen < 2:
            lay.error = "bad segment length"
            return lay
        lay.segments.append((m, i - 2, seglen))
        i += seglen
        if m == 0xDA:  # entropy-coded data follows until a real marker
            while i < n - 1:
                if data[i] == 0xFF:
                    nb = data[i + 1]
                    if nb == 0x00 or 0xD0 <= nb <= 0xD7 or nb == 0xFF:
                        i += 1 if nb == 0xFF else 2
                        continue
                    break
                i += 1
            else:
                i = n
    return lay
