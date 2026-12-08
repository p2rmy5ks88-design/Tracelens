# TraceLens — Forensic Image Analysis & Recovery (Design)

*Working name: TraceLens. Date: 2026-12-08. Status: awaiting approval.*

## 1. Intent

A free, open-source desktop tool for digital-forensics work on images. It merges the two jobs examiners
currently do with separate tools:

- **Examine** (what ExifTool does, plus judgement): given an image, establish what can be proven about it —
  which device made it, when it was originally created, where, and whether it has been edited, re-saved
  or manipulated.
- **Recover** (what PhotoRec does): carve deleted or lost images out of drives, memory cards and disk
  images, and feed every recovered file straight into the same examination.

Output is a court-ready report in **PDF or Word (.docx)**.

The why: cross-checking an image today means running ExifTool, reading thousands of raw tags, and
judging inconsistencies by hand; recovery is a separate, dated, text-mode tool (the bundled PhotoRec is
7.1-WIP from 2017). One modern, easy-to-follow tool that explains its findings saves time and reduces
missed evidence.

## 2. Users

Forensic examiners, investigators, journalists/fact-checkers and anyone verifying the authenticity of a
media file. Assumes basic computer skill, not forensic-programming skill.

## 3. Goals

1. Open an image (drag & drop) and get a clear **verdict summary** within seconds.
2. Identify **source device**: make, model, serial numbers, lens, firmware/software, from EXIF + MakerNotes.
3. Establish **original creation time**: compare every timestamp source and flag disagreements.
4. Detect **signs of editing/manipulation** with several independent checks (section 7).
5. Show **location** (GPS) and its consistency with time/timezone.
6. **Recover images** from raw disk images (.dd/.img/.raw), E01 evidence files, and attached physical
   drives/cards.
7. Keep evidence **intact and accountable**: hash on intake, never write to originals, keep an audit log.
8. **Export reports** as PDF and Word.
9. Run on **Windows 10/11 and macOS 12+** (Linux works too, as a side effect).
10. Also usable from the **command line** for batch work and scripting.

## 4. Non-goals (v1)

- Video/audio manipulation analysis (video files get metadata only).
- PRNU sensor-fingerprint camera matching (needs reference images per camera; candidate for v2).
- Copy-move / splice localisation by machine learning (v2 candidate).
- File-system reconstruction of non-image files (PhotoRec covers 480+ types; we cover images + common
  video containers only).
- Cloud features, accounts, telemetry, auto-upload.
- Code-signing/notarisation (needs paid Apple/Microsoft certificates; users get an "unidentified developer"
  prompt on first run).

## 5. Anti-goals (failure even if it "works")

- **Overstating evidence.** The tool must never say "this image is fake" or "authentic" as fact. Every
  finding states its strength (see 7.0). No "AI-generated: 92%" style scores.
- **Modifying evidence.** Originals are opened read-only; all derived data goes to the case folder.
- **Sending anything off the machine.** Fully offline by default. The map is the only feature that may
  fetch online tiles, and only after the user switches it on.
- A cluttered UI that dumps 600 tags first. Raw tags are available but never the first thing shown.

## 6. Constraints

- **Licence: GPL-3.0-or-later.** Lets us bundle ExifTool (Perl Artistic/GPL) and port PhotoRec's
  carving logic (GPL-2.0-or-later).
- Offline, local, read-only on evidence.
- Physical-drive recovery requires administrator/root rights (OS rule); the app asks to relaunch elevated.
- Build environment is Linux; Windows/macOS installers are produced by GitHub Actions.

## 7. Approaches considered

| | Approach | Trade-off | Decision |
|---|---|---|---|
| A | **Python engine + Qt (PySide6) desktop UI**, ExifTool bundled, own carver | ~150 MB installer; richest forensic library ecosystem (numpy, Pillow, libewf, pytsk3, c2pa) | **Chosen** |
| B | Rust core + Tauri web UI | Small/fast, but few forensic libraries, far longer to reach parity | Rejected |
| C | Electron/Node | Heavy, weak at raw-disk access | Rejected |

The user chose open source and delegated technical choices; A was picked by Claude.

## 7a. Analysis checks

### 7.0 Finding model
Every check returns one or more **Findings**:

