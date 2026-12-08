# TraceLens Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A GPL-3.0 desktop + CLI tool that examines images forensically (device, time, location, manipulation) and carves deleted images from disk images, exporting PDF/DOCX reports.

**Architecture:** Pure-Python engine package `tracelens` (no GUI imports) with bundled ExifTool as the metadata reader, one module per forensic check behind a registry, a signature+structure carver, and report writers. A PySide6 GUI and an argparse CLI both call the engine. PyInstaller builds per-OS packages in GitHub Actions.

**Tech Stack:** Python 3.11+, ExifTool 13.64 (Perl), Pillow, numpy, PySide6, reportlab, python-docx, c2pa-python, libewf-python (optional), pytest.

**Spec:** `docs/superpowers/specs/2026-12-08-tracelens-design.md`

## Global Constraints

- Licence GPL-3.0-or-later; `LICENSE` file + SPDX header `# SPDX-License-Identifier: GPL-3.0-or-later` in every source file.
- Python >= 3.11. Windows 10/11 and macOS 12+ targets; Linux must also run (dev/CI).
- Evidence files are opened read-only (`open(path, "rb")`); nothing is ever written next to or into an original.
- Fully offline: no network calls anywhere in the engine. The GUI map may load online tiles only when the user enables "Online map" in Settings (default off).
- Finding statuses exactly: `CONSISTENT, NOTE, SUSPICIOUS, MANIPULATION_INDICATED, NO_DATA`; strengths exactly `STRONG, MODERATE, WEAK`.
- No single authenticity score and no "fake"/"authentic" wording anywhere in UI or reports. ELA findings are always status `NOTE`.
- Hashes: MD5, SHA-1, SHA-256 at intake, re-verified before report export.
- Report formats: PDF and DOCX with identical sections.
- Status colours: green consistent, amber note/suspicious, red manipulation indicated, grey no data; always paired with icon + text.

## Review Focus

1. **Very large inputs** (multi-GB disk images, 100 MP images): hashing and carving must stream in fixed-size blocks; memory must stay bounded (< 512 MB). Test in Task 2 and Task 11.
2. **Non-ASCII and Windows paths** (`Bilder/Ölandsresa å.jpg`): ExifTool must receive filenames correctly (`-charset filename=utf8`). Test in Task 3.
3. **Corrupt, truncated or zero-byte files**: every check returns `NO_DATA`/`NOTE` findings instead of raising; examination never crashes. Test in Task 5 (registry wraps exceptions) and Task 7.
4. **Non-JPEG inputs** (PNG, HEIC, RAW): JPEG-only checks return a single `NO_DATA` finding "Not applicable to <type>". Test in Task 8.
5. **Originals untouched**: SHA-256 and mtime of the evidence file are identical before and after `examine()` and report export. Test in Task 6.

---

## File Structure

```
pyproject.toml                      deps, entry points tracelens / tracelens-gui
LICENSE                             GPL-3.0 text
vendor/exiftool/                    Image-ExifTool pure Perl (exiftool + lib/) — macOS/Linux
vendor/exiftool-win/                exiftool-13.64_64 bundle from user zip — Windows
src/tracelens/__init__.py           __version__ = "0.1.0"
src/tracelens/core/models.py        Status, Strength, Finding, Hashes, EvidenceItem, ExamResult
src/tracelens/core/evidence.py      hashing, read-only intake, file-type sniffing
src/tracelens/core/audit.py         append-only audit log
src/tracelens/core/case.py          case folder + sqlite
src/tracelens/metadata/exiftool.py  ExifTool process wrapper
src/tracelens/metadata/meta.py      Metadata accessor
src/tracelens/checks/base.py        CheckContext, Check protocol, registry, run_checks
src/tracelens/checks/*.py           one file per check (ids below)
src/tracelens/checks/data/qtables.json  quantisation fingerprint DB
src/tracelens/examine.py            examine() orchestration
src/tracelens/report/model.py       ReportOptions, build_report_model
src/tracelens/report/pdf.py         write_pdf
src/tracelens/report/docx.py        write_docx
src/tracelens/carve/sources.py      RawSource, EwfSource, DeviceSource, open_source
src/tracelens/carve/formats/*.py    per-format end-finders
src/tracelens/carve/scanner.py      carve()
src/tracelens/cli.py                CLI
src/tracelens/gui/...               PySide6 app
tests/conftest.py                   corpus fixtures (built with Pillow + ExifTool)
tests/...                           mirrors src
scripts/build_qtables.py            derive qtables.json from vendor JPEGDigest.pm
packaging/tracelens.spec            PyInstaller spec
.github/workflows/build.yml         CI build matrix
```

Check ids (file names in `checks/`): `integrity`, `structure`, `device`, `timestamps`, `software`, `quantization`, `thumbnail`, `double_jpeg`, `ela`, `c2pa`, `gps`, `stripping`.

---

### Task 1: Project skeleton, vendored ExifTool, models

**Files:**
- Create: `pyproject.toml`, `LICENSE`, `README.md`, `src/tracelens/__init__.py`, `src/tracelens/core/models.py`, `vendor/exiftool/**`, `vendor/exiftool-win/**`
- Test: `tests/core/test_models.py`

