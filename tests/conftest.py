"""Session-wide forensic test corpus built with Pillow + ExifTool."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import shutil
from pathlib import Path

import pytest
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from tracelens.metadata.exiftool import ExifTool

CAMERA_TAGS = [
    "-IFD0:Make=Apple", "-IFD0:Model=iPhone 15 Pro", "-IFD0:Software=17.3.1",
    "-ExifIFD:DateTimeOriginal=2026:03:12 14:03:11", "-ExifIFD:CreateDate=2026:03:12 14:03:11",
    "-IFD0:ModifyDate=2026:03:12 14:03:11", "-ExifIFD:OffsetTimeOriginal=+01:00",
    "-ExifIFD:OffsetTime=+01:00", "-ExifIFD:ExposureTime=1/120", "-ExifIFD:FNumber=1.8",
    "-ExifIFD:ISO=50", "-ExifIFD:FocalLength=6.9", "-ExifIFD:LensModel=iPhone 15 Pro back camera 6.86mm f/1.78",
    "-GPS:GPSLatitude=59.3293", "-GPS:GPSLatitudeRef=N", "-GPS:GPSLongitude=18.0686",
    "-GPS:GPSLongitudeRef=E", "-GPS:GPSAltitude=28", "-GPS:GPSDateStamp=2026:03:12",
    "-GPS:GPSTimeStamp=13:03:11",
]


def make_scene(w=1200, h=900):
    im = Image.new("RGB", (w, h))
    px = ImageDraw.Draw(im)
    for y in range(h):
        px.line([(0, y), (w, y)], fill=(40 + y * 150 // h, 90, 200 - y * 150 // h))
    px.ellipse([200, 150, 600, 550], fill=(230, 200, 40))
    px.rectangle([700, 400, 1100, 800], fill=(30, 140, 60))
    for i in range(0, w, 37):
        px.line([(i, 0), (i + 200, h)], fill=(255, 255, 255), width=2)
    # photographic-like sensor texture (deterministic)
    rng = np.random.default_rng(1)
    n = Image.fromarray(((rng.normal(0, 1, (h, w)) * 40) + 128).clip(0, 255).astype("uint8"))
    n = np.asarray(n.filter(ImageFilter.GaussianBlur(1.2))).astype(float)[..., None] - 128
    return Image.fromarray((np.asarray(im).astype(float) + n * 0.8).clip(0, 255).astype("uint8"))


def _thumb(im, path):
    t = im.copy()
    t.thumbnail((160, 120))
    t.save(path, "JPEG", quality=80)
    return path


@pytest.fixture(scope="session")
def exiftool():
    with ExifTool() as et:
        yield et


@pytest.fixture(scope="session")
def corpus(tmp_path_factory, exiftool):
    d = tmp_path_factory.mktemp("corpus")
    scene = make_scene()
    c = {}
    # camera-like original
    cam = d / "camera.jpg"
    scene.save(cam, "JPEG", quality=92)
    th = _thumb(scene, d / "thumb_orig.jpg")
    exiftool.write_for_tests(cam, CAMERA_TAGS + [f"-ThumbnailImage<={th}"])
    c["camera_jpeg"] = cam
    # edited: pixels changed, old thumbnail kept, photoshop, modified later, q85
    ed = d / "edited.jpg"
    e = scene.copy()
    ImageDraw.Draw(e).rectangle([150, 100, 650, 600], fill=(200, 30, 30))
    e.save(ed, "JPEG", quality=85)
    exiftool.write_for_tests(ed, ["-TagsFromFile", str(cam), "-all:all",
                                  "-IFD0:Software=Adobe Photoshop 26.1 (Windows)",
                                  "-IFD0:ModifyDate=2026:03:14 09:00:00",
                                  f"-ThumbnailImage<={th}"])
    c["edited_jpeg"] = ed
    # stripped
    st = d / "stripped.jpg"
    scene.save(st, "JPEG", quality=90)
    c["stripped_jpeg"] = st
    # appended zip
    ap = d / "appended.jpg"
    ap.write_bytes(cam.read_bytes() + b"PK\x03\x04" + b"\x14\x00" * 200)
    c["appended_jpeg"] = ap
    # png
    pn = d / "image.png"
    scene.save(pn, "PNG")
    c["png_file"] = pn
    # truncated
    tr = d / "truncated.jpg"
    data = cam.read_bytes()
    tr.write_bytes(data[: int(len(data) * 0.6)])
    c["truncated_jpeg"] = tr
    em = d / "empty.jpg"
    em.write_bytes(b"")
    c["empty_file"] = em
    un = d / "Ölandsresa å.jpg"
    shutil.copy(cam, un)
    c["unicode_jpeg"] = un
    # GPS time shifted 37 minutes
    gs = d / "gpsshift.jpg"
    shutil.copy(cam, gs)
    exiftool.write_for_tests(gs, ["-GPS:GPSTimeStamp=13:40:11"])
    c["gpsshift_jpeg"] = gs
    # double-compressed: saved q60, decoded and re-saved q90 (no EXIF)
    dbl = d / "double.jpg"
    first = d / "first_q60.jpg"
    scene.save(first, "JPEG", quality=60)
    Image.open(first).save(dbl, "JPEG", quality=90)
    c["double_jpeg"] = dbl
    single = d / "single.jpg"
    scene.save(single, "JPEG", quality=90)
    c["single_jpeg"] = single
    return c
