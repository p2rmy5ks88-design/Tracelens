# SPDX-License-Identifier: GPL-3.0-or-later
"""Word (.docx) report writer (python-docx)."""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from .model import STATUS_RGB, ReportModel, check_output_path
from .sections import batch_rows, comparison_content, iphone_rows


def _shade(cell, hex_rgb: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_rgb)
    tcPr.append(shd)


def _table(doc, rows, widths_mm=None, header=True, size=8):
    t = doc.add_table(rows=len(rows), cols=len(rows[0]))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.LEFT
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            cell = t.cell(i, j)
            cell.text = ""
            run = cell.paragraphs[0].add_run(str(v))
            run.font.size = Pt(size)
            if header and i == 0:
                run.bold = True
                _shade(cell, "EEF2FA")
            if widths_mm:
                cell.width = Mm(widths_mm[j])
    doc.add_paragraph()
    return t


def write_docx(model: ReportModel, out: Path) -> Path:
    out = check_output_path(model, out)
    o = model.options
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    for side in ("left_margin", "right_margin"):
        setattr(sec, side, Mm(18))
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(10)
    footer = sec.footer.paragraphs[0]
    footer.text = o.title + (f" · Case {o.case_number}" if o.case_number else "")
    if o.logo and Path(o.logo).exists():
        doc.add_picture(str(o.logo), width=Mm(30))
    doc.add_heading(o.title, 0)
    _table(doc, [["Case number", o.case_number or "—"], ["Examiner", o.examiner or "—"],
                 ["Organisation", o.organisation or "—"],
                 ["Report generated (UTC)", model.generated.strftime("%Y-%m-%d %H:%M:%S")],
                 ["Tools", ", ".join(f"{k} {v}" for k, v in model.tool_versions.items())],
                 ["Items examined", str(len(model.items))]], [50, 124], header=False, size=9)
    if model.iphone:
        doc.add_heading("iPhone extraction", 1)
        _table(doc, iphone_rows(model), [50, 124], header=False, size=9)
        _table(doc, model.iphone["libraries"], size=8)
    doc.add_heading("Evidence and hashes", 1)
    rows = [["File", "Type / size", "Hashes", "Re-verified"]]
    for e in model.evidence:
        rows.append([e["name"], f"{e['type']}\n{e['size']:,} bytes",
                     f"MD5 {e['md5']}\nSHA-1 {e['sha1']}\nSHA-256 {e['sha256']}",
                     "Yes — hash verified" if e["verified"] else "NO — file changed or missing"])
    _table(doc, rows, [35, 25, 90, 24])
    if len(model.items) > 1:
        doc.add_heading("Batch summary", 1)
        _table(doc, batch_rows(model))
    elif model.items:
        doc.add_heading("Summary", 1)
        rows = [["File", "Findings needing attention", "Device", "Original time", "Location"]]
        for it in model.items:
            sm = it.summary
            rows.append([it.name, str(sm["attention"]), sm["device"], sm["original_time"], sm["location"]])
        _table(doc, rows)
    for c in model.comparisons:
        cc = comparison_content(c)
        doc.add_page_break()
        doc.add_heading(cc["title"], 1)
        doc.add_paragraph(cc["tier"])
        _table(doc, [["Status", "Strength", "Finding", "Summary"]] + cc["findings"])
        doc.add_heading("Alignment", 2)
        doc.add_paragraph(cc["alignment"])
        if len(cc["regions"]) > 1:
            doc.add_heading("Changed regions", 2)
            _table(doc, cc["regions"])
        doc.add_heading("Hashes", 2)
        _table(doc, cc["hashes"])
        if cc["figure"]:
            doc.add_picture(str(cc["figure"]), width=Mm(170))
            cp = doc.add_paragraph()
            cr = cp.add_run("Difference heat map (changed regions boxed)")
            cr.italic = True
            cr.font.size = Pt(8)
    for it in model.items:
        doc.add_page_break()
        doc.add_heading(f"Findings — {it.name}", 1)
        p = doc.add_paragraph()
        r = p.add_run(f"SHA-256 {it.sha256}")
        r.font.size = Pt(8)
        for f in it.findings:
            hp = doc.add_paragraph()
            tag = hp.add_run(f"{f.status.label.upper()} · {f.strength.value.title()}   ")
            tag.bold = True
            tag.font.size = Pt(9)
            tag.font.color.rgb = RGBColor(*STATUS_RGB[f.status.value])
            tr = hp.add_run(f.title)
            tr.bold = True
            tr.font.size = Pt(11)
            doc.add_paragraph(f.summary)
            if f.details and not f.details.startswith("Traceback"):
                dp = doc.add_paragraph()
                dr = dp.add_run(f.details)
                dr.font.size = Pt(8.5)
                dr.italic = True
            ev = {k: v for k, v in f.evidence.items() if k not in ("timeline", "figure") and v not in (None, "", [])}
            if ev:
                _table(doc, [[k, str(v)] for k, v in ev.items()], [45, 129], header=False)
        if it.timeline:
            doc.add_heading("Timeline", 2)
            _table(doc, [["Source", "Tag", "Value"]] + [[r["source"], r["tag"], r["value_iso"]] for r in it.timeline])
        for cap, path in it.figures:
            doc.add_picture(str(path), width=Mm(170))
            cp = doc.add_paragraph()
            cr = cp.add_run(cap)
            cr.italic = True
            cr.font.size = Pt(8)
    doc.add_page_break()
    doc.add_heading("Methodology and limitations", 1)
    for h, txt in model.methodology:
        doc.add_heading(h, 2)
        doc.add_paragraph(txt)
    for it in model.items:
        if it.metadata:
            doc.add_page_break()
            doc.add_heading(f"Appendix — all metadata: {it.name}", 1)
            _table(doc, [["Group", "Tag", "Value"]] + [list(r) for r in it.metadata], [30, 50, 94], size=7)
    if model.audit:
        doc.add_page_break()
        doc.add_heading("Audit log", 1)
        _table(doc, [["Time (UTC)", "Action", "Details"]] +
               [[e.get("ts", ""), e.get("action", ""),
                 ", ".join(f"{k}={v}" for k, v in e.items() if k not in ("ts", "action"))] for e in model.audit],
               [38, 22, 114], size=7)
    core = doc.core_properties
    core.title, core.author, core.subject = o.title, o.examiner or "TraceLens", o.case_number
    doc.save(str(out))
    return out
