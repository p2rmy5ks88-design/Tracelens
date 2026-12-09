# TraceLens 0.2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add batch examination, visual image comparison with find-source, read-only iPhone extraction support (ZIP/TAR/UFDR/folder/standalone Photos.sqlite, iOS 14+, main + Syndication libraries), a timeline-explanation engine, origin evidence, and HEIC support.

**Architecture:** New engine packages `tracelens.extraction` (containers, library location, Photos.sqlite copy-out and query), `tracelens.compare` (perceptual hash, alignment, difference map, relation), `tracelens.analysis` (time explanation, origin), plus a batch runner. Each feeds the existing `Finding` model so the GUI and reports reuse 0.1 plumbing. Photos.sqlite code meanings come only from a generated table derived from vendored iLEAPP reference queries.

**Tech Stack:** as 0.1 + `pillow-heif`, `timezonefinder`; stdlib `zipfile`, `tarfile`, `sqlite3`, `xml.etree.ElementTree.iterparse`.

**Spec:** `docs/superpowers/specs/2026-12-09-tracelens-v0.2-design.md` (builds on `2026-12-08-tracelens-design.md`).

## Global Constraints

- GPL-3.0-or-later, SPDX header in every new source file; vendored iLEAPP files keep their MIT licence text in `vendor/ileapp-ref/LICENSE`.
- Offline; no network calls in engine or GUI (except the existing opt-in online map).
- Evidence never opened for writing. SQLite is never pointed at an original `Photos.sqlite`/`-wal`/`-shm`; only at copies inside the case.
- iOS 14 and later only. Older schema → message "Photos.sqlite schema older than iOS 14 — not supported" and no asset table.
- Coded Photos.sqlite values: only labels present in `photos_codes.json` (generated from vendored iLEAPP refs); labels containing "StillTesting" and any value not in the table display as `unrecognised value N`.
- No "fake"/"authentic" wording; every new finding carries status + strength; timeline explanations are titled "Possible explanation: …".
- Memory < 512 MB peak for: 50k-asset library browse, TAR index of 2 GB, batch of 500 files.
- Matching outside an extraction tree links only on (original or current file name) AND exact size with exactly one candidate; never auto-link a standalone examined file.
- Containers: one file per extraction (`.zip`, `.ufdr`, `.tar`, `.tar.gz`/`.tgz`) or a folder or a standalone `Photos.sqlite`; keychain/keystore files are never opened.

## Review Focus

1. **Odd member names inside containers** (iOS paths with `:`, `|`, `?`, non-UTF-8 ZIP names flagged cp437, very long paths): copy-out must produce valid Windows/macOS file names and keep the exact original member path in the audit/record. Test in Task 9.
2. **Damaged or partial Photos.sqlite** (WAL without SHM, SHM without WAL, "database disk image is malformed", zero-byte DB in AFU): clear NO_DATA/NOTE message, no crash, other libraries still listed. Test in Task 11.
3. **Null and sentinel values in Photos.sqlite** (NULL dates, latitude/longitude `-180.0`, NULL directory/filename): shown as "not recorded", never as 2001-01-01 or as a location at (-180,-180). Test in Task 11.
4. **Huge listings**: a ZIP with 300k entries and a TAR index must stream; asset table must be a model, not 50k widgets. Test in Task 9 (listing memory) and Task 13 (model row count without widgets).
5. **Live Photo / edited pairs** (`IMG_1234.HEIC` + `IMG_1234.MOV`, `IMG_E1234.JPG`, `Mutations/.../FullSizeRender.jpg`): link the still to its asset, report video/edited renders as related resources, not orphans. Test in Task 12.

---

## File Structure

```
vendor/ileapp-ref/                 Ph094..Ph126 *REFforAssetAnalysis.py + LICENSE (MIT, Alexis Brignoni)
scripts/build_photos_codes.py      parse CASE blocks → src/tracelens/extraction/data/photos_codes.json
src/tracelens/imaging_formats.py   register pillow-heif (HEIC/HEIF/AVIF) once
src/tracelens/batch.py             expand_inputs, run_batch → BatchRow
src/tracelens/compare/{__init__,phash,align,diffmap,relate,find_source}.py
src/tracelens/extraction/{__init__,container,tar_index,locate,photos_schema,photos_db,link}.py
src/tracelens/extraction/data/photos_codes.json
src/tracelens/analysis/{__init__,time_explain,origin}.py
src/tracelens/checks/photos_db.py  DB-vs-file cross-checks (registered check id "photos_db")
src/tracelens/gui/pages/batch_view.py, compare_page.py, iphone.py; gui/models/{batch_model,asset_model}.py
src/tracelens/report/sections.py   batch / comparison / iphone / explanation / origin sections (used by pdf+docx)
tests/extraction/, tests/compare/, tests/analysis/, tests/gui/ (new files per task)
```

