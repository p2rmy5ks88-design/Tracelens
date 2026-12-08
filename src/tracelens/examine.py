# SPDX-License-Identifier: GPL-3.0-or-later
"""Examination orchestration: intake -> metadata -> checks."""
from __future__ import annotations

from pathlib import Path

from . import __version__
from .checks.base import CheckContext, run_checks
from .core.audit import AuditLog
from .core.evidence import hash_file, intake
from .core.models import ExamResult
from .metadata.exiftool import ExifTool
from .metadata.meta import Metadata


def examine(path: Path, exiftool: ExifTool, workdir: Path, audit: AuditLog | None = None,
            check_ids: list[str] | None = None) -> ExamResult:
    path = Path(path)
    item = intake(path)
    if audit:
        audit.write("intake", file=str(item.path), size=item.size, md5=item.hashes.md5,
                    sha1=item.hashes.sha1, sha256=item.hashes.sha256)
    raw = exiftool.read(item.path)
    raw.pop("SourceFile", None)
    ctx = CheckContext(item, Metadata(raw), exiftool, Path(workdir))
    findings = run_checks(ctx, check_ids)
    derived = {f.check_id: Path(f.evidence["figure"]) for f in findings if f.evidence.get("figure")}
    result = ExamResult(item, raw, findings, derived,
                        {"TraceLens": __version__, "ExifTool": exiftool.version})
    if audit:
        counts: dict[str, int] = {}
        for f in findings:
            counts[f.status.value] = counts.get(f.status.value, 0) + 1
        audit.write("examined", file=str(item.path), sha256=item.hashes.sha256, findings=counts)
    return result


def reverify(result: ExamResult) -> bool:
    """Re-hash the original file and compare with the intake SHA-256."""
    try:
        return hash_file(result.item.path).sha256 == result.item.hashes.sha256
    except OSError:
        return False
