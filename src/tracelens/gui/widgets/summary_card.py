# SPDX-License-Identifier: GPL-3.0-or-later
"""Evidence header: preview, file name, device and time, hash, attention line, status bar."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ...core.models import ExamResult
from .. import theme
from .common import label
from .status_bar import StatusBar


def _device(r: ExamResult) -> str:
    for f in r.findings:
        if f.check_id == "device" and f.title.startswith("Captured with "):
            return f.title[len("Captured with "):]
    return "Unknown device"


def _time(r: ExamResult) -> str:
    for f in r.findings:
        if f.check_id == "timestamps" and "original" in f.evidence:
            return f.evidence["original"].replace("T", " ")
    return "capture time not recorded"


class SummaryCard(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(18)
        self.preview = QLabel()
        self.preview.setFixedSize(150, 112)
        self.preview.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.preview)
        col = QVBoxLayout()
        col.setSpacing(4)
        self.name_label = label("", "title")
        self.device_label = label("", select=True)
        self.sha_label = label("", "muted", select=True)
        self.sha_label.setFont(theme.mono_font(9))
        self.attention_label = label("", "h2")
        self.bar = StatusBar()
        self.copy_btn = QPushButton("Copy SHA-256")
        self.copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(self._sha))
        col.addWidget(self.name_label)
        col.addWidget(self.device_label)
        row = QHBoxLayout()
        row.addWidget(self.sha_label)
        row.addStretch()
        row.addWidget(self.copy_btn)
        col.addLayout(row)
        col.addSpacing(6)
        col.addWidget(self.attention_label)
        col.addWidget(self.bar)
        lay.addLayout(col, 1)
        self._sha = ""

    def set_result(self, r: ExamResult, image=None, verified: bool = True):
        self._sha = r.item.hashes.sha256
        self.name_label.setText(r.item.path.name)
        self.device_label.setText(f"{_device(r)}  ·  {_time(r)}  ·  {r.item.detected_type.upper()}, "
                                  f"{r.item.size:,} bytes")
        self.sha_label.setText(f"SHA-256 {self._sha[:16]}…{self._sha[-8:]}   "
                               + ("✓ verified" if verified else "✕ changed since intake"))
        n = r.attention_count
        self.attention_label.setText(f"⚠ {n} finding{'s need' if n != 1 else ' needs'} attention" if n
                                     else "✓ No findings need attention")
        counts: dict[str, int] = {}
        for f in r.findings:
            counts[f.status.value] = counts.get(f.status.value, 0) + 1
        self.bar.set_counts(counts)
        if image is not None:
            pm = QPixmap.fromImage(image).scaled(self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.preview.setPixmap(pm)
        else:
            self.preview.setText(r.item.detected_type.upper())
