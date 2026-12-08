from tracelens.metadata.meta import Metadata


def test_version(exiftool):
    assert exiftool.version == "13.64"


def test_read_camera(exiftool, corpus):
    meta = Metadata(exiftool.read(corpus["camera_jpeg"]))
    assert meta.get("IFD0:Make") == "Apple"
    assert meta.get("*:Model") == "iPhone 15 Pro"


def test_unicode_path(exiftool, corpus):
    meta = Metadata(exiftool.read(corpus["unicode_jpeg"]))
    assert meta.get("IFD0:Make") == "Apple"


def test_read_binary_thumbnail(exiftool, corpus):
    b = exiftool.read_binary(corpus["camera_jpeg"], "ThumbnailImage")
    assert b and b.startswith(b"\xff\xd8")
    assert exiftool.read_binary(corpus["stripped_jpeg"], "ThumbnailImage") is None


def test_empty_file_returns_dict(exiftool, corpus):
    d = exiftool.read(corpus["empty_file"])
    assert isinstance(d, dict)
