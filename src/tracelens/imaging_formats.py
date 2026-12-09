# SPDX-License-Identifier: GPL-3.0-or-later
"""Register extra image formats with Pillow (HEIC/HEIF/AVIF via pillow-heif)."""
from __future__ import annotations

_done: bool | None = None


def register() -> bool:
    """Idempotent. Returns True if the HEIF/AVIF opener is active."""
    global _done
    if _done is None:
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
            if hasattr(pillow_heif, "register_avif_opener"):
                try:
                    pillow_heif.register_avif_opener()
                except Exception:
                    pass
            _done = True
        except Exception:
            _done = False
    return _done