**Interfaces:**
- Produces:
  - `class Status(str, Enum)`: values as in Global Constraints; `Status.severity -> int` (CONSISTENT 0, NO_DATA 0, NOTE 1, SUSPICIOUS 2, MANIPULATION_INDICATED 3).
  - `class Strength(str, Enum)`: STRONG, MODERATE, WEAK.
  - `@dataclass Finding(check_id: str, title: str, status: Status, strength: Strength, summary: str, details: str = "", evidence: dict[str, Any] = {})` with `to_dict()` / `Finding.from_dict()`.
  - `@dataclass(frozen=True) Hashes(md5: str, sha1: str, sha256: str)`.
  - `@dataclass EvidenceItem(path: Path, size: int, hashes: Hashes, detected_type: str, extension: str, mtime: datetime, ctime: datetime, atime: datetime, intake_time: datetime)`.
  - `@dataclass ExamResult(item: EvidenceItem, metadata: dict[str, Any], findings: list[Finding], derived: dict[str, Path], tool_versions: dict[str, str])` with `attention_count -> int` (findings with severity >= 2).

- [ ] **Step 1:** Copy `exiftool_files/exiftool.pl` → `vendor/exiftool/exiftool` and `exiftool_files/lib/` → `vendor/exiftool/lib/`; copy the whole `exiftool-13.64_64/` folder → `vendor/exiftool-win/`. Verify `perl vendor/exiftool/exiftool -ver` prints `13.64`.
- [ ] **Step 2:** Write `pyproject.toml` (src layout, deps: pillow, numpy, PySide6-Essentials, reportlab, python-docx, c2pa-python; extras `ewf = ["libewf-python"]`, `dev = ["pytest", "pytest-qt"]`; scripts `tracelens = "tracelens.cli:main"`, `tracelens-gui = "tracelens.gui.app:main"`), GPL `LICENSE`, `pip install -e .[dev]`.
- [ ] **Step 3: Failing tests** `test_finding_roundtrip` (to_dict→from_dict equal), `test_status_severity` (MANIPULATION_INDICATED.severity == 3, NO_DATA.severity == 0), `test_attention_count` (2 SUSPICIOUS + 1 CONSISTENT → 2).
- [ ] **Step 4:** Implement `models.py`; run `pytest tests/core -v` → PASS.
- [ ] **Step 5:** `git init`, commit `feat: project skeleton, vendored ExifTool, core models`.

### Task 2: Evidence intake (hashing, read-only, type sniffing) + audit log

**Files:** Create `src/tracelens/core/evidence.py`, `src/tracelens/core/audit.py`; Test `tests/core/test_evidence.py`, `tests/core/test_audit.py`

**Interfaces:**
- Produces:
  - `hash_stream(fp: BinaryIO, block: int = 4 * 1024 * 1024, progress: Callable[[int], None] | None = None) -> Hashes`
  - `hash_file(path: Path, progress=None) -> Hashes`
  - `sniff_type(head: bytes) -> str` returning one of `jpeg png gif bmp tiff webp heic avif dng cr2 cr3 nef arw orf rw2 raf mp4 mov unknown` (TIFF-based RAW refined by make tags later; `sniff_type` returns `tiff` for II*/MM*, `cr2` when bytes 8:10 == b"CR", `orf` for `IIRO`, `rw2` for `IIU\x00`, `raf` for `FUJIFILMCCD-RAW`; ISO-BMFF by `ftyp` brand: heic/heix/mif1→heic, avif→avif, crx→cr3, qt→mov, others→mp4).
  - `intake(path: Path) -> EvidenceItem`
  - `class AuditLog(path: Path)`: `write(action: str, **fields) -> None` appends one JSON line `{"ts": ISO-8601 UTC, "action":..., "tool_version":..., **fields}`; `entries() -> list[dict]`.

- [ ] **Step 1: Failing tests:** `test_hash_known_vector` (b"abc" → md5 `900150983cd24fb0d6963f7d28e17f72`, sha256 `ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad`); `test_hash_streams_large_file` (write 300 MB sparse file, hash it, assert `tracemalloc` peak < 64 MB); `test_sniff_types` (parametrised heads for every listed type); `test_intake_extension_mismatch` (PNG bytes named `.jpg` → detected_type `png`, extension `jpg`); `test_audit_append_only` (two writes → two lines, first unchanged).
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS. **Step 5:** Commit `feat: evidence intake and audit log`.

### Task 3: ExifTool wrapper + Metadata accessor; test corpus fixtures

**Files:** Create `src/tracelens/metadata/exiftool.py`, `src/tracelens/metadata/meta.py`, `tests/conftest.py`; Test `tests/metadata/test_exiftool.py`, `tests/metadata/test_meta.py`

