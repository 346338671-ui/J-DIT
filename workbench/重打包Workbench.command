#!/bin/bash
# J-DIT Workbench 重打包脚本（v2.5 本地库+数据备份版，2026-12-20 加原生壳）
# 作用：用当前目录的 verify_server.py 重新打包后端，替换 App 内的旧后端与 HTML，
#       并把 app-shell/J-DIT_Workbench.swift 编译成 App 的原生启动壳
#       （修关闭后点 Dock 图标打不开、必须强制退出的问题）。
# 前置：verify_server.py、J-DIT_Workbench.html、app-shell/J-DIT_Workbench.swift
#       都在本脚本所在目录（或其 app-shell 子目录）。
# 双击运行即可；旧后端与旧启动壳都会备份，不会直接删除。

set -e
cd "$(dirname "$0")"

# App 位置两种布局都认：workbench/J-DIT Workbench.app（现行）
# 或 workbench/J-DIT Workbench/J-DIT Workbench.app（旧布局）
if [ -d "J-DIT Workbench.app" ]; then
    APP="J-DIT Workbench.app"
elif [ -d "J-DIT Workbench/J-DIT Workbench.app" ]; then
    APP="J-DIT Workbench/J-DIT Workbench.app"
else
    APP="J-DIT Workbench.app"
fi
RES="$APP/Contents/Resources"
MACOS_DIR="$APP/Contents/MacOS"
SHELL_SRC="app-shell/J-DIT_Workbench.swift"

echo "=== J-DIT Workbench 重打包 ==="
if [ ! -f "verify_server.py" ] || [ ! -f "J-DIT_Workbench.html" ]; then
    echo "❌ 当前目录缺少 verify_server.py 或 J-DIT_Workbench.html"
    read -n 1 -s -r -p "按任意键关闭..."
    exit 1
fi
if [ ! -d "$APP" ]; then
    echo "❌ 找不到 J-DIT Workbench.app（应在与本脚本同一文件夹）"
    read -n 1 -s -r -p "按任意键关闭..."
    exit 1
fi
if [ ! -f "$SHELL_SRC" ]; then
    echo "❌ 找不到 $SHELL_SRC（原生壳源码）"
    read -n 1 -s -r -p "按任意键关闭..."
    exit 1
fi
# 编译原生壳需要 swiftc（Xcode Command Line Tools）
if ! swiftc --version >/dev/null 2>&1; then
    echo "❌ swiftc 不可用。请先在终端运行 xcode-select --install 装好"
    echo "   Command Line Tools，再重新双击本脚本。"
    read -n 1 -s -r -p "按任意键关闭..."
    exit 1
fi

# 找可用的 Python（与启动校验服务.command 相同的候选顺序，再补 python3）
PYTHON=""
for p in /opt/homebrew/bin/python3 /usr/local/bin/python3 \
         /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
         "$(command -v python3 2>/dev/null)"; do
    if [ -n "$p" ] && [ -x "$p" ]; then PYTHON="$p"; break; fi
done
if [ -z "$PYTHON" ]; then
    echo "❌ 未找到 Python 3，请先从 python.org 安装"
    read -n 1 -s -r -p "按任意键关闭..."
    exit 1
fi
echo "Python: $PYTHON ($("$PYTHON" --version 2>&1))"

# 确保 PyInstaller 与 xxhash 可用（xxhash 让哈希快 10-15 倍）
if ! "$PYTHON" -c "import PyInstaller" 2>/dev/null; then
    echo "正在安装 PyInstaller..."
    "$PYTHON" -m pip install --user pyinstaller
fi
if ! "$PYTHON" -c "import xxhash" 2>/dev/null; then
    echo "正在安装 xxhash..."
    "$PYTHON" -m pip install --user xxhash || echo "⚠️ xxhash 安装失败，将使用 MD5（较慢但可用）"
fi

echo "正在打包后端（约 1-2 分钟）..."
"$PYTHON" -m PyInstaller --noconfirm --clean J-DIT_Workbench_Server.spec

if [ ! -x "dist/J-DIT_Workbench_Server/J-DIT_Workbench_Server" ]; then
    echo "❌ 打包失败：dist/J-DIT_Workbench_Server 不存在"
    read -n 1 -s -r -p "按任意键关闭..."
    exit 1
fi

echo "正在编译原生启动壳..."
swiftc -O -o "/tmp/J-DIT_Workbench_shell" "$SHELL_SRC"

# 先停掉正在运行的旧 App 与旧服务，避免替换时文件被占用
pkill -f "J-DIT Workbench.app/Contents/MacOS/J-DIT_Workbench" 2>/dev/null || true
if lsof -i :8765 -t >/dev/null 2>&1; then
    echo "检测到旧校验服务在运行，正在停止..."
    lsof -i :8765 -t | xargs kill 2>/dev/null || true
    sleep 1
fi

STAMP="$(date +%Y%m%d-%H%M%S)"
if [ -d "$RES/J-DIT_Workbench_Server" ]; then
    mv "$RES/J-DIT_Workbench_Server" "$RES/J-DIT_Workbench_Server.bak-$STAMP"
    echo "旧后端已备份为 J-DIT_Workbench_Server.bak-$STAMP"
fi
cp -R "dist/J-DIT_Workbench_Server" "$RES/J-DIT_Workbench_Server"
cp "J-DIT_Workbench.html" "$RES/J-DIT_Workbench.html"
# v2.5：前端库本地化，libs 随 App 打包，断网可用
if [ -d "libs" ]; then
    rm -rf "$RES/libs"
    cp -R "libs" "$RES/libs"
    echo "本地库已装入 App（libs/）"
else
    echo "⚠️ 当前目录没有 libs 文件夹，XLSX/PDF 功能将不可用"
fi
chmod -R +x "$RES/J-DIT_Workbench_Server"

# 装原生启动壳（旧 bash 启动器先备份，可回退）
if [ -f "$MACOS_DIR/J-DIT_Workbench" ]; then
    cp "$MACOS_DIR/J-DIT_Workbench" "$MACOS_DIR/J-DIT_Workbench.bak-$STAMP"
    echo "旧启动器已备份为 J-DIT_Workbench.bak-$STAMP"
fi
cp "/tmp/J-DIT_Workbench_shell" "$MACOS_DIR/J-DIT_Workbench"
chmod +x "$MACOS_DIR/J-DIT_Workbench"
# 本地编译的 App 做 ad-hoc 签名，避免系统拦截
codesign --force --deep --sign - "$APP" 2>/dev/null || true
xattr -dr com.apple.quarantine "$APP" 2>/dev/null || true

echo ""
echo "✅ 重打包完成。现在双击 J-DIT Workbench.app 启动，"
echo "   页面右上角应显示服务在线，校验模块选「大小 + xxHash3 哈希」会真正计算哈希。"
echo "   关闭浏览器窗口后，点 Dock 里的 App 图标即可重新打开；"
echo "   Dock 右键「退出」会真正退出并停止后端，不用再强制退出。"
echo ""
read -n 1 -s -r -p "按任意键关闭..."
