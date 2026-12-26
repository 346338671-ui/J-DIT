#!/usr/bin/env python3
"""J-DIT重命名测试套件入口（仅标准库 unittest）。

用法：
    /Library/Frameworks/Python.framework/Versions/3.10/bin/python3 run_all.py
    python3 run_all.py test_diff_naming test_v0_snapshot   # 只跑指定模块/用例

退出码：0 = 无 FAIL/ERROR（允许 SKIP，会在汇总里显著标出）；1 = 存在 FAIL/ERROR。
J-DIT Rename test-suite entry (stdlib unittest only). Usage:
/Library/Frameworks/Python.framework/Versions/3.10/bin/python3 run_all.py; python3 run_all.py
test_diff_naming test_v0_snapshot (selected modules/cases only). Exit codes: 0 = no FAIL/ERROR
(SKIP allowed, flagged in the summary); 1 = FAIL/ERROR present.
"""

import os
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(HERE)
for _path in (HERE, PROJECT_ROOT):
    if _path not in sys.path:
        sys.path.insert(0, _path)

# 消除 macOS 上 Tk 8.6 的弃用警告噪音。
# Silence macOS Tk 8.6 deprecation-warning noise.
os.environ.setdefault("TK_SILENCE_DEPRECATION", "1")


class SummaryResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.records = []  # (outcome, test, seconds, detail)
        self._t0 = None

    def startTest(self, test):
        self._t0 = time.monotonic()
        super().startTest(test)

    def _record(self, outcome, test, detail=""):
        elapsed = (time.monotonic() - self._t0) if self._t0 is not None else 0.0
        self.records.append((outcome, test, elapsed, detail))

    def addSuccess(self, test):
        super().addSuccess(test)
        self._record("PASS", test)

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._record("FAIL", test, self._exc_info_to_string(err, test))

    def addError(self, test, err):
        super().addError(test, err)
        self._record("ERROR", test, self._exc_info_to_string(err, test))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._record("SKIP", test, reason)

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self._record("PASS", test, "expected failure")

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._record("FAIL", test, "unexpected success")


def _module_of(test):
    """test id 的模块名，用于汇总分组。
    Module name of a test id, for summary grouping.
    """
    test_id = getattr(test, "id", lambda: str(test))()
    return test_id.split(".")[0] if "." in test_id else test_id


def _print_summary(result):
    records = getattr(result, "records", [])
    groups = {}
    for outcome, test, _elapsed, _detail in records:
        key = _module_of(test)
        bucket = groups.setdefault(key, {"PASS": 0, "FAIL": 0, "ERROR": 0, "SKIP": 0})
        bucket[outcome] += 1

    total = len(records)
    passes = sum(1 for outcome, *_ in records if outcome == "PASS")
    fails = sum(1 for outcome, *_ in records if outcome == "FAIL")
    errors = sum(1 for outcome, *_ in records if outcome == "ERROR")
    skips = sum(1 for outcome, *_ in records if outcome == "SKIP")
    executed = passes + fails + errors
    rate = (100.0 * passes / executed) if executed else 0.0

    print()
    print("=" * 78)
    print("测试汇总（PASS / FAIL / ERROR / SKIP）")
    print("-" * 78)
    print(f"{'模块':<34}{'PASS':>6}{'FAIL':>6}{'ERROR':>7}{'SKIP':>6}")
    for key in sorted(groups):
        bucket = groups[key]
        print(
            f"{key:<34}{bucket['PASS']:>6}{bucket['FAIL']:>6}"
            f"{bucket['ERROR']:>7}{bucket['SKIP']:>6}"
        )
    print("-" * 78)
    print(
        f"{'总计':<34}{passes:>6}{fails:>6}{errors:>7}{skips:>6}"
        f"   共 {total} 个用例"
    )
    print(f"通过率：{rate:.1f}%（{passes}/{executed} 个已执行用例通过）")

    if fails or errors:
        print()
        print("失败用例：")
        for outcome, test, _elapsed, _detail in records:
            if outcome in ("FAIL", "ERROR"):
                print(f"  [{outcome}] {test.id()}")
        print()
        print("结果：FAIL —— 见上方案件详情（含最小复现）")
    elif skips:
        print()
        print("跳过的用例及原因：")
        seen = set()
        for outcome, test, _elapsed, detail in records:
            if outcome == "SKIP":
                reason = (detail or "").splitlines()[0] if detail else ""
                mod = _module_of(test)
                key = (mod, reason)
                if key in seen:
                    continue
                seen.add(key)
                print(f"  [{mod}] {reason}")
        print()
        print("结果：PASS（有跳过项；若为 v1 未落地属预期，见上方原因）")
    else:
        print()
        print("结果：PASS（全部用例通过）")
    print("=" * 78)


def main(argv):
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0

    loader = unittest.TestLoader()
    if argv:
        suite = loader.loadTestsFromNames(argv)
    else:
        suite = loader.discover(HERE, pattern="test_*.py", top_level_dir=HERE)

    runner = unittest.TextTestRunner(
        verbosity=2, resultclass=SummaryResult, stream=sys.stderr
    )
    started = time.monotonic()
    result = runner.run(suite)
    elapsed = time.monotonic() - started
    print(f"总耗时：{elapsed:.2f}s", file=sys.stderr)
    _print_summary(result)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
