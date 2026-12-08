# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QPushButton, QVBoxLayout

from .common import label

FILTER = ("Images (*.jpg *.jpeg *.jpe *.png *.gif *.bmp *.tif *.tiff *.webp *.heic *.heif *.avif *.dng *.cr2 "
          "*.cr3 *.nef *.arw *.orf *.rw2 *.raf *.mp4 *.mov);;All files (*)")


class DropZone(QFrame):
    files_dropped = Signal(list)

    def __init__(self, compact: bool = False):
        super().__init__()
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18 if compact else 48, 24, 18 if compact else 48)
        lay.setAlignment(Qt.AlignCenter)
        self.title = label("Drop an image here to examine it" if not compact else "Drop another file to examine it",
                           "h2" if not compact else None)
        self.title.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.title)
        if not compact:
            sub = label("The original is opened read-only and is never changed. Nothing leaves this computer.", "muted")
            sub.setAlignment(Qt.AlignCenter)
            lay.addWidget(sub)
        row = QHBoxLayout()
        row.setAlignment(Qt.AlignCenter)
        self.open_btn = QPushButton("Open file…")
        self.open_btn.setObjectName("primary" if not compact else "")
        self.open_btn.clicked.connect(self._open)
        row.addWidget(self.open_btn)
        lay.addLayout(row)

    def _open(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Open evidence file", "", FILTER)
        if files:
            self.files_dropped.emit([Path(f) for f in files])

    def _hover(self, on: bool):
        self.setProperty("hover", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._hover(True)

    def dragLeaveEvent(self, e):
        self._hover(False)

    def dropEvent(self, e):
        self._hover(False)
        paths = [Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        paths = [p for p in paths if p.is_file()]
        if paths:
            self.files_dropped.emit(paths)
