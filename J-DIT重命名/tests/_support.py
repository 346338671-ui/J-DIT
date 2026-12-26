"""J-DIT重命名 v0/v1 测试共享工具（仅标准库）。

设计要点
--------
* 绝不 import original/批量重命名.v0.py（它在模块顶层建 Tk 根窗口并 mainloop），
  而是用 ast.parse 只截取 `_generate_new_name` 函数定义，compile/exec 得到
  reference 实现。它只依赖 os 与 kwargs 里带 .get() 的变量对象，用 StubVar 即可。
* v1（J-DIT重命名.py）按 API_CONTRACT.md 第 3 节加载。加载前做静态检查：
  - 仍是 v0 基线（无 NamingRule/generate_new_name 且顶层执行 Tk()）→ V1NotReady；
  - 顶层会执行 Tk()/mainloop()/main()（导入即建窗口，违反契约）→ V1ContractViolation；
  - 语法错误 / 缺必需符号 → V1ContractViolation（测试失败并立刻反馈给 lead）。
* 差分测试两侧共用同一份「规范 case」，分别适配为 v0 的 kwargs 和 v1 的 NamingRule。
J-DIT Rename v0/v1 test shared utilities (stdlib only). Design: never import original/ v0
snapshot (it builds a Tk root and mainloops at module top); instead ast.parse extracts only the
_generate_new_name definition, compile/exec for the reference implementation (depends only on os
and .get() variable objects; StubVar suffices). v1 loads per API_CONTRACT.md section 3 with
static pre-checks: still v0 baseline (no NamingRule/generate_new_name, top-level Tk()) ->
V1NotReady; top-level Tk()/mainloop()/main() (window on import, contract breach) ->
V1ContractViolation; syntax errors / missing required symbols -> V1ContractViolation (fail fast
to the lead). Differential tests share one canonical case set, adapted to v0 kwargs and v1
NamingRule.
"""

from __future__ import annotations

import ast
import importlib.util
import os
import sys
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_DIR.parent
V0_PATH = PROJECT_ROOT / "original" / "批量重命名.v0.py"
V1_PATH = PROJECT_ROOT / "J-DIT重命名.py"

# App 运行环境（含 tkinter/AppKit）的解释器；契约测试优先用它，不存在时退回当前解释器。
# Interpreter with the app runtime (tkinter/AppKit); contract tests prefer it, else fall back to
# the current one.
PYTHON = "/Library/Frameworks/Python.framework/Versions/3.10/bin/python3"

# API_CONTRACT.md 第 3 节承诺的符号。
# Symbols promised by API_CONTRACT.md section 3.
V1_REQUIRED_ATTRS = (
    "NamingRule",
    "generate_new_name",
    "parse_counter",
    "validate_target_name",
    "FileEntry",
    "PlannedRename",
    "Conflict",
    "generate_preview",
    "plan_renames",
    "execute_renames",
)

# v1 NamingRule 的字段（顺序与契约一致）。
# v1 NamingRule fields (order matches the contract).
RULE_FIELDS = (
    "prefix",
    "suffix",
    "insert_text",
    "insert_target",
    "insert_after",
    "replace_old",
    "replace_new",
    "pos_start",
    "pos_end",
    "pos_text",
    "count_prefix",
    "count_suffix",
    "count_insert",
    "count_replace",
    "count_pos",
)


# ---------------------------------------------------------------------------
# v0 reference：从原始源码 AST 中单独提取 _generate_new_name
# v0 reference: extract _generate_new_name alone from the original source AST
# ---------------------------------------------------------------------------
class StubVar:
    """tkinter.Variable 的最小替身：v0 的 _generate_new_name 只调用 .get()。
    Minimal tkinter.Variable stand-in: v0 _generate_new_name only calls .get().
    """

    __slots__ = ("_value",)

    def __init__(self, value):
        self._value = value

    def get(self):
        return self._value

    def __repr__(self):
        return f"StubVar({self._value!r})"


_V0_CACHE = {}


