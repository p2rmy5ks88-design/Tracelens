# SPDX-License-Identifier: GPL-3.0-or-later
"""Application-wide services shared by pages: ExifTool process, thread pool, settings, current case."""
from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QThreadPool, Signal

from ..metadata.exiftool import ExifTool


class Services(QObject):
    case_changed = Signal(object)

    def __init__(self, workdir: Path | None = None):
        super().__init__()
        self.exiftool = ExifTool()
        self.pool = QThreadPool.globalInstance()
        self.settings = QSettings("TraceLens", "TraceLens")
        self.scratch = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="tracelens_"))
        self.case = None
        self.session_results: list = []

    def start(self) -> None:
        self.exiftool.start()

    @property
    def workdir(self) -> Path:
        return self.case.folder if self.case else self.scratch

    @property
    def audit(self):
        return self.case.audit if self.case else None

    def remember(self, result) -> None:
        key = (result.item.hashes.sha256, str(result.item.path))
        self.session_results = [r for r in self.session_results
                                if (r.item.hashes.sha256, str(r.item.path)) != key] + [result]
        if self.case:
            self.case.add_result(result)

    def results(self) -> list:
        return self.case.results() if self.case else list(self.session_results)

    def set_case(self, case) -> None:
        self.case = case
        self.case_changed.emit(case)

    def setting(self, key: str, default=""):
        v = self.settings.value(key, default)
        if isinstance(default, bool):
            return v in (True, "true", "1", 1)
        return v

    def shutdown(self) -> None:
        self.pool.waitForDone(5000)
        self.exiftool.stop()
