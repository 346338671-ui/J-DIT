"""J-DIT重命名（macOS，单文件 Tkinter 应用）。

v1 优化要点（功能与命名规则语义与 v0 一致；界面为苹果设计风格，见下方调色板）：
- 纯逻辑（命名规则 / 冲突检测 / 改名执行）与 GUI 分离，可在无界面环境下 import 测试；
- 命名规则语义与 v0 逐字符一致（见 API_CONTRACT.md 第 2 节）；
- 批量改名采用「两阶段 + 回滚」：先全部改成临时名，再改成目标名，任一步失败全部还原，
  因此支持大小写改名、同批互换名，且失败不留半成品；
- 预览 80ms 防抖，行数不变时原地更新，保持滚动位置与选中；
- NSOpenPanel 在主线程弹（AppKit 非线程安全），目录扫描放后台线程；
- 模块导入时不创建 Tk 根窗口，入口统一在 main()。
- 界面语言（中文/English/双语）与颜色（自动/明亮/暗色）在「系统设置」
  里切换，选择存用户配置目录，重启生效；命名规则与文件名生成不变。

English summary: J-DIT Rename (macOS, single-file Tkinter app). Pure
logic (naming rules / conflict detection / rename execution) is separate
from the GUI and importable headless; naming semantics match v0
character-for-character (API_CONTRACT.md section 2); batch rename is
two-phase with rollback; preview is debounced and updated in place.
UI language (Chinese/English/bilingual) and appearance (auto/light/
dark) switch in System Settings, persist to the user config directory
and apply on restart; naming rules and generated names never change.
"""

import json
import os
import queue
import subprocess
import sys
import threading
import traceback
import uuid
from dataclasses import dataclass
from tkinter import ttk, messagebox

import tkinter as tk


# ============================================================
# 双语（i18n）与系统设置：界面语言 + 界面颜色
# Bilingual UI (i18n) and system settings: UI language + appearance
# ------------------------------------------------------------
# 文案字典以中文模板为 key（gettext msgid 式），t() 按当前语言取文案；
# 新增界面字符串必须同时进 I18N_ZH / I18N_EN（tests/test_bilingual.py 校验
# key 一致、t() 引用存在、无字典外中文字符串）。
# 选择保存在用户配置目录 gui-settings.json，重启应用后生效。
# 只改界面文案：数据值、文件名生成、导出/导入格式不随语言变。
# UI text is keyed by its Chinese template (gettext-msgid style); t()
# renders by current language. New UI strings must land in both dicts
# (tests/test_bilingual.py audits key parity and stray literals).
# Choices persist in gui-settings.json under the user config directory
# and take effect on restart. Data values, generated file names and
# export/import formats never change with language.
# ============================================================
I18N_ZH = {
    '改后名字与同批其它文件重复': '改后名字与同批其它文件重复',
    '目标文件已存在': '目标文件已存在',
    '文件名非法': '文件名非法',
    '文件名不能为空': '文件名不能为空',
    '文件名不能是 . 或 ..': '文件名不能是 . 或 ..',
    '文件名不能包含斜杠 /': '文件名不能包含斜杠 /',
    '文件名不能包含冒号 :': '文件名不能包含冒号 :',
    '文件名不能包含空字符': '文件名不能包含空字符',
    '文件名超过 255 字节': '文件名超过 255 字节',
    '文件名包含非法字符': '文件名包含非法字符',
    '{0}: 原路径已被占用，未还原（内容留在 {1}）': '{0}: 原路径已被占用，未还原（内容留在 {1}）',
    '源文件已不存在：{0}': '源文件已不存在：{0}',
    '目标文件已存在：{0}': '目标文件已存在：{0}',
    '临时文件已存在：{0}': '临时文件已存在：{0}',
    '批量重命名失败，且有 {0} 个文件未能还原为原名：\n{1}': '批量重命名失败，且有 {0} 个文件未能还原为原名：\n{1}',
    '批量重命名失败，已恢复全部文件原名。': '批量重命名失败，已恢复全部文件原名。',
    '\n原因：{0}': '\n原因：{0}',
    '之前': '之前',
    'J-DIT重命名': 'J-DIT重命名',
    '导入文件 / 文件夹': '导入文件 / 文件夹',
    '清空': '清空',
    '重命名规则': '重命名规则',
    '启用计数': '启用计数',
    '起始数字：': '起始数字：',
    '在文字中写 {n} 插入序号': '在文字中写 {n} 插入序号',
    '前缀：': '前缀：',
    '后缀：': '后缀：',
    '插入文字：': '插入文字：',
    '在': '在',
    '之后': '之后',
    '替换文字：': '替换文字：',
    '为': '为',
    '位置替换：': '位置替换：',
    '从第': '从第',
    '位到第': '位到第',
    '位，替换为': '位，替换为',
    '实时预览：': '实时预览：',
    '撤销上一步 (⌘Z)': '撤销上一步 (⌘Z)',
    '执行重命名': '执行重命名',
    '原文件名': '原文件名',
    '新文件名': '新文件名',
    '应用计数': '应用计数',
    '已导入 {0} 个文件': '已导入 {0} 个文件',
    '🔴 {0} 处命名冲突': '🔴 {0} 处命名冲突',
    '仅预览前 {0} 条': '仅预览前 {0} 条',
    '⚠️ 起始数字无效，按 1 处理': '⚠️ 起始数字无效，按 1 处理',
    '计数未启用，{n} 不替换': '计数未启用，{n} 不替换',
    '正在读取文件…': '正在读取文件…',
    '选择文件': '选择文件',
    '读取失败': '读取失败',
    '无法读取所选内容：\n{0}': '无法读取所选内容：\n{0}',
    '未导入任何文件': '未导入任何文件',
    '提示': '提示',
    '请先导入文件或文件夹': '请先导入文件或文件夹',
    '文件名未发生变化': '文件名未发生变化',
    '重命名失败': '重命名失败',
    '完成': '完成',
    '已成功重命名 {0} 个文件': '已成功重命名 {0} 个文件',
    '…另有 {0} 个冲突未列出（共 {1} 个）': '…另有 {0} 个冲突未列出（共 {1} 个）',
    '无法重命名': '无法重命名',
    '以下 {0} 个文件存在命名冲突，已取消本次操作（未改动任何文件）：\n\n{1}': '以下 {0} 个文件存在命名冲突，已取消本次操作（未改动任何文件）：\n\n{1}',
    '没有可撤销的操作': '没有可撤销的操作',
    '撤销完成': '撤销完成',
    '没有可恢复的文件，跳过 {0} 个（文件已不在）': '没有可恢复的文件，跳过 {0} 个（文件已不在）',
    '撤销未完成': '撤销未完成',
    '本次撤销未执行：\n{0}': '本次撤销未执行：\n{0}',
    '，跳过 {0} 个（文件已不在）': '，跳过 {0} 个（文件已不在）',
    '已成功恢复 {0} 个文件{1}': '已成功恢复 {0} 个文件{1}',
    '程序出错': '程序出错',
    '{0}: {1}\n\n操作已中止，未对文件做进一步修改。': '{0}: {1}\n\n操作已中止，未对文件做进一步修改。',
    '系统设置': '系统设置',
    '界面语言': '界面语言',
    '中文': '中文',
    '双语': '双语',
    '界面颜色': '界面颜色',
    '自动跟随系统': '自动跟随系统',
    '明亮': '明亮',
    '暗色': '暗色',
    '保存': '保存',
    '取消': '取消',
    '设置已保存，重启应用后生效。': '设置已保存，重启应用后生效。',
    '语言与颜色在重启应用后生效（当前窗口不重建，避免丢失正在进行的工作）。': '语言与颜色在重启应用后生效（当前窗口不重建，避免丢失正在进行的工作）。',
    '当前系统外观：{0}': '当前系统外观：{0}',
    '检测不到系统外观时，自动模式默认使用暗色。': '检测不到系统外观时，自动模式默认使用暗色。',
    '未检测到': '未检测到',
    '保存设置失败：{0}': '保存设置失败：{0}',
}

I18N_EN = {
    '改后名字与同批其它文件重复': 'New name duplicates another file in this batch',
    '目标文件已存在': 'Target file already exists',
    '文件名非法': 'Invalid file name',
    '文件名不能为空': 'File name cannot be empty',
    '文件名不能是 . 或 ..': 'File name cannot be . or ..',
    '文件名不能包含斜杠 /': 'File name cannot contain a slash /',
    '文件名不能包含冒号 :': 'File name cannot contain a colon :',
    '文件名不能包含空字符': 'File name cannot contain a null character',
    '文件名超过 255 字节': 'File name exceeds 255 bytes',
    '文件名包含非法字符': 'File name contains invalid characters',
    '{0}: 原路径已被占用，未还原（内容留在 {1}）': '{0}: original path is occupied, not restored (content left in {1})',
    '源文件已不存在：{0}': 'Source file no longer exists: {0}',
    '目标文件已存在：{0}': 'Target file already exists: {0}',
    '临时文件已存在：{0}': 'Temporary file already exists: {0}',
    '批量重命名失败，且有 {0} 个文件未能还原为原名：\n{1}': 'Batch rename failed, and {0} file(s) could not be restored to their original names:\n{1}',
    '批量重命名失败，已恢复全部文件原名。': 'Batch rename failed; all files have been restored to their original names.',
    '\n原因：{0}': '\nReason: {0}',
    '之前': 'Before',
    'J-DIT重命名': 'J-DIT Rename',
    '导入文件 / 文件夹': 'Import files / folder',
    '清空': 'Clear',
    '重命名规则': 'Rename rules',
    '启用计数': 'Enable counter',
    '起始数字：': 'Start number:',
    '在文字中写 {n} 插入序号': 'Write {n} in the text to insert the number',
    '前缀：': 'Prefix:',
    '后缀：': 'Suffix:',
    '插入文字：': 'Insert text:',
    '在': 'in',
    '之后': 'After',
    '替换文字：': 'Replace:',
    '为': 'with',
    '位置替换：': 'Replace by position:',
    '从第': 'From character',
    '位到第': 'to',
    '位，替换为': ', replace with',
    '实时预览：': 'Live preview:',
    '撤销上一步 (⌘Z)': 'Undo last batch (⌘Z)',
    '执行重命名': 'Rename',
    '原文件名': 'Original name',
    '新文件名': 'New name',
    '应用计数': 'Use counter',
    '已导入 {0} 个文件': 'Imported {0} file(s)',
    '🔴 {0} 处命名冲突': '🔴 {0} naming conflict(s)',
    '仅预览前 {0} 条': 'Previewing first {0} only',
    '⚠️ 起始数字无效，按 1 处理': '⚠️ Invalid start number; using 1',
    '计数未启用，{n} 不替换': 'Counter is off; {n} will not be replaced',
    '正在读取文件…': 'Reading files…',
    '选择文件': 'Choose files',
    '读取失败': 'Read failed',
    '无法读取所选内容：\n{0}': 'Could not read the selection:\n{0}',
    '未导入任何文件': 'No files imported',
    '提示': 'Notice',
    '请先导入文件或文件夹': 'Import files or a folder first',
    '文件名未发生变化': 'No file names changed',
    '重命名失败': 'Rename failed',
    '完成': 'Done',
    '已成功重命名 {0} 个文件': 'Renamed {0} file(s) successfully',
    '…另有 {0} 个冲突未列出（共 {1} 个）': '…and {0} more conflict(s) not listed ({1} total)',
    '无法重命名': 'Cannot rename',
    '以下 {0} 个文件存在命名冲突，已取消本次操作（未改动任何文件）：\n\n{1}': 'The following {0} file(s) have naming conflicts. This operation was cancelled (no files were changed):\n\n{1}',
    '没有可撤销的操作': 'Nothing to undo',
    '撤销完成': 'Undo complete',
    '没有可恢复的文件，跳过 {0} 个（文件已不在）': 'No files could be restored; skipped {0} (no longer present)',
    '撤销未完成': 'Undo incomplete',
    '本次撤销未执行：\n{0}': 'This undo was not performed:\n{0}',
    '，跳过 {0} 个（文件已不在）': ', skipped {0} (no longer present)',
    '已成功恢复 {0} 个文件{1}': 'Restored {0} file(s) successfully{1}',
    '程序出错': 'Program error',
    '{0}: {1}\n\n操作已中止，未对文件做进一步修改。': '{0}: {1}\n\nThe operation was aborted; no further changes were made to files.',
    '系统设置': 'System Settings',
    '界面语言': 'UI language',
    '中文': '中文',
    '双语': 'Bilingual',
    '界面颜色': 'Appearance',
    '自动跟随系统': 'Auto (follow system)',
    '明亮': 'Light',
    '暗色': 'Dark',
    '保存': 'Save',
    '取消': 'Cancel',
    '设置已保存，重启应用后生效。': 'Settings saved. Restart the app for them to take effect.',
    '语言与颜色在重启应用后生效（当前窗口不重建，避免丢失正在进行的工作）。': 'Language and appearance take effect after restarting the app (the current window is not rebuilt, so work in progress is not lost).',
    '当前系统外观：{0}': 'Current system appearance: {0}',
    '检测不到系统外观时，自动模式默认使用暗色。': 'If the system appearance cannot be detected, Auto falls back to dark.',
    '未检测到': 'not detected',
    '保存设置失败：{0}': 'Failed to save settings: {0}',
}