def _find_function_node(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    return None


def v0_generate_function():
    """返回编译好的 v0 `_generate_new_name(filename, counter, **kwargs)`。
    Return the compiled v0 _generate_new_name(filename, counter, **kwargs).
    """
    if "fn" in _V0_CACHE:
        return _V0_CACHE["fn"]
    if not V0_PATH.is_file():
        raise AssertionError(f"找不到 v0 基线文件：{V0_PATH}")
    source = V0_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(V0_PATH))
    fn_node = _find_function_node(tree, "_generate_new_name")
    if fn_node is None:
        raise AssertionError(
            f"在 {V0_PATH} 中找不到 _generate_new_name 函数定义，无法构建 reference"
        )
    # 只保留该函数定义，重新编译执行（不执行模块顶层，不会建 Tk 窗口）。
    # Keep only that function definition; recompile/exec (module top never runs, no Tk window).
    module_node = ast.Module(body=[fn_node], type_ignores=[])
    ast.fix_missing_locations(module_node)
    namespace = {"os": os, "StubVar": StubVar}
    exec(compile(module_node, str(V0_PATH), "exec"), namespace)  # noqa: S102 - 测试用 / noqa: S102 - test use
    fn = namespace["_generate_new_name"]
    _V0_CACHE["fn"] = fn
    _V0_CACHE["source"] = source
    return fn


# ---------------------------------------------------------------------------
# 规范 case：同一个 case 分别适配 v0 kwargs / v1 NamingRule
# Canonical case: one case adapted to v0 kwargs / v1 NamingRule
# ---------------------------------------------------------------------------
CASE_DEFAULTS = {
    "prefix": "",
    "suffix": "",
    "insert_text": "",
    "insert_target": "",
    "insert_after": False,
    "replace_old": "",
    "replace_new": "",
    "pos_start": "1",
    "pos_end": "1",
    "pos_text": "",
    "count_prefix": False,
    "count_suffix": False,
    "count_insert": False,
    "count_replace": False,
    "count_pos": False,
    # v0 有、但对 {n} 判定无影响的开关；故意参与 fuzz，以固化「不参与」怪癖。
    # Switches v0 has that do not affect {n}; fuzzed deliberately to pin the 'not involved' quirk.
    "enable_count": False,
}


def make_case(**overrides):
    case = dict(CASE_DEFAULTS)
    case.update(overrides)
    return case


def v0_kwargs(case):
    """把规范 case 适配成 v0 的 **kwargs（每个值都是带 .get() 的桩对象）。
    Adapt a canonical case to v0 **kwargs (every value a .get() stub).
    """
    return {
        "prefix_var": StubVar(case["prefix"]),
        "suffix_var": StubVar(case["suffix"]),
        "insert_txt_var": StubVar(case["insert_text"]),
        "insert_target_var": StubVar(case["insert_target"]),
        # v0 只有 "之前"/"之后" 两种（其它值一律走「之后」分支）。
        # v0 has only before/after (any other value takes the after branch).
        "insert_pos_option_var": StubVar("之后" if case["insert_after"] else "之前"),
        "rep_old_var": StubVar(case["replace_old"]),
        "rep_new_var": StubVar(case["replace_new"]),
        "pos_start_var": StubVar(case["pos_start"]),
        "pos_end_var": StubVar(case["pos_end"]),
        "pos_txt_var": StubVar(case["pos_text"]),
        "count_start_var": StubVar("1"),  # generate_new_name 不读取它 / generate_new_name never reads it
        "enable_count_var": StubVar(case["enable_count"]),
        "count_prefix_var": StubVar(case["count_prefix"]),
        "count_suffix_var": StubVar(case["count_suffix"]),
        "count_insert_var": StubVar(case["count_insert"]),
        "count_rep_var": StubVar(case["count_replace"]),
        "count_pos_var": StubVar(case["count_pos"]),
    }


def v0_generate(case, filename, counter):
    return v0_generate_function()(filename, counter, **v0_kwargs(case))


def v1_rule(case):
    """用 v1 模块的 NamingRule 构造规则（懒加载模块）。
    Build a rule with the v1 module's NamingRule (lazy module load).
    """
    module = load_v1()
    return module.NamingRule(**{field: case[field] for field in RULE_FIELDS})


