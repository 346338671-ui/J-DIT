"""J-DIT重命名（macOS，单文件 Tkinter 应用）。

v1 优化要点（功能与命名规则语义与 v0 一致；界面为苹果设计风格，见下方调色板）：
- 纯逻辑（命名规则 / 冲突检测 / 改名执行）与 GUI 分离，可在无界面环境下 import 测试；
- 命名规则语义与 v0 逐字符一致（见 API_CONTRACT.md 第 2 节）；
- 批量改名采用「两阶段 + 回滚」：先全部改成临时名，再改成目标名，任一步失败全部还原，
  因此支持大小写改名、同批互换名，且失败不留半成品；
- 预览 80ms 防抖，行数不变时原地更新，保持滚动位置与选中；
- NSOpenPanel 在主线程弹（AppKit 非线程安全），目录扫描放后台线程；
- 模块导入时不创建 Tk 根窗口，入口统一在 main()。
"""

import os
import queue
import sys
import threading
import traceback
import uuid
from dataclasses import dataclass
from tkinter import ttk, messagebox

import tkinter as tk

# ================= 常量 =================

MAX_PREVIEW_ROWS = 300          # 预览表最多渲染行数
MAX_UNDO_BATCHES = 50           # 撤销栈上限
PREVIEW_DEBOUNCE_MS = 80        # 输入防抖（v0 是每次按键立即全量重建）
UI_POLL_MS = 50                 # 后台结果回填轮询间隔（过高会在 Aqua 上挤压鼠标事件）
TEMP_PREFIX = ".~bnr_tmp_"
CONFLICT_TAG = "conflict"
CONFLICT_COLOR = "#ff3b30"
MUTED_COLOR = "#6e6e73"

# ================= 苹果设计风格调色板 =================
# 取自 Apple Human Interface Guidelines 的系统色（浅色 / 深色两套）：
# 窗口用分组灰底、内容用白色圆角卡片、主操作用系统蓝填充按钮，
# 次要操作用浅灰填充 / 浅蓝 tinted 按钮，文字分主 / 次两级。
# 启动时按 macOS 当前外观选一套（见 _detect_dark_mode），运行中切换外观需重启 app。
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
    "dup_target": "改后名字与同批其它文件重复",
    "exists_on_disk": "目标文件已存在",
    "invalid_name": "文件名非法",
}


# ================= 纯逻辑：数据结构 =================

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


# ================= 纯逻辑：命名生成（与 v0 逐字符一致） =================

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
    """校验单个文件名是否可落盘；合法返回 None，否则返回中文原因。"""
    if not name:
        return "文件名不能为空"
    if name in (".", ".."):
        return "文件名不能是 . 或 .."
    if "/" in name:
        return "文件名不能包含斜杠 /"
    if ":" in name:
        return "文件名不能包含冒号 :"
    if "\x00" in name:
        return "文件名不能包含空字符"
    try:
        if len(name.encode("utf-8")) > 255:
            return "文件名超过 255 字节"
    except UnicodeError:
        return "文件名包含非法字符"
    return None


def generate_new_name(filename, counter, rule):
    """按规则生成新文件名。语义与 v0 的 _generate_new_name 完全一致。"""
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


# ================= 纯逻辑：文件系统大小写敏感性 =================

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


# ================= 纯逻辑：预览与规划 =================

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


