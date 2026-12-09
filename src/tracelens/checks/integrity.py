# SPDX-License-Identifier: GPL-3.0-or-later
"""Integrity: record the intake hashes."""
from ..core.models import Finding, Status, Strength
from .base import register


@register
class IntegrityCheck:
    id = "integrity"
    title = "Integrity"
    applies_to = None

    def run(self, ctx):
        h = ctx.item.hashes
        return [Finding(self.id, "Hashes recorded at intake", Status.CONSISTENT, Strength.STRONG,
                        f"SHA-256 {h.sha256}",
                        "MD5, SHA-1 and SHA-256 were computed when the file was opened read-only. "
                        "They are verified again before a report is exported.",
                        {"md5": h.md5, "sha1": h.sha1, "sha256": h.sha256, "size": ctx.item.size})]
