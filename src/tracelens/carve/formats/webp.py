# SPDX-License-Identifier: GPL-3.0-or-later
import struct

from . import Cursor, EndResult, FormatSpec, MB


def find_end(src, start, max_size):
    c = Cursor(src, start, max_size)
    h = c.get(start, 16)
    if len(h) < 16 or h[:4] != b"RIFF" or h[8:12] != b"WEBP" or h[12:15] != b"VP8":
        return EndResult(None, False)
    size = struct.unpack("<I", h[4:8])[0] + 8
    if size > max_size:
        return EndResult(None, False)
    return EndResult(min(size, c.end - start), start + size <= c.end)


SPEC = FormatSpec("webp", "webp", [(0, b"RIFF")], 256 * MB, find_end)
