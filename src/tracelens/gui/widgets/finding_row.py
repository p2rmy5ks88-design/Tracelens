# SPDX-License-Identifier: GPL-3.0-or-later
"""Expandable finding: status icon, title, strength chip; expands to summary, explanation, evidence, figure."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from ...core.models import Finding
from .. import theme
from .common import label


class FindingRow(QFrame):
    def __init__(self, finding: Finding, expanded: bool = False):
        super().__init__()
        self.finding = finding
        self.setObjectName("findingRow")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        head = QHBoxLayout()
        col = theme.STATUS[finding.status.value]
        icon = QLabel(theme.STATUS_ICON[finding.status.value])
        icon.setFixedSize(24, 24)
        icon.setAlignment(Qt.AlignCenter)
        icon.setStyleSheet(f"background:{col}; color:white; border-radius:12px; font-weight:700;")
        icon.setToolTip(finding.status.label)
        head.addWidget(icon)
        t = label(finding.title)
        t.setStyleSheet("font-weight:600;")
        head.addWidget(t, 1)
        st = label(f"{finding.status.label} · {finding.strength.value.title()}", "chip")
        head.addWidget(st)
        self.toggle = QToolButton()
        self.toggle.setText("›")
        self.toggle.setAutoRaise(True)
        self.toggle.setAccessibleName("Show details")
        self.toggle.clicked.connect(lambda: self.set_expanded(not self.body.isVisible()))
        head.addWidget(self.toggle)
        lay.addLayout(head)
        self.body = QWidget()
        b = QVBoxLayout(self.body)
        b.setContentsMargins(34, 6, 0, 2)
        b.addWidget(label(finding.summary, wrap=True, select=True))
        if finding.details and not finding.details.startswith("Traceback"):
            b.addWidget(label(finding.details, "muted", wrap=True, select=True))
        ev = {k: v for k, v in finding.evidence.items() if k not in ("timeline", "figure", "hits")
              and v not in (None, "", [])}
        if ev:
            g = QGridLayout()
            g.setHorizontalSpacing(16)
            for i, (k, v) in enumerate(ev.items()):
                g.addWidget(label(k.replace("_", " "), "muted"), i, 0, Qt.AlignTop)
                vl = label("\n".join(map(str, v)) if isinstance(v, (list, tuple)) else str(v), wrap=True, select=True)
                g.addWidget(vl, i, 1)
            g.setColumnStretch(1, 1)
            b.addLayout(g)
        fig = finding.evidence.get("figure")
        if fig and Path(fig).exists():
            pl = QLabel()
            pl.setPixmap(QPixmap(fig).scaledToHeight(220, Qt.SmoothTransformation))
            b.addWidget(pl)
        lay.addWidget(self.body)
        self.set_expanded(expanded)

    def mousePressEvent(self, e):
        if e.position().y() < 44:
            self.set_expanded(not self.body.isVisible())
        super().mousePressEvent(e)

    def set_expanded(self, on: bool):
        self.body.setVisible(on)
        self.toggle.setText("⌄" if on else "›")
