"""差分测试：v1 generate_new_name 必须与 v0 _generate_new_name 逐字符一致。

reference 来自 original/批量重命名.v0.py 的 AST 单函数提取（见 _support.py），
不 import v0 模块，因此不会建 Tk 窗口。

失败信息包含完整 rule + filename + counter + 双方结果，可直接作为最小复现。
Differential tests: v1 generate_new_name must match v0 _generate_new_name character for
character. The reference comes from AST single-function extraction of the v0 snapshot (see
_support.py); v0 is never imported, so no Tk window. Failure messages carry full rule + filename
+ counter + both results as a minimal repro.
"""

import random
import unittest

import _support as S


# ---------------------------------------------------------------------------
# 语料
# Corpus
# ---------------------------------------------------------------------------
FILENAMES = [
    "a.txt",
    "A.TXT",
    "IMG_0001.JPG",
    "报告.docx",
    "🎉 party.png",
    "归档.tar.gz",
    "Makefile",
    ".bashrc",
    "a.b.c",
    "file with space (1).txt",
    "quo'te\".txt",
    "中文 空格 文件.txt",
    "naïve café.md",
    "{n}.txt",
    "file.txt.bak",
    "x" * 60 + ".txt",
    "..hidden",
    "a..b",
    " leading.txt",
    "trailing .txt",
    "a.",
]


def _curated_cases():
    """人工覆盖所有规则维度与边界组合（含 v0 怪癖）。
    Hand-cover every rule dimension and boundary combination (v0 quirks included).
    """
    C = S.make_case
    return [
        C(),  # 全空 / all empty
        C(prefix="P_"),
        C(suffix="_S"),
        C(prefix="  P_  ", suffix="  _S  "),
        C(prefix="{n}_", count_prefix=False, enable_count=True),
        C(prefix="{n}_", count_prefix=True, enable_count=False),
        C(prefix="{n}_", count_prefix=True, enable_count=True),
        C(suffix="_{n}", count_suffix=True),
        C(insert_text="X", insert_target="e"),
        C(insert_text="X", insert_target="e", insert_after=True),
        C(insert_text="X", insert_target="a"),
        C(insert_text="X", insert_target="zzz"),
        C(insert_text="  X  ", insert_target="  a  "),
        C(insert_text="{n}", insert_target="a", count_insert=True),
        C(insert_text="{n}", insert_target="a", count_insert=False),
        C(replace_old="a", replace_new="Z"),
        C(replace_old="a", replace_new=""),
        C(replace_old="a", replace_new="  Q  "),
        C(replace_old="a", replace_new="{n}", count_replace=True),
        C(replace_old="zzz", replace_new="Q"),
        C(pos_start="2", pos_end="4", pos_text="XY"),
        C(pos_start="1", pos_end="1", pos_text="XY"),
        C(pos_start="4", pos_end="2", pos_text="XY"),
        C(pos_start="0", pos_end="1", pos_text="XY"),
        C(pos_start="1", pos_end="-1", pos_text="XY"),
        C(pos_start="abc", pos_end="4", pos_text="XY"),
        C(pos_start="2", pos_end="4", pos_text="{n}", count_pos=True),
        C(pos_start="2", pos_end="4", pos_text="  {n}  ", count_pos=True),
        C(
            prefix="P_",
            suffix="_S",
            insert_text="-",
            insert_target="S",
            replace_old="P_",
            replace_new="Q_",
            pos_start="1",
            pos_end="2",
            pos_text="Z",
        ),
        C(
            prefix="{n}_",
            count_prefix=True,
            suffix="_{n}",
            count_suffix=True,
            replace_old="a",
            replace_new="{n}",
            count_replace=True,
        ),
        C(prefix="中文", suffix="🎉"),
        C(prefix="P", insert_text="I", insert_target="P", insert_after=True),
        C(prefix="pre ", suffix=" post", replace_old=" ", replace_new="_"),
    ]


PREFIX_POOL = ["", " ", "  ", "P_", "pre ", "{n}", "{n}-", "中文", "🎉", "a", ".", "-", "  P  ", "{n}{n}_", "x y ", "\t"]
SUFFIX_POOL = ["", " ", "  ", "_S", " post", "_{n}", "中文", "🎉", "z", ".", "_", "  S  ", "{n}!", "\t"]
INSERT_TEXT_POOL = ["", " ", "X", "{n}", "中文", "🎉", "-", ".", "__", "{n}!", "  I  "]
INSERT_TARGET_POOL = ["", " ", "a", "A", "e", ".", "tar", "文件", "🎉", "n", "1", "x", "gz", "_", "report", "P_"]
REPLACE_OLD_POOL = ["", " ", "a", "A", ".", "txt", "中文", "x", "n", "tar", "e", "_", "report", "🎉"]
REPLACE_NEW_POOL = ["", " ", "Z", "{n}", "中文", "🎉", "-", ".", "  Q  ", "{n}_"]
POS_RAW_POOL = ["1", "2", "3", "0", "-1", "-2", "5", "20", "abc", "1.5", "", "  ", "999", "+2", " 3"]
POS_TEXT_POOL = ["", " ", "XY", "{n}", "替换", "🎉", "-", "{", "  P  "]
COUNTER_POOL = [-3, -1, 0, 1, 2, 3, 7, 9, 42, 99, 100, 999]


