# TraceLens 0.2: batch, image comparison, iPhone extractions and timeline explanation (design)

*Date: 2026-12-09. Status: awaiting approval (builder-check questions answered). Builds on the 0.1 design (`2026-12-08-tracelens-design.md`); everything
there still holds unless changed here.*

## 1. Intent

The examiners using TraceLens asked for four improvements after using 0.1 on real cases:

1. **Examine many files at once.** Drag a folder or several images onto the Examine screen and get an overview.
2. **Compare images.** Not just metadata: show visually how two images differ, and whether one is derived from the
   other (cropped, resized, re-saved, edited).
3. **Examine an iPhone's photo library database (Photos.sqlite) from a forensic extraction**, write-protected.
4. **Explain timestamp conflicts.** When GPS time and camera time disagree, help work out why: edited date, wrong
   camera clock, stale GPS fix, copied GPS, how the file arrived (camera, AirDrop, saved from an app, imported).

Why: real casework is iPhone-heavy. The extraction usually arrives as a full-file-system (FFS) or partial (AFU)
extraction packaged as a **ZIP or TAR (GrayKey, Cellebrite Premium)** or a **Cellebrite `.ufdr`** package. Sometimes
the examiner exports `Photos.sqlite` (and selected files) from Cellebrite or AXIOM and loads those instead. The
database records facts the image file cannot (original capture date before an in-app date edit, the time zone the
phone used, how the asset was imported, deletion state). Combining both is what answers "is this photo what it
claims to be, and how did it get here?"

Motivating example (from a real file): DateTimeOriginal `17:54:00+02:00`, GPS `12:54:44 UTC` (= 14:54:44 local),
XMP CreateDate `14:54:46`. GPS and XMP agree with each other, the EXIF original time is 3 h later with seconds
`:00`. The tool should state the most likely explanation (a manual date/time adjustment) with the evidence for and
against it, instead of only "GPS time disagrees".

## 2. Users

As 0.1: forensic examiners, investigators, fact-checkers. New: they work with mobile-forensic extraction tools and
know the terms FFS/AFU, but should not need SQL to use the Photos.sqlite view.

## 2a. Decisions from the examiner (2026-12-09)

- **iOS range: iOS 14 and later.** Pre-iOS-14 (`ZGENERICASSET`) schemas are out of scope; if detected, TraceLens says
  "schema older than iOS 14 — not supported" and offers only the generic SQLite table view.
