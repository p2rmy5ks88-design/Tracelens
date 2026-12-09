from PIL import Image
from tracelens.compare.phash import dhash, phash, hamming, image_hashes
from .helpers import scene, reencode


def test_reencode_close():
    a = scene(1)
    b = reencode(a, 60)
    assert hamming(dhash(a), dhash(b)) <= 6 and hamming(phash(a), phash(b)) <= 6


def test_resized_close():
    a = scene(2)
    b = a.resize((a.width // 2, a.height // 2))
    assert hamming(dhash(a), dhash(b)) <= 6 and hamming(phash(a), phash(b)) <= 6


def test_unrelated_far():
    assert hamming(phash(scene(3)), phash(scene(4))) >= 20


def test_rotation_not_invariant():
    a = scene(5)
    assert hamming(phash(a), phash(a.rotate(90, expand=True))) > 6


def test_image_hashes_file(tmp_path):
    p = tmp_path / "a.jpg"
    scene(6).save(p, quality=90)
    d, ph = image_hashes(p)
    assert isinstance(d, int) and 0 <= d < 2 ** 64 and 0 <= ph < 2 ** 64
