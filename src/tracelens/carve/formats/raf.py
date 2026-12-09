# SPDX-License-Identifier: GPL-3.0-or-later
"""Fujifilm RAF: big-endian header with offsets/lengths of the JPEG preview, CFA header and CFA data."""
import struct

from . import Cursor, EndResult, FormatSpec, MB

MAGIC = b"FUJIFILMCCD-RAW"


def find_end(src, start, max_size):
    c = Cursor(src, start, max_size)
    h = c.get(start, 108)
    if len(h) < 108 or not h.startswith(MAGIC):
        return EndResult(None, False)
    end = 108
    for off_pos in (84, 92, 100):
        off, ln = struct.unpack_from(">II", h, off_pos)
        if off and ln:
            if off < 84 or off + ln > max_size:
                return EndResult(None, False)
            end = max(end, off + ln)
    return EndResult(min(end, c.end - start), start + end <= c.end, "raf")


SPEC = FormatSpec("raf", "raf", [(0, MAGIC)], 256 * MB, find_end)