```
Finding { check_id, title, status, strength, summary, details, evidence[] }
status   ∈ { CONSISTENT, NOTE, SUSPICIOUS, MANIPULATION_INDICATED, NO_DATA }
strength ∈ { STRONG, MODERATE, WEAK }
```
The overview aggregates findings but never collapses them into a single authenticity score. The headline
reads e.g. "3 findings need attention" — not "fake".

### 7.1 Checks in v1
1. **Integrity** — MD5, SHA-1, SHA-256 at intake; re-verified before report export.
2. **File structure** — real type from magic bytes vs extension; JPEG marker order; data after end-of-image
   (appended files/hidden data); embedded secondary images; truncated files.
3. **Device identification** — Make/Model/Serial/Lens/Software/firmware; MakerNotes present and consistent
   with Make (editors often strip or break MakerNotes → NOTE).
4. **Timestamp consistency** — DateTimeOriginal, CreateDate, ModifyDate, SubSec, OffsetTime*, GPS
   date/time (UTC), XMP dates, IPTC dates, MakerNote dates, file-system dates. Builds a timeline; flags
   ModifyDate ≠ original, GPS-UTC vs local-time offset mismatch, impossible orders, dates before the
   device model's release (where known).
5. **Editing software traces** — Software tag, XMP `xmpMM:History`, Photoshop IRB blocks, Adobe/Lightroom/
   GIMP/Snapseed/mobile-editor signatures, ICC profile origin.