# ================= 纯逻辑：两阶段改名 + 回滚 =================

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
            errors.append("%s: 原路径已被占用，未还原（内容留在 %s）"
                          % (item.src_name, os.path.basename(hold)))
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
            raise RenameError("源文件已不存在：%s" % item.src_name)
        groups.setdefault(os.path.dirname(item.src), []).append(item)

    for directory, items in groups.items():
        normalize = _normalizer(_is_case_insensitive(directory))
        moving = set(normalize(item.src) for item in items)
        for item in items:
            if os.path.lexists(item.dst) and normalize(item.dst) not in moving:
                raise RenameError("目标文件已存在：%s" % item.dst_name)

    moved = []
    finalized_ids = set()
    try:
        for index, item in enumerate(planned):
            tmp = _temp_path(os.path.dirname(item.src), index)
            if os.path.lexists(tmp):
                raise RenameError("临时文件已存在：%s" % tmp)
            os.rename(item.src, tmp)
            moved.append((index, item, tmp))
        for index, item, tmp in moved:
            os.rename(tmp, item.dst)
            finalized_ids.add(index)
    except (OSError, ValueError, RenameError) as exc:
        errors = _rollback(moved, finalized_ids)
        if errors:
            message = "批量重命名失败，且有 %d 个文件未能还原为原名：\n%s" % (
                len(errors), "\n".join(errors[:3]))
        else:
            message = "批量重命名失败，已恢复全部文件原名。"
        message += "\n原因：%s" % exc
        raise RenameError(message, errors) from exc

    return [(item.src, item.dst) for _index, item, _tmp in moved]


