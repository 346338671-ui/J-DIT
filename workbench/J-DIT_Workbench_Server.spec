# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec：Workbench 本地校验服务后端（verify_server.py）。
# 由 workbench/重打包Workbench.command 在 workbench/ 目录内运行打包。
# PyInstaller spec: Workbench local verification backend (verify_server.py),
# built by workbench/重打包Workbench.command from inside workbench/.


a = Analysis(
    ['verify_server.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='J-DIT_Workbench_Server',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='J-DIT_Workbench_Server',
)
