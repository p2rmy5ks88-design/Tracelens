import os
import pytest
from tracelens.carve.formats import FORMATS
from .helpers import MemorySource, img_bytes, heic_bytes


def _cases(corpus):
    return {
        "jpeg": corpus["camera_jpeg"].read_bytes(),  # includes an EXIF thumbnail
        "png": img_bytes("PNG"),
        "gif": img_bytes("GIF"),
        "bmp": img_bytes("BMP"),
        "tiff": img_bytes("TIFF"),
        "webp": img_bytes("WEBP"),
        "isobmff": heic_bytes(),
    }


@pytest.mark.parametrize("fmt", ["jpeg", "png", "gif", "bmp", "tiff", "webp", "isobmff"])
def test_find_end_exact(fmt, corpus):
    blob = _cases(corpus)[fmt]
    noise = os.urandom(4096)
    data = noise + blob + noise
    r = FORMATS[fmt].find_end(MemorySource(data), len(noise), FORMATS[fmt].max_size)
    assert r.length == len(blob) and r.complete


@pytest.mark.parametrize("fmt", ["jpeg", "png", "gif", "isobmff"])
def test_truncated_incomplete(fmt, corpus):
    blob = _cases(corpus)[fmt]
    data = blob[: len(blob) // 2]
    r = FORMATS[fmt].find_end(MemorySource(data), 0, FORMATS[fmt].max_size)
    assert not r.complete


def test_garbage_after_header_rejected():
    data = b"\x89PNG\r\n\x1a\n" + b"\xff" * 64
    r = FORMATS["png"].find_end(MemorySource(data), 0, FORMATS["png"].max_size)
    assert r.length is None


def test_tiff_ext_and_headers():
    assert any(h == b"II*\x00" for _, h in FORMATS["tiff"].headers)
    assert FORMATS["jpeg"].ext == "jpg"


def test_isobmff_ext_by_brand():
    from tracelens.carve.formats.isobmff import ext_for_brand
    assert ext_for_brand(b"heic") == "heic" and ext_for_brand(b"qt  ") == "mov" and ext_for_brand(b"isom") == "mp4"
