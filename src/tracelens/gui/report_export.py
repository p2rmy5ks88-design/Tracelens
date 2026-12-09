# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared report export used by the Examine and Reports pages."""
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox

from ..report.model import ReportOptions, build_report_model


def write_report(results, out: Path, options: ReportOptions, audit=None, comparisons=None, iphone=None) -> Path:
    model = build_report_model(results, options, audit)
    model.comparisons = list(comparisons or [])
    model.iphone = iphone
    if Path(out).suffix.lower() == ".docx":
        from ..report.docx import write_docx
        path = write_docx(model, Path(out))
    else:
        from ..report.pdf import write_pdf
        path = write_pdf(model, Path(out))
    if audit:
        audit.write("report_exported", file=str(path), items=len(results))
    return path


def export_with_dialog(parent, services, results, fmt: str, comparisons=None) -> Path | None:
    from .dialogs.report_options import ReportOptionsDialog
    if not results and not comparisons:
        QMessageBox.information(parent, "Nothing to export", "Examine at least one file first.")
        return None
    dlg = ReportOptionsDialog(parent, services, fmt)
    if not dlg.exec():
        return None
    opts = dlg.options()
    ext = "pdf" if fmt == "pdf" else "docx"
    stem = results[0].item.path.stem if results else "comparison"
    name = f"TraceLens report {opts.case_number or stem}.{ext}"
    out, _ = QFileDialog.getSaveFileName(parent, "Save report", str(Path.home() / name),
                                         "PDF (*.pdf)" if ext == "pdf" else "Word document (*.docx)")
    if not out:
        return None
    if not out.lower().endswith("." + ext):
        out += "." + ext
    try:
        from ..report.sections import pick_summary
        iphone = pick_summary(services.extraction_summaries, results)
        path = write_report(results, Path(out), opts, services.audit, comparisons, iphone)
    except Exception as e:
        QMessageBox.warning(parent, "Report not saved", f"The report could not be written: {e}")
        return None
    QMessageBox.information(parent, "Report saved", f"Saved to {path}")
    return path