**Interfaces:**
- Produces:
  - `find_exiftool() -> list[str]` command prefix: Windows → (not `exiftool(-k).exe`, which waits for a keypress) `[vendor/exiftool-win/exiftool_files/perl.exe, vendor/exiftool-win/exiftool_files/exiftool.pl]`; else `["perl", vendor/exiftool/exiftool]`. Resolves vendor dir via `sys._MEIPASS` when frozen.
  - `class ExifTool` (context manager): persistent `-stay_open True -@ -` process; `read(path: Path) -> dict[str, Any]` using exact args `["-json", "-G1", "-a", "-u", "-n", "-charset", "filename=utf8", "-api", "LargeFileSupport=1", str(path)]`; `read_binary(path, tag: str) -> bytes | None` (`-b -<tag>`); `version -> str`; `write_for_tests(path, args: list[str])` (only used by fixtures; runs a separate one-shot process with `-overwrite_original`).
  - `class Metadata(raw: dict)`: `get(*keys: str, default=None)` — each key is `"Group:Tag"` or `"*:Tag"` (any group); returns first match. `groups() -> dict[str, dict[str, Any]]`; `has_group(name) -> bool`.
- Fixtures in `tests/conftest.py` (session-scoped, built in tmp dir with Pillow then ExifTool tags): `camera_jpeg` (Make=Apple, Model="iPhone 15 Pro", DateTimeOriginal/CreateDate/ModifyDate all `2026:03:12 14:03:11`, OffsetTimeOriginal `+01:00`, GPS 59.3293 N 18.0686 E, GPSDateStamp/TimeStamp `2026:03:12 13:03:11`, embedded thumbnail of the same picture, quality 92), `edited_jpeg` (same, pixels altered, original thumbnail kept, Software "Adobe Photoshop 26.1", ModifyDate `2026:03:14 09:00:00`, re-saved quality 85), `stripped_jpeg` (no EXIF), `appended_jpeg` (camera_jpeg + b"PK\x03\x04" zip bytes after EOI), `png_file`, `truncated_jpeg` (first 60 %), `empty_file`, `unicode_jpeg` (copy of camera_jpeg named `Ölandsresa å.jpg`).

- [ ] **Step 1: Failing tests:** `test_version` (== "13.64"), `test_read_camera` (`meta.get("IFD0:Make") == "Apple"`, `"*:Model"` == "iPhone 15 Pro"), `test_unicode_path` (reads `unicode_jpeg`, Make == "Apple"), `test_read_binary_thumbnail` (starts with b"\xff\xd8"), `test_any_group_lookup`, `test_empty_file_returns_dict` (no exception, returns dict with `"ExifTool:Error"` or empty).
- [ ] **Step 2–4:** fail → implement → pass. **Step 5:** Commit `feat: ExifTool wrapper, metadata accessor, test corpus`.

### Task 4: Check framework and registry

**Files:** Create `src/tracelens/checks/base.py`, `src/tracelens/checks/__init__.py`; Test `tests/checks/test_base.py`

**Interfaces:**
- Produces:
  - `@dataclass CheckContext(item: EvidenceItem, meta: Metadata, exiftool: ExifTool, workdir: Path)` with cached helpers `data() -> bytes` (read-only, whole file, only for files ≤ 512 MB else raises `TooLarge`), `image() -> PIL.Image.Image | None`, `is_jpeg -> bool`.
  - `class Check(Protocol)`: `id: str`, `title: str`, `applies_to: set[str] | None` (None = all types), `run(ctx) -> list[Finding]`.
  - `register(check_cls)` decorator; `all_checks() -> list[Check]` in registration order of the id list above.
  - `run_checks(ctx, ids: list[str] | None = None) -> list[Finding]`: skips inapplicable checks by emitting one `NO_DATA` finding `"Not applicable to <TYPE>"`; wraps exceptions into a `NOTE`/`WEAK` finding `"Check could not complete: <ExcName>"` with traceback in `details`.
  - `not_applicable(check, type) -> Finding` helper; `no_data(check, summary) -> Finding` helper.

- [ ] Steps: failing tests `test_exception_becomes_note`, `test_not_applicable_for_png`, `test_registry_order` → implement → pass → commit `feat: check framework`.

### Task 5: Checks — integrity, structure, device

**Files:** Create `checks/integrity.py`, `checks/structure.py`, `checks/device.py`; Test `tests/checks/test_integrity.py`, `test_structure.py`, `test_device.py`

**Behaviour (pinned values):**
- `integrity`: always one `CONSISTENT`/`STRONG` finding "Hashes recorded at intake" with evidence `{md5, sha1, sha256, size}`.
- `structure`:
  - detected type ≠ extension (jpg/jpeg/jpe equivalent; tif/tiff) → `SUSPICIOUS`/`STRONG` "File extension does not match content".
  - JPEG: walk markers from SOI; bytes after the first EOI that closes the primary image (ignore embedded thumbnails/MPF previews — locate primary EOI by parsing segment lengths and SOS entropy data) → if trailing length > 16 bytes: `SUSPICIOUS`/`STRONG` "Data found after end of image", evidence `{offset, length, trailing_type: sniff_type(trailing[:32])}`. Missing EOI → `NOTE`/`STRONG` "File is truncated".
  - otherwise one `CONSISTENT`/`MODERATE` "File structure is well-formed".
