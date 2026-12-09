# SPDX-License-Identifier: GPL-3.0-or-later
"""iPhone extractions: open a ZIP/TAR/UFDR/folder or a standalone Photos.sqlite, browse assets, examine."""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLineEdit,
                               QMessageBox, QProgressBar, QPushButton, QSplitter, QTableView, QTabWidget,
                               QVBoxLayout, QWidget)

from ...extraction.container import Member, copy_out, open_container
from ...extraction.link import link_by_name_size
from ...extraction.locate import find_libraries, ios_version
from ...extraction.photos_db import display
from ..models.asset_model import AssetModel
from ..widgets.common import label
from ..widgets.tables import simple_table
from ..workers import Task


def _open_job(services, path: Path):
    s = services
    if path.name.lower().startswith("photos.sqlite") and path.is_file():
        from ...extraction.container import FolderContainer
        c = FolderContainer(path.parent)
        from ...extraction.locate import LibraryRef
        db = Member(path.name, path.stat().st_size, None)
        side = lambda ext: Member(path.name + ext, 0, None) if (path.parent / (path.name + ext)).exists() else None  # noqa
        refs = [LibraryRef("main", "Photo library (exported)", db, side("-wal"), side("-shm"), "")]
        ios = None
    else:
        c = open_container(path, s.workdir / "extraction_index")
        refs = find_libraries(c)
        ios = ios_version(c)
    if s.audit:
        s.audit.write("extraction_opened", source=str(path), kind=c.kind, ios=ios, libraries=[r.name for r in refs])
    from ...extraction import open_all
    libs = open_all(c, s.workdir, s.audit, ios)
    return {"container": c, "ios": ios, "libs": libs, "source": path}


