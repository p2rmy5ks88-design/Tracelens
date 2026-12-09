import threading
from pathlib import Path
import pytest
from tracelens.batch import expand_inputs, run_batch, BatchRow
from tracelens.core.case import Case


def test_expand_inputs_folder_and_files(corpus, tmp_path):
    txt = tmp_path / "note.txt"
    txt.write_text("x")
    folder = corpus["camera_jpeg"].parent
    out = expand_inputs([folder, txt, corpus["camera_jpeg"]])
    names = [p.name for p in out]
    assert "camera.jpg" in names and "note.txt" in names
    assert len(out) == len({p.resolve() for p in out})


def test_run_batch_yields_incrementally_and_saves(corpus, exiftool, tmp_path):
    case = Case.create(tmp_path / "c", "1", "x")
    gen = run_batch([corpus["camera_jpeg"], corpus["edited_jpeg"]], exiftool, case.folder, case=case)
    first = next(gen)
    assert isinstance(first, BatchRow) and first.result is not None
    assert len(case.results()) == 1
    list(gen)
    assert len(case.results()) == 2


def test_run_batch_error_row(corpus, exiftool, tmp_path, monkeypatch):
    import tracelens.batch as b
    real = b.examine

    def flaky(path, *a, **k):
        if Path(path).name == "edited.jpg":
            raise PermissionError("locked")
        return real(path, *a, **k)
    monkeypatch.setattr(b, "examine", flaky)
    rows = list(run_batch([corpus["camera_jpeg"], corpus["edited_jpeg"]], exiftool, tmp_path))
    assert rows[0].result and rows[1].result is None and "locked" in rows[1].error


def test_run_batch_cancel(corpus, exiftool, tmp_path):
    ev = threading.Event()
    ev.set()
    assert list(run_batch([corpus["camera_jpeg"]], exiftool, tmp_path, cancel=ev)) == []
