#!/usr/bin/env bash
#
# J-DIT重命名 —— macOS .app 构建脚本
# J-DIT Rename - macOS .app build script
#
# 功能：
#   1. 用 python.org 的 Python 3.10（已装 PyInstaller + tkinter + pyobjc）打包
#   2. 清理旧 build/dist，按 spec 产出 dist/J-DIT重命名.app
#   3. 临时 ad-hoc 签名（codesign --force --deep -s -）并用 codesign -v 校验
#   4. xattr -cr 清除扩展属性，plutil 校验 Info.plist 关键项
#   5. 直接运行 app 内 MacOS 二进制做启动冒烟（后台运行 N 秒，无 traceback 且进程存活）
#   6. 打印产物路径、体积、签名信息；可选 ditto 打成 zip
# What it does: 1. Package with python.org Python 3.10 (PyInstaller + tkinter + pyobjc installed).
# 2. Clean old build/dist; produce dist/J-DIT重命名.app per spec. 3. Ad-hoc sign (codesign --force
# --deep -s -) and verify with codesign -v. 4. xattr -cr clears extended attributes; plutil checks
# key Info.plist entries. 5. Launch smoke test on the app binary (background N seconds, no
# traceback, process alive). 6. Print artifact path, size, signature; optionally ditto a zip.
#
# 用法：
#   scripts/build.sh [选项]
# Usage: scripts/build.sh [options]
#
# 选项：
#   --version VERSION        Info.plist 里的 CFBundleShortVersionString（默认 1.1.0）
#   --project DIR            项目目录（含 .py/.spec/.icns，默认脚本上级目录）
#   --source FILE            主程序 .py（默认 <project>/J-DIT重命名.py；仅用于校验/提示）
#   --spec FILE              spec 文件（默认 <project>/J-DIT重命名.spec）
#   --distpath DIR           PyInstaller 输出目录（默认 <project>/dist；可相对 project）
#   --workpath DIR           PyInstaller 中间目录（默认 <project>/build；可相对 project）
#   --smoke-seconds N        启动冒烟运行秒数（默认 8）
#   --zip                    额外用 ditto 打包 <distpath>/J-DIT重命名.zip（内含 app + 使用说明.txt）
#   -h, --help               显示帮助
# Options: --version VERSION (CFBundleShortVersionString, default 1.1.0); --project DIR (project
# dir with .py/.spec/.icns, default script's parent); --source FILE (main .py, default
# <project>/J-DIT重命名.py; validation/hints only); --spec FILE (default <project>/J-DIT重命名.spec);
# --distpath DIR (PyInstaller output, default <project>/dist, may be relative); --workpath DIR
# (PyInstaller intermediates, default <project>/build); --smoke-seconds N (default 8); --zip (also
# ditto <distpath>/J-DIT重命名.zip with app + user guide); -h, --help.
#
# 示例：
# Examples:
#   scripts/build.sh
#   scripts/build.sh --version 1.2.0
#   scripts/build.sh --project scripts/scratch_v0 --version 0.0.0-scratch --distpath dist --workpath build
#
# 注意：必须在项目根目录内执行；脚本会自动 cd 到 --project 目录（spec 内相对路径依赖 cwd）。
#       PYTHON 环境变量可覆盖解释器路径。
# Note: run inside the project root; the script cds to --project (spec relative paths depend on
# cwd). PYTHON env var overrides the interpreter.

set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
ROOT=$(cd "$SCRIPT_DIR/.." && pwd -P)

# ---- 默认参数 ---------------------------------------------------------------
# Default parameters
PYTHON=${PYTHON:-/Library/Frameworks/Python.framework/Versions/3.10/bin/python3}
VERSION=${VERSION:-1.1.0}
PROJECT_DIR=$ROOT
SOURCE=""
SPEC=""
DISTPATH=""
WORKPATH=""
SMOKE_SECONDS=8
MAKE_ZIP=0
APP_BASENAME="J-DIT重命名"

# ---- 工具函数 ---------------------------------------------------------------
# Helper functions
step() { printf '\n▶ %s\n' "$*"; }
ok()   { printf '  ✓ %s\n' "$*"; }
die()  { printf '❌ %s\n' "$*" >&2; exit 1; }

