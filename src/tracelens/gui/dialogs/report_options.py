# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QLineEdit, QPushButton, QVBoxLayout)

from ...report.model import ReportOptions


class ReportOptionsDialog(QDialog):
    def __init__(self, parent, services, fmt: str):
        super().__init__(parent)
        self.setWindowTitle(f"Export {fmt.upper()} report")
        self.services = services
        s = services
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.case_number = QLineEdit(s.case.case_number if s.case else "")
        self.examiner = QLineEdit((s.case.examiner if s.case else "") or s.setting("examiner", ""))
        self.org = QLineEdit(s.setting("organisation", ""))
        self.logo = QLineEdit(s.setting("logo", ""))
        pick = QPushButton("Choose…")
        pick.clicked.connect(self._pick_logo)
        lr = QHBoxLayout()
        lr.addWidget(self.logo)
        lr.addWidget(pick)
        form.addRow("Case number", self.case_number)
        form.addRow("Examiner", self.examiner)
        form.addRow("Organisation", self.org)
        form.addRow("Logo", lr)
        lay.addLayout(form)
        self.appendix = QCheckBox("Include full metadata appendix")
        self.appendix.setChecked(True)
        self.figures = QCheckBox("Include figures (thumbnail comparison, ELA)")
        self.figures.setChecked(True)
        self.audit = QCheckBox("Include audit log")
        self.audit.setChecked(True)
        for c in (self.appendix, self.figures, self.audit):
            lay.addWidget(c)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        ok = bb.addButton("Choose location and export", QDialogButtonBox.AcceptRole)
        ok.setObjectName("primary")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _pick_logo(self):
        p, _ = QFileDialog.getOpenFileName(self, "Logo", "", "Images (*.png *.jpg)")
        if p:
            self.logo.setText(p)

    def options(self) -> ReportOptions:
        self.services.settings.setValue("examiner", self.examiner.text())
        self.services.settings.setValue("organisation", self.org.text())
        self.services.settings.setValue("logo", self.logo.text())
        return ReportOptions(case_number=self.case_number.text(), examiner=self.examiner.text(),
                             organisation=self.org.text(), logo=Path(self.logo.text()) if self.logo.text() else None,
                             include_metadata_appendix=self.appendix.isChecked(),
                             include_audit=self.audit.isChecked(), include_figures=self.figures.isChecked())
