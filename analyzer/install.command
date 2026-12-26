#!/bin/bash
# ============================================================
#  J-DIT Analyzer v4.9 安装器
#  作者：Jamie
#  双击本文件即可安装（macOS）
# J-DIT Analyzer v4.9 installer. Author: Jamie. Double-click to install (macOS).
# ============================================================
cd "$(dirname "$0")"

echo "============================================================"
echo "  J-DIT Analyzer v4.9  安装器 / Installer"
echo "  DIT 分区分析工具（达芬奇 Resolve 插件）/ DIT zone analysis tool (DaVinci Resolve plugin)"
echo "============================================================"
echo ""

# ---------- 1. 检查 python3 ----------
# 1. Check python3
PY=""
for c in "$(command -v python3)" "/usr/local/bin/python3" "/opt/homebrew/bin/python3"; do
    if [ -n "$c" ] && [ -x "$c" ]; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
    echo "❌ 未找到 python3。/ python3 not found."
    echo "   请先从 https://www.python.org/downloads/ 安装 Python 3（macOS 64-bit installer），"
    echo "   Install Python 3 from https://www.python.org/downloads/ first (macOS 64-bit installer),"
    echo "   安装完成后重新运行本安装器。/ then rerun this installer."
    exit 1
fi
echo "✓ Python3：$PY（$($PY --version 2>&1)）"

# ---------- 2. 检查 tkinter ----------
# 2. Check tkinter
if ! "$PY" -c "import tkinter" >/dev/null 2>&1; then
    echo "❌ 当前 python3 缺少 tkinter 组件。/ Current python3 lacks tkinter."
    echo "   这通常因为使用的是系统/Xcode 自带的精简版 Python。/ This usually means the trimmed system/Xcode Python."
    echo "   请从 https://www.python.org/downloads/ 安装完整版 Python 3 后重试。"
    echo "   Install the full Python 3 from https://www.python.org/downloads/ and retry."
    exit 1
fi
echo "✓ tkinter 组件正常 / tkinter OK"

# ---------- 3. 检查/安装 numpy 与 Pillow ----------
# 3. Check/install numpy and Pillow
if "$PY" -c "import numpy" >/dev/null 2>&1; then
    echo "✓ numpy 已安装 / numpy already installed"
else
    echo "→ 正在安装 numpy（需要网络，约 1-2 分钟）... / Installing numpy (needs network, ~1-2 min)..."
    "$PY" -m pip install --user --quiet numpy >/dev/null 2>&1 \
        || "$PY" -m pip install --user numpy
    if "$PY" -c "import numpy" >/dev/null 2>&1; then
        echo "✓ numpy 安装成功 / numpy installed"
    else
        echo "❌ numpy 安装失败。请检查网络后重试，或手动执行：/ numpy install failed. Check network and retry, or run manually:"
        echo "   $PY -m pip install --user numpy"
        exit 1
    fi
fi
if "$PY" -c "import PIL" >/dev/null 2>&1; then
    echo "✓ Pillow 已安装 / Pillow already installed"
else
    echo "→ 正在安装 Pillow（需要网络，约 1 分钟）... / Installing Pillow (needs network, ~1 min)..."
    "$PY" -m pip install --user --quiet Pillow >/dev/null 2>&1 \
        || "$PY" -m pip install --user Pillow
    if "$PY" -c "import PIL" >/dev/null 2>&1; then
        echo "✓ Pillow 安装成功 / Pillow installed"
    else
        echo "❌ Pillow 安装失败。请检查网络后重试，或手动执行：/ Pillow install failed. Check network and retry, or run manually:"
        echo "   $PY -m pip install --user Pillow"
        exit 1
    fi
fi

# ---------- 4. 检查达芬奇 ----------
# 4. Check DaVinci Resolve
DEST="$HOME/Library/Application Support/Blackmagic Design/DaVinci Resolve"
if [ ! -d "/Applications/DaVinci Resolve/DaVinci Resolve.app" ]; then
    echo "⚠️  未在 /Applications 检测到达芬奇 Resolve。/ DaVinci Resolve not detected in /Applications."
    echo "   仍会继续安装；启动时需要达芬奇已运行。/ Installing anyway; Resolve must be running at launch."
