# TraceLens

Free, open-source forensic examination and recovery of images, for Windows, macOS and Linux.

TraceLens puts two jobs into one tool. You can **examine** an image to find out which device made it, when it
was taken, where it was taken and whether it has been edited. You can also **recover** deleted images from disk
images, E01 evidence files, drives and memory cards. Results export as **PDF or Word reports**.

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
tracelens --help               # command line
```

## Command line

```bash
tracelens examine photo.jpg --report report.pdf
tracelens batch ./photos --case ./case-2026-0042 --csv results.csv
tracelens recover sdcard.dd --out ./recovered --examine
tracelens recover evidence.E01 --out ./recovered --formats jpeg,png,tiff
tracelens report --case ./case-2026-0042 --out report.docx --examiner "A. Examiner"
tracelens compare original.jpg posted.jpg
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

TraceLens is free software under the **GNU General Public License v3.0 or later**. See `LICENSE`.
