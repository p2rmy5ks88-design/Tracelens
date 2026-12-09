# SPDX-License-Identifier: GPL-3.0-or-later
import struct

from . import Cursor, EndResult, FormatSpec, MB


def find_end(src, start, max_size):
    c = Cursor(src, start, max_size)
    h = c.get(start, 30)
    if len(h) < 30 or h[:2] != b"BM":
        return EndResult(None, False)
    size, res, off, hdr = struct.unpack("<IIII", h[2:18])
    planes = struct.unpack("<H", h[26:28])[0]
    if size < 54 or size > max_size or res != 0 or not (14 + 12 <= off < size) or hdr not in (12, 40, 52, 56, 108, 124) \
            or planes != 1:
        return EndResult(None, False)
    return EndResult(min(size, c.end - start), start + size <= c.end)


SPEC = FormatSpec("bmp", "bmp", [(0, b"BM")], 256 * MB, find_end)
