# SPDX-License-Identifier: GPL-3.0-or-later
"""Background workers so the interface never freezes."""
from __future__ import annotations

import threading
import traceback
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QRunnable, Signal


class _Signals(QObject):
    finished = Signal(object)
    failed = Signal(str)
    progress = Signal(float, float, int)


class Task(QRunnable):
    """Runs fn(*args, progress=..., cancel=...) in the thread pool."""

    def __init__(self, fn: Callable, *args, with_progress: bool = False, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.signals = _Signals()
        self.cancel = threading.Event()
        self.done = False
        self.setAutoDelete(False)
        if with_progress:
            self.kwargs["progress"] = lambda a, b, c: self.signals.progress.emit(float(a), float(b), int(c))
            self.kwargs["cancel"] = self.cancel

    def run(self) -> None:
        if self.cancel.is_set():
            self.done = True
            return
        try:
            res = self.fn(*self.args, **self.kwargs)
        except Exception as e:  # surfaced in the interface
            self.done = True
            self.signals.failed.emit(f"{type(e).__name__}: {e}\n\n{traceback.format_exc()}")
            return
        self.done = True
        self.signals.finished.emit(res)