Modified: `core/models.py` (EvidenceItem.origin), `examine.py` (asset + origin args), `checks/base.py` (CHECK_ORDER + context fields), `core/case.py` (save per row), `cli.py` (new commands), `gui/main_window.py` (iPhone page), `gui/pages/examine.py` (multi-file → batch), report writers, `pyproject.toml`, `packaging/tracelens.spec`, README.

---

### Task 1: HEIC/HEIF/AVIF support

**Files:** Create `src/tracelens/imaging_formats.py`; Modify `src/tracelens/__init__.py` (call `register()` lazily from `checks/imaging.py` and `gui/app.py`), `pyproject.toml` (add `pillow-heif>=0.18`); Test `tests/test_heic.py`

**Interfaces:** Produces `register() -> bool` (idempotent; True if HEIF opener active).

- [ ] Failing tests: `test_heic_opens` (write a HEIC with `pillow_heif` from a corpus scene, `PIL.Image.open` after `register()` gives same size), `test_heic_examine_preview_and_thumbnail_check_run` (examine HEIC: no finding titled "Image unreadable"; `quantization` and `double_jpeg` return "Not applicable to HEIC"), `test_heic_exif_read` (Make written via ExifTool is read).
- [ ] Implement; run `pytest tests/test_heic.py -q` → PASS; full suite green; commit `feat: HEIC/HEIF/AVIF support`.

### Task 2: Batch engine

**Files:** Create `src/tracelens/batch.py`; Modify `cli.py` (`cmd_batch` uses it), `core/case.py` (no change to schema); Test `tests/test_batch.py`

**Interfaces:**
- `IMAGE_EXT` moves here from `cli.py` (cli imports it); add `.heif .hif .avif .mpo`.
- `expand_inputs(paths: list[Path]) -> list[Path]` — files kept as given (any extension), folders walked recursively for `IMAGE_EXT`, sorted, de-duplicated by resolved path.
- `@dataclass BatchRow(path: Path, result: ExamResult | None, error: str | None)`
- `run_batch(paths: list[Path], exiftool, workdir: Path, audit=None, case=None, progress: Callable[[int,int],None]|None=None, cancel: threading.Event|None=None) -> Iterator[BatchRow]` — yields per file as finished; if `case`, `case.add_result` before yielding; exceptions become rows with `error`.

- [ ] Failing tests: `test_expand_inputs_folder_and_files` (corpus folder + explicit `.txt` file → contains `camera.jpg`, the `.txt`, no duplicates), `test_run_batch_yields_incrementally_and_saves` (case has row 1 saved before row 2 is requested — use generator `next()`), `test_run_batch_error_row` (monkeypatched examine raising for one file → that row has `error`, others have results), `test_run_batch_cancel`.
- [ ] Implement; tests pass; CLI tests still pass; commit `feat: batch engine with incremental case saving`.

### Task 3: Batch view on Examine

**Files:** Create `gui/models/batch_model.py`, `gui/pages/batch_view.py`; Modify `gui/pages/examine.py` (`_files`: 1 file → detail as today; >1 file or any folder → batch), `gui/pages/cases.py` ("Examine a folder…" switches to Examine batch view); Test `tests/gui/test_batch_view.py`

**Interfaces:**
- `BatchModel(QAbstractTableModel)` columns exactly: `["", "File", "Type", "Device", "Original time", "Location", "Needs attention", "Strongest finding", "SHA-256"]`; `add_row(BatchRow)`, `row_at(i) -> BatchRow`; error rows show the error in "Strongest finding" with red status.
- `BatchView(QWidget)`: `start(paths: list[Path])`, signals `finished(int)`, `open_result(object)`; filter text box + checkbox "Only files needing attention"; toolbar buttons "Compare selected", "Find source of selected", "Export CSV…", "Export report…"; progress + Cancel.
- `ExaminePage.examine_paths(paths: list[Path])`.

- [ ] Failing tests: `test_drop_folder_opens_batch` (examine_paths([corpus folder]) → waits `finished` → model rowCount ≥ 10), `test_filter_attention_only`, `test_double_click_opens_detail_and_back` (detail shows file; "Back to batch" returns with rows intact), `test_rows_saved_to_case_during_batch`.
- [ ] Implement; tests pass; screenshot light/dark via `scripts/screenshots.py` (extend it with a batch shot) and look at it; commit `feat: batch view on Examine`.

### Task 4: Perceptual hashes

**Files:** Create `compare/__init__.py`, `compare/phash.py`; Test `tests/compare/test_phash.py`

