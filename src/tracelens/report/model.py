# SPDX-License-Identifier: GPL-3.0-or-later
"""Format-independent report model shared by the PDF and DOCX writers."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .. import __version__
from ..core.audit import AuditLog
from ..core.models import ExamResult, Finding
from ..examine import reverify

METHODOLOGY_TEXT = [
    ("Principles",
     "Evidence files were opened read-only. MD5, SHA-1 and SHA-256 hashes were calculated at intake and "
     "recalculated before this report was produced. Findings indicate; they do not prove. Each finding "
     "states how strong the evidence is (strong, moderate or weak), and the examiner must weigh the "
     "findings together with the case context. No single score is given."),
    ("Metadata", "Metadata was read with ExifTool by Phil Harvey (version shown on the cover). Metadata can be "
     "edited with freely available tools; conclusions rely on agreement between independent sources."),
    ("File structure", "The file content is identified from its signature, not its extension. JPEG files are "
     "parsed segment by segment; data after the end-of-image marker is reported unless it is a declared "
     "Multi-Picture Format image."),
    ("Source device", "Make, model, serial numbers and lens are taken from EXIF and maker notes. A missing "
     "maker-note block in a file that claims a camera suggests re-writing by other software."),
    ("Timestamps", "All date sources (EXIF, XMP, IPTC, GPS, maker notes, file system) are compared. ModifyDate "
     "later than capture, or GPS time that differs from camera time by more than two minutes after allowing for "
     "whole 15-minute time-zone offsets, is reported. File-system dates change when files are copied."),
    ("Editing software", "Software and history fields are searched for known editors. A program name shows the "
     "file passed through that program; it does not show what was changed."),
    ("Compression fingerprint", "JPEG quantisation tables are compared with ExifTool's JPEGDigest database. "
     "Many current phones use adaptive tables that are not in the database."),
    ("Thumbnail", "The embedded thumbnail is compared with a downscaled copy of the main image using structural "
     "similarity (SSIM) on small, slightly blurred colour copies, and by the share of the picture whose colour differs clearly; black letter-box bars are trimmed first. SSIM below 0.55, or over 5 % changed area with SSIM below 0.85, is reported as different content; over 3 % changed area or SSIM below 0.80 as partly different."),
    ("Double compression", "Low-frequency DCT coefficient histograms are tested for periodic gaps left by an "
     "earlier, coarser compression. Re-saving at a lower quality than before cannot be detected this way, and "
     "images with little texture cannot be assessed."),
    ("Error level analysis", "The image is re-saved at quality 90 and the amplified difference is shown. ELA is a "
     "visual aid only and is never used as a finding of manipulation."),
    ("Content Credentials", "C2PA manifests are validated with the c2pa library. A failed hash or signature "
     "indicates a change after signing; an untrusted certificate alone does not."),
    ("Perceptual hash", "Each image is reduced to two 64-bit fingerprints (difference hash and DCT-based hash). Small "
     "Hamming distances mean visually similar pictures. Fingerprints are used only to rank candidates; every "
     "candidate is then confirmed by alignment."),
    ("Alignment", "Image B is located inside image A by normalised cross-correlation over 90-degree rotations, "
     "mirroring, scale and position; a block-wise median correlation also detects the same framing when part of the "
     "picture was edited. Arbitrary-angle rotation and perspective changes are not handled."),
    ("Difference map", "After alignment, the per-pixel colour difference is blurred and thresholded; connected areas "
     "larger than 0.05 % of the picture are reported as changed regions. Re-compression alone does not produce "
     "regions, but overlays added by apps (text, stickers) do."),
    ("Which image is the copy", "The image that is smaller, more compressed, has software compression tables, lacks "
     "maker notes or GPS, or has a later modify date is reported as the likely copy. This is an indication only."),
    ("Extraction containers", "ZIP and Cellebrite UFDR packages are read through their central directory, TAR files "
     "through a one-time index; nothing is extracted except the files examined, each copied into the case and hashed "
     "while copying and again afterwards. Bulk examination reads each file into a temporary copy that is deleted "
     "after analysis; such items are identified by container and path, and re-verified against the container."),
    ("Photos.sqlite", "The photo database and its -wal/-shm journals are copied out of the extraction and only the "
     "copy is opened, so recent changes held in the journal are included and the evidence is untouched. Coded values "
     "(import source, saved type, deleted state and others) are translated only where published research documents "
     "them: the code table is generated from iLEAPP reference queries (MIT licence) based on Scott Koenig's "
     "Photos.sqlite research. Any other code is shown as 'unrecognised value N'. Supported: iOS 14 and later. "
     "Validation status: field names follow the iLEAPP references for iOS 14-26; validation against public "
     "reference extractions is pending unless stated otherwise in the case notes."),
    ("Linking files to database records", "Inside an extraction a database record is linked to the file at its "
     "recorded device path (method 'device_path'). For exported media, a link is made only when the file name and "
     "exact size match exactly one record ('name_size'); otherwise the examiner chooses ('examiner'). The method is "
     "shown with every linked finding."),
    ("Timeline explanations", "When timestamps disagree, rule-based hypotheses are evaluated: date edited after "
     "capture, camera clock or time zone wrong, recorded time zone not matching the location (offline time-zone "
     "database), stale GPS fix, location added later, and file copied or re-saved. Each lists evidence for and "
     "against and a strength; none is a conclusion."),
    ("Origin indicators", "Indicators of how a file arrived are collected from the Photos database, macOS extended "
     "attributes (quarantine, AirDrop transport and sender), the Windows Zone.Identifier stream, file-name patterns "
     "and conversion traces. Markers outside the file are usually lost when files are exported through ZIP or "
     "forensic tools, so their absence is not evidence."),
    ("HEIC", "HEIC/HEIF images are decoded with libheif (pillow-heif); JPEG-specific checks do not apply to them."),
    ("Limitations", "Absence of indicators does not establish that an image is unaltered. Skilled manipulation "
     "with metadata re-written to match a camera may not be detected by these methods."),
]


@dataclass
class ReportOptions:
    case_number: str = ""
    examiner: str = ""
    organisation: str = ""
    logo: Path | None = None
    include_metadata_appendix: bool = True
    include_audit: bool = True
    include_figures: bool = True
    title: str = "Forensic Image Examination Report"


@dataclass
class ItemSection:
    name: str
    sha256: str
    summary: dict[str, Any]
    findings: list[Finding]
    timeline: list[dict]
    figures: list[tuple[str, Path]]
    metadata: list[tuple[str, str, str]]


@dataclass
class ReportModel:
    options: ReportOptions
    generated: datetime
    tool_versions: dict[str, str]
    evidence: list[dict[str, Any]]
    items: list[ItemSection]
    audit: list[dict[str, Any]] = field(default_factory=list)
    methodology: list[tuple[str, str]] = field(default_factory=lambda: list(METHODOLOGY_TEXT))
    evidence_paths: list[Path] = field(default_factory=list)
    comparisons: list = field(default_factory=list)
    iphone: dict | None = None


def _first(findings: list[Finding], check: str, key: str):
    for f in findings:
        if f.check_id == check and key in f.evidence:
            return f.evidence[key]
    return None


def _device(findings: list[Finding]) -> str:
    for f in findings:
        if f.check_id == "device" and f.title.startswith("Captured with "):
            return f.title[len("Captured with "):]
    return "Not recorded"


def _fmt(v: Any) -> str:
    if isinstance(v, list):
        return ", ".join(_fmt(x) for x in v)
    s = str(v)
    return s if len(s) <= 300 else s[:300] + " …"


def build_report_model(results: list[ExamResult], options: ReportOptions,
                       audit: AuditLog | None = None) -> ReportModel:
    evidence, items = [], []
    for r in results:
        h = r.item.hashes
        o = r.item.origin or {}
        evidence.append({"name": (o.get("member") or r.item.path.name) if o else r.item.path.name,
                         "path": str(r.item.path), "size": r.item.size,
                         "type": r.item.detected_type.upper(), "md5": h.md5, "sha1": h.sha1,
                         "sha256": h.sha256, "verified": reverify(r)})
        fs = sorted(r.findings, key=lambda f: -f.status.severity)
        lat, lon = _first(fs, "gps", "lat"), _first(fs, "gps", "lon")
        summary = {"attention": r.attention_count, "device": _device(fs), "type": r.item.detected_type.upper(),
                   "original_time": _first(fs, "timestamps", "original") or "Not recorded",
                   "location": f"{lat:.6f}, {lon:.6f}" if lat is not None else "Not recorded"}
        figs = []
        if options.include_figures:
            for f in fs:
                p = f.evidence.get("figure")
                if p and Path(p).exists():
                    cap = {"thumbnail": "Embedded thumbnail (left) and main image (right)",
                           "ela": "Error level analysis (visual aid only)"}.get(f.check_id, f.title)
                    figs.append((cap, Path(p)))
        meta = []
        if options.include_metadata_appendix:
            for k in sorted(r.metadata):
                if ":" in k:
                    g, t = k.split(":", 1)
                    meta.append((g, t, _fmt(r.metadata[k])))
        items.append(ItemSection(r.item.path.name, h.sha256, summary, fs,
                                 _first(fs, "timestamps", "timeline") or [], figs, meta))
    versions = dict(results[0].tool_versions) if results else {"TraceLens": __version__}
    entries = (audit.entries()[-200:] if audit and options.include_audit else [])
    return ReportModel(options, datetime.now(timezone.utc), versions, evidence, items, entries,
                       evidence_paths=[r.item.path for r in results])


def check_output_path(model: ReportModel, out: Path) -> Path:
    out = Path(out).resolve()
    if any(out == Path(p).resolve() for p in model.evidence_paths):
        raise ValueError("Refusing to write a report over an evidence file")
    out.parent.mkdir(parents=True, exist_ok=True)
    return out


STATUS_RGB = {"CONSISTENT": (0x1F, 0x9D, 0x55), "NOTE": (0xC9, 0x8A, 0x04), "SUSPICIOUS": (0xC9, 0x8A, 0x04),
              "MANIPULATION_INDICATED": (0xD6, 0x45, 0x45), "NO_DATA": (0x7A, 0x83, 0x94)}
STATUS_ICON = {"CONSISTENT": "✓", "NOTE": "i", "SUSPICIOUS": "!", "MANIPULATION_INDICATED": "✕", "NO_DATA": "–"}
