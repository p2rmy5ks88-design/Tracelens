import json
import subprocess
import sys


def cli(*args):
    return subprocess.run([sys.executable, "-m", "tracelens.cli", *map(str, args)], capture_output=True,
                          text=True, encoding="utf-8")


def test_cli_examine_prints_findings(corpus):
    r = cli("examine", corpus["camera_jpeg"])
    assert r.returncode == 0, r.stderr
    assert "Apple iPhone 15 Pro" in r.stdout and "[CONSISTENT]" in r.stdout


def test_cli_examine_json(corpus, tmp_path):
    out = tmp_path / "r.json"
    r = cli("examine", corpus["edited_jpeg"], "--json", out)
    assert r.returncode == 0, r.stderr
    d = json.loads(out.read_text())
    assert d[0]["item"]["hashes"]["sha256"] and any(f["check_id"] == "software" for f in d[0]["findings"])


def test_cli_report_pdf(corpus, tmp_path):
    case = tmp_path / "case"
    r = cli("examine", corpus["camera_jpeg"], corpus["edited_jpeg"], "--case", case)
    assert r.returncode == 0, r.stderr
    out = tmp_path / "rep.pdf"
    r = cli("report", "--case", case, "--out", out, "--examiner", "Tester", "--case-number", "42")
    assert r.returncode == 0, r.stderr
    assert out.read_bytes()[:4] == b"%PDF"
    r = cli("report", "--case", case, "--out", tmp_path / "rep.docx")
    assert r.returncode == 0 and (tmp_path / "rep.docx").exists()


def test_cli_recover(corpus, tmp_path):
    img = tmp_path / "d.img"
    img.write_bytes(b"\x00" * 1024 + corpus["camera_jpeg"].read_bytes() + b"\x00" * 2048)
    r = cli("recover", img, "--out", tmp_path / "rec")
    assert r.returncode == 0, r.stderr
    assert "1 file" in r.stdout and (tmp_path / "rec" / "recovery.csv").exists()


def test_cli_batch_csv(corpus, tmp_path):
    out = tmp_path / "b.csv"
    r = cli("batch", corpus["camera_jpeg"].parent, "--csv", out)
    assert r.returncode == 0, r.stderr
    assert "edited.jpg" in out.read_text()


def test_cli_compare(corpus):
    r = cli("compare", corpus["camera_jpeg"], corpus["edited_jpeg"])
    assert r.returncode == 0 and "IFD0:Software" in r.stdout


def test_cli_usage_error():
    assert cli("nonsense").returncode == 2


def test_cli_missing_file_error(tmp_path):
    assert cli("examine", tmp_path / "missing.jpg").returncode == 1


def test_cli_singular_wording(corpus):
    r = cli("examine", corpus["camera_jpeg"])
    assert "1 finding needs attention" in r.stdout


def test_cli_iphone_list_and_examine(corpus, tmp_path):
    from tests.extraction.iphone_fixture import build_extraction
    z = build_extraction(tmp_path, corpus["camera_jpeg"].read_bytes())
    r = cli("iphone", z, "--list")
    assert r.returncode == 0, r.stderr
    assert "iOS 17.5.1" in r.stdout and "Photo library" in r.stdout and "Syndication" in r.stdout
    assert "present 1" in r.stdout and "not in extraction 2" in r.stdout
    case = tmp_path / "case"
    r = cli("iphone", z, "--case", case, "--examine-all")
    assert r.returncode == 0, r.stderr
    assert "examined" in r.stdout
