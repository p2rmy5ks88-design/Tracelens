# SPDX-License-Identifier: GPL-3.0-or-later
"""Cases: create or open a case folder; list its examined items."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from ...cli import IMAGE_EXT
from ...core.case import Case
from ...examine import examine
from ..workers import Task
from ..dialogs.compare import CompareDialog
from ..widgets.common import label


class NewCaseDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("New case")
        f = QFormLayout(self)
        self.number = QLineEdit()
        self.examiner = QLineEdit()
        self.folder = QLineEdit()
        pick = QPushButton("Choose…")
        pick.clicked.connect(self._pick)
        row = QHBoxLayout()
        row.addWidget(self.folder)
        row.addWidget(pick)
        f.addRow("Case number", self.number)
        f.addRow("Examiner", self.examiner)
        f.addRow("Case folder", row)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        ok = bb.addButton("Create case", QDialogButtonBox.AcceptRole)
        ok.setObjectName("primary")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _pick(self):
        p = QFileDialog.getExistingDirectory(self, "Folder for the case (an empty folder is best)")
        if p:
            self.folder.setText(p)


class CasesPage(QWidget):
    batch_done = Signal(int)
    COLS = ["File", "Needs attention", "Device", "Type", "SHA-256", "Examined path"]

    def __init__(self, services, window):
        super().__init__()
        self.services, self.window = services, window
        self.setObjectName("page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        top = QHBoxLayout()
        self.title = label("Cases", "title")
        top.addWidget(self.title)
        top.addStretch()
        for text, fn, primary in (("New case…", self._new, True), ("Open case…", self._open, False),
                                  ("Close case", self._close, False)):
            b = QPushButton(text)
            if primary:
                b.setObjectName("primary")
            b.clicked.connect(fn)
            top.addWidget(b)
        lay.addLayout(top)
        self.info = label("", "muted", wrap=True)
        lay.addWidget(self.info)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.doubleClicked.connect(self._open_item)
        lay.addWidget(self.table, 1)
        bottom = QHBoxLayout()
        self.batch_btn = QPushButton("Examine a folder…")
        self.batch_btn.clicked.connect(self._pick_folder)
        bottom.addWidget(self.batch_btn)
        self.batch_status = label("", "muted")
        cmp = QPushButton("Compare two selected files")
        cmp.clicked.connect(self._compare)
        bottom.addWidget(cmp)
        bottom.addWidget(self.batch_status)
        bottom.addStretch()
        lay.addLayout(bottom)
        services.case_changed.connect(lambda _: self.refresh())
        self.refresh()

    def create_case(self, folder: Path, number: str, examiner: str) -> Case:
        c = Case.create(Path(folder), number, examiner)
        self.services.set_case(c)
        return c

    def _new(self):
        d = NewCaseDialog(self)
        if d.exec():
            if not d.folder.text():
                QMessageBox.information(self, "No folder", "Choose a folder for the case.")
                return
            try:
                self.create_case(Path(d.folder.text()), d.number.text(), d.examiner.text())
            except FileExistsError as e:
                QMessageBox.warning(self, "Case exists", str(e))

    def _open(self):
        p = QFileDialog.getExistingDirectory(self, "Open case folder")
        if not p:
            return
        if not Case.is_case(Path(p)):
            QMessageBox.information(self, "Not a case folder", "That folder does not contain a TraceLens case.")
            return
        self.services.set_case(Case.open(Path(p)))

    def _close(self):
        self.services.set_case(None)

    def refresh(self):
        c = self.services.case
        if c:
            self.title.setText(f"Case {c.case_number or c.folder.name}")
            self.info.setText(f"Examiner: {c.examiner or '—'}   ·   Folder: {c.folder}   ·   Every examination is "
                              "saved to this case and written to its audit log.")
        else:
            self.title.setText("Cases")
            self.info.setText("No case is open. Files you examine are kept for this session only. Create a case to "
                              "keep results, derived files and an audit log together in one folder.")
        rs = self.services.results()
        self._results = rs
        self.table.setRowCount(len(rs))
        for i, r in enumerate(rs):
            dev = next((f.title[len("Captured with "):] for f in r.findings if f.title.startswith("Captured with ")),
                       "—")
            vals = [r.item.path.name, str(r.attention_count), dev, r.item.detected_type.upper(),
                    r.item.hashes.sha256[:16] + "…", str(r.item.path)]
            for j, v in enumerate(vals):
                self.table.setItem(i, j, QTableWidgetItem(v))
        self.table.resizeColumnsToContents()

    def showEvent(self, e):
        self.refresh()
        super().showEvent(e)

    def _selected(self):
        return [self._results[i.row()] for i in self.table.selectionModel().selectedRows()]

    def _open_item(self, idx):
        r = self._results[idx.row()]
        self.window.show_page("Examine")
        self.window.examine_page.examine_path(r.item.path)

    def _pick_folder(self):
        p = QFileDialog.getExistingDirectory(self, "Folder of images to examine")
        if p:
            self.examine_folder(Path(p))

    def examine_folder(self, folder: Path):
        files = sorted(p for p in Path(folder).rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXT)
        if not files:
            self.batch_status.setText("No image files found in that folder.")
            self.batch_done.emit(0)
            return
        self.batch_btn.setEnabled(False)
        s = self.services
        workdir, audit = s.workdir, s.audit

        def job(progress, cancel):
            out = []
            for i, p in enumerate(files):
                if cancel.is_set():
                    break
                try:
                    out.append(examine(p, s.exiftool, workdir, audit=audit))
                except Exception:  # skip unreadable files, keep the rest
                    pass
                progress(i + 1, len(files), len(out))
            return out

        t = Task(job, with_progress=True)
        t.signals.progress.connect(lambda a, b, n: self.batch_status.setText(f"Examining {int(a)} of {int(b)}…"))
        t.signals.finished.connect(self._batch_finished)
        t.signals.failed.connect(lambda m: (self.batch_status.setText(m.split("\n")[0]), self.batch_btn.setEnabled(True)))
        self._batch_task = t
        s.run(t)

    def _batch_finished(self, results):
        for r in results:
            self.services.remember(r)
        flagged = sum(1 for r in results if r.attention_count)
        self.batch_status.setText(f"{len(results)} files examined, {flagged} with findings that need attention")
        self.batch_btn.setEnabled(True)
        self.refresh()
        self.batch_done.emit(len(results))

    def _compare(self):
        sel = self._selected()
        if len(sel) != 2:
            QMessageBox.information(self, "Select two files", "Select exactly two files to compare (Ctrl/Cmd-click).")
            return
        CompareDialog(self, self.services, sel[0].item.path, sel[1].item.path).exec()
