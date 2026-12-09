# SPDX-License-Identifier: GPL-3.0-or-later
"""Examine page: drop a file, see the evidence header and findings in tabs."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QImage
from PySide6.QtWidgets import (QApplication, QGridLayout, QHBoxLayout, QLabel, QMenu, QMessageBox, QPushButton,
                               QScrollArea, QStackedWidget, QTabWidget, QVBoxLayout, QWidget)

from ...examine import examine, reverify
from ...report.model import ReportOptions
from ..report_export import export_with_dialog, write_report
from ..widgets.common import card, label, page_widget
from ..widgets.drop_zone import DropZone
from ..widgets.finding_row import FindingRow
from ..widgets.hex_view import LIMIT, HexView
from ..widgets.metadata_table import MetadataTable
from ..widgets.summary_card import SummaryCard
from ..widgets.tables import simple_table
from .batch_view import BatchView
from ..workers import Task

EDIT_CHECKS = ("structure", "software", "quantization", "double_jpeg", "c2pa", "integrity", "thumbnail")
DEVICE_CHECKS = ("device", "quantization", "stripping")


def _load_preview(path: Path) -> QImage | None:
    try:
        from PIL import Image, ImageOps
        from ...checks.imaging import pil_limit
        with pil_limit(), Image.open(path) as im:
            im.draft("RGB", (1200, 900))
            im = ImageOps.exif_transpose(im)
            im.thumbnail((600, 450))
            im = im.convert("RGBA")
            data = im.tobytes("raw", "RGBA")
            return QImage(data, im.width, im.height, QImage.Format_RGBA8888).copy()
    except Exception:
        return None


def _run_exam(services, path: Path, **kw):
    r = examine(path, services.exiftool, services.workdir, audit=services.audit, **kw)
    return _payload_for(services, r)


def _payload_for(services, r):
    text = services.exiftool.read_text(r.item.path)
    with open(r.item.path, "rb") as f:
        head = f.read(LIMIT)
    return {"result": r, "text": text, "preview": _load_preview(r.item.path), "verified": reverify(r),
            "head": head}


def _scroll(inner: QWidget) -> QScrollArea:
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setWidget(inner)
    return s


class ExaminePage(QWidget):
    result_ready = Signal(object)
    busy = Signal(bool)

    def __init__(self, services):
        super().__init__()
        self.services = services
        self.result = None
        self._rows: list[FindingRow] = []
        self.setObjectName("page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack)
        # empty state
        empty = page_widget()
        el = QVBoxLayout(empty)
        el.addStretch()
        self.drop = DropZone()
        self.drop.files_dropped.connect(self._files)
        el.addWidget(self.drop)
        el.addStretch()
        self.stack.addWidget(empty)
        # busy state
        busy = page_widget()
        bl = QVBoxLayout(busy)
        self.busy_label = label("Examining…", "h2")
        self.busy_label.setAlignment(Qt.AlignCenter)
        bl.addWidget(self.busy_label)
        self.stack.addWidget(busy)
        # result state
        res = page_widget()
        rl = QVBoxLayout(res)
        rl.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.back_btn = QPushButton("Back to batch")
        self.back_btn.setVisible(False)
        self.back_btn.clicked.connect(self.show_batch)
        top.addWidget(self.back_btn)
        top.addWidget(label("Examine", "muted"))
        top.addStretch()
        another = QPushButton("Examine another file…")
        another.clicked.connect(self.drop._open)
        top.addWidget(another)
        self.export_btn = QPushButton("Export report")
        self.export_btn.setObjectName("primary")
        m = QMenu(self.export_btn)
        m.addAction("PDF report…", lambda: export_with_dialog(self, self.services, [self.result], "pdf"))
        m.addAction("Word report (.docx)…", lambda: export_with_dialog(self, self.services, [self.result], "docx"))
        self.export_btn.setMenu(m)
        top.addWidget(self.export_btn)
        rl.addLayout(top)
        self.summary = SummaryCard()
        rl.addWidget(self.summary)
        self.tabs = QTabWidget()
        rl.addWidget(self.tabs, 1)
        self.overview = QWidget()
        self.timeline = QWidget()
        self.device = QWidget()
        self.location = QWidget()
        self.edits = QWidget()
        self.origin_tab = QWidget()
        self.analysis = QWidget()
        self.metadata_table = MetadataTable()
        self.hex_view = HexView()
        for w, name in ((self.overview, "Overview"), (self.timeline, "Timeline"), (self.device, "Device"),
                        (self.location, "Location"), (self.edits, "Edits and integrity"), (self.origin_tab, "Origin"),
                        (self.analysis, "Image analysis"), (self.metadata_table, "All metadata"),
                        (self.hex_view, "Hex")):
            if w in (self.metadata_table, self.hex_view):
                self.tabs.addTab(w, name)
            else:
                QVBoxLayout(w).setContentsMargins(0, 8, 0, 0)
                self.tabs.addTab(w, name)
        self.stack.addWidget(res)
        self.batch_page = page_widget()
        bl2 = QVBoxLayout(self.batch_page)
        bl2.setContentsMargins(0, 0, 0, 0)
        self.batch_view = BatchView(services)
        self.batch_view.open_result.connect(self.show_existing)
        bl2.addWidget(self.batch_view)
        self.stack.addWidget(self.batch_page)
        self._from_batch = False
        self.setAcceptDrops(True)

    # --- drag and drop anywhere on the page
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        self._files([p for p in paths if p.is_file()])

    def _files(self, paths: list[Path]):
        self.examine_paths(paths)

    def examine_paths(self, paths: list[Path]):
        """One file opens the detail view; several files or any folder open the batch view."""
        paths = [Path(p) for p in paths]
        if not paths:
            return
        if len(paths) == 1 and paths[0].is_file():
            self._from_batch = False
            self.back_btn.setVisible(False)
            self.examine_path(paths[0])
            return
        self.stack.setCurrentWidget(self.batch_page)
        self.batch_view.start(paths)

    def show_batch(self):
        self.back_btn.setVisible(False)
        self.stack.setCurrentWidget(self.batch_page)

    def show_existing(self, result):
        """Show an already-examined result without re-running the checks."""
        self._from_batch = True
        self.busy_label.setText(f"Opening {result.item.path.name}…")
        self.stack.setCurrentIndex(1)
        t = Task(_payload_for, self.services, result)
        t.signals.finished.connect(self._done)
        t.signals.failed.connect(self._failed)
        self._task = t
        self.services.run(t)

    def examine_path(self, path: Path, **kw):
        """kw: asset, link_method, origin (when the file comes from an iPhone extraction)."""
        self._from_batch = False
        self.busy_label.setText(f"Examining {Path(path).name}…  hashing, reading metadata, running checks")
        self.stack.setCurrentIndex(1)
        self.busy.emit(True)
        t = Task(_run_exam, self.services, Path(path), **kw)
        t.signals.finished.connect(self._done)
        t.signals.failed.connect(self._failed)
        self._task = t
        self.services.run(t)

    def _failed(self, msg: str):
        self.busy.emit(False)
        self.stack.setCurrentIndex(0 if self.result is None else 2)
        QMessageBox.warning(self, "Could not examine the file", msg.split("\n\n")[0])

    def _done(self, payload):
        self.busy.emit(False)
        r = payload["result"]
        self.result = r
        if not self._from_batch:
            self.services.remember(r)
        self.summary.set_result(r, payload["preview"], payload["verified"])
        self._fill(r, payload)
        self.stack.setCurrentIndex(2)
        self.tabs.setCurrentIndex(0)
        self.back_btn.setVisible(self._from_batch)
        self.result_ready.emit(r)

    def show_result(self, r):
        """Show an already-examined result (e.g. from a case) by re-running the light UI work."""
        self.examine_path(r.item.path)

    # --- tab content
    @staticmethod
    def _clear(w: QWidget):
        lay = w.layout()
        while lay.count():
            it = lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

    def _rows_widget(self, findings, expand_first=False) -> tuple[QScrollArea, list[FindingRow]]:
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setSpacing(8)
        rows = []
        for i, f in enumerate(sorted(findings, key=lambda f: -f.status.severity)):
            row = FindingRow(f, expanded=expand_first and i == 0 and f.status.severity >= 2)
            v.addWidget(row)
            rows.append(row)
        v.addStretch()
        return _scroll(inner), rows

    def overview_rows(self) -> list[FindingRow]:
        return self._rows

    def _fill(self, r, payload):
        fs = r.findings
        for w in (self.overview, self.timeline, self.device, self.location, self.edits, self.origin_tab,
                  self.analysis):
            self._clear(w)
        sc, self._rows = self._rows_widget(fs, expand_first=True)
        self.overview.layout().addWidget(sc)
        tl = next((f.evidence.get("timeline") for f in fs if f.check_id == "timestamps"), None) or []
        expl = [f for f in fs if f.check_id == "time_explain"]
        if expl:
            self.timeline.layout().addWidget(label("Possible explanations", "h2"))
            self.timeline.layout().addWidget(label("Ranked by the strength of the evidence. Each lists what supports "
                                                   "it and what speaks against it.", "muted"))
            for i, f in enumerate(expl):
                self.timeline.layout().addWidget(FindingRow(f, expanded=i == 0))
        if tl:
            self.timeline.layout().addWidget(simple_table(["Source", "Tag", "Date and time"],
                                                          [[x["source"], x["tag"], x["value_iso"]] for x in tl]))
            sc, _ = self._rows_widget([f for f in fs if f.check_id == "timestamps"])
            self.timeline.layout().addWidget(sc)
        else:
            self.timeline.layout().addWidget(label("No dates are recorded in this file.", "muted"))
        dev = next((f.evidence for f in fs if f.check_id == "device" and f.evidence), {})
        c, cl = card()
        g = QGridLayout()
        for i, (k, v) in enumerate((("Make", dev.get("make")), ("Model", dev.get("model")),
                                    ("Serial number", dev.get("serial")), ("Lens", dev.get("lens")),
                                    ("Software / firmware", dev.get("software") or dev.get("firmware")),
                                    ("Owner", dev.get("owner")))):
            g.addWidget(label(k, "muted"), i, 0)
            g.addWidget(label(v or "Not recorded", select=True), i, 1)
        g.setColumnStretch(1, 1)
        cl.addLayout(g)
        self.device.layout().addWidget(c)
        sc, _ = self._rows_widget([f for f in fs if f.check_id in DEVICE_CHECKS])
        self.device.layout().addWidget(sc, 1)
        gps = next((f.evidence for f in fs if f.check_id == "gps" and "lat" in f.evidence), None)
        if gps:
            c, cl = card()
            coords = f"{gps['lat']:.6f}, {gps['lon']:.6f}"
            cl.addWidget(label(coords, "title", select=True))
            extra = []
            if gps.get("alt") is not None:
                extra.append(f"altitude {gps['alt']:.0f} m")
            if gps.get("direction") is not None:
                extra.append(f"facing {gps['direction']:.0f}°")
            if extra:
                cl.addWidget(label(", ".join(extra), "muted"))
            row = QHBoxLayout()
            cp = QPushButton("Copy coordinates")
            cp.clicked.connect(lambda: QApplication.clipboard().setText(coords))
            row.addWidget(cp)
            mp = QPushButton("Open in map")
            online = self.services.setting("online_map", False)
            mp.setEnabled(online)
            mp.setToolTip("Opens OpenStreetMap in your browser." if online else
                          "Turn on 'Online map' in Settings. This tool works offline by default.")
            mp.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(gps["osm_url"])))
            row.addWidget(mp)
            row.addStretch()
            cl.addLayout(row)
            self.location.layout().addWidget(c)
        sc, _ = self._rows_widget([f for f in fs if f.check_id == "gps"])
        self.location.layout().addWidget(sc, 1)
        sc, _ = self._rows_widget([f for f in fs if f.check_id in EDIT_CHECKS])
        self.edits.layout().addWidget(sc)
        self.origin_tab.layout().addWidget(label("Indicators of how this file arrived. Each names its source; "
                                                 "none is proof on its own.", "muted", wrap=True))
        sc, _ = self._rows_widget([f for f in fs if f.check_id in ("origin", "photos_db")])
        self.origin_tab.layout().addWidget(sc)
        inner = QWidget()
        v = QVBoxLayout(inner)
        any_fig = False
        for f in fs:
            fig = f.evidence.get("figure")
            if fig and Path(fig).exists():
                any_fig = True
                c, cl = card()
                cl.addWidget(label({"thumbnail": "Embedded thumbnail (left) and main image (right)",
                                    "ela": "Error level analysis"}.get(f.check_id, f.title), "h2"))
                from PySide6.QtGui import QPixmap
                pl = QLabel()
                pl.setPixmap(QPixmap(fig).scaledToHeight(320, Qt.SmoothTransformation))
                cl.addWidget(pl)
                cl.addWidget(label(f.summary, "muted", wrap=True))
                v.addWidget(c)
        if not any_fig:
            v.addWidget(label("No image analysis figures for this file type.", "muted"))
        v.addStretch()
        self.analysis.layout().addWidget(_scroll(inner))
        self.metadata_table.set_metadata(r.metadata, payload.get("text"))
        self.hex_view.set_data(payload.get("head", b""), r.item.size)

    def export_report(self, out: Path, examiner: str = "", case_number: str = "") -> Path:
        return write_report([self.result], Path(out), ReportOptions(case_number=case_number, examiner=examiner),
                            self.services.audit)
