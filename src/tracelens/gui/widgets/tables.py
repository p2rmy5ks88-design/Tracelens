# SPDX-License-Identifier: GPL-3.0-or-later
from PySide6.QtWidgets import QAbstractItemView, QTableWidget, QTableWidgetItem


def simple_table(headers: list[str], rows: list[list], stretch_last: bool = True) -> QTableWidget:
    t = QTableWidget(len(rows), len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().hide()
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setAlternatingRowColors(True)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            t.setItem(i, j, QTableWidgetItem("" if v is None else str(v)))
    t.resizeColumnsToContents()
    t.horizontalHeader().setStretchLastSection(stretch_last)
    return t
