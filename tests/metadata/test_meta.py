from tracelens.metadata.meta import Metadata


def test_any_group_lookup():
    m = Metadata({"SourceFile": "x", "IFD0:Make": "Canon", "XMP-tiff:Make": "Other", "ExifIFD:ISO": 100})
    assert m.get("*:Make") == "Canon"
    assert m.get("IFD0:Nope", "ExifIFD:ISO") == 100
    assert m.get("A:B", default=5) == 5
    assert m.has_group("ExifIFD") and not m.has_group("GPS")
    assert m.groups()["IFD0"]["Make"] == "Canon"