# 界面语言：zh 中文 / en English / both 双语（默认中文，保持原有界面）
# UI language: zh Chinese / en English / both bilingual (Chinese by default)
_LANG = "zh"
# 界面颜色：auto 自动跟随系统 / light 明亮 / dark 暗色（默认自动）
# Appearance: auto follow system / light / dark (auto by default)
_APPEARANCE = "auto"
_RESOLVED_APPEARANCE = "dark"
_SETTINGS = {"language": "zh", "appearance": "auto"}
GUI_LANGUAGES = ("zh", "en", "both")
GUI_APPEARANCES = ("auto", "light", "dark")


def t(key, *args):
    """按当前界面语言取文案；key 为中文模板（{0} 等占位符），双语档中英并列。
    Look up UI text by its Chinese template key; bilingual mode joins both.
    数据值/导出格式不走这里，不随语言变。
    Data values and export formats never go through here."""
    zh = I18N_ZH.get(key, key)
    en = I18N_EN.get(key, key)
    if args:
        zh = zh.format(*args)
        en = en.format(*args)
    if _LANG == "en":
        return en
    if _LANG == "both":
        if zh == en:
            return zh
        sep = "\n" if ("\n" in zh or len(zh) > 24) else " / "
        return zh + sep + en
    return zh


def gui_settings_dir():
    """用户配置目录（可用环境变量 JDIT_GUI_SETTINGS_DIR 覆盖，测试隔离用）。
    User config directory (JDIT_GUI_SETTINGS_DIR overrides, for tests)."""
    override = os.environ.get("JDIT_GUI_SETTINGS_DIR")
    if override:
        return override
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/J-DIT")
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "J-DIT")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "j-dit")


def gui_settings_path():
    """两个 Tkinter GUI 共用的系统设置文件（语言+颜色）。
    Shared system-settings file (language + appearance) for both Tk GUIs."""
    return os.path.join(gui_settings_dir(), "gui-settings.json")


def load_gui_settings():
    """读系统设置；文件缺失/损坏/取值非法一律回默认（中文+自动），不报错。
    Read settings; missing/corrupt/invalid values fall back to defaults."""
    settings = {"language": "zh", "appearance": "auto"}
    try:
        with open(gui_settings_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            if data.get("language") in GUI_LANGUAGES:
                settings["language"] = data["language"]
            if data.get("appearance") in GUI_APPEARANCES:
                settings["appearance"] = data["appearance"]
    except Exception:
        pass
    return settings


def save_gui_settings(language, appearance):
    """把语言/颜色选择写进用户配置目录；非法取值抛 ValueError。
    Persist language/appearance to the user config directory."""
    if language not in GUI_LANGUAGES:
        raise ValueError("language must be one of %r" % (GUI_LANGUAGES,))
    if appearance not in GUI_APPEARANCES:
        raise ValueError("appearance must be one of %r" % (GUI_APPEARANCES,))
    path = gui_settings_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {"language": language, "appearance": appearance}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    _SETTINGS.update(data)
    return path


def detect_system_appearance():
    """启动时检测系统外观，返回 "dark"/"light"；检测不到返回 None。
    Detect the system appearance at startup; None when undetectable."""
    try:
        if sys.platform == "darwin":
            r = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"],
                               capture_output=True, text=True, timeout=2)
            if r.returncode == 0:
                return "dark" if r.stdout.strip() == "Dark" else "light"
            if "does not exist" in (r.stderr or ""):
                return "light"   # mac 上无此键即浅色外观
            return None
        if sys.platform.startswith("win"):
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return "light" if value else "dark"
        r = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
            capture_output=True, text=True, timeout=2)
        out = (r.stdout or "").strip().strip("'").lower()
        if out in ("prefer-dark", "dark"):
            return "dark"
        if out in ("prefer-light", "light"):
            return "light"
        r = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface", "gtk-theme"],
            capture_output=True, text=True, timeout=2)
        if r.returncode == 0 and r.stdout.strip():
            return "dark" if "dark" in r.stdout.lower() else "light"
    except Exception:
        pass
    return None


def resolve_appearance(appearance=None):
    """把颜色模式解析成实际的 "dark"/"light"：自动=跟随系统，
    检测不到系统外观时默认暗色（设置面板里有说明）。
    Resolve to the effective "dark"/"light"; Auto follows the system and
    falls back to dark when the system appearance cannot be detected."""
    mode = appearance or _APPEARANCE
    if mode in ("light", "dark"):
        return mode
    return detect_system_appearance() or "dark"


def open_gui_settings_dialog(root, colors):
    """系统设置弹窗：语言（中文/English/双语）+ 颜色（自动/明亮/暗色）。
    保存只写配置，重启应用后生效（弹窗内有说明）；返回控件 dict 供测试。
    System-settings dialog; saving writes config only and takes effect on
    restart (explained in the dialog). Returns a widget dict for tests."""
    top = tk.Toplevel(root)
    top.title(t('系统设置'))
    top.configure(bg=colors["bg"])
    top.transient(root)
    top.resizable(False, False)
    frame = tk.Frame(top, bg=colors["bg"], padx=18, pady=14)
    frame.pack(fill="both", expand=True)
    lang_var = tk.StringVar(value=_SETTINGS["language"])
    appearance_var = tk.StringVar(value=_SETTINGS["appearance"])

    def _label(text, bold=False, dim=False):
        return tk.Label(frame, text=text, bg=colors["bg"],
                        fg=colors["dim"] if dim else colors["fg"],
                        font=("PingFang SC", 12, "bold") if bold else ("PingFang SC", 11),
                        anchor="w", justify="left", wraplength=440)

    def _radio(text, var, value):
        return tk.Radiobutton(
            frame, text=text, variable=var, value=value, bg=colors["bg"],
            fg=colors["fg"], selectcolor=colors["card"],
            activebackground=colors["bg"], activeforeground=colors["fg"],
            font=("PingFang SC", 12), anchor="w")

    _label(t('界面语言'), bold=True).pack(fill="x")
    _radio(t('中文'), lang_var, "zh").pack(fill="x", padx=(12, 0))
    _radio("English", lang_var, "en").pack(fill="x", padx=(12, 0))
    _radio(t('双语'), lang_var, "both").pack(fill="x", padx=(12, 0))
    _label(t('界面颜色'), bold=True).pack(fill="x", pady=(12, 0))
    _radio(t('自动跟随系统'), appearance_var, "auto").pack(fill="x", padx=(12, 0))
    _radio(t('明亮'), appearance_var, "light").pack(fill="x", padx=(12, 0))
    _radio(t('暗色'), appearance_var, "dark").pack(fill="x", padx=(12, 0))
    detected = detect_system_appearance()
    detected_text = (t('暗色') if detected == "dark"
                     else t('明亮') if detected == "light" else t('未检测到'))
    _label(t('当前系统外观：{0}', detected_text), dim=True).pack(fill="x", pady=(12, 0))
    _label(t('检测不到系统外观时，自动模式默认使用暗色。'), dim=True).pack(fill="x")
    _label(t('语言与颜色在重启应用后生效（当前窗口不重建，避免丢失正在进行的工作）。'),
           dim=True).pack(fill="x", pady=(6, 0))

    btns = tk.Frame(frame, bg=colors["bg"])
    btns.pack(fill="x", pady=(14, 0))

    def _save():
        try:
            save_gui_settings(lang_var.get(), appearance_var.get())
        except Exception as exc:
            messagebox.showerror(t('系统设置'), t('保存设置失败：{0}', exc),
                                 parent=top)
            return
        messagebox.showinfo(t('系统设置'), t('设置已保存，重启应用后生效。'),
                            parent=top)
        top.destroy()

    save_btn = ttk.Button(btns, text=t('保存'), command=_save)
    save_btn.pack(side="right")
    ttk.Button(btns, text=t('取消'), command=top.destroy).pack(
        side="right", padx=(0, 8))
    return {"top": top, "language_var": lang_var,
            "appearance_var": appearance_var, "save_button": save_btn}


# ================= 常量 / Constants =================

MAX_PREVIEW_ROWS = 300          # 预览表最多渲染行数
MAX_UNDO_BATCHES = 50           # 撤销栈上限
PREVIEW_DEBOUNCE_MS = 80        # 输入防抖（v0 是每次按键立即全量重建）
UI_POLL_MS = 50                 # 后台结果回填轮询间隔（过高会在 Aqua 上挤压鼠标事件）
TEMP_PREFIX = ".~bnr_tmp_"
CONFLICT_TAG = "conflict"
CONFLICT_COLOR = "#ff3b30"
MUTED_COLOR = "#6e6e73"