**Interfaces:** `dhash(im: Image.Image) -> int` (9×8 grayscale, 64 bits), `phash(im: Image.Image) -> int` (32×32 DCT, top-left 8×8 excluding DC vs median, 64 bits), `hamming(a: int, b: int) -> int`, `image_hashes(path: Path) -> tuple[int, int]` (uses `open_working_image`, EXIF orientation applied).

- [ ] Failing tests: re-encode q60 of corpus camera → both distances ≤ 6; resized 50 % → ≤ 6; unrelated synthetic scene → phash distance ≥ 20; 90° rotated → distance > 6 (hash is not rotation invariant; alignment handles rotation).
- [ ] Implement; pass; commit `feat: perceptual hashes`.

### Task 5: Alignment

**Files:** Create `compare/align.py`; Test `tests/compare/test_align.py`

**Interfaces:** `@dataclass Alignment(rotation: int, flipped: bool, scale: float, x: int, y: int, w: int, h: int, confidence: float)` — B mapped into A's pixel coordinates: B corresponds to A's region (x, y, w, h) after rotating B by `rotation` (0/90/180/270) and optional horizontal flip; `align(a: Image.Image, b: Image.Image) -> Alignment | None` (None if confidence < 0.5).

Algorithm (not determined by the tests): grayscale, downscale A to ≤ 1024 px long side; for each of 8 orientation variants of B and scale candidates s in a geometric series 0.25…1.0 (16 steps, then ±3 % refinement around best), resize B by s relative to A, zero-mean/unit-variance normalise, FFT phase correlation on A padded to `max` size → peak = translation; confidence = normalised cross-correlation of the overlapped region. Pick max confidence. Return coordinates in A's full-resolution pixels.

- [ ] Failing tests: identity → (0, False, 1.0, 0, 0, W, H, ≥0.95); crop of A at (300,200,600,400) then resized to 50 % → x,y within 4 px, w,h within 2 %; rotated 90 → rotation 90; mirrored → flipped True; unrelated → None.
- [ ] Implement; pass; time < 3 s per pair on 12 MP inputs (assert in test with generous 10 s bound); commit `feat: image alignment`.

### Task 6: Difference map, relation and find-source

**Files:** Create `compare/diffmap.py`, `compare/relate.py`, `compare/find_source.py`; Test `tests/compare/test_relate.py`, `tests/compare/test_find_source.py`

**Interfaces:**
- `diff_regions(a: Image.Image, b_aligned: Image.Image) -> tuple[np.ndarray, list[Region]]` where `Region(x, y, w, h, share: float)` — per-pixel max channel diff, Gaussian blur σ=2, threshold = max(30, 99th percentile of the background difference)… implementer chooses blur/threshold within: a 4 % pasted patch must be found, a q60 re-encode must yield no region > 0.5 %.
- `Tier = Literal["identical_bytes","identical_pixels","same_picture","derived","different"]`
- `@dataclass Comparison(a: Path, b: Path, tier: Tier, alignment: Alignment|None, regions: list[Region], changed_share: float, heatmap: Path|None, findings: list[Finding], hashes: dict)`
- `compare_images(a: Path, b: Path, exiftool, workdir: Path) -> Comparison` — tier order per spec 8.2; findings (check_id `"compare"`) include the summary sentence ("B appears to be a … copy of A" built from indicators: smaller/lower resolution, lower JPEG quality or software qtable [reuse `quantization.assess`], missing maker notes/GPS, later modify date, changed regions) with strength MODERATE when tier is derived and regions exist, WEAK otherwise; heat map PNG saved to `workdir/derived/`.
- `find_source(suspect: Path, pool: list[Path], cache: dict[str, tuple[int,int]] | None = None, top: int = 20, progress=None, cancel=None) -> list[SourceMatch]` with `SourceMatch(path, distance: int, alignment: Alignment|None, score: float)` sorted best first; `cache` keyed by `sha256:size` so case can persist it (Task 8 stores it in `case.folder/phash_cache.json`).

- [ ] Failing tests: `test_identical_bytes`, `test_identical_pixels_different_metadata` (copy + ExifTool tag change), `test_reencode_same_picture`, `test_crop_scale_derived_with_alignment`, `test_local_edit_region_found` (4 % patch → one region with share 0.03–0.06, finding mentions "changed"), `test_unrelated_different`, `test_summary_names_b_as_copy_when_b_smaller`, `test_find_source_ranks_original_first` (original among 200 generated distractor scenes; suspect = crop+reencode; rank 0).
- [ ] Implement; pass; commit `feat: comparison relation, difference map and find-source`.

### Task 7: Compare page and find-source UI

