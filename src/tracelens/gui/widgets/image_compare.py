# SPDX-License-Identifier: GPL-3.0-or-later
"""Visual comparison: side by side, overlay with opacity, swipe divider, heat map. Shared zoom and pan."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QSlider, QVBoxLayout, QWidget

from .. import theme
from .common import label


class _Canvas(QWidget):
    def __init__(self):
        super().__init__()
        self.a: QPixmap | None = None
        self.b: QPixmap | None = None        # B warped into A's frame (same size as the compared region of A)
        self.heat: QPixmap | None = None
        self.mode = "side"
        self.alpha = 0.5
        self.swipe = 0.5
        self.zoom = 1.0
        self.offset = QPointF(0, 0)
        self._drag = None
        self.setMinimumHeight(360)
        self.setMouseTracking(True)

    def _fit(self, w, h) -> float:
        cols = 2 if self.mode == "side" else 1
        return min((self.width() / cols - 12) / max(w, 1), (self.height() - 12) / max(h, 1))

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.current().surface_alt))
        if not self.a:
            p.end()
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        w, h = self.a.width(), self.a.height()
        s = self._fit(w, h) * self.zoom
        dw, dh = w * s, h * s
        if self.mode == "side":
            half = self.width() / 2
            for i, pm in enumerate((self.a, self.b)):
                if pm is None:
                    continue
                x0 = i * half + (half - dw) / 2 + self.offset.x()
                y0 = (self.height() - dh) / 2 + self.offset.y()
                p.setClipRect(QRectF(i * half, 0, half, self.height()))
                p.drawPixmap(QRectF(x0, y0, dw, dh), pm, QRectF(pm.rect()))
            p.setClipping(False)
            p.setPen(QColor(theme.current().line))
            p.drawLine(int(half), 0, int(half), self.height())
        else:
            x0 = (self.width() - dw) / 2 + self.offset.x()
            y0 = (self.height() - dh) / 2 + self.offset.y()
            target = QRectF(x0, y0, dw, dh)
            if self.mode == "heatmap" and self.heat:
                p.drawPixmap(target, self.heat, QRectF(self.heat.rect()))
            else:
                p.drawPixmap(target, self.a, QRectF(self.a.rect()))
                if self.b is not None:
                    if self.mode == "overlay":
                        p.setOpacity(self.alpha)
                        p.drawPixmap(target, self.b, QRectF(self.b.rect()))
                        p.setOpacity(1)
                    elif self.mode == "swipe":
                        cut = x0 + dw * self.swipe
                        p.setClipRect(QRectF(cut, 0, self.width() - cut, self.height()))
                        p.drawPixmap(target, self.b, QRectF(self.b.rect()))
                        p.setClipping(False)
                        p.setPen(QColor(theme.ACCENT))
                        p.drawLine(int(cut), 0, int(cut), self.height())
        p.end()

    def wheelEvent(self, e):
        self.zoom = max(0.2, min(20.0, self.zoom * (1.15 if e.angleDelta().y() > 0 else 1 / 1.15)))
        self.update()

    def mousePressEvent(self, e):
        self._drag = e.position()

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons():
            self.offset += e.position() - self._drag
            self._drag = e.position()
            self.update()

    def mouseReleaseEvent(self, e):
        self._drag = None

    def mouseDoubleClickEvent(self, e):
        self.zoom, self.offset = 1.0, QPointF(0, 0)
        self.update()


class ImageCompare(QWidget):
    MODES = (("side", "Side by side"), ("overlay", "Overlay"), ("swipe", "Swipe"), ("heatmap", "Difference heat map"))

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 8, 0, 0)
        row = QHBoxLayout()
        self.group = QButtonGroup(self)
        self.buttons = {}
        for key, text in self.MODES:
            b = QPushButton(text)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.set_mode(k))
            self.group.addButton(b)
            self.buttons[key] = b
            row.addWidget(b)
        row.addSpacing(16)
        self.slider_label = label("", "muted")
        row.addWidget(self.slider_label)
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(0, 100)
        self.opacity.setValue(50)
        self.opacity.valueChanged.connect(self._opacity)
        self.swipe = QSlider(Qt.Horizontal)
        self.swipe.setRange(0, 100)
        self.swipe.setValue(50)
        self.swipe.valueChanged.connect(self._swipe)
        row.addWidget(self.opacity, 1)
        row.addWidget(self.swipe, 1)
        row.addWidget(label("Scroll to zoom, drag to pan, double-click to reset", "muted"))
        lay.addLayout(row)
        self.canvas = _Canvas()
        lay.addWidget(self.canvas, 1)
        self.set_mode("side")

    def set_images(self, a: QPixmap, b_aligned: QPixmap | None, heat: QPixmap | None):
        self.canvas.a, self.canvas.b, self.canvas.heat = a, b_aligned, heat
        self.buttons["heatmap"].setEnabled(heat is not None)
        self.canvas.update()

    def set_mode(self, mode: str):
        self.canvas.mode = mode
        self.buttons[mode].setChecked(True)
        self.opacity.setVisible(mode == "overlay")
        self.swipe.setVisible(mode == "swipe")
        self.slider_label.setText({"overlay": "B opacity", "swipe": "Divider"}.get(mode, ""))
        self.canvas.update()

    def _opacity(self, v):
        self.canvas.alpha = v / 100
        self.canvas.update()

    def _swipe(self, v):
        self.canvas.swipe = v / 100
        self.canvas.update()
