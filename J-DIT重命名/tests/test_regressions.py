"""回归测试：API_CONTRACT.md 第 4 节 15 项「有意的行为改进」的逻辑层断言。

覆盖 1-6 项（大小写改名、两阶段回滚、非法起始数字、非法字符、同批重名预检、
多目录导入改名）以及第 6 节的 16/18/19/20 项。第 7-15 项的 GUI 行为在
test_gui_smoke.py 里断言。
Regression tests: logic-layer asserts for API_CONTRACT.md section 4's 15 intentional behavior
improvements. Covers items 1-6 (case-only rename, two-phase rollback, invalid start number,
illegal characters, same-batch duplicate precheck, multi-directory import rename) plus section 6
items 16/18/19/20. GUI behavior for items 7-15 is asserted in test_gui_smoke.py.
"""

import dataclasses
import os
import pathlib
import shutil
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest import mock

import _support as S


class V1LogicBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.mod = S.load_v1()
        except S.V1NotReady as exc:
            raise unittest.SkipTest(str(exc))

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bnr_reg_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    # --- 小工具 ---
    # --- small helpers ---
    def path(self, name, directory=None):
        return os.path.join(directory or self.tmp, name)

    def touch(self, name, content="", directory=None):
        p = pathlib.Path(self.path(name, directory))
        p.write_text(content, encoding="utf-8")
        return str(p)

    def entry(self, name, directory=None):
        return self.mod.FileEntry(directory or self.tmp, name)

    def entries(self, *names, directory=None):
        return [self.entry(name, directory) for name in names]

    def rule(self, **kwargs):
        return self.mod.NamingRule(**kwargs)

    def snapshot(self):
        return {
            name: pathlib.Path(self.path(name)).read_text(encoding="utf-8")
            for name in os.listdir(self.tmp)
            if os.path.isfile(self.path(name)) and not name.startswith(self.mod.TEMP_PREFIX)
        }


# ===========================================================================
# 第 4 节 #1：仅大小写不同的改名
# Section 4 #1: case-only rename
# ===========================================================================
class CaseOnlyRenameTest(V1LogicBase):
    def test_case_only_rename_is_allowed(self):
        self.touch("a.txt", "hello")
        rule = self.rule(replace_old="a", replace_new="A")
        entries = self.entries("a.txt")

        preview = self.mod.generate_preview(entries, rule, 1)
        self.assertEqual([("a.txt", "A.txt", None)], preview)

        planned, conflicts = self.mod.plan_renames(entries, rule, 1)
        self.assertEqual([], conflicts)
        self.assertEqual(1, len(planned))
        self.assertEqual(self.path("a.txt"), planned[0].src)
        self.assertEqual(self.path("A.txt"), planned[0].dst)

        done = self.mod.execute_renames(planned)
        self.assertEqual([(self.path("a.txt"), self.path("A.txt"))], done)
        self.assertEqual(["A.txt"], os.listdir(self.tmp))
        self.assertEqual(
            "hello", pathlib.Path(self.path("A.txt")).read_text(encoding="utf-8")
        )

    def test_existing_other_file_with_target_name_is_rejected(self):
        self.touch("a.txt", "A")
        self.touch("b.txt", "B")
        rule = self.rule(replace_old="a", replace_new="b")
        entries = self.entries("a.txt")

        preview = self.mod.generate_preview(entries, rule, 1)
        self.assertEqual("exists_on_disk", preview[0][2])

        planned, conflicts = self.mod.plan_renames(entries, rule, 1)
        self.assertEqual([], planned)
        self.assertEqual(1, len(conflicts))
        self.assertEqual("exists_on_disk", conflicts[0].reason)

        with mock.patch("os.rename", wraps=os.rename) as rename_spy:
            self.assertEqual([], self.mod.execute_renames(planned))
        rename_spy.assert_not_called()
        self.assertEqual(["a.txt", "b.txt"], sorted(os.listdir(self.tmp)))


