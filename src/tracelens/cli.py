# SPDX-License-Identifier: GPL-3.0-or-later
"""Command-line interface: tracelens examine|batch|recover|report|compare."""
from __future__ import annotations

import argparse
import csv
import json
import sys
import tempfile
from pathlib import Path

from . import __version__
from .core.models import Status

IMAGE_EXT = {".jpg", ".jpeg", ".jpe", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".heic", ".heif",
             ".avif", ".dng", ".cr2", ".cr3", ".nef", ".arw", ".orf", ".rw2", ".raf", ".mp4", ".mov"}


def _print_result(r) -> None:
    print(f"\n{r.item.path.name}  ({r.item.detected_type.upper()}, {r.item.size:,} bytes)")
    print(f"  SHA-256 {r.item.hashes.sha256}")
    n = r.attention_count
    print(f"  {n} finding{'s need' if n != 1 else ' needs'} attention" if n else "  No findings need attention")
    for f in sorted(r.findings, key=lambda f: -f.status.severity):
        print(f"  [{f.status.value}] {f.title} ({f.strength.value})")


def _safe_output(out: Path, evidence) -> None:
    if any(out.resolve() == Path(e).resolve() for e in evidence):
        raise ValueError(f"Refusing to overwrite evidence file {out}")


def _workdir(case):
    return case.folder if case else Path(tempfile.mkdtemp(prefix="tracelens_"))


def _open_case(path: str | None, create: bool = True):
    from .core.case import Case
    if not path:
        return None
    p = Path(path)
    if Case.is_case(p):
        return Case.open(p)
    if not create:
        raise FileNotFoundError(f"No case in {p}")
    return Case.create(p, "", "")


def cmd_examine(a) -> int:
    from .examine import examine
    from .metadata.exiftool import ExifTool
    missing = [f for f in a.files if not Path(f).is_file()]
    if missing:
        print(f"error: {missing[0]} is not a file", file=sys.stderr)
        return 1
    case = _open_case(a.case)
    results, errors = [], 0
    with ExifTool() as et:
        for f in a.files:
            p = Path(f)
            try:
                r = examine(p, et, _workdir(case), audit=case.audit if case else None)
            except Exception as e:  # keep going: one unreadable file must not stop the rest
                errors += 1
                print(f"error: {p}: {e}", file=sys.stderr)
                continue
            if case:
                case.add_result(r)
            results.append(r)
            _print_result(r)
    if a.json:
        _safe_output(Path(a.json), [r.item.path for r in results])
        Path(a.json).write_text(json.dumps([{"item": r.item.to_dict(), "metadata": r.metadata,
                                             "findings": [f.to_dict() for f in r.findings],
                                             "tool_versions": r.tool_versions} for r in results],
                                           indent=2, default=str, ensure_ascii=False), encoding="utf-8")
    if a.report and results:
        _report(results, Path(a.report), case, a.examiner or "", a.case_number or "")
    return 1 if errors else 0


def cmd_batch(a) -> int:
    from .examine import examine
    from .metadata.exiftool import ExifTool
    folder = Path(a.folder)
    if not folder.is_dir():
        print(f"error: {folder} is not a folder", file=sys.stderr)
        return 1
    case = _open_case(a.case)
    files = sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXT)
    rows = []
    with ExifTool() as et:
        for p in files:
            try:
                r = examine(p, et, _workdir(case), audit=case.audit if case else None)
            except Exception as e:  # record the failure and continue with the next file
                rows.append([str(p), "", "", "ERROR", f"{type(e).__name__}: {e}"])
                print(f"    ERROR {p}: {e}")
                continue
            if case:
                case.add_result(r)
            worst = max(r.findings, key=lambda f: f.status.severity)
            rows.append([str(p), r.item.hashes.sha256, r.attention_count, worst.status.value, worst.title])
            print(f"{r.attention_count:>2}  {worst.status.value:<24} {p}")
    if a.csv:
        _safe_output(Path(a.csv), files)
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["file", "sha256", "attention", "worst_status", "worst_finding"])
            w.writerows(rows)
    print(f"\n{len(rows)} files examined")
    return 0