- `device`: evidence `{make, model, serial (BodySerialNumber|SerialNumber|InternalSerialNumber), lens (LensModel|LensID), software, firmware}`; Make+Model present → `CONSISTENT`/`MODERATE` "Captured with <Make> <Model>"; none → `NO_DATA` "No camera information"; Make present but no MakerNotes group (ExifTool groups starting with the maker name, e.g. `Apple`, `Canon`, `Nikon`, `Sony`, `Samsung`… or `ExifIFD:MakerNoteUnknown`) → additional `NOTE`/`MODERATE` "Maker notes missing — often removed by editing or re-saving software".

- [ ] Failing tests: `test_integrity_records_hashes`; `test_appended_zip_detected` (appended_jpeg → SUSPICIOUS, evidence.trailing_type == "unknown" or "zip" — extend `sniff_type` with `zip` for `PK\x03\x04`); `test_camera_structure_ok`; `test_truncated` (NOTE "truncated"); `test_extension_mismatch`; `test_device_identified` (summary contains "Apple iPhone 15 Pro"); `test_device_none_for_stripped` (NO_DATA).
- [ ] Implement → pass → commit `feat: integrity, structure, device checks`.

### Task 6: examine() orchestration

**Files:** Create `src/tracelens/examine.py`; Test `tests/test_examine.py`

**Interfaces:**
- Produces `examine(path: Path, exiftool: ExifTool, workdir: Path, audit: AuditLog | None = None, check_ids: list[str] | None = None) -> ExamResult` — intake → read metadata → run_checks → write audit entries `intake`, `examined` (with sha256 and finding counts).
- `reverify(result: ExamResult) -> bool` (re-hash, compare sha256).

- [ ] Failing tests: `test_examine_camera` (result.findings non-empty, metadata has "IFD0:Make"); `test_original_untouched` (sha256 + mtime_ns equal before/after examine — **Review Focus 5**); `test_examine_empty_file_no_crash` (**Review Focus 3**); `test_audit_written`.
- [ ] Implement → pass → commit `feat: examine orchestration`.

### Task 7: Checks — timestamps, software, gps, stripping

**Files:** Create `checks/timestamps.py`, `checks/software.py`, `checks/gps.py`, `checks/stripping.py`; Tests alongside.

**Behaviour:**
- `timestamps`: collect sources → list of `(source_label, tag, datetime_aware_or_naive)` from `ExifIFD:DateTimeOriginal`, `ExifIFD:CreateDate`, `IFD0:ModifyDate`, `XMP-*:DateCreated/CreateDate/ModifyDate/MetadataDate`, `IPTC:DateCreated+TimeCreated`, `GPS:GPSDateStamp+GPSTimeStamp` (UTC), `QuickTime:CreateDate` (UTC), maker-note dates, `System:FileModifyDate`. Apply `ExifIFD:OffsetTime*` when present. Evidence `timeline: list[{source, tag, value_iso}]` sorted.
  Findings: original time = DateTimeOriginal else CreateDate → `CONSISTENT`/`MODERATE` "Original capture time <iso>"; ModifyDate − original > 60 s → `SUSPICIOUS`/`MODERATE` "Modified <delta> after capture"; ModifyDate < original by > 60 s → `SUSPICIOUS`/`STRONG` "Modify date earlier than capture"; GPS UTC vs local differs by amount that is not a whole 15-minute offset within ±14 h, or ≠ OffsetTimeOriginal by > 120 s → `SUSPICIOUS`/`MODERATE` "GPS time disagrees with camera time"; XMP/IPTC creation differing from DateTimeOriginal > 2 s → `NOTE`/`WEAK`. No dates → `NO_DATA`.
  Parsing must accept `YYYY:MM:DD HH:MM:SS[.fff][±HH:MM|Z]` and ignore `0000:00:00 00:00:00`.
- `software`: patterns list (case-insensitive) in `checks/software.py` `EDITOR_PATTERNS`: Photoshop, Lightroom, GIMP, Affinity, Pixelmator, Snapseed, PicsArt, Facetune, Paint.NET, Capture One, Luminar, Canva, Photopea, ACDSee, darktable, RawTherapee, Krita, Windows Photo Editor, "Adobe", "Picasa". Search IFD0:Software, XMP-xmp:CreatorTool, XMP-xmpMM:History*, Photoshop group presence, ICC-header:ProfileCreator. Match → `SUSPICIOUS`/`STRONG` "Saved by editing software: <name>" (evidence list of hits). Photoshop IRB present without Software → `SUSPICIOUS`/`MODERATE`. None → `CONSISTENT`/`WEAK` "No editing software traces".
- `gps`: lat/lon (signed via `-n`), altitude, direction, `GPS:GPSMapDatum`; present → `CONSISTENT`/`MODERATE` "Location recorded" with evidence `{lat, lon, alt, direction, osm_url}` (URL text only — no fetch); none → `NO_DATA`. Lat outside ±90 / lon outside ±180 or exactly 0,0 → `SUSPICIOUS`/`MODERATE`.
- `stripping`: make in {Apple, samsung, Google, Canon, NIKON CORPORATION, SONY, FUJIFILM, OLYMPUS*, Panasonic, HUAWEI, Xiaomi, OnePlus} and missing ≥ 2 of `ExifIFD:ExposureTime, ExifIFD:FNumber, ExifIFD:ISO, ExifIFD:FocalLength, ExifIFD:DateTimeOriginal` → `NOTE`/`MODERATE` "Camera metadata incomplete". No EXIF at all on a JPEG → `NOTE`/`WEAK` "No camera metadata — typical of screenshots, social media or messaging apps".