def _random_filename(rng):
    if rng.random() < 0.65:
        return rng.choice(FILENAMES)
    stem = rng.choice(
        [
            "a", "A", "file", "报告", "🎉", ".hidden", "a.b", "x y", "q'q", 'd"d',
            "中文 空格", "{n}", "-", "_", "0001", "naïve", "..", " ",
        ]
    )
    ext = rng.choice(["", ".txt", ".TXT", ".tar.gz", ".jpg", ".md", ".", ".py", ".🎉"])
    return stem + ext


def _random_case(rng):
    # 30% 概率把各文本置空，制造「部分规则启用 / 全空」两种分布。
    # 30% chance to blank each text field, making partial-rules and all-empty distributions.
    def pick(pool, active_p=0.8):
        if rng.random() > active_p:
            return ""
        return rng.choice(pool)

    return S.make_case(
        prefix=pick(PREFIX_POOL),
        suffix=pick(SUFFIX_POOL),
        insert_text=pick(INSERT_TEXT_POOL),
        insert_target=pick(INSERT_TARGET_POOL),
        insert_after=rng.random() < 0.5,
        replace_old=pick(REPLACE_OLD_POOL),
        replace_new=pick(REPLACE_NEW_POOL),
        pos_start=rng.choice(POS_RAW_POOL),
        pos_end=rng.choice(POS_RAW_POOL),
        pos_text=pick(POS_TEXT_POOL),
        count_prefix=rng.random() < 0.5,
        count_suffix=rng.random() < 0.5,
        count_insert=rng.random() < 0.5,
        count_replace=rng.random() < 0.5,
        count_pos=rng.random() < 0.5,
        enable_count=rng.random() < 0.5,
    )


# ---------------------------------------------------------------------------
# 差分基类
# Differential base class
# ---------------------------------------------------------------------------
class _DifferentialBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.v1 = S.load_v1()
        except S.V1NotReady as exc:
            raise unittest.SkipTest(str(exc))

    def compare_many(self, items, limit_report=20):
        """items: [(case, filename, counter)]；逐字符比对，汇总失败的最小复现。
        items: [(case, filename, counter)]; compare character for character, summarize minimal
        repros of failures.
        """
        mismatches = []
        for case, filename, counter in items:
            expected = S.v0_generate(case, filename, counter)
            try:
                actual = S.v1_generate(case, filename, counter, self.v1)
            except Exception as exc:  # noqa: BLE001 - v1 抛异常同样是不一致 / noqa: BLE001 - v1 raising is also a mismatch
                mismatches.append(
                    f"v1 抛异常 {type(exc).__name__}: {exc}\n"
                    f"  {S.describe_case(case, filename, counter)}"
                )
            else:
                if expected != actual:
                    mismatches.append(
                        S.format_mismatch(case, filename, counter, expected, actual)
                    )
            if len(mismatches) >= limit_report:
                break
        if mismatches:
            self.fail(
                f"差分不一致：显示 {len(mismatches)} 处"
                f"（本组共 {len(items)} 组）\n\n" + "\n\n".join(mismatches)
            )

    def compare_one(self, case, filename, counter):
        self.compare_many([(case, filename, counter)])


