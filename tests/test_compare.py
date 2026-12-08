from tracelens.compare import compare_metadata
from tracelens.metadata.meta import Metadata


def test_compare_detects_software_diff(exiftool, corpus):
    a = Metadata(exiftool.read(corpus["camera_jpeg"]))
    b = Metadata(exiftool.read(corpus["edited_jpeg"]))
    diffs = {k: (x, y) for k, x, y in compare_metadata(a, b)}
    assert diffs["IFD0:Software"] == ("17.3.1", "Adobe Photoshop 26.1 (Windows)")
    assert "System:FileName" not in diffs and "IFD0:Make" not in diffs