- [ ] Failing tests: `test_timestamps_camera_consistent`; `test_timestamps_edited_modified_after` (delta "1 day" substring); `test_gps_vs_local_ok` (+01:00 & 1 h difference → no SUSPICIOUS); `test_gps_time_mismatch` (fixture variant with GPSTimeStamp shifted 37 min); `test_software_photoshop` (edited_jpeg → SUSPICIOUS STRONG "Adobe Photoshop"); `test_gps_present` (lat≈59.3293); `test_stripped_note`.
- [ ] Implement → pass → commit `feat: timestamp, software, gps, stripping checks`.

### Task 8: Checks — quantization fingerprint, thumbnail comparison

**Files:** Create `scripts/build_qtables.py`, `src/tracelens/checks/data/qtables.json`, `checks/quantization.py`, `checks/thumbnail.py`; Tests alongside.

**Behaviour:**
- `build_qtables.py`: parse `vendor/exiftool/lib/Image/ExifTool/JPEGDigest.pm` `%PrintConv` hash (`'<md5>' => '<description>'` and `'<md5>:<subsampling>' => ...`) into JSON `{digest: description}`. ExifTool's digest = MD5 of the DQT table bytes as ExifTool computes them (`JPEGDigest` composite); obtain the file's digest by calling ExifTool with `-JPEGDigest` (`-api RequestTags=JPEGDigest`) rather than recomputing, and also read `JPEGQualityEstimate`.
- `quantization` (applies_to {"jpeg"}): read `Composite:JPEGDigest` + `Composite:JPEGQualityEstimate`. Lookup description. Description mentions editor/library (Photoshop, GIMP, libjpeg/IJG "Standard", Paint.NET, etc. — reuse `EDITOR_PATTERNS` + "Standard" + "IJG") while Make is a camera → `SUSPICIOUS`/`MODERATE` "Compression tables match <desc>, not a camera"; description mentions camera matching Make → `CONSISTENT`/`MODERATE`; unknown → `NOTE`/`WEAK` "Compression fingerprint not in database" with quality estimate.
- `thumbnail` (applies_to {"jpeg","tiff","dng","cr2","nef","arw","orf","rw2","raf"}): `exiftool.read_binary(path, "ThumbnailImage")` (fallback `PreviewImage`); none → `NO_DATA`. Resize main image (EXIF-orientation applied to both) to thumbnail size, grayscale, compute SSIM (numpy implementation, 8×8 windows) and aspect-ratio difference. SSIM ≥ 0.80 → `CONSISTENT`/`STRONG`; 0.55–0.80 → `SUSPICIOUS`/`MODERATE`; < 0.55 or aspect differs > 3 % → `MANIPULATION_INDICATED`/`STRONG` "Embedded thumbnail shows different content". Save side-by-side PNG to `workdir/derived/<sha256[:12]>_thumb_compare.png`, path in evidence `figure`.

- [ ] Failing tests: `test_build_qtables_nonempty` (> 1000 entries); `test_quant_not_applicable_png` (**Review Focus 4**); `test_quant_pillow_saved_flags_library` (camera_jpeg made with Pillow + Make Apple → SUSPICIOUS or NOTE, never CONSISTENT); `test_thumbnail_match` (camera_jpeg → CONSISTENT, threshold value in evidence); `test_thumbnail_mismatch` (edited_jpeg with strong pixel change → MANIPULATION_INDICATED); `test_thumbnail_none_stripped` (NO_DATA).
- [ ] Implement → pass → commit `feat: quantization and thumbnail checks`.

### Task 9: Checks — double JPEG, ELA, C2PA

**Files:** Create `checks/double_jpeg.py`, `checks/ela.py`, `checks/c2pa_check.py` (id `c2pa`); Tests alongside.

**Behaviour:**
- `double_jpeg` (jpeg): decode luminance DCT coefficients is not exposed by Pillow → compute blockwise DCT (numpy, 8×8, on Y channel, aligned grid) of the decoded image, divide by the file's first quant table (from Pillow `im.quantization[0]`), take histograms of rounded coefficients for low-frequency positions (1,0),(0,1),(1,1),(2,0),(0,2); compute periodicity score = mean ratio of FFT peak (excluding DC) to mean spectrum magnitude. Score > threshold `DOUBLE_JPEG_THRESHOLD` (tune on corpus: single-compressed camera_jpeg vs camera_jpeg re-saved q92→q75; record chosen value in module docstring) → `SUSPICIOUS`/`MODERATE` "Signs of double JPEG compression"; else `CONSISTENT`/`WEAK`. To bound time, compute on the central 2048×2048 crop aligned to the 8×8 grid.
- `ela` (jpeg): re-save at quality 90 in memory, abs difference × scale (auto so 99th percentile → 255), save `derived/<sha12>_ela.png`; one `NOTE`/`WEAK` finding "Error level analysis image generated" with summary text: "ELA highlights areas with different compression history. It is a visual aid for the examiner and is not proof of editing." evidence `figure`.
- `c2pa`: use `c2pa.Reader` from c2pa-python on the file; no manifest → `NO_DATA` "No Content Credentials (C2PA)"; manifest valid → `CONSISTENT`/`STRONG` with claim generator, signer, actions list; validation errors → `MANIPULATION_INDICATED`/`STRONG` with error codes. Import failure → `NO_DATA` "C2PA library unavailable".

