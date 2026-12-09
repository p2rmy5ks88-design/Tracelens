# SPDX-License-Identifier: GPL-3.0-or-later
"""Table model for batch examination results."""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor

from ...batch import BatchRow
from .. import theme

COLUMNS = ["", "File", "Type", "Device", "Original time", "Location", "Needs attention", "Strongest finding",
           "SHA-256"]


def _device(r) -> str:
    for f in r.findings:
        if f.check_id == "device" and f.title.startswith("Captured with "):
            return f.title[len("Captured with "):]
    return "—"


def _time(r) -> str:
    for f in r.findings:
        if f.check_id == "timestamps" and "original" in f.evidence:
            return f.evidence["original"].replace("T", " ")
    return "—"


class BatchModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self.rows: list[BatchRow] = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def headerData(self, s, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return COLUMNS[s]
        return None

    def clear(self):
        self.beginResetModel()
        self.rows = []
        self.endResetModel()

    def add_row(self, row: BatchRow):
        n = len(self.rows)
        self.beginInsertRows(QModelIndex(), n, n)
        self.rows.append(row)
        self.endInsertRows()

    def row_at(self, i: int) -> BatchRow:
        return self.rows[i]

    def _worst(self, r):
        return max(r.findings, key=lambda f: f.status.severity) if r.findings else None

    def values(self, row: BatchRow) -> list:
        r = row.result
        if r is None:
            return ["✕", row.path.name, row.path.suffix.lstrip(".").upper(), "—", "—", "—", None,
                    f"Could not examine: {row.error}", "—"]
        worst = self._worst(r)
        has_gps = any(f.check_id == "gps" and "lat" in f.evidence for f in r.findings)
        return [theme.STATUS_ICON[worst.status.value] if worst else "", r.item.path.name, r.item.detected_type.upper(),
                _device(r), _time(r), "Yes" if has_gps else "No", r.attention_count,
                worst.title if worst and worst.status.severity >= 1 else "—", r.item.hashes.sha256[:16] + "…"]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        vals = self.values(row)
        c = index.column()
        if role == Qt.DisplayRole:
            v = vals[c]
            return "" if v is None else str(v)
        if role == Qt.UserRole:  # sort / filter value
            return vals[c] if vals[c] is not None else -1
        if role == Qt.ForegroundRole and c in (0, 6, 7):
            if row.result is None:
                return QColor(theme.STATUS["MANIPULATION_INDICATED"])
            worst = self._worst(row.result)
            if worst and worst.status.severity >= 1:
                return QColor(theme.STATUS[worst.status.value])
        if role == Qt.ToolTipRole and c == 1:
            return str(row.path)
        return None


class BatchFilter(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.text = ""
        self.attention_only = False
        self.setSortRole(Qt.UserRole)

    def _refilter(self, apply):
        if hasattr(self, "beginFilterChange"):  # Qt 6.10+
            self.beginFilterChange()
            apply()
            self.endFilterChange()
        else:
            apply()
            self.invalidateFilter()

    def set_text(self, t: str):
        self._refilter(lambda: setattr(self, "text", t.lower()))

    def set_attention_only(self, on: bool):
        self._refilter(lambda: setattr(self, "attention_only", on))

    def filterAcceptsRow(self, r, parent):
        row = self.sourceModel().row_at(r)
        if self.attention_only and row.result is not None and row.result.attention_count == 0:
            return False
        if self.text:
            vals = " ".join(str(v) for v in self.sourceModel().values(row)).lower()
            return self.text in vals
        return True
