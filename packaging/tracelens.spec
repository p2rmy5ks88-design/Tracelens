# -*- mode: python ; coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# Build: pyinstaller packaging/tracelens.spec --noconfirm
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src"
is_win = sys.platform == "win32"
is_mac = sys.platform == "darwin"

vendor = [(str(ROOT / "vendor" / ("exiftool-win" if is_win else "exiftool")),
           "vendor/" + ("exiftool-win" if is_win else "exiftool"))]
datas = vendor + [
    (str(SRC / "tracelens" / "checks" / "data"), "tracelens/checks/data"),
    (str(SRC / "tracelens" / "extraction" / "data"), "tracelens/extraction/data"),
    (str(ROOT / "LICENSE"), "."),
]
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules
binaries = collect_dynamic_libs("c2pa") + collect_dynamic_libs("pillow_heif")
datas += collect_data_files("timezonefinder") + collect_data_files("tzdata")
hidden = collect_submodules("tracelens") + collect_submodules("timezonefinder") + collect_submodules("tzdata") + ["pyewf", "pillow_heif"]
excludes = ["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.Qt3DCore",
            "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization", "matplotlib", "scipy"]

gui = Analysis([str(ROOT / "packaging" / "launch_gui.py")], pathex=[str(SRC)], datas=datas, binaries=binaries,
               hiddenimports=hidden, excludes=excludes)
cli = Analysis([str(ROOT / "packaging" / "launch_cli.py")], pathex=[str(SRC)], datas=[], binaries=binaries,
               hiddenimports=hidden, excludes=excludes + ["PySide6"])
MERGE((gui, "TraceLens", "TraceLens"), (cli, "tracelens-cli", "tracelens-cli"))

gui_pyz = PYZ(gui.pure)
cli_pyz = PYZ(cli.pure)
gui_exe = EXE(gui_pyz, gui.scripts, [], exclude_binaries=True, name="TraceLens", console=False,
              icon=None, argv_emulation=is_mac)
# The CLI name must differ from "TraceLens" by more than letter case: Windows and macOS file systems
# are case-insensitive, so "tracelens" would overwrite the desktop app.
cli_exe = EXE(cli_pyz, cli.scripts, [], exclude_binaries=True, name="tracelens-cli", console=True)
coll = COLLECT(gui_exe, gui.binaries, gui.datas, cli_exe, cli.binaries, cli.datas, name="TraceLens")
if is_mac:
    app = BUNDLE(coll, name="TraceLens.app", bundle_identifier="org.tracelens.app",
                 info_plist={"NSHighResolutionCapable": True, "CFBundleShortVersionString": "0.2.0"})
