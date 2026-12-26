# J-DIT重命名 — macOS build guide

This directory is the packaging toolchain: `build.sh` (build + self-check) + `scratch_v0/` (an isolated build area for v0 regression checks). Source, `.icns` and `.spec` live in the project root; the final artifact is output to `dist/J-DIT重命名.app` in the root.

## 1. Environment requirements

| Item | Value |
|---|---|
| Interpreter | `/Library/Frameworks/Python.framework/Versions/3.10/bin/python3` (**absolute path required**; the system `python3` has no PyInstaller/tkinter) |
| PyInstaller | 6.22.3 (installed in that interpreter) |
| Other dependencies | tkinter (Tk 8.6), pyobjc (AppKit/Foundation, for the native open dialog) |
| Machine | macOS arm64 (Apple Silicon), target artifact native `arm64` |
| UPX | **Do not install**: the spec sets `upx=False`; UPX compression breaks arm64 Mach-O signing/loading |

## 2. Quick start

```bash
cd J-DIT重命名

# Default: version 1.1.0, produces dist/J-DIT重命名.app
./scripts/build.sh

# Specify a version (written to Info.plist CFBundleShortVersionString)
./scripts/build.sh --version 1.2.0

# Also produce dist/J-DIT重命名.zip (ditto, preserving signature and resource forks)
./scripts/build.sh --zip
```

The actual packaging command inside the script (equivalent to running pyinstaller directly, reproducible by hand):

```bash
cd J-DIT重命名
BR_APP_VERSION=1.1.0 PYINSTALLER_CONFIG_DIR="$PWD/build/pyinstaller-cache" \
  /Library/Frameworks/Python.framework/Versions/3.10/bin/python3 -m PyInstaller \
  --noconfirm --clean \
  --distpath "$PWD/dist" --workpath "$PWD/build" \
  J-DIT重命名.spec
```

> `PYINSTALLER_CONFIG_DIR` must point at a writable directory: PyInstaller puts its cache in `~/Library/Application Support/pyinstaller` by default, and when that is not writable in a sandbox/CI, `--clean` fails with `PermissionError: 'index.dat'`. The script already redirects it to `build/pyinstaller-cache`.

Spec parameters (all in the constants block at the top of `J-DIT重命名.spec`):

| Constant | Value | Notes |
|---|---|---|
| `APP_NAME` | `J-DIT重命名` | Artifact name `J-DIT重命名.app` |
| `BUNDLE_ID` | `com.jamie.jditrenamer` | Valid reverse-DNS identifier (the old bundle id was Chinese, invalid) |
| `APP_VERSION` | Env var `BR_APP_VERSION`, default `1.1.0` | Written to `CFBundleShortVersionString` |
| `INFO_PLIST` | See spec | `CFBundleVersion=1`, `NSHighResolutionCapable=True`, `LSMinimumSystemVersion=11.0`, `NSHumanReadableCopyright=''` |
| `upx` | `False` (EXE/COLLECT) | Must be off on arm64 |
| `strip` | `False` | Keep as is |
| `target_arch` | `'arm64'` | arm64 native package only |
| `console` | `False` | GUI app |

## 3. What build.sh does (7 steps; any failure exits non-zero and prints the failing command)

1. **Clean** the old `dist/` and `build/` (with safety checks: refuses to delete `/`, `$HOME`, or paths outside the project root)
2. **PyInstaller build** (`--noconfirm --clean --distpath --workpath`), verifying the `.app`, `Info.plist` and main binary exist and are arm64
3. **Ad-hoc signing**: `codesign --force --deep -s - dist/J-DIT重命名.app`, after which `codesign -v` must pass
4. **`xattr -cr`** clears extended attributes, then **re-verifies the signature is still valid**
5. **plutil check** of five Info.plist items: `CFBundleIdentifier`, `CFBundleShortVersionString`, `CFBundleVersion`, `NSHighResolutionCapable`, `LSMinimumSystemVersion`
6. **Launch smoke test**: runs `dist/J-DIT重命名.app/Contents/MacOS/J-DIT重命名` directly in the background for 8 seconds (`--smoke-seconds` adjusts), requiring "process alive" and "no `Traceback (most recent call last)` on stderr"; then ends the process with SIGTERM and prints stderr
7. **Summary**: prints the artifact path, `du -sh` size, and the main binary's sha256; with `--zip`, additionally runs `ditto -c -k --sequesterRsrc --keepParent`

> This machine has no `screencapture` / System Events permission, so the smoke test **does not use** screenshots or AppleScript. To additionally confirm the GUI registered, use `lsappinfo list | grep -A5 'bundleID="com.jamie.jditrenamer"'`; you should see `type="Foreground"`, `fileType="APPL"`, `Arch=ARM64`.

## 4. Chain regression with v0 (without polluting the final artifact)