# ===========================================================================
# 第 4 节 #2：两阶段执行 + 失败全部回滚
# Section 4 #2: two-phase execution + full rollback on failure
# ===========================================================================
class TwoPhaseRollbackTest(V1LogicBase):
    def _make_plan(self, count=3):
        for index in range(count):
            self.touch("f%d.txt" % index, "content-%d" % index)
        entries = self.entries(*["f%d.txt" % index for index in range(count)])
        planned, conflicts = self.mod.plan_renames(entries, self.rule(prefix="N_"), 1)
        self.assertEqual([], conflicts)
        self.assertEqual(count, len(planned))
        return planned

    @staticmethod
    def _flaky_rename(fail_at, real_rename):
        state = {"calls": 0}

        def flaky(src, dst):
            state["calls"] += 1
            if state["calls"] == fail_at:
                raise OSError("injected failure at call %d" % fail_at)
            return real_rename(src, dst)

        return flaky, state

    def test_failure_in_finalize_phase_rolls_back_everything(self):
        planned = self._make_plan(3)
        before = self.snapshot()
        real_rename = os.rename
        flaky, state = self._flaky_rename(5, real_rename)  # #4 已落最终名，#5 失败 / #4 already at final name, #5 fails

        with mock.patch("os.rename", side_effect=flaky):
            with self.assertRaises(self.mod.RenameError) as ctx:
                self.mod.execute_renames(planned)

        self.assertEqual([], ctx.exception.rollback_errors)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(sorted(before), sorted(os.listdir(self.tmp)))
        # 不再断言精确 rename 调用次数：BUG-2 修复后 _rollback 自身改为两阶段
        # （先把内容统一搬到新临时名再逐个搬回），调用次数会随实现变化。
        # No longer assert exact rename call counts: after the BUG-2 fix, _rollback itself is
        # two-phase (move contents to fresh temp names, then move each back), so counts vary with
        # implementation.
        self.assertGreaterEqual(state["calls"], 7)
        for name in os.listdir(self.tmp):
            self.assertFalse(
                name.startswith(self.mod.TEMP_PREFIX), msg="回滚后残留临时文件：%s" % name
            )

    def test_failure_in_temp_phase_rolls_back(self):
        planned = self._make_plan(2)
        before = self.snapshot()
        real_rename = os.rename
        flaky, _state = self._flaky_rename(2, real_rename)

        with mock.patch("os.rename", side_effect=flaky):
            with self.assertRaises(self.mod.RenameError):
                self.mod.execute_renames(planned)

        self.assertEqual(before, self.snapshot())
        self.assertEqual(sorted(before), sorted(os.listdir(self.tmp)))

    def test_failure_reports_rollback_state_in_message(self):
        planned = self._make_plan(2)
        real_rename = os.rename
        flaky, _state = self._flaky_rename(3, real_rename)
        with mock.patch("os.rename", side_effect=flaky):
            with self.assertRaises(self.mod.RenameError) as ctx:
                self.mod.execute_renames(planned)
        message = str(ctx.exception)
        # BUG-2/§6-23：有失败风险时不得声称「已全部回滚」，文案必须如实。
        # BUG-2/section 6-23: when failure is possible, never claim 'fully rolled back'; wording
        # must be truthful.
        self.assertIn("批量重命名失败", message)
        self.assertTrue(
            "已恢复全部文件原名" in message or "未能还原" in message,
            msg="回滚文案必须如实描述是否全部还原，实际：%r" % message,
        )
        self.assertIn("原因：", message)
        self.assertIn("injected failure", message)

    def test_success_returns_completed_pairs(self):
        planned = self._make_plan(2)
        done = self.mod.execute_renames(planned)
        self.assertEqual(
            [(self.path("f0.txt"), self.path("N_f0.txt")),
             (self.path("f1.txt"), self.path("N_f1.txt"))],
            done,
        )
        self.assertEqual(["N_f0.txt", "N_f1.txt"], sorted(os.listdir(self.tmp)))

    def test_empty_plan_is_noop(self):
        self.assertEqual([], self.mod.execute_renames([]))

    def test_swap_two_files_content_preserved(self):
        self.touch("a.txt", "AAA")
        self.touch("b.txt", "BBB")
        planned = [
            self.mod.PlannedRename(self.path("a.txt"), self.path("b.txt"), "a.txt", "b.txt"),
            self.mod.PlannedRename(self.path("b.txt"), self.path("a.txt"), "b.txt", "a.txt"),
        ]
        done = self.mod.execute_renames(planned)
        self.assertEqual(2, len(done))
        self.assertEqual("BBB", pathlib.Path(self.path("a.txt")).read_text(encoding="utf-8"))
        self.assertEqual("AAA", pathlib.Path(self.path("b.txt")).read_text(encoding="utf-8"))

    def test_chain_a_to_b_to_c(self):
        self.touch("a.txt", "AAA")
        self.touch("b.txt", "BBB")
        planned = [
            self.mod.PlannedRename(self.path("a.txt"), self.path("b.txt"), "a.txt", "b.txt"),
            self.mod.PlannedRename(self.path("b.txt"), self.path("c.txt"), "b.txt", "c.txt"),
        ]
        self.mod.execute_renames(planned)
        self.assertEqual(["b.txt", "c.txt"], sorted(os.listdir(self.tmp)))
        self.assertEqual("AAA", pathlib.Path(self.path("b.txt")).read_text(encoding="utf-8"))
        self.assertEqual("BBB", pathlib.Path(self.path("c.txt")).read_text(encoding="utf-8"))

    # ---- #19：执行前二次校验 -------------------------------------------
    # #19: pre-execution second validation
    def test_precheck_missing_source_aborts_without_changes(self):
        planned = self._make_plan(2)
        os.remove(self.path("f0.txt"))
        with self.assertRaises(self.mod.RenameError) as ctx:
            self.mod.execute_renames(planned)
        self.assertIn("源文件已不存在", str(ctx.exception))
        self.assertIn("f1.txt", os.listdir(self.tmp))

    def test_precheck_occupied_target_aborts_without_changes(self):
        planned = self._make_plan(2)
        self.touch("N_f0.txt", "intruder")
        with self.assertRaises(self.mod.RenameError) as ctx:
            self.mod.execute_renames(planned)
        self.assertIn("目标文件已存在", str(ctx.exception))
        self.assertIn("f0.txt", os.listdir(self.tmp))
        self.assertIn("f1.txt", os.listdir(self.tmp))


