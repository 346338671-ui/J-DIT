"""控件级冒烟测试（无人工交互）：隐藏 Tk 根窗口 + create_app(root)。

覆盖 API_CONTRACT.md 第 2 节「必须保持不变」的界面行为，以及第 4 节 #7-#15
（防抖/原地更新、300 行预览、列宽自适应、标题字体、minsize、撤销汇报、状态栏、
面板主线程、快捷键）。每个用例结束都会 close()/destroy() 根窗口。
Widget-level smoke tests (no manual interaction): hidden Tk root + create_app(root). Covers
API_CONTRACT.md section 2 must-not-change UI behavior and section 4 #7-#15 (debounce/in-place
update, 300-row preview, column-width autofit, title font, minsize, undo reporting, status bar,
panel main thread, shortcuts). Every case close()/destroy()s its root.
"""

import contextlib
import io
import os
import pathlib
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

import tkinter as tk
from tkinter import font as tkfont

import _support as S


def walk_widgets(widget):
    yield widget
    for child in widget.winfo_children():
        yield from walk_widgets(child)


def _safe_text(widget):
    try:
        return widget.cget("text")
    except tk.TclError:
        return None


class GuiTestBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.mod = S.load_v1()
        except S.V1NotReady as exc:
            raise unittest.SkipTest(str(exc))

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bnr_gui_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # 系统设置隔离：空目录=默认中文+自动，不受本机 gui-settings.json 影响
        # System-settings isolation: empty dir = Chinese + auto defaults, unaffected by this
        # machine's gui-settings.json
        self._old_settings_dir = os.environ.get("JDIT_GUI_SETTINGS_DIR")
        os.environ["JDIT_GUI_SETTINGS_DIR"] = os.path.join(self.tmp, "settings")
        self.addCleanup(self._restore_settings_dir)

        self.root = tk.Tk()
        self.root.withdraw()
        self.app = self.mod.create_app(self.root)
        self.addCleanup(self._cleanup_app)
        self.root.update_idletasks()

        self.info = mock.Mock(name="showinfo")
        self.error = mock.Mock(name="showerror")
        self.warning = mock.Mock(name="showwarning")
        for attr, replacement in (
            ("showinfo", self.info),
            ("showerror", self.error),
            ("showwarning", self.warning),
        ):
            patcher = mock.patch.object(self.mod.messagebox, attr, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _restore_settings_dir(self):
        if self._old_settings_dir is None:
            os.environ.pop("JDIT_GUI_SETTINGS_DIR", None)
        else:
            os.environ["JDIT_GUI_SETTINGS_DIR"] = self._old_settings_dir

    def _cleanup_app(self):
        try:
            self.app.close()
        except Exception:  # noqa: BLE001 - 清理阶段不掩盖用例结果 / noqa: BLE001 - cleanup must not mask the case result
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    # --- 工具 ---
    # --- helpers ---
    def pump_until(self, predicate, timeout=4.0):
        """跑一小段事件循环直到 predicate 为真（用于异步导入/防抖）。
        Run a short event loop until predicate holds (async import/debounce).
        """
        state = {"ok": False}
        deadline = time.monotonic() + timeout

        def check():
            if predicate():
                state["ok"] = True
                self.root.quit()
            elif time.monotonic() > deadline:
                self.root.quit()
            else:
                self.root.after(20, check)

        self.root.after(20, check)
        safety = self.root.after(int(timeout * 1000) + 500, self.root.quit)
        self.root.mainloop()
        try:
            self.root.after_cancel(safety)
        except tk.TclError:
            pass
        return state["ok"]

    def finish_import(self, entries, error=None):
        """模拟一次导入完成（v1 定稿版 _finish_import 带 seq 防过期参数）。
        Simulate an import finishing (final v1 _finish_import takes a seq anti-stale argument).
        """
        self.app._load_seq += 1
        self.app._finish_import(entries, error, self.app._load_seq)

    def wait_until(self, predicate, timeout=1.0, interval=0.005):
        """泵主线程事件循环直到 predicate 为真（异步预览回填用）。
        Pump the main-thread event loop until predicate holds (async preview backfill).
        """
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.root.update()
            if predicate():
                return True
            time.sleep(interval)
        self.root.update()
        return predicate()

    def entry(self, name, directory=None):
        return self.mod.FileEntry(directory or self.tmp, name)

    def touch(self, name, content=""):
        path = pathlib.Path(self.tmp, name)
        path.write_text(content, encoding="utf-8")
        return str(path)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def enable_checkbox(self):
        boxes = [
            widget for widget in walk_widgets(self.root)
            if widget.winfo_class() == "Canvas"
            and _safe_text(widget) == "启用计数"
        ]
        self.assertEqual(1, len(boxes), msg="控件树里应恰有一个「启用计数」勾选框")
        return boxes[0]

    def find_widgets(self, class_name, text=None):
        found = []
        for widget in walk_widgets(self.root):
            if widget.winfo_class() != class_name:
                continue
            if text is not None:
                try:
                    if widget.cget("text") != text:
                        continue
                except tk.TclError:
                    continue
            found.append(widget)
        return found

    def message_text(self, message_mock):
        self.assertTrue(message_mock.called, msg="预期弹出对话框但没有")
        args = message_mock.call_args[0]
        return " ".join(str(arg) for arg in args)

    def row_values(self):
        tree = self.app.preview_tree
        return [tuple(tree.item(item, "values")) for item in tree.get_children()]

    def row_tags(self, index=0):
        tree = self.app.preview_tree
        item = tree.get_children()[index]
        return tree.item(item, "tags")


# ===========================================================================
# 双语化第 4 批：系统设置（语言两档 + 颜色三档）
# Bilingual batch 4: System Settings (2 language tiers + 3 appearance tiers)
# ===========================================================================
class SettingsI18nTest(GuiTestBase):
    """英文界面、存量 both 迁移与设置弹窗保存；中文默认由 WindowContractTest 覆盖。
    English UI, legacy 'both' migration and settings-dialog saving; Chinese
    default UI covered by WindowContractTest.
    """

    def _make_app(self, settings):
        root = tk.Tk()
        root.withdraw()
        app = self.mod.create_app(root, settings=settings)
        self.addCleanup(self._close_extra, root, app)
        root.update_idletasks()
        return root, app

    def _close_extra(self, root, app):
        try:
            app.close()
        except Exception:
            pass
        try:
            root.destroy()
        except tk.TclError:
            pass
        # 模块级语言复位，避免污染后续中文用例
        # Reset module-level language so later Chinese cases stay clean.
        self.mod.apply_gui_settings({"language": "zh", "appearance": "auto"})

    def _all_texts(self, root):
        texts = []
        for widget in walk_widgets(root):
            text = _safe_text(widget)
            if text:
                texts.append(str(text))
        return texts

    def test_english_light_ui(self):
        root, app = self._make_app({"language": "en", "appearance": "light"})
        self.assertEqual("J-DIT Rename", root.title())
        self.assertIs(app.palette, self.mod.PALETTE_LIGHT)
        texts = self._all_texts(root)
        for expected in ("Rename rules", "System Settings", "Rename",
                         "Enable counter", "Import files / folder"):
            self.assertIn(expected, texts)
        tree = app.preview_tree
        self.assertEqual(("Original name", "New name"), tuple(tree["columns"]))
        self.assertEqual("Original name", tree.heading("Original name", "text"))

    def test_legacy_both_migrates_to_chinese_dark_ui(self):
        # 双语档已删：存量 both 配置打开即中文界面，不白屏不报错
        # Bilingual tier removed: stored 'both' opens as Chinese UI.
        root, app = self._make_app({"language": "both", "appearance": "dark"})
        self.assertIs(app.palette, self.mod.PALETTE_DARK)
        texts = self._all_texts(root)
        self.assertIn("重命名规则", texts)
        self.assertIn("系统设置", texts)
        self.assertNotIn("重命名规则 / Rename rules", texts)

    def test_settings_dialog_save_persists(self):
        root, app = self._make_app({"language": "zh", "appearance": "auto"})
        dlg = app.open_settings()
        root.update_idletasks()
        self.assertEqual("系统设置", dlg["top"].title())
        dlg["language_var"].set("en")
        dlg["appearance_var"].set("dark")
        dlg["save_button"].invoke()
        root.update_idletasks()
        # 保存只写配置（重启生效），文件落在隔离的配置目录
        # Saving writes config only (restart to apply); file lands in the isolated config dir.
        self.assertEqual({"language": "en", "appearance": "dark"},
                         self.mod.load_gui_settings())
        self.assertTrue(os.path.isfile(self.mod.gui_settings_path()))
        self.info.assert_called()  # 已提示重启生效 / restart-to-apply already prompted


# ===========================================================================
# 第 2 节：必须保持不变的界面
# Section 2: UI that must not change
# ===========================================================================
class WindowContractTest(GuiTestBase):
    def test_window_title_geometry_and_minsize(self):
        self.assertEqual("J-DIT重命名", self.root.title())
        self.root.deiconify()
        try:
            self.root.update()
            self.assertTrue(
                self.root.geometry().startswith("760x680"),
                msg="初始窗口尺寸应为 760x680，实际 %r" % self.root.geometry(),
            )
        finally:
            self.root.withdraw()
        self.assertEqual((700, 600), self.root.minsize())

    def test_preview_columns_headings_and_conflict_tag_color(self):
        tree = self.app.preview_tree
        self.assertEqual(("原文件名", "新文件名"), tuple(tree["columns"]))
        self.assertEqual("原文件名", tree.heading("原文件名", "text"))
        self.assertEqual("新文件名", tree.heading("新文件名", "text"))
        self.assertEqual("conflict", self.mod.CONFLICT_TAG)
        self.assertEqual("#ff3b30", self.mod.CONFLICT_COLOR)
        self.assertEqual("#ff3b30", tree.tag_configure("conflict")["foreground"])

    def test_buttons_and_chinese_texts(self):
        # 苹果风格胶囊按钮是 Canvas 自绘（AppleButton），文案仍须齐全
        # Apple-style capsule buttons are Canvas-drawn (AppleButton); labels must still all be
        # present.
        button_texts = []
        for widget in self.find_widgets("Canvas"):
            try:
                button_texts.append(widget.cget("text"))
            except tk.TclError:
                continue
        for expected in ("导入文件 / 文件夹", "清空", "执行重命名", "撤销上一步 (⌘Z)",
                         "系统设置"):
            self.assertIn(expected, button_texts)
        label_texts = [widget.cget("text") for widget in self.find_widgets("Label")]
        for expected in ("重命名规则", "实时预览：", "起始数字：", "前缀：", "后缀：",
                         "插入文字：", "替换文字：", "位置替换："):
            self.assertIn(expected, label_texts)
        check_texts = button_texts  # 自绘勾选框同为 Canvas，文案已收集 / Self-drawn checkboxes are Canvas too; labels already collected
        self.assertIn("启用计数", check_texts)
        self.assertEqual(5, check_texts.count("应用计数"), msg="5 行规则各有一个「应用计数」")

        status_labels = [
            widget
            for widget in self.find_widgets("Label")
            if "textvariable" in widget.keys()
            and str(widget.cget("textvariable")) == str(self.app.status_var)
        ]
        self.assertEqual(1, len(status_labels), msg="状态栏 Label 应绑定 status_var")
        self.assertIn(str(status_labels[0].cget("foreground")),
                      ("#6e6e73", "#98989f"))  # 浅/深色 secondaryLabel / light/dark secondaryLabel

    def test_section_heading_font_bold_and_platform_default_family(self):
        labels = self.find_widgets("Label", "重命名规则")
        self.assertEqual(1, len(labels))
        actual = tkfont.Font(font=labels[0].cget("font")).actual()
        default = tkfont.nametofont("TkDefaultFont").actual()
        self.assertEqual("bold", actual["weight"])
        self.assertEqual(15, actual["size"])
        self.assertEqual(
            default["family"],
            actual["family"],
            msg="标题字体应基于 TkDefaultFont（v0 硬编码 SF Pro Text 会丢粗体）",
        )

    def test_shortcuts_bound(self):
        for sequence in ("<Command-o>", "<Command-r>", "<Command-z>",
                         "<Command-q>", "<Command-m>", "<Command-h>"):
            with self.subTest(sequence=sequence):
                self.assertTrue(self.root.bind(sequence), msg="未绑定快捷键 %s" % sequence)
        # 第 4 节 #15：Esc 无操作（不绑定任何处理）。
        # Section 4 #15: Esc is a no-op (bound to nothing).
        self.assertEqual("", self.root.bind("<Escape>"))

    def test_count_checkboxes_gated_by_enable_count(self):
        """v1.1.3（§6-29）：总开关关 → 5 个「应用计数」灰色禁用；开 → normal。
        v1.1.3 (section 6-29): master switch off -> 5 apply-count boxes greyed/disabled; on ->
        normal.
        """

        def count_states():
            return {str(box.cget("state")) for box in self.app.count_checkboxes}

        enable_cb = self.enable_checkbox()
        self.assertEqual(5, len(self.app.count_checkboxes))
        self.assertEqual(
            {"disabled"}, count_states(), msg="总开关默认关闭时 5 个应用计数应禁用"
        )
        self.assertNotIn(
            "disabled", {str(enable_cb.cget("state"))}, msg="总开关自身不应被禁用"
        )

        # 灰色时点击不生效（恢复 v0 交互）
        # Clicks while greyed do nothing (v0 interaction restored).
        self.app.count_checkboxes[0].invoke()
        self.assertFalse(
            self.app.count_prefix_var.get(), msg="disabled 勾选框点击后变量不应翻转"
        )

        enable_cb.invoke()
        self.root.update_idletasks()
        self.assertEqual({"normal"}, count_states(), msg="打开总开关后 5 个应可点")

        enable_cb.invoke()
        self.root.update_idletasks()
        self.assertEqual({"disabled"}, count_states(), msg="再次关闭总开关后应重新灰化")

    def test_columns_adapt_to_window_width(self):
        self.root.deiconify()
        try:
            self.root.geometry("1000x700")
            for _ in range(3):
                self.root.update()
            width = self.app.preview_tree.winfo_width()
            if width <= 600:
                self.skipTest("当前无窗口环境，无法测量真实控件宽度")
            col_old = self.app.preview_tree.column("原文件名", "width")
            col_new = self.app.preview_tree.column("新文件名", "width")
            self.assertAlmostEqual(col_old, col_new, delta=1)  # 总宽为奇数时差 1px / 1px off when total width is odd
            self.assertGreater(col_old, 325, msg="窗口放大后列宽应自适应（不应固定 325）")
            # 拖表头改列宽后，表体分割线必须跟随（且不盖表头拖拽区）
            # After dragging a header to resize a column, body dividers must follow (without
            # covering the header drag zone).
            tree = self.app.preview_tree
            sep = tree.column("原文件名", "width")
            tree.event_generate("<ButtonPress-1>", x=sep, y=10)
            tree.event_generate("<B1-Motion>", x=220, y=10)
            tree.event_generate("<ButtonRelease-1>", x=220, y=10)
            self.root.update()
            self.assertAlmostEqual(self.app._divider.winfo_x(), 220, delta=2,
                                   msg="分割线应跟随列宽")
            self.assertGreater(self.app._divider.winfo_y(), 0,
                               msg="分割线不应盖住表头")
        finally:
            self.root.withdraw()


# ===========================================================================
# 预览区冒烟（#7 #8 #13）
# Preview smoke (#7 #8 #13)
# ===========================================================================
class PreviewSmokeTest(GuiTestBase):
    def _install_files(self, *names, contents=None):
        entries = []
        for index, name in enumerate(names):
            content = (contents or {}).get(name, str(index))
            self.touch(name, content)
            entries.append(self.entry(name))
        self.finish_import(entries)
        return entries

    def test_preview_rows_and_status_after_import(self):
        self._install_files("a.txt", "b.txt")
        self.app.prefix_var.set("P_")
        self.app._refresh_preview()
        self.assertEqual(
            [("a.txt", "P_a.txt"), ("b.txt", "P_b.txt")], self.row_values()
        )
        self.assertIn("已导入 2 个文件", self.app.status_var.get())
        self.assertEqual(
            [("a.txt", "P_a.txt", None), ("b.txt", "P_b.txt", None)],
            self.app.last_preview,
        )

    def test_conflict_rows_use_conflict_tag_and_status_counts_them(self):
        self._install_files("a1.txt", "a2.txt")
        self.app.pos_start_var.set("1")
        self.app.pos_end_var.set("2")
        self.app.pos_txt_var.set("same")
        self.app._refresh_preview()

        self.assertEqual(
            [("a1.txt", "same.txt"), ("a2.txt", "same.txt")], self.row_values()
        )
        self.assertEqual(("conflict",), tuple(self.row_tags(0)))
        self.assertEqual(("conflict",), tuple(self.row_tags(1)))
        self.assertEqual(
            ["dup_target", "dup_target"],
            [reason for _old, _new, reason in self.app.last_preview],
        )
        status = self.app.status_var.get()
        self.assertIn("已导入 2 个文件", status)
        self.assertIn("2 处命名冲突", status)

    def test_invalid_start_counter_hint_in_status(self):
        self._install_files("a.txt", "b.txt")
        self.app.prefix_var.set("{n}_")
        self.app.count_prefix_var.set(True)
        self.app.count_start_var.set("abc")

        # 总开关关闭：不启用计数，{n} 不替换，状态栏也不提示起始数字问题。
        # Master switch off: counting disabled, {n} not substituted, status bar silent about
        # start-number problems.
        self.assertFalse(self.app.enable_count_var.get())
        self.app._refresh_preview()
        self.assertNotIn("起始数字无效", self.app.status_var.get())
        self.assertEqual(
            [("a.txt", "{n}_a.txt"), ("b.txt", "{n}_b.txt")], self.row_values()
        )

        # 总开关打开：非法输入按 1 处理并提示。
        # Master switch on: invalid input treated as 1, with a prompt.
        self.app.enable_count_var.set(True)
        self.app._refresh_preview()
        status = self.app.status_var.get()
        self.assertIn("起始数字无效", status)
        self.assertIn("按 1 处理", status)
        self.assertEqual(
            [("a.txt", "1_a.txt"), ("b.txt", "2_b.txt")], self.row_values()
        )

    def test_enable_count_toggle_updates_preview_immediately(self):
        """v1.1.3（§6-29）：点击立即返回，预览由后台线程经队列异步回填。
        v1.1.3 (section 6-29): click returns immediately; preview backfills asynchronously via
        background thread + queue.
        """
        self._install_files("a.txt")
        self.app.prefix_var.set("{n}_")
        self.app.count_prefix_var.set(True)
        self.app.count_start_var.set("5")
        self.app._refresh_preview()  # 同步建立基线（总开关默认关 → 字面量） / synchronous baseline (master off by default -> literal)
        self.assertEqual([("a.txt", "{n}_a.txt")], self.row_values())

        enable_cb = self.enable_checkbox()
        enable_cb.invoke()
        self.assertTrue(
            self.wait_until(
                lambda: self.app.last_preview == [("a.txt", "5_a.txt", None)]
            ),
            msg="勾选总开关后预览未异步回填为编号结果",
        )
        self.assertEqual([("a.txt", "5_a.txt")], self.row_values())

        enable_cb.invoke()
        self.assertTrue(
            self.wait_until(
                lambda: self.app.last_preview == [("a.txt", "{n}_a.txt", None)]
            ),
            msg="取消总开关后预览未异步恢复为字面量",
        )
        self.assertEqual([("a.txt", "{n}_a.txt")], self.row_values())

    def test_per_rule_checkbox_click_always_responds(self):
        """§6-29：开总开关后 5 个可逐个勾选/取消；关总开关后 5 个禁用且点击无效。
        Section 6-29: master on -> 5 boxes individually checkable; master off -> 5 disabled,
        clicks inert.
        """
        self._install_files("a.txt")
        self.app.prefix_var.set("{n}_")
        self.app.count_start_var.set("5")
        enable_cb = self.enable_checkbox()
        enable_cb.invoke()
        self.root.update_idletasks()

        boxes = self.app.count_checkboxes
        vars_ = [
            self.app.count_prefix_var,
            self.app.count_suffix_var,
            self.app.count_insert_var,
            self.app.count_rep_var,
            self.app.count_pos_var,
        ]
        self.assertEqual(5, len(boxes))
        self.assertEqual({"normal"}, {str(box.cget("state")) for box in boxes})

        for index, (box, var) in enumerate(zip(boxes, vars_), 1):
            with self.subTest(checkbox=index, action="check"):
                self.assertFalse(var.get(), msg="初始应为未勾选")
                box.invoke()
                self.root.update_idletasks()
                self.assertTrue(
                    var.get(), msg="第 %d 个「应用计数」点击后未勾上" % index
                )

        for index, (box, var) in enumerate(zip(boxes, vars_), 1):
            with self.subTest(checkbox=index, action="uncheck"):
                box.invoke()
                self.root.update_idletasks()
                self.assertFalse(
                    var.get(), msg="第 %d 个「应用计数」再次点击后未取消" % index
                )

        self.assertTrue(
            self.wait_until(
                lambda: self.app.last_preview == [("a.txt", "{n}_a.txt", None)]
            ),
            msg="取消全部「应用计数」后预览未回到字面量",
        )

        # 关闭总开关 → 5 个禁用，点击不生效
        # Master off -> 5 disabled, clicks inert
        enable_cb.invoke()
        self.root.update_idletasks()
        self.assertEqual({"disabled"}, {str(box.cget("state")) for box in boxes})
        for index, (box, var) in enumerate(zip(boxes, vars_), 1):
            with self.subTest(checkbox=index, action="disabled-click"):
                before = var.get()
                box.invoke()
                self.assertEqual(
                    before, var.get(), msg="disabled 状态下点击不应改变变量"
                )

    def test_master_switch_hint_lifecycle(self):
        """§6-29 提示：关 + 有勾选 → 提示；开 → 提示消失且编号生效；关 → 提示回来。
        Section 6-29 hint: off + some checked -> hint; on -> hint gone, numbering live; off ->
        hint back.
        """
        self._install_files("a.txt")
        self.app.prefix_var.set("{n}_")
        self.app.count_start_var.set("5")
        self.app.count_prefix_var.set(True)
        self.app._refresh_preview()
        self.assertIn("计数未启用", self.app.status_var.get())
        self.assertEqual([("a.txt", "{n}_a.txt")], self.row_values())

        enable_cb = self.enable_checkbox()
        enable_cb.invoke()
        self.assertTrue(
            self.wait_until(
                lambda: "计数未启用" not in self.app.status_var.get()
                and self.app.last_preview == [("a.txt", "5_a.txt", None)]
            ),
            msg="打开总开关后提示未消失或编号未生效",
        )

        enable_cb.invoke()
        self.assertTrue(
            self.wait_until(
                lambda: "计数未启用" in self.app.status_var.get()
                and self.app.last_preview == [("a.txt", "{n}_a.txt", None)]
            ),
            msg="再次关闭总开关后提示未恢复或预览未回到字面量",
        )

    def test_text_input_still_debounced(self):
        """v1.1.3：80ms 防抖只保留给文本框输入；防抖后异步刷新且只渲染一次。
        v1.1.3: 80ms debounce kept only for text-field input; after debounce, async refresh
        rendering once.
        """
        self._install_files("a.txt")
        app = self.app
        app._refresh_preview()  # 同步基线，避免初始化异步干扰 / synchronous baseline, avoiding init-async interference
        seq_before = app._preview_seq
        renders = []
        original_render = app._render_preview
        app._render_preview = lambda rows: (renders.append(rows), original_render(rows))

        app.prefix_var.set("P_")
        app.suffix_var.set("_S")
        self.assertEqual([], renders, msg="文本框输入不应同步渲染（80ms 防抖）")
        self.assertIsNotNone(app._preview_job)

        self.assertTrue(
            self.wait_until(lambda: app.last_preview == [("a.txt", "P_a_S.txt", None)])
        )
        self.assertEqual(1, len(renders), msg="防抖后应只渲染一次")
        self.assertEqual(seq_before + 1, app._preview_seq, msg="_preview_seq 应只 +1")

    # ---- 关键回归：点击处理必须立即返回（预览异步计算） ----
    # Key regression: click handler must return immediately (preview computed async)

    def test_checkbox_click_handler_is_fast(self):
        """大目录（3000 文件）下 c.invoke() 必须立即返回，且不得同步算预览。
        With a large directory (3000 files), c.invoke() must return immediately and must not
        compute preview synchronously.
        """
        self.app.files = [self.entry("f%04d.txt" % index) for index in range(3000)]
        self.app.prefix_var.set("{n}_")
        self.app.count_start_var.set("5")
        enable_cb = self.enable_checkbox()
        enable_cb.invoke()
        self.root.update_idletasks()
        self.assertEqual(
            {"normal"}, {str(box.cget("state")) for box in self.app.count_checkboxes}
        )

        before = self.app.last_preview
        checkbox = self.app.count_checkboxes[0]
        started = time.perf_counter()
        checkbox.invoke()
        elapsed = time.perf_counter() - started
        self.assertLess(
            elapsed, 0.010,
            msg="勾选框点击处理耗时 %.1fms（应 <10ms，不能同步算预览）" % (elapsed * 1000),
        )
        self.assertIs(
            before, self.app.last_preview,
            msg="invoke 后 last_preview 不应已被同步更新",
        )
        self.assertTrue(
            self.wait_until(
                lambda: bool(self.app.last_preview)
                and len(self.app.last_preview) == 3000
                and self.app.last_preview[0][1].startswith("5_"),
                timeout=3.0,
            ),
            msg="后台预览结果未回填（3000 文件）",
        )

    def test_async_result_lands_and_drops_stale(self):
        """连续快速点击：只渲染最后一次规则的结果；_preview_seq 单调递增。
        Rapid repeated clicks: only the last rule's result renders; _preview_seq increases
        monotonically.
        """
        self._install_files("a.txt")
        app = self.app
        app.prefix_var.set("{n}_")
        app.suffix_var.set("_{n}")
        app.rep_old_var.set("a")
        app.rep_new_var.set("{n}")
        app.count_start_var.set("5")
        self.enable_checkbox().invoke()
        self.root.update_idletasks()
        self.assertEqual(
            {"normal"}, {str(box.cget("state")) for box in app.count_checkboxes}
        )

        boxes = app.count_checkboxes  # 顺序：前缀/后缀/插入/替换/位置 / order: prefix/suffix/insert/replace/position
        seqs = []
        for index in (0, 1, 3):  # 前缀 → 后缀 → 替换 / prefix -> suffix -> replace
            boxes[index].invoke()
            seqs.append(app._preview_seq)
        self.assertLess(seqs[0], seqs[1], msg="_preview_seq 应单调递增")
        self.assertLess(seqs[1], seqs[2], msg="_preview_seq 应单调递增")
        self.assertEqual(seqs[-1], app._preview_seq)

        self.assertTrue(
            self.wait_until(
                lambda: app.last_preview == [("a.txt", "5_5_5.txt", None)], timeout=2.0
            ),
            msg="最终预览不是最后一次规则的结果（可能被过期结果覆盖）",
        )
        self.assertEqual(seqs[-1], app._preview_seq)

    def test_post_to_ui_uses_queue_not_tk(self):
        """_post_to_ui 只入队；主线程 _pump_ui_queue 消费后继续排下一轮轮询。
        _post_to_ui only enqueues; main-thread _pump_ui_queue consumes and schedules the next
        poll.
        """
        app = self.app
        # 清掉 App 初始化时可能留下的队列项，保证只观察本次投递。
        # Clear queue items possibly left from app init, so only this delivery is observed.
        while not app._ui_queue.empty():
            app._ui_queue.get_nowait()
        ran = []
        with mock.patch.object(
            self.root, "after", side_effect=AssertionError("_post_to_ui 不应直接碰 Tk")
        ):
            app._post_to_ui(lambda: ran.append(1))
        self.assertEqual([], ran, msg="投递后不应在投递侧执行")
        self.assertEqual(1, app._ui_queue.qsize(), msg="结果应进入 _ui_queue")
        app._pump_ui_queue()
        self.assertEqual([1], ran)
        self.assertEqual(0, app._ui_queue.qsize())
        self.assertIsNotNone(
            app._ui_poll_job, msg="_pump_ui_queue 消费后应继续排下一轮轮询"
        )

    def test_worker_does_not_touch_tk(self):
        """worker 只做纯计算 + 入队；Tk 变量快照与渲染都必须在主线程。
        Worker does pure computation + enqueue only; Tk variable snapshots and rendering must
        stay on the main thread.
        """
        self._install_files("a.txt")
        app = self.app
        app.prefix_var.set("{n}_")
        app.count_start_var.set("5")
        self.enable_checkbox().invoke()
        self.root.update_idletasks()
        self.assertTrue(
            self.wait_until(lambda: not app.count_checkboxes[0].instate(["disabled"]))
        )

        main_ident = threading.main_thread().ident
        rule_threads, render_threads, post_threads = [], [], []
        original_rule = app._rule
        original_render = app._render_preview
        original_post = app._post_to_ui
        app._rule = lambda: (rule_threads.append(threading.get_ident()), original_rule())[1]
        app._render_preview = lambda rows: (
            render_threads.append(threading.get_ident()), original_render(rows)
        )
        app._post_to_ui = lambda func: (
            post_threads.append(threading.get_ident()), original_post(func)
        )

        app.count_checkboxes[0].invoke()
        self.assertTrue(
            self.wait_until(lambda: app.last_preview == [("a.txt", "5_a.txt", None)])
        )
        self.assertTrue(rule_threads, msg="未捕获到规则快照")
        self.assertTrue(
            all(t == main_ident for t in rule_threads),
            msg="规则快照读取 Tk 变量，必须在主线程",
        )
        self.assertTrue(post_threads, msg="未捕获到后台结果投递")
        self.assertTrue(
            all(t != main_ident for t in post_threads),
            msg="后台结果应由 worker 线程投递",
        )
        self.assertTrue(render_threads, msg="未捕获到渲染")
        self.assertTrue(
            all(t == main_ident for t in render_threads),
            msg="渲染必须只在主线程",
        )

    def test_enable_count_is_master_switch(self):
        """v1.1.1（用户反馈修正，契约 §2/§6-27）：「启用计数」是真正的总开关。

        关 → {n} 保持字面量；开 → 替换为计数；再关 → 立即恢复字面量。
        v1.1.1 (user-feedback fix, contract sections 2/6-27): enable-count is a true master
        switch. Off -> {n} stays literal; on -> replaced by the count; off again -> literal
        restored immediately.
        """
        self._install_files("a.txt")
        self.app.prefix_var.set("{n}_")
        self.app.count_prefix_var.set(True)
        self.app.count_start_var.set("5")

        self.assertFalse(self.app.enable_count_var.get())
        self.app._refresh_preview()
        self.assertEqual([("a.txt", "{n}_a.txt")], self.row_values(),
                         msg="总开关关闭时 {n} 不应被替换")

        self.app.enable_count_var.set(True)
        self.app._refresh_preview()
        self.assertEqual([("a.txt", "5_a.txt")], self.row_values(),
                         msg="总开关打开时 {n} 应替换为计数")

        self.app.enable_count_var.set(False)
        self.app._refresh_preview()
        self.assertEqual([("a.txt", "{n}_a.txt")], self.row_values(),
                         msg="再次关闭总开关应立即恢复字面量")

    def test_render_preview_batches_large_updates(self):
        """大批量行变化分批渲染：首批立即、其余让出事件循环，点击不排队。
        Large row changes render in batches: first batch immediately, rest yield to the event
        loop; clicks never queue.
        """
        entries = [self.entry("f%03d.txt" % index) for index in range(300)]
        self.app.files = entries
        self.app.suffix_var.set("_{n}")
        self.app.count_suffix_var.set(True)
        self.app._refresh_preview()
        self.assertEqual("f299_{n}.txt", self.row_values()[299][1])

        self.app.enable_count_var.set(True)
        rows = self.mod.generate_preview(entries, self.app._rule(), 1)
        self.app._render_preview(rows)
        # 首批已更新、末行尚未（分批中），主线程没有被 300 行占住
        # First batch updated, last row not yet (batching in progress); main thread not held by
        # 300 rows.
        self.assertEqual("f000_1.txt", self.row_values()[0][1])
        self.assertEqual("f299_{n}.txt", self.row_values()[299][1])
        self.assertTrue(self.pump_until(
            lambda: self.row_values()[299][1] == "f299_300.txt"),
            msg="分批渲染应最终更新全部行")
        # 内容不变时零更新：再次渲染同一批行不应改动表格
        # Zero updates when content is unchanged: re-rendering the same rows must not touch the
        # table.
        before = self.row_values()
        self.app._render_preview(rows)
        self.root.update()
        self.assertEqual(before, self.row_values())

    def test_preview_cap_300_and_full_conflict_count(self):
        entries = [self.entry("f%03d.txt" % index) for index in range(320)]
        self.app.files = entries
        self.app.pos_start_var.set("1")
        self.app.pos_end_var.set("10")
        self.app.pos_txt_var.set("same")
        self.app._refresh_preview()

        self.assertEqual(300, len(self.app.preview_tree.get_children()))
        self.assertEqual(320, len(self.app.last_preview), msg="冲突统计应基于全部文件")
        status = self.app.status_var.get()
        self.assertIn("已导入 320 个文件", status)
        self.assertIn("320 处命名冲突", status)
        self.assertIn("仅预览前 300 条", status)

    def test_debounce_coalesces_rapid_input(self):
        """v1.1.3：连续文本输入合并为一次异步刷新，最终 rows 正确。
        v1.1.3: continuous text input coalesces into one async refresh; final rows correct.
        """
        self.assertEqual(80, self.mod.PREVIEW_DEBOUNCE_MS)
        self._install_files("a.txt")
        app = self.app
        app._refresh_preview()
        seq_before = app._preview_seq
        renders = []
        original_render = app._render_preview
        app._render_preview = lambda rows: (renders.append(rows), original_render(rows))

        app.prefix_var.set("P_")
        app.suffix_var.set("_S")
        app.rep_old_var.set("a")
        app.rep_new_var.set("A")
        app.pos_start_var.set("2")
        self.assertEqual([], renders, msg="连续文本输入不应同步渲染")
        self.assertIsNotNone(app._preview_job)

        self.assertTrue(
            self.wait_until(
                lambda: app.last_preview == [("a.txt", "P_A_S.txt", None)], timeout=2.0
            )
        )
        self.assertEqual(1, len(renders), msg="防抖后只应产生一次有效渲染")
        self.assertEqual(seq_before + 1, app._preview_seq, msg="_preview_seq 应只 +1")

    def test_inplace_update_keeps_tree_item_ids(self):
        self._install_files("a.txt", "b.txt")
        self.app._refresh_preview()
        ids_before = self.app.preview_tree.get_children()

        self.app.prefix_var.set("Q_")
        self.app._refresh_preview()
        ids_after = self.app.preview_tree.get_children()

        self.assertEqual(ids_before, ids_after, msg="行数不变时应原地更新，不重建整表")
        self.assertEqual(
            [("a.txt", "Q_a.txt"), ("b.txt", "Q_b.txt")], self.row_values()
        )

    def test_scroll_position_restored_when_row_count_changes(self):
        app = self.app
        app.files = [self.entry("f%03d.txt" % index) for index in range(30)]
        app._refresh_preview()
        ids = app.preview_tree.get_children()
        self.assertEqual(30, len(ids))

        moveto_calls = []
        original_moveto = app.preview_tree.yview_moveto
        app.preview_tree.yview_moveto = lambda value: (
            moveto_calls.append(value), original_moveto(value)
        )
        app.preview_tree.yview = lambda *args: (0.42, 0.90)

        app.files = [self.entry("g%03d.txt" % index) for index in range(12)]
        app._refresh_preview()
        self.assertEqual(12, len(app.preview_tree.get_children()))
        self.assertTrue(moveto_calls, msg="重建预览后应恢复原滚动位置")
        self.assertAlmostEqual(0.42, moveto_calls[0], places=3)

    def test_clear_files_resets_preview(self):
        self._install_files("a.txt", "b.txt")
        self.app.clear_files()
        self.assertEqual([], self.app.files)
        self.assertEqual("", self.app.status_var.get())
        self.assertEqual(0, len(self.app.preview_tree.get_children()))


# ===========================================================================
# 导入流程（第 2 节 #4 / 第 4 节 #14 #18）
# Import flow (section 2 #4 / section 4 #14 #18)
# ===========================================================================
class ImportFlowTest(GuiTestBase):
    def test_panel_on_main_thread_and_scan_import_async(self):
        directory = tempfile.mkdtemp(prefix="bnr_import_", dir=self.tmp)
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        pathlib.Path(directory, "b.txt").write_text("B", encoding="utf-8")
        pathlib.Path(directory, "a.txt").write_text("A", encoding="utf-8")

        panel_threads = []

        def fake_pick_paths():
            panel_threads.append(threading.get_ident())
            return [directory]

        self.app._pick_paths = fake_pick_paths
        self.app.import_target()

        self.assertEqual(
            [threading.main_thread().ident],
            panel_threads,
            msg="NSOpenPanel/选择面板必须在主线程弹出（第 4 节 #14）",
        )
        self.assertTrue(
            self.pump_until(lambda: len(self.app.files) == 2, timeout=4.0),
            msg="后台扫描完成后主线程未更新 files",
        )
        self.assertEqual(["a.txt", "b.txt"], [entry.name for entry in self.app.files])
        self.assertEqual(2, len(self.app.last_preview))
        self.assertIn("已导入 2 个文件", self.app.status_var.get())

    def test_empty_selection_does_not_change_state(self):
        self.app._pick_paths = lambda: []
        self.app.import_target()
        self.assertEqual([], self.app.files)
        self.assertFalse(self.info.called)
        self.assertFalse(self.error.called)

    def test_finish_import_empty_entries_sets_status(self):
        self.finish_import([])
        self.assertEqual("未导入任何文件", self.app.status_var.get())
        self.assertEqual([], self.app.files)

    def test_finish_import_error_shows_dialog(self):
        self.finish_import([], RuntimeError("boom"))
        self.assertEqual("读取失败", self.app.status_var.get())
        self.assertIn("读取失败", self.message_text(self.error))


# ===========================================================================
# 执行 / 撤销（第 4 节 #1 #2 #4 #5 #12）
# Execute / undo (section 4 #1 #2 #4 #5 #12)
# ===========================================================================
class RenameUndoFlowTest(GuiTestBase):
    def setUp(self):
        super().setUp()
        self.app._reload_from_disk = lambda: None

    def _install(self, *names):
        entries = []
        for index, name in enumerate(names):
            self.touch(name, "content-%d" % index)
            entries.append(self.entry(name))
        self.app.files = entries
        return entries

    def test_do_rename_success_then_undo(self):
        self._install("one.txt", "two.txt")
        self.app.prefix_var.set("N_")
        self.app.do_rename()

        self.assertEqual(["N_one.txt", "N_two.txt"], sorted(os.listdir(self.tmp)))
        self.assertIn("已成功重命名 2 个文件", self.message_text(self.info))
        self.assertEqual(1, len(self.app._undo_stack))

        self.app.do_undo()
        self.assertEqual(["one.txt", "two.txt"], sorted(os.listdir(self.tmp)))
        self.assertIn("已成功恢复 2 个文件", self.message_text(self.info))
        self.assertEqual(0, len(self.app._undo_stack))

    def test_case_only_rename_via_gui(self):
        self._install("a.txt")
        self.app.rep_old_var.set("a")
        self.app.rep_new_var.set("A")
        self.app._refresh_preview()
        self.assertEqual([("a.txt", "A.txt")], self.row_values())
        self.app.do_rename()
        self.assertEqual(["A.txt"], os.listdir(self.tmp))
        self.assertIn("已成功重命名 1 个文件", self.message_text(self.info))

    def test_dup_conflict_blocks_before_any_disk_change(self):
        self._install("a1.txt", "a2.txt")
        self.app.pos_start_var.set("1")
        self.app.pos_end_var.set("2")
        self.app.pos_txt_var.set("same")
        before = sorted(os.listdir(self.tmp))

        with mock.patch.object(self.mod, "execute_renames") as execute_spy:
            self.app.do_rename()

        execute_spy.assert_not_called()
        text = self.message_text(self.error)
        self.assertIn("2 个文件存在命名冲突", text)
        self.assertIn("未改动任何文件", text)
        self.assertEqual(before, sorted(os.listdir(self.tmp)))
        self.assertEqual([], self.app._undo_stack)

    def test_invalid_name_blocks_before_any_disk_change(self):
        self._install("a.txt")
        self.app.prefix_var.set("/")
        self.app._refresh_preview()
        self.app.do_rename()
        text = self.message_text(self.error)
        self.assertIn("文件名不能包含斜杠", text)
        self.assertEqual(["a.txt"], os.listdir(self.tmp))
        self.assertEqual([], self.app._undo_stack)

    def test_execute_failure_reports_error_and_pushes_no_undo(self):
        self._install("a.txt", "b.txt")
        self.app.prefix_var.set("N_")
        with mock.patch.object(
            self.mod, "execute_renames", side_effect=self.mod.RenameError("注入失败")
        ):
            self.app.do_rename()

        text = self.message_text(self.error)
        self.assertIn("重命名失败", text)
        self.assertIn("注入失败", text)
        self.assertEqual(["a.txt", "b.txt"], sorted(os.listdir(self.tmp)))
        self.assertEqual([], self.app._undo_stack)

    def test_undo_reports_restored_and_skipped(self):
        self._install("one.txt", "two.txt")
        self.app.prefix_var.set("U_")
        self.app.do_rename()
        os.remove(os.path.join(self.tmp, "U_two.txt"))

        self.app.do_undo()
        text = self.message_text(self.info)
        self.assertIn("已成功恢复 1 个文件", text)
        self.assertIn("跳过 1 个", text)
        self.assertEqual(["one.txt"], sorted(os.listdir(self.tmp)))

    def test_undo_is_lifo(self):
        self.app._undo_stack = [
            [("/old-1", "/new-1")],
            [("/old-2", "/new-2")],
        ]
        with mock.patch("os.path.exists", return_value=False):
            self.app.do_undo()
        self.assertEqual([[("/old-1", "/new-1")]], self.app._undo_stack)
        self.assertIn("跳过 1 个", self.message_text(self.info))

    def test_undo_stack_caps_at_50_batches(self):
        for index in range(55):
            self.app._push_undo([("/old-%d" % index, "/new-%d" % index)])
        self.assertEqual(50, len(self.app._undo_stack))
        self.assertEqual([("/old-5", "/new-5")], self.app._undo_stack[0])
        self.assertEqual([("/old-54", "/new-54")], self.app._undo_stack[-1])

    def test_undo_on_empty_stack_shows_info(self):
        self.app._undo_stack = []
        self.app.do_undo()
        self.assertIn("没有可撤销的操作", self.message_text(self.info))

    # ---- A：撤销链式改名（BUG-1 最小 UI 复现） ----
    # A: undo chained rename (BUG-1 minimal UI repro)
    def test_undo_chain_rename_restores_both_files_and_contents(self):
        self._install("1.txt")           # content-0 = AAA? 用显式内容覆盖 / content-0 = AAA? override with explicit content
        pathlib.Path(self.tmp, "1.txt").write_text("AAA", encoding="utf-8")
        pathlib.Path(self.tmp, "12.txt").write_text("BBB", encoding="utf-8")
        self.app.files = [self.entry("1.txt"), self.entry("12.txt")]
        self.app.rep_old_var.set("1")
        self.app.rep_new_var.set("12")

        self.app.do_rename()
        self.assertEqual(["12.txt", "122.txt"], sorted(os.listdir(self.tmp)))
        self.assertEqual(
            {"12.txt": "AAA", "122.txt": "BBB"},
            {name: pathlib.Path(self.tmp, name).read_text(encoding="utf-8")
             for name in os.listdir(self.tmp)},
        )

        self.app.do_undo()
        self.assertEqual(["1.txt", "12.txt"], sorted(os.listdir(self.tmp)))
        self.assertEqual(
            {"1.txt": "AAA", "12.txt": "BBB"},
            {name: pathlib.Path(self.tmp, name).read_text(encoding="utf-8")
             for name in os.listdir(self.tmp)},
            msg="链式改名撤销后内容必须完全还原，不得静默丢数据",
        )
        self.assertEqual(0, len(self.app._undo_stack))
        self.assertIn("已成功恢复 2 个文件", self.message_text(self.info))

    # ---- B：撤销互换改名（BUG-1） ----
    # B: undo swapped rename (BUG-1)
    def test_undo_swap_rename_restores_contents(self):
        pathlib.Path(self.tmp, "a.txt").write_text("AAA", encoding="utf-8")
        pathlib.Path(self.tmp, "b.txt").write_text("BBB", encoding="utf-8")
        pairs = self.mod.execute_renames([
            self.mod.PlannedRename(self.path("a.txt"), self.path("b.txt"), "a.txt", "b.txt"),
            self.mod.PlannedRename(self.path("b.txt"), self.path("a.txt"), "b.txt", "a.txt"),
        ])
        self.assertEqual(
            {"a.txt": "BBB", "b.txt": "AAA"},
            {name: pathlib.Path(self.tmp, name).read_text(encoding="utf-8")
             for name in ("a.txt", "b.txt")},
        )

        self.app._push_undo(pairs)
        self.app.files = [self.entry("a.txt"), self.entry("b.txt")]
        self.app.do_undo()
        self.assertEqual(
            {"a.txt": "AAA", "b.txt": "BBB"},
            {name: pathlib.Path(self.tmp, name).read_text(encoding="utf-8")
             for name in ("a.txt", "b.txt")},
            msg="互换改名撤销后内容必须交换回来",
        )
        self.assertEqual(0, len(self.app._undo_stack))

    # ---- E：撤销时旧路径被外部占用 → 拒绝覆盖、报错、保留撤销栈（BUG-9/§6-22） ----
    # E: old path externally occupied at undo -> refuse overwrite, error, keep undo stack
    # (BUG-9/section 6-22)
    def test_undo_refuses_to_overwrite_externally_occupied_old_path(self):
        self._install("one.txt")
        pathlib.Path(self.tmp, "one.txt").write_text("ORIG", encoding="utf-8")
        self.app.prefix_var.set("N_")
        self.app.do_rename()
        self.assertEqual(["N_one.txt"], sorted(os.listdir(self.tmp)))
        self.assertEqual(1, len(self.app._undo_stack))

        # 外部在旧路径新建文件
        # Externally create a file at the old path
        pathlib.Path(self.tmp, "one.txt").write_text("INTRUDER", encoding="utf-8")
        self.app.do_undo()

        text = self.message_text(self.error)
        self.assertIn("撤销未完成", text)
        self.assertIn("未执行", text)
        self.assertIn("目标文件已存在", text)
        self.assertEqual(
            "INTRUDER", pathlib.Path(self.tmp, "one.txt").read_text(encoding="utf-8"),
            msg="不得覆盖外部占用的旧路径文件",
        )
        self.assertEqual(
            "ORIG", pathlib.Path(self.tmp, "N_one.txt").read_text(encoding="utf-8")
        )
        self.assertEqual(1, len(self.app._undo_stack), msg="撤销失败应保留撤销栈以便重试")

    def test_undo_stack_survives_reimport(self):
        self.app._push_undo([("/old", "/new")])
        self.finish_import([self.entry("x.txt")])
        self.assertEqual(1, len(self.app._undo_stack), msg="重新导入不应清空撤销栈")


# ===========================================================================
# 第 4 节 #16：Tk 回调未捕获异常不再静默
# Section 4 #16: uncaught Tk callback exceptions no longer silent
# ===========================================================================
class CallbackExceptionTest(GuiTestBase):
    def test_callback_exception_reports_to_stderr_and_dialog(self):
        buffer = io.StringIO()
        with contextlib.redirect_stderr(buffer):
            self.app._report_callback_exception(
                ValueError, ValueError("boom"), None
            )
        self.assertIn("ValueError", buffer.getvalue())
        self.assertIn("boom", buffer.getvalue())
        text = self.message_text(self.error)
        self.assertIn("程序出错", text)
        self.assertIn("boom", text)

    def test_callback_exception_with_stderr_none_does_not_crash(self):
        """BUG-3：PyInstaller console=False 的 .app 里 sys.stderr 为 None。
        BUG-3: in a PyInstaller console=False .app, sys.stderr is None.
        """
        with mock.patch("sys.stderr", None):
            self.app._report_callback_exception(
                RuntimeError, RuntimeError("boom-in-app"), None
            )
        text = self.message_text(self.error)
        self.assertIn("程序出错", text)
        self.assertIn("RuntimeError", text)
        self.assertIn("boom-in-app", text)
        self.assertFalse(self.app._error_guard)


# ===========================================================================
# §6-26：冲突清单最多列 20 条，并注明剩余数量
# Section 6-26: conflict list shows at most 20 entries, with the remaining count noted
# ===========================================================================
class ConflictDialogLimitTest(GuiTestBase):
    def test_conflict_dialog_lists_20_and_reports_remainder(self):
        files = []
        for index in range(25):
            name = "f%02d.txt" % index
            self.touch(name, str(index))
            files.append(self.entry(name))
        self.app.files = files
        self.app.pos_start_var.set("1")
        self.app.pos_end_var.set("10")
        self.app.pos_txt_var.set("same")

        with mock.patch.object(self.mod, "execute_renames") as execute_spy:
            self.app.do_rename()

        execute_spy.assert_not_called()
        text = self.message_text(self.error)
        self.assertIn("以下 25 个文件存在命名冲突", text)
        self.assertEqual(20, text.count("· "), msg="冲突清单最多列 20 条")
        self.assertIn("…另有 5 个冲突未列出", text)
        self.assertIn("（共 25 个）", text)
        self.assertEqual(25, len(os.listdir(self.tmp)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
