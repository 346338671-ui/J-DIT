"""v0 reference 行为快照（不依赖 v1）。

目的：证明「从 original/批量重命名.v0.py 用 AST 单独提取 _generate_new_name」
得到的 reference 与用户原始程序的行为一致（手工推导的期望值），这样差分测试的
基准才可信。本文件在 v1 尚未落地时即可全绿。
v0 reference behavior snapshot (independent of v1). Purpose: prove the reference extracted by
AST from the v0 snapshot matches the user's original program (hand-derived expectations), so the
differential baseline is trustworthy. This file goes fully green before v1 lands.
"""

import unittest

import _support as S


class V0ReferenceSnapshot(unittest.TestCase):
    """把 v0 的怪癖逐条钉死（期望值均为人工按 v0 源码推导）。
    Pin every v0 quirk (expectations hand-derived from v0 source).
    """

    def assertV0(self, filename, counter, expected, **case_overrides):
        case = S.make_case(**case_overrides)
        actual = S.v0_generate(case, filename, counter)
        self.assertEqual(
            expected,
            actual,
            msg=(
                "v0 reference 行为与手工推导不符\n"
                f"  {S.describe_case(case, filename, counter)}\n"
                f"  期望: {expected!r}\n  实际: {actual!r}"
            ),
        )

    # ---- 基础 / 空规则 ---------------------------------------------------
    # Basics / empty rules
    def test_no_rule_is_identity(self):
        self.assertV0("a.txt", 1, "a.txt")
        self.assertV0("IMG_0001.JPG", 42, "IMG_0001.JPG")
        self.assertV0("无扩展名", 1, "无扩展名")

    def test_extension_is_preserved_and_split_by_splitext(self):
        self.assertV0("a.tar.gz", 1, "Pa.tar.gz", prefix="P")
        self.assertV0(".bashrc", 1, "P.bashrc", prefix="P")
        self.assertV0("Makefile", 1, "PMakefile", prefix="P")
        self.assertV0("a.", 1, "Pa.", prefix="P")
        self.assertV0("a.b.c", 1, "Pa.b.c", prefix="P")

    # ---- 文本先 strip；空串/纯空白 = 不启用 ------------------------------
    # Text stripped first; empty/whitespace-only = disabled
    def test_prefix_and_suffix_are_stripped(self):
        self.assertV0("a.txt", 1, "Pa.txt", prefix="  P  ")
        self.assertV0("a.txt", 1, "a_s.txt", suffix="  _s ")
        self.assertV0("a.txt", 1, "P_a_s.txt", prefix=" P_ ", suffix=" _s ")

    def test_whitespace_only_text_is_disabled(self):
        self.assertV0("a.txt", 1, "a.txt", prefix="   ", suffix="\t")
        self.assertV0("a.txt", 1, "a.txt", insert_text="  ", insert_target="a")
        self.assertV0("a.txt", 1, "a.txt", replace_old="   ", replace_new="X")
        self.assertV0("a.txt", 1, "a.txt", pos_text="   ", pos_start="1", pos_end="2")

    # ---- {n} 语义：只看各「应用计数」，与「启用计数」无关 -------------------
    # {n} semantics: only per-rule apply-count matters, enable-count irrelevant
    def test_count_placeholder_only_when_row_count_checked(self):
        # 未勾选「应用计数」：{n} 原样保留，即使勾选了「启用计数」。
        # Apply-count unchecked: {n} kept verbatim, even with enable-count checked.
        self.assertV0(
            "a.txt", 7, "{n}_a.txt", prefix="{n}_", enable_count=True
        )
        self.assertV0(
            "a.txt", 7, "a_{n}.txt", suffix="_{n}", enable_count=True
        )
        # 勾选「应用计数」：替换，即使「启用计数」没勾。
        # Apply-count checked: substituted, even with enable-count unchecked.
        self.assertV0(
            "a.txt", 7, "7_a.txt", prefix="{n}_", count_prefix=True, enable_count=False
        )
        self.assertV0(
            "a.txt", 3, "a3.txt", suffix="{n}", count_suffix=True, enable_count=False
        )

    def test_count_placeholder_per_rule(self):
        self.assertV0(
            "a.txt", 9, "9.txt", replace_old="a", replace_new="{n}", count_replace=True
        )
        self.assertV0(
            "a.txt", 9, "{n}.txt", replace_old="a", replace_new="{n}", count_replace=False
        )
        self.assertV0(
            "abcdef.txt",
            5,
            "5bcdef.txt",
            pos_start="1",
            pos_end="1",
            pos_text="{n}",
            count_pos=True,
        )
        self.assertV0(
            "abcdef.txt",
            5,
            "{n}bcdef.txt",
            pos_start="1",
            pos_end="1",
            pos_text="{n}",
            count_pos=False,
        )
        self.assertV0(
            "banana.txt",
            4,
            "b4n4n4.txt",
            replace_old="a",
            replace_new="{n}",
            count_replace=True,
        )

    def test_counter_may_be_zero_or_negative(self):
        self.assertV0("a.txt", 0, "0_a.txt", prefix="{n}_", count_prefix=True)
        self.assertV0("a.txt", -3, "-3_a.txt", prefix="{n}_", count_prefix=True)

    # ---- 插入：取第一处；之前/之后；目标为空则跳过 ------------------------
    # Insert: first occurrence; before/after; empty target skipped
    def test_insert_before_first_occurrence(self):
        self.assertV0("report.txt", 1, "rXeport.txt", insert_text="X", insert_target="e")
        self.assertV0(
            "banana.txt", 1, "bXanana.txt", insert_text="X", insert_target="a"
        )

    def test_insert_after_first_occurrence(self):
        self.assertV0(
            "report.txt", 1, "reXport.txt",
            insert_text="X", insert_target="e", insert_after=True,
        )
        self.assertV0(
            "a.tar.gz", 1, "a.tarX.gz",
            insert_text="X", insert_target="ar", insert_after=True,
        )

    def test_insert_target_missing_or_empty_is_skipped(self):
        self.assertV0("a.txt", 1, "a.txt", insert_text="X", insert_target="zzz")
        self.assertV0("a.txt", 1, "a.txt", insert_text="X", insert_target="   ")

    def test_insert_target_is_searched_after_prefix_and_suffix(self):
        # 先加前后缀，再在得到的 name 里找插入目标。
        # Prefix/suffix first, then find the insert target in the resulting name.
        self.assertV0(
            "a.txt", 1, "-Pa.txt", prefix="P", insert_text="-", insert_target="P"
        )

    def test_insert_count_placeholder(self):
        self.assertV0(
            "banana.txt", 6, "b6anana.txt",
            insert_text="{n}", insert_target="a", count_insert=True,
        )
        self.assertV0(
            "banana.txt", 6, "b{n}anana.txt",
            insert_text="{n}", insert_target="a", count_insert=False,
        )

    # ---- 替换：str.replace 全替换；空新串=删除；新串也 strip --------------
    # Replace: str.replace all; empty new string = delete; new string also stripped
    def test_replace_all_occurrences(self):
        self.assertV0("banana.txt", 1, "bonono.txt", replace_old="a", replace_new="o")
        self.assertV0("aXaXa.txt", 1, "bXbXb.txt", replace_old="a", replace_new="b")

    def test_replace_with_empty_deletes(self):
        self.assertV0("banana.txt", 1, "bnn.txt", replace_old="a", replace_new="")

    def test_replace_new_is_stripped(self):
        self.assertV0(
            "banana.txt", 1, "bQnQnQ.txt", replace_old="a", replace_new="  Q  "
        )

    def test_replace_old_missing_or_empty(self):
        self.assertV0("a.txt", 1, "a.txt", replace_old="zzz", replace_new="X")
        self.assertV0("a.txt", 1, "a.txt", replace_old="", replace_new="X")

    def test_replace_runs_after_prefix(self):
        self.assertV0(
            "x.txt", 1, "Zx.txt",
            prefix="a", replace_old="a", replace_new="Z",
        )

    # ---- 位置替换：ps = start-1, pe = end；pe > ps 删 [ps, pe) 否则插入 ----
    # Position replace: ps = start-1, pe = end; pe > ps deletes [ps, pe), else inserts
    def test_position_replace_deletes_range_then_inserts(self):
        self.assertV0(
            "abcdef.txt", 1, "aXYef.txt",
            pos_start="2", pos_end="4", pos_text="XY",
        )
        self.assertV0(
            "abcdef.txt", 1, "XYbcdef.txt",
            pos_start="1", pos_end="1", pos_text="XY",
        )

    def test_position_insert_when_end_not_greater_than_start(self):
        self.assertV0(
            "abcdef.txt", 1, "abcXYdef.txt",
            pos_start="4", pos_end="2", pos_text="XY",
        )
        self.assertV0(
            "abcdef.txt", 1, "abXYdef.txt",
            pos_start="3", pos_end="3", pos_text="XY",
        )

    def test_position_negative_and_zero_indices(self):
        # start=0 → ps=-1, end=1 → pe=1 > ps → name[:-1] + "XY" + name[1:]
        self.assertV0(
            "abcdef.txt", 1, "abcdeXYbcdef.txt",
            pos_start="0", pos_end="1", pos_text="XY",
        )
        # end=-1 → pe=-1 <= ps=0 → 在 ps=0 处插入
        # end=-1 -> pe=-1 <= ps=0 -> insert at ps=0
        self.assertV0(
            "abcdef.txt", 1, "XYabcdef.txt",
            pos_start="1", pos_end="-1", pos_text="XY",
        )

    def test_position_invalid_int_silently_skips_rule(self):
        self.assertV0(
            "abcdef.txt", 1, "abcdef.txt",
            pos_start="abc", pos_end="4", pos_text="XY",
        )
        self.assertV0(
            "abcdef.txt", 1, "abcdef.txt",
            pos_start="1", pos_end="1.5", pos_text="XY",
        )
        self.assertV0(
            "abcdef.txt", 1, "abcdef.txt",
            pos_start="", pos_end="4", pos_text="XY",
        )

    def test_position_requires_all_three_fields(self):
        self.assertV0(
            "abcdef.txt", 1, "abcdef.txt",
            pos_start="2", pos_end="4", pos_text="",
        )
        self.assertV0(
            "abcdef.txt", 1, "abcdef.txt",
            pos_start="  ", pos_end="4", pos_text="XY",
        )
        self.assertV0(
            "abcdef.txt", 1, "abcdef.txt",
            pos_start="2", pos_end=" ", pos_text="XY",
        )

    def test_position_text_is_stripped(self):
        self.assertV0(
            "abcdef.txt", 1, "aXYef.txt",
            pos_start="2", pos_end="4", pos_text="  XY  ",
        )

    # ---- 多规则顺序：前缀 → 后缀 → 插入 → 替换 → 位置 ---------------------
    # Multi-rule order: prefix -> suffix -> insert -> replace -> position
    def test_rule_application_order(self):
        expected = "Zreport_-S.txt"
        self.assertV0(
            "report.txt",
            1,
            expected,
            prefix="P_",
            suffix="_S",
            insert_text="-",
            insert_target="S",
            replace_old="P_",
            replace_new="Q_",
            pos_start="1",
            pos_end="2",
            pos_text="Z",
        )

    # ---- 中文 / emoji / 特殊字符 -----------------------------------------
    # Chinese / emoji / special characters
    def test_unicode_and_emoji(self):
        self.assertV0("🎉.txt", 1, "P🎉!.txt", prefix="P", suffix="!")
        self.assertV0("报告.docx", 1, "汇总.docx", replace_old="报告", replace_new="汇总")
        self.assertV0("naïve café.md", 1, "naïve café.md")
        self.assertV0("中文 空格 文件.txt", 1, "中文 空格 文件_x.txt", suffix="_x")
        self.assertV0("quote'file\".txt", 1, "Pquote'file\".txt", prefix="P")


if __name__ == "__main__":
    unittest.main(verbosity=2)
