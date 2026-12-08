import io
import struct
from PIL import Image


class MemorySource:
    description = "memory"

    def __init__(self, data: bytes):
        self.data = data
        self.size = len(data)

    def read(self, offset: int, length: int) -> bytes:
        return self.data[offset:offset + length]

    def close(self):
        pass


def img_bytes(fmt, size=(320, 240), **kw):
    im = Image.new("RGB", size)
    for x in range(size[0]):
        for y in range(0, size[1], 7):
            im.putpixel((x, y), ((x * 3) % 256, (y * 5) % 256, (x * y) % 256))
    b = io.BytesIO()
    im.save(b, fmt, **kw)
    return b.getvalue()


def box(t: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", 8 + len(payload)) + t + payload


def heic_bytes() -> bytes:
    ftyp = box(b"ftyp", b"heic" + b"\x00\x00\x00\x00" + b"mif1heic")
    meta = box(b"meta", b"\x00" * 4 + box(b"hdlr", b"\x00" * 24))
    mdat = box(b"mdat", bytes(range(256)) * 40)
    return ftyp + meta + mdat
