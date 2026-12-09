import pytest
from PIL import Image
from tracelens.core.models import Status
from tracelens.examine import examine


@pytest.fixture(scope="module")
def heic(tmp_path_factory, exiftool):
    import pillow_heif
    from tests.conftest import make_scene
    p = tmp_path_factory.mktemp("heic") / "IMG_0001.HEIC"
    pillow_heif.from_pillow(make_scene(800, 600)).save(str(p), quality=90)
    exiftool.write_for_tests(p, ["-Make=Apple", "-Model=iPhone 15 Pro"])
    return p


def test_heic_opens(heic):
    from tracelens.imaging_formats import register
    assert register() is True
    assert Image.open(heic).size == (800, 600)


def test_heic_examine_preview_and_thumbnail_check_run(heic, exiftool, tmp_path):
    r = examine(heic, exiftool, tmp_path)
    assert r.item.detected_type == "heic"
    assert not any("unreadable" in f.title.lower() for f in r.findings)
    for cid in ("quantization", "double_jpeg"):
        assert r.finding(cid)[0].title == "Not applicable to HEIC"


def test_heic_exif_read(heic, exiftool):
    assert exiftool.read(heic).get("IFD0:Make") == "Apple"
