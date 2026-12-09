# SPDX-License-Identifier: GPL-3.0-or-later
"""Check framework: context passed to checks, registry and safe runner."""
from __future__ import annotations

import io
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from ..core.models import EvidenceItem, Finding, Status, Strength
from ..metadata.exiftool import ExifTool
from ..metadata.meta import Metadata

CHECK_ORDER = ["integrity", "structure", "device", "timestamps", "photos_db", "software", "quantization",
               "thumbnail", "double_jpeg", "ela", "c2pa", "gps", "stripping"]
MAX_IN_MEMORY = 512 * 1024 * 1024


class TooLarge(Exception):
    pass


@dataclass
class CheckContext:
    item: EvidenceItem
    meta: Metadata
    exiftool: ExifTool
    workdir: Path
    _data: bytes | None = field(default=None, repr=False)
    _image: object = field(default=None, repr=False)
    _image_loaded: bool = field(default=False, repr=False)
    image_scale: int = 1
    asset: object = None           # linked Photos.sqlite asset, if any
    link_method: str | None = None

    def data(self) -> bytes:
        if self._data is None:
            if self.item.size > MAX_IN_MEMORY:
                raise TooLarge(f"{self.item.size} bytes")
            with open(self.item.path, "rb") as f:
                self._data = f.read()
        return self._data

    def image(self):
        """Decoded image (PIL) with EXIF orientation applied, or None."""
        if not self._image_loaded:
            self._image_loaded = True
            try:
                from PIL import ImageOps
                from .imaging import open_working_image, pil_limit
                im, self.image_scale = open_working_image(self.data())
                with pil_limit():
                    self._image = ImageOps.exif_transpose(im)
            except Exception:
                self._image = None
        return self._image

    @property
    def is_jpeg(self) -> bool:
        return self.item.detected_type == "jpeg"

    @property
    def derived_dir(self) -> Path:
        d = self.workdir / "derived"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def derived_path(self, suffix: str) -> Path:
        return self.derived_dir / f"{self.item.hashes.sha256[:12]}_{suffix}"


class Check(Protocol):
    id: str
    title: str
    applies_to: set[str] | None

    def run(self, ctx: CheckContext) -> list[Finding]: ...


_REGISTRY: dict[str, Check] = {}


def register(cls):
    inst = cls()
    _REGISTRY[inst.id] = inst
    return cls


def all_checks() -> list[Check]:
    _load_builtin()
    known = [_REGISTRY[i] for i in CHECK_ORDER if i in _REGISTRY]
    extra = [c for i, c in _REGISTRY.items() if i not in CHECK_ORDER]
    return known + extra


def _load_builtin() -> None:
    import importlib
    for name in CHECK_ORDER:
        mod = "c2pa_check" if name == "c2pa" else name
        try:
            importlib.import_module(f"tracelens.checks.{mod}")
        except ModuleNotFoundError as e:
            if e.name != f"tracelens.checks.{mod}":
                raise


def not_applicable(check: Check, ftype: str) -> Finding:
    return Finding(check.id, f"Not applicable to {ftype.upper()}", Status.NO_DATA, Strength.WEAK,
                   f"{check.title} does not apply to {ftype.upper()} files.")


def no_data(check: Check, summary: str, title: str | None = None) -> Finding:
    return Finding(check.id, title or summary, Status.NO_DATA, Strength.WEAK, summary)


def run_checks(ctx: CheckContext, ids: list[str] | None = None) -> list[Finding]:
    checks = all_checks()
    if ids is not None:
        checks = [_REGISTRY[i] for i in ids if i in _REGISTRY]
    out: list[Finding] = []
    from .imaging import pil_limit
    try:
        with pil_limit():
            _run_all(ctx, checks, out)
    finally:
        ctx._image, ctx._data = None, None  # release large buffers as soon as the checks are done
    return out


def _run_all(ctx: CheckContext, checks, out: list[Finding]) -> None:
    for c in checks:
        if c.applies_to is not None and ctx.item.detected_type not in c.applies_to:
            out.append(not_applicable(c, ctx.item.detected_type))
            continue
        try:
            out.extend(c.run(ctx))
        except Exception as e:  # a failing check must never stop an examination
            out.append(Finding(c.id, f"Check could not complete: {type(e).__name__}",
                               Status.NOTE, Strength.WEAK,
                               f"{c.title} could not be completed on this file ({e}).",
                               traceback.format_exc()))
