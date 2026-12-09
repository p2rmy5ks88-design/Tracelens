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
            check_ids: list[str] | None = None, origin: dict | None = None, asset=None,
            link_method: str | None = None) -> ExamResult:
    path = Path(path)
    item = intake(path)
    item.origin = dict(origin) if origin else None
    if audit:
        audit.write("intake", file=str(item.path), origin=item.origin, size=item.size, md5=item.hashes.md5,
                    sha1=item.hashes.sha1, sha256=item.hashes.sha256)
    raw = exiftool.read(item.path)
    raw.pop("SourceFile", None)
    ctx = CheckContext(item, Metadata(raw), exiftool, Path(workdir), asset=asset, link_method=link_method)
    findings = run_checks(ctx, check_ids)
    if check_ids is None:
        from .analysis.time_explain import as_findings, explain
        try:
            fs_times = {"File system modified": item.mtime}
            if origin:   # the working copy's dates are the examiner's; use the date the container recorded
                from datetime import datetime as _dt
                mt = origin.get("member_mtime")
                dt = _dt.fromisoformat(mt) if mt else None
                # ZIP entries store local time without a zone; it cannot be compared with capture time
                fs_times = {"Modified (recorded in container)": dt} if dt and dt.tzinfo else {}
            findings += as_findings(explain(ctx.meta, findings, asset=asset, fs_times=fs_times))
        except Exception:  # explanations are an aid; never break an examination
            pass
        from .analysis.origin import origin_findings
        try:
            findings += origin_findings(item.path, ctx.meta, asset, item)
        except Exception:
            pass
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
    """Re-hash the evidence and compare with the intake SHA-256. Items read from an extraction are re-read from
    their container member (their temporary copy may no longer exist)."""
    o = result.item.origin
    try:
        if o and o.get("container") and o.get("member"):
            import hashlib
            from .extraction.container import Member, open_container
            c = open_container(Path(o["container"]), Path(o["index_dir"]) if o.get("index_dir") else None)
            try:
                h = hashlib.sha256()
                with c.open(Member(o["member"], 0, None)) as f:
                    for b in iter(lambda: f.read(1 << 20), b""):
                        h.update(b)
            finally:
                c.close()
            return h.hexdigest() == result.item.hashes.sha256
        return hash_file(result.item.path).sha256 == result.item.hashes.sha256
    except Exception:  # damaged container, bad deflate stream, missing member: verification failed
        return False