def v1_generate(case, filename, counter, module=None):
    module = module or load_v1()
    rule = module.NamingRule(**{field: case[field] for field in RULE_FIELDS})
    return module.generate_new_name(filename, counter, rule)


def describe_case(case, filename=None, counter=None):
    """给失败用例生成完整、可直接复现的规则/文件名描述。
    Full, directly reproducible rule/filename description for a failing case.
    """
    parts = []
    if filename is not None:
        parts.append(f"filename={filename!r}")
    if counter is not None:
        parts.append(f"counter={counter!r}")
    rule_bits = []
    for field in RULE_FIELDS:
        value = case[field]
        default = CASE_DEFAULTS[field]
        if value != default:
            rule_bits.append(f"{field}={value!r}")
    if case.get("enable_count") != CASE_DEFAULTS["enable_count"]:
        rule_bits.append(f"enable_count={case['enable_count']!r}（v0 中它不参与 {{n}} 判定）")
    parts.append("rule{" + ", ".join(rule_bits) + "}" if rule_bits else "rule{全默认}")
    return "  ".join(parts)


def format_mismatch(case, filename, counter, expected, actual):
    return (
        "差分不一致（v0 reference != v1）\n"
        f"  {describe_case(case, filename, counter)}\n"
        f"  v0 期望: {expected!r}\n"
        f"  v1 实际: {actual!r}\n"
        f"  case 全量: {case!r}"
    )


# ---------------------------------------------------------------------------
# v1 模块加载 + 静态契约检查
# v1 module loading + static contract checks
# ---------------------------------------------------------------------------
class V1NotReady(Exception):
    """J-DIT重命名.py 尚未落地为 v1（当前仍是 v0 基线）。测试应 skip。
    Rename module not yet landed as v1 (still v0 baseline). Tests should skip.
    """


class V1ContractViolation(Exception):
    """J-DIT重命名.py 已改动但违反契约（语法错误/顶层建 Tk/缺符号）。测试应 FAIL。
    Rename module changed but breaks the contract (syntax error / top-level Tk / missing
    symbols). Tests should FAIL.
    """


_V1_CACHE = {}


def _call_name(func):
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _is_main_guard(node):
    if not isinstance(node, ast.If):
        return False
    return any(
        isinstance(sub, ast.Name) and sub.id == "__name__" for sub in ast.walk(node.test)
    )


def _module_level_calls(tree):
    """收集 import 时真正会执行到的调用（跳过函数/类定义体与 __main__ 守卫体）。
    Collect calls that truly execute at import (skip function/class bodies and the __main__
    guard body).
    """
    calls = []

    def walk(stmt):
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return
        if _is_main_guard(stmt):
            # `if __name__ == "__main__":` 导入时不执行其 body，但仍会执行 else。
            # `if __name__ == "__main__":` body does not run on import, but its else does.
            for sub in stmt.orelse:
                walk(sub)
            return
        for sub in ast.walk(stmt):
            if isinstance(sub, ast.Call):
                calls.append(sub)

    for node in tree.body:
        walk(node)
    return calls


def inspect_source(src, path="<v1>"):
    """对 v1 源码做不做导入的静态检查，返回 dict。
    Static check of v1 source without importing; return a dict.
    """
    tree = ast.parse(src, filename=str(path))
    defs = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defs.add(node.name)
    module_calls = _module_level_calls(tree)
    call_names = [_call_name(call.func) for call in module_calls]
    dangerous = sorted(
        {
            name
            for name in call_names
            if name in {"Tk", "mainloop", "main", "run", "update_idletasks", "mainloop"}
        }
    )
    return {
        "defs": defs,
        "calls": call_names,
        "dangerous": dangerous,
        "has_rule": "NamingRule" in defs,
        "has_generate": "generate_new_name" in defs,
    }


