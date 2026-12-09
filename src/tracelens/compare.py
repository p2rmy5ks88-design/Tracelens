# SPDX-License-Identifier: GPL-3.0-or-later
"""Side-by-side metadata comparison of two files."""
from __future__ import annotations

from typing import Any

from .metadata.meta import Metadata

IGNORE_GROUPS = {"System", "ExifTool", "File"}


def compare_metadata(a: Metadata, b: Metadata) -> list[tuple[str, Any, Any]]:
    keys = {k for k in list(a.raw) + list(b.raw) if ":" in k and k.split(":", 1)[0] not in IGNORE_GROUPS}
    out = []
    for k in sorted(keys):
        x, y = a.raw.get(k), b.raw.get(k)
        if x != y:
            out.append((k, x, y))
    return out
