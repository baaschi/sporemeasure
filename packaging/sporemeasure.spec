# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
import sys

packaging_dir = Path(SPECPATH)
project_dir = packaging_dir.parent

a = Analysis(
    [str(packaging_dir / "frozen_entry.py")],
    pathex=[str(project_dir / "src")],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SporeMeasure",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="SporeMeasure",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="SporeMeasure.app",
        bundle_identifier="org.sporemeasure.desktop",
        info_plist={"CFBundleName": "SporeMeasure"},
    )