else
    echo "✓ 检测到达芬奇 Resolve / DaVinci Resolve detected"
fi

# ---------- 5. 备份旧版本（如有） ----------
# 5. Back up old version (if any)
STAMP=$(date +%Y%m%d%H%M%S)
if [ -d "$DEST/DITAnalyzer" ]; then
    mv "$DEST/DITAnalyzer" "$DEST/DITAnalyzer.old.$STAMP"
    echo "→ 旧版引擎已备份为 DITAnalyzer.old.$STAMP / Old engine backed up as DITAnalyzer.old.$STAMP"
fi
if [ -f "$DEST/J-DITAnalyzer/jdit_analyzer_gui.py" ]; then
    cp "$DEST/J-DITAnalyzer/jdit_analyzer_gui.py" "$DEST/J-DITAnalyzer/jdit_analyzer_gui.py.bak.$STAMP"
    echo "→ 旧版引擎已备份（jdit_analyzer_gui.py.bak.$STAMP）/ Old engine backed up (jdit_analyzer_gui.py.bak.$STAMP)"
fi
if [ -f "$DEST/J-DITAnalyzer" ] && [ ! -d "$DEST/J-DITAnalyzer" ]; then
    mv "$DEST/J-DITAnalyzer" "$DEST/J-DITAnalyzer.old.$STAMP" >/dev/null 2>&1
fi
OLD_LAUNCHERS="$DEST/Fusion/Scripts/Utility/dit_analyzer.py"
if [ -f "$OLD_LAUNCHERS" ]; then
    mv "$OLD_LAUNCHERS" "$OLD_LAUNCHERS.bak.$STAMP"
    echo "→ 旧版菜单入口已备份（dit_analyzer.py.bak.$STAMP）/ Old menu entry backed up (dit_analyzer.py.bak.$STAMP)"
fi

# ---------- 6. 安装文件 ----------
# 6. Install files
mkdir -p "$DEST/J-DITAnalyzer" "$DEST/Fusion/Scripts/Utility"
cp engine/jdit_analyzer_gui.py "$DEST/J-DITAnalyzer/"
cp J-DIT_Analyzer.py "$DEST/Fusion/Scripts/Utility/"
chmod +x "$DEST/J-DITAnalyzer/jdit_analyzer_gui.py" "$DEST/Fusion/Scripts/Utility/J-DIT_Analyzer.py"
# 清理旧编译缓存（如有，失败不影响）
# Clear old bytecode cache (if any; failure is harmless)
"$PY" -c "import shutil; shutil.rmtree('$DEST/J-DITAnalyzer/__pycache__', ignore_errors=True)" >/dev/null 2>&1

echo ""
echo "============================================================"
echo "  ✅ 安装完成！/ Installation complete!"
echo "============================================================"
echo ""
echo "  使用方法 / How to use:"
echo "  1. 打开达芬奇 Resolve（建议 18.5 或更新版本）/ Open DaVinci Resolve (18.5 or newer recommended)"
echo "  2. 菜单：Workspace（工作区） → Scripts（脚本） → J-DIT_Analyzer"
echo "  3. 独立分析窗口自动弹出，跟随播放头实时分析 / The analysis window pops up and follows the playhead live"
echo ""
echo "  支持的摄影机参考数据 / Supported camera reference data: ARRI LogC4 / ARRI LogC3 /"
echo "  Sony S-Log3 / RED Log3G10 / DJI D-Log + 显示域 BT.1886"
echo "  （官方参考值均经曲线公式验证，详见窗口内「参考标准」）"
 echo "  (Official reference values verified against curve formulas; see Reference Standards in the window)"
echo ""
echo "  卸载：运行 uninstall.command / Uninstall: run uninstall.command"
echo ""
read -n 1 -s -r -p "按任意键关闭… / Press any key to close…"
echo ""
