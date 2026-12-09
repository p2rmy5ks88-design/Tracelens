# SPDX-License-Identifier: GPL-3.0-or-later
"""Link Photos.sqlite assets to media files.

Inside an extraction: by device path (media_root + ZDIRECTORY/ZFILENAME). Outside: only by exact
(original or current) file name AND exact size with exactly one candidate; otherwise the examiner chooses.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Literal

from .container import Container, Member
from .locate import LibraryRef
from .photos_db import Asset, PhotosLibrary

MEDIA_EXT = {".jpg", ".jpeg", ".heic", ".heif", ".png", ".gif", ".mov", ".mp4", ".m4v", ".dng", ".tif", ".tiff",
             ".webp", ".avif", ".aae"}
LinkStatus = Literal["present", "missing", "orphan"]


@dataclass
class Link:
    asset: Asset | None
    member: Member | None
    status: LinkStatus
    method: Literal["device_path", "name_size", "examiner"]
    related: list[Member] = field(default_factory=list)
    file: Path | None = None


@dataclass
class LinkReport:
    links: list[Link]
    orphans: list[Member]
    counts: dict[str, int]


def _media_members(c: Container, ref: LibraryRef) -> dict[str, Member]:
    root = ref.media_root
    return {m.path: m for m in c.members() if m.path.startswith(root)}


def link_library(c: Container, lib: PhotosLibrary, ref: LibraryRef) -> LinkReport:
    media = _media_members(c, ref)
    root = ref.media_root
    mut_root = root + "PhotoData/Mutations/"
    by_stem: dict[tuple[str, str], list[str]] = {}   # (folder, stem) -> members (Live Photo .MOV, IMG_E…)
    mutations: dict[str, list[str]] = {}             # "<directory>/<stem>" -> render/adjustment members
    for p in media:
        pp = PurePosixPath(p)
        by_stem.setdefault((str(pp.parent), pp.stem), []).append(p)
        if p.startswith(mut_root):
            parts = p[len(mut_root):].split("/")
            for k in range(2, min(len(parts), 6)):
                mutations.setdefault("/".join(parts[:k]), []).append(p)
    links: list[Link] = []
    used: set[str] = set()
    total, page = lib.count(), 2000
    for off in range(0, total, page):
        for a in lib.assets(offset=off, limit=page):
            rel = a.device_path
            m = media.get(root + rel) if rel else None
            related: list[Member] = []
            if m is not None:
                used.add(m.path)
                pp = PurePosixPath(m.path)
                folder, stem = str(pp.parent), pp.stem
                num = stem[4:] if stem.startswith("IMG_") else stem
                sibs = by_stem.get((folder, stem), []) + by_stem.get((folder, f"IMG_E{num}"), []) + \
                    by_stem.get((folder, f"IMG_O{num}"), [])
                related = [media[x] for x in sibs if x != m.path]
                related += [media[x] for x in mutations.get(f"{a.directory}/{stem}", [])]
                used.update(r.path for r in related)
            links.append(Link(a, m, "present" if m is not None else "missing", "device_path", related))
    orphans = [m for p, m in sorted(media.items())
               if p.startswith(root + "DCIM/") and p not in used and PurePosixPath(p).suffix.lower() in MEDIA_EXT]
    counts = {"present": sum(1 for l in links if l.status == "present"),
              "missing": sum(1 for l in links if l.status == "missing"), "orphan": len(orphans)}
    return LinkReport(links, orphans, counts)


def link_by_name_size(lib: PhotosLibrary, files: list[Path]) -> tuple[list[Link], list[tuple[Path, list[Asset]]]]:
    by_name: dict[str, list[Asset]] = {}
    for a in lib.assets():
        for n in {(a.original_filename or "").lower(), (a.filename or "").lower()} - {""}:
            by_name.setdefault(n, []).append(a)
    links, ambiguous = [], []
    for f in map(Path, files):
        size = f.stat().st_size
        cands = [a for a in by_name.get(f.name.lower(), []) if a.original_size == size]
        uniq = {a.pk: a for a in cands}
        if len(uniq) == 1:
            links.append(Link(next(iter(uniq.values())), None, "present", "name_size", file=f))
        elif len(uniq) > 1:
            ambiguous.append((f, list(uniq.values())))
    return links, ambiguous


def link_manually(asset: Asset, file: Path) -> Link:
    return Link(asset, None, "present", "examiner", file=Path(file))