# ================= 苹果设计风格调色板 / Apple-style palettes =================
# 取自 Apple Human Interface Guidelines 的系统色（浅色 / 深色两套）：
# 窗口用分组灰底、内容用白色圆角卡片、主操作用系统蓝填充按钮，
# 次要操作用浅灰填充 / 浅蓝 tinted 按钮，文字分主 / 次两级。
# 启动时按系统设置选一套（自动跟随系统 / 明亮 / 暗色，见 apply_gui_settings），
# 运行中改设置需重启 app 生效。
# Palette chosen at startup from System Settings (auto/light/dark);
# changing it at runtime takes effect on restart.
PALETTE_LIGHT = {
    "window": "#f5f5f7",        # systemGroupedBackground
    "card": "#ffffff",          # secondarySystemGroupedBackground
    "text": "#1d1d1f",          # label
    "secondary_text": "#6e6e73",  # secondaryLabel
    "separator": "#e5e5ea",     # separator
    "accent": "#007aff",        # systemBlue
    "accent_hover": "#0a84ff",
    "accent_pressed": "#0062cc",
    "tinted_fill": "#e8f1fe",
    "tinted_hover": "#dbeafe",
    "tinted_pressed": "#c7e0fd",
    "secondary_fill": "#e9e9ed",  # tertiarySystemFill 近似
    "secondary_hover": "#dedee4",
    "secondary_pressed": "#d1d1d9",
    "heading_bg": "#f5f5f7",
    "segment_selected": "#ffffff",
    "disabled_fill": "#e9e9ed",
    "disabled_text": "#aeaeb2",
    # Liquid Glass 按钮：上亮下暗的玻璃渐变 + 细边框 + 柔和阴影
    "glass_top": "#ffffff",
    "glass_bottom": "#eeeef2",
    "glass_border": "#e4e4ea",
    "glass_shadow": "#e0e0e6",
    "tinted_top": "#f4f9ff",
    "tinted_bottom": "#d8e9fd",
    "primary_top": "#2f96ff",
    "primary_bottom": "#007aff",
    "primary_border": "#007aff",
}
PALETTE_DARK = {
    "window": "#1c1c1e",
    "card": "#2c2c2e",
    "text": "#f5f5f7",
    "secondary_text": "#98989f",
    "separator": "#3a3a3c",
    "accent": "#0a84ff",
    "accent_hover": "#409cff",
    "accent_pressed": "#0066d6",
    "tinted_fill": "#1c2f4a",
    "tinted_hover": "#243a5c",
    "tinted_pressed": "#2c4770",
    "secondary_fill": "#3a3a3c",
    "secondary_hover": "#48484a",
    "secondary_pressed": "#545456",
    "heading_bg": "#232325",
    "segment_selected": "#636366",
    "disabled_fill": "#2c2c2e",
    "disabled_text": "#636366",
    "glass_top": "#4c4c51",
    "glass_bottom": "#2f2f33",
    "glass_border": "#4a4a50",
    "glass_shadow": "#0d0d0f",
    "tinted_top": "#2b4669",
    "tinted_bottom": "#1b2f4b",
    "primary_top": "#409cff",
    "primary_bottom": "#0a6cff",
    "primary_border": "#0a6cff",
}

CONFLICT_DESC = {
    "dup_target": t('改后名字与同批其它文件重复'),
    "exists_on_disk": t('目标文件已存在'),
    "invalid_name": t('文件名非法'),
}
# 导入时（默认中文）快照冲突说明的中文模板，apply_gui_settings 按语言刷新；
# CLI 无 GUI 加载本模块时不调用 apply，输出保持中文不变。
# Snapshot Chinese templates at import; apply_gui_settings re-renders
# them per language. Headless CLI loading never calls apply.
_CONFLICT_DESC_ZH = dict(CONFLICT_DESC)


def apply_gui_settings(settings=None):
    """应用系统设置（语言+颜色）到本进程：刷新模块级文案，记录解析后外观。
    必须在建界面前调用；运行中改设置只写配置、重启后由这里生效。
    Apply settings (language + appearance) before building the UI;
    changing settings at runtime only writes config until restart."""
    global _LANG, _APPEARANCE, _RESOLVED_APPEARANCE
    if settings is None:
        settings = load_gui_settings()
    _SETTINGS.update(settings)
    _LANG = settings.get("language") if settings.get("language") in GUI_LANGUAGES else "zh"
    _APPEARANCE = (settings.get("appearance")
                   if settings.get("appearance") in GUI_APPEARANCES else "auto")
    _RESOLVED_APPEARANCE = resolve_appearance(_APPEARANCE)
    for key, text in _CONFLICT_DESC_ZH.items():
        CONFLICT_DESC[key] = t(text)
    return {"language": _LANG, "appearance": _APPEARANCE,
            "resolved_appearance": _RESOLVED_APPEARANCE}


# ================= 纯逻辑：数据结构 / Pure logic: data structures =================

@dataclass(frozen=True)
class NamingRule:
    """一次预览/执行所用的规则快照（不含 Tk 变量，便于测试与线程传递）。"""

    prefix: str = ""
    suffix: str = ""
    insert_text: str = ""
    insert_target: str = ""
    insert_after: bool = False
    replace_old: str = ""
    replace_new: str = ""
    pos_start: str = "1"
    pos_end: str = "1"
    pos_text: str = ""
    count_prefix: bool = False
    count_suffix: bool = False
    count_insert: bool = False
    count_replace: bool = False
    count_pos: bool = False


@dataclass(frozen=True)
class FileEntry:
    directory: str
    name: str


@dataclass(frozen=True)
class PlannedRename:
    src: str
    dst: str
    src_name: str
    dst_name: str


@dataclass(frozen=True)
class Conflict:
    entry: FileEntry
    new_name: str
    reason: str         # dup_target / exists_on_disk / invalid_name


class RenameError(Exception):
    """批量改名失败（已完成部分会被回滚）。"""

    def __init__(self, message, rollback_errors=None):
        super().__init__(message)
        self.rollback_errors = list(rollback_errors or [])


# ================= 纯逻辑：命名生成（与 v0 逐字符一致）
# ================= Pure logic: name generation (v0-identical) =================

def parse_counter(raw):
    """把「起始数字」输入解析为整数；空或非法一律按 1（v0 会抛 ValueError 使预览静默失效）。"""
    text = (raw or "").strip()
    if not text:
        return 1
    try:
        return int(text)
    except (TypeError, ValueError):
        return 1


def counter_is_valid(raw):
    """「起始数字」输入是否合法（空视为合法，等价于 1）。"""
    text = (raw or "").strip()
    if not text:
        return True
    try:
        int(text)
        return True
    except (TypeError, ValueError):
        return False


def validate_target_name(name):
    """校验单个文件名是否可落盘；合法返回 None，否则返回原因（随界面语言）。
    Validate one file name; None when valid, else the reason (UI language)."""
    if not name:
        return t('文件名不能为空')
    if name in (".", ".."):
        return t('文件名不能是 . 或 ..')
    if "/" in name:
        return t('文件名不能包含斜杠 /')
    if ":" in name:
        return t('文件名不能包含冒号 :')
    if "\x00" in name:
        return t('文件名不能包含空字符')
    try:
        if len(name.encode("utf-8")) > 255:
            return t('文件名超过 255 字节')
    except UnicodeError:
        return t('文件名包含非法字符')
    return None


def generate_new_name(filename, counter, rule):
    """按规则生成新文件名。语义与 v0 的 _generate_new_name 完全一致。
    Generate the new file name; semantics identical to v0, language-free."""
    name, ext = os.path.splitext(filename)
    n = str(counter)

    # 1) 前缀
    prefix = rule.prefix.strip()
    if prefix:
        if rule.count_prefix:
            prefix = prefix.replace("{n}", n)
        name = prefix + name

    # 2) 后缀
    suffix = rule.suffix.strip()
    if suffix:
        if rule.count_suffix:
            suffix = suffix.replace("{n}", n)
        name = name + suffix

    # 3) 插入文字（插入到「目标文字」第一次出现的位置之前/之后）
    insert_text = rule.insert_text.strip()
    if insert_text:
        if rule.count_insert:
            insert_text = insert_text.replace("{n}", n)
        target = rule.insert_target.strip()
        if target:
            index = name.find(target)
            if index != -1:
                if rule.insert_after:
                    cut = index + len(target)
                    name = name[:cut] + insert_text + name[cut:]
                else:
                    name = name[:index] + insert_text + name[index:]

    # 4) 替换文字（全部替换）
    replace_old = rule.replace_old.strip()
    if replace_old:
        replace_new = rule.replace_new.strip()
        if rule.count_replace:
            replace_new = replace_new.replace("{n}", n)
        name = name.replace(replace_old, replace_new)

    # 5) 位置替换（v0：起止解析失败则整条规则跳过）
    pos_text = rule.pos_text.strip()
    if pos_text:
        start_raw = rule.pos_start.strip()
        end_raw = rule.pos_end.strip()
        if start_raw and end_raw:
            try:
                start = int(start_raw) - 1
                end = int(end_raw)
            except ValueError:
                pass
            else:
                if rule.count_pos:
                    pos_text = pos_text.replace("{n}", n)
                if end > start:
                    name = name[:start] + pos_text + name[end:]
                else:
                    name = name[:start] + pos_text + name[start:]

    return name + ext


# ================= 纯逻辑：文件系统大小写敏感性
# ================= Pure logic: filesystem case sensitivity =================

_CASE_CACHE = {}


def _normalizer(case_insensitive):
    if case_insensitive:
        return lambda path: path.casefold()
    return lambda path: path


def _flip_ascii_case(text):
    """只翻转 ASCII 字母的大小写。

    不能用 str.swapcase()：ß→SS 之类会改变长度，伪造出不存在的候选路径。
    """
    return "".join(
        ch.swapcase() if ch.isascii() and ch.isalpha() else ch for ch in text)


def _probe_case_insensitive(directory):
    """只读探测目录所在卷是否大小写不敏感（不创建任何探针文件）。

    优先拿目录内真实文件做翻转探测（与被改名的对象同类）；目录内没有可用文件时，
    再拿目录名探测。无法判断时按 macOS 常态返回 True（宁可多报冲突，不可漏报覆盖）。
    """
    abs_dir = os.path.abspath(directory)

    try:
        with os.scandir(abs_dir) as it:
            for item in it:
                flipped = _flip_ascii_case(item.name)
                if flipped == item.name:
                    continue
                candidate = os.path.join(abs_dir, flipped)
                try:
                    if os.path.exists(candidate):
                        return os.path.samefile(candidate, item.path)
                    return False
                except OSError:
                    continue
    except OSError:
        pass

    parent, base = os.path.split(abs_dir)
    flipped = _flip_ascii_case(base)
    if parent and flipped != base:
        candidate = os.path.join(parent, flipped)
        try:
            if os.path.exists(candidate):
                return os.path.samefile(candidate, abs_dir)
            return False
        except OSError:
            pass

    return sys.platform == "darwin"


def _is_case_insensitive(directory):
    cached = _CASE_CACHE.get(directory)
    if cached is None:
        cached = _probe_case_insensitive(directory)
        _CASE_CACHE[directory] = cached
    return cached


# ================= 纯逻辑：预览与规划 / Pure logic: preview & planning =================

