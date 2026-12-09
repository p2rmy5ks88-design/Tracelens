# SPDX-License-Identifier: GPL-3.0-or-later
"""Convenient access to ExifTool's grouped metadata dictionary."""
from __future__ import annotations

from typing import Any


class Metadata:
    def __init__(self, raw: dict[str, Any], text: dict[str, Any] | None = None):
        self.raw = raw
        self.text = text or {}
        self._by_tag: dict[str, list[str]] = {}
        for k in raw:
            if ":" in k:
                self._by_tag.setdefault(k.split(":", 1)[1], []).append(k)

    def _lookup(self, key: str) -> Any:
        if key.startswith("*:"):
            for k in self._by_tag.get(key[2:], []):
                return self.raw[k]
            return None
        return self.raw.get(key)

    def get(self, *keys: str, default: Any = None) -> Any:
        for key in keys:
            v = self._lookup(key)
            if v not in (None, ""):
                return v
        return default

    def find(self, tag: str) -> dict[str, Any]:
        """Every value of `tag` across groups: {"Group:Tag": value}."""
        return {k: self.raw[k] for k in self._by_tag.get(tag, [])}

    def groups(self) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for k, v in self.raw.items():
            if ":" in k:
                g, t = k.split(":", 1)
                out.setdefault(g, {})[t] = v
        return out

    def has_group(self, name: str) -> bool:
        p = name + ":"
        return any(k.startswith(p) for k in self.raw)

    def group_names(self) -> list[str]:
        return sorted({k.split(":", 1)[0] for k in self.raw if ":" in k})