**Files:** Create `gui/pages/compare_page.py`, `gui/widgets/image_compare.py` (side-by-side synced zoom/pan, overlay opacity slider, swipe divider, heat map toggle with region boxes); Modify `main_window.py` (sidebar "Compare" between Examine and Recover), `pages/batch_view.py` and `pages/cases.py` (Compare selected → page), remove `dialogs/compare.py` usage (metadata diff becomes a tab on the page); Test `tests/gui/test_compare_page.py`

**Interfaces:** `ComparePage.compare(a: Path, b: Path)` (async, signal `ready(object)` with Comparison); tabs exactly `["Visual", "Differences", "Metadata", "Summary"]`; `ComparePage.find_source(suspect: Path, pool: list[Path])` shows ranked list; double-click → compare pair.

- [ ] Failing tests: compare corpus camera vs edited → `ready` emitted, Summary shows tier text, Metadata tab has `IFD0:Software` row; overlay slider changes blend (widget state value); find_source over corpus folder returns camera.jpg first for an edited crop.
- [ ] Implement; screenshots light/dark reviewed; commit `feat: compare page`.

### Task 8: Comparison and batch in reports

**Files:** Create `report/sections.py`; Modify `report/model.py` (`ReportModel.batch: list[dict]`, `comparisons: list[Comparison]`), `report/pdf.py`, `report/docx.py`, `gui/report_export.py` (accepts comparisons), `cli.py` (`compare A B --report OUT`, `find-source SUSPECT POOL_DIR [--case]`); Test `tests/report/test_v02_sections.py`

- [ ] Failing tests: PDF/DOCX text contains "Comparison", tier sentence, "changed"; batch summary table lists every file; methodology contains "Perceptual hash" and "Alignment" paragraphs; CLI `compare --report` exit 0 and PDF starts `%PDF`.
- [ ] Implement; pass; commit `feat: comparison and batch report sections`.

### Task 9: Container layer

**Files:** Create `extraction/__init__.py`, `extraction/container.py`, `extraction/tar_index.py`; Modify `core/models.py`; Test `tests/extraction/test_container.py`

**Interfaces:**
- `@dataclass(frozen=True) Member(path: str, size: int, mtime: datetime | None)` — `path` is the device-style path, forward slashes, no leading `./`.
- `class Container(Protocol)`: `kind: str` ("zip"|"ufdr"|"tar"|"tgz"|"folder"), `source: Path`, `members() -> Iterator[Member]`, `find_suffix(suffix: str) -> list[Member]`, `open(m: Member) -> BinaryIO`, `close()`.
- `open_container(path: Path, index_dir: Path | None) -> Container` — by suffix/content; `.ufdr` → `UfdrContainer` (ZIP; maps `<file ... path="…">` to the following `<item name="Local Path"><![CDATA[…]]>` using `iterparse`, backslashes → `/`, per UFDR2DIR (MIT) observation; falls back to raw ZIP names when no mapping); `.tar` → `TarContainer` (index built by one streaming pass into `index_dir/<key>.sqlite`, table `members(path TEXT PRIMARY KEY, offset INTEGER, size INTEGER, mtime REAL)`; key = sha256 of `size|mtime_ns|sha256(first 1 MiB)`); `.tar.gz/.tgz` → sequential mode (members listed by one pass; `open` re-streams; emit one warning via `logging`).
- `copy_out(c: Container, m: Member, dest_dir: Path, audit=None) -> CopiedMember` with `CopiedMember(member: Member, local: Path, hashes: Hashes)`; local name = sanitised member path (replace `<>:"|?*` and control chars with `_`, keep tree, cap each component at 120 chars and whole path at 240 by hashing the tail), hash while copying, re-hash local after; audit action `"copied_out"` with container path, member path, size, hashes.
- `EvidenceItem` gains `origin: dict[str, str] | None = None` (keys `container`, `container_key`, `member`) included in `to_dict/from_dict`; `examine(..., origin=None)` passes it through; `reverify(result)` re-reads the member from the container when `origin` is set (needs `tracelens.extraction.open_container`), else as today.
- `container_hash(path, progress=None, cancel=None) -> Hashes` (streaming; used in background).

- [ ] Failing tests: ZIP/UFDR/TAR/tgz/folder fixtures each list the same 5 device paths and read identical bytes; UFDR with `report.xml` maps `files/Image/abc.jpg` → `/private/var/mobile/Media/DCIM/100APPLE/IMG_0001.JPG`; TAR second open reuses index (monkeypatch the indexer to raise on second open); copy_out sanitises `private/var/mobile/a:b?.jpg` and audit keeps the original; original container sha256 + mtime unchanged after all operations; **Review Focus 1** name cases; **Review Focus 4**: 300k-entry ZIP listing peak < 128 MB (tracemalloc) — build the ZIP with empty members.
- [ ] Implement; pass; commit `feat: read-only extraction containers`.

### Task 10: Library location, iOS version, code table

