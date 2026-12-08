# SPDX-License-Identifier: GPL-3.0-or-later
import struct

from . import Cursor, EndResult, FormatSpec, MB

SIG = b"\x89PNG\r\n\x1a\n"


def _valid_type(t: bytes) -> bool:
    return len(t) == 4 and all(65 <= x <= 90 or 97 <= x <= 122 for x in t)


def find_end(src, start, max_size):
    c = Cursor(src, start, max_size)
    if c.get(start, 8) != SIG:
        return EndResult(None, False)
    pos = start + 8
    first = True
    while True:
        h = c.get(pos, 8)
        if len(h) < 8:
            return EndResult(None if first else c.end - start, False)
        ln, t = struct.unpack(">I", h[:4])[0], h[4:]
        if not _valid_type(t) or ln > max_size or (first and t != b"IHDR"):
            return EndResult(None if first else pos - start, False)
        first = False
        pos += 12 + ln
        if pos > c.end:
            return EndResult(c.end - start, False)
        if t == b"IEND":
            return EndResult(pos - start, True)


SPEC = FormatSpec("png", "png", [(0, SIG)], 256 * MB, find_end)
