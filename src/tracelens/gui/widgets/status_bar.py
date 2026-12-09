# SPDX-License-Identifier: GPL-3.0-or-later
"""Segmented bar: share of findings per status — the at-a-glance element of the evidence header."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QSizePolicy, QWidget

from .. import theme

ORDER = ["MANIPULATION_INDICATED", "SUSPICIOUS", "NOTE", "CONSISTENT", "NO_DATA"]


class StatusBar(QWidget):
    def __init__(self):
        super().__init__()
        self.counts: dict[str, int] = {}
        self.setFixedHeight(10)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_counts(self, counts: dict[str, int]):
        self.counts = counts
        self.setToolTip("\n".join(f"{c} {s.replace('_', ' ').lower()}" for s, c in counts.items() if c))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(r, 5, 5)
        p.setClipPath(clip)
        p.fillRect(r, QColor(theme.current().surface_alt))
        total = sum(self.counts.values())
        x = r.left()
        for s in ORDER:
            n = self.counts.get(s, 0)
            if not n or not total:
                continue
            w = r.width() * n / total
            p.fillRect(QRectF(x, r.top(), w - 2, r.height()), QColor(theme.STATUS[s]))
            x += w
        p.end()