def cmd_recover(a) -> int:
    from .carve.scanner import IMAGE_FORMATS, carve
    from .carve.sources import open_source
    from .core.audit import AuditLog
    formats = a.formats.split(",") if a.formats else IMAGE_FORMATS
    out = Path(a.out)
    audit = AuditLog(out / "audit.log")
    src = open_source(a.source)
    try:
        def prog(done, total, n):
            pct = 100 * done / total if total else 100
            print(f"\r  {pct:5.1f}%  {n} found", end="", file=sys.stderr, flush=True)
        found = carve(src, out, formats=formats, progress=prog, audit=audit)
    finally:
        src.close()
    print(file=sys.stderr)
    partial = sum(1 for f in found if not f.complete)
    print(f"{len(found)} file{'s' if len(found) != 1 else ''} recovered ({partial} partial) into {out}")
    if a.examine:
        from .examine import examine
        from .metadata.exiftool import ExifTool
        with ExifTool() as et:
            for f in found:
                _print_result(examine(f.path, et, out, audit=audit))
    return 0


def _report(results, out: Path, case, examiner: str, case_number: str) -> None:
    from .report.model import ReportOptions, build_report_model
    opts = ReportOptions(case_number=case_number or (case.case_number if case else ""),
                         examiner=examiner or (case.examiner if case else ""))
    model = build_report_model(results, opts, case.audit if case else None)
    if out.suffix.lower() == ".docx":
        from .report.docx import write_docx
        write_docx(model, out)
    else:
        from .report.pdf import write_pdf
        write_pdf(model, out)
    if case:
        case.audit.write("report_exported", file=str(out), items=len(results))
    print(f"Report written to {out}")


def cmd_report(a) -> int:
    case = _open_case(a.case, create=False)
    results = case.results()
    if not results:
        print("error: the case has no examined items", file=sys.stderr)
        return 1
    _report(results, Path(a.out), case, a.examiner or "", a.case_number or "")
    return 0


def cmd_compare(a) -> int:
    from .compare import compare_metadata
    from .metadata.exiftool import ExifTool
    from .metadata.meta import Metadata
    with ExifTool() as et:
        ma, mb = Metadata(et.read(Path(a.a))), Metadata(et.read(Path(a.b)))
    diffs = compare_metadata(ma, mb)
    print(f"{'Tag':<45} {Path(a.a).name:<35} {Path(a.b).name}")
    for k, x, y in diffs:
        print(f"{k:<45} {str(x if x is not None else '—')[:35]:<35} {str(y if y is not None else '—')[:60]}")
    print(f"\n{len(diffs)} differences")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tracelens", description="Forensic image examination and recovery")
    p.add_argument("--version", action="version", version=f"TraceLens {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("examine", help="examine one or more image files")
    e.add_argument("files", nargs="+")
    e.add_argument("--case")
    e.add_argument("--json")
    e.add_argument("--report", help="write a PDF or DOCX report")
    e.add_argument("--examiner")
    e.add_argument("--case-number")
    e.set_defaults(func=cmd_examine)
    b = sub.add_parser("batch", help="examine every image in a folder")
    b.add_argument("folder")
    b.add_argument("--case")
    b.add_argument("--csv")
    b.set_defaults(func=cmd_batch)
    r = sub.add_parser("recover", help="carve images from a disk image, E01 or device")
    r.add_argument("source")
    r.add_argument("--out", required=True)
    r.add_argument("--formats", help="comma list: jpeg,png,gif,bmp,tiff,webp,isobmff")
    r.add_argument("--examine", action="store_true")
    r.set_defaults(func=cmd_recover)
    rp = sub.add_parser("report", help="export a case report")
    rp.add_argument("--case", required=True)
    rp.add_argument("--out", required=True)
    rp.add_argument("--examiner")
    rp.add_argument("--case-number")
    rp.set_defaults(func=cmd_report)
    c = sub.add_parser("compare", help="compare metadata of two files")
    c.add_argument("a")
    c.add_argument("b")
    c.set_defaults(func=cmd_compare)
    return p


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError, ImportError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
