"""Builders for extraction containers used in tests (structure follows GrayKey / Cellebrite layouts)."""
import io
import os
import tarfile
import zipfile
from pathlib import Path

FILES = {
    "private/var/mobile/Media/PhotoData/Photos.sqlite": b"SQLite format 3\x00" + b"\x00" * 100,
    "private/var/mobile/Media/DCIM/100APPLE/IMG_0001.HEIC": os.urandom(3000),
    "private/var/mobile/Media/DCIM/100APPLE/IMG_0002.JPG": b"\xff\xd8\xff\xe0" + os.urandom(2000),
    "private/var/mobile/Library/Photos/Libraries/Syndication.photoslibrary/database/Photos.sqlite": b"SQLite format 3\x00",
    "System/Library/CoreServices/SystemVersion.plist": b"<plist/>",
}


def make_zip(path: Path, files=FILES, prefix="filesystem1/") -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(prefix + k, v)
    return path


def make_tar(path: Path, files=FILES, prefix="", gz=False) -> Path:
    with tarfile.open(path, "w:gz" if gz else "w") as t:
        for k, v in files.items():
            ti = tarfile.TarInfo(prefix + k)
            ti.size = len(v)
            ti.mtime = 1700000000
            t.addfile(ti, io.BytesIO(v))
    return path


def make_folder(path: Path, files=FILES) -> Path:
    for k, v in files.items():
        p = path / k
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(v)
    return path


def make_ufdr(path: Path, files=FILES) -> Path:
    """UFDR = ZIP with report.xml: <file fs=... path="/device/path"> ... <item name="Local Path"><![CDATA[files\\X]]>"""
    xml = ['<?xml version="1.0" encoding="utf-8"?>', '<project xmlns="http://pa.cellebrite.com/report/2.0">',
           '<decodedData>', '<taggedFiles>']
    entries = {}
    for i, (k, v) in enumerate(files.items()):
        local = f"files\\Category{i % 3}\\{i:05d}_{Path(k).name}"
        entries[local.replace("\\", "/")] = v
        xml.append(f'<file fs="Dump" fsid="x" path="/{k}" size="{len(v)}" id="{i}" extractionId="0">'
                   f'<metadata section="File"><item name="Local Path"><![CDATA[{local}]]></item></metadata></file>')
    xml += ['</taggedFiles>', '</decodedData>', '</project>']
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("report.xml", "\n".join(xml))
        for k, v in entries.items():
            z.writestr(k, v)
    return path
