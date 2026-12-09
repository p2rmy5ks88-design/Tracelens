from tracelens.checks.base import Check, register, run_checks, all_checks, CHECK_ORDER, _REGISTRY
from tracelens.core.models import Status, Strength
from .helpers import ctx_for


class _Boom:
    id = "boom"; title = "Boom"; applies_to = None
    def run(self, ctx):
        raise ValueError("bad")


class _JpegOnly:
    id = "jponly"; title = "JPEG only"; applies_to = {"jpeg"}
    def run(self, ctx):
        return []


def test_exception_becomes_note(exiftool, corpus, tmp_path):
    _REGISTRY["boom"] = _Boom()
    try:
        fs = run_checks(ctx_for(corpus["camera_jpeg"], exiftool, tmp_path), ["boom"])
    finally:
        del _REGISTRY["boom"]
    assert len(fs) == 1
    assert fs[0].status == Status.NOTE and fs[0].strength == Strength.WEAK
    assert "Check could not complete: ValueError" in fs[0].title
    assert "Traceback" in fs[0].details


def test_not_applicable_for_png(exiftool, corpus, tmp_path):
    _REGISTRY["jponly"] = _JpegOnly()
    try:
        fs = run_checks(ctx_for(corpus["png_file"], exiftool, tmp_path), ["jponly"])
    finally:
        del _REGISTRY["jponly"]
    assert fs[0].status == Status.NO_DATA
    assert fs[0].title == "Not applicable to PNG"


def test_registry_order():
    ids = [c.id for c in all_checks()]
    assert ids == [i for i in CHECK_ORDER if i in ids]