on_err() {
    local rc=$1 line=$2 cmd=$3
    printf '\n❌ 构建失败（exit=%s），失败命令（build.sh 第 %s 行）/ Build failed (exit=%s), failing command (build.sh line %s):\n   %s\n' "$rc" "$line" "$rc" "$line" "$cmd" >&2
    exit "$rc"
}
trap 'on_err $? "$LINENO" "$BASH_COMMAND"' ERR

usage() { sed -n '2,40p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

# 把相对路径按项目目录解析成绝对路径
# Resolve a relative path against the project dir to an absolute path.
abs_path() {
    case "$1" in
        /*) printf '%s' "$1" ;;
        *)  printf '%s/%s' "$PROJECT_DIR" "$1" ;;
    esac
}

# 只允许删除项目根目录内部、且明显不是根/家目录的路径
# Only allow deleting paths inside the project root that are clearly not root/home.
safe_rm_rf() {
    local p=$1
    if [ -z "$p" ] || [ "$p" = "/" ] || [ "$p" = "$HOME" ] || [ "$p" = "$ROOT" ]; then
        die "拒绝删除危险路径 / Refusing to delete dangerous path: '$p'"
    fi
    case "$p" in
        "$ROOT"/*) rm -rf "$p" ;;
        *)         die "拒绝删除项目目录之外的路径 / Refusing to delete path outside project dir: '$p'" ;;
    esac
}

# ---- 参数解析 ---------------------------------------------------------------
# Argument parsing
while [ $# -gt 0 ]; do
    case "$1" in
        --version)       [ $# -ge 2 ] || die "--version 缺少参数 / --version needs an argument"; VERSION=$2; shift 2 ;;
        --project)       [ $# -ge 2 ] || die "--project 缺少参数 / --project needs an argument"; PROJECT_DIR=$2; shift 2 ;;
        --source)        [ $# -ge 2 ] || die "--source 缺少参数 / --source needs an argument"; SOURCE=$2; shift 2 ;;
        --spec)          [ $# -ge 2 ] || die "--spec 缺少参数 / --spec needs an argument"; SPEC=$2; shift 2 ;;
        --distpath)      [ $# -ge 2 ] || die "--distpath 缺少参数 / --distpath needs an argument"; DISTPATH=$2; shift 2 ;;
        --workpath)      [ $# -ge 2 ] || die "--workpath 缺少参数 / --workpath needs an argument"; WORKPATH=$2; shift 2 ;;
        --smoke-seconds) [ $# -ge 2 ] || die "--smoke-seconds 缺少参数 / --smoke-seconds needs an argument"; SMOKE_SECONDS=$2; shift 2 ;;
        --zip)           MAKE_ZIP=1; shift ;;
        -h|--help)       usage; exit 0 ;;
        *)               die "未知参数 / Unknown argument: $1（用 --help 查看用法 / see --help）" ;;
    esac
done

# ---- 路径解析与校验 ---------------------------------------------------------
# Path resolution and validation
[ -d "$PROJECT_DIR" ] || die "项目目录不存在 / Project dir does not exist: $PROJECT_DIR"
PROJECT_DIR=$(cd "$PROJECT_DIR" && pwd -P)
SPEC=${SPEC:-"$PROJECT_DIR/$APP_BASENAME.spec"}
SOURCE=${SOURCE:-"$PROJECT_DIR/$APP_BASENAME.py"}
DISTPATH=$(abs_path "${DISTPATH:-dist}")
WORKPATH=$(abs_path "${WORKPATH:-build}")
ICNS="$PROJECT_DIR/$APP_BASENAME.icns"
APP="$DISTPATH/$APP_BASENAME.app"
PLIST="$APP/Contents/Info.plist"
BIN="$APP/Contents/MacOS/$APP_BASENAME"

[ -x "$PYTHON" ] || die "解释器不存在或不可执行 / Interpreter missing or not executable: $PYTHON"
"$PYTHON" -c 'import PyInstaller, tkinter' 2>/dev/null \
    || die "解释器缺少 PyInstaller 或 tkinter / Interpreter lacks PyInstaller or tkinter: $PYTHON"
"$PYTHON" -c 'import AppKit, Foundation' 2>/dev/null \
    || printf '  ⚠ 解释器缺少 pyobjc(AppKit/Foundation)，app 将回退到无 NSOpenPanel 模式 / Interpreter lacks pyobjc; app falls back to no-NSOpenPanel mode\n'
[ -f "$SOURCE" ] || die "找不到主程序文件 / Main program file not found: $SOURCE"
[ -f "$SPEC" ]   || die "找不到 spec / Spec not found: $SPEC"
[ -f "$ICNS" ]   || die "找不到图标 / Icon not found: $ICNS"

printf '════════════════════════════════════════════════════════\n'
printf ' 构建 / Building %s.app\n' "$APP_BASENAME"
printf ' 解释器 / Interpreter : %s\n' "$PYTHON"
printf ' 项目 / Project   : %s\n' "$PROJECT_DIR"
printf ' 源文件 / Source : %s\n' "$SOURCE"
printf ' spec   : %s\n' "$SPEC"
printf ' 版本 / Version   : %s\n' "$VERSION"
printf ' 输出 / Output   : %s\n' "$DISTPATH"
printf '════════════════════════════════════════════════════════\n'

cd "$PROJECT_DIR"

# ---- 1. 清理旧产物 ----------------------------------------------------------
# 1. Clean old artifacts
step "1/7 清理旧 build/dist / Clean old build/dist"
safe_rm_rf "$DISTPATH"
safe_rm_rf "$WORKPATH"
mkdir -p "$DISTPATH" "$WORKPATH"
ok "已清理 / Cleaned: $DISTPATH / $WORKPATH"

# ---- 2. PyInstaller 构建 ----------------------------------------------------
# 沙箱/CI 环境下 ~/Library/Application Support/pyinstaller 可能不可写（--clean 会 rmtree 它，
# 报 PermissionError: index.dat）。把 PyInstaller 缓存目录重定向到 workpath 内解决。
# 2. PyInstaller build. In sandbox/CI, ~/Library/Application Support/pyinstaller may be unwritable
# (--clean rmtree fails with PermissionError: index.dat); redirect the PyInstaller cache into
# workpath.
step "2/7 PyInstaller 构建（首次可能 1-3 分钟）/ PyInstaller build (first run may take 1-3 min)"
export PYINSTALLER_CONFIG_DIR="$WORKPATH/pyinstaller-cache"
mkdir -p "$PYINSTALLER_CONFIG_DIR"
BR_APP_VERSION="$VERSION" "$PYTHON" -m PyInstaller \
    --noconfirm --clean \
    --log-level=INFO \
    --distpath "$DISTPATH" \
    --workpath "$WORKPATH" \
    "$SPEC"
[ -d "$APP" ] || die "构建完成但未找到产物 / Build finished but artifact not found: $APP"
[ -f "$PLIST" ] || die "产物缺少 Info.plist / Artifact missing Info.plist: $PLIST"
[ -x "$BIN" ] || die "产物缺少可执行文件或不可执行 / Artifact executable missing or not executable: $BIN"
ARCHS=$(file -b "$BIN")
case "$ARCHS" in
    *arm64*) ok "可执行文件架构 / Executable arch: arm64（$(printf '%s' "$ARCHS" | sed 's/.*: //')）" ;;
    *) die "可执行文件不是 arm64 / Executable is not arm64: $ARCHS" ;;
esac

# ---- 3. 临时签名 ------------------------------------------------------------
# 3. Ad-hoc signing
step "3/7 ad-hoc 临时签名 + 校验 / Ad-hoc signing + verify"
codesign --force --deep -s - "$APP"
codesign -v "$APP"
ok "codesign -v 通过 / passed"
codesign -dv "$APP" 2>&1 | sed 's/^/    /'

# ---- 4. xattr 清理（签名后清理，并复验签名未被破坏）-------------------------
# 4. xattr cleanup (after signing; re-verify the signature survived)
step "4/7 xattr -cr 清除扩展属性 / Clear extended attributes"
xattr -cr "$APP"
codesign -v "$APP"
ok "xattr -cr 后签名依然有效 / Signature still valid after xattr -cr"

# ---- 5. plutil 校验 Info.plist ---------------------------------------------
# 5. plutil Info.plist check
step "5/7 plutil 校验 Info.plist / plutil Info.plist check"
plutil -p "$PLIST" | sed 's/^/    /'
plist_get() { plutil -extract "$1" raw -o - "$PLIST" 2>/dev/null; }
check_kv() {
    local key=$1 want=$2 actual
    actual=$(plist_get "$key") || die "Info.plist 缺少键 / Info.plist missing key: $key"
    [ "$actual" = "$want" ] || die "Info.plist $key='$actual'，期望 / expected '$want'"
    ok "$key = $actual"
}
check_kv CFBundleIdentifier "com.jamie.jditrenamer"
check_kv CFBundleShortVersionString "$VERSION"
check_kv CFBundleVersion "1"
check_kv NSHighResolutionCapable "true"
check_kv LSMinimumSystemVersion "11.0"

# ---- 6. 启动冒烟 ------------------------------------------------------------
# 6. Launch smoke test
step "6/7 启动冒烟（后台运行 ${SMOKE_SECONDS}s，检查进程存活 + stderr 无 traceback）/ Launch smoke (run ${SMOKE_SECONDS}s in background; process alive + no stderr traceback)"
SMOKE_LOG="$WORKPATH/smoke.log"
: > "$SMOKE_LOG"
"$BIN" >"$SMOKE_LOG" 2>&1 &
APP_PID=$!
sleep "$SMOKE_SECONDS"
ALIVE=0
if kill -0 "$APP_PID" 2>/dev/null; then
    ALIVE=1
fi
# 先结束进程再读日志，确保缓冲区刷盘
# Stop the process before reading the log so buffers flush.
kill -TERM "$APP_PID" 2>/dev/null || true
wait "$APP_PID" 2>/dev/null || true
if grep -q 'Traceback (most recent call last)' "$SMOKE_LOG"; then
    printf '    stderr 日志 / stderr log (%s):\n' "$SMOKE_LOG"
    sed 's/^/    | /' "$SMOKE_LOG"
    die "启动冒烟失败：stderr 出现 Python traceback / Launch smoke failed: Python traceback on stderr"
fi
if [ "$ALIVE" -ne 1 ]; then
    printf '    stderr 日志 / stderr log (%s):\n' "$SMOKE_LOG"
    sed 's/^/    | /' "$SMOKE_LOG"
    die "启动冒烟失败：进程在 ${SMOKE_SECONDS}s 内退出 / Launch smoke failed: process exited within ${SMOKE_SECONDS}s"
fi
if [ -s "$SMOKE_LOG" ]; then
    printf '    stderr（非致命，供参考）/ stderr (non-fatal, for reference):\n'
    sed 's/^/    | /' "$SMOKE_LOG"
else
    ok "stderr 为空 / stderr empty"
fi
ok "进程存活 ${SMOKE_SECONDS}s 且无 traceback / Process alive ${SMOKE_SECONDS}s, no traceback"

# ---- 7. 汇总 ----------------------------------------------------------------
# 7. Summary
step "7/7 产物汇总 / Artifact summary"
SIZE=$(du -sh "$APP" | awk '{print $1}')
SHA=$(shasum -a 256 "$BIN" | awk '{print $1}')
if [ "$MAKE_ZIP" = 1 ]; then
    ZIP="$DISTPATH/$APP_BASENAME.zip"
    rm -f "$ZIP"
    # 分享包结构：J-DIT重命名/J-DIT重命名.app + 使用说明.txt
    # Share-package layout: J-DIT重命名/J-DIT重命名.app + 使用说明.txt (user guide)
    STAGE="$WORKPATH/share/$APP_BASENAME"
    rm -rf "$WORKPATH/share"
    mkdir -p "$STAGE"
    ditto "$APP" "$STAGE/$APP_BASENAME.app"
    if [ -f "$PROJECT_DIR/使用说明.txt" ]; then
        cp "$PROJECT_DIR/使用说明.txt" "$STAGE/使用说明.txt"
    else
        printf '  ⚠ 项目根目录没有 使用说明.txt，zip 里只有 app / No user guide in project root; zip holds only the app\n'
    fi
    ditto -c -k --sequesterRsrc --keepParent "$STAGE" "$ZIP"
    ok "zip：${ZIP}（$(du -sh "$ZIP" | awk '{print $1}')，内含 app + 使用说明.txt / contains app + user guide）"
fi
printf '\n════════════════════════════════════════════════════════\n'
printf ' ✅ 构建成功 / Build succeeded\n'
printf ' 产物 / Artifact   : %s\n' "$APP"
printf ' 版本 / Version   : %s\n' "$VERSION"
printf ' 体积 / Size   : %s\n' "$SIZE"
printf ' 二进制 / Binary : %s\n' "$BIN"
printf ' sha256 : %s\n' "$SHA"
printf '════════════════════════════════════════════════════════\n'
