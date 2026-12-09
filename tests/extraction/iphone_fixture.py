"""A small ZIP extraction with a main and a Syndication library whose assets point to real JPEGs."""
import plistlib
from pathlib import Path
from .fixtures import make_zip
from .photos_fixture import make_photos_db, T_CAPTURE

MEDIA = "private/var/mobile/Media/"
SYND = "private/var/mobile/Library/Photos/Libraries/Syndication.photoslibrary/"


def build_extraction(tmp_path: Path, jpeg: bytes, *, created=T_CAPTURE, lat=59.3293, lon=18.0686,
                     adjusted=False, n_main=3) -> Path:
    work = tmp_path / "build"
    work.mkdir(exist_ok=True)
    main_db = work / "main.sqlite"
    assets = [{"pk": 1, "file": "IMG_0001.JPG", "orig_name": "IMG_0001.JPG", "orig_size": len(jpeg),
               "created": created, "lat": lat, "lon": lon, "tzoff": 3600,
               "adjusted_at": created + 60 if adjusted else None,
               "editor": "com.apple.mobileslideshow" if adjusted else None}]
    assets += [{"pk": i, "file": f"IMG_{i:04d}.HEIC"} for i in range(2, n_main + 1)]
    make_photos_db(main_db, assets)
    synd_db = work / "synd.sqlite"
    make_photos_db(synd_db, [{"pk": 1, "file": "IMG_0100.JPG", "dir": "originals/A", "imported_by": 12, "synd": 0}])
    files = {
        "System/Library/CoreServices/SystemVersion.plist": plistlib.dumps({"ProductVersion": "17.5.1"},
                                                                         fmt=plistlib.FMT_BINARY),
        MEDIA + "PhotoData/Photos.sqlite": main_db.read_bytes(),
        MEDIA + "DCIM/100APPLE/IMG_0001.JPG": jpeg,
        MEDIA + "DCIM/100APPLE/IMG_0777.JPG": jpeg,        # orphan
        SYND + "database/Photos.sqlite": synd_db.read_bytes(),
        SYND + "originals/A/IMG_0100.JPG": jpeg,
    }
    return make_zip(tmp_path / "extraction.zip", files)
