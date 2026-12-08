# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout

from ...compare import compare_metadata
from ...metadata.meta import Metadata
from ..widgets.common import label
from ..widgets.tables import simple_table


class CompareDialog(QDialog):
    def __init__(self, parent, services, a: Path, b: Path):
        super().__init__(parent)
        self.setWindowTitle("Compare metadata")
        self.resize(980, 640)
        et = services.exiftool
        diffs = compare_metadata(Metadata(et.read(a)), Metadata(et.read(b)))
        lay = QVBoxLayout(self)
        lay.addWidget(label(f"{len(diffs)} tags differ between {Path(a).name} and {Path(b).name}", "h2"))
        lay.addWidget(label("Only tags that differ or exist in one file are listed. File-system details are left out.",
                            "muted"))
        dash = "—"
        self.table = simple_table(["Tag", Path(a).name, Path(b).name],
                                  [[k, dash if x is None else str(x)[:300], dash if y is None else str(y)[:300]]
                                   for k, x, y in diffs])
        lay.addWidget(self.table, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
