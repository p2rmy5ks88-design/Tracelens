# SPDX-License-Identifier: GPL-3.0-or-later
"""A case is a folder: case.json, evidence.sqlite, derived/, recovered/, audit.log."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .audit import AuditLog
from .models import EvidenceItem, ExamResult, Finding

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
  sha256 TEXT, path TEXT, item_json TEXT, metadata_json TEXT,
  derived_json TEXT, versions_json TEXT, examined_at TEXT, PRIMARY KEY (sha256, path));
CREATE TABLE IF NOT EXISTS findings (
  sha256 TEXT, path TEXT, ord INTEGER, finding_json TEXT, PRIMARY KEY (sha256, path, ord));
"""


class Case:
    def __init__(self, folder: Path, info: dict):
        self.folder = Path(folder)
        self.info = info
        self.audit = AuditLog(self.folder / "audit.log")
        self._db = self.folder / "evidence.sqlite"

    case_number = property(lambda s: s.info.get("case_number", ""))
    examiner = property(lambda s: s.info.get("examiner", ""))
    notes = property(lambda s: s.info.get("notes", ""))
    derived_dir = property(lambda s: s.folder / "derived")
    recovered_dir = property(lambda s: s.folder / "recovered")

    @classmethod
    def create(cls, folder: Path, case_number: str, examiner: str, notes: str = "") -> "Case":
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        if (folder / "case.json").exists():
            raise FileExistsError(f"A case already exists in {folder}")
        info = {"case_number": case_number, "examiner": examiner, "notes": notes,
                "created": datetime.now(timezone.utc).isoformat(), "format": 1}
        (folder / "case.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
        c = cls(folder, info)
        c.derived_dir.mkdir(exist_ok=True)
        c._conn().close()
        c.audit.write("case_created", case_number=case_number, examiner=examiner)
        return c

    @classmethod
    def open(cls, folder: Path) -> "Case":
        folder = Path(folder)
        info = json.loads((folder / "case.json").read_text(encoding="utf-8"))
        return cls(folder, info)

    @staticmethod
    def is_case(folder: Path) -> bool:
        return (Path(folder) / "case.json").exists()

    def _conn(self) -> sqlite3.Connection:
        con = sqlite3.connect(self._db)
        con.executescript(SCHEMA)
        return con

    def add_result(self, r: ExamResult) -> None:
        sha, path = r.item.hashes.sha256, str(r.item.path)
        with self._conn() as con:
            con.execute("DELETE FROM findings WHERE sha256=? AND path=?", (sha, path))
            con.execute("INSERT OR REPLACE INTO items VALUES (?,?,?,?,?,?,?)",
                        (sha, path, json.dumps(r.item.to_dict()),
                         json.dumps(r.metadata, default=str), json.dumps({k: str(v) for k, v in r.derived.items()}),
                         json.dumps(r.tool_versions), datetime.now(timezone.utc).isoformat()))
            con.executemany("INSERT INTO findings VALUES (?,?,?,?)",
                            [(sha, path, i, json.dumps(f.to_dict(), default=str)) for i, f in enumerate(r.findings)])
        con.close()

    def results(self) -> list[ExamResult]:
        con = self._conn()
        out = []
        for sha, path, item_j, meta_j, der_j, ver_j, _ in con.execute("SELECT * FROM items ORDER BY examined_at"):
            fs = [Finding.from_dict(json.loads(x)) for (x,) in
                  con.execute("SELECT finding_json FROM findings WHERE sha256=? AND path=? ORDER BY ord", (sha, path))]
            out.append(ExamResult(EvidenceItem.from_dict(json.loads(item_j)), json.loads(meta_j), fs,
                                  {k: Path(v) for k, v in json.loads(der_j).items()}, json.loads(ver_j)))
        con.close()
        return out

    def remove(self, sha256: str, path: str) -> None:
        with self._conn() as con:
            con.execute("DELETE FROM findings WHERE sha256=? AND path=?", (sha256, path))
            con.execute("DELETE FROM items WHERE sha256=? AND path=?", (sha256, path))
        con.close()