6. **JPEG quantisation fingerprint** — compare quantisation tables against a fingerprint database
   (seeded from ExifTool's `JPEGDigest.pm` table and extended); table that matches editing software
   rather than the claimed camera → SUSPICIOUS. Estimated JPEG quality shown.
7. **Thumbnail vs main image** — decode embedded EXIF thumbnail (and preview images), downscale main
   image, compare (structural similarity + aspect ratio). Different content → MANIPULATION_INDICATED
   (strong).
8. **Double JPEG compression** — DCT-coefficient histogram periodicity test → SUSPICIOUS/MODERATE.
9. **Error Level Analysis (ELA)** — visual heat-map, shown with a plain-language caution that ELA is an
   aid for the examiner, not proof (status NOTE only).
10. **C2PA Content Credentials** — if a manifest exists, validate signatures and show the edit chain;
    broken signature → MANIPULATION_INDICATED.
11. **GPS / location** — coordinates, altitude, direction, timezone plausibility vs timestamps.
12. **Metadata stripping** — image that claims a camera but lacks the tags that camera always writes →
    NOTE (typical of social-media re-encoding/messaging apps).

## 8. Recovery (carving)

- **Sources:** raw images (.dd/.img/.raw/.bin), E01/Ex01 (libewf), physical drives/cards (elevated).
  Sources are opened read-only; source hash is computed (optional for big drives, on by default for images).
- **Method:** signature-based carving modelled on PhotoRec: scan in sector/cluster-aligned blocks for
  headers; for each format, a structure-aware parser finds the true end (JPEG markers/EOI, PNG chunks/IEND,
  TIFF/RAW IFD extents, ISO-BMFF box sizes, GIF trailer, BMP/WebP declared sizes). Max-size limits prevent
  runaway files. Fragmented files: v1 recovers contiguous files and marks partial ones as "partial".
- **Formats v1:** JPEG, PNG, GIF, BMP, TIFF, WebP, HEIC/HEIF/AVIF, DNG, CR2/CR3, NEF, ARW, ORF, RW2, RAF;
  MP4/MOV/3GP (metadata only downstream).
- **Output:** each recovered file named `<offset>_<n>.<ext>`, with its source offset, length, hash and
  recovery status recorded; optionally sent straight into examination (batch).
- **Validation:** carved files are decode-tested; failures kept but flagged "corrupt".

## 9. Cases, evidence handling, audit

- A **Case** is a folder: `case.json` (examiner, case no., notes), `evidence.sqlite` (items, hashes,
  findings), `derived/` (ELA images, thumbnails, recovered files), `audit.log` (append-only, timestamped,
  every action with tool version).
- Quick mode: drag a file in without making a case; offer "Save as case" later.

## 10. User interface

Modern, calm, easy to follow. Light + dark theme following the OS. One accent colour; status colours:
green = consistent, amber = suspicious/note, red = manipulation indicated, grey = no data. Icons + text
always, never colour alone.

```
┌──────────┬──────────────────────────────────────────────────────────────┐
│ TraceLens│  IMG_4821.jpg                         [Export report ▾]      │
│          │ ┌────────────┐  Apple iPhone 15 Pro · 12 Mar 2026 14:03:11  │
│ ◉ Examine│ │ preview    │  SHA-256 9f2c…e1a0  ✓ verified               │
│ ○ Recover│ └────────────┘  ⚠ 2 findings need attention                 │
│ ○ Cases  │ ──────────────────────────────────────────────────────────── │
│ ○ Reports│ Overview | Timeline | Device | Location | Edits & Integrity  │
│          │ Image analysis (ELA, thumbnail) | All metadata | Hex         │
│          │                                                              │
│          │ ⚠ ModifyDate is 2 days after capture         MODERATE  ›     │
│          │ ⚠ Saved by Adobe Photoshop 26.1              STRONG    ›     │
│          │ ✓ Thumbnail matches main image               STRONG    ›     │
│ ⚙ Settings│ ○ No C2PA content credentials                NO DATA  ›     │
└──────────┴──────────────────────────────────────────────────────────────┘
```

- **Examine:** drop zone → summary card → tabs. Each finding expands to show *what was checked, what was
  found, why it matters, raw evidence*. "All metadata" is a searchable, grouped tag table (group, tag,
  value, raw) with copy/export CSV. Hex view highlights the structure (markers/segments).
- **Recover:** 3-step wizard — choose source → choose formats & output folder → run (live progress,
  found count, thumbnails grid) → "Examine all recovered".
- **Compare:** select two images to diff metadata side-by-side (useful for "original vs. posted copy").
- **Batch:** examine a folder; table of files with status per check; sortable.

## 11. Reports

- Export **PDF** (ReportLab) and **Word .docx** (python-docx), same content:
  cover (case no., examiner, date, tool + ExifTool version), evidence list with hashes, per-image summary,
  findings with strength and explanation, timeline table, device table, GPS, ELA/thumbnail figures,
  full metadata appendix (optional), audit-log excerpt, methodology & limitations statement.
- Optional JSON/CSV export for other tools.
- Report options dialog: which sections, include appendix, examiner name/organisation, logo.

## 12. Architecture

```
tracelens/
  core/        evidence.py (read-only open, hashing), case.py, audit.py, models.py (Finding…)
  metadata/    exiftool.py (bundled ExifTool, persistent -stay_open process, JSON -G1 -a -u -n)
  checks/      one module per check in 7.1, registered in a check registry
  carve/       sources.py (raw, E01, device), scanner.py, formats/*.py (per-format end-finders)
  report/      pdf.py, docx.py, shared report model
  cli.py       `tracelens examine|recover|report|batch`
  gui/         PySide6 app: main window, pages, widgets, theme
vendor/exiftool/   Image-ExifTool (Perl) + Windows build
tests/           unit tests per check/format; golden files; synthetic disk images
.github/workflows/build.yml   Windows + macOS + Linux packages (PyInstaller)
```

- Engine has no GUI dependency; GUI and CLI both call it.
- ExifTool: Windows uses the bundled `exiftool(-k).exe` distribution (from the provided zip); macOS/Linux
  run the pure-Perl Image-ExifTool with system `perl` (present on macOS). Version pinned and reported.
- Heavy work (hashing, carving, batch) runs in worker threads; UI never freezes; cancellable.

## 13. Testing

- Test corpus generated in-repo: camera-like JPEGs with full EXIF, the same re-saved with different quality,
  edited (pixel change with original thumbnail kept), metadata-stripped, appended-data, timestamp-tampered.
- Each check has positive and negative tests.
- Metadata layer is cross-checked against raw ExifTool output.
- Carver tested on synthetic disk images with planted, deleted and partially overwritten images; recovery
  hashes compared to originals.
- Report export smoke-tested (files open, contain expected sections).

## 14. Left to the builder

Exact library versions; colour palette and typography details within the stated direction; thresholds for
double-compression and thumbnail similarity (tuned on the test corpus, documented in the report's
methodology section); quantisation-fingerprint DB format.

## 15. Delivery stages

1. Engine: evidence/hash/audit, ExifTool layer, checks 1–7, 11, 12, CLI.
2. Reports PDF + DOCX.
3. GUI: Examine page, theme, findings, metadata table.
4. Checks 8–10 (double JPEG, ELA, C2PA).
5. Carver + Recover wizard.
6. Cases, batch, compare.
7. Packaging (GitHub Actions) for Windows and macOS.
