import shutil
import numpy as np
import pytest
from PIL import Image, ImageDraw
from tracelens.compare.relate import compare_images
from tracelens.compare.diffmap import diff_regions
from .helpers import scene, reencode


@pytest.fixture
def a_path(tmp_path):
    p = tmp_path / "a.jpg"
    scene(21).save(p, quality=95)
    return p


def test_identical_bytes(a_path, exiftool, tmp_path):
    b = tmp_path / "b.jpg"
    shutil.copy(a_path, b)
    assert compare_images(a_path, b, exiftool, tmp_path).tier == "identical_bytes"


def test_identical_pixels_different_metadata(a_path, exiftool, tmp_path):
    b = tmp_path / "b.jpg"
    shutil.copy(a_path, b)
    exiftool.write_for_tests(b, ["-Artist=Someone"])
    assert compare_images(a_path, b, exiftool, tmp_path).tier == "identical_pixels"


def test_reencode_same_picture(a_path, exiftool, tmp_path):
    b = tmp_path / "b.jpg"
    Image.open(a_path).save(b, quality=60)
    c = compare_images(a_path, b, exiftool, tmp_path)
    assert c.tier == "same_picture" and c.changed_share < 0.005


def test_crop_scale_derived_with_alignment(a_path, exiftool, tmp_path):
    b = tmp_path / "b.jpg"
    Image.open(a_path).crop((300, 200, 900, 600)).resize((300, 200)).save(b, quality=85)
    c = compare_images(a_path, b, exiftool, tmp_path)
    assert c.tier == "derived" and c.alignment and abs(c.alignment.x - 300) <= 4


def test_local_edit_region_found(a_path, exiftool, tmp_path):
    b = tmp_path / "b.jpg"
    im = Image.open(a_path).convert("RGB")
    ImageDraw.Draw(im).rectangle([500, 300, 500 + 220, 300 + 196], fill=(250, 20, 200))  # ~4 % of 1200x900
    im.save(b, quality=95)
    c = compare_images(a_path, b, exiftool, tmp_path)
    assert c.tier in ("same_picture", "derived")
    big = [r for r in c.regions if r.share > 0.01]
    assert len(big) == 1 and 0.03 <= big[0].share <= 0.06
    assert any("changed" in f.summary for f in c.findings)
    assert c.heatmap and c.heatmap.exists()


def test_unrelated_different(a_path, exiftool, tmp_path):
    b = tmp_path / "b.jpg"
    scene(22).save(b, quality=90)
    assert compare_images(a_path, b, exiftool, tmp_path).tier == "different"


def test_summary_names_b_as_copy_when_b_smaller(a_path, exiftool, tmp_path):
    b = tmp_path / "b.jpg"
    Image.open(a_path).resize((600, 450)).save(b, quality=70)
    c = compare_images(a_path, b, exiftool, tmp_path)
    assert any("B appears to be" in f.summary for f in c.findings)


def test_diff_regions_ignores_reencode():
    a = scene(23)
    _, regions = diff_regions(a, reencode(a, 60))
    assert all(r.share <= 0.005 for r in regions)
