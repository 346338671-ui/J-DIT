"""契约级测试：模块导入不得建 Tk 根窗口 + API_CONTRACT.md 第 3/6 节符号。

文件名以 test_01_ 开头，保证在 GUI 用例之前执行（GUI 用例会创建 Tk 根窗口）。
Contract-level tests: importing the module must not build a Tk root + API_CONTRACT.md sections
3/6 symbols. The test_01_ prefix guarantees running before GUI cases (which create Tk roots).
"""

import dataclasses
import subprocess
import sys
import textwrap
import unittest

import _support as S


class ModuleImportContractTest(unittest.TestCase):
    def setUp(self):
        try:
            self.mod = S.load_v1()
        except S.V1NotReady as exc:
            raise unittest.SkipTest(str(exc))

    def test_import_creates_no_tk_root_in_fresh_process(self):
        """独立子进程里 import J-DIT重命名.py 后不得存在 Tk 根窗口。
        After importing the rename module in a separate subprocess, no Tk root may exist.
        """
        code = textwrap.dedent(
            """
            import importlib.util
            import sys
            import tkinter

            path = sys.argv[1]
            spec = importlib.util.spec_from_file_location("bnr_import_probe", path)
            module = importlib.util.module_from_spec(spec)
            sys.modules["bnr_import_probe"] = module
            spec.loader.exec_module(module)
            assert tkinter._default_root is None, "导入 v1 时创建了 Tk 根窗口"
            print("IMPORT_OK")
            """
        )
        interpreter = S.PYTHON if S.Path(S.PYTHON).exists() else sys.executable
        try:
            proc = subprocess.run(
                [interpreter, "-c", code, str(S.V1_PATH)],
                capture_output=True,
                text=True,
                timeout=60,
                env={**__import__("os").environ, "TK_SILENCE_DEPRECATION": "1"},
            )
        except subprocess.TimeoutExpired:
            self.fail(
                "导入 v1 子进程超时（疑似导入时进入 mainloop/等待窗口）——违反契约第 3 节"
            )
        self.assertEqual(
            0,
            proc.returncode,
            msg=(
                "v1 独立进程导入失败/违反导入契约：\n"
                f"stdout={proc.stdout!r}\nstderr={proc.stderr!r}"
            ),
        )
        self.assertIn("IMPORT_OK", proc.stdout)

    def test_required_symbols_exist(self):
        missing = [name for name in S.V1_REQUIRED_ATTRS if not hasattr(self.mod, name)]
        self.assertEqual([], missing, msg=f"第 3 节接口缺符号：{missing}")
        for name in ("RenameError", "create_app", "counter_is_valid"):
            self.assertTrue(hasattr(self.mod, name), msg=f"第 6 节接口缺符号：{name}")

    def test_constants_match_contract(self):
        self.assertEqual(300, self.mod.MAX_PREVIEW_ROWS)
        self.assertEqual(50, self.mod.MAX_UNDO_BATCHES)
        self.assertEqual(80, self.mod.PREVIEW_DEBOUNCE_MS)
        self.assertEqual("conflict", self.mod.CONFLICT_TAG)
        self.assertEqual("#ff3b30", self.mod.CONFLICT_COLOR)
        self.assertTrue(self.mod.TEMP_PREFIX)

    def test_naming_rule_fields_frozen_and_exact(self):
        names = tuple(field.name for field in dataclasses.fields(self.mod.NamingRule))
        self.assertEqual(
            ("prefix", "suffix", "insert_text", "insert_target", "insert_after",
             "replace_old", "replace_new", "pos_start", "pos_end", "pos_text",
             "count_prefix", "count_suffix", "count_insert", "count_replace", "count_pos"),
            names,
            msg="NamingRule 字段与 API_CONTRACT.md 第 3 节不一致",
        )
        rule = self.mod.NamingRule()
        with self.assertRaises(dataclasses.FrozenInstanceError):
            rule.prefix = "X"

    def test_dataclass_fields_match_contract(self):
        def field_names(cls):
            return tuple(field.name for field in dataclasses.fields(cls))

        self.assertEqual(("directory", "name"), field_names(self.mod.FileEntry))
        self.assertEqual(("src", "dst", "src_name", "dst_name"), field_names(self.mod.PlannedRename))
        self.assertEqual(("entry", "new_name", "reason"), field_names(self.mod.Conflict))

    def test_create_app_uses_given_root(self):
        import tkinter as tk

        root = tk.Tk()
        root.withdraw()
        try:
            app = self.mod.create_app(root)
            self.assertIs(root, app.root)
            self.assertEqual("J-DIT重命名", root.title())
            app.close()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass
        self.assertIsNone(tk._default_root, "App.close() 后根窗口未清理干净")


if __name__ == "__main__":
    unittest.main(verbosity=2)
