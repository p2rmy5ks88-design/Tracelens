# SPDX-License-Identifier: GPL-3.0-or-later
from . import Cursor, EndResult, FormatSpec, MB


def find_end(src, start, max_size):
    c = Cursor(src, start, max_size)
    if c.get(start, 6) not in (b"GIF87a", b"GIF89a"):
        return EndResult(None, False)
    lsd = c.get(start + 6, 7)
    if len(lsd) < 7:
        return EndResult(c.end - start, False)
    pos = start + 13
    if lsd[4] & 0x80:
        pos += 3 * (2 << (lsd[4] & 7))

    def skip_subblocks(p):
        while True:
            n = c.get(p, 1)
            if not n:
                return None
            p += 1
            if n[0] == 0:
                return p
            p += n[0]

    while True:
        b = c.get(pos, 1)
        if not b:
            return EndResult(c.end - start, False)
        if b[0] == 0x3B:
            return EndResult(pos + 1 - start, True)
        if b[0] == 0x21:
            pos = skip_subblocks(pos + 2)
        elif b[0] == 0x2C:
            d = c.get(pos + 1, 9)
            if len(d) < 9:
                return EndResult(c.end - start, False)
            pos += 10
            if d[8] & 0x80:
                pos += 3 * (2 << (d[8] & 7))
            pos = skip_subblocks(pos + 1)
        else:
            return EndResult(pos - start, False)
        if pos is None:
            return EndResult(c.end - start, False)


SPEC = FormatSpec("gif", "gif", [(0, b"GIF87a"), (0, b"GIF89a")], 64 * MB, find_end)