**Files:** Create `extraction/locate.py`, `extraction/photos_schema.py`, `scripts/build_photos_codes.py`, `extraction/data/photos_codes.json`, `vendor/ileapp-ref/*`; Test `tests/extraction/test_locate_schema.py`

**Interfaces:**
- `@dataclass LibraryRef(kind: Literal["main","syndication","other"], name: str, db: Member, wal: Member|None, shm: Member|None, media_root: str)` — main: db suffix `mobile/Media/PhotoData/Photos.sqlite`, media_root = prefix + `mobile/Media/`; others: `mobile/Library/Photos/Libraries/<name>.photoslibrary/database/Photos.sqlite`, media_root = that library folder (`.../<name>.photoslibrary/`), kind "syndication" when name starts with `Syndication`.
- `find_libraries(c: Container) -> list[LibraryRef]`; `ios_version(c: Container) -> str | None` from `System/Library/CoreServices/SystemVersion.plist` (`ProductVersion`) under any prefix.
- `build_photos_codes.py`: parse each vendored ref file's `CASE <alias>.<COLUMN> WHEN n THEN 'label' … END` blocks for the columns listed below, map ref file → iOS major (Ph094→14, Ph095→15, Ph096→16, Ph097→17, Ph098→18, Ph126→26), clean labels (`'1-Native-Back-Camera-1'` → `"Native back camera"`, drop "StillTesting" entries), write `{ "<major>": { "<TABLE>.<COLUMN>": {"<n>": "<label>"} } , "_source": "iLEAPP <commit>, Scott Koenig research" }`. Columns: `ZADDITIONALASSETATTRIBUTES.ZIMPORTEDBY`, `ZASSET.ZSAVEDASSETTYPE`, `ZASSET.ZKIND`, `ZASSET.ZKINDSUBTYPE`, `ZASSET.ZTRASHEDSTATE`, `ZASSET.ZHIDDEN`, `ZASSET.ZFAVORITE`, `ZASSET.ZSYNDICATIONSTATE`, `ZASSET.ZCLOUDLOCALSTATE`, plus any `ZUNMANAGEDADJUSTMENT.ZADJUSTMENTFORMATIDENTIFIER` value list if present.
- `photos_schema.py`: `schema_family(con: sqlite3.Connection) -> Literal["ios14plus","pre14","unknown"]` (ZASSET table present → ios14plus; ZGENERICASSET → pre14); `map_major(ios: str | None, con) -> int` (version → nearest ≤ major in the table among 14,15,16,17,18,26; unknown version → infer: `ZSYNDICATIONSTATE` column present → 15 else 14, and record method "inferred from columns"); `decode(major: int, column: str, value) -> str` → label or `"unrecognised value N"`; `FIELDS`: list of (`label`, `table.column`) used by Task 11 (only columns that exist are selected — check with `PRAGMA table_info`).

- [ ] Failing tests: `find_libraries` on fixture with main + Syndication; `ios_version` reads a binary plist fixture; `decode(17, "ZADDITIONALASSETATTRIBUTES.ZIMPORTEDBY", 1) == "Native back camera"`, `decode(17, ..., 4) == "unrecognised value 4"` (StillTesting), `decode(17, ..., 99) == "unrecognised value 99"`; generated JSON contains majors 14,15,16,17,18,26 and `_source`; `schema_family` on a pre-14 fixture → "pre14".
- [ ] Implement; pass; commit `feat: library location, iOS version detection, verified code table`.

### Task 11: Photos.sqlite copy-out and asset query

**Files:** Create `extraction/photos_db.py`; Test `tests/extraction/test_photos_db.py` (fixtures in `tests/extraction/fixtures.py` building iOS-17-shaped DBs: tables `ZASSET`, `ZADDITIONALASSETATTRIBUTES`, `ZEXTENDEDATTRIBUTES`, `ZUNMANAGEDADJUSTMENT`, `ZINTERNALRESOURCE` with the column names used in vendored Ph097 ref)

