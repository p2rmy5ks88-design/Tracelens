# SPDX-License-Identifier: GPL-3.0-or-later
"""TIFF and TIFF-based RAW (CR2, NEF, ARW, DNG, ...): end = furthest byte referenced by any IFD."""
import struct

from . import Cursor, EndResult, FormatSpec, MB

TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4, 16: 8, 17: 8, 18: 8}
PAIRS = {273: 279, 324: 325, 513: 514}
IFD_POINTERS = {330, 34665, 34853, 40965}
VARIANTS = {b"IIRO": "orf", b"IIRS": "orf", b"IIU\x00": "rw2"}
MAKE_EXT = {"canon": "cr2", "nikon": "nef", "sony": "arw", "pentax": "pef", "samsung": "srw"}


def find_end(src, start, max_size):
    c = Cursor(src, start, max_size)
    h = c.get(start, 8)
    variant = VARIANTS.get(h[:4])
    if h[:4] == b"MM\x00*":
        e = ">"
    elif h[:4] == b"II*\x00" or variant:
        e = "<"
    else:
        return EndResult(None, False)
    first = struct.unpack(e + "I", h[4:8])[0]
    if first < 8 or first >= max_size:
        return EndResult(None, False)
    end = 8
    todo, seen = [first], set()
    make, dng = "", False
    while todo and len(seen) < 256:
        ifd = todo.pop()
        if ifd in seen or ifd >= max_size:
            continue
        seen.add(ifd)
        cnt_b = c.get(start + ifd, 2)
        if len(cnt_b) < 2:
            return EndResult(c.end - start, False)
        n = struct.unpack(e + "H", cnt_b)[0]
        if n == 0 or n > 4096:
            if ifd == first:
                return EndResult(None, False)
            continue
        raw = c.get(start + ifd + 2, n * 12 + 4)
        if len(raw) < n * 12 + 4:
            return EndResult(c.end - start, False)
        end = max(end, ifd + 2 + n * 12 + 4)
        tags = {}
        for i in range(n):
            tag, typ, cnt = struct.unpack(e + "HHI", raw[i * 12:i * 12 + 8])
            vb = raw[i * 12 + 8:i * 12 + 12]
            size = TYPE_SIZE.get(typ, 1) * cnt
            if size > 4:
                off = struct.unpack(e + "I", vb)[0]
                if off + size <= max_size:
                    end = max(end, off + size)
                vals_raw = c.get(start + off, min(size, 65536)) if (tag in PAIRS or tag in PAIRS.values()
                                                                   or tag in IFD_POINTERS or tag == 271) else b""
            else:
                vals_raw = vb[:size]
            if tag in PAIRS or tag in PAIRS.values() or tag in IFD_POINTERS:
                fmt = {3: "H", 4: "I", 13: "I"}.get(typ)
                if fmt:
                    k = min(cnt, len(vals_raw) // struct.calcsize(fmt))
                    tags[tag] = list(struct.unpack(e + fmt * k, vals_raw[:k * struct.calcsize(fmt)]))
            if tag == 271:
                make = vals_raw.split(b"\x00")[0].decode("latin-1", "replace").lower()
            if tag == 50706:
                dng = True
        for a, b in PAIRS.items():
            if a in tags and b in tags:
                for off, ln in zip(tags[a], tags[b]):
                    if off + ln <= max_size:
                        end = max(end, off + ln)
        for p in IFD_POINTERS:
            todo += [v for v in tags.get(p, []) if v]
        nxt = struct.unpack(e + "I", raw[n * 12:n * 12 + 4])[0]
        if nxt:
            todo.append(nxt)
    ext = variant or ("dng" if dng else next((v for k, v in MAKE_EXT.items() if make.startswith(k)), "tif"))
    if c.get(start + 8, 2) == b"CR":
        ext = "cr2"
    return EndResult(min(end, c.end - start), start + end <= c.end, ext)


SPEC = FormatSpec("tiff", "tif", [(0, b"II*\x00"), (0, b"MM\x00*"), (0, b"IIRO"), (0, b"IIRS"), (0, b"IIU\x00")],
                  256 * MB, find_end)
