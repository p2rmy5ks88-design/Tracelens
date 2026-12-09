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

from .batch import IMAGE_EXT  # noqa: E402  (re-exported for older imports)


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
    from .batch import expand_inputs, run_batch
    from .metadata.exiftool import ExifTool
    folder = Path(a.folder)
    if not folder.is_dir():
        print(f"error: {folder} is not a folder", file=sys.stderr)
        return 1
    case = _open_case(a.case)
    files = expand_inputs([folder])
    if a.csv:
        _safe_output(Path(a.csv), files)
    rows = []
    with ExifTool() as et:
        for row in run_batch(files, et, _workdir(case), case=case):
            if row.result is None:
                rows.append([str(row.path), "", "", "ERROR", row.error])
                print(f"    ERROR {row.path}: {row.error}")
                continue
            r = row.result
            worst = max(r.findings, key=lambda f: f.status.severity)
            rows.append([str(row.path), r.item.hashes.sha256, r.attention_count, worst.status.value, worst.title])
            print(f"{r.attention_count:>2}  {worst.status.value:<24} {row.path}")
    if a.csv:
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
    from .compare.relate import TIER_TEXT, compare_images
    from .metadata.exiftool import ExifTool
    from .metadata.meta import Metadata
    import tempfile as _tf
    work = Path(_tf.mkdtemp(prefix="tracelens_cmp_"))
    with ExifTool() as et:
        ma, mb = Metadata(et.read(Path(a.a))), Metadata(et.read(Path(a.b)))
        c = compare_images(Path(a.a), Path(a.b), et, work)
    print(TIER_TEXT[c.tier])
    for f in c.findings:
        print(f"[{f.status.value}] {f.title}: {f.summary}")
    diffs = compare_metadata(ma, mb)
    print(f"\n{'Tag':<45} {Path(a.a).name:<35} {Path(a.b).name}")
    for k, x, y in diffs:
        print(f"{k:<45} {str(x if x is not None else '—')[:35]:<35} {str(y if y is not None else '—')[:60]}")
    print(f"\n{len(diffs)} metadata differences")
    if a.report:
        from .report.model import ReportOptions, build_report_model
        out = Path(a.report)
        _safe_output(out, [a.a, a.b])
        model = build_report_model([], ReportOptions(), None)
        model.comparisons = [c]
        if out.suffix.lower() == ".docx":
            from .report.docx import write_docx
            write_docx(model, out)
        else:
            from .report.pdf import write_pdf
            write_pdf(model, out)
        print(f"Report written to {out}")
    return 0


def cmd_find_source(a) -> int:
    from .batch import expand_inputs
    from .compare.find_source import find_source
    pool = [p for p in expand_inputs([Path(a.pool)]) if p.resolve() != Path(a.suspect).resolve()]
    res = find_source(Path(a.suspect), pool, top=a.top)
    print(f"{'#':>2} {'File':<40} {'Score':>6} {'Hash distance':>14}  Alignment")
    for i, m in enumerate(res, 1):
        al = (f"x={m.alignment.x} y={m.alignment.y} {m.alignment.w}x{m.alignment.h} conf {m.alignment.confidence:.2f}"
              if m.alignment else "not aligned")
        print(f"{i:>2} {m.path.name:<40} {m.score:>6.2f} {m.distance:>14}  {al}")
    return 0


def cmd_iphone(a) -> int:
    import shutil
    from .examine import examine
    from .extraction.container import copy_out, open_container
    from .extraction.link import link_library
    from .extraction.locate import find_libraries, ios_version
    from .extraction.photos_db import open_library
    from .extraction.tar_index import container_key
    from .metadata.exiftool import ExifTool
    case = _open_case(a.case)
    work = _workdir(case)
    src = Path(a.source)
    c = open_container(src, work / "extraction_index")
    ios = ios_version(c)
    audit = case.audit if case else None
    print(f"{src.name}  ({c.kind})  iOS {ios or 'version not found'}")
    libs = []
    for ref in find_libraries(c):
        lib = open_library(c, ref, work, audit, ios=ios)
        rep = link_library(c, lib, ref) if lib.status == "ok" else None
        libs.append((ref, lib, rep))
        if rep:
            k = rep.counts
            print(f"  {ref.name} [{ref.kind}]: {lib.count()} assets, present {k['present']}, "
                  f"not in extraction {k['missing']}, orphans {k['orphan']}  (code table iOS {lib.major}, "
                  f"{lib.version_method})")
        else:
            print(f"  {ref.name} [{ref.kind}]: {lib.message}")
    if not libs:
        print("  No Photos.sqlite library found.")
    examined = []
    if a.examine_all:
        tmp = work / "tmp_assets"
        key = container_key(src)[:24] if src.is_file() else "folder"
        n = 0
        with ExifTool() as et:
            for ref, lib, rep in libs:
                for l in (rep.links if rep else []):
                    if l.status != "present":
                        continue
                    cm = copy_out(c, l.member, tmp)
                    try:
                        r = examine(cm.local, et, work, audit=audit, asset=l.asset, link_method=l.method,
                                    origin={"container": str(src), "container_key": key, "member": l.member.path})
                        if case:
                            case.add_result(r)
                        examined.append(r)
                        n += 1
                        print(f"{r.attention_count:>2}  {l.member.path}")
                    finally:
                        cm.local.unlink(missing_ok=True)
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"\n{n} assets examined")
    if a.report:
        from .report.model import ReportOptions, build_report_model
        from .report.sections import iphone_summary
        out = Path(a.report)
        model = build_report_model(examined, ReportOptions(case_number=case.case_number if case else "",
                                                           examiner=case.examiner if case else ""), audit)
        model.iphone = iphone_summary(src, c.kind, ios, libs)
        if out.suffix.lower() == ".docx":
            from .report.docx import write_docx
            write_docx(model, out)
        else:
            from .report.pdf import write_pdf
            write_pdf(model, out)
        print(f"Report written to {out}")
    c.close()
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
    c = sub.add_parser("compare", help="compare two images (pictures and metadata)")
    c.add_argument("a")
    c.add_argument("b")
    c.add_argument("--report", help="write a PDF or DOCX report of the comparison")
    c.set_defaults(func=cmd_compare)
    ip = sub.add_parser("iphone", help="open an iPhone extraction (ZIP, TAR, UFDR or folder)")
    ip.add_argument("source")
    ip.add_argument("--case")
    ip.add_argument("--list", action="store_true", help="list libraries and counts (default)")
    ip.add_argument("--examine-all", action="store_true", help="examine every asset whose file is present")
    ip.add_argument("--report", help="write a PDF or DOCX report")
    ip.set_defaults(func=cmd_iphone)
    fs = sub.add_parser("find-source", help="find the probable source of an image in a folder")
    fs.add_argument("suspect")
    fs.add_argument("pool")
    fs.add_argument("--top", type=int, default=20)
    fs.set_defaults(func=cmd_find_source)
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
