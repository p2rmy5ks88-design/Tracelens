# SPDX-License-Identifier: GPL-3.0-or-later
"""One-pass index of an uncompressed TAR (member path, data offset, size, mtime), stored in SQLite and reused."""
from __future__ import annotations

import hashlib
import os
import sqlite3
import tarfile
from pathlib import Path


def norm_path(p: str) -> str:
    p = p.replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p.lstrip("/")


def default_index_dir() -> Path:
    """Shared index cache (keyed by container size, mtime and first-MiB hash, so it is safe to reuse)."""
    import tempfile
    return Path(tempfile.gettempdir()) / "tracelens_index"


def container_key(path: Path) -> str:
    st = os.stat(path)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read(1 << 20))
    return hashlib.sha256(f"{st.st_size}|{st.st_mtime_ns}|{h.hexdigest()}".encode()).hexdigest()


def build_index(tar_path: Path, db_path: Path) -> None:
    tmp = db_path.with_suffix(".partial")
    if tmp.exists():
        tmp.unlink()
    con = sqlite3.connect(tmp)
    con.execute("CREATE TABLE members(path TEXT PRIMARY KEY, offset INTEGER, size INTEGER, mtime REAL)")
    with open(tar_path, "rb") as raw, tarfile.open(fileobj=raw, mode="r|") as t:
        batch = []
        for ti in t:
            t.members = []          # tarfile keeps every TarInfo otherwise (memory grows with entry count)
            if ti.isfile():
                batch.append((norm_path(ti.name), ti.offset_data, ti.size, float(ti.mtime)))
                if len(batch) >= 5000:
                    con.executemany("INSERT OR REPLACE INTO members VALUES (?,?,?,?)", batch)
                    batch = []
        con.executemany("INSERT OR REPLACE INTO members VALUES (?,?,?,?)", batch)
    con.commit()
    con.close()
    tmp.replace(db_path)


def open_index(tar_path: Path, index_dir: Path) -> sqlite3.Connection:
    index_dir.mkdir(parents=True, exist_ok=True)
    db = index_dir / f"tar2_{container_key(tar_path)[:24]}.sqlite"
    if not db.exists():
        build_index(tar_path, db)
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True, check_same_thread=False)
