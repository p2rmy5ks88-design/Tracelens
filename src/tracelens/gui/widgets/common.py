# SPDX-License-Identifier: GPL-3.0-or-later
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget


def label(text: str = "", obj: str | None = None, wrap: bool = False, select: bool = False) -> QLabel:
    l = QLabel(text)
    if obj:
        l.setObjectName(obj)
    l.setWordWrap(wrap)
    if select:
        from PySide6.QtCore import Qt
        l.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return l


def card(margins: int = 16, spacing: int = 8) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(margins, margins, margins, margins)
    lay.setSpacing(spacing)
    return f, lay


def page_widget() -> QWidget:
    w = QWidget()
    w.setObjectName("page")
    return w
