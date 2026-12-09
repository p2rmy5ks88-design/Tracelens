# SPDX-License-Identifier: GPL-3.0-or-later
"""Image comparison: metadata diff, perceptual hashes, alignment, difference maps, relation, find-source."""

from __future__ import annotations

from typing import Any

from ..metadata.meta import Metadata

IGNORE_GROUPS = {"System", "ExifTool", "File"}


def compare_metadata(a: Metadata, b: Metadata) -> list[tuple[str, Any, Any]]:
    keys = {k for k in list(a.raw) + list(b.raw) if ":" in k and k.split(":", 1)[0] not in IGNORE_GROUPS}
    out = []
    for k in sorted(keys):
        x, y = a.raw.get(k), b.raw.get(k)
        if x != y:
            out.append((k, x, y))
    return out


def metadata_rows(exiftool, a, b) -> list[list[str]]:
    """Display rows [tag, A value, B value] for tags that differ."""
    from pathlib import Path
    diffs = compare_metadata(Metadata(exiftool.read(Path(a))), Metadata(exiftool.read(Path(b))))
    return [[k, "—" if x is None else str(x)[:300], "—" if y is None else str(y)[:300]] for k, x, y in diffs]
