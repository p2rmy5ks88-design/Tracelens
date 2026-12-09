# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate src/tracelens/extraction/data/photos_codes.json from vendored iLEAPP reference queries.

Only values whose meaning is published in the reference (Scott Koenig's research as implemented in iLEAPP)
are written. Labels marked "StillTesting" in the reference are left out, so TraceLens reports them as
"unrecognised value N".

Usage: python scripts/build_photos_codes.py [vendor/ileapp-ref] [out.json]
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = {"Ph094Ios14": 14, "Ph095iOS15": 15, "Ph096iOS16": 16, "Ph097iOS17": 17, "Ph098iOS18": 18, "Ph126iOS26": 26}
ALIASES = {"zAsset": "ZASSET", "zAddAssetAttr": "ZADDITIONALASSETATTRIBUTES"}
COLUMNS = {"ZADDITIONALASSETATTRIBUTES.ZIMPORTEDBY", "ZASSET.ZSAVEDASSETTYPE", "ZASSET.ZKIND", "ZASSET.ZKINDSUBTYPE",
           "ZASSET.ZTRASHEDSTATE", "ZASSET.ZHIDDEN", "ZASSET.ZFAVORITE", "ZASSET.ZSYNDICATIONSTATE",
           "ZASSET.ZCLOUDLOCALSTATE"}
CASE_RX = re.compile(r"CASE\s+(\w+)\.(\w+)\s*\n(.*?)\n\s*(?:ELSE|END)", re.S)
WHEN_RX = re.compile(r"WHEN\s+(-?\d+)\s+THEN\s+'((?:[^']|'')*)'")
WORDS = {"PhDaPs": "main library", "SyndPs": "Shared with You library", "SWY": "Shared with You",
         "Synd": "syndication", "PL": "library", "NA": "n/a", "CMM": "iCloud link"}


def clean(label: str) -> str | None:
    if "stilltesting" in label.lower() or "still testing" in label.lower():
        return None
    s = re.sub(r"^-?\d+-", "", label)
    s = re.sub(r"-?-?\d+$", "", s)
    s = s.replace("_", " ").replace("-", " ")
    s = " ".join(WORDS.get(w, w) for w in s.split())
    return s[:1].upper() + s[1:].lower() if s else None


def build(ref_dir: Path, out: Path, commit: str = "") -> int:
    db: dict = {}
    for stem, major in FILES.items():
        text = (ref_dir / f"{stem}REFforAssetAnalysis.py").read_text(encoding="utf-8", errors="replace")
        table: dict = {}
        for alias, col, body in CASE_RX.findall(text):
            key = f"{ALIASES.get(alias, '')}.{col}"
            if key not in COLUMNS:
                continue
            for n, lab in WHEN_RX.findall(body):
                lab = clean(lab.replace("''", "'"))
                if lab:
                    table.setdefault(key, {}).setdefault(n, lab)
        db[str(major)] = table
    readme = (ref_dir / "README.txt").read_text() if (ref_dir / "README.txt").exists() else ""
    m = re.search(r"commit (\w+)", readme)
    db["_source"] = (f"iLEAPP reference queries (commit {commit or (m.group(1) if m else 'unknown')}, MIT licence), "
                     "based on Scott Koenig's Photos.sqlite research")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(db, indent=1, sort_keys=True, ensure_ascii=False), encoding="utf-8")
    return sum(len(v) for t in db.values() if isinstance(t, dict) for v in t.values())


if __name__ == "__main__":
    ref = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "vendor/ileapp-ref"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "src/tracelens/extraction/data/photos_codes.json"
    print(build(ref, out), "code labels written to", out)
