# SPDX-License-Identifier: GPL-3.0-or-later
"""Design tokens and Qt style sheet for light and dark modes."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QPalette

ACCENT = "#3B6EF5"
STATUS = {"CONSISTENT": "#1F9D55", "NOTE": "#C98A04", "SUSPICIOUS": "#C98A04",
          "MANIPULATION_INDICATED": "#D64545", "NO_DATA": "#7A8394"}
STATUS_ICON = {"CONSISTENT": "✓", "NOTE": "i", "SUSPICIOUS": "!", "MANIPULATION_INDICATED": "✕", "NO_DATA": "–"}
SPACE = 8
RADIUS = 10


@dataclass(frozen=True)
class Tokens:
    name: str
    bg: str
    surface: str
    surface_alt: str
    ink: str
    muted: str
    line: str
    sidebar: str
    accent_soft: str


LIGHT = Tokens("light", "#F5F7FA", "#FFFFFF", "#EEF2F7", "#1B2230", "#5B6475", "#E1E6EE", "#EBEFF5", "#E3EAFE")
DARK = Tokens("dark", "#11151C", "#1A2029", "#222A35", "#E6E9EF", "#9AA3B2", "#2C3440", "#0D1117", "#1D2A4A")

_current = LIGHT


def current() -> Tokens:
    return _current


def system_is_dark() -> bool:
    try:
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except Exception:
        return False


def mono_font(size: int = 9) -> QFont:
    f = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    f.setPointSize(size)
    return f


def stylesheet(t: Tokens) -> str:
    return f"""
    QWidget {{ color: {t.ink}; font-size: 10pt; }}
    QMainWindow, #page {{ background: {t.bg}; }}
    #sidebar {{ background: {t.sidebar}; border-right: 1px solid {t.line}; }}
    #brand {{ font-size: 14pt; font-weight: 600; padding: 4px 6px 12px 6px; }}
    #navButton {{ text-align: left; padding: 9px 12px; border: none; border-radius: 8px; background: transparent;
                  color: {t.muted}; font-size: 10.5pt; }}
    #navButton:hover {{ background: {t.surface_alt}; color: {t.ink}; }}
    #navButton:checked {{ background: {t.accent_soft}; color: {ACCENT}; font-weight: 600; }}
    #card {{ background: {t.surface}; border: 1px solid {t.line}; border-radius: {RADIUS}px; }}
    #title {{ font-size: 18pt; font-weight: 600; }}
    #h2 {{ font-size: 13pt; font-weight: 600; }}
    #muted {{ color: {t.muted}; }}
    #dropZone {{ background: {t.surface}; border: 2px dashed {t.line}; border-radius: 14px; }}
    #dropZone[hover="true"] {{ border-color: {ACCENT}; background: {t.accent_soft}; }}
    QPushButton {{ background: {t.surface}; border: 1px solid {t.line}; border-radius: 8px; padding: 7px 14px; }}
    QPushButton:hover {{ border-color: {ACCENT}; }}
    QPushButton:focus {{ border: 2px solid {ACCENT}; }}
    QPushButton#primary {{ background: {ACCENT}; color: white; border: none; font-weight: 600; }}
    QPushButton#primary:disabled {{ background: {t.line}; color: {t.muted}; }}
    QPushButton::menu-indicator {{ subcontrol-position: right center; right: 8px; }}
    QTabWidget::pane {{ border: none; }}
    QTabBar::tab {{ background: transparent; padding: 8px 14px; color: {t.muted}; border: none;
                    border-bottom: 2px solid transparent; }}
    QTabBar::tab:selected {{ color: {t.ink}; border-bottom: 2px solid {ACCENT}; font-weight: 600; }}
    QTabBar::tab:hover {{ color: {t.ink}; }}
    QLineEdit, QComboBox, QSpinBox {{ background: {t.surface}; border: 1px solid {t.line}; border-radius: 8px;
                                       padding: 6px 8px; }}
    QLineEdit:focus, QComboBox:focus {{ border: 2px solid {ACCENT}; }}
    QTableView, QTableWidget, QListWidget, QPlainTextEdit, QTextBrowser {{ background: {t.surface};
        border: 1px solid {t.line}; border-radius: 8px; gridline-color: {t.line};
        selection-background-color: {t.accent_soft}; selection-color: {t.ink}; alternate-background-color: {t.surface_alt}; }}
    QHeaderView::section {{ background: {t.surface_alt}; border: none; border-bottom: 1px solid {t.line};
                            padding: 6px; font-weight: 600; color: {t.muted}; }}
    QScrollArea {{ border: none; background: transparent; }}
    QProgressBar {{ background: {t.surface_alt}; border: none; border-radius: 6px; height: 12px; text-align: center; }}
    QProgressBar::chunk {{ background: {ACCENT}; border-radius: 6px; }}
    #findingRow {{ background: {t.surface}; border: 1px solid {t.line}; border-radius: {RADIUS}px; }}
    #findingRow:hover {{ border-color: {t.muted}; }}
    #chip {{ border-radius: 9px; padding: 2px 8px; font-size: 8.5pt; background: {t.surface_alt}; color: {t.muted}; }}
    QCheckBox::indicator {{ width: 16px; height: 16px; }}
    QToolTip {{ background: {t.surface}; color: {t.ink}; border: 1px solid {t.line}; }}
    """


def apply(app, mode: str = "system") -> Tokens:
    """mode: system | light | dark"""
    global _current
    dark = system_is_dark() if mode == "system" else mode == "dark"
    _current = DARK if dark else LIGHT
    app.setStyle("Fusion")
    pal = QPalette()
    t = _current
    for role, col in ((QPalette.Window, t.bg), (QPalette.Base, t.surface), (QPalette.AlternateBase, t.surface_alt),
                      (QPalette.Text, t.ink), (QPalette.WindowText, t.ink), (QPalette.Button, t.surface),
                      (QPalette.ButtonText, t.ink), (QPalette.Highlight, ACCENT),
                      (QPalette.HighlightedText, "#FFFFFF"), (QPalette.PlaceholderText, t.muted)):
        pal.setColor(role, QColor(col))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet(t))
    return t
