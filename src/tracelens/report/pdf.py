# SPDX-License-Identifier: GPL-3.0-or-later
"""PDF report writer (ReportLab)."""
from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle)

from .model import STATUS_RGB, ReportModel, check_output_path
from .sections import batch_rows, comparison_content, iphone_rows

ACCENT = colors.HexColor("#3B6EF5")
GRID = colors.HexColor("#D5DAE3")


def _styles():
    ss = getSampleStyleSheet()
    base = ParagraphStyle("b", parent=ss["BodyText"], fontName="Helvetica", fontSize=9, leading=12)
    return {
        "title": ParagraphStyle("t", parent=base, fontName="Helvetica-Bold", fontSize=20, leading=24,
                                textColor=colors.HexColor("#1B2230"), spaceAfter=6),
        "h1": ParagraphStyle("h1", parent=base, fontName="Helvetica-Bold", fontSize=14, leading=18,
                             spaceBefore=10, spaceAfter=6, textColor=colors.HexColor("#1B2230")),
        "h2": ParagraphStyle("h2", parent=base, fontName="Helvetica-Bold", fontSize=11, leading=14,
                             spaceBefore=8, spaceAfter=4),
        "body": base,
        "small": ParagraphStyle("s", parent=base, fontSize=7.5, leading=9.5, wordWrap="CJK"),
        "cell": ParagraphStyle("c", parent=base, fontSize=8, leading=10, wordWrap="CJK", alignment=TA_LEFT),
    }


def _p(text, style):
    return Paragraph(escape(str(text)).replace("\n", "<br/>"), style)


