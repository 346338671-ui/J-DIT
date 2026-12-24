#!/usr/bin/env bash
#
# J-DIT重命名 —— macOS .app 构建脚本
#
# 功能：
#   1. 用 python.org 的 Python 3.10（已装 PyInstaller + tkinter + pyobjc）打包
#   2. 清理旧 build/dist，按 spec 产出 dist/J-DIT重命名.app
#   3. 临时 ad-hoc 签名（codesign --force --deep -s -）并用 codesign -v 校验
#   4. xattr -cr 清除扩展属性，plutil 校验 Info.plist 关键项
#   5. 直接运行 app 内 MacOS 二进制做启动冒烟（后台运行 N 秒，无 traceback 且进程存活）
#   6. 打印产物路径、体积、签名信息；可选 ditto 打成 zip
#
# 用法：
#   scripts/build.sh [选项]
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
#
# 示例：
#   scripts/build.sh
#   scripts/build.sh --version 1.2.0
#   scripts/build.sh --project scripts/scratch_v0 --version 0.0.0-scratch --distpath dist --workpath build
#
# 注意：必须在项目根目录内执行；脚本会自动 cd 到 --project 目录（spec 内相对路径依赖 cwd）。
#       PYTHON 环境变量可覆盖解释器路径。

set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
ROOT=$(cd "$SCRIPT_DIR/.." && pwd -P)

# ---- 默认参数 ---------------------------------------------------------------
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
step() { printf '\n▶ %s\n' "$*"; }
ok()   { printf '  ✓ %s\n' "$*"; }
die()  { printf '❌ %s\n' "$*" >&2; exit 1; }

on_err() {
    local rc=$1 line=$2 cmd=$3
    printf '\n❌ 构建失败（exit=%s），失败命令（build.sh 第 %s 行）：\n   %s\n' "$rc" "$line" "$cmd" >&2
    exit "$rc"
}
trap 'on_err $? "$LINENO" "$BASH_COMMAND"' ERR

