# SPDX-License-Identifier: GPL-3.0-or-later
"""Reports: export everything examined (in the open case or this session) as PDF or Word."""
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ..report_export import export_with_dialog
from ..widgets.common import card, label
from ..widgets.tables import simple_table


class ReportsPage(QWidget):
    def __init__(self, services, window):
        super().__init__()
        self.services = services
        self.setObjectName("page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.addWidget(label("Reports", "title"))
        c, cl = card()
        self.scope = label("", wrap=True)
        cl.addWidget(self.scope)
        cl.addWidget(label("Reports include hashes re-verified at export, every finding with its strength, the "
                           "timeline, figures, a methodology statement and, optionally, all metadata and the audit "
                           "log.", "muted", wrap=True))
        row = QHBoxLayout()
        pdf = QPushButton("Export PDF report…")
        pdf.setObjectName("primary")
        pdf.clicked.connect(lambda: export_with_dialog(self, services, services.results(), "pdf"))
        docx = QPushButton("Export Word report (.docx)…")
        docx.clicked.connect(lambda: export_with_dialog(self, services, services.results(), "docx"))
        row.addWidget(pdf)
        row.addWidget(docx)
        row.addStretch()
        cl.addLayout(row)
        lay.addWidget(c)
        self.list_holder = QVBoxLayout()
        lay.addLayout(self.list_holder, 1)

    def showEvent(self, e):
        rs = self.services.results()
        where = f"case {self.services.case.case_number or self.services.case.folder.name}" if self.services.case \
            else "this session"
        self.scope.setText(f"{len(rs)} examined file{'s' if len(rs) != 1 else ''} in {where} will be included."
                           if rs else "Nothing has been examined yet. Examine files first, then export a report here.")
        while self.list_holder.count():
            w = self.list_holder.takeAt(0).widget()
            if w:
                w.deleteLater()
        if rs:
            self.list_holder.addWidget(simple_table(["File", "Needs attention", "SHA-256"],
                                                    [[r.item.path.name, r.attention_count, r.item.hashes.sha256]
                                                     for r in rs]))
        super().showEvent(e)
