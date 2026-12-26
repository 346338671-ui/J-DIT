#!/usr/bin/env python3
"""Silverstack onFinish 助手测试：模拟 onFinish 输入（合成样本）跑通归档+合并+检索表。

Lua 本体在 Silverstack 9.2+ 里跑，这里测它调用的 lua/jdit_onfinish.py，
并静态核对 Lua 的 post-step 标记与 onFinish 签名。
Silverstack onFinish helper tests: simulated onFinish input (synthetic samples) runs archive +
merge + index end to end. The Lua itself runs inside Silverstack 9.2+; here we test
lua/jdit_onfinish.py it calls, plus static checks of the Lua post-step marker and onFinish
signature.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "mcp-smoke-20261218")
HELPER = os.path.join(ROOT, "lua", "jdit_onfinish.py")
LUA = os.path.join(ROOT, "lua", "silverstack_jdit_onfinish.lua")


class OnFinishTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jdit-onfinish-")
        self.env = dict(os.environ, JDIT_STATE_DIR=os.path.join(self.tmp, "state"))
        self.project = os.path.join(self.tmp, "project")
        self.working = os.path.join(self.tmp, "working")
        os.makedirs(self.working)
        self.run_cli(["project", "init", self.project, "--name", "合成测试片"])
        self.run_cli(["day", "create", "--date", "2026-12-18", "--project", self.project])
        sheets = os.path.join(self.project, "days", "2026-12-18", "sheets")
        shutil.copy(os.path.join(FIXTURE, "01-场记单-合成测试.csv"),
                    os.path.join(sheets, "场记单.csv"))
        shutil.copy(os.path.join(FIXTURE, "02-摄影场记单-合成测试.csv"),
                    os.path.join(sheets, "摄影场记单.csv"))
        shutil.copy(os.path.join(FIXTURE, "03-Silverstack导出-合成测试.csv"),
                    os.path.join(self.working, "Silverstack导出.csv"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, argv):
        proc = subprocess.run([sys.executable, os.path.join(ROOT, "cli", "jdit.py")] + argv + ["--json"],
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return proc

    def run_helper(self, *extra):
        return subprocess.run(
            [sys.executable, HELPER, "--working-path", self.working,
             "--project", self.project, "--assets", "2", "--resources", "2"] + list(extra),
            capture_output=True, text=True, env=self.env)

    def latest_report(self):
        exports = os.path.join(self.project, "exports")
        names = sorted(n for n in os.listdir(exports) if n.startswith("J-DIT-onFinish-"))
        self.assertTrue(names, "应生成 onFinish 报告")
        with open(os.path.join(exports, names[-1]), encoding="utf-8") as f:
            return json.load(f)

    def test_archive_merge_material(self):
        proc = self.run_helper()
        # 合成样本合并有未匹配（C003 仅场记、C004 仅摄影）→ 退出码 1 需人工确认，不静默
        # Synthetic merge has unmatched (C003 script-only, C004 camera-only) -> exit 1, needs
        # human confirmation, never silent.
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        day = os.path.join(self.project, "days", "2026-12-18")
        self.assertTrue(os.path.isfile(os.path.join(day, "material", "Silverstack导出.csv")),
                        "CSV 应归档进日期包 material/")
        self.assertTrue(os.path.isfile(os.path.join(self.working, "Silverstack导出.csv")),
                        "源 CSV 只读，不得被移走/删除")
        self.assertTrue(os.path.isfile(os.path.join(day, "exports", "素材检索表-累积.xlsx")))
        self.assertTrue(os.path.isfile(os.path.join(day, "exports", "合并结果.csv")))
        report = self.latest_report()
        self.assertEqual(report["days"][0]["date"], "2026-12-18")
        self.assertEqual(report["days"][0]["material"]["result"]["added"], 2)
        self.assertEqual(report["days"][0]["merge"]["exit_code"], 1)
        self.assertTrue(any("未匹配" in w for w in report["warnings"]))

        # 重跑：同名同内容不重复归档、素材不重复累积
        # Rerun: same name + same content not re-archived; material not re-accumulated.
        proc2 = self.run_helper()
        self.assertEqual(proc2.returncode, 1, proc2.stdout + proc2.stderr)
        report2 = self.latest_report()
        self.assertEqual(report2["days"][0]["archived"][0]["how"], "duplicate-skip")
        self.assertEqual(report2["days"][0]["material"]["result"]["duplicates"], 2)

    def test_failed_job_does_nothing(self):
        proc = self.run_helper("--success", "false")
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        material = os.path.join(self.project, "days", "2026-12-18", "material")
        self.assertEqual(os.listdir(material), [], "任务失败不得归档任何文件")
        report = self.latest_report()
        self.assertTrue(any("未成功" in e for e in report["errors"]))

    def test_no_csv_is_explicit_error(self):
        os.remove(os.path.join(self.working, "Silverstack导出.csv"))
        proc = self.run_helper()
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        self.assertIn("没找到 Silverstack 导出的 CSV", proc.stdout)

    def test_lua_post_step_contract(self):
        with open(LUA, encoding="utf-8") as f:
            lua = f.read()
        self.assertIn("-- sst: post-step", lua)
        self.assertIn("function onFinish(assets, resources, workingPath, success)", lua)
        self.assertIn("jdit_onfinish.py", lua)
        self.assertNotIn("os.remove", lua, "红线：脚本不得删文件")


if __name__ == "__main__":
    unittest.main()
