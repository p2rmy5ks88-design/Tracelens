# SPDX-License-Identifier: GPL-3.0-or-later
"""Lazily paged table of Photos.sqlite assets (keeps only short display rows, never one widget per asset)."""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor

from .. import theme

COLUMNS = ["File name", "Kind", "Date created (UTC)", "Imported by", "Location", "Recently deleted", "Hidden", "In extraction",
           "Directory"]
PAGE = 500


def _row(a, status: str) -> tuple:
    return (a.pk, a.filename or "not recorded", a.kind, a.date_created.strftime("%Y-%m-%d %H:%M:%S") if a.date_created
            else "not recorded", a.imported_by, "Yes" if a.lat is not None else "No",
            "Yes" if a.trashed.lower().startswith("asset in trash") else "No",
            "Yes" if a.hidden else "No", status, a.directory or "")


class AssetModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self.lib = None
        self.where: dict | None = None
        self.status_by_pk: dict[int, str] = {}
        self.rows: list[tuple] = []
        self.total = 0

    def set_library(self, lib, status_by_pk: dict[int, str], where: dict | None = None):
        self.beginResetModel()
        self.lib, self.status_by_pk, self.where = lib, status_by_pk, where
        self.rows = []
        self.total = lib.count(where) if lib else 0
        self.endResetModel()
        if self.total:
            self.fetchMore()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def headerData(self, s, o, role=Qt.DisplayRole):
        return COLUMNS[s] if o == Qt.Horizontal and role == Qt.DisplayRole else None

    def canFetchMore(self, parent=QModelIndex()):
        return not parent.isValid() and len(self.rows) < self.total

    def fetchMore(self, parent=QModelIndex()):
        if not self.lib:
            return
        batch = self.lib.assets(offset=len(self.rows), limit=PAGE, where=self.where)
        if not batch:
            self.total = len(self.rows)
            return
        n = len(self.rows)
        self.beginInsertRows(QModelIndex(), n, n + len(batch) - 1)
        self.rows += [_row(a, self.status_by_pk.get(a.pk, "unknown")) for a in batch]
        self.endInsertRows()

    def pk_at(self, i: int) -> int:
        return self.rows[i][0]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        r = self.rows[index.row()]
        if role == Qt.DisplayRole:
            v = r[index.column() + 1]
            return {"present": "Yes", "missing": "Not in this extraction"}.get(v, v) if index.column() == 7 else v
        if role == Qt.ForegroundRole and index.column() == 7 and r[8] == "missing":
            return QColor(theme.STATUS["NOTE"])
        return None