- **Validation data: public reference extractions** (e.g. Josh Hickman's published iOS test images) are acceptable.
  Field maps and UFDR handling are verified against them; automated tests use synthetic fixtures whose structure is
  copied from those references (table/column names and `report.xml` structure), not invented. Where a reference
  could not be obtained, the methodology states which parts are unvalidated.
- **Messages-received photos are in scope**: the Syndication photo library ("Shared with You") in addition to the
  main library, and any other Photos-format library found under `mobile/Library/Photos/Libraries/` is listed and can
  be opened. Every asset is labelled with its library; the report states which libraries were found and examined.
- **Containers: a single file per extraction** (ZIP most often; TAR and UFDR supported). Multi-part/split archives
  are out of scope for 0.2. The **separate keychain/keystore file** that accompanies extractions is not needed and is
  never opened; TraceLens ignores it (Photos data does not require it in FFS/AFU extractions).

## 3. Goals

- G1 Drop a folder or several files on Examine → batch table with per-file status; open any row for full detail.
- G2 Compare two images: metadata diff (exists), visual comparison (side by side, overlay slider, difference heat
  map), automatic alignment so a crop/resize of the original still lines up, and a plain-language verdict on how
  B relates to A.
- G3 Find the probable source of a suspect image among many images (a batch, a folder, or an extraction's
  photos) by visual similarity.
- G4 Open an extraction container (ZIP, TAR, UFDR) or a folder, or a standalone `Photos.sqlite`, read-only; list
  every photo/video asset the database knows, linked to its file in the extraction.
- G5 For each asset, cross-check database facts against the file's own metadata, and report mismatches and
  missing/orphaned files.
- G6 Timeline explanation: for any examined image, a ranked list of possible explanations for timestamp conflicts,
  each with supporting and contradicting evidence.
- G7 Origin evidence: show every available indicator of how a file arrived (Photos.sqlite import fields, macOS
  AirDrop/quarantine attributes, Windows download marker, file-name patterns, conversion traces).
- G8 HEIC/HEIF images (the iPhone default) are fully viewable and analysable.
- G9 All new findings flow into the PDF/Word reports.

## 4. Non-goals (0.2)

- Other app databases (WhatsApp, Messages, Snapchat), KnowledgeC, unified logs, Biome. (Candidates later.)
- Android MediaStore (`external.db`). (Candidate later.)
- Decrypting encrypted iTunes backups or encrypted containers; iCloud acquisition.
- Writing or modifying any extraction, database or exported file from a processing tool.
- Full UFDR report rendering (chats, contacts); only the file system content and its path mapping.
- Machine-learning manipulation localisation (still a v2+ candidate).

## 5. Anti-goals

- Modifying evidence: containers, databases and their WAL/SHM journals are never opened for writing. SQLite is never
  pointed at an original file (SQLite may write to the WAL/SHM of a database it opens, even in read-only mode).
- Stating causes as fact. Timeline explanations and origin indicators are "possible explanations" with evidence;
  wording follows the 0.1 rule (no "fake"/"authentic", every finding has a strength).
- Guessing Photos.sqlite code meanings. Any coded value not verified against published research is shown as
  "unrecognised value N", never as a confident label.
- Requiring the examiner to unpack 100+ GB before starting.

## 6. Constraints

- Everything from 0.1: GPL-3.0-or-later, offline, Windows 10/11 + macOS 12+ (Linux works), memory-bounded
  (< 512 MB peak for normal work; large tables must be virtualised, not loaded into widgets).
- Containers can exceed 200 GB and contain 100k+ files; Photos.sqlite can hold 50k+ assets.
- New dependencies must be offline and license-compatible: `pillow-heif` (BSD-3; bundles libheif, LGPL — fine for
  a GPL app), `timezonefinder` (MIT, offline polygon data) for time-zone-from-location.

## 7. Approaches (container reading) — decided

| | Approach | Trade-off | Decision |
|---|---|---|---|
| A | Read inside ZIP/UFDR/TAR; copy out only the needed members into the case, hashing each | TAR needs one indexing pass (saved in the case); `.tar.gz` can only be read sequentially | **Chosen by the user** |
| B | Require the examiner to unpack first | Simple, but hours and hundreds of GB per case | Rejected |
| C | Mount the container as a virtual drive | Needs extra drivers on Windows; fragile across OSes | Rejected |

Other technical calls (Claude's, stated to the user, not objected to): batch lives on the Examine page; image
comparison uses its own numpy alignment (no OpenCV); the timeline explanation is rule-based and transparent.

## 8. Feature design

### 8.1 Batch on Examine (G1)

- Examine accepts: one file → current detail view; several files or any folder (recursive) → **batch view**.
- Batch view: virtualised table (QTableView + model). Columns: thumbnail, file name, type, device, original time,
  location (yes/no), findings needing attention (count, coloured), strongest finding title, SHA-256 (short).
  Sortable, filterable (text + "only files needing attention"), multi-select.
- Rows fill in as each file finishes; progress, speed and Cancel at the top. Errors become an error row and the
  batch continues.
- Each result is saved to the case immediately (fixes the 0.1 deferred minor "batch saves only at the end").
- Double-click a row → the existing detail view, with "Back to batch".
- Toolbar: Compare selected (2), Find source of selected (1), Export CSV, Export report (selected or all).
- The Cases page "Examine a folder…" button is kept but now opens this batch view.

### 8.2 Image comparison (G2, G3)

Compare dialog becomes a full page/tab with A and B:

- **Identity tiers**, reported in order: identical bytes (same SHA-256) → identical pixels (decoded pixels equal,
  different container/metadata) → same picture (perceptual hash distance small) → derived (aligned match after
  crop/scale) → different pictures.
- **Alignment**: grayscale, downscale both to ≤ 1024 px; estimate scale by testing a small scale pyramid and
  translation by FFT phase correlation; also try 90/180/270° rotations and horizontal flip. Output: B is A
  cropped at (x, y, w, h) and scaled by s, with match confidence. No arbitrary-angle rotation or perspective in 0.2.
- **Visual views**: side by side (synchronised zoom/pan), overlay with opacity slider, swipe divider, difference heat
  map (aligned, per-pixel max channel difference, blurred, auto-contrast) and boxes around changed regions with
  each region's share of the picture.
- **Derivative indicators**, as findings: which one is smaller/lower resolution, which has lower JPEG quality or
  a software quantisation table, which lacks maker notes/GPS, which has later modify dates. Summary sentence such
  as "B appears to be a re-encoded, cropped copy of A with one region changed (4 % of the picture)". This is a
  finding with a strength, not a verdict.
- **Metadata diff** (existing) stays as a tab.
- **Find source (G3)**: pick one suspect image and a pool (current batch, a folder, or the photos of the open
  extraction). Compute perceptual hashes (dHash + pHash, 64-bit each) for the pool, cached in the case, rank by
  distance, then run alignment on the top 20 for confirmation. Results list with thumbnails; open any pair in
  Compare.
- Reports: a comparison section with the pair, identity tier, alignment, heat map and indicators.

### 8.3 Extractions and Photos.sqlite (G4, G5)

**Inputs** (new "iPhone" page in the sidebar, or drop onto Examine):
1. A container: `.zip` (incl. ZIP64), `.tar`, `.tar.gz`/`.tgz` (sequential), `.ufdr`.
2. A folder containing an extraction (unpacked).
3. A standalone `Photos.sqlite` (optionally with `-wal`/`-shm` beside it), exported from Cellebrite/AXIOM; plus,
   optionally, a folder of exported media to link against.

**Container layer** (`tracelens/extraction/`): one interface for all inputs:
`list()` / `find(suffix)` / `open(member)` (stream) / `stat(member)` (size, mtime as recorded in the archive).
- ZIP/UFDR via `zipfile` (random access). UFDR: parse `report.xml` with streaming `iterparse` to map the device
  path of each file to its member name inside the package; fall back to direct member paths if no mapping exists.
- TAR: first open builds an index (member name, data offset, size, mtime) with one streaming pass, stored in the
  case (`extraction_index.sqlite`) keyed by the container's size+mtime+first-MB hash so it is reused; then members
  are read by seeking. `.tar.gz` members are read by a sequential pass (warn the user once).
- Locating libraries: the main library is found by the suffix `mobile/Media/PhotoData/Photos.sqlite`; additional
  libraries (Syndication / "Shared with You" and others) by `mobile/Library/Photos/Libraries/*/database/Photos.sqlite`
  (each linked against its own library's originals folder). The main library's path prefix is the iPhone root, found from `mobile/Media/PhotoData/Photos.sqlite`; its prefix (e.g.
  `filesystem1/private/var/`, `private/var/`, `Dump/...`) is the root used to resolve DCIM paths. If several are
  found, let the user choose.
- Container hashing: optional (on by default for ≤ 50 GB, otherwise offered) and run in the background; reported.

**Write protection**: originals are never opened by SQLite. `Photos.sqlite`, `-wal`, `-shm` are copied into
`case/extractions/<container-sha-prefix>/` (hashing each original during the copy and again after), then the copy is
opened. The WAL is therefore applied to the copy only. Audit log records each copy (source container, member path,
size, hashes). Any media file opened from a container is likewise copied out on demand and hashed.

**Schema handling**: detect the schema family from table/column names (`ZGENERICASSET` pre-iOS 14, `ZASSET`
iOS 14+, plus column presence checks) and from `Z_METADATA` model version where available. Supported families: iOS 14 and later only (see 2a). A per-family field map
lives in one module (`extraction/photos_schema.py`). Field meanings and coded values must come from published,
citable research (primary references: Scott Koenig's Photos.sqlite query research, iLEAPP's Photos parsers (MIT),
and vendor research such as MSAB/Cellebrite publications); each mapped code carries its source in a comment.
Unknown codes are displayed as "unrecognised value N". The UI shows the detected family ("iOS 14–17 schema").

**Asset fields shown** (where the schema has them): asset ID/UUID, directory + file name, original file name,
kind (photo/video) and subtype (screenshot, Live Photo, etc.), date created, date added, date modified,
time-zone name/offset as recorded, EXIF timestamp string stored by Photos, latitude/longitude (treat the schema's
"no location" sentinel as none), width/height, file size, hidden, favourite, trashed state + trashed date,
import/source fields (e.g. importing app bundle id / display name, saved-asset type, import session), cloud
identifiers, adjustment/edit state and the editing app where recorded, share/view counts where recorded. Core Data
timestamps (seconds since 2001-01-01 UTC) are converted and shown in UTC and in the recorded local offset.

**What is kept in the case** *(Claude's call)*: files the examiner opens, flags, compares or puts in a report are
copied into the case (hashed). Bulk work ("Examine all present assets", "Find source" over an extraction) reads each
member into a temporary file, hashes it while reading, analyses it, stores the results, and deletes the temporary
copy. Such items are identified by container SHA-256 (or size+mtime+first-MB hash if the container was not fully
hashed) + member path + member SHA-256. Re-verification before report export re-reads the member from the
container and compares its SHA-256.

**Linking**: inside an extraction, each asset's `DIRECTORY/FILENAME` is resolved under `<root>/mobile/Media/`. Status per asset:
- *Present*: file found (also check for edited renders under `PhotoData/Mutations/...` and report them).
- *Missing from extraction*: database lists it, no file — a NOTE for AFU (expected partial coverage), stated
  neutrally ("not in this extraction").
- *Orphan*: a DCIM file with no database row — listed in a separate tab.

**Matching outside an extraction tree** *(Claude's call — conservative on purpose)*: for a standalone
`Photos.sqlite` with an exported media folder, an asset links to a file only when original file name (or current
file name) AND file size match exactly one asset; if more than one candidate matches, nothing is linked and the
candidates are listed for the examiner to choose. A file examined on its own is never linked automatically to an
open database; the examiner links it explicitly ("Link to Photos.sqlite asset…"). Every link records how it was
made (device path / name+size / examiner choice) and that method appears in the report.

**Asset table**: virtualised, filters (kind, trashed, hidden, has location, source/import app, date range, status,
"has cross-check findings"), search by name. Selecting an asset shows the DB fields side by side with the file's
metadata (examining the file on demand), plus thumbnail. "Examine all present assets" runs the batch engine over
them (copying files out on demand).

**Cross-checks (new check module `checks/photos_db.py`, runs when an examined file has a linked DB asset)**:
- DB date created vs EXIF DateTimeOriginal (allowing for recorded time-zone offset): differ → SUSPICIOUS,
  showing both (e.g. date adjusted in the Photos app). If the DB records an adjustment/date edit, say so.
- DB location vs EXIF GPS (> 50 m) → SUSPICIOUS (location edited or added).
- DB time-zone offset vs EXIF OffsetTimeOriginal mismatch → NOTE.
- Original file name vs current name, file size vs recorded original size → NOTE with values.
- Import/source fields → origin indicators (feeds 8.5).

### 8.4 Timeline explanation (G6)

A rule engine (`analysis/time_explain.py`) runs after the checks. It collects every dated source (existing timeline +
Photos.sqlite + file-system + container member mtimes) and evaluates hypotheses. Each hypothesis returns
supporting evidence, contradicting evidence, and a strength (STRONG/MODERATE/WEAK). The report and UI show the
ranked list with the evidence lines; never a single conclusion. Hypotheses for 0.2:

1. **Capture date edited after capture** — EXIF original differs from independent sources (GPS UTC, XMP/IPTC
   created, maker-note dates, DB original date) that agree with each other; seconds `:00` (picker precision);
   software/adjustment traces; DB adjustment record.
2. **Camera clock or time-zone setting wrong** — all camera-written dates shifted consistently versus GPS by about
   a whole number of 15-minute steps, seconds preserved, XMP/maker notes shifted the same way.
3. **Recorded time zone wrong for the location** — OffsetTime differs from the legal offset at the GPS position on
   that date (offline `timezonefinder` + `zoneinfo`).
4. **Stale GPS fix** — GPS time earlier than capture by more than 2 min, while camera dates are mutually consistent
   (common when location lock was old); larger gaps weaken it.
5. **GPS added or copied later** — GPS present without the fields a phone writes together (e.g. GPS time, precision
   / H-positioning error, altitude ref), XMP-only location, or location differing from the DB.
6. **File re-saved/transferred (dates unaffected)** — file-system/container dates later than capture, missing maker
   notes, software quantisation, HEIC→JPEG conversion: explains different file dates, not EXIF disagreement; listed
   so examiners don't misread copy dates as capture dates.

The motivating example must produce hypothesis 1 ranked first, with GPS + XMP agreement and `:00` seconds listed as
support, and hypothesis 2 contradicted (XMP not shifted).

### 8.5 Origin evidence (G7)

A new "Origin" tab collecting indicators, each labelled with its source and what it can and cannot show:
- Photos.sqlite import/source fields (verified meanings only; e.g. the importing app's bundle identifier).
- macOS extended attributes on the examined file, when present on the file system where TraceLens reads it:
  `com.apple.quarantine` (agent name, e.g. sharingd for AirDrop), `kMDItemWhereFroms`,
  `kMDItemUserSharedReceivedTransport` / sender fields. Read-only (`os.getxattr`/`xattr` APIs), macOS only.
- Windows `Zone.Identifier` alternate data stream (ZoneId, ReferrerUrl, HostUrl), read-only, Windows/NTFS only.
- File-name patterns (e.g. `IMG_E####` edited export, `IMG_####(1)`, messaging-app naming), stated as weak.
- Conversion traces (HEIC original vs JPEG copy, Apple export software tags, stripped GPS on share).
Note in UI and methodology: copies exported via ZIP/processing tools usually lose macOS/Windows attributes; absence is
not evidence.

### 8.6 HEIC support (G8)

Register `pillow-heif` at startup so previews, thumbnail comparison, ELA-style visual tools and comparison work on
HEIC/HEIF/AVIF. JPEG-specific checks remain JPEG-only (quantisation, double JPEG).

### 8.7 Reports (G9)

New report sections when present: Batch summary table, Comparison(s), iPhone extraction summary (container, hashes,
schema family, counts: assets, present, missing, orphans), per-asset DB-vs-file cross-check table for examined
assets, Timeline explanation, Origin indicators. Methodology text extended for each method and its limits.

## 9. Architecture additions

```
tracelens/
  extraction/   container.py (ZipSource, UfdrSource, TarSource, FolderSource, open_container),
                tar_index.py, locate.py (iPhone root), photos_db.py (copy-out + open + query),
                photos_schema.py (per-family field maps + verified code tables)
  analysis/     time_explain.py (hypothesis engine), origin.py (xattr / ADS / name patterns)
  compare/      phash.py, align.py, diffmap.py, relate.py (identity tiers + derivative indicators)
  checks/       photos_db.py (DB-vs-file cross-checks)
  gui/pages/    batch view inside examine.py (or examine_batch.py), compare.py (page), iphone.py
  cli           new commands: `tracelens-cli iphone OPEN --case DIR`, `compare A B --report`, `find-source`
```

## 10. Testing

- Synthetic Photos.sqlite fixtures for each schema family (ZGENERICASSET-era and ZASSET-era), built in tests from
  the field maps, with WAL content present (rows only visible via WAL) to prove WAL is applied to the copy.
- Containers built in tests: ZIP, ZIP64-sized member table (many entries), uncompressed TAR, tar.gz, and a UFDR-like
  ZIP with `report.xml` mapping; prove originals' hashes/mtimes unchanged after every operation.
- Linking: present / missing / orphan / Mutations render cases.
- Comparison: identical bytes, re-encode, crop+scale, 90° rotation, local edit (heat-map region found), unrelated
  pair; find-source ranks the true original first among 200 distractors.
- Timeline explanation: the motivating example → hypothesis 1 first; whole-hour camera-clock shift → hypothesis 2
  first; stale GPS; GPS-added-later; wrong time zone for location.
- Origin: macOS xattr parsing tested with captured byte fixtures; Windows ADS parsing tested on the text format
  (runtime read covered by Windows CI).
- Memory: 50k-asset DB browse and a 2 GB TAR index stay < 512 MB.
- Real-data validation remains the 0.1 recommendation: before relying on it, run a real iPhone FFS through it.

## 11. Delivery stages

1. Batch view on Examine (+ incremental case saving).
2. HEIC support.
3. Image comparison (tiers, alignment, views) and find-source.
4. Container layer (ZIP, UFDR, TAR + index, folder) with write-protected copy-out.
5. Photos.sqlite schema detection, asset table, linking, DB-vs-file cross-checks.
6. Timeline explanation engine.
7. Origin evidence tab.
8. Reports + methodology updates, packaging (new dependencies in the Windows/macOS builds).

## 12. Left to the builder

Exact UI layout within the existing design system; perceptual-hash thresholds and alignment parameters (tuned on the
test corpus and documented in methodology); TAR index storage format details; which Photos.sqlite fields to show by
default vs in an "all fields" panel — provided coded values follow the verified-only rule in 8.3.
