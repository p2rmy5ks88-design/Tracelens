from pathlib import Path
import pytest
from PIL import Image
from tracelens.core.models import Status, Strength
from tracelens.checks.double_jpeg import double_compression_score
from .helpers import run


def test_double_jpeg_score_higher_for_double(corpus):
    s1 = double_compression_score(Image.open(corpus["single_jpeg"]))
    s2 = double_compression_score(Image.open(corpus["double_jpeg"]))
    assert s2 > s1


def test_double_jpeg_flags_double(exiftool, corpus, tmp_path):
    fs = run("double_jpeg", corpus["double_jpeg"], exiftool, tmp_path)
    assert fs[0].status == Status.SUSPICIOUS and fs[0].strength == Strength.MODERATE


def test_double_jpeg_single_ok(exiftool, corpus, tmp_path):
    fs = run("double_jpeg", corpus["single_jpeg"], exiftool, tmp_path)
    assert fs[0].status == Status.CONSISTENT


def test_ela_writes_png_and_note(exiftool, corpus, tmp_path):
    (f,) = run("ela", corpus["edited_jpeg"], exiftool, tmp_path)
    assert f.status == Status.NOTE and f.strength == Strength.WEAK
    assert "not proof" in f.summary
    assert Path(f.evidence["figure"]).suffix == ".png" and Path(f.evidence["figure"]).exists()


def test_c2pa_none(exiftool, corpus, tmp_path):
    (f,) = run("c2pa", corpus["camera_jpeg"], exiftool, tmp_path)
    assert f.status == Status.NO_DATA and "No Content Credentials" in f.title


def test_c2pa_signed_and_tampered(exiftool, corpus, tmp_path):
    from .c2pa_helper import sign_copy
    signed = sign_copy(corpus["stripped_jpeg"], tmp_path / "signed.jpg")
    if signed is None:
        pytest.skip("could not create a C2PA-signed sample in this environment")
    (f,) = run("c2pa", signed, exiftool, tmp_path)
    assert f.status == Status.CONSISTENT, f.summary
    data = bytearray(signed.read_bytes())
    data[-5000] ^= 0xFF  # flip a byte in the image data
    bad = tmp_path / "tampered.jpg"
    bad.write_bytes(bytes(data))
    (g,) = run("c2pa", bad, exiftool, tmp_path)
    assert g.status == Status.MANIPULATION_INDICATED and g.strength == Strength.STRONG
