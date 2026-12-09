# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare two images, or find the source of one image among many."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu, QPushButton,
                               QScrollArea, QSplitter, QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

from ...compare import relate
from ...compare.find_source import find_source
from ...compare.relate import TIER_TEXT, compare_images
from ...compare import metadata_rows
from ..widgets.common import card, label
from ..widgets.drop_zone import FILTER
from ..widgets.finding_row import FindingRow
from ..widgets.image_compare import ImageCompare
from ..widgets.tables import simple_table
from ..workers import Task


def _qimage(im) -> QImage:
    im = im.convert("RGBA")
    return QImage(im.tobytes("raw", "RGBA"), im.width, im.height, QImage.Format_RGBA8888).copy()


def _job(services, a: Path, b: Path):
    c = compare_images(a, b, services.exiftool, services.workdir)
    ia, ib = relate._load(a), relate._load(b)
    if c.alignment:
        region = ia.crop((c.alignment.x, c.alignment.y, c.alignment.x + c.alignment.w,
                          c.alignment.y + c.alignment.h))
        bw = relate._warp_b_into_a(ib, c.alignment)
        qa, qb = _qimage(region), _qimage(bw)
    else:
        qa, qb = _qimage(ia), _qimage(ib)
    rows = metadata_rows(services.exiftool, a, b)
    if services.audit:
        services.audit.write("compared", a=str(a), b=str(b), tier=c.tier, a_sha256=c.hashes.get("a_sha256"),
                             b_sha256=c.hashes.get("b_sha256"))
    return {"comparison": c, "qa": qa, "qb": qb, "rows": rows}


