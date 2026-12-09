# SPDX-License-Identifier: GPL-3.0-or-later
"""Searchable, grouped table of every metadata tag, with CSV export."""
import csv

from PySide6.QtCore import QSortFilterProxyModel, Qt
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLineEdit, QPushButton, QTableView, QVBoxLayout, QWidget

from .common import label


class MetadataTable(QWidget):
    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 0)
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter tags and values…")
        self.search.textChanged.connect(self.set_filter)
        row.addWidget(self.search, 1)
        self.count = label("", "muted")
        row.addWidget(self.count)
        exp = QPushButton("Export CSV…")
        exp.clicked.connect(self._export)
        row.addWidget(exp)
        lay.addLayout(row)
        self.model = QStandardItemModel(0, 4)
        self.model.setHorizontalHeaderLabels(["Group", "Tag", "Value", "Raw value"])
        self.proxy = QSortFilterProxyModel()
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.view = QTableView()
        self.view.setModel(self.proxy)
        self.view.setSortingEnabled(True)
        self.view.setAlternatingRowColors(True)
        self.view.verticalHeader().hide()
        self.view.setWordWrap(False)
        self.view.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.view)

    def set_metadata(self, raw: dict, text: dict | None = None):
        text = text or {}
        self.model.removeRows(0, self.model.rowCount())
        for k in sorted(raw):
            if ":" not in k:
                continue
            g, t = k.split(":", 1)
            v = raw[k]
            shown = text.get(k, v)
            items = [QStandardItem(str(x)[:2000]) for x in (g, t, shown, v)]
            for it in items:
                it.setEditable(False)
            self.model.appendRow(items)
        self.view.resizeColumnsToContents()
        self.view.setColumnWidth(2, 360)
        self._update_count()

    def set_filter(self, text: str):
        if self.search.text() != text:
            self.search.setText(text)
        self.proxy.setFilterFixedString(text)
        self._update_count()

    def _update_count(self):
        self.count.setText(f"{self.proxy.rowCount()} of {self.model.rowCount()} tags")

    def visible_rows(self) -> int:
        return self.proxy.rowCount()

    def row_values(self, i: int) -> list[str]:
        return [str(self.proxy.index(i, c).data()) for c in range(4)]

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export metadata", "metadata.csv", "CSV (*.csv)")
        if path:
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["Group", "Tag", "Value", "Raw value"])
                for i in range(self.proxy.rowCount()):
                    w.writerow(self.row_values(i))