def load_v1():
    """导入 v1 模块；仍是 v0 → V1NotReady；损坏/违约 → V1ContractViolation。
    Import the v1 module; still v0 -> V1NotReady; broken/breaching -> V1ContractViolation.
    """
    if "module" in _V1_CACHE:
        return _V1_CACHE["module"]
    if "error" in _V1_CACHE:
        raise _V1_CACHE["error"]

    if not V1_PATH.is_file():
        raise V1NotReady(f"找不到 {V1_PATH}")

    src = V1_PATH.read_text(encoding="utf-8")
    try:
        info = inspect_source(src, V1_PATH)
    except SyntaxError as exc:
        err = V1ContractViolation(
            f"{V1_PATH.name} 语法错误，v1 可能尚未写完整：{exc}"
        )
        _V1_CACHE["error"] = err
        raise err

    if not info["has_rule"] and not info["has_generate"]:
        if info["dangerous"]:
            err = V1NotReady(
                f"{V1_PATH.name} 仍是 v0 基线（模块顶层执行 {info['dangerous']}，"
                "且没有 NamingRule/generate_new_name）。等 lead 交付 v1 后本测试自动启用。"
            )
            _V1_CACHE["error"] = err
            raise err
        err = V1NotReady(
            f"{V1_PATH.name} 里找不到 NamingRule/generate_new_name，尚未落地 v1。"
        )
        _V1_CACHE["error"] = err
        raise err

    if info["dangerous"]:
        err = V1ContractViolation(
            "v1 违反 API_CONTRACT.md 第 3 节「模块导入时不得创建 Tk 根窗口」："
            f"模块顶层会执行 {info['dangerous']}"
        )
        _V1_CACHE["error"] = err
        raise err

    spec = importlib.util.spec_from_file_location("batch_rename_v1_under_test", V1_PATH)
    if spec is None or spec.loader is None:
        err = V1ContractViolation(f"无法为 {V1_PATH} 创建 importlib spec")
        _V1_CACHE["error"] = err
        raise err
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001 - 导入期任何异常都属于契约违约 / noqa: BLE001 - any import-time exception is a contract breach
        sys.modules.pop(spec.name, None)
        err = V1ContractViolation(f"导入 {V1_PATH.name} 失败：{type(exc).__name__}: {exc}")
        _V1_CACHE["error"] = err
        raise err

    missing = [name for name in V1_REQUIRED_ATTRS if not hasattr(module, name)]
    if missing:
        err = V1ContractViolation(
            "v1 缺少 API_CONTRACT.md 第 3 节承诺的符号：" + ", ".join(missing)
        )
        _V1_CACHE["error"] = err
        raise err

    # 静态检查已确认顶层没有 Tk()/mainloop()，这里再兜底验证一次。
    # Static check already confirmed no top-level Tk()/mainloop(); verify once more as a backstop.
    try:
        import tkinter as tk

        if tk._default_root is not None:  # noqa: SLF001 - 测试用 / noqa: SLF001 - test use
            err = V1ContractViolation("导入 v1 时意外创建了 tkinter 根窗口")
            _V1_CACHE["error"] = err
            raise err
    except ImportError:  # pragma: no cover - tkinter 必然存在 / pragma: no cover - tkinter necessarily exists
        pass

    _V1_CACHE["module"] = module
    return module


# ---------------------------------------------------------------------------
# 环境探测
# Environment probing
# ---------------------------------------------------------------------------
def volume_is_case_insensitive(directory):
    """探测目录所在卷是否大小写不敏感（macOS 默认 APFS 是）。
    Probe whether the directory's volume is case-insensitive (macOS default APFS is).
    """
    probe = Path(directory) / "case_probe_tmp_file"
    probe.write_text("x", encoding="utf-8")
    try:
        return (Path(directory) / "CASE_PROBE_TMP_FILE").exists()
    finally:
        probe.unlink()


def v1_available_or_skip(testcase):
    """在 setUpClass 里调用：v0 未落地 → 整类 skip；违约 → 让用例失败。
    Call from setUpClass: v0 not landed -> skip whole class; breach -> fail the cases.
    """
    try:
        return load_v1()
    except V1NotReady as exc:
        raise unittest_skip(str(exc))
    except V1ContractViolation as exc:
        raise AssertionError(f"v1 契约违约：{exc}")


def unittest_skip(reason):
    import unittest

    return unittest.SkipTest(reason)
