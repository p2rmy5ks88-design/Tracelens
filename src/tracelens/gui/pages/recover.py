# SPDX-License-Identifier: GPL-3.0-or-later
"""Recover wizard: choose source -> choose file types and output -> run and review."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QFileDialog, QGridLayout, QHBoxLayout, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QPushButton, QRadioButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from ...carve.scanner import IMAGE_FORMATS, carve
from ...carve.sources import is_device_path, list_devices, open_source, output_conflict
from ...examine import examine
from ..widgets.common import card, label, page_widget
from ..widgets.thumb_grid import ThumbGrid
from ..workers import Task

FORMAT_LABELS = {"jpeg": "JPEG photos", "png": "PNG images", "gif": "GIF images", "bmp": "BMP images",
                 "tiff": "TIFF and camera RAW (DNG, CR2, NEF, ARW, ORF, RW2)", "raf": "Fujifilm RAW (RAF)", "webp": "WebP images",
                 "isobmff": "HEIC, AVIF, CR3 and video (MP4, MOV)"}
IMAGE_FILTER = "Disk images and evidence files (*.dd *.img *.raw *.bin *.001 *.E01 *.Ex01 *.iso);;All files (*)"


def is_admin() -> bool:
    try:
        if os.name == "nt":
            import ctypes
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        return os.geteuid() == 0
    except Exception:
        return False


def relaunch_as_admin() -> None:
    exe = sys.executable
    args = [] if getattr(sys, "frozen", False) else ["-m", "tracelens.gui.app"]
    if os.name == "nt":
        import ctypes
        ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, " ".join(args), None, 1)
    elif sys.platform == "darwin":
        cmd = " ".join([f"'{exe}'"] + args)
        subprocess.Popen(["osascript", "-e", f'do shell script "{cmd} &> /dev/null &" with administrator privileges'])
    else:
        subprocess.Popen(["pkexec", exe, *args])


def _human(n: float) -> str:
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} PB"


class RecoverPage(QWidget):
    finished = Signal(list)

    def __init__(self, services, window):
        super().__init__()
        self.services, self.window = services, window
        self.found: list = []
        self._output: Path | None = None
        self.setObjectName("page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.addWidget(label("Recover deleted images", "title"))
        lay.addWidget(label("Scans a disk image, E01 evidence file or drive for image files by their content, "
                            "including deleted ones. The source is only read, never written.", "muted", wrap=True))
        self.steps = label("", "muted")
        lay.addWidget(self.steps)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        self.stack.addWidget(self._step_source())
        self.stack.addWidget(self._step_options())
        self.stack.addWidget(self._step_run())
        self._go(0)

    # ---- step 1
    def _step_source(self):
        w = page_widget()
        v = QVBoxLayout(w)
        c, cl = card()
        self.src_kind = QButtonGroup(self)
        self.rb_file = QRadioButton("Disk image or evidence file (.dd, .img, .raw, .E01)")
        self.rb_dev = QRadioButton("Drive or memory card attached to this computer")
        self.rb_file.setChecked(True)
        self.src_kind.addButton(self.rb_file)
        self.src_kind.addButton(self.rb_dev)
        cl.addWidget(self.rb_file)
        row = QHBoxLayout()
        self.src_edit = QLineEdit()
        self.src_edit.setPlaceholderText("No file chosen")
        b = QPushButton("Choose file…")
        b.clicked.connect(self._pick_file)
        row.addWidget(self.src_edit, 1)
        row.addWidget(b)
        cl.addLayout(row)
        cl.addSpacing(8)
        cl.addWidget(self.rb_dev)
        self.dev_list = QListWidget()
        self.dev_list.setMaximumHeight(140)
        self.dev_list.itemSelectionChanged.connect(lambda: self.rb_dev.setChecked(True))
        cl.addWidget(self.dev_list)
        dr = QHBoxLayout()
        refresh = QPushButton("Refresh drives")
        refresh.clicked.connect(self._load_devices)
        dr.addWidget(refresh)
        self.admin_note = label("", "muted", wrap=True)
        dr.addWidget(self.admin_note, 1)
        self.admin_btn = QPushButton("Restart as administrator")
        self.admin_btn.clicked.connect(relaunch_as_admin)
        dr.addWidget(self.admin_btn)
        cl.addLayout(dr)
        v.addWidget(c)
        v.addStretch()
        nav = QHBoxLayout()
        nav.addStretch()
        nxt = QPushButton("Next: choose file types")
        nxt.setObjectName("primary")
        nxt.clicked.connect(lambda: self._next(1))
        nav.addWidget(nxt)
        v.addLayout(nav)
        self._load_devices()
        return w

    def _load_devices(self):
        self.dev_list.clear()
        for d in list_devices():
            it = QListWidgetItem(f"{d['label']}  ·  {_human(d['size'])}  ·  {d['path']}")
            it.setData(256, d["path"])
            self.dev_list.addItem(it)
        admin = is_admin()
        self.admin_note.setText("" if admin else "Reading drives directly needs administrator rights.")
        self.admin_btn.setVisible(not admin)

    def _pick_file(self):
        p, _ = QFileDialog.getOpenFileName(self, "Choose disk image", "", IMAGE_FILTER)
        if p:
            self.set_source(p)

    def set_source(self, s: str):
        if s and is_device_path(s):
            self.rb_dev.setChecked(True)
            self._device = s
        else:
            self.rb_file.setChecked(True)
            self.src_edit.setText(s)

    def source(self) -> str:
        if self.rb_dev.isChecked():
            it = self.dev_list.currentItem()
            return it.data(256) if it else getattr(self, "_device", "")
        return self.src_edit.text().strip()

    # ---- step 2
    def _step_options(self):
        w = page_widget()
        v = QVBoxLayout(w)
        c, cl = card()
        cl.addWidget(label("File types to recover", "h2"))
        g = QGridLayout()
        self.fmt_boxes = {}
        for i, f in enumerate(IMAGE_FORMATS):
            cb = QCheckBox(FORMAT_LABELS[f])
            cb.setChecked(True)
            self.fmt_boxes[f] = cb
            g.addWidget(cb, i // 2, i % 2)
        cl.addLayout(g)
        v.addWidget(c)
        c, cl = card()
        cl.addWidget(label("Save recovered files to", "h2"))
        cl.addWidget(label("Use a folder on a different drive from the one you are scanning, so recovered files "
                           "cannot overwrite deleted data.", "muted", wrap=True))
        row = QHBoxLayout()
        self.out_edit = QLineEdit()
        self.out_edit.setPlaceholderText("No folder chosen")
        b = QPushButton("Choose folder…")
        b.clicked.connect(self._pick_out)
        row.addWidget(self.out_edit, 1)
        row.addWidget(b)
        cl.addLayout(row)
        v.addWidget(c)
        v.addStretch()
        nav = QHBoxLayout()
        back = QPushButton("Back")
        back.clicked.connect(lambda: self._go(0))
        nav.addWidget(back)
        nav.addStretch()
        go = QPushButton("Start recovery")
        go.setObjectName("primary")
        go.clicked.connect(self.start)
        nav.addWidget(go)
        v.addLayout(nav)
        return w

    def _pick_out(self):
        p = QFileDialog.getExistingDirectory(self, "Folder for recovered files")
        if p:
            self.set_output(Path(p))

    def set_output(self, p: Path | None):
        self.out_edit.setText(str(p) if p else "")

    def set_formats(self, fmts: list[str]):
        for f, cb in self.fmt_boxes.items():
            cb.setChecked(f in fmts)

    def formats(self) -> list[str]:
        return [f for f, cb in self.fmt_boxes.items() if cb.isChecked()]

    def validate(self, upto: int = 2) -> str | None:
        src = self.source()
        if not src:
            return "Choose a disk image, evidence file or drive to scan."
        if not is_device_path(src) and not Path(src).is_file():
            return f"The file {src} does not exist."
        if upto < 1:
            return None
        if not self.out_edit.text().strip():
            return "Choose a folder for the recovered files."
        if not self.formats():
            return "Choose at least one file type."
        return output_conflict(src, Path(self.out_edit.text().strip()))

    def _next(self, step: int):
        err = self.validate(step - 1)
        if err:
            QMessageBox.information(self, "Not ready yet", err)
            return
        self._go(step)

    # ---- step 3
    def _step_run(self):
        w = page_widget()
        v = QVBoxLayout(w)
        c, cl = card()
        self.run_title = label("Scanning…", "h2")
        cl.addWidget(self.run_title)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        cl.addWidget(self.bar)
        self.stats = label("", "muted")
        cl.addWidget(self.stats)
        self.result_label = label("", "h2")
        cl.addWidget(self.result_label)
        row = QHBoxLayout()
        self.cancel_btn = QPushButton("Stop scan")
        self.cancel_btn.clicked.connect(self.cancel)
        row.addWidget(self.cancel_btn)
        self.examine_btn = QPushButton("Examine all recovered")
        self.examine_btn.setObjectName("primary")
        self.examine_btn.clicked.connect(self.examine_all)
        row.addWidget(self.examine_btn)
        self.open_btn = QPushButton("Open folder")
        self.open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.out_edit.text())))
        row.addWidget(self.open_btn)
        self.again_btn = QPushButton("New scan")
        self.again_btn.clicked.connect(lambda: self._go(0))
        row.addWidget(self.again_btn)
        row.addStretch()
        cl.addLayout(row)
        v.addWidget(c)
        self.grid = ThumbGrid()
        self.grid.itemDoubleClicked.connect(lambda it: self._open_in_examine(Path(it.data(0x0100))))
        v.addWidget(self.grid, 1)
        return w

    def _go(self, i: int):
        names = ["1&nbsp;&nbsp;Choose source", "2&nbsp;&nbsp;Choose file types", "3&nbsp;&nbsp;Recover"]
        self.steps.setText(("&nbsp;" * 8).join(f"<b>{n}</b>" if j == i else n for j, n in enumerate(names)))
        self.stack.setCurrentIndex(i)

    def start(self):
        err = self.validate()
        if err:
            QMessageBox.information(self, "Not ready yet", err)
            return
        src, out, fmts = self.source(), Path(self.out_edit.text().strip()), self.formats()
        self.found = []
        self.grid.clear()
        self.result_label.setText("")
        self.run_title.setText(f"Scanning {Path(src).name if not is_device_path(src) else src}…")
        for b, vis in ((self.cancel_btn, True), (self.examine_btn, False), (self.open_btn, False),
                       (self.again_btn, False)):
            b.setVisible(vis)
        self._go(2)
        self._t0 = time.monotonic()
        audit = self.services.audit

        def job(progress, cancel):
            s = open_source(src)
            try:
                return carve(s, out, formats=fmts, progress=progress, cancel=cancel, audit=audit)
            finally:
                s.close()

        self._task = Task(job, with_progress=True)
        self._task.signals.progress.connect(self._progress)
        self._task.signals.finished.connect(self._done)
        self._task.signals.failed.connect(self._failed)
        self.services.run(self._task)

    def _progress(self, done: float, total: float, n: int):
        frac = done / total if total else 1
        self.bar.setValue(int(frac * 1000))
        el = time.monotonic() - self._t0
        speed = done / el if el > 0 else 0
        eta = (total - done) / speed if speed else 0
        self.stats.setText(f"{_human(done)} of {_human(total)} scanned  ·  {n} files found  ·  "
                           f"{_human(speed)}/s  ·  about {int(eta // 60)} min {int(eta % 60)} s left")

    def cancel(self):
        if getattr(self, "_task", None):
            self._task.cancel.set()

    def _failed(self, msg):
        self.run_title.setText("Recovery stopped")
        self.result_label.setText(msg.split("\n\n")[0])
        self.cancel_btn.setVisible(False)
        self.again_btn.setVisible(True)

    def _done(self, found):
        self.found = found
        self.bar.setValue(1000)
        partial = sum(1 for f in found if not f.complete)
        cancelled = self._task.cancel.is_set()
        self.run_title.setText("Scan stopped" if cancelled else "Scan complete")
        self.result_label.setText(f"{len(found)} file{'s' if len(found) != 1 else ''} recovered ({partial} partial)")
        for f in found[:2000]:
            self.grid.add_file(f.path, f.path.name, not f.complete)
        self.cancel_btn.setVisible(False)
        for b in (self.examine_btn, self.open_btn, self.again_btn):
            b.setVisible(True)
        self.examine_btn.setEnabled(bool(found))
        self.finished.emit(found)

    def _open_in_examine(self, path: Path):
        self.window.show_page("Examine")
        self.window.examine_page.examine_path(path)

    def examine_all(self):
        paths = [f.path for f in self.found]
        self.examine_btn.setEnabled(False)
        self.run_title.setText(f"Examining {len(paths)} recovered files…")
        svc = self.services
        workdir, audit = svc.workdir, svc.audit

        def job(progress, cancel):
            out = []
            for i, p in enumerate(paths):
                if cancel.is_set():
                    break
                try:
                    out.append(examine(p, svc.exiftool, workdir, audit=audit))
                except Exception:  # skip unreadable recovered files, keep the rest
                    pass
                progress(i + 1, len(paths), len(out))
            return out

        t = Task(job, with_progress=True)
        t.signals.progress.connect(lambda a, b, n: self.bar.setValue(int(1000 * a / max(b, 1))))
        t.signals.finished.connect(self._examined)
        t.signals.failed.connect(self._examine_failed)
        self._task = t
        self.services.run(t)

    def _examine_failed(self, msg: str):
        self.run_title.setText("Examination stopped: " + msg.split("\n")[0])
        self.examine_btn.setEnabled(True)

    def _examined(self, results):
        for r in results:
            self.services.remember(r)
        flagged = sum(1 for r in results if r.attention_count)
        self.run_title.setText(f"{len(results)} files examined, {flagged} with findings that need attention")
        self.window.show_page("Cases" if self.services.case else "Reports")