# ===========================================================================
# 第 3 节接口语义：generate_preview 长度 == entries；plan 排除未变化文件
# Section 3 interface semantics: generate_preview length == entries; plan excludes unchanged files
# ===========================================================================
class PreviewPlanContractTest(V1LogicBase):
    def test_preview_length_matches_entries_and_plan_excludes_unchanged(self):
        self.touch("a.txt", "A")
        self.touch("b.txt", "B")
        entries = self.entries("a.txt", "b.txt")
        # 只有 b.txt 命中插入目标，a.txt 保持原名。
        # Only b.txt hits the insert target; a.txt keeps its name.
        rule = self.rule(insert_text="I", insert_target="b")

        preview = self.mod.generate_preview(entries, rule, 1)
        self.assertEqual(2, len(preview), msg="preview 长度必须等于 entries 数量")
        self.assertEqual([("a.txt", "a.txt", None), ("b.txt", "Ib.txt", None)], preview)

        planned, conflicts = self.mod.plan_renames(entries, rule, 1)
        self.assertEqual([], conflicts)
        self.assertEqual(["b.txt"], [item.src_name for item in planned],
                         msg="未变化的文件不应进入 PlannedRename")


# ===========================================================================
# 第 4 节 #3：起始数字非法输入 → 按 1 处理，不抛异常
# Section 4 #3: invalid start-number input -> treat as 1, no exception
# ===========================================================================
class CounterParsingTest(V1LogicBase):
    def test_parse_counter_matrix(self):
        cases = {
            "": 1,
            "   ": 1,
            "abc": 1,
            "1.5": 1,
            "12abc": 1,
            None: 1,
            "1": 1,
            " 7 ": 7,
            "-5": -5,
            "+2": 2,
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(expected, self.mod.parse_counter(raw))

    def test_counter_is_valid(self):
        valid = [("", True), ("   ", True), ("1", True), ("-3", True), ("abc", False), ("1.5", False)]
        for raw, expected in valid:
            with self.subTest(raw=raw):
                self.assertEqual(expected, self.mod.counter_is_valid(raw))

    def test_generate_preview_with_invalid_raw_counter_uses_one(self):
        entries = self.entries("a.txt", "b.txt")
        rule = self.rule(prefix="{n}_", count_prefix=True)
        start = self.mod.parse_counter("这不是数字")  # 不抛异常，得到 1 / no exception, gets 1
        self.assertEqual(1, start)
        preview = self.mod.generate_preview(entries, rule, start)
        self.assertEqual(
            [("a.txt", "1_a.txt", None), ("b.txt", "2_b.txt", None)], preview
        )
        planned, conflicts = self.mod.plan_renames(entries, rule, start)
        self.assertEqual([], conflicts)
        self.assertEqual(["1_a.txt", "2_b.txt"], [item.dst_name for item in planned])

    def test_counter_increments_even_for_unchanged_files(self):
        entries = self.entries("a.txt", "b.txt")
        # 只有 b.txt 命中插入目标 b；a.txt 不变，但也要消耗计数器。
        # Only b.txt hits insert target b; a.txt unchanged but still consumes the counter.
        rule = self.rule(insert_text="{n}", insert_target="b", count_insert=True)
        preview = self.mod.generate_preview(entries, rule, 7)
        self.assertEqual(
            [("a.txt", "a.txt", None), ("b.txt", "8b.txt", None)], preview
        )


# ===========================================================================
# 第 4 节 #4：目标名含 / : NUL 等非法字符 → 执行前统一校验
# Section 4 #4: target names with illegal chars (/ : NUL etc.) -> unified pre-execution validation
# ===========================================================================
class InvalidTargetNameTest(V1LogicBase):
    def test_validate_target_name_matrix(self):
        invalid = {
            "": "文件名不能为空",
            "/": "文件名不能包含斜杠 /",
            "a/b.txt": "文件名不能包含斜杠 /",
            "a:b.txt": "文件名不能包含冒号 :",
            ":": "文件名不能包含冒号 :",
            "a\x00b": "文件名不能包含空字符",
            ".": "文件名不能是 . 或 ..",
            "..": "文件名不能是 . 或 ..",
        }
        for name, expected in invalid.items():
            with self.subTest(name=name):
                self.assertEqual(expected, self.mod.validate_target_name(name))

        for name in ("a.txt", "中文 空格.txt", ".bashrc", "🎉 party.png", "x" * 251 + ".txt"):
            with self.subTest(name=name):
                self.assertIsNone(self.mod.validate_target_name(name))

        too_long = "x" * 260
        self.assertIsNotNone(self.mod.validate_target_name(too_long))

    def test_preview_and_plan_flag_slash_as_invalid_name(self):
        self.touch("a.txt")
        entries = self.entries("a.txt")
        rule = self.rule(prefix="/")
        preview = self.mod.generate_preview(entries, rule, 1)
        self.assertEqual("invalid_name", preview[0][2])
        planned, conflicts = self.mod.plan_renames(entries, rule, 1)
        self.assertEqual([], planned)
        self.assertEqual(["invalid_name"], [c.reason for c in conflicts])

    def test_preview_and_plan_flag_colon_as_invalid_name(self):
        self.touch("a1.txt")
        entries = self.entries("a1.txt")
        rule = self.rule(replace_old="a", replace_new=":")
        planned, conflicts = self.mod.plan_renames(entries, rule, 1)
        self.assertEqual([], planned)
        self.assertEqual("invalid_name", conflicts[0].reason)
        self.assertEqual(":1.txt", conflicts[0].new_name)

    def test_empty_name_is_invalid(self):
        self.touch("a")
        entries = self.entries("a")
        rule = self.rule(replace_old="a", replace_new="")
        planned, conflicts = self.mod.plan_renames(entries, rule, 1)
        self.assertEqual([], planned)
        self.assertEqual("invalid_name", conflicts[0].reason)
        self.assertEqual("", conflicts[0].new_name)


# ===========================================================================
# 第 4 节 #5：同批目标重名 → 执行前一次列清，磁盘零改动
# Section 4 #5: same-batch duplicate targets -> listed once before execution, zero disk changes
# ===========================================================================
class DuplicateTargetTest(V1LogicBase):
    def _dup_entries(self):
        self.touch("a1.txt", "1")
        self.touch("a2.txt", "2")
        entries = self.entries("a1.txt", "a2.txt")
        rule = self.rule(pos_start="1", pos_end="2", pos_text="same")
        return entries, rule

    def test_preview_and_plan_detect_dup_target(self):
        entries, rule = self._dup_entries()
        preview = self.mod.generate_preview(entries, rule, 1)
        self.assertEqual(
            [("a1.txt", "same.txt", "dup_target"), ("a2.txt", "same.txt", "dup_target")],
            preview,
        )
        planned, conflicts = self.mod.plan_renames(entries, rule, 1)
        self.assertEqual([], planned)
        self.assertEqual(2, len(conflicts))
        self.assertEqual({"dup_target"}, {conflict.reason for conflict in conflicts})

    def test_no_rename_called_when_conflicts_exist(self):
        entries, rule = self._dup_entries()
        planned, _conflicts = self.mod.plan_renames(entries, rule, 1)
        self.assertEqual([], planned)
        with mock.patch("os.rename", wraps=os.rename) as rename_spy:
            self.mod.execute_renames(planned)
        rename_spy.assert_not_called()
        self.assertEqual(["a1.txt", "a2.txt"], sorted(os.listdir(self.tmp)))


# ===========================================================================
# 第 4 节 #6：多目录导入 → 每个文件在自己的目录内改名
# Section 4 #6: multi-directory import -> each file renamed inside its own directory
# ===========================================================================
class MultiDirectoryTest(V1LogicBase):
    def setUp(self):
        super().setUp()
        self.dir_a = tempfile.mkdtemp(prefix="bnr_dir_a_", dir=self.tmp)
        self.dir_b = tempfile.mkdtemp(prefix="bnr_dir_b_", dir=self.tmp)
        self.addCleanup(shutil.rmtree, self.dir_a, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.dir_b, ignore_errors=True)

    def test_collect_entries_keeps_each_directory_and_sorts(self):
        self.touch("b.txt", directory=self.dir_a)
        self.touch("a.txt", directory=self.dir_a)
        self.touch("c.txt", directory=self.dir_b)
        pathlib.Path(self.dir_a, "sub").mkdir()
        selected = [self.dir_a, self.dir_b, self.path("a.txt", self.dir_a)]
        entries = self.mod.App._collect_entries(selected)

        # BUG-7：导入目录用 realpath 归一（/var vs /private/var、软链目录），
        # 因此 entry.directory 是 realpath 后的绝对路径。
        # BUG-7: import directories normalized with realpath (/var vs /private/var, symlinked
        # dirs), so entry.directory is the post-realpath absolute path.
        real_a = os.path.realpath(os.path.abspath(self.dir_a))
        real_b = os.path.realpath(os.path.abspath(self.dir_b))
        self.assertEqual(
            [
                self.mod.FileEntry(real_a, "a.txt"),
                self.mod.FileEntry(real_a, "b.txt"),
                self.mod.FileEntry(real_b, "c.txt"),
            ],
            entries,
            msg="多目录导入应各记录自己的目录（realpath 归一）、目录内按名字排序、不包含子目录",
        )

    def test_collect_entries_dedupes_repeated_selection(self):
        self.touch("a.txt", directory=self.dir_a)
        self.touch("b.txt", directory=self.dir_a)
        entries = self.mod.App._collect_entries(
            [self.dir_a, self.dir_a, self.path("a.txt", self.dir_a)]
        )
        self.assertEqual(["a.txt", "b.txt"], [entry.name for entry in entries])

    def test_same_filename_in_different_directories_is_not_a_conflict(self):
        self.touch("same.txt", "A", directory=self.dir_a)
        self.touch("same.txt", "B", directory=self.dir_b)
        entries = [
            self.entry("same.txt", self.dir_a),
            self.entry("same.txt", self.dir_b),
        ]
        rule = self.rule(prefix="P_")
        planned, conflicts = self.mod.plan_renames(entries, rule, 1)
        self.assertEqual([], conflicts, "不同目录的同名文件不应被判为重名")
        self.assertEqual(2, len(planned))
        self.assertEqual(
            {self.path("P_same.txt", self.dir_a), self.path("P_same.txt", self.dir_b)},
            {item.dst for item in planned},
        )

        self.mod.execute_renames(planned)
        self.assertEqual(["P_same.txt"], os.listdir(self.dir_a))
        self.assertEqual(["P_same.txt"], os.listdir(self.dir_b))
        self.assertEqual(
            "A",
            pathlib.Path(self.path("P_same.txt", self.dir_a)).read_text(encoding="utf-8"),
        )
        self.assertEqual(
            "B",
            pathlib.Path(self.path("P_same.txt", self.dir_b)).read_text(encoding="utf-8"),
        )


# ===========================================================================
# 第 4 节 #20：大小写敏感性只读探测（不落探针文件、带缓存）
# Section 4 #20: case-sensitivity read-only probe (no probe file written, cached)
# ===========================================================================
class CaseSensitivityProbeTest(V1LogicBase):
    def test_probe_matches_volume_semantics_without_writing_files(self):
        before = sorted(os.listdir(self.tmp))
        expected = S.volume_is_case_insensitive(self.tmp)  # 测试侧自建/删除探针 / test side creates/deletes its own probe
        actual = self.mod._is_case_insensitive(self.tmp)
        self.assertEqual(expected, actual, msg="v1 大小写敏感性探测结果与卷实际语义不符")
        self.assertEqual(before, sorted(os.listdir(self.tmp)), msg="探测不应留下文件")
        self.assertIn(self.tmp, self.mod._CASE_CACHE, "探测结果应被缓存")
        self.assertEqual(actual, self.mod._is_case_insensitive(self.tmp))


# ===========================================================================
# 第 6 节 #21（P3 竞态回归）：后台扫描进行中 clear_files 必须作废旧结果
# Section 6 #21 (P3 race regression): clear_files during a background scan must void the old
# result
# ===========================================================================
class ClearDuringImportRaceTest(V1LogicBase):
    """导入扫描进行中点「清空」：旧扫描结果不得回填（GUI 层行为，隐藏 Tk 根窗口）。
    Clear clicked mid import-scan: old scan results must not backfill (GUI behavior, hidden Tk
    root).
    """

    def setUp(self):
        super().setUp()
        self._root = tk.Tk()
        self._root.withdraw()
        self._app = self.mod.create_app(self._root)
        self.addCleanup(self._cleanup_app)
        self._root.update_idletasks()
        self._dir = tempfile.mkdtemp(prefix="bnr_scan_", dir=self.tmp)
        pathlib.Path(self._dir, "a.txt").write_text("A", encoding="utf-8")

    def _cleanup_app(self):
        try:
            self._app.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            self._root.destroy()
        except tk.TclError:
            pass

    def pump_until(self, predicate, timeout=4.0):
        state = {"ok": False}
        deadline = time.monotonic() + timeout

        def check():
            if predicate():
                state["ok"] = True
                self._root.quit()
            elif time.monotonic() > deadline:
                self._root.quit()
            else:
                self._root.after(20, check)

        self._root.after(20, check)
        safety = self._root.after(int(timeout * 1000) + 500, self._root.quit)
        self._root.mainloop()
        try:
            self._root.after_cancel(safety)
        except tk.TclError:
            pass
        return state["ok"]

    def _instrument_slow_scan(self):
        """让后台扫描变慢，并记录「旧结果回到主线程」的完成信号。
        Slow the background scan and record the 'old result back on main thread' completion
        signal.
        """
        real_collect = self._app._collect_entries
        real_finish = self._app._finish_import
        scan_started = threading.Event()
        finished = threading.Event()

        def slow_collect(paths):
            scan_started.set()
            time.sleep(0.3)  # 保证主线程能先点「清空」 / ensure the main thread can click Clear first
            return real_collect(paths)

        def spy_finish(entries, error, seq):
            try:
                return real_finish(entries, error, seq)
            finally:
                finished.set()

        self._app._collect_entries = slow_collect
        self._app._finish_import = spy_finish
        self._app._pick_paths = lambda: [self._dir]
        return scan_started, finished

    def test_clear_during_scan_discards_stale_result(self):
        scan_started, finished = self._instrument_slow_scan()
        self._app.import_target()
        self.assertTrue(scan_started.wait(2.0), msg="后台扫描未启动")

        self._app.clear_files()
        self.assertTrue(
            self.pump_until(finished.is_set, timeout=3.0),
            msg="旧的扫描结果未回到主线程（事件循环超时）",
        )
        # 旧结果被丢弃后，再做几轮事件循环确认不会「延迟回填」。
        # After the old result is dropped, run several more event loops to confirm no delayed
        # backfill.
        for _ in range(5):
            self._root.update()
            time.sleep(0.02)

        self.assertEqual([], self._app.files, msg="清空后旧扫描结果又回填了 files")
        self.assertEqual("", self._app.status_var.get(), msg="清空后状态栏应保持为空")
        self.assertFalse(self._app._busy, msg="_busy 应为 False")
        self.assertEqual(0, len(self._app.preview_tree.get_children()))

    def test_scan_result_applied_when_not_cleared(self):
        scan_started, finished = self._instrument_slow_scan()
        self._app.import_target()
        self.assertTrue(scan_started.wait(2.0), msg="后台扫描未启动")
        self.assertTrue(
            self.pump_until(finished.is_set, timeout=3.0),
            msg="扫描结果未回到主线程（事件循环超时）",
        )

        self.assertEqual(["a.txt"], [entry.name for entry in self._app.files])
        self.assertIn("已导入 1 个文件", self._app.status_var.get())
        self.assertFalse(self._app._busy)


# ===========================================================================
# 第二批 reviewer must-fix 回归（BUG-2 / BUG-6 / BUG-7 / BUG-8 / §6-20）
# Second-round reviewer must-fix regressions (BUG-2 / BUG-6 / BUG-7 / BUG-8 / section 6-20)
# ===========================================================================
class ReviewerMustFixLogicTest(V1LogicBase):
    def _contents(self):
        return {
            name: pathlib.Path(self.tmp, name).read_text(encoding="utf-8")
            for name in os.listdir(self.tmp)
            if not name.startswith(self.mod.TEMP_PREFIX)
            and os.path.isfile(self.path(name))
        }

    def _assert_no_temp_leftovers(self):
        leftovers = [
            name for name in os.listdir(self.tmp)
            if name.startswith(self.mod.TEMP_PREFIX)
        ]
        self.assertEqual([], leftovers, msg="不应残留临时文件：%r" % leftovers)

    # ---- C：互换 + 第三个目标失败 → 回滚必须无损（BUG-2） ----
    # C: swap + third target fails -> rollback must be lossless (BUG-2)
    def test_rollback_of_swap_plus_third_failure_is_lossless(self):
        self.touch("a.txt", "AAA")
        self.touch("b.txt", "BBB")
        self.touch("x.txt", "XXX")
        planned = [
            self.mod.PlannedRename(self.path("a.txt"), self.path("b.txt"), "a.txt", "b.txt"),
            self.mod.PlannedRename(self.path("b.txt"), self.path("a.txt"), "b.txt", "a.txt"),
            self.mod.PlannedRename(self.path("x.txt"), self.path("bad.txt"), "x.txt", "bad.txt"),
        ]
        real_rename = os.rename
        state = {"calls": 0}

        def flaky(src, dst):
            state["calls"] += 1
            if state["calls"] == 6:
                raise OSError("injected failure at call 6")
            return real_rename(src, dst)

        with mock.patch("os.rename", side_effect=flaky):
            with self.assertRaises(self.mod.RenameError) as ctx:
                self.mod.execute_renames(planned)

        self.assertEqual([], ctx.exception.rollback_errors)
        self.assertEqual(
            {"a.txt": "AAA", "b.txt": "BBB", "x.txt": "XXX"}, self._contents()
        )
        self.assertEqual(3, len(os.listdir(self.tmp)))
        self._assert_no_temp_leftovers()

        message = str(ctx.exception)
        self.assertIn("批量重命名失败", message)
        self.assertTrue(
            "已恢复全部文件原名" in message or "未能还原" in message,
            msg="回滚文案必须如实，实际：%r" % message,
        )
        self.assertIn("原因：", message)

    # ---- F：同一目录两种拼写 realpath 归一 + 重名检测（BUG-7） ----
    # F: two spellings of one directory realpath-normalized + duplicate detection (BUG-7)
    def test_realpath_normalizes_two_spellings_of_same_directory(self):
        directory = tempfile.mkdtemp(prefix="bnr_alias_", dir=self.tmp)
        self.addCleanup(shutil.rmtree, directory, ignore_errors=True)
        pathlib.Path(directory, "a1.txt").write_text("1", encoding="utf-8")
        pathlib.Path(directory, "a2.txt").write_text("2", encoding="utf-8")

        alias = os.path.realpath(directory)
        if alias == os.path.abspath(directory):
            self.skipTest("当前卷无法构造同一目录的两种拼写（无 /var→/private/var 等别名）")

        entries = self.mod.App._collect_entries([directory, alias])
        self.assertEqual(2, len(entries), msg="同一目录两种拼写应去重为 2 个文件")
        self.assertEqual({alias}, {entry.directory for entry in entries})

        # 归一后同组，同批重名检测必须生效
        # Same group after normalization; same-batch duplicate detection must fire.
        rule = self.rule(pos_start="1", pos_end="2", pos_text="same")
        planned, conflicts = self.mod.plan_renames(entries, rule, 1)
        self.assertEqual([], planned)
        self.assertEqual(2, len(conflicts))
        self.assertEqual({"dup_target"}, {conflict.reason for conflict in conflicts})

    # ---- G：断链软链也算目标已存在（BUG-6） ----
    # G: broken symlink also counts as target-exists (BUG-6)
    def test_broken_symlink_target_counts_as_exists_on_disk(self):
        self.touch("a.txt", "A")
        link = self.path("b.txt")
        os.symlink("/nonexistent/target-for-broken-link", link)
        self.assertTrue(os.path.lexists(link))
        self.assertFalse(os.path.exists(link), msg="断链软链 exists() 应为 False，lexists() 为 True")

        rule = self.rule(replace_old="a", replace_new="b")
        entries = self.entries("a.txt")
        preview = self.mod.generate_preview(entries, rule, 1)
        self.assertEqual("exists_on_disk", preview[0][2])
        planned, conflicts = self.mod.plan_renames(entries, rule, 1)
        self.assertEqual([], planned)
        self.assertEqual("exists_on_disk", conflicts[0].reason)
        self.assertEqual(["a.txt", "b.txt"], sorted(os.listdir(self.tmp)))

    # ---- H：NUL 目标名触发 ValueError → 包成 RenameError 且全量回滚（BUG-8） ----
    # H: NUL target name raises ValueError -> wrapped as RenameError with full rollback (BUG-8)
    def test_nul_target_raises_rename_error_and_rolls_back_all(self):
        self.touch("a.txt", "A")
        self.touch("b.txt", "B")
        bad_dst = self.path("bad") + "\x00.txt"
        planned = [
            self.mod.PlannedRename(self.path("a.txt"), self.path("N_a.txt"), "a.txt", "N_a.txt"),
            self.mod.PlannedRename(self.path("b.txt"), bad_dst, "b.txt", "bad<NUL>.txt"),
        ]
        with self.assertRaises(self.mod.RenameError) as ctx:
            self.mod.execute_renames(planned)

        self.assertEqual([], ctx.exception.rollback_errors)
        self.assertEqual({"a.txt": "A", "b.txt": "B"}, self._contents())
        self._assert_no_temp_leftovers()
        message = str(ctx.exception)
        self.assertIn("批量重命名失败", message)
        self.assertIn("原因：", message)

    # ---- J：_flip_ascii_case 只翻转 ASCII，避免 ß→SS 长度变化（§6-20） ----
    # J: _flip_ascii_case flips ASCII only, avoiding ß->SS length change (section 6-20)
    def test_flip_ascii_case_only_touches_ascii_letters(self):
        # §6-20 明确「只翻转 ASCII 字母」：Ä/Ö/Ü/ß 等非 ASCII 字符一律原样保留。
        # Section 6-20 mandates ASCII letters only: non-ASCII like Ä/Ö/Ü/ß kept verbatim.
        self.assertEqual("ßÄA", self.mod._flip_ascii_case("ßÄa"))
        self.assertEqual("AbC", self.mod._flip_ascii_case("aBc"))
        self.assertEqual("12_-.", self.mod._flip_ascii_case("12_-."))
        self.assertEqual("ÄÖÜ", self.mod._flip_ascii_case("ÄÖÜ"))
        self.assertEqual("ß", self.mod._flip_ascii_case("ß"))
        # 反例：str.swapcase() 会把 ß 变成 SS，长度变化会伪造出不存在的候选路径。
        # Counterexample: str.swapcase() turns ß into SS; the length change would fabricate a
        # nonexistent candidate path.
        self.assertNotEqual(len(self.mod._flip_ascii_case("ß")), len("ß".swapcase()))


# ===========================================================================
# §6-27：「启用计数」总开关只发生在 GUI 规则快照层，纯函数口径不变
# Section 6-27: enable-count master switch lives only in the GUI rule-snapshot layer;
# pure-function basis unchanged
# ===========================================================================
class MasterSwitchPureLayerTest(V1LogicBase):
    def test_pure_layer_unchanged_by_master_switch(self):
        """NamingRule 无 enable 字段；纯函数 generate_new_name 仍按 v0 语义工作。

        因此 v0 vs v1 的差分测试仍然有效（gating 只在 App._rule() 取快照时发生）。
        NamingRule has no enable field; pure generate_new_name still follows v0 semantics. So
        v0-vs-v1 differential tests stay valid (gating happens only when App._rule() snapshots).
        """
        rule = self.mod.NamingRule(prefix="{n}_", count_prefix=True)
        self.assertEqual("5_a.txt", self.mod.generate_new_name("a.txt", 5, rule))

        field_names = {field.name for field in dataclasses.fields(self.mod.NamingRule)}
        self.assertNotIn(
            "enable_count", field_names,
            msg="NamingRule 不应包含 enable_count：总开关属于 GUI 层，不进纯逻辑",
        )
        # 未勾「应用计数」时即使是 GUI 层也必须是字面量（纯函数本来如此）
        # Without apply-count checked, even the GUI layer must keep the literal (the pure function
        # already does).
        rule_off = self.mod.NamingRule(prefix="{n}_", count_prefix=False)
        self.assertEqual("{n}_a.txt", self.mod.generate_new_name("a.txt", 5, rule_off))


if __name__ == "__main__":
    unittest.main(verbosity=2)
