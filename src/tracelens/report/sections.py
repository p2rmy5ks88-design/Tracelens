# SPDX-License-Identifier: GPL-3.0-or-later
"""Format-independent content for the 0.2 report sections (used by both the PDF and DOCX writers)."""
from __future__ import annotations

from pathlib import Path

from ..compare.relate import TIER_TEXT


def batch_rows(model) -> list[list[str]]:
    rows = [["File", "Type", "Device", "Original time", "Needs attention", "Strongest finding"]]
    for it in model.items:
        worst = it.findings[0] if it.findings else None  # items' findings are sorted by severity
        rows.append([it.name, it.summary.get("type", ""), it.summary["device"], it.summary["original_time"],
                     str(it.summary["attention"]),
                     worst.title if worst is not None and worst.status.severity >= 1 else "—"])
    return rows


def comparison_content(c) -> dict:
    al = c.alignment
    align_text = (f"B matches A's region x={al.x}, y={al.y}, {al.w}×{al.h} px; scale {al.scale:.3f}; rotation "
                  f"{al.rotation}°; mirrored {'yes' if al.flipped else 'no'}; confidence {al.confidence:.2f}."
                  if al else "No alignment found.")
    return {
        "title": f"Comparison — {Path(c.a).name} (A) and {Path(c.b).name} (B)",
        "tier": TIER_TEXT[c.tier],
        "findings": [[f.status.label, f.strength.value.title(), f.title, f.summary] for f in c.findings],
        "alignment": align_text,
        "regions": [["Region", "x", "y", "Width", "Height", "Share"]] +
                   [[str(i + 1), str(r.x), str(r.y), str(r.w), str(r.h), f"{r.share:.1%}"]
                    for i, r in enumerate(c.regions)],
        "hashes": [["File", "SHA-256"], ["A", c.hashes.get("a_sha256", "")], ["B", c.hashes.get("b_sha256", "")]],
        "figure": c.heatmap if c.heatmap and Path(c.heatmap).exists() else None,
    }


def iphone_summary(source, kind: str, ios: str | None, libs, container_hash=None) -> dict:
    """libs: list of (LibraryRef, PhotosLibrary, LinkReport|None)."""
    rows = [["Library", "Kind", "Status", "Assets", "Files present", "Not in this extraction", "Orphan files",
             "Code table"]]
    for ref, lib, rep in libs:
        c = rep.counts if rep else {}
        rows.append([ref.name, ref.kind, lib.status if lib.status == "ok" else lib.message,
                     str(lib.count()) if lib.status == "ok" else "—", str(c.get("present", "—")),
                     str(c.get("missing", "—")), str(c.get("orphan", "—")),
                     f"iOS {lib.major} ({lib.version_method})" if lib.major else "—"])
    return {"source": str(source), "kind": kind, "ios": ios or "not found", "hash": getattr(container_hash, "sha256", container_hash) or "not computed",
            "libraries": rows}


def pick_summary(summaries: dict, results) -> dict | None:
    """The extraction summary for a report: only when every result read from a container came from the same one."""
    srcs = {r.item.origin["container"] for r in results if getattr(r.item, "origin", None)}
    if len(srcs) != 1:
        return None
    return summaries.get(next(iter(srcs)))


def iphone_rows(model) -> list[list[str]]:
    ip = model.iphone
    return [["Extraction", ip["source"]], ["Container type", ip["kind"]], ["iOS version", ip["ios"]],
            ["Container SHA-256", ip["hash"]]]
