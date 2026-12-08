# SPDX-License-Identifier: GPL-3.0-or-later
"""Hex view of the first 64 KB with JPEG markers highlighted."""
import re

from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import QPlainTextEdit

from .. import theme

LIMIT = 64 * 1024
MARKER = re.compile(r"\bFF (D8|D9|DA|DB|C[0-4]|E[0-9A-F]|FE)\b")


def hexdump(data: bytes) -> str:
    lines = []
    for off in range(0, len(data), 16):
        chunk = data[off:off + 16]
        hx = " ".join(f"{b:02X}" for b in chunk)
        asc = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"{off:08X}  {hx:<47}  {asc}")
    return "\n".join(lines)


class _Hl(QSyntaxHighlighter):
    def highlightBlock(self, text):
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(theme.ACCENT))
        fmt.setFontWeight(700)
        off = QTextCharFormat()
        off.setForeground(QColor(theme.current().muted))
        self.setFormat(0, 8, off)
        for m in MARKER.finditer(text[:58]):
            self.setFormat(m.start(), m.end() - m.start(), fmt)


class HexView(QPlainTextEdit):
    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setFont(theme.mono_font(9))
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self._hl = _Hl(self.document())

    def set_data(self, data: bytes, total: int):
        text = hexdump(data[:LIMIT])
        if total > LIMIT:
            text += f"\n\n… showing the first {LIMIT // 1024} KB of {total:,} bytes"
        self.setPlainText(text)
