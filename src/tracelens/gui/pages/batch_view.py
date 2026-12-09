# SPDX-License-Identifier: GPL-3.0-or-later
"""Batch examination view: one row per file, filled in as each file finishes."""
from __future__ import annotations

import csv
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFileDialog, QHBoxLayout, QLineEdit, QMenu,
                               QMessageBox, QProgressBar, QPushButton, QTableView, QVBoxLayout, QWidget)

from ...batch import expand_inputs, run_batch
from ..models.batch_model import BatchFilter, BatchModel
from ..report_export import export_with_dialog
from ..widgets.common import label


class _Signals(QObject):
    row = Signal(object)
    done = Signal(int)


class _BatchJob(QRunnable):
    def __init__(self, services, files):
        super().__init__()
        self.services, self.files = services, files
        self.signals = _Signals()
        self.cancel = threading.Event()
        self.done = False
        self.setAutoDelete(False)

    def run(self):
        s = self.services
        n = 0
        try:
            for row in run_batch(self.files, s.exiftool, s.workdir, audit=s.audit, case=s.case, cancel=self.cancel):
                n += 1
                if row.result is not None and s.case is None:
                    s.session_results.append(row.result)
                self.signals.row.emit(row)
        finally:
            self.done = True
            self.signals.done.emit(n)


class BatchView(QWidget):
    finished = Signal(int)
    open_result = Signal(object)
    compare_requested = Signal(object, object)
    find_source_requested = Signal(object, object)

    def __init__(self, services):
        super().__init__()
        self.services = services
        self.total = 0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        self.title = label("", "h2")
        head.addWidget(self.title)
        head.addStretch()
        self.cancel_btn = QPushButton("Stop")
        self.cancel_btn.clicked.connect(self.stop)
        head.addWidget(self.cancel_btn)
        lay.addLayout(head)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        lay.addWidget(self.bar)
        tools = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter by name, device, finding…")
        tools.addWidget(self.search, 1)
        self.attention_only = QCheckBox("Only files needing attention")
        tools.addWidget(self.attention_only)
        self.compare_btn = QPushButton("Compare selected")
        self.compare_btn.clicked.connect(self._compare)
        self.source_btn = QPushButton("Find source of selected")
        self.source_btn.clicked.connect(self._find_source)
        csv_btn = QPushButton("Export CSV…")
        csv_btn.clicked.connect(self._export_csv)
        rep = QPushButton("Export report")
        rep.setObjectName("primary")
        m = QMenu(rep)
        m.addAction("PDF report…", lambda: self._report("pdf"))
        m.addAction("Word report (.docx)…", lambda: self._report("docx"))
        rep.setMenu(m)
        for b in (self.compare_btn, self.source_btn, csv_btn, rep):
            tools.addWidget(b)
        lay.addLayout(tools)
        self.model = BatchModel()
        self.proxy = BatchFilter()
        self.proxy.setSourceModel(self.model)
        self.search.textChanged.connect(self.proxy.set_text)
        self.attention_only.toggled.connect(self.proxy.set_attention_only)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.doubleClicked.connect(lambda idx: self.open_row(self.proxy.mapToSource(idx).row()))
        lay.addWidget(self.table, 1)
        self._job = None

    def start(self, paths: list[Path]):
        files = expand_inputs(paths)
        self.model.clear()
        self.total = len(files)
        self.bar.setRange(0, max(1, self.total))
        self.bar.setValue(0)
        self.title.setText(f"Examining {self.total} files…")
        self.cancel_btn.setVisible(True)
        job = _BatchJob(self.services, files)
        job.signals.row.connect(self._row)
        job.signals.done.connect(self._done)
        self._job = job
        self.services.run(job)

    def _row(self, row):
        self.model.add_row(row)
        self.bar.setValue(self.model.rowCount())
        self.title.setText(f"Examining {self.model.rowCount()} of {self.total} files…")
        if self.model.rowCount() == 1:
            self.table.resizeColumnsToContents()

    def _done(self, n: int):
        flagged = sum(1 for r in self.model.rows if r.result is None or r.result.attention_count)
        self.title.setText(f"{n} files examined, {flagged} need attention")
        self.cancel_btn.setVisible(False)
        self.table.resizeColumnsToContents()
        self.finished.emit(n)

    def stop(self):
        if self._job:
            self._job.cancel.set()

    def open_row(self, i: int):
        row = self.model.row_at(i)
        if row.result is not None:
            self.open_result.emit(row.result)

    def selected_rows(self):
        return [self.model.row_at(self.proxy.mapToSource(i).row())
                for i in self.table.selectionModel().selectedRows()]

    def _compare(self):
        sel = [r for r in self.selected_rows() if r.result]
        if len(sel) != 2:
            QMessageBox.information(self, "Select two files", "Select exactly two files to compare.")
            return
        self.compare_requested.emit(sel[0].path, sel[1].path)

    def _find_source(self):
        sel = [r for r in self.selected_rows() if r.result]
        if len(sel) != 1:
            QMessageBox.information(self, "Select one file", "Select the one image whose source you want to find.")
            return
        pool = [r.path for r in self.model.rows if r.result and r.path != sel[0].path]
        self.find_source_requested.emit(sel[0].path, pool)

    def _export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export batch", "batch.csv", "CSV (*.csv)")
        if path:
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["path"] + self.model_columns()[1:])
                for row in self.model.rows:
                    w.writerow([str(row.path)] + [("" if v is None else v) for v in self.model.values(row)[1:]])

    @staticmethod
    def model_columns():
        from ..models.batch_model import COLUMNS
        return COLUMNS

    def _report(self, fmt: str):
        sel = [r.result for r in self.selected_rows() if r.result] or [r.result for r in self.model.rows if r.result]
        export_with_dialog(self, self.services, sel, fmt)