**Interfaces:**
- `@dataclass Asset(pk: int, uuid: str|None, directory: str|None, filename: str|None, original_filename: str|None, kind: str, subtype: str, date_created: datetime|None, date_added: datetime|None, date_modified: datetime|None, tz_name: str|None, tz_offset_s: int|None, exif_timestamp: str|None, lat: float|None, lon: float|None, width: int|None, height: int|None, original_size: int|None, hidden: bool|None, favorite: bool|None, trashed: str, trashed_date: datetime|None, imported_by: str, imported_by_bundle: str|None, imported_by_name: str|None, saved_type: str, syndication: str|None, adjusted: bool, adjustment_time: datetime|None, editor_bundle: str|None, library: str, raw: dict[str, Any])`
- Core Data time: `coredata_to_utc(v: float|None) -> datetime|None` (seconds since 2001-01-01 UTC; None/0 → None).
- `class PhotosLibrary`: `open_library(c: Container, ref: LibraryRef, case_dir: Path, audit=None, ios: str|None=None) -> PhotosLibrary` (copy db/wal/shm via `copy_out` into `case_dir/extractions/<container_key[:12]>/<ref.name>/`, open the copy with `sqlite3.connect(copy)` — WAL applied to the copy; then `PRAGMA query_only=ON`); attributes `major`, `version_method`, `schema`, `status` ("ok"|"unsupported_schema"|"damaged"), `message`; methods `count() -> int`, `assets(offset=0, limit=None, where: dict|None=None) -> list[Asset]` (paged SQL; `where` keys: kind, trashed, hidden, has_location, imported_by, date_from, date_to, text), `asset_by_pk(pk) -> Asset`.
- Location sentinel: lat/lon of `-180.0` or `0,0` with NULL GPS flag → None (**Review Focus 3**).

- [ ] Failing tests: WAL-only rows visible (fixture commits rows with `journal_mode=WAL` and copies db+wal without checkpoint) and original db/wal/shm hashes unchanged; `coredata_to_utc(0)` None, `(6.0e8)` → 2020-01-05T10:40:00Z; sentinel location → None; NULL filename → `filename None`, UI string "not recorded" (assert helper `display(None) == "not recorded"`); pre-14 → status "unsupported_schema" with the exact message from Global Constraints; **Review Focus 2**: malformed DB bytes → status "damaged", message contains "could not be read"; WAL without SHM still opens; `assets(where={"imported_by": "Native back camera"})` filters.
- [ ] Implement; pass; commit `feat: write-protected Photos.sqlite access`.

### Task 12: Linking assets to files

**Files:** Create `extraction/link.py`; Test `tests/extraction/test_link.py`

**Interfaces:**
- `LinkStatus = Literal["present","missing","orphan"]`; `@dataclass Link(asset: Asset|None, member: Member|None, status: LinkStatus, method: Literal["device_path","name_size","examiner"], related: list[Member])`.
- `link_library(c: Container, lib: PhotosLibrary, ref: LibraryRef) -> LinkReport` with `LinkReport(links: list[Link], orphans: list[Member], counts: dict[str,int])` — present = `ref.media_root + directory + "/" + filename` exists; related = same-stem `.MOV` (Live Photo), `IMG_E<n>.*`, and `PhotoData/Mutations/<directory>/<stem>/Adjustments/*` / `Render*` members; orphans = files under `<media_root>DCIM/` matching image/video extensions with no asset and not in any `related` (**Review Focus 5**).
- `link_by_name_size(lib: PhotosLibrary, files: list[Path]) -> tuple[list[Link], list[tuple[Path, list[Asset]]]]` — returns confident links (exactly one asset whose `original_filename` or `filename` equals the file name, case-insensitive, AND `original_size == file size`) and ambiguous files with candidate assets.
- `link_manually(asset: Asset, file: Path) -> Link` (method "examiner").

- [ ] Failing tests: present/missing/orphan counts on fixture container; Live Photo MOV and Mutations render appear in `related`, not orphans; name+size unique → link; two candidates → ambiguous list, no link; size differs → no link.
- [ ] Implement; pass; commit `feat: asset-to-file linking`.

### Task 13: DB-vs-file cross-checks and iPhone page

**Files:** Create `checks/photos_db.py`, `gui/models/asset_model.py`, `gui/pages/iphone.py`; Modify `checks/base.py` (`CHECK_ORDER` add `"photos_db"` after `"timestamps"`, `CheckContext.asset: Asset|None = None`, `CheckContext.link_method: str|None = None`), `examine.py` (`examine(..., asset=None, link_method=None, origin=None)`), `main_window.py` (sidebar "iPhone" after Recover), `cli.py` (`iphone OPEN [--case DIR] [--list] [--examine-all]`); Tests `tests/checks/test_photos_db_check.py`, `tests/gui/test_iphone_page.py`

**Interfaces / behaviour:**
- Check `photos_db` (applies to all types; returns `[]` when `ctx.asset is None`): findings exactly:
  - DB created vs EXIF original differ > 2 s after applying DB tz offset (or EXIF offset) → SUSPICIOUS/MODERATE "Capture date differs from the Photos database", evidence both values + `adjusted`/`adjustment_time`; if `adjusted` true add "The Photos database records an adjustment of this asset" to summary.
  - DB location vs EXIF GPS > 50 m (haversine) → SUSPICIOUS/MODERATE "Location differs from the Photos database"; EXIF GPS missing but DB has location → NOTE/WEAK.
  - DB tz offset ≠ EXIF OffsetTimeOriginal → NOTE/WEAK.
  - Original file name ≠ current name, or original size ≠ file size → NOTE/WEAK with values.
  - Always one CONSISTENT/WEAK "Linked to Photos database asset" with library, method, imported_by, saved_type, bundle.