class ComparePage(QWidget):
    ready = Signal(object)
    sources_ready = Signal(list)

    def __init__(self, services, window):
        super().__init__()
        self.services, self.window = services, window
        self.comparison = None
        self.a = self.b = None
        self.setObjectName("page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        top = QHBoxLayout()
        top.addWidget(label("Compare images", "title"))
        top.addStretch()
        self.pick_a = QPushButton("Choose A…")
        self.pick_a.clicked.connect(lambda: self._pick("a"))
        self.pick_b = QPushButton("Choose B…")
        self.pick_b.clicked.connect(lambda: self._pick("b"))
        self.src_btn = QPushButton("Find source of an image…")
        self.src_btn.clicked.connect(self._pick_source)
        self.export_btn = QPushButton("Export report")
        self.export_btn.setObjectName("primary")
        m = QMenu(self.export_btn)
        m.addAction("PDF report…", lambda: self._export("pdf"))
        m.addAction("Word report (.docx)…", lambda: self._export("docx"))
        self.export_btn.setMenu(m)
        for w in (self.pick_a, self.pick_b, self.src_btn, self.export_btn):
            top.addWidget(w)
        lay.addLayout(top)
        self.status = label("Choose two images, or select two files in a batch and press Compare selected. "
                            "A is treated as the reference.", "muted", wrap=True)
        lay.addWidget(self.status)
        split = QSplitter(Qt.Horizontal)
        self.source_panel = QWidget()
        sp = QVBoxLayout(self.source_panel)
        sp.setContentsMargins(0, 0, 0, 0)
        sp.addWidget(label("Possible sources", "h2"))
        self.source_list = QListWidget()
        self.source_list.itemDoubleClicked.connect(self._open_source)
        sp.addWidget(self.source_list)
        sp.addWidget(label("Double-click to compare with the suspect image.", "muted", wrap=True))
        self.source_panel.setVisible(False)
        split.addWidget(self.source_panel)
        self.tabs = QTabWidget()
        self.viewer = ImageCompare()
        self.tabs.addTab(self.viewer, "Visual")
        self.diff_tab = QWidget()
        QVBoxLayout(self.diff_tab)
        self.tabs.addTab(self.diff_tab, "Differences")
        self.meta_holder = QWidget()
        QVBoxLayout(self.meta_holder).setContentsMargins(0, 8, 0, 0)
        self.meta_table = simple_table(["Tag", "A", "B"], [])
        self.meta_holder.layout().addWidget(self.meta_table)
        self.tabs.addTab(self.meta_holder, "Metadata")
        self.summary = QTextBrowser()
        self.tabs.addTab(self.summary, "Summary")
        split.addWidget(self.tabs)
        split.setStretchFactor(1, 1)
        lay.addWidget(split, 1)
        self._suspect = None

    # ---- compare
    def _pick(self, which: str):
        p, _ = QFileDialog.getOpenFileName(self, f"Choose image {which.upper()}", "", FILTER)
        if not p:
            return
        setattr(self, which, Path(p))
        if self.a and self.b:
            self.compare(self.a, self.b)
        else:
            self.status.setText(f"A: {self.a.name if self.a else '—'}    B: {self.b.name if self.b else '—'}")

    def compare(self, a: Path, b: Path):
        self.a, self.b = Path(a), Path(b)
        self.status.setText(f"Comparing {self.a.name} (A) with {self.b.name} (B)… aligning and measuring differences")
        t = Task(_job, self.services, self.a, self.b)
        t.signals.finished.connect(self._done)
        t.signals.failed.connect(lambda m: self.status.setText("Comparison failed: " + m.split("\n")[0]))
        self._task = t
        self.services.run(t)

    def _done(self, res):
        c = res["comparison"]
        self.comparison = c
        heat = QPixmap(str(c.heatmap)) if c.heatmap else None
        self.viewer.set_images(QPixmap.fromImage(res["qa"]), QPixmap.fromImage(res["qb"]), heat)
        self.status.setText(f"A: {c.a.name}    B: {c.b.name}    —    {TIER_TEXT[c.tier]}")
        lay = self.diff_tab.layout()
        while lay.count():
            w = lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        inner = QWidget()
        v = QVBoxLayout(inner)
        for f in c.findings:
            v.addWidget(FindingRow(f, expanded=True))
        if c.regions:
            v.addWidget(simple_table(["Region", "x", "y", "width", "height", "Share of picture"],
                                     [[i + 1, r.x, r.y, r.w, r.h, f"{r.share:.1%}"] for i, r in enumerate(c.regions)]))
        v.addStretch()
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(inner)
        lay.addWidget(sc)
        old = self.meta_table
        self.meta_table = simple_table(["Tag", "A", "B"], res["rows"])
        self.meta_holder.layout().replaceWidget(old, self.meta_table)
        old.deleteLater()
        self.summary.setHtml(self._summary_html(c))
        self.ready.emit(c)

    def _summary_html(self, c) -> str:
        from html import escape
        parts = [f"<h3>{escape(TIER_TEXT[c.tier])}</h3>"]
        for f in c.findings:
            parts.append(f"<p><b>{escape(f.title)}</b> — {escape(f.summary)}</p>")
        if c.alignment:
            a = c.alignment
            parts.append(f"<p>Alignment: B matches A's region x={a.x}, y={a.y}, {a.w}×{a.h} px, scale {a.scale:.3f}, "
                         f"rotation {a.rotation}°, mirrored {'yes' if a.flipped else 'no'}, "
                         f"confidence {a.confidence:.2f}.</p>")
        parts.append(f"<p>SHA-256 A: {c.hashes.get('a_sha256')}<br>SHA-256 B: {c.hashes.get('b_sha256')}</p>")
        return "".join(parts)

    def summary_text(self) -> str:
        return self.summary.toPlainText()

    # ---- find source
    def _pick_source(self):
        s, _ = QFileDialog.getOpenFileName(self, "Suspect image", "", FILTER)
        if not s:
            return
        folder = QFileDialog.getExistingDirectory(self, "Folder of possible sources")
        if folder:
            from ...batch import expand_inputs
            self.find_source(Path(s), expand_inputs([Path(folder)]))

    def find_source(self, suspect: Path, pool: list[Path]):
        self._suspect = Path(suspect)
        self.source_panel.setVisible(True)
        self.source_list.clear()
        self.status.setText(f"Searching {len(pool)} images for the source of {self._suspect.name}…")
        cache = self._load_cache()

        def job():
            res = find_source(self._suspect, pool, cache=cache)
            self._save_cache(cache)
            return res
        t = Task(job)
        t.signals.finished.connect(self._sources)
        t.signals.failed.connect(lambda m: self.status.setText("Search failed: " + m.split("\n")[0]))
        self._stask = t
        self.services.run(t)

    def _sources(self, matches):
        self.source_list.clear()
        for m in matches:
            conf = f"aligned {m.alignment.confidence:.2f}" if m.alignment else "not aligned"
            it = QListWidgetItem(f"{m.path.name}   ·   score {m.score:.2f}   ·   {conf}   ·   hash distance {m.distance}")
            it.setData(256, str(m.path))
            it.setToolTip(str(m.path))
            self.source_list.addItem(it)
        best = matches[0].path.name if matches and matches[0].alignment else "no confident match"
        self.status.setText(f"Best candidate: {best}. Double-click a candidate to compare it with the suspect.")
        self.sources_ready.emit(matches)

    def _open_source(self, item):
        if self._suspect:
            self.compare(Path(item.data(256)), self._suspect)

    def _cache_path(self) -> Path:
        return self.services.workdir / "phash_cache.json"

    def _load_cache(self) -> dict:
        import json
        try:
            return json.loads(self._cache_path().read_text())
        except Exception:
            return {}

    def _save_cache(self, cache: dict):
        import json
        try:
            self._cache_path().write_text(json.dumps(cache))
        except OSError:
            pass

    def _export(self, fmt: str):
        from ..report_export import export_with_dialog
        if not self.comparison:
            return
        export_with_dialog(self, self.services, [], fmt, comparisons=[self.comparison])