class DifferentialNamingTest(_DifferentialBase):
    def test_harness_detects_deliberate_mutation(self):
        """自检：故意改坏 v1 输出时，差分比对必须能发现（防止测试假绿）。
        Self-check: deliberately corrupting v1 output must be caught by the differential
        comparison (no fake green).
        """
        real = self.v1

        class _MutantModule:
            NamingRule = real.NamingRule

            @staticmethod
            def generate_new_name(filename, counter, rule):
                return real.generate_new_name(filename, counter, rule) + "_MUT"

        case = S.make_case(prefix="P_")
        expected = S.v0_generate(case, "a.txt", 1)
        mutated = S.v1_generate(case, "a.txt", 1, _MutantModule())
        self.assertNotEqual(
            expected, mutated, msg="差分测试对人为偏差不敏感，说明比对链路失效"
        )
        message = S.format_mismatch(case, "a.txt", 1, expected, mutated)
        self.assertIn("差分不一致", message)
        self.assertIn("P_a.txt", message)
        self.assertIn("P_a.txt_MUT", message)

    def test_curated_rule_matrix(self):
        """人工规则 × 语料文件名 × 计数器 全组合差分。
        Hand-written rules x corpus filenames x counters, full-combination differential.
        """
        items = [
            (case, filename, counter)
            for case in _curated_cases()
            for filename in FILENAMES
            for counter in (1, 42)
        ]
        self.assertGreaterEqual(len(items), 1000)
        self.compare_many(items)

    def test_random_fuzz_6000(self):
        rng = random.Random(20251025)
        items = []
        for _ in range(6000):
            items.append(
                (_random_case(rng), _random_filename(rng), rng.choice(COUNTER_POOL))
            )
        self.assertGreaterEqual(len(items), 5000)
        self.compare_many(items)

    def test_enable_count_does_not_gate_placeholder(self):
        """{n} 只看「应用计数」；「启用计数」勾选与否对结果必须无影响。
        {n} looks only at apply-count; the enable-count checkbox must not affect results.
        """
        items = []
        for enable in (False, True):
            for flag_field in (
                "count_prefix",
                "count_suffix",
                "count_insert",
                "count_replace",
                "count_pos",
            ):
                for checked in (False, True):
                    case = S.make_case(
                        prefix="{n}_",
                        suffix="_{n}",
                        insert_text="{n}",
                        insert_target="a",
                        replace_old="a",
                        replace_new="{n}",
                        pos_start="1",
                        pos_end="1",
                        pos_text="{n}",
                        enable_count=enable,
                        **{flag_field: checked},
                    )
                    for filename in ("a.txt", "banana.txt", "报告.tar.gz"):
                        items.append((case, filename, 7))
        self.compare_many(items)

        # 显式期望：enable_count=True + 行内未勾选 → {n} 原样保留。
        # Explicit expectation: enable_count=True + row unchecked -> {n} kept verbatim.
        case = S.make_case(prefix="{n}_", count_prefix=False, enable_count=True)
        self.assertEqual("{n}_a.txt", S.v1_generate(case, "a.txt", 7, self.v1))
        case = S.make_case(prefix="{n}_", count_prefix=True, enable_count=False)
        self.assertEqual("7_a.txt", S.v1_generate(case, "a.txt", 7, self.v1))

    def test_position_quirks(self):
        """位置替换的 int() 静默跳过 / 负索引 / 空字段等怪癖。
        Position-replacement quirks: silent int() skip / negative index / empty fields.
        """
        items = []
        for start in ("1", "2", "0", "-1", "-2", "5", "99", "abc", "1.5", "", " "):
            for end in ("1", "2", "0", "-1", "5", "99", "abc", "", " 3 "):
                for text in ("XY", "", " ", "{n}"):
                    for counter in (1, -3):
                        case = S.make_case(
                            pos_start=start,
                            pos_end=end,
                            pos_text=text,
                            count_pos=True,
                        )
                        items.append((case, "abcdef.txt", counter))
        self.compare_many(items)

    def test_extension_quirks(self):
        """.tar.gz / .bashrc / 无扩展名 / 尾部点号 / 多点文件名。
        .tar.gz / .bashrc / no extension / trailing dot / multi-dot filenames.
        """
        names = [
            "a.tar.gz",
            ".bashrc",
            "Makefile",
            "a.",
            "a.b.c",
            "archive.2024.tar.bz2",
            "..",
            ".hidden.txt",
            "名字.扩展",
            "🎉.🎉",
        ]
        rules = [
            S.make_case(prefix="P_"),
            S.make_case(suffix="_S"),
            S.make_case(replace_old=".", replace_new="_"),
            S.make_case(insert_text="X", insert_target="."),
            S.make_case(insert_text="X", insert_target=".", insert_after=True),
            S.make_case(pos_start="1", pos_end="2", pos_text="Z"),
            S.make_case(pos_start="5", pos_end="2", pos_text="Z"),
        ]
        items = [(rule, name, 3) for rule in rules for name in names]
        self.compare_many(items)

    def test_counting_sequence(self):
        """多文件序列：计数器跨文件递增，未变化的文件也 +1。
        Multi-file sequence: counter increments across files; unchanged files also +1.
        """
        scenarios = [
            (
                S.make_case(prefix="{n}_", count_prefix=True),
                5,
                ["a.txt", "b.txt", "c.txt"],
            ),
            (
                # 只有 b.txt 命中插入目标；a/c 不变但仍消耗计数器。
                # Only b.txt hits the insert target; a/c unchanged but still consume the counter.
                S.make_case(insert_text="X", insert_target="b"),
                10,
                ["a.txt", "b.txt", "c.txt"],
            ),
            (
                S.make_case(prefix="{n}_", count_prefix=True),
                -2,
                ["a.txt", "b.txt", "c.txt"],
            ),
            (
                S.make_case(suffix="_{n}", count_suffix=True),
                0,
                ["报告.docx", "🎉.png", "Makefile"],
            ),
        ]
        for case, start, filenames in scenarios:
            expected = []
            counter = start
            for filename in filenames:
                expected.append(S.v0_generate(case, filename, counter))
                counter += 1
            actual = []
            counter = start
            for filename in filenames:
                actual.append(S.v1_generate(case, filename, counter, self.v1))
                counter += 1
            self.assertEqual(
                expected,
                actual,
                msg=(
                    "多文件计数序列不一致\n"
                    f"  起始={start} 文件名={filenames!r}\n"
                    f"  {S.describe_case(case)}\n"
                    f"  v0: {expected!r}\n  v1: {actual!r}"
                ),
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
