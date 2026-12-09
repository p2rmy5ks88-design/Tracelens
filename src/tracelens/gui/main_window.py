# SPDX-License-Identifier: GPL-3.0-or-later
"""Main window: sidebar navigation and page stack."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QMainWindow, QMessageBox, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from .. import __version__
from .pages.examine import ExaminePage
from .services import Services
from .widgets.common import label


class MainWindow(QMainWindow):
    def __init__(self, workdir: Path | None = None):
        super().__init__()
        self.setWindowTitle("TraceLens")
        self.services = Services(workdir)
        self.services.start()
        root = QWidget()
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(200)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(12, 16, 12, 16)
        sv.setSpacing(2)
        sv.addWidget(label("TraceLens", "brand"))
        self.stack = QStackedWidget()
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.examine_page = ExaminePage(self.services)
        self.pages = {"Examine": self.examine_page}
        self._extra_pages()
        for i, (name, page) in enumerate(self.pages.items()):
            if name == "Settings":
                sv.addStretch()
            b = QPushButton(name)
            b.setObjectName("navButton")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, i=i: self.stack.setCurrentIndex(i))
            self.group.addButton(b, i)
            sv.addWidget(b)
            self.stack.addWidget(page)
        if "Settings" not in self.pages:
            sv.addStretch()
        about = QPushButton("About")
        about.setObjectName("navButton")
        about.clicked.connect(self.about)
        sv.addWidget(about)
        self.case_label = label("No case open", "muted", wrap=True)
        self.case_label.setContentsMargins(12, 6, 0, 0)
        sv.addWidget(self.case_label)
        self.services.case_changed.connect(
            lambda c: self.case_label.setText(f"Case {c.case_number or c.folder.name}" if c else "No case open"))
        self.group.button(0).setChecked(True)
        if hasattr(self, "compare_page"):
            bv = self.examine_page.batch_view
            bv.compare_requested.connect(self.open_compare)
            bv.find_source_requested.connect(self.open_find_source)
        h.addWidget(side)
        h.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        self.setMinimumSize(1000, 680)

    def _extra_pages(self):
        try:
            from .pages.compare_page import ComparePage
            from .pages.iphone import IphonePage
            from .pages.recover import RecoverPage
            from .pages.cases import CasesPage
            from .pages.reports import ReportsPage
            from .pages.settings import SettingsPage
        except ImportError:
            return
        self.compare_page = ComparePage(self.services, self)
        self.recover_page = RecoverPage(self.services, self)
        self.iphone_page = IphonePage(self.services, self)
        self.cases_page = CasesPage(self.services, self)
        self.reports_page = ReportsPage(self.services, self)
        self.settings_page = SettingsPage(self.services, self)
        self.pages.update({"Compare": self.compare_page, "Recover": self.recover_page, "iPhone": self.iphone_page, "Cases": self.cases_page,
                           "Reports": self.reports_page, "Settings": self.settings_page})

    def open_compare(self, a, b):
        self.show_page("Compare")
        self.compare_page.compare(a, b)

    def open_find_source(self, suspect, pool):
        self.show_page("Compare")
        self.compare_page.find_source(suspect, pool)

    def show_page(self, name: str):
        i = list(self.pages).index(name)
        self.stack.setCurrentIndex(i)
        self.group.button(i).setChecked(True)

    def about(self):
        QMessageBox.about(self, "About TraceLens",
                          f"<h3>TraceLens {__version__}</h3>"
                          "<p>Forensic image examination and recovery.</p>"
                          f"<p>Metadata engine: ExifTool {self.services.exiftool.version} by Phil Harvey.<br>"
                          "Carving approach modelled on PhotoRec by Christophe Grenier.</p>"
                          "<p>This program is free software: you can redistribute it and/or modify it under the "
                          "terms of the GNU General Public License, version 3 or later. It comes with "
                          "ABSOLUTELY NO WARRANTY.</p>")

    def shutdown(self):
        self.services.shutdown()

    def closeEvent(self, e):
        if self.services.busy():
            r = QMessageBox.question(self, "Stop running work?",
                                     "A scan or examination is still running. Stop it and quit?")
            if r != QMessageBox.Yes:
                e.ignore()
                return
        self.shutdown()
        super().closeEvent(e)