- [ ] Failing tests: `test_double_jpeg_single_vs_double` (double score > single score; flags double); `test_ela_writes_png_and_note`; `test_c2pa_none` (camera_jpeg → NO_DATA). C2PA-signed sample: generate with `c2pa.Builder` + test cert from the library's test fixtures if available; else mark `pytest.skip` with reason.
- [ ] Implement → pass → commit `feat: double JPEG, ELA, C2PA checks`.

### Task 10: Reports — PDF and DOCX

**Files:** Create `src/tracelens/report/model.py`, `report/pdf.py`, `report/docx.py`; Test `tests/report/test_reports.py`

**Interfaces:**
- `@dataclass ReportOptions(case_number: str = "", examiner: str = "", organisation: str = "", logo: Path | None = None, include_metadata_appendix: bool = True, include_audit: bool = True, include_figures: bool = True)`
- `build_report_model(results: list[ExamResult], options: ReportOptions, audit: AuditLog | None) -> ReportModel` — sections in this order: Cover, Evidence & hashes (with re-verification result per item via `reverify`), Summary per item (attention count, device, original time, location), Findings (grouped by item, ordered by severity desc, each with status, strength, summary, details), Timeline table, Figures (thumbnail compare, ELA), Metadata appendix (Group/Tag/Value), Audit log excerpt, Methodology & limitations (fixed text in `model.py` `METHODOLOGY_TEXT`, lists each check and its limits; must state that findings indicate, not prove).
- `write_pdf(model: ReportModel, out: Path) -> Path`, `write_docx(model: ReportModel, out: Path) -> Path`. Both write to `out` only; refuse if `out` equals any evidence path.

- [ ] Failing tests: `test_pdf_contains_sections` (extract text with `pypdf` (dev dep) — contains "Evidence", "Findings", sha256 of camera_jpeg, "Methodology"); `test_docx_contains_sections` (python-docx paragraphs/tables contain same); `test_no_fake_wording` (neither output contains "fake" or "authentic" case-insensitive); `test_report_refuses_evidence_path`; `test_reverify_shown`.
- [ ] Implement → pass → commit `feat: PDF and DOCX reports`.

### Task 11: Carving — sources and format end-finders

**Files:** Create `carve/sources.py`, `carve/formats/__init__.py`, `carve/formats/{jpeg,png,gif,bmp,tiff,webp,isobmff}.py`; Tests `tests/carve/test_formats.py`, `test_sources.py`

**Interfaces:**
- `class Source(Protocol)`: `size: int`, `read(offset: int, length: int) -> bytes`, `close()`, `description: str`.
- `RawSource(path)`, `EwfSource(paths: list[Path])` (libewf `pyewf`; raise `ImportError` with message "E01 support requires libewf-python" if missing), `DeviceSource(device: str)` (opens `\\.\PhysicalDriveN` / `/dev/rdiskN` read-only, sector-aligned reads of 512-multiple), `open_source(path_or_device: str) -> Source` (by extension `.E01/.Ex01` → EWF), `list_devices() -> list[dict]` (best effort per OS; may return []).
- `@dataclass FormatSpec(name: str, ext: str, headers: list[tuple[int, bytes]], max_size: int, find_end: Callable[[Source, int, int], EndResult])` where `EndResult(length: int | None, complete: bool)`; `FORMATS: dict[str, FormatSpec]`.
  - jpeg: header `FF D8 FF` (E0/E1/DB/EE...), walk segments; after SOS scan for `FF D9` not preceded by RST/stuffing; nested JPEGs (EXIF thumbnails) handled by depth counting of SOI/EOI inside APP1 segment-length skipping; max 64 MB.
  - png: signature, chunk walk to IEND+CRC; max 256 MB.
  - gif: `GIF87a/GIF89a`, block walk to `0x3B`; max 64 MB.
  - bmp: `BM` + declared size sanity (size ≥ 54, reserved == 0); max 256 MB.
  - tiff/RAW: `II*\0`/`MM\0*`; end = max over IFD entries of (offset+count*size) and strip/tile offsets+bytecounts, following SubIFDs/EXIF IFD; max 256 MB; ext refined `cr2`/`nef`/`arw`/`dng` by Make tag when readable, else `tif`.
  - webp: `RIFF....WEBP` declared size + 8.
  - isobmff (heic/avif/mp4/mov/cr3): `ftyp` at offset 4; walk top-level boxes (size, 64-bit largesize, size 0 = to end → incomplete) until an unknown box type or size overflow; ext by brand; max 4 GB.
