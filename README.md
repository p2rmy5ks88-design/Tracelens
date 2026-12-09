# TraceLens

Free, open-source forensic examination and recovery of images, for Windows, macOS and Linux.

You can **examine** an image, or a whole folder, to find out which device made it, when and where it was taken,
whether it has been edited, and how it arrived. You can **compare** images, including finding the original of a
cropped or re-saved copy. You can open **iPhone extractions** (GrayKey or Cellebrite ZIP/TAR, Cellebrite UFDR, a
folder, or an exported Photos.sqlite), and **recover** deleted images from disk images, E01 evidence files, drives
and memory cards. Results export as **PDF or Word reports**.

It works offline, opens evidence read-only and records every action in an audit log.

## What it checks

| Check | What it tells you |
|---|---|
| Integrity | MD5, SHA-1 and SHA-256 at intake, re-verified before every report |
| File structure | The real file type compared with its extension, data hidden after the end of the image, truncation |
| Source device | Make, model, serial, lens and firmware, and whether the maker notes are missing |
| Timestamps | A timeline of every date source; modified after capture; GPS time compared with camera time |
| Editing software | Photoshop, Lightroom, GIMP, Snapseed and 30+ other editors, plus XMP edit history |
| Compression fingerprint | JPEG quantisation tables compared with a database of 2,282 known cameras and programs |
| Thumbnail | The embedded preview compared with the main image (a classic sign of edits) |
| Double compression | Signs that a JPEG was saved more than once |
| Error level analysis | A visual aid only, never treated as proof on its own |
| Content Credentials (C2PA) | Signed provenance, validated |
| Location | GPS coordinates, altitude, direction, plausibility |
| Metadata completeness | A camera file that lacks tags its camera always writes |

Every finding has a status (consistent, note, suspicious, manipulation indicated, no data) and a strength
(strong, moderate, weak). TraceLens never gives a single "authenticity score".

## New in 0.2

- **Batch:** drop a folder (or several files) on Examine for a sortable table with one row per file; results are
  saved to the open case as each file finishes.
- **Compare:** side by side, overlay, swipe and difference heat map; detects crops, resizes, 90° rotations and
  mirroring, outlines changed regions and indicates which file looks like the copy. **Find source** ranks a folder,
  batch or extraction by visual similarity and confirms the best candidates by alignment.
- **iPhone extractions (iOS 14+):** ZIP (including archives with hundreds of thousands of files), TAR, TAR.GZ,
  Cellebrite UFDR or a folder; the main photo library and the Messages “Shared with You” library. Every asset’s
  database record (import source, time zone, edits, deleted/hidden state, location) is shown and cross-checked
  against the file. Missing files and orphan files are listed. The extraction is never written to: databases (with
  their -wal/-shm journals) are copied into the case and only the copy is opened.
- **Timeline explanations:** ranked possible explanations for timestamp conflicts (date edited after capture,
  camera clock wrong, time zone not matching the location, stale GPS fix, location added later, file copied), each
  with evidence for and against.
- **Origin evidence:** Photos database import fields, macOS AirDrop/quarantine attributes, Windows download markers,
  file-name patterns and conversion traces.
- **HEIC/HEIF/AVIF** support.

### iPhone workflow

1. *iPhone → Open extraction…* and choose the GrayKey/Cellebrite ZIP or TAR, or the `.ufdr`. (Or *Open
   Photos.sqlite…* for a database exported from Cellebrite or AXIOM, optionally with a folder of exported media —
   files are linked only when the name and exact size match a single record.)
2. Choose the library (main or Shared with You), filter, and select assets. *Examine selected* opens a file in the
   Examine view with its database cross-checks; *Examine all present assets* runs the whole library.
3. Export a PDF or Word report; it includes the extraction summary, every examined file, explanations and the
   methodology.

Command line: `tracelens-cli iphone extraction.zip --case ./case --examine-all --report report.pdf`

### Validation status

Photos.sqlite field names and code meanings follow the iLEAPP reference queries for iOS 14–26 (Scott Koenig's
research). The automated tests use synthetic databases and containers built to that structure. Before relying on
the iPhone features in casework, validate against a public reference extraction (for example Josh Hickman's iOS
test images):

1. Open the reference image's extraction in TraceLens (*iPhone → Open extraction…*).
2. Check that the iOS version and libraries shown match the reference documentation.
3. Compare asset counts and a sample of assets (dates, import source, deleted state) with iLEAPP's output for the
   same image.
4. Record the result (reference name, TraceLens version, differences) in your validation log.

## Install

Download the build for your system from the GitHub Releases page and unzip it.

- **Windows:** run `TraceLens\TraceLens.exe` (the command-line tool is `tracelens-cli.exe` in the same folder). Windows SmartScreen may warn about an unrecognised app the
  first time. Choose *More info → Run anyway*.
- **macOS:** move `TraceLens.app` to Applications. The first time, right-click it and choose *Open*, because
  the app is not notarised.
- **Linux:** extract the tar.gz and run `TraceLens/TraceLens`.

### From source

```bash
pip install -e ".[ewf]"        # Python 3.11+, Perl (preinstalled on macOS/Linux; bundled on Windows)
tracelens-gui                  # desktop app
tracelens-cli --help               # command line
```

## Command line

```bash
tracelens-cli examine photo.jpg --report report.pdf
tracelens-cli batch ./photos --case ./case-2026-0042 --csv results.csv
tracelens-cli recover sdcard.dd --out ./recovered --examine
tracelens-cli recover evidence.E01 --out ./recovered --formats jpeg,png,tiff
tracelens-cli report --case ./case-2026-0042 --out report.docx --examiner "A. Examiner"
tracelens-cli compare original.jpg posted.jpg --report comparison.pdf
tracelens-cli find-source posted.jpg ./photos
tracelens-cli iphone extraction.zip --list
```

To scan a physical drive (`\\.\PhysicalDrive1`, `/dev/rdisk4`, `/dev/sdb`) you need administrator rights.
Always save recovered files to a different drive from the one you are scanning.

## Building installers

Pushing a tag `v*` to GitHub runs `.github/workflows/build.yml`. It tests and builds on Windows, macOS
(Apple Silicon and Intel) and Linux, then attaches the zips to a GitHub Release. To build locally, run:

```bash
pip install pyinstaller && pyinstaller packaging/tracelens.spec --noconfirm
```

## Limitations

- Findings indicate rather than prove. A skilled forger who rewrites all metadata may not be detected.
- Re-saving a JPEG at a *lower* quality than before cannot be detected by the double-compression check.
- The carver recovers files stored in one continuous piece. Fragmented files are saved as `.partial`.
- Videos get metadata and timestamp checks only.

## Credits and licence

- Metadata engine: [ExifTool](https://exiftool.org) by Phil Harvey (bundled, Perl Artistic/GPL).
- Carving approach modelled on [PhotoRec](https://www.cgsecurity.org/wiki/PhotoRec) by Christophe Grenier (GPL).
- Compression fingerprints derived from ExifTool's `JPEGDigest` table.
- Photos.sqlite code meanings generated from [iLEAPP](https://github.com/abrignoni/iLEAPP) reference queries
  (MIT licence, vendored in `vendor/ileapp-ref/`), based on Scott Koenig's Photos.sqlite research.
- UFDR file mapping as documented by [UFDR2DIR](https://github.com/DFIRScience/UFDR2DIR) (MIT).
- HEIC decoding: pillow-heif / libheif. Time zones: timezonefinder (MIT) with offline data.

TraceLens is free software under the **GNU General Public License v3.0 or later**. See `LICENSE`.
