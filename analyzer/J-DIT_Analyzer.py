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
PY_CANDIDATES = [
    "/usr/local/bin/python3",
    "/opt/homebrew/bin/python3",
    "/Library/Frameworks/Python.framework/Versions/Current/bin/python3",
    "/Library/Frameworks/Python.framework/Versions/3/bin/python3",
]


def _python_ok(py):
    """该解释器是否带 tkinter + numpy + PIL（引擎全部依赖）"""
    try:
        r = subprocess.run(
            [py, "-c", "import tkinter, numpy, PIL"],
            capture_output=True, timeout=15)
        return r.returncode == 0
    except Exception:
        return False


def find_python():
    """返回第一个依赖齐全的 python3 路径；找不到返回 None"""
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
    """弹系统告警框（达芬奇脚本里 print 用户看不见）"""
    try:
        subprocess.run([
            "osascript", "-e",
            f'display alert "{APP_NAME} 无法启动" message "{msg}"'],
            timeout=10)
    except Exception:
        pass


if not os.path.exists(ENGINE):
    alert(f"找不到引擎文件：\n{ENGINE}\n\n请重新运行安装器 install.command")
else:
    py = find_python()
    if not py:
        alert(
            "没有找到依赖齐全的 Python 3（需要 tkinter + numpy + Pillow）。\n\n"
            "请从 python.org 下载安装官方 Python 3（自带 tkinter），\n"
            "然后在终端执行：\n"
            "python3 -m pip install --user numpy Pillow\n\n"
            "完成后重新点击本菜单项。")
    else:
        # stderr 留痕到日志，方便排查（引擎自身会接管日志文件）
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
        print(f"[启动] {APP_NAME} v{VERSION}（python: {py}）")
