import io
import tracemalloc
import pytest
from tracelens.core.evidence import hash_stream, hash_file, sniff_type, intake


def test_hash_known_vector():
    h = hash_stream(io.BytesIO(b"abc"))
    assert h.md5 == "900150983cd24fb0d6963f7d28e17f72"
    assert h.sha256 == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert h.sha1 == "a9993e364706816aba3e25717850c26c9cd0d89d"


def test_hash_streams_large_file(tmp_path):
    p = tmp_path / "big.bin"
    with open(p, "wb") as f:
        f.truncate(300 * 1024 * 1024)
    tracemalloc.start()
    hash_file(p)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert peak < 64 * 1024 * 1024


@pytest.mark.parametrize("head,expected", [
    (b"\xff\xd8\xff\xe1", "jpeg"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"GIF89a", "gif"),
    (b"BM\x00\x00", "bmp"),
    (b"II*\x00\x08\x00\x00\x00", "tiff"),
    (b"MM\x00*\x00\x00\x00\x08", "tiff"),
    (b"II*\x00\x10\x00\x00\x00CR\x02\x00", "cr2"),
    (b"IIRO\x08\x00\x00\x00", "orf"),
    (b"IIU\x00\x08\x00\x00\x00", "rw2"),
    (b"FUJIFILMCCD-RAW 0201", "raf"),
    (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "webp"),
    (b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00", "heic"),
    (b"\x00\x00\x00\x18ftypmif1\x00\x00\x00\x00", "heic"),
    (b"\x00\x00\x00\x18ftypavif\x00\x00\x00\x00", "avif"),
    (b"\x00\x00\x00\x18ftypcrx \x00\x00\x00\x00", "cr3"),
    (b"\x00\x00\x00\x14ftypqt  \x00\x00\x00\x00", "mov"),
    (b"\x00\x00\x00\x18ftypisom\x00\x00\x00\x00", "mp4"),
    (b"PK\x03\x04", "zip"),
    (b"hello world", "unknown"),
    (b"", "unknown"),
])
def test_sniff_types(head, expected):
    assert sniff_type(head) == expected


def test_intake_extension_mismatch(tmp_path):
    p = tmp_path / "pic.jpg"
    p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 100)
    item = intake(p)
    assert item.detected_type == "png"
    assert item.extension == "jpg"
    assert item.size == 108
    assert len(item.hashes.sha256) == 64
