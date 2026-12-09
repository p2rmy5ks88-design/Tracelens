# SPDX-License-Identifier: GPL-3.0-or-later
"""Examine many container members in one run without stopping on a damaged one."""
from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .container import copy_out, origin_of


@dataclass
class BulkError:
    member: str
    error: str


def examine_links(c, links, exiftool, workdir: Path, audit=None, cancel=None, on_result=None, progress=None):
    """Copy each linked member to a private temporary folder, examine it and delete the copy.
    Returns (results, errors). A member that cannot be copied or examined is listed and audited; the run goes on."""
    from ..examine import examine
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="tmp_assets_", dir=workdir))
    results, errors = [], []
    try:
        for i, l in enumerate(links):
            if cancel is not None and cancel.is_set():
                break
            local = None
            try:
                cm = copy_out(c, l.member, tmp)
                local = cm.local
                r = examine(local, exiftool, workdir, audit=audit, asset=l.asset, link_method=l.method,
                            origin=origin_of(c, l.member))
                results.append(r)
                if on_result:
                    on_result(r)
            except Exception as e:  # damaged entry, unreadable image: record and continue
                errors.append(BulkError(l.member.path, str(e) or type(e).__name__))
                if audit:
                    audit.write("examine_failed", container=str(c.source), member=l.member.path, error=str(e))
            finally:
                if local is not None:
                    local.unlink(missing_ok=True)
            if progress:
                progress(i + 1, len(links), len(results))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return results, errors