class IphonePage(QWidget):
    opened = Signal(object)
    bulk_done = Signal(list)

    def __init__(self, services, window):
        super().__init__()
        self.services, self.window = services, window
        self.container = None
        self.libs = []
        self.lib = self.ref = self.link_report = None
        self.setObjectName("page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        top = QHBoxLayout()
        top.addWidget(label("iPhone extraction", "title"))
        top.addStretch()
        b1 = QPushButton("Open extraction…")
        b1.setObjectName("primary")
        b1.clicked.connect(self._pick_container)
        b2 = QPushButton("Open extraction folder…")
        b2.clicked.connect(self._pick_folder)
        b3 = QPushButton("Open Photos.sqlite…")
        b3.clicked.connect(self._pick_db)
        for b in (b1, b2, b3):
            top.addWidget(b)
        lay.addLayout(top)
        self.status = label("Open a GrayKey or Cellebrite ZIP/TAR, a Cellebrite .ufdr, an extraction folder, or a "
                            "Photos.sqlite exported from your processing tool. Nothing is ever written to the "
                            "extraction.", "muted", wrap=True)
        lay.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setVisible(False)
        self.cancel_btn = QPushButton("Stop examining")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self._cancel_bulk)
        brow = QHBoxLayout()
        brow.addWidget(self.bar, 1)
        brow.addWidget(self.cancel_btn)
        lay.addLayout(brow)
        row = QHBoxLayout()
        row.addWidget(label("Library", "muted"))
        self.library_combo = QComboBox()
        self.library_combo.currentIndexChanged.connect(self._select_library)
        row.addWidget(self.library_combo, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search file names…")
        self.search.returnPressed.connect(self._apply_filter)
        row.addWidget(self.search, 1)
        self.f_loc = QCheckBox("Has location")
        self.f_trash = QCheckBox("Recently deleted")
        self.f_hidden = QCheckBox("Hidden")
        for cb in (self.f_loc, self.f_trash, self.f_hidden):
            cb.toggled.connect(self._apply_filter)
            row.addWidget(cb)
        lay.addLayout(row)
        tools = QHBoxLayout()
        self.ex_sel = QPushButton("Examine selected")
        self.ex_sel.clicked.connect(lambda: self.examine_rows([i.row() for i in self.table.selectionModel().selectedRows()]))
        self.ex_all = QPushButton("Examine all present assets")
        self.ex_all.clicked.connect(self.examine_all_present)
        self.hash_btn = QPushButton("Hash extraction")
        self.hash_btn.clicked.connect(self.hash_container)
        self.cmp_btn = QPushButton("Compare with…")
        self.cmp_btn.clicked.connect(self._pick_compare)
        self.src_btn = QPushButton("Find source among this library…")
        self.src_btn.clicked.connect(self._pick_suspect)
        for b in (self.ex_sel, self.ex_all, self.cmp_btn, self.src_btn, self.hash_btn):
            tools.addWidget(b)
        tools.addStretch()
        lay.addLayout(tools)
        self.tabs = QTabWidget()
        self.model = AssetModel()
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.doubleClicked.connect(lambda idx: self.examine_rows([idx.row()]))
        split = QSplitter(Qt.Horizontal)
        split.addWidget(self.table)
        self.detail = simple_table(["Field", "Value"], [])
        split.addWidget(self.detail)
        split.setStretchFactor(0, 3)
        split.setSizes([760, 420])
        self.table.selectionModel().currentRowChanged.connect(lambda cur, _: self._show_detail(cur.row()))
        self.tabs.addTab(split, "Assets")
        self.missing_holder = QWidget()
        QVBoxLayout(self.missing_holder)
        self.tabs.addTab(self.missing_holder, "Missing files")
        self.orphan_holder = QWidget()
        QVBoxLayout(self.orphan_holder)
        self.tabs.addTab(self.orphan_holder, "Orphan files")
        self.libs_holder = QWidget()
        QVBoxLayout(self.libs_holder)
        self.tabs.addTab(self.libs_holder, "Libraries")
        lay.addWidget(self.tabs, 1)
        self.temp_dir = services.workdir / "tmp_assets"
        self._bulk_cancel = threading.Event()

    # ---- opening
    def _pick_container(self):
        p, _ = QFileDialog.getOpenFileName(self, "Open extraction", "",
                                           "Extractions (*.zip *.tar *.tar.gz *.tgz *.ufdr);;All files (*)")
        if p:
            self.open_source(Path(p))

    def _pick_folder(self):
        p = QFileDialog.getExistingDirectory(self, "Open extraction folder")
        if p:
            self.open_source(Path(p))

    def _pick_db(self):
        p, _ = QFileDialog.getOpenFileName(self, "Open Photos.sqlite", "", "Photos.sqlite (Photos.sqlite*);;All files (*)")
        if not p:
            return
        self.open_source(Path(p))
        folder = QFileDialog.getExistingDirectory(self, "Optional: folder of exported media to link (Cancel to skip)")
        if folder:
            self._pending_media = Path(folder)

    def open_source(self, path: Path):
        self.status.setText(f"Opening {Path(path).name}… indexing the container and copying the photo databases "
                            "into the case (read-only).")
        self.bar.setVisible(True)
        self.bar.setRange(0, 0)
        t = Task(_open_job, self.services, Path(path))
        t.signals.finished.connect(self._opened)
        t.signals.failed.connect(self._failed)
        self._task = t
        self.services.run(t)

    def _failed(self, msg):
        self.bar.setVisible(False)
        self.status.setText("Could not open: " + msg.split("\n")[0])

    def _opened(self, res):
        self.bar.setVisible(False)
        self.container, self.libs = res["container"], res["libs"]
        self._ios = res["ios"]
        self.library_combo.blockSignals(True)
        self.library_combo.clear()
        for ref, lib, rep in self.libs:
            self.library_combo.addItem(f"{ref.name} ({ref.kind}) — {lib.status if lib.status != 'ok' else str(lib.count()) + ' assets'}", ref)
        self.library_combo.blockSignals(False)
        from ...report.sections import iphone_summary
        summ = iphone_summary(res["source"], self.container.kind, self._ios, self.libs)
        self.services.extraction_summaries[str(self.container.source)] = summ
        self._hash_container(summ)
        self._libs_tab()
        if self.libs:
            self._select_library(0)
        else:
            self.status.setText("No Photos.sqlite library was found in this extraction.")
        self.opened.emit(res)
        media = getattr(self, "_pending_media", None)
        if media and self.lib and self.lib.status == "ok":
            from ...batch import expand_inputs
            links, ambiguous = link_by_name_size(self.lib, expand_inputs([media]))
            self._external_links = {l.asset.pk: l for l in links}
            QMessageBox.information(self, "Exported media linked",
                                    f"{len(links)} files linked by name and exact size. {len(ambiguous)} files matched "
                                    "several assets and were not linked.")
            self._pending_media = None

    def _libs_tab(self):
        rows = []
        for ref, lib, rep in self.libs:
            counts = rep.counts if rep else {}
            rows.append([ref.name, ref.kind, ref.db.path, lib.status, lib.message or "—",
                         f"iOS {lib.major} table ({lib.version_method})" if lib.major else "—",
                         counts.get("present", "—"), counts.get("missing", "—"), counts.get("orphan", "—")])
        self._replace(self.libs_holder, simple_table(["Library", "Kind", "Database", "Status", "Message", "Code table",
                                                      "Present", "Not in extraction", "Orphans"], rows))

    @staticmethod
    def _replace(holder, w):
        lay = holder.layout()
        while lay.count():
            x = lay.takeAt(0).widget()
            if x:
                x.deleteLater()
        lay.addWidget(w)

    def _select_library(self, i: int):
        if i < 0 or i >= len(self.libs):
            return
        self.ref, self.lib, self.link_report = self.libs[i]
        status = {l.asset.pk: l.status for l in self.link_report.links} if self.link_report else {}
        self._links = {l.asset.pk: l for l in self.link_report.links} if self.link_report else {}
        self.model.set_library(self.lib if self.lib.status == "ok" else None, status)
        self.table.resizeColumnsToContents()
        src = self.container.source.name if self.container else ""
        ios = f"iOS {self._ios}" if self._ios else "iOS version not found"
        if self.lib.status != "ok":
            self.status.setText(f"{src} · {ios} · {self.ref.name}: {self.lib.message}")
        else:
            c = self.link_report.counts if self.link_report else {}
            self.status.setText(f"{src} · {ios} · {self.ref.name}: {self.model.total} assets · "
                                f"{c.get('present', 0)} files present · {c.get('missing', 0)} not in this extraction · "
                                f"{c.get('orphan', 0)} orphan files · code table iOS {self.lib.major} "
                                f"({self.lib.version_method})")
        if self.link_report:
            miss = [l.asset for l in self.link_report.links if l.status == "missing"][:5000]
            self._replace(self.missing_holder, simple_table(
                ["Asset", "File name", "Directory", "Date created (UTC)", "Imported by"],
                [[a.pk, display(a.filename), display(a.directory), display(a.date_created), a.imported_by] for a in miss]))
            self._replace(self.orphan_holder, simple_table(
                ["Path in extraction", "Size"], [[m.path, m.size] for m in self.link_report.orphans[:5000]]))

    def _apply_filter(self):
        if not self.lib or self.lib.status != "ok":
            return
        where = {}
        if self.search.text().strip():
            where["text"] = self.search.text().strip()
        if self.f_loc.isChecked():
            where["has_location"] = True
        if self.f_trash.isChecked():
            where["trashed"] = True
        if self.f_hidden.isChecked():
            where["hidden"] = True
        status = {pk: l.status for pk, l in self._links.items()}
        self.model.set_library(self.lib, status, where or None)

    DETAIL = [("pk", "Asset ID"), ("uuid", "UUID"), ("directory", "Directory"), ("filename", "File name"),
              ("original_filename", "Original file name"), ("kind", "Kind"), ("subtype", "Subtype"),
              ("date_created", "Date created (UTC)"), ("date_added", "Date added (UTC)"),
              ("date_modified", "Date modified (UTC)"), ("tz_name", "Time zone"), ("tz_offset_s", "Time zone offset (s)"),
              ("exif_timestamp", "EXIF timestamp (stored by Photos)"), ("lat", "Latitude"), ("lon", "Longitude"),
              ("width", "Width"), ("height", "Height"), ("original_size", "Original file size (bytes)"),
              ("hidden", "Hidden"), ("favorite", "Favourite"), ("trashed", "Recently deleted"),
              ("trashed_date", "Deleted on (UTC)"), ("imported_by", "Imported by"),
              ("imported_by_bundle", "Importing app"), ("imported_by_name", "Importing app name"),
              ("saved_type", "Saved asset type"), ("syndication", "Shared with You state"),
              ("adjusted", "Edited in Photos"), ("adjustment_time", "Edit time (UTC)"), ("editor_bundle", "Editing app")]

    def _show_detail(self, row: int):
        from PySide6.QtWidgets import QTableWidgetItem
        if row < 0 or not self.lib:
            return
        a = self.lib.asset_by_pk(self.model.pk_at(row))
        rows = [[label_, display(getattr(a, k))] for k, label_ in self.DETAIL]
        link = self._links.get(a.pk)
        if link:
            rows.append(["In this extraction", link.member.path if link.member else "not in this extraction"])
            rows += [["Related file", m.path] for m in link.related]
        t = self.detail
        t.setRowCount(len(rows))
        for i, (k, v) in enumerate(rows):
            t.setItem(i, 0, QTableWidgetItem(k))
            t.setItem(i, 1, QTableWidgetItem(v))
        t.resizeColumnToContents(0)

    # ---- examining
    def _origin(self, m: Member) -> dict:
        from ...extraction.container import origin_of
        return origin_of(self.container, m)

    def examine_rows(self, rows: list[int]):
        if not rows or not self.lib:
            return
        pk = self.model.pk_at(rows[0])
        link = self._links.get(pk) or getattr(self, "_external_links", {}).get(pk)
        if not link or (link.member is None and link.file is None):
            QMessageBox.information(self, "File not available",
                                    "This asset's file is not in this extraction, so only its database record exists.")
            return
        asset = self.lib.asset_by_pk(pk)
        if link.member is not None:
            keep = self.services.workdir / "extracted"
            cm = copy_out(self.container, link.member, keep, self.services.audit)
            path, origin = cm.local, self._origin(link.member)
        else:
            path, origin = link.file, None
        self.window.show_page("Examine")
        self.window.examine_page.examine_path(path, asset=asset, link_method=link.method, origin=origin)

    def examine_all_present(self):
        if not self.link_report:
            return
        links = [l for l in self.link_report.links if l.status == "present" and l.member is not None]
        c, s = self.container, self.services          # captured now: opening another extraction must not change it
        self._bulk_cancel.clear()

        def job(progress, cancel):
            from ...extraction.bulk import examine_links
            out, errors = examine_links(c, links, s.exiftool, s.workdir, audit=s.audit, cancel=cancel,
                                        on_result=s.remember, progress=progress)
            self._bulk_errors = errors
            return out

        self.bar.setVisible(True)
        self.cancel_btn.setVisible(True)
        self.bar.setRange(0, max(1, len(links)))
        t = Task(job, with_progress=True)
        t.signals.progress.connect(lambda a, b, n: (self.bar.setValue(int(a)),
                                                     self.status.setText(f"Examining {int(a)} of {int(b)} assets…")))
        t.signals.finished.connect(self._bulk_finished)
        t.signals.failed.connect(self._failed)
        self._btask = t
        s.run(t)

    def _cancel_bulk(self):
        t = getattr(self, "_btask", None)
        if t is not None:
            t.cancel.set()
            self.status.setText("Stopping after the current asset…")

    def _hash_container(self, summ: dict):
        """Hash the extraction file in the background; the report shows it once done."""
        src = Path(self.container.source)
        if not src.is_file():
            summ["hash"] = "not applicable (folder)"
            return
        summ["hash"] = "being computed"

        def job(progress, cancel):
            from ...extraction.container import container_hash
            return container_hash(src)

        t = Task(job, with_progress=True)

        def done(h):
            summ["hash"] = h.sha256 if h else "not computed"
            if self.services.audit and h:
                self.services.audit.write("extraction_hashed", source=str(src), md5=h.md5, sha1=h.sha1,
                                          sha256=h.sha256)
        t.signals.finished.connect(done)
        t.signals.failed.connect(lambda e: summ.__setitem__("hash", f"not computed ({e})"))
        self._htask = t
        self.services.run(t)

    def _bulk_finished(self, results):
        self.cancel_btn.setVisible(False)
        self.bar.setVisible(False)
        flagged = sum(1 for r in results if r.attention_count)
        errs = getattr(self, "_bulk_errors", [])
        self.status.setText(f"{len(results)} assets examined, {flagged} with findings that need attention"
                            + (f", {len(errs)} could not be read (listed in the audit log)" if errs else "")
                            + ". Results are in Cases / Reports.")
        self.bulk_done.emit(results)

    def _extract_for_view(self, member) -> Path:
        return copy_out(self.container, member, self.services.workdir / "extracted", self.services.audit).local

    def _pick_compare(self):
        rows = [i.row() for i in self.table.selectionModel().selectedRows()]
        if not rows:
            QMessageBox.information(self, "Select an asset", "Select the asset to compare first.")
            return
        from ..widgets.drop_zone import FILTER
        p, _ = QFileDialog.getOpenFileName(self, "Compare with image", "", FILTER)
        if p:
            self.compare_row_with(rows[0], Path(p))

    def compare_row_with(self, row: int, other: Path):
        link = self._links.get(self.model.pk_at(row))
        if not link or link.member is None:
            QMessageBox.information(self, "File not available", "This asset's file is not in this extraction.")
            return
        self.window.open_compare(self._extract_for_view(link.member), Path(other))

    def _pick_suspect(self):
        from ..widgets.drop_zone import FILTER
        p, _ = QFileDialog.getOpenFileName(self, "Image whose source you want to find", "", FILTER)
        if p:
            self.find_source_in_library(Path(p))

    def find_source_in_library(self, suspect: Path):
        """Hash every present image of the library from temporary copies; keep copies only of the best matches."""
        if not self.link_report:
            return
        links = [l for l in self.link_report.links if l.status == "present" and l.member is not None
                 and Path(l.member.path).suffix.lower() in (".jpg", ".jpeg", ".heic", ".heif", ".png", ".tif", ".tiff",
                                                            ".dng", ".webp", ".avif")]
        c, s = self.container, self.services
        tmp = s.workdir / "tmp_source_search"
        keep = s.workdir / "extracted"

        def job(progress, cancel):
            from ...compare.find_source import find_source
            from ...compare.phash import hamming, image_hashes
            tmp.mkdir(parents=True, exist_ok=True)
            sd, sp = image_hashes(Path(suspect))
            scored = []
            for i, l in enumerate(links):
                if cancel.is_set():
                    break
                cm = copy_out(c, l.member, tmp)
                try:
                    d, ph = image_hashes(cm.local)
                    scored.append((hamming(sd, d) + hamming(sp, ph), l))
                except Exception:
                    pass
                finally:
                    cm.local.unlink(missing_ok=True)
                progress(i + 1, len(links), len(scored))
            scored.sort(key=lambda t: t[0])
            top = [copy_out(c, l.member, keep, s.audit).local for _, l in scored[:20]]
            import shutil as _sh
            _sh.rmtree(tmp, ignore_errors=True)
            return find_source(Path(suspect), top)

        self.bar.setVisible(True)
        self.cancel_btn.setVisible(True)
        self.bar.setRange(0, max(1, len(links)))
        t = Task(job, with_progress=True)
        t.signals.progress.connect(lambda a, b, n: (self.bar.setValue(int(a)),
                                                     self.status.setText(f"Searching {int(a)} of {int(b)} images…")))
        t.signals.finished.connect(self._sources_found)
        t.signals.failed.connect(self._failed)
        self._stask = t
        self._suspect = Path(suspect)
        s.run(t)

    def _sources_found(self, matches):
        self.bar.setVisible(False)
        self.status.setText(f"Searched the library for the source of {self._suspect.name}; see Compare.")
        cp = self.window.compare_page
        cp._suspect = self._suspect
        cp.source_panel.setVisible(True)
        self.window.show_page("Compare")
        cp._sources(matches)

    def hash_container(self):
        if not self.container or not Path(self.container.source).is_file():
            return
        from ...extraction.container import container_hash
        src = Path(self.container.source)
        self.status.setText(f"Hashing {src.name}… this reads the whole extraction once.")
        t = Task(container_hash, src)
        t.signals.finished.connect(lambda h: (self.status.setText(f"{src.name}  SHA-256 {h.sha256}"),
                                              self.services.audit and self.services.audit.write(
                                                  "container_hashed", file=str(src), md5=h.md5, sha1=h.sha1,
                                                  sha256=h.sha256)))
        self.services.run(t)