`scratch_v0/` is an isolated build area: its `J-DIT重命名.py` is a copy of `original/批量重命名.v0.py`, and `.icns`/`.spec` are copies too; all build output lands in `scratch_v0/dist|build` and never overwrites the root `dist/`.

> Note: after the v1 final build, `scripts/scratch_v0/` and `scripts/scratch_v1/` were deleted as the lead requested (about 193MB total, all rebuildable temporary artifacts). To run the v0 regression again, rebuild the scratch directory from `original/批量重命名.v0.py` plus the root `.spec`/`.icns` with the commands in this section.

```bash
cd J-DIT重命名
mkdir -p scripts/scratch_v0
cp original/批量重命名.v0.py scripts/scratch_v0/J-DIT重命名.py
cp J-DIT重命名.icns J-DIT重命名.spec scripts/scratch_v0/
./scripts/build.sh --project scripts/scratch_v0 \
  --version 0.0.0-scratch --distpath dist --workpath build --smoke-seconds 8
```

Measured (2026-10-25, arm64 / Python 3.10.10 / PyInstaller 6.22.3):

- PyInstaller packaging about 6.5s; the full flow (including the 8s smoke test) about 20s
- Artifact `scripts/scratch_v0/dist/J-DIT重命名.app`, `du -sh` = 25M, 379 files
- `codesign -v` passes, `Identifier=com.jamie.jditrenamer`, `Signature=adhoc`
- `plutil -p` five-item check all green (scratch version = `0.0.0-scratch`)
- Main binary stays alive 8s after launch, stderr empty, registered with LaunchServices as a Foreground APPL

## 5. Common problems

| Symptom | Cause / fix |
|---|---|
| `PermissionError: ... 'index.dat'` | PyInstaller cache directory not writable; confirm `PYINSTALLER_CONFIG_DIR` points inside the workspace (build.sh already handles this) |
| `codesign -v` fails | Check whether the `.app` contents were modified after signing (changing `Info.plist` or swapping the icon requires re-signing) |
| Double-click says "cannot verify developer" | This script does local ad-hoc signing only; distributing to others needs Developer ID signing + `notarytool` notarization. For local use, right-click to open, or `xattr -cr` |
| Process starts then exits within a second | Read `build/smoke.log` and `plutil -p Contents/Info.plist`; usually a Tk/Display problem or a missing `-` signature |
| Confirming there is no UPX | The spec already sets `upx=False`; the main binary should not contain a `UPX!` marker |

## 6. Final artifact record (v1, 2026-10-25)

Build command: `./scripts/build.sh --version 1.1.0 --zip` (source `J-DIT重命名.py`, 1068 lines, sha256 = `6bd0a920106b8feecdaa5a12f1c01fe0ca5cb6e72a34af785648611fab236d13`).

| Artifact | Path | Size | sha256 |
|---|---|---|---|
| app | `dist/J-DIT重命名.app` | 25M (du -sk 25748 KB, 380 files) | Main binary `5ec59737158e307ae2f3a84cde0de596423bfa9300c3315ac47c8a13ffe056d3` |
| zip | `dist/J-DIT重命名.zip` | 10,786,044 B (10M, 432 entries, single top level `J-DIT重命名.app/`) | `35ed3fe29620fe0c85e5905b95c5dd9d8e1e73bf700db8a954dd6083525f35ac` |

Verification results (all passed):

- Launch smoke test: running `Contents/MacOS/J-DIT重命名` directly in the background, the process stayed alive 8s with 0 bytes on stderr; `open dist/J-DIT重命名.app` (double-click equivalent) also launched fine
- LaunchServices: `lsappinfo` shows `bundleID="com.jamie.jditrenamer"`, `type="Foreground"`, `fileType="APPL"`, `Arch=ARM64`
- Info.plist: `CFBundleIdentifier=com.jamie.jditrenamer`, `CFBundleShortVersionString=1.1.0`, `CFBundleVersion=1`, `NSHighResolutionCapable=true`, `LSMinimumSystemVersion=11.0` (12 items total)
- Signing: after `codesign --force --deep -s -`, `codesign -v` passes (`Identifier=com.jamie.jditrenamer`, adhoc, Sealed Resources files=392); re-verified after `xattr -cr`; `xattr` list empty
- Source consistency: the main script bytecode extracted from the app's embedded PyInstaller archive matches the v1 source compiled item for item (only `co_filename` is `J-DIT重命名.py`), and the docstring is the v1 opening
- zip: `unzip -t` reports no errors; the ditto-extracted `.app` passes `codesign -v` and its main binary sha256 matches the one in dist

> `dist/J-DIT重命名/` (the COLLECT intermediate directory, 23M) is a PyInstaller BUNDLE byproduct, consistent with the old dist layout, and safe to delete; `dist/J-DIT重命名.zip` contains only the `.app`. Local ad-hoc signing is valid on this machine only; external distribution needs Developer ID + notarization.