- `AssetModel(QAbstractTableModel)` pages through `PhotosLibrary.assets(offset, limit=500)` lazily (`canFetchMore/fetchMore`); never creates per-row widgets (**Review Focus 4**: test model with 50k fixture rows: rowCount after first fetch == 500, peak RSS delta < 150 MB).
- `IphonePage`: "Open extraction…" (file or folder) / "Open Photos.sqlite…" (+ optional media folder); library chooser (kind + name + iOS version + method); status line (counts present/missing/orphans); filters per `assets(where=…)`; detail panel (DB fields vs file metadata, thumbnail via copy_out to temp); buttons "Examine selected", "Examine all present assets" (bulk temp mode: read member into `tempfile`, examine with `origin`, save result, delete temp), "Compare with…", "Find source among this library"; tabs "Assets", "Missing files", "Orphan files", "Libraries".
- Container hashing runs in background when ≤ 50 GB, else a button "Hash container"; result shown and audited.

- [ ] Failing tests: check findings on fixture (date adjusted case → SUSPICIOUS + adjustment text; location 2 km off → SUSPICIOUS; matched → only CONSISTENT link finding); page opens fixture ZIP → libraries listed (main + Syndication), asset count shown, examine selected produces result with `item.origin["member"]` set; bulk examine leaves no temp files and keeps container hash unchanged; `reverify` on a member-origin result → True.
- [ ] Implement; screenshots reviewed; commit `feat: iPhone extraction page and DB cross-checks`.

### Task 14: Timeline explanation engine

**Files:** Create `analysis/__init__.py`, `analysis/time_explain.py`; Modify `examine.py` (after checks, append explanation findings, check_id `"time_explain"`), `gui/pages/examine.py` (Timeline tab: "Possible explanations" section above the table), `pyproject.toml` (`timezonefinder>=6.5`); Test `tests/analysis/test_time_explain.py`

**Interfaces:**
- `@dataclass Hypothesis(key: str, title: str, strength: Strength, support: list[str], against: list[str])`
- `explain(meta: Metadata, findings: list[Finding], asset: Asset|None = None, fs_times: dict[str, datetime]|None = None) -> list[Hypothesis]` — sorted by (strength rank, support count − against count) descending; only hypotheses with ≥ 1 support line returned.
- Keys and titles exactly: `date_edited` "Possible explanation: capture date edited after capture", `clock_wrong` "Possible explanation: camera clock or time-zone setting wrong", `tz_wrong_for_location` "Possible explanation: recorded time zone does not match the location", `stale_gps` "Possible explanation: GPS position was older than the photo", `gps_added` "Possible explanation: location added or copied later", `transferred` "Possible explanation: file was copied or re-saved (file dates only)".
- Converted to findings: status NOTE, strength = hypothesis strength, summary = title minus prefix, details = "Supports: …\nAgainst: …".
- Rules (thresholds pinned): sources "agree" within 5 s; "whole offset" = |delta| within 120 s of a multiple of 15 min; stale GPS = GPS earlier than capture by > 120 s and < 6 h; `tz_wrong_for_location`: `timezonefinder.timezone_at(lng, lat)` → `zoneinfo` offset at capture instant ≠ recorded offset; `date_edited` strength STRONG when (EXIF original disagrees with ≥ 2 mutually agreeing independent sources) and (seconds == 0 or DB `adjusted`), MODERATE when one of those, WEAK otherwise.

- [ ] Failing tests: **motivating example** (DTO `2025:10:22 17:54:00`, OffsetTimeOriginal `+02:00`, GPS `2025:10:22 12:54:44Z`, XMP CreateDate `2025:10:22 14:54:46`) → first hypothesis key `date_edited`, strength STRONG, support mentions "GPS" and "XMP" and ":00"; `clock_wrong` either absent or has an `against` line mentioning XMP; camera clock off by exactly 2 h with seconds preserved and XMP shifted the same → first `clock_wrong`; GPS 40 min earlier with consistent camera dates → `stale_gps`; GPS without GPSTimeStamp/HPositioningError and XMP-only location → `gps_added`; offset +01:00 at a Stockholm location in July → `tz_wrong_for_location`; file mtime 3 days after capture → `transferred` present, never first when EXIF conflict exists.
- [ ] Implement; pass; commit `feat: timeline explanation engine`.

### Task 15: Origin evidence

**Files:** Create `analysis/origin.py`; Modify `examine.py` (append origin findings, check_id `"origin"`), `gui/pages/examine.py` (new tab "Origin" after "Edits and integrity"); Test `tests/analysis/test_origin.py`