def _analyze_renames(entries, rule, count_start):
    """核心分析：生成全部新名 → 按目录检出冲突 → 产出预览行、可执行计划、冲突列表。"""
    counter = int(count_start)
    generated = []
    for entry in entries:
        generated.append((entry, generate_new_name(entry.name, counter, rule)))
        counter += 1

    reasons = [None] * len(generated)

    groups = {}
    for index, (entry, _new_name) in enumerate(generated):
        groups.setdefault(entry.directory, []).append(index)

    for directory, indexes in groups.items():
        normalize = _normalizer(_is_case_insensitive(directory))

        # 本批中会被「腾空」的旧路径（用于放行改名链/互换）
        moving = set()
        for index in indexes:
            entry, new_name = generated[index]
            if new_name != entry.name:
                moving.add(normalize(os.path.join(directory, entry.name)))

        # 同批目标名重复
        owners = {}
        for index in indexes:
            _entry, new_name = generated[index]
            owners.setdefault(normalize(os.path.join(directory, new_name)), []).append(index)
        for owner_indexes in owners.values():
            if len(owner_indexes) < 2:
                continue
            for index in owner_indexes:
                entry, new_name = generated[index]
                if new_name != entry.name and reasons[index] is None:
                    reasons[index] = "dup_target"

        # 非法名 / 目标已存在（且不是本批要腾空的旧路径）
        for index in indexes:
            entry, new_name = generated[index]
            if reasons[index] is not None or new_name == entry.name:
                continue
            if validate_target_name(new_name):
                reasons[index] = "invalid_name"
                continue
            target_path = os.path.join(directory, new_name)
            if os.path.lexists(target_path) and normalize(target_path) not in moving:
                reasons[index] = "exists_on_disk"

    preview = [
        (entry.name, new_name, reason)
        for (entry, new_name), reason in zip(generated, reasons)
    ]

    planned = []
    conflicts = []
    for (entry, new_name), reason in zip(generated, reasons):
        if new_name == entry.name:
            continue
        if reason is not None:
            conflicts.append(Conflict(entry, new_name, reason))
            continue
        planned.append(PlannedRename(
            src=os.path.join(entry.directory, entry.name),
            dst=os.path.join(entry.directory, new_name),
            src_name=entry.name,
            dst_name=new_name,
        ))
    return preview, planned, conflicts


def generate_preview(entries, rule, count_start):
    """返回 [(原文件名, 新文件名, 冲突原因或 None)]，长度与 entries 相同。"""
    preview, _planned, _conflicts = _analyze_renames(entries, rule, count_start)
    return preview


def plan_renames(entries, rule, count_start):
    """返回 (planned, conflicts)。文件名未变化的条目不会出现在 planned 中。"""
    _preview, planned, conflicts = _analyze_renames(entries, rule, count_start)
    return planned, conflicts


# ================= 纯逻辑：两阶段改名 + 回滚
# ================= Pure logic: two-phase rename + rollback =================

def _temp_path(directory, index):
    return os.path.join(directory, "%s%d_%s_%d" % (
        TEMP_PREFIX, os.getpid(), uuid.uuid4().hex[:10], index))


def _rollback(moved, finalized_ids):
    """把已经动过的文件还原成原名。本身同样两步走，避免还原时互相覆盖。

    直接 os.rename(dst, src) 在「互换/链式」场景下会踩到彼此：例如 a→b 已落盘、
    b→a 待还原时，先把 b 还原到 a 会覆盖 b 里刚放进去的 a 的内容。所以先把所有
    「内容当前所在位置」统一搬到新的临时名，再逐个搬回原路径。
    """
    if not moved:
        return []

    errors = []
    holders = []            # [(item, 内容暂存路径)]
    for index, item, tmp in moved:
        current = item.dst if index in finalized_ids else tmp
        try:
            hold = _temp_path(os.path.dirname(item.src), 90000 + index)
            os.rename(current, hold)
        except OSError as exc:
            errors.append("%s: %s" % (item.src_name, exc))
            continue
        holders.append((item, hold))

    for item, hold in reversed(holders):
        if os.path.lexists(item.src):
            # 原路径被占用（上一轮还原失败或外部新建），绝不覆盖，如实报错
            errors.append(t('{0}: 原路径已被占用，未还原（内容留在 {1}）', item.src_name, os.path.basename(hold)))
            continue
        try:
            os.rename(hold, item.src)
        except OSError as exc:
            errors.append("%s: %s" % (item.src_name, exc))
    return errors


def execute_renames(planned):
    """两阶段执行批量改名，返回实际完成的 [(旧绝对路径, 新绝对路径)]。

    任一步失败：把已改的全部还原为原名，并抛 RenameError。
    """
    planned = list(planned)
    if not planned:
        return []

    # 前置校验（预览之后文件可能已变化）
    groups = {}
    for item in planned:
        if not os.path.exists(item.src):
            raise RenameError(t('源文件已不存在：{0}', item.src_name))
        groups.setdefault(os.path.dirname(item.src), []).append(item)

    for directory, items in groups.items():
        normalize = _normalizer(_is_case_insensitive(directory))
        moving = set(normalize(item.src) for item in items)
        for item in items:
            if os.path.lexists(item.dst) and normalize(item.dst) not in moving:
                raise RenameError(t('目标文件已存在：{0}', item.dst_name))

    moved = []
    finalized_ids = set()
    try:
        for index, item in enumerate(planned):
            tmp = _temp_path(os.path.dirname(item.src), index)
            if os.path.lexists(tmp):
                raise RenameError(t('临时文件已存在：{0}', tmp))
            os.rename(item.src, tmp)
            moved.append((index, item, tmp))
        for index, item, tmp in moved:
            os.rename(tmp, item.dst)
            finalized_ids.add(index)
    except (OSError, ValueError, RenameError) as exc:
        errors = _rollback(moved, finalized_ids)
        if errors:
            message = t('批量重命名失败，且有 {0} 个文件未能还原为原名：\n{1}', len(errors), "\n".join(errors[:3]))
        else:
            message = t('批量重命名失败，已恢复全部文件原名。')
        message += t('\n原因：{0}', exc)
        raise RenameError(message, errors) from exc

    return [(item.src, item.dst) for _index, item, _tmp in moved]


# ================= GUI（界面语言/颜色见上方系统设置）
# ================= GUI (language/appearance: System Settings above) =================

_NS_OPEN_PANEL = None
_NS_OPEN_PANEL_LOADED = False


def _load_ns_open_panel():
    """延迟导入 AppKit 的 NSOpenPanel（省启动时间；PyInstaller 已在 hiddenimports 中声明）。"""
    global _NS_OPEN_PANEL, _NS_OPEN_PANEL_LOADED
    if not _NS_OPEN_PANEL_LOADED:
        _NS_OPEN_PANEL_LOADED = True
        try:
            from AppKit import NSOpenPanel  # noqa: F401
        except ImportError:
            _NS_OPEN_PANEL = None
        else:
            _NS_OPEN_PANEL = NSOpenPanel
    return _NS_OPEN_PANEL


def _detect_dark_mode():
    """系统当前是否深色外观；检测不到默认暗色（与系统设置说明一致）。
    Whether the system appearance is dark; undetectable falls back to
    dark, matching the System Settings note."""
    return resolve_appearance("auto") == "dark"


_FONT_CACHE = []


def _ui_font(size, weight="normal"):
    """基于系统默认字体（mac 上即 SF）复制出指定字号/字重，避免硬编码字体名丢粗体。"""
    try:
        from tkinter import font as tkfont
        copied = tkfont.nametofont("TkDefaultFont").copy()
        copied.configure(size=size, weight=weight)
        _FONT_CACHE.append(copied)  # 保持引用，防止被回收后控件字体失效
        return copied
    except Exception:
        return ("TkDefaultFont", size, weight)