- Each `find_end` reads in ≤ 1 MB windows (**Review Focus 1**).

- [ ] Failing tests per format: build a byte blob `noise + fileA + noise + fileB` in memory (`MemorySource` test helper), assert `find_end` returns exact length for each corpus file (generate png/gif/bmp/webp/tiff with Pillow; jpeg with embedded thumbnail; HEIC skipped unless pillow-heif present → build synthetic ISO-BMFF with ftyp heic + meta + mdat boxes); truncated file → `complete=False`; garbage after header → `length=None`.
- [ ] Implement → pass → commit `feat: carving sources and format parsers`.

### Task 12: Carving scanner + recovery output

**Files:** Create `carve/scanner.py`; Test `tests/carve/test_scanner.py`

**Interfaces:**
- `@dataclass CarvedFile(index: int, offset: int, length: int, format: str, path: Path, sha256: str, complete: bool, decodes: bool)`
- `carve(source: Source, outdir: Path, formats: list[str] | None = None, block_size: int = 512, progress: Callable[[int, int, int], None] | None = None, cancel: threading.Event | None = None, audit: AuditLog | None = None) -> list[CarvedFile]` — reads source in 8 MB chunks with header-length overlap, checks headers only at `block_size`-aligned offsets (PhotoRec behaviour; `block_size=1` for unaligned scan), on hit calls `find_end`, writes `outdir/<offset:012d>_<index>.<ext>` (`.partial.<ext>` when incomplete), then skips past the carved file. Writes `outdir/recovery.csv` (index, offset, length, format, sha256, complete, decodes) and audit `carved` entries. `decodes` = Pillow `verify()` success (non-image formats: None→False).
- Refuses only if `outdir` is on the same physical device path as a DeviceSource (compare `os.stat(...).st_dev` where possible) to avoid overwriting deleted data; raises `ValueError("Output folder must be on a different drive than the source")`.

- [ ] Failing tests: `test_carve_synthetic_disk` (build a 20 MB FAT32 image with `mkfs.fat` if available, else raw blob with files at 512-aligned offsets; delete files by zeroing dir entries; carve → recovered sha256 set == original set); `test_carve_partial`; `test_cancel_stops`; `test_memory_bounded` (200 MB sparse source, tracemalloc peak < 64 MB).
- [ ] Implement → pass → commit `feat: carving scanner`.

### Task 13: Cases, batch, compare, CLI

**Files:** Create `core/case.py`, `src/tracelens/compare.py`, `src/tracelens/cli.py`; Tests `tests/core/test_case.py`, `tests/test_cli.py`, `tests/test_compare.py`

**Interfaces:**
- `class Case`: `Case.create(folder: Path, case_number: str, examiner: str, notes: str = "") -> Case`, `Case.open(folder) -> Case`, properties `audit: AuditLog`, `derived_dir: Path`, `recovered_dir: Path`; `add_result(result: ExamResult)`, `results() -> list[ExamResult]` (sqlite `evidence.sqlite`, tables `items`, `findings`, JSON columns), `case.json` holds metadata.
- `compare_metadata(a: Metadata, b: Metadata) -> list[tuple[str, Any, Any]]` (keys differing or missing on one side, sorted).
- CLI (`argparse`):
  - `tracelens examine FILE... [--case DIR] [--json OUT] [--report OUT.pdf|OUT.docx]`
  - `tracelens batch FOLDER [--case DIR] [--csv OUT]`
  - `tracelens recover SOURCE --out DIR [--formats jpeg,png,...] [--examine]`
  - `tracelens report --case DIR --out FILE.(pdf|docx) [--examiner NAME] [--case-number N]`
  - `tracelens compare A B`
  - Exit code 0 success, 2 usage, 1 error. Console output: one line per finding `[STATUS] title (STRENGTH)`.

- [ ] Failing tests: `test_case_roundtrip`; `test_cli_examine_prints_findings` (subprocess `python -m tracelens.cli examine camera_jpeg` contains "Apple iPhone 15 Pro"); `test_cli_report_pdf`; `test_cli_recover`; `test_compare_detects_software_diff`.
- [ ] Implement → pass → commit `feat: cases, compare, CLI`.

### Task 14: GUI shell, theme, Examine page

**Files:** Create `gui/app.py`, `gui/theme.py`, `gui/main_window.py`, `gui/workers.py`, `gui/pages/examine.py`, `gui/widgets/{drop_zone,summary_card,finding_row,metadata_table,hex_view,image_panel,timeline_view}.py`, `gui/resources/icons/*.svg`; Test `tests/gui/test_examine_page.py` (pytest-qt, `QT_QPA_PLATFORM=offscreen`)

