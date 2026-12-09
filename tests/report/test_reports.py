import pytest
from docx import Document
from pypdf import PdfReader
from tracelens.core.audit import AuditLog
from tracelens.examine import examine
from tracelens.report.model import ReportOptions, build_report_model
from tracelens.report.pdf import write_pdf
from tracelens.report.docx import write_docx


@pytest.fixture(scope="module")
def results(exiftool, corpus, tmp_path_factory):
    wd = tmp_path_factory.mktemp("rep")
    log = AuditLog(wd / "audit.log")
    rs = [examine(corpus[k], exiftool, wd, audit=log) for k in ("camera_jpeg", "edited_jpeg")]
    return rs, log


def _model(results, **kw):
    rs, log = results
    return build_report_model(rs, ReportOptions(case_number="2026-0042", examiner="A. Examiner", **kw), log)


def _pdf_text(p):
    return "\n".join(pg.extract_text() for pg in PdfReader(str(p)).pages)


def _docx_text(p):
    d = Document(str(p))
    parts = [x.text for x in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts += [c.text for c in row.cells]
    return "\n".join(parts)


def test_pdf_contains_sections(results, tmp_path):
    out = write_pdf(_model(results), tmp_path / "r.pdf")
    text = _pdf_text(out)
    for s in ("Evidence", "Findings", "Methodology", "2026-0042", "A. Examiner"):
        assert s in text
    sha = results[0][0].item.hashes.sha256
    assert sha[:32] in text.replace("\n", "")


def test_docx_contains_sections(results, tmp_path):
    out = write_docx(_model(results), tmp_path / "r.docx")
    text = _docx_text(out)
    for s in ("Evidence", "Findings", "Methodology", "2026-0042", results[0][0].item.hashes.sha256,
              "Saved by editing software"):
        assert s in text


def test_no_fake_wording(results, tmp_path):
    m = _model(results)
    for t in (_pdf_text(write_pdf(m, tmp_path / "a.pdf")), _docx_text(write_docx(m, tmp_path / "a.docx"))):
        low = t.lower()
        assert "fake" not in low and "authentic" not in low


def test_report_refuses_evidence_path(results):
    m = _model(results)
    with pytest.raises(ValueError):
        write_pdf(m, results[0][0].item.path)
    with pytest.raises(ValueError):
        write_docx(m, results[0][0].item.path)


def test_reverify_shown(results, tmp_path):
    m = _model(results)
    assert all(e["verified"] for e in m.evidence)
    assert "verified" in _docx_text(write_docx(m, tmp_path / "v.docx")).lower()


def test_without_appendix_smaller(results, tmp_path):
    full = write_docx(_model(results), tmp_path / "f.docx")
    small = write_docx(_model(results, include_metadata_appendix=False), tmp_path / "s.docx")
    assert len(_docx_text(small)) < len(_docx_text(full))
