# SPDX-License-Identifier: GPL-3.0-or-later
"""ISO base media (HEIC/HEIF, AVIF, CR3, MP4, MOV): walk top-level boxes."""
import struct

from . import Cursor, EndResult, FormatSpec, MB

TOP = {b"ftyp", b"moov", b"mdat", b"meta", b"free", b"skip", b"wide", b"uuid", b"pdin", b"moof", b"mfra",
       b"styp", b"sidx", b"idat", b"iinf", b"iloc", b"pitm", b"iprp", b"iref", b"prft", b"emsg", b"mvex",
       b"ssix", b"PICT", b"pnot", b"junk"}
BRANDS = {b"heic": "heic", b"heix": "heic", b"heim": "heic", b"heis": "heic", b"mif1": "heic",
          b"msf1": "heic", b"avif": "avif", b"avis": "avif", b"crx ": "cr3", b"qt  ": "mov",
          b"3gp4": "3gp", b"3gp5": "3gp", b"3gp6": "3gp", b"3g2a": "3g2"}


def ext_for_brand(b: bytes) -> str:
    return BRANDS.get(b, "mp4")


def find_end(src, start, max_size):
    c = Cursor(src, start, max_size)
    h = c.get(start, 12)
    if len(h) < 12 or h[4:8] != b"ftyp":
        return EndResult(None, False)
    size = struct.unpack(">I", h[:4])[0]
    if size < 12 or size > 4096:
        return EndResult(None, False)
    ext = ext_for_brand(h[8:12])
    pos = start
    while True:
        b = c.get(pos, 16)
        if len(b) < 8:
            return EndResult(pos - start, pos > start, ext)
        size, t = struct.unpack(">I", b[:4])[0], b[4:8]
        if t not in TOP:
            return EndResult(pos - start, True, ext)
        if size == 1:
            if len(b) < 16:
                return EndResult(c.end - start, False, ext)
            size = struct.unpack(">Q", b[8:16])[0]
        elif size == 0:
            return EndResult(c.end - start, False, ext)
        if size < 8:
            return EndResult(pos - start, False, ext)
        pos += size
        if pos - start > max_size:
            return EndResult(None, False)
        if pos > c.end:
            return EndResult(c.end - start, False, ext)
        if pos == c.end:
            return EndResult(pos - start, True, ext)


SPEC = FormatSpec("isobmff", "mp4", [(4, b"ftyp")], 4096 * MB, find_end)