**Behaviour:**
- `main()` creates `QApplication`, applies theme from `theme.py` (palette tokens: light/dark, accent `#3B6EF5`, status green `#1F9D55`, amber `#C98A04`, red `#D64545`, grey `#7A8394`; font: system UI 10 pt base, 13 pt section headings, 18 pt file title; 8 px spacing grid, 10 px corner radius), follows OS colour scheme (`QStyleHints.colorScheme`).
- `MainWindow`: left sidebar (Examine, Recover, Cases, Reports, Settings at bottom), `QStackedWidget` content; window title "TraceLens"; About dialog shows GPL notice + ExifTool version.
- Examine page as in spec §10 sketch: drop zone (also "Open file…" button) → header (preview, file name, device · original time, SHA-256 short + "verified", attention line "⚠ N findings need attention" / "✓ No findings need attention") → tabs: Overview (findings list sorted by severity; row: status icon + title + strength chip + chevron; expands to summary, details, evidence key/values, figure), Timeline (table from timestamps evidence), Device, Location (coordinates, copy button, "Open in map" disabled unless Online map setting on), Edits & Integrity (structure/software/quantization/c2pa/integrity findings), Image analysis (thumbnail compare + ELA figures with caution text), All metadata (filterable `QTableView`, group column, CSV export), Hex (first 64 KB, JPEG markers coloured).
- `workers.py`: `ExamineWorker(QRunnable)` with signals `finished(ExamResult)`, `failed(str)`; one shared `ExifTool` instance owned by app, guarded by a lock.
- "Export report ▾" menu: PDF… / Word… → `ReportOptions` dialog → writes via report module.

- [ ] Failing tests: `test_drop_file_shows_summary` (load camera_jpeg via page API `examine_path(path)`, wait for signal, header label contains "iPhone 15 Pro"); `test_findings_sorted_by_severity`; `test_metadata_filter` (filter "Make" leaves rows containing Make); `test_export_pdf_menu` (calls export with tmp path, file exists).
- [ ] Implement → pass. Manual check: run `QT_QPA_PLATFORM=offscreen` screenshot via `QWidget.grab()` for light and dark into `docs/screens/` and look at them.
- [ ] Commit `feat: GUI shell and Examine page`.

### Task 15: GUI — Recover wizard, Cases, Batch, Compare, Settings

**Files:** Create `gui/pages/{recover,cases,reports,settings}.py`, `gui/widgets/thumb_grid.py`, `gui/dialogs/{compare,report_options}.py`; Test `tests/gui/test_pages.py`

**Behaviour:**
- Recover: 3 steps — (1) Source: "Disk image file…" (dd/img/raw/bin/E01) or device list (`list_devices()`; selecting a device when not elevated shows "Administrator rights needed" with a Relaunch-as-admin button: Windows `ShellExecuteW runas`, macOS `osascript ... with administrator privileges`); (2) formats checkboxes (default: all image formats; video off) + output folder (validated: not same device); (3) run: progress bar (bytes scanned / total, files found, speed, ETA), live thumbnail grid, Cancel; finish screen "N files recovered (M partial)" + "Examine all recovered" (runs batch into current case) + "Open folder".
- Cases: New/Open case (folder picker + case number + examiner); list of items with attention counts; double-click opens in Examine; "Compare selected (2)" opens compare dialog (table of differing tags).
- Reports: choose case or current results → ReportOptions dialog → PDF/Word.
- Settings: theme (System/Light/Dark), Online map (off), default examiner/organisation, ExifTool version display.

- [ ] Failing tests: `test_recover_runs_on_raw_image` (drive the page with a synthetic raw image, wait for finished, count == planted count); `test_output_folder_validation`; `test_case_create_and_list`; `test_compare_dialog_rows`.
- [ ] Implement → pass → screenshots → commit `feat: recover, cases, reports, settings pages`.

### Task 16: Packaging and CI

**Files:** Create `packaging/tracelens.spec`, `packaging/build.py`, `.github/workflows/build.yml`, `README.md` (install/use, licence, credits to ExifTool by Phil Harvey and PhotoRec by Christophe Grenier)

**Behaviour:**
- PyInstaller one-folder build named `TraceLens`, entry `gui/app.py`, data: `vendor/exiftool` (mac/linux) or `vendor/exiftool-win` (windows), `checks/data/qtables.json`, `gui/resources`. macOS: `.app` bundle zipped as `TraceLens-macOS-<arch>.zip`; Windows: folder zipped as `TraceLens-Windows-x64.zip`; Linux: tar.gz. CLI included as second executable `tracelens(.exe)`.
- Workflow: on push/tag; matrix `windows-latest`, `macos-14` (arm64), `macos-13` (x64), `ubuntu-latest`; steps: setup-python 3.12, `pip install .[dev,ewf] pyinstaller`, `pytest -q` (GUI tests offscreen), build, smoke test `TraceLens/tracelens examine tests-sample.jpg` exits 0, upload artifacts; on tag `v*` attach to GitHub Release.

- [ ] Build locally on Linux, run frozen `tracelens examine` on corpus file → exit 0, findings printed.
- [ ] `actionlint` (if installable) on the workflow → no errors.
- [ ] Commit `build: PyInstaller packaging and CI`.

### Task 17: Final verification

- [ ] Full `pytest -q` green; run CLI end-to-end: examine edited_jpeg → report PDF + DOCX, open both (render PDF page 1 to PNG and look; read DOCX text).
- [ ] Spec walk-through: tick each Goal 1–10 against a test or manual check; list any gap.
- [ ] Commit `chore: release 0.1.0`.
