# SPDX-License-Identifier: GPL-3.0-or-later
"""Derive checks/data/qtables.json from ExifTool's JPEGDigest.pm fingerprint table.

Usage: python scripts/build_qtables.py [JPEGDigest.pm] [out.json]
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RX = re.compile(r"^\s*'([0-9a-f]{32}(?::\d+)?)'\s*=>\s*'((?:[^'\\]|\\.)*)'", re.M)


def build(src: Path, out: Path) -> int:
    text = src.read_text(encoding="latin-1")
    block = text.split("my %PrintConv", 1)[1].split(");", 1)[0]
    db = {k: v.replace("\\'", "'") for k, v in RX.findall(block)}
    out.write_text(json.dumps(db, indent=0, sort_keys=True), encoding="utf-8")
    return len(db)


if __name__ == "__main__":
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "vendor/exiftool/lib/Image/ExifTool/JPEGDigest.pm"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "src/tracelens/checks/data/qtables.json"
    print(build(src, out), "fingerprints written to", out)
