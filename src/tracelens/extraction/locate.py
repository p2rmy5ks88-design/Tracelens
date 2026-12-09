# SPDX-License-Identifier: GPL-3.0-or-later
"""Find iPhone photo libraries and the iOS version inside an extraction."""
from __future__ import annotations

import plistlib
import re
from dataclasses import dataclass
from typing import Literal

from .container import Container, Member

MAIN_SUFFIX = "mobile/Media/PhotoData/Photos.sqlite"
LIB_RX = re.compile(r"(^|/)mobile/Library/Photos/Libraries/([^/]+)\.photoslibrary/database/Photos\.sqlite$")


@dataclass
class LibraryRef:
    kind: Literal["main", "syndication", "other"]
    name: str
    db: Member
    wal: Member | None
    shm: Member | None
    media_root: str      # prefix under which the asset ZDIRECTORY/ZFILENAME paths resolve


def _sidecar(c: Container, db: Member, ext: str) -> Member | None:
    found = c.find_suffix(db.path + ext)
    return next((m for m in found if m.path == db.path + ext), None)


def find_libraries(c: Container) -> list[LibraryRef]:
    out = []
    for db in c.find_suffix(MAIN_SUFFIX):
        prefix = db.path[: -len("PhotoData/Photos.sqlite")]
        out.append(LibraryRef("main", "Photo library", db, _sidecar(c, db, "-wal"), _sidecar(c, db, "-shm"), prefix))
    for db in c.find_suffix("database/Photos.sqlite"):
        m = LIB_RX.search(db.path)
        if not m:
            continue
        name = m.group(2)
        root = db.path[: -len("database/Photos.sqlite")]
        kind = "syndication" if name.lower().startswith("syndication") else "other"
        out.append(LibraryRef(kind, name, db, _sidecar(c, db, "-wal"), _sidecar(c, db, "-shm"), root))
    return out


def ios_version(c: Container) -> str | None:
    for m in c.find_suffix("System/Library/CoreServices/SystemVersion.plist"):
        try:
            with c.open(m) as f:
                v = plistlib.loads(f.read()).get("ProductVersion")
            if v:
                return str(v)
        except Exception:
            continue
    return None
