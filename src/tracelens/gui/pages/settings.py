# SPDX-License-Identifier: GPL-3.0-or-later
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QFormLayout, QLineEdit, QVBoxLayout, QWidget

from ... import __version__
from .. import theme
from ..widgets.common import card, label


class SettingsPage(QWidget):
    def __init__(self, services, window):
        super().__init__()
        self.services = services
        s = services
        self.setObjectName("page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.addWidget(label("Settings", "title"))
        c, cl = card()
        f = QFormLayout()
        self.theme = QComboBox()
        self.theme.addItems(["System", "Light", "Dark"])
        self.theme.setCurrentText((s.setting("theme", "system") or "system").title())
        self.theme.currentTextChanged.connect(self._theme)
        f.addRow("Appearance", self.theme)
        self.online_map = QCheckBox("Allow opening locations in an online map (OpenStreetMap)")
        self.online_map.setChecked(s.setting("online_map", False))
        self.online_map.toggled.connect(lambda v: s.settings.setValue("online_map", v))
        f.addRow("Online map", self.online_map)
        self.examiner = QLineEdit(s.setting("examiner", ""))
        self.examiner.textChanged.connect(lambda v: s.settings.setValue("examiner", v))
        f.addRow("Default examiner", self.examiner)
        self.org = QLineEdit(s.setting("organisation", ""))
        self.org.textChanged.connect(lambda v: s.settings.setValue("organisation", v))
        f.addRow("Organisation", self.org)
        cl.addLayout(f)
        lay.addWidget(c)
        c, cl = card()
        cl.addWidget(label("About this installation", "h2"))
        cl.addWidget(label(f"TraceLens {__version__}   ·   ExifTool {s.exiftool.version}", select=True))
        cl.addWidget(label("TraceLens works offline. Evidence never leaves this computer; the online map is the only "
                           "feature that connects to the internet, and only when allowed above.", "muted", wrap=True))
        lay.addWidget(c)
        lay.addStretch()

    def _theme(self, text: str):
        self.services.settings.setValue("theme", text.lower())
        app = QApplication.instance()
        if app:
            theme.apply(app, text.lower())