def _table(rows, widths, st, header=True):
    data = [[_p(c, st["cell"]) for c in r] for r in rows]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [("GRID", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF2FA"))]
    t.setStyle(TableStyle(style))
    return t


def _footer(model):
    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#7A8394"))
        left = f"{model.options.title}" + (f" · Case {model.options.case_number}" if model.options.case_number else "")
        canvas.drawString(18 * mm, 10 * mm, left)
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()
    return draw


def write_pdf(model: ReportModel, out: Path) -> Path:
    out = check_output_path(model, out)
    st = _styles()
    W = A4[0] - 36 * mm
    o = model.options
    s = []
    if o.logo and Path(o.logo).exists():
        s.append(Image(str(o.logo), width=30 * mm, height=15 * mm, kind="proportional"))
    s += [_p(o.title, st["title"]),
          _table([["Case number", o.case_number or "—"], ["Examiner", o.examiner or "—"],
                  ["Organisation", o.organisation or "—"],
                  ["Report generated (UTC)", model.generated.strftime("%Y-%m-%d %H:%M:%S")],
                  ["Tools", ", ".join(f"{k} {v}" for k, v in model.tool_versions.items())],
                  ["Items examined", str(len(model.items))]], [45 * mm, W - 45 * mm], st, header=False),
          Spacer(1, 8)]
    if model.iphone:
        s.append(_p("iPhone extraction", st["h1"]))
        s.append(_table(iphone_rows(model), [45 * mm, W - 45 * mm], st, header=False))
        s.append(Spacer(1, 4))
        s.append(_table(model.iphone["libraries"], [W / 8] * 8, st))
    s.append(_p("Evidence and hashes", st["h1"]))
    rows = [["File", "Type / size", "Hashes", "Re-verified"]]
    for e in model.evidence:
        rows.append([e["name"], f"{e['type']}\n{e['size']:,} bytes",
                     f"MD5 {e['md5']}\nSHA-1 {e['sha1']}\nSHA-256 {e['sha256']}",
                     "Yes — hash verified" if e["verified"] else "NO — file changed or missing"])
    s.append(_table(rows, [35 * mm, 25 * mm, W - 85 * mm, 25 * mm], st))
    if len(model.items) > 1:
        s.append(_p("Batch summary", st["h1"]))
        s.append(_table(batch_rows(model), [32 * mm, 14 * mm, 32 * mm, 30 * mm, 18 * mm, W - 126 * mm], st))
    elif model.items:
        s.append(_p("Summary", st["h1"]))
        rows = [["File", "Findings needing attention", "Device", "Original time", "Location"]]
        for it in model.items:
            sm = it.summary
            rows.append([it.name, str(sm["attention"]), sm["device"], sm["original_time"], sm["location"]])
        s.append(_table(rows, [35 * mm, 25 * mm, 40 * mm, 35 * mm, W - 135 * mm], st))
    for c in model.comparisons:
        cc = comparison_content(c)
        s += [PageBreak(), _p(cc["title"], st["h1"]), _p(cc["tier"], st["body"]), Spacer(1, 4),
              _table([["Status", "Strength", "Finding", "Summary"]] + cc["findings"],
                     [26 * mm, 18 * mm, 40 * mm, W - 84 * mm], st),
              _p("Alignment", st["h2"]), _p(cc["alignment"], st["body"])]
        if len(cc["regions"]) > 1:
            s += [_p("Changed regions", st["h2"]), _table(cc["regions"], [W / 6] * 6, st)]
        s += [_p("Hashes", st["h2"]), _table(cc["hashes"], [20 * mm, W - 20 * mm], st)]
        if cc["figure"]:
            s += [Spacer(1, 6), Image(str(cc["figure"]), width=W, height=80 * mm, kind="proportional"),
                  _p("Difference heat map (changed regions boxed)", st["small"])]
    for it in model.items:
        s += [PageBreak(), _p(f"Findings — {it.name}", st["h1"]),
              _p(f"SHA-256 {it.sha256}", st["small"]), Spacer(1, 4)]
        for f in it.findings:
            c = colors.Color(*[x / 255 for x in STATUS_RGB[f.status.value]])
            head = Table([[_p(f"{f.status.label.upper()} · {f.strength.value.title()}", st["cell"]),
                           _p(f.title, st["h2"])]], colWidths=[38 * mm, W - 38 * mm])
            head.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), c), ("TEXTCOLOR", (0, 0), (0, 0), colors.white),
                                      ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                      ("LINEBELOW", (0, 0), (-1, 0), 0.4, GRID)]))
            block = [head, _p(f.summary, st["body"])]
            if f.details and not f.details.startswith("Traceback"):
                block.append(_p(f.details, st["small"]))
            ev = {k: v for k, v in f.evidence.items() if k not in ("timeline", "figure") and v not in (None, "", [])}
            if ev:
                block.append(_table([[k, str(v)] for k, v in ev.items()], [40 * mm, W - 40 * mm], st, header=False))
            block.append(Spacer(1, 6))
            s.append(KeepTogether(block))
        if it.timeline:
            s.append(_p("Timeline", st["h2"]))
            s.append(_table([["Source", "Tag", "Value"]] + [[r["source"], r["tag"], r["value_iso"]] for r in it.timeline],
                            [45 * mm, 55 * mm, W - 100 * mm], st))
        for cap, p in it.figures:
            s += [Spacer(1, 6), Image(str(p), width=W, height=70 * mm, kind="proportional"), _p(cap, st["small"])]
    s += [PageBreak(), _p("Methodology and limitations", st["h1"])]
    for h, txt in model.methodology:
        s += [_p(h, st["h2"]), _p(txt, st["body"])]
    for it in model.items:
        if it.metadata:
            s += [PageBreak(), _p(f"Appendix — all metadata: {it.name}", st["h1"]),
                  _table([["Group", "Tag", "Value"]] + [list(r) for r in it.metadata],
                         [30 * mm, 50 * mm, W - 80 * mm], st)]
    if model.audit:
        s += [PageBreak(), _p("Audit log", st["h1"]),
              _table([["Time (UTC)", "Action", "Details"]] +
                     [[e.get("ts", ""), e.get("action", ""),
                       ", ".join(f"{k}={v}" for k, v in e.items() if k not in ("ts", "action"))]
                      for e in model.audit], [38 * mm, 22 * mm, W - 60 * mm], st)]
    doc = SimpleDocTemplate(str(out), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=18 * mm, title=o.title,
                            author=o.examiner or "TraceLens", subject=o.case_number)
    doc.build(s, onFirstPage=_footer(model), onLaterPages=_footer(model))
    return out
