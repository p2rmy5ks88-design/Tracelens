# SPDX-License-Identifier: GPL-3.0-or-later
"""Grid of thumbnails of recovered files."""
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import QListView, QListWidget, QListWidgetItem


class ThumbGrid(QListWidget):
    def __init__(self):
        super().__init__()
        self.setViewMode(QListView.IconMode)
        self.setIconSize(QSize(96, 72))
        self.setGridSize(QSize(120, 104))
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Static)
        self.setUniformItemSizes(True)

    def add_file(self, path: Path, label: str, partial: bool = False):
        img = QImage(str(path))
        if img.isNull():
            pm = QPixmap(96, 72)
            pm.fill(Qt.gray)
        else:
            pm = QPixmap.fromImage(img.scaled(96, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        it = QListWidgetItem(QIcon(pm), label + (" (partial)" if partial else ""))
        it.setData(Qt.UserRole, str(path))
        it.setToolTip(str(path))
        self.addItem(it)
