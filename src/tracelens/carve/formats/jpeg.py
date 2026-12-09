# SPDX-License-Identifier: GPL-3.0-or-later
from . import Cursor, EndResult, FormatSpec, MB, WINDOW

SECOND = {0xE0, 0xE1, 0xE2, 0xE3, 0xE8, 0xEB, 0xED, 0xEE, 0xFE, 0xDB, 0xC0, 0xC4}


def validate(head: bytes) -> bool:
    return len(head) >= 4 and head[:3] == b"\xff\xd8\xff" and head[3] in SECOND


def find_end(src, start: int, max_size: int) -> EndResult:
    c = Cursor(src, start, max_size)
    if not validate(c.get(start, 4)):
        return EndResult(None, False)
    pos = start + 2
    while True:
        b = c.get(pos, 4)
        if len(b) < 2:
            return EndResult(c.end - start, False)
        if b[0] != 0xFF:
            return EndResult(pos - start if pos - start > 2 else None, False)
        m = b[1]
        if m == 0xFF:
            pos += 1
            continue
        if m == 0xD9:
            return EndResult(pos + 2 - start, True)
        if m == 0xD8:  # start of another image: this one is truncated
            return EndResult(pos - start, False)
        if m == 0x01 or 0xD0 <= m <= 0xD7:
            pos += 2
            continue
        if len(b) < 4:
            return EndResult(c.end - start, False)
        seglen = (b[2] << 8) | b[3]
        if seglen < 2:
            return EndResult(pos - start, False)
        pos += 2 + seglen
        if m == 0xDA:
            # scan entropy-coded data for the next real marker
            while True:
                chunk = c.get(pos, WINDOW)
                if len(chunk) < 2:
                    return EndResult(c.end - start, False)
                i = 0
                found = False
                while True:
                    i = chunk.find(b"\xff", i)
                    if i == -1 or i + 1 >= len(chunk):
                        break
                    nb = chunk[i + 1]
                    if nb == 0x00 or 0xD0 <= nb <= 0xD7 or nb == 0xFF:
                        i += 1
                        continue
                    found = True
                    break
                if found:
                    pos += i
                    break
                pos += max(1, len(chunk) - 1)


SPEC = FormatSpec("jpeg", "jpg", [(0, b"\xff\xd8\xff")], 64 * MB, find_end, validate)
