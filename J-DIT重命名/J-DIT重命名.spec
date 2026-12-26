# -*- mode: python ; coding: utf-8 -*-
#
# PyInstaller spec：J-DIT重命名（macOS / arm64）
# 直接使用：  pyinstaller J-DIT重命名.spec
# 输出目录可覆盖：pyinstaller --distpath ... --workpath ... J-DIT重命名.spec
# 版本号可覆盖（供 scripts/build.sh --version 使用）：BR_APP_VERSION=1.2.0 pyinstaller ...
#
# 相对路径（'J-DIT重命名.py'、'J-DIT重命名.icns'）以运行 pyinstaller 时的工作目录为准，
# 因此必须在项目根目录执行（scripts/build.sh 会自动 cd 到项目根目录）。
# PyInstaller spec: J-DIT Rename (macOS / arm64). Direct use:
# pyinstaller J-DIT重命名.spec; output dirs overridable via --distpath/--workpath;
# version overridable via BR_APP_VERSION (used by scripts/build.sh --version).
# Relative paths resolve against the cwd when pyinstaller runs, so run it from
# the project root (scripts/build.sh cds there automatically).

import os

APP_NAME = 'J-DIT重命名'
BUNDLE_ID = 'com.jamie.jditrenamer'
APP_VERSION = os.environ.get('BR_APP_VERSION', '1.1.0')

# Info.plist 修正要点：
#  - CFBundleIdentifier：旧包是中文名，不是合法反 DNS，改为 com.jamie.jditrenamer
#  - CFBundleShortVersionString/CFBundleVersion：旧包为 0.0.0，显式给 1.1.0 / 1
#  - NSHighResolutionCapable：Retina 高分辨率
#  - LSMinimumSystemVersion：macOS 11.0+
#  - NSHumanReadableCopyright：按需求留空
# Info.plist fixes: CFBundleIdentifier (old bundle used a Chinese name, not valid
# reverse-DNS -> com.jamie.jditrenamer); version strings (old bundle was 0.0.0 ->
# explicit 1.1.0 / 1); NSHighResolutionCapable (Retina); LSMinimumSystemVersion
# macOS 11.0+; NSHumanReadableCopyright left empty per requirement.
INFO_PLIST = {
    'CFBundleIdentifier': BUNDLE_ID,
    'CFBundleShortVersionString': APP_VERSION,
    'CFBundleVersion': '1',
    'NSHighResolutionCapable': True,
    'LSMinimumSystemVersion': '11.0',
    'NSHumanReadableCopyright': '',
}


a = Analysis(
    ['J-DIT重命名.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=['tkinter', 'tkinter.ttk', 'AppKit', 'Foundation'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

# arm64 原生包：target_arch='arm64'（python.org 的 python3.10 是 universal2，含 arm64 slice）
# upx=False：UPX 压缩会破坏 arm64 Mach-O 签名/加载，macOS 上必须关闭。
# Native arm64 bundle: target_arch='arm64' (python.org python3.10 is universal2
# with an arm64 slice). upx=False: UPX breaks arm64 Mach-O signing/loading and
# must stay off on macOS.
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch='arm64',
    codesign_identity=None,
    entitlements_file=None,
    info_plist=INFO_PLIST,
    icon=['J-DIT重命名.icns'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=APP_NAME,
)
app = BUNDLE(
    coll,
    name=APP_NAME + '.app',
    icon='J-DIT重命名.icns',
    bundle_identifier=BUNDLE_ID,
    info_plist=INFO_PLIST,
)