usage() { sed -n '2,40p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

# 把相对路径按项目目录解析成绝对路径
abs_path() {
    case "$1" in
        /*) printf '%s' "$1" ;;
        *)  printf '%s/%s' "$PROJECT_DIR" "$1" ;;
    esac
}

# 只允许删除项目根目录内部、且明显不是根/家目录的路径
safe_rm_rf() {
    local p=$1
    if [ -z "$p" ] || [ "$p" = "/" ] || [ "$p" = "$HOME" ] || [ "$p" = "$ROOT" ]; then
        die "拒绝删除危险路径：'$p'"
    fi
    case "$p" in
        "$ROOT"/*) rm -rf "$p" ;;
        *)         die "拒绝删除项目目录之外的路径：'$p'" ;;
    esac
}

# ---- 参数解析 ---------------------------------------------------------------
while [ $# -gt 0 ]; do
    case "$1" in
        --version)       [ $# -ge 2 ] || die "--version 缺少参数"; VERSION=$2; shift 2 ;;
        --project)       [ $# -ge 2 ] || die "--project 缺少参数"; PROJECT_DIR=$2; shift 2 ;;
        --source)        [ $# -ge 2 ] || die "--source 缺少参数"; SOURCE=$2; shift 2 ;;
        --spec)          [ $# -ge 2 ] || die "--spec 缺少参数"; SPEC=$2; shift 2 ;;
        --distpath)      [ $# -ge 2 ] || die "--distpath 缺少参数"; DISTPATH=$2; shift 2 ;;
        --workpath)      [ $# -ge 2 ] || die "--workpath 缺少参数"; WORKPATH=$2; shift 2 ;;
        --smoke-seconds) [ $# -ge 2 ] || die "--smoke-seconds 缺少参数"; SMOKE_SECONDS=$2; shift 2 ;;
        --zip)           MAKE_ZIP=1; shift ;;
        -h|--help)       usage; exit 0 ;;
        *)               die "未知参数：$1（用 --help 查看用法）" ;;
    esac
done

# ---- 路径解析与校验 ---------------------------------------------------------
[ -d "$PROJECT_DIR" ] || die "项目目录不存在：$PROJECT_DIR"
PROJECT_DIR=$(cd "$PROJECT_DIR" && pwd -P)
SPEC=${SPEC:-"$PROJECT_DIR/$APP_BASENAME.spec"}
SOURCE=${SOURCE:-"$PROJECT_DIR/$APP_BASENAME.py"}
DISTPATH=$(abs_path "${DISTPATH:-dist}")
WORKPATH=$(abs_path "${WORKPATH:-build}")
ICNS="$PROJECT_DIR/$APP_BASENAME.icns"
APP="$DISTPATH/$APP_BASENAME.app"
PLIST="$APP/Contents/Info.plist"
BIN="$APP/Contents/MacOS/$APP_BASENAME"

[ -x "$PYTHON" ] || die "解释器不存在或不可执行：$PYTHON"
"$PYTHON" -c 'import PyInstaller, tkinter' 2>/dev/null \
    || die "解释器缺少 PyInstaller 或 tkinter：$PYTHON"
"$PYTHON" -c 'import AppKit, Foundation' 2>/dev/null \
    || printf '  ⚠ 解释器缺少 pyobjc(AppKit/Foundation)，app 将回退到无 NSOpenPanel 模式\n'
[ -f "$SOURCE" ] || die "找不到主程序文件：$SOURCE"
[ -f "$SPEC" ]   || die "找不到 spec：$SPEC"
[ -f "$ICNS" ]   || die "找不到图标：$ICNS"

printf '════════════════════════════════════════════════════════\n'
printf ' 构建 %s.app\n' "$APP_BASENAME"
printf ' 解释器 : %s\n' "$PYTHON"
printf ' 项目   : %s\n' "$PROJECT_DIR"
printf ' 源文件 : %s\n' "$SOURCE"
printf ' spec   : %s\n' "$SPEC"
printf ' 版本   : %s\n' "$VERSION"
printf ' 输出   : %s\n' "$DISTPATH"
printf '════════════════════════════════════════════════════════\n'

cd "$PROJECT_DIR"

# ---- 1. 清理旧产物 ----------------------------------------------------------
step "1/7 清理旧 build/dist"
safe_rm_rf "$DISTPATH"
safe_rm_rf "$WORKPATH"
mkdir -p "$DISTPATH" "$WORKPATH"
ok "已清理：$DISTPATH / $WORKPATH"

# ---- 2. PyInstaller 构建 ----------------------------------------------------
# 沙箱/CI 环境下 ~/Library/Application Support/pyinstaller 可能不可写（--clean 会 rmtree 它，
# 报 PermissionError: index.dat）。把 PyInstaller 缓存目录重定向到 workpath 内解决。
step "2/7 PyInstaller 构建（首次可能 1-3 分钟）"
export PYINSTALLER_CONFIG_DIR="$WORKPATH/pyinstaller-cache"
mkdir -p "$PYINSTALLER_CONFIG_DIR"
BR_APP_VERSION="$VERSION" "$PYTHON" -m PyInstaller \
    --noconfirm --clean \
    --log-level=INFO \
    --distpath "$DISTPATH" \
    --workpath "$WORKPATH" \
    "$SPEC"
[ -d "$APP" ] || die "构建完成但未找到产物：$APP"
[ -f "$PLIST" ] || die "产物缺少 Info.plist：$PLIST"
[ -x "$BIN" ] || die "产物缺少可执行文件或不可执行：$BIN"
ARCHS=$(file -b "$BIN")
case "$ARCHS" in
    *arm64*) ok "可执行文件架构：arm64（$(printf '%s' "$ARCHS" | sed 's/.*: //')）" ;;
    *) die "可执行文件不是 arm64：$ARCHS" ;;
esac

# ---- 3. 临时签名 ------------------------------------------------------------
step "3/7 ad-hoc 临时签名 + 校验"
codesign --force --deep -s - "$APP"
codesign -v "$APP"
ok "codesign -v 通过"
codesign -dv "$APP" 2>&1 | sed 's/^/    /'

# ---- 4. xattr 清理（签名后清理，并复验签名未被破坏）-------------------------
step "4/7 xattr -cr 清除扩展属性"
xattr -cr "$APP"
codesign -v "$APP"
ok "xattr -cr 后签名依然有效"

# ---- 5. plutil 校验 Info.plist ---------------------------------------------
step "5/7 plutil 校验 Info.plist"
plutil -p "$PLIST" | sed 's/^/    /'
plist_get() { plutil -extract "$1" raw -o - "$PLIST" 2>/dev/null; }
check_kv() {
    local key=$1 want=$2 actual
    actual=$(plist_get "$key") || die "Info.plist 缺少键：$key"
    [ "$actual" = "$want" ] || die "Info.plist $key='$actual'，期望 '$want'"
    ok "$key = $actual"
}
check_kv CFBundleIdentifier "com.jamie.jditrenamer"
check_kv CFBundleShortVersionString "$VERSION"
check_kv CFBundleVersion "1"
check_kv NSHighResolutionCapable "true"
check_kv LSMinimumSystemVersion "11.0"

# ---- 6. 启动冒烟 ------------------------------------------------------------
step "6/7 启动冒烟（后台运行 ${SMOKE_SECONDS}s，检查进程存活 + stderr 无 traceback）"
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
kill -TERM "$APP_PID" 2>/dev/null || true
wait "$APP_PID" 2>/dev/null || true
if grep -q 'Traceback (most recent call last)' "$SMOKE_LOG"; then
    printf '    stderr 日志（%s）：\n' "$SMOKE_LOG"
    sed 's/^/    | /' "$SMOKE_LOG"
    die "启动冒烟失败：stderr 出现 Python traceback"
fi
if [ "$ALIVE" -ne 1 ]; then
    printf '    stderr 日志（%s）：\n' "$SMOKE_LOG"
    sed 's/^/    | /' "$SMOKE_LOG"
    die "启动冒烟失败：进程在 ${SMOKE_SECONDS}s 内退出"
fi
if [ -s "$SMOKE_LOG" ]; then
    printf '    stderr（非致命，供参考）：\n'
    sed 's/^/    | /' "$SMOKE_LOG"
else
    ok "stderr 为空"
fi
ok "进程存活 ${SMOKE_SECONDS}s 且无 traceback"

# ---- 7. 汇总 ----------------------------------------------------------------
step "7/7 产物汇总"
SIZE=$(du -sh "$APP" | awk '{print $1}')
SHA=$(shasum -a 256 "$BIN" | awk '{print $1}')
if [ "$MAKE_ZIP" = 1 ]; then
    ZIP="$DISTPATH/$APP_BASENAME.zip"
    rm -f "$ZIP"
    # 分享包结构：J-DIT重命名/J-DIT重命名.app + 使用说明.txt
    STAGE="$WORKPATH/share/$APP_BASENAME"
    rm -rf "$WORKPATH/share"
    mkdir -p "$STAGE"
    ditto "$APP" "$STAGE/$APP_BASENAME.app"
    if [ -f "$PROJECT_DIR/使用说明.txt" ]; then
        cp "$PROJECT_DIR/使用说明.txt" "$STAGE/使用说明.txt"
    else
        printf '  ⚠ 项目根目录没有 使用说明.txt，zip 里只有 app\n'
    fi
    ditto -c -k --sequesterRsrc --keepParent "$STAGE" "$ZIP"
    ok "zip：${ZIP}（$(du -sh "$ZIP" | awk '{print $1}')，内含 app + 使用说明.txt）"
fi
printf '\n════════════════════════════════════════════════════════\n'
printf ' ✅ 构建成功\n'
printf ' 产物   : %s\n' "$APP"
printf ' 版本   : %s\n' "$VERSION"
printf ' 体积   : %s\n' "$SIZE"
printf ' 二进制 : %s\n' "$BIN"
printf ' sha256 : %s\n' "$SHA"
printf '════════════════════════════════════════════════════════\n'