**Interfaces:** `origin_findings(path: Path, meta: Metadata, asset: Asset|None, item: EvidenceItem) -> list[Finding]`; helpers `read_macos_attrs(path) -> dict` (only on darwin: `os.listxattr`/`os.getxattr` for `com.apple.quarantine`, `com.apple.metadata:kMDItemWhereFroms`, `com.apple.metadata:kMDItemUserSharedReceivedTransport`, `…ReceivedSender`, `…ReceivedSenderHandle`; binary plists decoded with `plistlib`), `parse_quarantine(value: bytes) -> dict` (`flags;hex-time;agent;uuid`), `read_zone_identifier(path) -> dict` (only on Windows: open `str(path) + ":Zone.Identifier"` read-only; parse INI `ZoneId/ReferrerUrl/HostUrl`), `parse_zone_identifier(text: str) -> dict`, `name_pattern(name: str) -> str|None` (`IMG_E\d{4}` → "edited export from Apple Photos", `IMG_\d{4} \(\d+\)` → "duplicate copy name", `-WA\d{4}` → "WhatsApp naming", `IMG-\d{8}-WA\d{4}` → "WhatsApp naming", `Screenshot` → "screenshot naming"), plus Photos.sqlite import fields from `asset` and conversion traces (HEIC in DB original name but file is JPEG; Apple export Software; GPS missing while DB has location).
- Every finding NOTE/WEAK except AirDrop transport/quarantine agent `sharingd` (NOTE/MODERATE) and Photos DB `imported_by`/bundle (NOTE/MODERATE); each summary states its source; a closing NO_DATA finding "No transfer markers found" when nothing applies, details: "Copies exported through ZIP or forensic tools usually lose these markers; absence is not evidence."

- [ ] Failing tests: `parse_quarantine(b"0083;6571a3c0;sharingd;")` → agent sharingd + time; `parse_zone_identifier("[ZoneTransfer]\r\nZoneId=3\r\nHostUrl=https://x/y.jpg\r\n")`; name patterns; asset with `imported_by_bundle="com.apple.sharingd"`-style value surfaces as MODERATE with the raw value; conversion trace (DB original name `.HEIC`, file JPEG); empty case → NO_DATA with the absence sentence.
- [ ] Implement; pass; commit `feat: origin evidence`.

### Task 16: Reports for iPhone, explanations and origin

**Files:** Modify `report/sections.py`, `report/model.py` (`iphone: dict|None` with container, kind, hashes, iOS version + method, libraries and counts, examined-asset cross-check rows), `report/pdf.py`, `report/docx.py`, `METHODOLOGY_TEXT` (+ paragraphs: Extraction containers, Photos.sqlite (source of code meanings: iLEAPP/Scott Koenig; unrecognised values; validation status), Linking methods, Timeline explanations, Origin indicators, HEIC); Test `tests/report/test_v02_sections.py` (extend)

- [ ] Failing tests: report for a fixture extraction contains "iPhone extraction", iOS version, library names, counts, "Possible explanation", "Origin", link method; methodology contains "iLEAPP" and "unrecognised value"; no "fake"/"authentic".
- [ ] Implement; pass; commit `feat: v0.2 report sections`.

### Task 17: Packaging, docs, validation note

**Files:** Modify `pyproject.toml` (version `0.2.0`), `src/tracelens/__init__.py` (`__version__ = "0.2.0"`), `packaging/tracelens.spec` (`collect_data_files("timezonefinder")`, `collect_dynamic_libs("pillow_heif")`, data `extraction/data`), `README.md` (new features, iPhone workflow, credits iLEAPP/Scott Koenig/UFDR2DIR, validation status), `.github/workflows/build.yml` unchanged except smoke test also runs `tracelens-cli iphone tests/data/mini_extraction.zip --list` (add that small fixture file, generated by `scripts/make_mini_extraction.py`).

- [ ] Local PyInstaller build; frozen `tracelens-cli` examines a HEIC and lists the mini extraction; GUI starts offscreen.
- [ ] Push; CI green on all four platforms; download Windows artifact and verify `TraceLens.exe` subsystem 2 and `tracelens-cli.exe` subsystem 3.
- [ ] Commit `build: 0.2.0 packaging`.

### Task 18: Final verification

- [ ] Full suite green; end-to-end: open mini extraction in CLI → examine all → report PDF+DOCX; open both and look at the iPhone and explanation sections.
- [ ] Spec walk-through: G1–G9 and §2a decisions each ticked against a test or check; list gaps.
- [ ] Record in README "Validation status": synthetic fixtures structured from iLEAPP refs; real public reference extraction (Josh Hickman iOS images) validation to be run by the examiner — list exact steps.