# ================= GUI =================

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
    """判断 macOS 当前是否深色外观；判断不了（非 mac / 异常）一律按浅色。"""
    try:
        from AppKit import NSApplication
        appearance = NSApplication.sharedApplication().effectiveAppearance()
        return "Dark" in str(appearance.name())
    except Exception:
        pass
    try:
        import subprocess
        out = subprocess.run(
            ["defaults", "read", "-g", "AppleInterfaceStyle"],
            capture_output=True, text=True, timeout=2)
        return out.stdout.strip() == "Dark"
    except Exception:
        return False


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
    """主窗口。文案与功能不变，界面为苹果设计风格（分组卡片 + 胶囊按钮）。"""

    def __init__(self, root):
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
        self.insert_pos_option_var = tk.StringVar(value="之前")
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
            insert_after=self.insert_pos_option_var.get() != "之前",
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

    def _build_ui(self):
        root = self.root
        self.palette = PALETTE_DARK if _detect_dark_mode() else PALETTE_LIGHT
        palette = self.palette
        root.title("J-DIT重命名")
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
        self._label(title_box, "J-DIT重命名", size=20, weight="bold",
                    bg="window").pack(anchor="w")
        tk.Label(title_box, textvariable=self.status_var, font=_ui_font(12),
                 fg=palette["secondary_text"], bg=palette["window"]).pack(
                     anchor="w", pady=(2, 0))
        AppleButton(header, "导入文件 / 文件夹", command=self.import_target,
                    kind="tinted", palette=palette, bg=palette["window"],
                    height=36).pack(side="right", padx=(8, 0))
        AppleButton(header, "清空", command=self.clear_files,
                    kind="plain", palette=palette, bg=palette["window"],
                    height=36).pack(side="right")

        # --- 规则卡片 ---
        rule_card = RoundedCard(outer, palette=palette, padding=16)
        rule_card.pack(fill="x", pady=(14, 0))
        body = rule_card.body
        body.columnconfigure(1, weight=1)

        self._label(body, "重命名规则", size=15, weight="bold").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))

        count_row = tk.Frame(body, bg=palette["card"])
        count_row.grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 4))
        AppleCheckbutton(count_row, "启用计数", self.enable_count_var,
                         command=self._on_count_toggle, palette=palette,
                         bg=palette["card"]).pack(side="left")
        self._label(count_row, "起始数字：", color="secondary_text").pack(
            side="left", padx=(14, 2))
        ttk.Entry(count_row, textvariable=self.count_start_var,
                  width=5).pack(side="left")
        self._label(count_row, "在文字中写 {n} 插入序号", size=12,
                    color="secondary_text").pack(side="left", padx=(14, 0))

        def rule_row(row, label_text):
            self._label(body, label_text, color="secondary_text").grid(
                row=row, column=0, sticky="w", pady=5, padx=(0, 10))
            frame = tk.Frame(body, bg=palette["card"])
            frame.grid(row=row, column=1, sticky="ew", pady=5)
            return frame

        frame = rule_row(2, "前缀：")
        ttk.Entry(frame, textvariable=self.prefix_var).pack(fill="x", expand=True)
        self._count_cb(body, self.count_prefix_var, 2)

        frame = rule_row(3, "后缀：")
        ttk.Entry(frame, textvariable=self.suffix_var).pack(fill="x", expand=True)
        self._count_cb(body, self.count_suffix_var, 3)

        frame = rule_row(4, "插入文字：")
        ttk.Entry(frame, textvariable=self.insert_txt_var, width=12).pack(
            side="left", fill="x", expand=True)
        self._label(frame, "在").pack(side="left", padx=(8, 4))
        ttk.Entry(frame, textvariable=self.insert_target_var, width=12).pack(
            side="left", fill="x", expand=True)
        SegmentedControl(frame, self.insert_pos_option_var, ("之前", "之后"),
                         palette=palette, bg=palette["card"]).pack(
                             side="left", padx=(8, 0))
        self._count_cb(body, self.count_insert_var, 4)

        frame = rule_row(5, "替换文字：")
        ttk.Entry(frame, textvariable=self.rep_old_var, width=12).pack(
            side="left", fill="x", expand=True)
        self._label(frame, "为").pack(side="left", padx=8)
        ttk.Entry(frame, textvariable=self.rep_new_var, width=12).pack(
            side="left", fill="x", expand=True)
        self._count_cb(body, self.count_rep_var, 5)

        frame = rule_row(6, "位置替换：")
        self._label(frame, "从第").pack(side="left")
        ttk.Entry(frame, textvariable=self.pos_start_var, width=4).pack(
            side="left", padx=4)
        self._label(frame, "位到第").pack(side="left")
        ttk.Entry(frame, textvariable=self.pos_end_var, width=4).pack(
            side="left", padx=4)
        self._label(frame, "位，替换为").pack(side="left", padx=(4, 4))
        ttk.Entry(frame, textvariable=self.pos_txt_var, width=10).pack(
            side="left", fill="x", expand=True)
        self._count_cb(body, self.count_pos_var, 6)

        rule_card.fit_height()

        # --- 预览卡片 ---
        self._label(outer, "实时预览：", size=15, weight="bold",
                    bg="window").pack(anchor="w", pady=(16, 8))
        # --- 底部：撤销（左，次要），执行重命名（右，主按钮） ---
        btn_frame = tk.Frame(outer, bg=palette["window"])
        btn_frame.pack(side="bottom", fill="x", pady=(14, 0))
        AppleButton(btn_frame, "撤销上一步 (⌘Z)", command=self.do_undo,
                    kind="secondary", palette=palette, bg=palette["window"],
                    height=38).pack(side="left")
        AppleButton(btn_frame, "执行重命名", command=self.do_rename,
                    kind="primary", palette=palette, bg=palette["window"],
                    height=38, min_width=176).pack(side="right")

        preview_card = RoundedCard(outer, palette=palette, padding=8, height=160)
        preview_card.pack(fill="both", expand=True)
        preview_body = preview_card.body
        preview_body.rowconfigure(0, weight=1)
        preview_body.columnconfigure(0, weight=1)

        self.preview_tree = ttk.Treeview(
            preview_body, columns=("原文件名", "新文件名"), show="headings", height=8)
        self.preview_tree.heading("原文件名", text="原文件名")
        self.preview_tree.heading("新文件名", text="新文件名")
        self.preview_tree.column("原文件名", width=325)
        self.preview_tree.column("新文件名", width=325)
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
        checkbox = AppleCheckbutton(parent, "应用计数", var,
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
            col_width = self.preview_tree.column("原文件名", "width")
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
            self.preview_tree.column("原文件名", width=target)
            self.preview_tree.column("新文件名", width=tree_width - target)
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
        parts = ["已导入 %d 个文件" % len(self.files)]
        conflicts = sum(1 for _old, _new, reason in rows if reason)
        if conflicts:
            parts.append("🔴 %d 处命名冲突" % conflicts)
        if len(rows) > MAX_PREVIEW_ROWS:
            parts.append("仅预览前 %d 条" % MAX_PREVIEW_ROWS)
        if self.enable_count_var.get() and not counter_is_valid(self.count_start_var.get()):
            parts.append("⚠️ 起始数字无效，按 1 处理")
        if not self.enable_count_var.get() and any(
                var.get() for var in (self.count_prefix_var, self.count_suffix_var,
                                      self.count_insert_var, self.count_rep_var,
                                      self.count_pos_var)):
            parts.append("计数未启用，{n} 不替换")
        self.status_var.set(" | ".join(parts))

    # ---------- 导入 ----------

    def import_target(self):
        if self._closed or self._busy:
            return
        paths = self._pick_paths()
        if not paths:
            return
        self._busy = True
        self.status_var.set("正在读取文件…")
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
            return list(filedialog.askopenfilenames(title="选择文件"))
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
            self.status_var.set("读取失败")
            messagebox.showerror("读取失败", "无法读取所选内容：\n%s" % error)
            return
        if not entries:
            self.files = []
            self.last_preview = []
            self._render_preview([])
            self.status_var.set("未导入任何文件")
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
            self.status_var.set("未导入任何文件")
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
            messagebox.showwarning("提示", "请先导入文件或文件夹")
            return

        planned, conflicts = plan_renames(
            self.files, self._rule(), parse_counter(self.count_start_var.get()))
        if conflicts:
            self._report_conflicts(conflicts)
            return
        if not planned:
            messagebox.showinfo("提示", "文件名未发生变化")
            return

        self._busy = True
        try:
            pairs = execute_renames(planned)
        except RenameError as exc:
            messagebox.showerror("重命名失败", str(exc))
            self._reload_from_disk()
            return
        finally:
            self._busy = False

        self._push_undo(pairs)
        self._reload_from_disk()
        messagebox.showinfo("完成", "已成功重命名 %d 个文件" % len(pairs))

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
            lines.append("…另有 %d 个冲突未列出（共 %d 个）"
                         % (len(conflicts) - limit, len(conflicts)))
        messagebox.showerror(
            "无法重命名",
            "以下 %d 个文件存在命名冲突，已取消本次操作（未改动任何文件）：\n\n%s"
            % (len(conflicts), "\n".join(lines)))

    def _push_undo(self, pairs):
        self._undo_stack.append(list(pairs))
        if len(self._undo_stack) > MAX_UNDO_BATCHES:
            self._undo_stack.pop(0)

    def do_undo(self):
        if self._closed or self._busy:
            return
        if not self._undo_stack:
            messagebox.showinfo("提示", "没有可撤销的操作")
            return

        pairs = self._undo_stack[-1]
        # 只还原当前确实还存在的目标文件；缺失的计入「跳过」
        restorable = [(new_path, old_path) for old_path, new_path in pairs
                      if os.path.exists(new_path)]
        skipped = len(pairs) - len(restorable)
        if not restorable:
            self._undo_stack.pop()
            messagebox.showinfo(
                "撤销完成", "没有可恢复的文件，跳过 %d 个（文件已不在）" % skipped)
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
            messagebox.showerror("撤销未完成", "本次撤销未执行：\n%s" % exc)
            self._reload_from_disk()
            return
        finally:
            self._busy = False

        self._undo_stack.pop()
        extra = "，跳过 %d 个（文件已不在）" % skipped if skipped else ""
        messagebox.showinfo("撤销完成",
                            "已成功恢复 %d 个文件%s" % (len(restorable), extra))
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
                "程序出错",
                "%s: %s\n\n操作已中止，未对文件做进一步修改。" % (exc_type.__name__, exc_value))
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


def create_app(root=None):
    """创建应用实例；未传 root 时自行创建 Tk 根窗口（供测试/脚本使用）。"""
    if root is None:
        root = tk.Tk()
    return App(root)


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
