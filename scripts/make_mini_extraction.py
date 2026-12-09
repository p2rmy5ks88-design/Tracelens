# SPDX-License-Identifier: GPL-3.0-or-later
"""Build tests/data/mini_extraction.zip: a tiny synthetic iPhone extraction used by the CI smoke test.
Usage: python scripts/make_mini_extraction.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from PIL import Image  # noqa: E402

from tests.extraction.iphone_fixture import build_extraction  # noqa: E402

if __name__ == "__main__":
    out = ROOT / "tests" / "data"
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / "_build"
    tmp.mkdir(exist_ok=True)
    jpg = tmp / "s.jpg"
    Image.new("RGB", (64, 48), (200, 80, 40)).save(jpg, quality=90)
    z = build_extraction(tmp, jpg.read_bytes())
    z.replace(out / "mini_extraction.zip")
    import shutil
    shutil.rmtree(tmp)
    print("wrote", out / "mini_extraction.zip")
