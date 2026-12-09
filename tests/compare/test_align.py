import time
from PIL import Image, ImageOps
from tracelens.compare.align import align, Alignment
from .helpers import scene, reencode


def test_identity():
    a = scene(10)
    r = align(a, a.copy())
    assert r and (r.rotation, r.flipped) == (0, False) and abs(r.scale - 1) < 0.02
    assert abs(r.x) <= 2 and abs(r.y) <= 2 and abs(r.w - a.width) <= 12 and r.confidence >= 0.95


def test_crop_and_scale():
    a = scene(11)
    b = a.crop((300, 200, 900, 600)).resize((300, 200))
    r = align(a, reencode(b, 80))
    assert r and abs(r.x - 300) <= 4 and abs(r.y - 200) <= 4
    assert abs(r.w - 600) / 600 < 0.02 and abs(r.h - 400) / 400 < 0.02


def test_rotation_90():
    a = scene(12)
    r = align(a, a.rotate(90, expand=True))
    assert r and r.rotation == 90


def test_mirrored():
    a = scene(13)
    r = align(a, ImageOps.mirror(a))
    assert r and r.flipped


def test_unrelated():
    assert align(scene(14), scene(15)) is None


def test_speed_12mp():
    a = scene(16, 4000, 3000)
    b = a.crop((500, 400, 3500, 2600))
    t = time.time()
    assert align(a, b) is not None
    assert time.time() - t < 10


def test_heavy_local_edit_still_aligns(corpus):
    """The corpus 'edited' image has a quarter of the picture painted over; it must still align as the same frame."""
    a = Image.open(corpus["camera_jpeg"]).convert("RGB")
    b = Image.open(corpus["edited_jpeg"]).convert("RGB")
    r = align(a, b)
    assert r and (r.rotation, r.flipped) == (0, False) and abs(r.x) <= 2 and abs(r.w - a.width) <= 12
