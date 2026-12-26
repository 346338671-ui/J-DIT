#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
J-DIT Analyzer v4.9 启动器（达芬奇菜单入口）
作者：Jamie
Workspace → Scripts → J-DIT_Analyzer
拉起独立 GUI 窗口；引擎文件在 J-DITAnalyzer/ 目录（不在菜单显示）。

重要：达芬奇从 Dock 启动时 PATH 只有系统路径（无 /usr/local/bin），
所以不能只靠 which 找 Python——必须逐个候选验证依赖（tkinter/numpy/PIL）
全通过才使用，否则换下一个；全部失败则弹窗提示（print 用户看不见）。
J-DIT Analyzer v4.9 launcher (DaVinci Resolve menu entry). Author: Jamie. Workspace -> Scripts
-> J-DIT_Analyzer. Launches the standalone GUI window; engine lives in J-DITAnalyzer/ (hidden
from the menu). Important: DaVinci launched from the Dock has only the system PATH (no
/usr/local/bin), so which alone cannot find Python - each candidate must pass dependency checks
(tkinter/numpy/PIL) before use, else try the next; if all fail, alert by dialog (print is
invisible to the user).
"""
import os
import shutil
import subprocess


APP_NAME = "J-DIT Analyzer"
VERSION = "4.9"

HOME = os.path.expanduser("~")
ENGINE_DIR = os.path.join(
    HOME, "Library", "Application Support",
    "Blackmagic Design", "DaVinci Resolve", "J-DITAnalyzer")
ENGINE = os.path.join(ENGINE_DIR, "jdit_analyzer_gui.py")
LOG_PATH = "/tmp/jdit_analyzer_gui.log"

# 候选顺序：完整安装（python.org pkg / Homebrew Intel / Homebrew ARM）优先，
# 系统 stub Python 兜底（依赖验证会淘汰缺 numpy 的）
# Candidate order: full installs first (python.org pkg / Homebrew Intel / Homebrew ARM), system
# stub Python last (dependency check eliminates numpy-less ones).
PY_CANDIDATES = [
    "/usr/local/bin/python3",
    "/opt/homebrew/bin/python3",
    "/Library/Frameworks/Python.framework/Versions/Current/bin/python3",
    "/Library/Frameworks/Python.framework/Versions/3/bin/python3",
]


def _python_ok(py):
    """该解释器是否带 tkinter + numpy + PIL（引擎全部依赖）
    Whether this interpreter has tkinter + numpy + PIL (all engine dependencies)
    """
    try:
        r = subprocess.run(
            [py, "-c", "import tkinter, numpy, PIL"],
            capture_output=True, timeout=15)
        return r.returncode == 0
    except Exception:
        return False


def find_python():
    """返回第一个依赖齐全的 python3 路径；找不到返回 None
    Return the first python3 path with complete dependencies; None if none.
    """
    seen = set()
    candidates = list(PY_CANDIDATES)
    which = shutil.which("python3")
    if which:
        candidates.append(which)
    for c in candidates:
        if not c or c in seen or not os.path.exists(c):
            continue
        seen.add(c)
        if _python_ok(c):
            return c
    return None


def alert(msg):
    """弹系统告警框（达芬奇脚本里 print 用户看不见）
    Show a system alert dialog (print is invisible inside DaVinci scripts).
    """
    try:
        subprocess.run([
            "osascript", "-e",
            f'display alert "{APP_NAME} 无法启动 / cannot start" message "{msg}"'],
            timeout=10)
    except Exception:
        pass


if not os.path.exists(ENGINE):
    alert(f"找不到引擎文件 / Engine file not found:\n{ENGINE}\n\n请重新运行安装器 install.command / Please rerun the installer install.command")
else:
    py = find_python()
    if not py:
        alert(
            "没有找到依赖齐全的 Python 3（需要 tkinter + numpy + Pillow）。\n"
            "No Python 3 with complete dependencies found (tkinter + numpy + Pillow required).\n\n"
            "请从 python.org 下载安装官方 Python 3（自带 tkinter），\n"
            "Install the official Python 3 from python.org (tkinter included),\n"
            "然后在终端执行 / then run in Terminal:\n"
            "python3 -m pip install --user numpy Pillow\n\n"
            "完成后重新点击本菜单项。/ Then click this menu item again.")
    else:
        # stderr 留痕到日志，方便排查（引擎自身会接管日志文件）
        # Keep stderr in a log for troubleshooting (the engine takes over the log file itself).
        try:
            errf = open(LOG_PATH, "a")
        except Exception:
            errf = subprocess.DEVNULL
        subprocess.Popen(
            [py, ENGINE],
            stdout=subprocess.DEVNULL,
            stderr=errf,
            start_new_session=True,
        )
        print(f"[启动/launch] {APP_NAME} v{VERSION}（python: {py}）")