def _rounded_rect(canvas, x1, y1, x2, y2, radius, **kwargs):
    """在 Canvas 上画圆角矩形：填充用四角圆+矩形拼，描边用四段弧+四条线。

    不用 smooth 多边形逼近——它在 Retina 上边缘会呈波浪状并露出灰边。
    """
    radius = max(0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    fill = kwargs.get("fill", "")
    outline = kwargs.get("outline", "")
    width = kwargs.get("width", 1)
    tags = kwargs.get("tags")
    extra = {"tags": tags} if tags else {}
    items = []
    if fill:
        items.append(canvas.create_rectangle(
            x1 + radius, y1, x2 - radius, y2, fill=fill, outline="", **extra))
        items.append(canvas.create_rectangle(
            x1, y1 + radius, x2, y2 - radius, fill=fill, outline="", **extra))
        for cx, cy in ((x1, y1), (x2 - 2 * radius, y1),
                       (x1, y2 - 2 * radius), (x2 - 2 * radius, y2 - 2 * radius)):
            items.append(canvas.create_oval(
                cx, cy, cx + 2 * radius, cy + 2 * radius,
                fill=fill, outline="", **extra))
    if outline:
        corners = [
            (x1, y1, 90), (x2 - 2 * radius, y1, 0),
            (x2 - 2 * radius, y2 - 2 * radius, 270), (x1, y2 - 2 * radius, 180),
        ]
        for cx, cy, start in corners:
            items.append(canvas.create_arc(
                cx, cy, cx + 2 * radius, cy + 2 * radius, start=start,
                extent=90, style="arc", outline=outline, width=width, **extra))
        for line in ((x1 + radius, y1, x2 - radius, y1),
                     (x1 + radius, y2, x2 - radius, y2),
                     (x1, y1 + radius, x1, y2 - radius),
                     (x2, y1 + radius, x2, y2 - radius)):
            items.append(canvas.create_line(
                *line, fill=outline, width=width, **extra))
    return items


def _shift_color(color, amount):
    """amount>0 向白色提亮，<0 向黑色压暗（模拟玻璃 hover/按下）。"""
    rgb = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    target = 255 if amount > 0 else 0
    ratio = abs(amount)
    return "#%02x%02x%02x" % tuple(
        round(c + (target - c) * ratio) for c in rgb)


def _lerp_color(color_a, color_b, ratio):
    a = [int(color_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(color_b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(
        round(x + (y - x) * ratio) for x, y in zip(a, b))


def _glass_capsule(canvas, x1, y1, x2, y2, top, bottom, border,
                   shadow=None, pressed=False):
    """画 Liquid Glass 胶囊：上亮下暗渐变 + 一圈干净的细边框。

    不画阴影和高光弧——它们在 Retina 上会在圆角边缘露出波浪灰边。
    shadow/pressed 参数保留兼容，pressed 只影响调用方的渐变深浅。
    """
    import math
    height = y2 - y1
    radius = height / 2
    # 先铺一层底色圆角形状，渐变行内收 1px，避免行端在曲线处露锯齿
    _rounded_rect(canvas, x1, y1, x2, y2, radius, fill=bottom, outline="")
    center_y = (y1 + y2) / 2
    for y in range(int(y1) + 1, int(y2)):
        ratio = (y - y1) / max(1, height)
        dy = y + 0.5 - center_y
        inset = radius - math.sqrt(max(0.0, radius * radius - dy * dy)) + 1
        canvas.create_line(x1 + inset, y + 0.5, x2 - inset, y + 0.5,
                           fill=_lerp_color(top, bottom, ratio), width=1)
    _rounded_rect(canvas, x1, y1, x2, y2, radius, fill="",
                  outline=border, width=1)


class AppleButton(tk.Canvas):
    """Liquid Glass 胶囊按钮：primary=蓝色玻璃，tinted=浅蓝玻璃，secondary/plain=白色玻璃。

    ttk 原生按钮在 Aqua 主题下改不了填充色，做不出主/次层级，所以用 Canvas 自绘；
    键盘可达性保留：可 Tab 聚焦（蓝色焦点圈）、空格/回车触发。
    """

    _KINDS = {
        # kind: (玻璃渐变顶, 玻璃渐变底, 边框, 文字色)
        "primary": ("primary_top", "primary_bottom", "primary_border", "#ffffff"),
        "tinted": ("tinted_top", "tinted_bottom", "tinted_bottom", "accent"),
        "secondary": ("glass_top", "glass_bottom", "glass_border", "text"),
        "plain": ("glass_top", "glass_bottom", "glass_border", "secondary_text"),
    }

    def __init__(self, parent, text, command=None, kind="secondary",
                 palette=PALETTE_LIGHT, bg=None, height=32, min_width=0):
        self._text = text
        self._command = command
        self._kind = kind
        self._palette = palette
        self._state = "normal"
        self._hover = False
        self._pressed = False
        self._focused = False
        self._font = _ui_font(13, "bold" if kind == "primary" else "normal")
        try:
            text_width = self._font.measure(text)
        except Exception:
            text_width = len(text) * 13
        width = max(min_width, text_width + 44)
        super().__init__(parent, width=width, height=height, bd=0,
                         highlightthickness=0, takefocus=1,
                         bg=bg or palette["window"])
        self._height = height
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<FocusIn>", self._on_focus)
        self.bind("<FocusOut>", self._on_focus)
        self.bind("<Key-space>", lambda _e: self.invoke())
        self.bind("<Return>", lambda _e: self.invoke())
        self.bind("<Configure>", lambda _e: self._draw())
        self._draw()

    # 与 ttk.Button 尽量兼容的接口（cget/configure/invoke/instate）
    def cget(self, key):
        if key == "text":
            return self._text
        if key == "state":
            return self._state
        return super().cget(key)

    def configure(self, cnf=None, **kwargs):
        if cnf:
            kwargs.update(cnf)
        if "text" in kwargs:
            self._text = kwargs.pop("text")
        if "command" in kwargs:
            self._command = kwargs.pop("command")
        if "state" in kwargs:
            self._state = kwargs.pop("state")
            if self._state == "disabled":
                self._hover = self._pressed = False
        result = super().configure(**kwargs) if kwargs else None
        self._draw()
        return result

    config = configure

    def instate(self, states):
        return ("disabled" in states) == (self._state == "disabled")

    def invoke(self):
        if self._state != "disabled" and self._command is not None:
            return self._command()
        return None

    def _on_enter(self, _event):
        self._hover = True
        self._draw()

    def _on_leave(self, _event):
        self._hover = False
        self._pressed = False
        self._draw()

    def _on_press(self, _event):
        if self._state == "disabled":
            return
        self.focus_set()
        self._pressed = True
        self._draw()

    def _on_release(self, event):
        was_pressed = self._pressed
        self._pressed = False
        self._draw()
        if (was_pressed and self._state != "disabled"
                and 0 <= event.x <= self.winfo_width()
                and 0 <= event.y <= self.winfo_height()):
            self.invoke()

    def _on_focus(self, event):
        self._focused = event.type == tk.EventType.FocusIn
        self._draw()

    def _draw(self):
        try:
            width, height = self.winfo_width(), self.winfo_height()
        except tk.TclError:
            return
        if width <= 1 or height <= 1:
            width = int(super().cget("width"))
            height = int(super().cget("height"))
        palette = self._palette
        top_key, bottom_key, border_key, text_key = self._KINDS[self._kind]
        if self._state == "disabled":
            top = bottom = palette["disabled_fill"]
            border, text_color = palette["separator"], palette["disabled_text"]
            shadow = None
        else:
            top, bottom = palette[top_key], palette[bottom_key]
            if self._pressed:
                top, bottom = _shift_color(top, -0.07), _shift_color(bottom, -0.07)
            elif self._hover:
                top, bottom = _shift_color(top, 0.05), _shift_color(bottom, 0.05)
            border = palette[border_key]
            text_color = palette[text_key] if text_key in palette else text_key
            shadow = palette["glass_shadow"]
        self.delete("all")
        inset = 2.5 if self._focused and self._state != "disabled" else 1.5
        if self._focused and self._state != "disabled":
            _rounded_rect(self, 1, 1, width - 1, height - 1, height / 2,
                          outline=palette["accent"], width=2, fill="")
        _glass_capsule(self, inset, inset, width - inset, height - inset - 1,
                       top, bottom, border, shadow=shadow,
                       pressed=self._pressed)
        self.create_text(width / 2, height / 2 + (0.5 if self._pressed else 0),
                         text=self._text, fill=text_color, font=self._font)



class AppleCheckbutton(tk.Canvas):
    """自绘圆角勾选框：底色与卡片一致，无系统勾选框的灰色底块。

    选中=蓝色圆角方框+白勾，未选=白底细边框，禁用=文字与方框变浅。
    接口与 ttk.Checkbutton 兼容：cget/configure/invoke/instate。
    """

    def __init__(self, parent, text, variable, command=None,
                 palette=PALETTE_LIGHT, bg=None):
        self._text = text
        self._variable = variable
        self._command = command
        self._palette = palette
        self._state = "normal"
        self._font = _ui_font(13)
        try:
            text_width = self._font.measure(text)
        except Exception:
            text_width = len(text) * 13
        super().__init__(parent, width=text_width + 30, height=24, bd=0,
                         highlightthickness=0, takefocus=1,
                         bg=bg or palette["card"])
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<Key-space>", lambda _e: self.invoke())
        self.bind("<Configure>", lambda _e: self._draw())
        variable.trace_add("write", lambda *_a: self._draw())
        self._draw()

    def cget(self, key):
        if key == "text":
            return self._text
        if key == "state":
            return self._state
        return super().cget(key)

    def configure(self, cnf=None, **kwargs):
        if cnf:
            kwargs.update(cnf)
        if "text" in kwargs:
            self._text = kwargs.pop("text")
        if "command" in kwargs:
            self._command = kwargs.pop("command")
        if "state" in kwargs:
            self._state = kwargs.pop("state")
        result = super().configure(**kwargs) if kwargs else None
        self._draw()
        return result

    config = configure

    def instate(self, states):
        return ("disabled" in states) == (self._state == "disabled")

    def invoke(self):
        if self._state == "disabled":
            return None
        self._variable.set(not self._variable.get())
        if self._command is not None:
            return self._command()
        return None

    def _on_press(self, _event):
        if self._state != "disabled":
            self.focus_set()
            self.invoke()

    def _draw(self):
        palette = self._palette
        disabled = self._state == "disabled"
        checked = bool(self._variable.get())
        if checked and not disabled:
            box_fill, box_border = palette["accent"], palette["accent"]
        elif checked:
            box_fill = box_border = palette["disabled_text"]
        else:
            box_fill = palette["card"]
            box_border = palette["disabled_text"] if disabled else "#c7c7cc"
            if palette is PALETTE_DARK and not disabled:
                box_border = "#636366"
        text_color = palette["disabled_text"] if disabled else palette["text"]
        if not hasattr(self, "_box_items"):
            # 首次绘制建 item，之后只改色（点击时不重建图形，保持响应快）
            self._box_items = _rounded_rect(
                self, 2, 3, 20, 21, 5, fill=box_fill, outline="")
            self._border_items = _rounded_rect(
                self, 2, 3, 20, 21, 5, fill="", outline=box_border, width=1)
            self._check_item = self.create_line(
                6, 12, 10, 16, 16, 8, fill="#ffffff", width=2,
                capstyle="round", joinstyle="round")
            self._text_item = self.create_text(
                26, 12, text=self._text, anchor="w",
                fill=text_color, font=self._font)
        else:
            for item in self._box_items:
                self.itemconfigure(item, fill=box_fill)
            for item in self._border_items[:4]:
                self.itemconfigure(item, outline=box_border)
            for item in self._border_items[4:]:
                self.itemconfigure(item, fill=box_border)
            self.itemconfigure(self._text_item, text=self._text, fill=text_color)
        self.itemconfigure(self._check_item,
                           state="normal" if checked else "hidden")


class SegmentedControl(tk.Canvas):
    """苹果风格分段控件（替代 OptionMenu）：浅灰轨道 + 选中段白色胶囊。"""

    def __init__(self, parent, variable, options, palette=PALETTE_LIGHT, bg=None):
        self._variable = variable
        self._seg_options = list(options)
        self._palette = palette
        self._font = _ui_font(12)
        segment_width = 52
        self._segment_width = segment_width
        super().__init__(parent, width=segment_width * len(options), height=28,
                         bd=0, highlightthickness=0, takefocus=1,
                         bg=bg or palette["card"])
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<Left>", lambda _e: self._step(-1))
        self.bind("<Right>", lambda _e: self._step(1))
        self.bind("<Configure>", lambda _e: self._draw())
        variable.trace_add("write", lambda *_a: self._draw())
        self._draw()

    def cget(self, key):
        if key == "text":
            return self._variable.get()
        return super().cget(key)

    def _step(self, delta):
        try:
            index = self._seg_options.index(self._variable.get())
        except ValueError:
            index = 0
        index = max(0, min(len(self._seg_options) - 1, index + delta))
        self._variable.set(self._seg_options[index])

    def _on_press(self, event):
        self.focus_set()
        index = int(event.x // self._segment_width)
        if 0 <= index < len(self._seg_options):
            self._variable.set(self._seg_options[index])

    def _draw(self):
        try:
            width, height = self.winfo_width(), self.winfo_height()
        except tk.TclError:
            return
        if width <= 1:
            width, height = int(super().cget("width")), int(super().cget("height"))
        palette = self._palette
        self.delete("all")
        _rounded_rect(self, 1, 1, width - 1, height - 1, (height - 2) / 2,
                      fill=palette["secondary_fill"], outline="")
        segment = width / len(self._seg_options)
        for index, option in enumerate(self._seg_options):
            x1, x2 = index * segment, (index + 1) * segment
            if option == self._variable.get():
                _glass_capsule(self, x1 + 2, 3, x2 - 2, height - 4,
                               _shift_color(palette["segment_selected"], 0.25),
                               palette["segment_selected"],
                               palette["glass_border"],
                               shadow=palette["glass_shadow"])
                color = palette["text"]
            else:
                color = palette["secondary_text"]
            self.create_text((x1 + x2) / 2, height / 2, text=option,
                             fill=color, font=self._font)


class RoundedCard(tk.Canvas):
    """白色圆角分组卡片：Canvas 画底，内嵌 Frame 放控件（.body）。"""

    def __init__(self, parent, palette=PALETTE_LIGHT, padding=16, radius=14, height=10):
        self._palette = palette
        self._padding = padding
        self._radius = radius
        super().__init__(parent, bd=0, highlightthickness=0,
                         bg=palette["window"], height=height)
        self.body = tk.Frame(self, bg=palette["card"])
        self._window = self.create_window(padding, padding, anchor="nw",
                                          window=self.body)
        self.bind("<Configure>", self._on_configure)

    def _on_configure(self, event):
        palette, pad = self._palette, self._padding
        self.delete("card_bg")
        _rounded_rect(self, 1, 1, event.width - 1, event.height - 2,
                      self._radius, fill=palette["card"],
                      outline=palette["separator"], width=1, tags="card_bg")
        self.tag_lower("card_bg")
        self.itemconfigure(self._window, width=max(1, event.width - 2 * pad),
                           height=max(1, event.height - 2 * pad))

    def fit_height(self):
        """按内容高度定高（不参与纵向拉伸的卡片用）。"""
        self.update_idletasks()
        self.configure(height=self.body.winfo_reqheight() + 2 * self._padding)


class App:
    """主窗口。界面为苹果设计风格（分组卡片 + 胶囊按钮）；文案随系统设置语言。
    Main window, Apple-style UI; text follows the System Settings language."""

    def __init__(self, root, settings=None):
        # 系统设置（语言/颜色）在建界面前应用；运行中改设置重启后生效
        apply_gui_settings(settings)
        self.root = root
        self.files = []             # list[FileEntry]
        self.last_preview = []      # list[(old, new, reason)]
        self._undo_stack = []       # list[list[(old_abs, new_abs)]]
        self._preview_job = None
        self._busy = False
        self._closed = False
        self._error_guard = False
        self._load_seq = 0          # 后台读目录序号：用于丢弃过期结果，避免旧结果覆盖新导入
        self._preview_seq = 0       # 预览计算序号：连续点击时只渲染最后一次
        self._ui_queue = queue.Queue()   # 后台线程 -> 主线程的唯一通道（Tk 只能主线程碰）
        self._ui_poll_job = None
        self.count_checkboxes = []
        self._preview_running = False   # 后台预览是否在跑（防线程堆积）
        self._preview_pending = None    # 跑的过程中又来的刷新请求（只保留最新）
        self._rendered_visible = []     # 表格里当前显示的行（只更新变化的行）
        self._render_job = None         # 分批渲染的 after 任务
        self._render_token = 0          # 分批渲染代次，旧批次自动作废

        self._create_vars()
        self._build_ui()
        self._bind_shortcuts()
        self._bind_traces()

        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.report_callback_exception = self._report_callback_exception
        self._start_ui_poller()
        self._on_count_toggle()

    # ---------- 变量 ----------

    def _create_vars(self):
        self.prefix_var = tk.StringVar()
        self.suffix_var = tk.StringVar()
        self.insert_txt_var = tk.StringVar()
        self.insert_target_var = tk.StringVar()
        self.insert_pos_option_var = tk.StringVar(value=t('之前'))
        self.rep_old_var = tk.StringVar()
        self.rep_new_var = tk.StringVar()
        self.pos_start_var = tk.StringVar(value="1")
        self.pos_end_var = tk.StringVar(value="1")
        self.pos_txt_var = tk.StringVar()
        self.count_start_var = tk.StringVar(value="1")

        self.enable_count_var = tk.BooleanVar()
        self.count_prefix_var = tk.BooleanVar()
        self.count_suffix_var = tk.BooleanVar()
        self.count_insert_var = tk.BooleanVar()
        self.count_rep_var = tk.BooleanVar()
        self.count_pos_var = tk.BooleanVar()

        self.status_var = tk.StringVar(value="")

        self._traced_vars = [
            self.prefix_var, self.suffix_var, self.insert_txt_var,
            self.insert_target_var, self.insert_pos_option_var,
            self.rep_old_var, self.rep_new_var,
            self.pos_start_var, self.pos_end_var, self.pos_txt_var,
            self.count_start_var, self.enable_count_var,
            self.count_prefix_var, self.count_suffix_var,
            self.count_insert_var, self.count_rep_var, self.count_pos_var,
        ]

    def _rule(self):
        # 「启用计数」是总开关：关闭时 {n} 一律不替换（等价于所有「应用计数」都没勾）。
        # v0 的总开关只灰化勾选框、不参与生成，导致取消后预览里的编号纹丝不动。
        counting = bool(self.enable_count_var.get())
        return NamingRule(
            prefix=self.prefix_var.get(),
            suffix=self.suffix_var.get(),
            insert_text=self.insert_txt_var.get(),
            insert_target=self.insert_target_var.get(),
            insert_after=self.insert_pos_option_var.get() != t('之前'),
            replace_old=self.rep_old_var.get(),
            replace_new=self.rep_new_var.get(),
            pos_start=self.pos_start_var.get(),
            pos_end=self.pos_end_var.get(),
            pos_text=self.pos_txt_var.get(),
            count_prefix=counting and bool(self.count_prefix_var.get()),
            count_suffix=counting and bool(self.count_suffix_var.get()),
            count_insert=counting and bool(self.count_insert_var.get()),
            count_replace=counting and bool(self.count_rep_var.get()),
            count_pos=counting and bool(self.count_pos_var.get()),
        )

    # ---------- 布局（与 v0 一一对应） ----------

    def _setup_styles(self, palette):
        """ttk 控件（输入框/勾选框/表格）跟随调色板；不切换主题，mac 上保留原生 Aqua。"""
        style = ttk.Style(self.root)
        style.configure("TCheckbutton", background=palette["card"],
                        foreground=palette["text"], font=_ui_font(13))
        style.map("TCheckbutton",
                  background=[("disabled", palette["card"]),
                              ("active", palette["card"])],
                  foreground=[("disabled", palette["disabled_text"])])
        style.configure("TEntry", padding=(6, 4), font=_ui_font(13),
                        fieldbackground=palette["card"],
                        foreground=palette["text"],
                        insertcolor=palette["text"])
        style.configure("Treeview", background=palette["card"],
                        fieldbackground=palette["card"],
                        foreground=palette["text"], font=_ui_font(13),
                        rowheight=28, borderwidth=0, relief="flat")
        style.configure("Treeview.Heading", background=palette["heading_bg"],
                        foreground=palette["secondary_text"],
                        font=_ui_font(12, "bold"), relief="flat", padding=(8, 6))
        style.map("Treeview",
                  background=[("selected", palette["accent"])],
                  foreground=[("selected", "#ffffff")])

    def _label(self, parent, text, size=13, weight="normal", color="text",
               bg="card", **kwargs):
        return tk.Label(parent, text=text, font=_ui_font(size, weight),
                        fg=self.palette[color], bg=self.palette[bg], **kwargs)

    def open_settings(self):
        """系统设置弹窗：语言/颜色选择，保存后重启生效。
        System-settings dialog; saving applies on restart."""
        palette = self.palette
        return open_gui_settings_dialog(
            self.root, {"bg": palette["window"], "fg": palette["text"],
                        "dim": palette["secondary_text"],
                        "card": palette["card"]})

    def _build_ui(self):
        root = self.root
        self.palette = (PALETTE_DARK if _RESOLVED_APPEARANCE == "dark"
                        else PALETTE_LIGHT)
        palette = self.palette
        root.title(t('J-DIT重命名'))
        root.geometry("760x680")
        root.minsize(700, 600)
        root.configure(bg=palette["window"])
        self._setup_styles(palette)

        outer = tk.Frame(root, bg=palette["window"])
        outer.pack(fill="both", expand=True, padx=20, pady=16)

        # --- 顶部：标题 + 状态（左），清空 / 导入（右） ---
        header = tk.Frame(outer, bg=palette["window"])
        header.pack(fill="x")
        title_box = tk.Frame(header, bg=palette["window"])
        title_box.pack(side="left")
        self._label(title_box, t('J-DIT重命名'), size=20, weight="bold",
                    bg="window").pack(anchor="w")
        tk.Label(title_box, textvariable=self.status_var, font=_ui_font(12),
                 fg=palette["secondary_text"], bg=palette["window"]).pack(
                     anchor="w", pady=(2, 0))
        AppleButton(header, t('导入文件 / 文件夹'), command=self.import_target,
                    kind="tinted", palette=palette, bg=palette["window"],
                    height=36).pack(side="right", padx=(8, 0))
        AppleButton(header, t('清空'), command=self.clear_files,
                    kind="plain", palette=palette, bg=palette["window"],
                    height=36).pack(side="right")
        AppleButton(header, t('系统设置'), command=self.open_settings,
                    kind="plain", palette=palette, bg=palette["window"],
                    height=36).pack(side="right", padx=(0, 8))

        # --- 规则卡片 ---
        rule_card = RoundedCard(outer, palette=palette, padding=16)
        rule_card.pack(fill="x", pady=(14, 0))
        body = rule_card.body
        body.columnconfigure(1, weight=1)

        self._label(body, t('重命名规则'), size=15, weight="bold").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))

        count_row = tk.Frame(body, bg=palette["card"])
        count_row.grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 4))
        AppleCheckbutton(count_row, t('启用计数'), self.enable_count_var,
                         command=self._on_count_toggle, palette=palette,
                         bg=palette["card"]).pack(side="left")
        self._label(count_row, t('起始数字：'), color="secondary_text").pack(
            side="left", padx=(14, 2))
        ttk.Entry(count_row, textvariable=self.count_start_var,
                  width=5).pack(side="left")
        self._label(count_row, t('在文字中写 {n} 插入序号'), size=12,
                    color="secondary_text").pack(side="left", padx=(14, 0))

        def rule_row(row, label_text):
            self._label(body, label_text, color="secondary_text").grid(
                row=row, column=0, sticky="w", pady=5, padx=(0, 10))
            frame = tk.Frame(body, bg=palette["card"])
            frame.grid(row=row, column=1, sticky="ew", pady=5)
            return frame

        frame = rule_row(2, t('前缀：'))
        ttk.Entry(frame, textvariable=self.prefix_var).pack(fill="x", expand=True)
        self._count_cb(body, self.count_prefix_var, 2)

        frame = rule_row(3, t('后缀：'))
        ttk.Entry(frame, textvariable=self.suffix_var).pack(fill="x", expand=True)
        self._count_cb(body, self.count_suffix_var, 3)

        frame = rule_row(4, t('插入文字：'))
        ttk.Entry(frame, textvariable=self.insert_txt_var, width=12).pack(
            side="left", fill="x", expand=True)
        self._label(frame, t('在')).pack(side="left", padx=(8, 4))
        ttk.Entry(frame, textvariable=self.insert_target_var, width=12).pack(
            side="left", fill="x", expand=True)
        SegmentedControl(frame, self.insert_pos_option_var, (t('之前'), t('之后')),
                         palette=palette, bg=palette["card"]).pack(
                             side="left", padx=(8, 0))
        self._count_cb(body, self.count_insert_var, 4)

        frame = rule_row(5, t('替换文字：'))
        ttk.Entry(frame, textvariable=self.rep_old_var, width=12).pack(
            side="left", fill="x", expand=True)
        self._label(frame, t('为')).pack(side="left", padx=8)
        ttk.Entry(frame, textvariable=self.rep_new_var, width=12).pack(
            side="left", fill="x", expand=True)
        self._count_cb(body, self.count_rep_var, 5)

        frame = rule_row(6, t('位置替换：'))
        self._label(frame, t('从第')).pack(side="left")
        ttk.Entry(frame, textvariable=self.pos_start_var, width=4).pack(
            side="left", padx=4)
        self._label(frame, t('位到第')).pack(side="left")
        ttk.Entry(frame, textvariable=self.pos_end_var, width=4).pack(
            side="left", padx=4)
        self._label(frame, t('位，替换为')).pack(side="left", padx=(4, 4))
        ttk.Entry(frame, textvariable=self.pos_txt_var, width=10).pack(
            side="left", fill="x", expand=True)
        self._count_cb(body, self.count_pos_var, 6)

        rule_card.fit_height()

        # --- 预览卡片 ---
        self._label(outer, t('实时预览：'), size=15, weight="bold",
                    bg="window").pack(anchor="w", pady=(16, 8))
        # --- 底部：撤销（左，次要），执行重命名（右，主按钮） ---
        btn_frame = tk.Frame(outer, bg=palette["window"])
        btn_frame.pack(side="bottom", fill="x", pady=(14, 0))
        AppleButton(btn_frame, t('撤销上一步 (⌘Z)'), command=self.do_undo,
                    kind="secondary", palette=palette, bg=palette["window"],
                    height=38).pack(side="left")
        AppleButton(btn_frame, t('执行重命名'), command=self.do_rename,
                    kind="primary", palette=palette, bg=palette["window"],
                    height=38, min_width=176).pack(side="right")

        preview_card = RoundedCard(outer, palette=palette, padding=8, height=160)
        preview_card.pack(fill="both", expand=True)
        preview_body = preview_card.body
        preview_body.rowconfigure(0, weight=1)
        preview_body.columnconfigure(0, weight=1)

        self.preview_tree = ttk.Treeview(
            preview_body, columns=(t('原文件名'), t('新文件名')), show="headings", height=8)
        self.preview_tree.heading(t('原文件名'), text=t('原文件名'))
        self.preview_tree.heading(t('新文件名'), text=t('新文件名'))
        self.preview_tree.column(t('原文件名'), width=325)
        self.preview_tree.column(t('新文件名'), width=325)
        self.preview_tree.grid(row=0, column=0, sticky="nsew")

        self.scrollbar = ttk.Scrollbar(preview_body, orient="vertical",
                                       command=self.preview_tree.yview)
        self.scrollbar.grid(row=0, column=1, sticky="ns")
        self.preview_tree.configure(yscrollcommand=self.scrollbar.set)

        self.preview_tree.tag_configure(CONFLICT_TAG, foreground=CONFLICT_COLOR)

        # 两列之间的分割线：只画在表头下方，不盖住表头的拖拽区
        # （盖住时拖动会被分割线截走，表头重影、下面的线不动）。
        # 拖表头分隔处或直接拖这条线，都能改列宽，线实时跟随。
        self._divider = tk.Canvas(self.preview_tree, width=1,
                                  bg=palette["separator"], bd=0,
                                  highlightthickness=0,
                                  cursor="sb_h_double_arrow")
        self._divider.place(x=0, y=0, width=1, relheight=1.0)
        self._divider.bind("<B1-Motion>", self._on_divider_drag)
        self.preview_tree.bind("<Configure>", self._on_tree_configure)
        self.preview_tree.bind("<B1-Motion>",
                               lambda _e: self.root.after_idle(
                                   self._update_divider_position), add="+")
        self.preview_tree.bind("<ButtonRelease-1>",
                               lambda _e: self.root.after_idle(
                                   self._update_divider_position), add="+")
        root.update_idletasks()
        self._update_divider_position()


    def _section_font(self):
        """基于系统默认字体复制并加粗（v0 硬编码 "SF Pro Text"，缺失时粗体会丢失）。"""
        try:
            from tkinter import font as tkfont
            copied = tkfont.nametofont("TkDefaultFont").copy()
            copied.configure(size=15, weight="bold")
            self._heading_font = copied
            return copied
        except Exception:
            return ("TkDefaultFont", 15, "bold")

    def _count_cb(self, parent, var, row):
        # 点击后不在这里同步算预览：同步计算会阻塞 Tk，勾选状态要等算完才画出来，
        # 看起来就像"点一下没反应、要点好几下"。改为异步（见 _refresh_async）。
        checkbox = AppleCheckbutton(parent, t('应用计数'), var,
                                    command=self._refresh_async,
                                    palette=self.palette,
                                    bg=self.palette["card"])
        checkbox.grid(row=row, column=2, padx=(12, 0), sticky="w")
        self.count_checkboxes.append(checkbox)
        return checkbox

    def _heading_height(self):
        """表头高度：从上往下扫 identify_region，离开表头区的位置即表头底边。"""
        cached = getattr(self, "_heading_h", None)
        if cached:
            return cached
        try:
            for y in range(0, 80):
                if self.preview_tree.identify_region(10, y) not in (
                        "heading", "separator"):
                    if y > 0:
                        self._heading_h = y
                        return y
                    break
        except tk.TclError:
            pass
        return 30

    def _update_divider_position(self, _event=None):
        try:
            col_width = self.preview_tree.column(t('原文件名'), "width")
            heading_h = self._heading_height()
            self._divider.place(x=col_width, y=heading_h, width=1,
                                relheight=1.0, height=-heading_h)
        except tk.TclError:
            pass

    def _on_divider_drag(self, event):
        """直接拖表体里的分割线改列宽（与拖表头分隔处等价）。"""
        try:
            tree_width = self.preview_tree.winfo_width()
            target = event.x + self._divider.winfo_x()
            target = max(100, min(tree_width - 100, target))
            self.preview_tree.column(t('原文件名'), width=target)
            self.preview_tree.column(t('新文件名'), width=tree_width - target)
            self._update_divider_position()
        except tk.TclError:
            pass

    def _on_tree_configure(self, event=None):
        # 列宽交给 ttk.Treeview 自身的 stretch 处理（v0 的实测行为就是随窗口自动平分，
        # 且手动拖列宽后能保持比例）；这里只负责把分割线对齐到第一列右边界。
        self._update_divider_position()

    # ---------- 事件绑定 ----------

    def _bind_traces(self):
        for var in self._traced_vars:
            var.trace_add("write", self._schedule_preview)

    def _bind_shortcuts(self):
        root = self.root
        root.bind("<Command-z>", self._shortcut(self.do_undo))
        root.bind("<Command-o>", self._shortcut(self.import_target))
        root.bind("<Command-r>", self._shortcut(self.do_rename))
        root.bind("<Command-q>", self._shortcut(self.close))
        root.bind("<Command-m>", self._shortcut(lambda: self.root.iconify()))
        root.bind("<Command-h>", self._shortcut(lambda: self.root.iconify()))

    @staticmethod
    def _shortcut(func):
        def handler(_event=None):
            func()
            return "break"
        return handler

    # ---------- 状态 / 预览 ----------

    def _schedule_preview(self, *_args):
        """输入变更 → 80ms 防抖后重算预览（v0 每次按键立即全量 delete+insert）。"""
        if self._closed:
            return
        if self._preview_job is not None:
            try:
                self.root.after_cancel(self._preview_job)
            except tk.TclError:
                pass
        self._preview_job = self.root.after(PREVIEW_DEBOUNCE_MS, self._run_preview)

    def _run_preview(self):
        self._preview_job = None
        self._refresh_async()

    def _refresh_preview(self):
        """同步重算（导入完成/测试等场景用；用户点击走 _refresh_async）。"""
        if self._closed:
            return
        self._preview_seq += 1
        rows = generate_preview(self.files, self._rule(),
                                parse_counter(self.count_start_var.get()))
        self.last_preview = rows
        self._render_preview(rows)
        self._refresh_status(rows)

    def _render_preview(self, rows):
        """渲染预览行。

        只更新真正变化的行（切换「启用计数」但新名没变时零更新）；
        变化行很多时分批渲染、批间让出事件循环，避免逐行更新表格
        长时间占住主线程、第二次点击排队等（Aqua 上逐行更新尤其贵）。
        """
        tree = self.preview_tree
        visible = rows[:MAX_PREVIEW_ROWS]
        try:
            existing = tree.get_children()
        except tk.TclError:
            return

        # 新一轮渲染作废上一轮未跑完的分批任务
        self._render_token += 1
        token = self._render_token
        if self._render_job is not None:
            try:
                self.root.after_cancel(self._render_job)
            except tk.TclError:
                pass
            self._render_job = None

        if len(existing) != len(visible):
            yview = tree.yview()
            tree.delete(*existing)
            for old_name, new_name, reason in visible:
                tree.insert("", "end", values=(old_name, new_name),
                            tags=(CONFLICT_TAG,) if reason else ())
            self._rendered_visible = list(visible)
            try:
                tree.yview_moveto(yview[0])
            except tk.TclError:
                pass
            return

        cache = self._rendered_visible
        if len(cache) != len(visible):
            cache = [None] * len(visible)
            self._rendered_visible = cache
        changed = [i for i, row in enumerate(visible) if cache[i] != row]
        if not changed:
            return

        def apply_batch(start):
            if self._closed or token != self._render_token:
                return
            self._render_job = None
            for index in changed[start:start + 40]:
                old_name, new_name, reason = visible[index]
                try:
                    tree.item(existing[index], values=(old_name, new_name),
                              tags=(CONFLICT_TAG,) if reason else ())
                except tk.TclError:
                    return
                cache[index] = visible[index]
            if start + 40 < len(changed):
                self._render_job = self.root.after(
                    1, lambda: apply_batch(start + 40))

        apply_batch(0)

    def _refresh_status(self, rows):
        if not self.files:
            return
        parts = [t('已导入 {0} 个文件', len(self.files))]
        conflicts = sum(1 for _old, _new, reason in rows if reason)
        if conflicts:
            parts.append(t('🔴 {0} 处命名冲突', conflicts))
        if len(rows) > MAX_PREVIEW_ROWS:
            parts.append(t('仅预览前 {0} 条', MAX_PREVIEW_ROWS))
        if self.enable_count_var.get() and not counter_is_valid(self.count_start_var.get()):
            parts.append(t('⚠️ 起始数字无效，按 1 处理'))
        if not self.enable_count_var.get() and any(
                var.get() for var in (self.count_prefix_var, self.count_suffix_var,
                                      self.count_insert_var, self.count_rep_var,
                                      self.count_pos_var)):
            parts.append(t('计数未启用，{n} 不替换'))
        self.status_var.set(" | ".join(parts))

    # ---------- 导入 ----------

    def import_target(self):
        if self._closed or self._busy:
            return
        paths = self._pick_paths()
        if not paths:
            return
        self._busy = True
        self.status_var.set(t('正在读取文件…'))
        self._load_seq += 1
        seq = self._load_seq

        def worker():
            try:
                entries = self._collect_entries(paths)
                error = None
            except Exception as exc:  # noqa: BLE001 - 后台线程异常需带回主线程展示
                entries, error = [], exc
            self._post_to_ui(lambda: self._finish_import(entries, error, seq))

        threading.Thread(target=worker, daemon=True).start()

    def _start_ui_poller(self):
        # 50ms 足够流畅（用户感知不到），同时避免 20ms 高频定时器在 Aqua 上
        # 挤压鼠标事件处理（部分 Tk 8.6.x 版本在高频 after 下有点击响应迟钝的报告）。
        self._ui_poll_job = self.root.after(UI_POLL_MS, self._pump_ui_queue)

    def _pump_ui_queue(self):
        """主线程定时把后台线程的成果搬进界面。

        不在 worker 里直接调 root.after()：跨线程调用 Tk 在 mainloop 未运行时
        会抛 "main thread is not in main loop"，异常被吞掉后界面就永远不更新。
        """
        self._ui_poll_job = None
        if self._closed:
            return
        while True:
            try:
                func = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                func()
            except Exception:  # noqa: BLE001 - 回调异常交给统一处理
                self._report_callback_exception(*sys.exc_info())
        self._ui_poll_job = self.root.after(UI_POLL_MS, self._pump_ui_queue)

    def _post_to_ui(self, func):
        """后台线程把结果投递到主线程（线程安全，不会碰 Tk）。"""
        if self._closed:
            return
        self._ui_queue.put(func)

    def _pick_paths(self):
        """在主线程弹出原生选择面板（AppKit 非线程安全，v0 在工作线程里 runModal）。"""
        panel_cls = _load_ns_open_panel()
        if panel_cls is not None:
            panel = panel_cls.openPanel()
            panel.setCanChooseFiles_(True)
            panel.setCanChooseDirectories_(True)
            panel.setAllowsMultipleSelection_(True)
            panel.setResolvesAliases_(False)
            try:
                if panel.runModal() == 1:
                    return [str(url.path()) for url in panel.URLs()]
                return []
            finally:
                # 原生面板关闭后焦点不一定还给主窗口，导致下一次点击被 macOS
                # 当成“激活窗口”吞掉（表现为勾选框要多点几下）。主动夺回焦点。
                self._refocus_main_window()

        from tkinter import filedialog
        try:
            return list(filedialog.askopenfilenames(title=t('选择文件')))
        finally:
            self._refocus_main_window()

    def _refocus_main_window(self):
        """面板/弹窗结束后让主窗口重新成为 key window，避免点击穿透丢第一次点击。"""
        try:
            self.root.lift()
            self.root.focus_force()
            self.root.tk.call("tk::mac::ReopenApplication")
        except tk.TclError:
            pass

    @staticmethod
    def _collect_entries(paths):
        """展开选择结果：先处理目录（v0 顺序），再处理散文件；同一路径只保留一次。"""
        entries = []
        seen = set()

        def add(directory, name):
            full = os.path.join(directory, name)
            if full in seen:
                return
            seen.add(full)
            entries.append(FileEntry(directory, name))

        for path in paths:
            if not os.path.isdir(path):
                continue
            # realpath 归一：/var 与 /private/var、软链目录等不同拼写必须落到同一分组
            directory = os.path.realpath(os.path.abspath(path))
            try:
                names = sorted(os.listdir(directory))
            except OSError:
                continue
            for name in names:
                if os.path.isfile(os.path.join(directory, name)):
                    add(directory, name)

        for path in paths:
            if os.path.isdir(path) or not os.path.isfile(path):
                continue
            add(os.path.realpath(os.path.dirname(os.path.abspath(path))),
                os.path.basename(path))

        return entries

    def _finish_import(self, entries, error, seq):
        if seq != self._load_seq:
            # 已被更新的一次导入取代：丢弃结果，且不要动 _busy（可能属于新操作）
            return
        self._busy = False
        if error is not None:
            self.status_var.set(t('读取失败'))
            messagebox.showerror(t('读取失败'), t('无法读取所选内容：\n{0}', error))
            return
        if not entries:
            self.files = []
            self.last_preview = []
            self._render_preview([])
            self.status_var.set(t('未导入任何文件'))
            return
        self.files = entries
        self._refresh_preview()

    def clear_files(self):
        # 作废仍在进行的后台读取，否则清空后旧结果会把列表回填回来
        self._load_seq += 1
        self._busy = False
        self.files = []
        self.last_preview = []
        self.status_var.set("")
        self._render_preview([])
        self._refresh_preview()

    def _reload_from_disk(self):
        """改名/撤销后重新读取当前涉及的目录（v0 只重读单个 base_dir）。"""
        directories = []
        for entry in self.files:
            if entry.directory not in directories:
                directories.append(entry.directory)
        if not directories:
            return

        self._load_seq += 1
        seq = self._load_seq

        def worker():
            entries = []
            ok = False
            for directory in directories:
                try:
                    names = sorted(os.listdir(directory))
                except OSError:
                    continue
                ok = True
                for name in names:
                    if os.path.isfile(os.path.join(directory, name)):
                        entries.append(FileEntry(directory, name))
            self._post_to_ui(lambda: self._apply_reload(entries, ok, seq))

        threading.Thread(target=worker, daemon=True).start()

    def _apply_reload(self, entries, ok, seq):
        if self._closed or seq != self._load_seq or not ok:
            return
        self.files = entries
        if not entries:
            self.last_preview = []
            self._render_preview([])
            self.status_var.set(t('未导入任何文件'))
            return
        self._refresh_preview()

    # ---------- 计数开关 ----------

    def _on_count_toggle(self):
        """总开关：关闭时下面 5 个「应用计数」一律灰色、不可勾选（v0 的交互）。

        灰化是同步完成的，所以勾上/取消当场就能看到变化；预览计算放到后台线程，
        不阻塞点击。启用时 5 个可任意单选/多选。
        """
        want_disabled = not self.enable_count_var.get()
        for checkbox in self.count_checkboxes:
            if checkbox.instate(["disabled"]) != want_disabled:
                checkbox.config(state="disabled" if want_disabled else "normal")
        self._refresh_async()

    def _cancel_preview_job(self):
        if self._preview_job is not None:
            try:
                self.root.after_cancel(self._preview_job)
            except tk.TclError:
                pass
            self._preview_job = None

    def _refresh_async(self, *_args):
        """用户点勾选框时用：取好规则快照，把预览计算丢给后台线程。

        点击事件立刻返回，勾/灰状态当场画出来。同一时间只跑一个 worker：
        计算中又点切换时不另开线程，只记下最新请求，当前算完再算最新，
        避免多个线程同时扫盘/抢 GIL 把界面拖慢。
        """
        if self._closed:
            return
        self._cancel_preview_job()
        self._preview_seq += 1
        seq = self._preview_seq
        snapshot = (self._rule(), parse_counter(self.count_start_var.get()),
                    list(self.files), seq)
        if self._preview_running:
            self._preview_pending = snapshot
            return
        self._start_preview_worker(snapshot)

    def _start_preview_worker(self, snapshot):
        rule, start, entries, seq = snapshot
        self._preview_running = True

        def worker():
            try:
                rows = generate_preview(entries, rule, start)
            except Exception:  # noqa: BLE001 - 预览失败不应影响交互
                rows = None

            def finish():
                self._preview_running = False
                if rows is not None:
                    self._apply_preview_rows(rows, seq)
                pending, self._preview_pending = self._preview_pending, None
                if pending is not None and not self._closed:
                    self._start_preview_worker(pending)

            self._post_to_ui(finish)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_preview_rows(self, rows, seq):
        if self._closed or seq != self._preview_seq:
            return      # 已有更新的一次刷新，丢弃过期结果
        self.last_preview = rows
        self._render_preview(rows)
        self._refresh_status(rows)

    # 兼容旧名（内部/测试可能引用）
    def _refresh_now(self, *_args):
        self._refresh_async()

    # ---------- 执行 / 撤销 ----------

    def do_rename(self):
        if self._closed or self._busy:
            return
        if not self.files:
            messagebox.showwarning(t('提示'), t('请先导入文件或文件夹'))
            return

        planned, conflicts = plan_renames(
            self.files, self._rule(), parse_counter(self.count_start_var.get()))
        if conflicts:
            self._report_conflicts(conflicts)
            return
        if not planned:
            messagebox.showinfo(t('提示'), t('文件名未发生变化'))
            return

        self._busy = True
        try:
            pairs = execute_renames(planned)
        except RenameError as exc:
            messagebox.showerror(t('重命名失败'), str(exc))
            self._reload_from_disk()
            return
        finally:
            self._busy = False

        self._push_undo(pairs)
        self._reload_from_disk()
        messagebox.showinfo(t('完成'), t('已成功重命名 {0} 个文件', len(pairs)))

    def _report_conflicts(self, conflicts):
        limit = 20
        lines = []
        for conflict in conflicts[:limit]:
            if conflict.reason == "invalid_name":
                detail = validate_target_name(conflict.new_name) or CONFLICT_DESC["invalid_name"]
            else:
                detail = CONFLICT_DESC.get(conflict.reason, conflict.reason)
            lines.append("· %s → %s（%s）" % (conflict.entry.name, conflict.new_name, detail))
        if len(conflicts) > limit:
            lines.append(t('…另有 {0} 个冲突未列出（共 {1} 个）', len(conflicts) - limit, len(conflicts)))
        messagebox.showerror(
            t('无法重命名'),
            t('以下 {0} 个文件存在命名冲突，已取消本次操作（未改动任何文件）：\n\n{1}', len(conflicts), "\n".join(lines)))

    def _push_undo(self, pairs):
        self._undo_stack.append(list(pairs))
        if len(self._undo_stack) > MAX_UNDO_BATCHES:
            self._undo_stack.pop(0)

    def do_undo(self):
        if self._closed or self._busy:
            return
        if not self._undo_stack:
            messagebox.showinfo(t('提示'), t('没有可撤销的操作'))
            return

        pairs = self._undo_stack[-1]
        # 只还原当前确实还存在的目标文件；缺失的计入「跳过」
        restorable = [(new_path, old_path) for old_path, new_path in pairs
                      if os.path.exists(new_path)]
        skipped = len(pairs) - len(restorable)
        if not restorable:
            self._undo_stack.pop()
            messagebox.showinfo(
                t('撤销完成'), t('没有可恢复的文件，跳过 {0} 个（文件已不在）', skipped))
            self._reload_from_disk()
            return

        # 撤销同样走两阶段：链式/互换改名时，单步 rename 会互相覆盖导致数据丢失
        planned = [
            PlannedRename(
                src=current_path,
                dst=original_path,
                src_name=os.path.basename(current_path),
                dst_name=os.path.basename(original_path),
            )
            for current_path, original_path in restorable
        ]

        self._busy = True
        try:
            execute_renames(planned)
        except RenameError as exc:
            # execute_renames 已回滚，磁盘保持撤销前状态；保留撤销栈以便处理冲突后重试
            messagebox.showerror(t('撤销未完成'), t('本次撤销未执行：\n{0}', exc))
            self._reload_from_disk()
            return
        finally:
            self._busy = False

        self._undo_stack.pop()
        extra = t('，跳过 {0} 个（文件已不在）', skipped) if skipped else ""
        messagebox.showinfo(t('撤销完成'),
                            t('已成功恢复 {0} 个文件{1}', len(restorable), extra))
        self._reload_from_disk()

    # ---------- 生命周期 ----------

    def _report_callback_exception(self, exc_type, exc_value, exc_tb):
        """Tk 回调里未捕获的异常：写 stderr 并弹窗（v0 在无控制台的 .app 里完全静默）。"""
        if sys.stderr is not None:      # console=False 的 .app 里 stdout/stderr 都是 None
            sys.stderr.write("".join(traceback.format_exception(exc_type, exc_value, exc_tb)))
            sys.stderr.flush()
        if self._error_guard or self._closed:
            return
        self._error_guard = True
        try:
            messagebox.showerror(
                t('程序出错'),
                t('{0}: {1}\n\n操作已中止，未对文件做进一步修改。', exc_type.__name__, exc_value))
        except Exception:  # noqa: BLE001 - 兜底，避免二次异常
            pass
        finally:
            self._error_guard = False

    def close(self):
        if self._closed:
            return
        self._closed = True
        if self._ui_poll_job is not None:
            try:
                self.root.after_cancel(self._ui_poll_job)
            except tk.TclError:
                pass
            self._ui_poll_job = None
        if self._preview_job is not None:
            try:
                self.root.after_cancel(self._preview_job)
            except tk.TclError:
                pass
            self._preview_job = None
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def create_app(root=None, settings=None):
    """创建应用实例；未传 root 时自行创建 Tk 根窗口（供测试/脚本使用）。
    settings 可注入语言/颜色（测试用），不传则读用户配置目录。
    Create the app; settings may inject language/appearance for tests,
    otherwise they are read from the user config directory."""
    if root is None:
        root = tk.Tk()
    return App(root, settings=settings)


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
