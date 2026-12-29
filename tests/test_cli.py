# -*- coding: utf-8 -*-
"""J-DIT CLI P0+P1+P2 测试：subprocess 跑 ./jdit，样本只读，输出写临时目录。

运行：python3 -m unittest tests.test_cli -v   （项目根目录）
J-DIT CLI P0+P1+P2 tests: subprocess ./jdit, samples read-only, output to temp dirs. Run:
python3 -m unittest tests.test_cli -v (project root).
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JDIT = os.path.join(ROOT, "jdit")
SMOKE = os.path.join(ROOT, "tests", "fixtures", "mcp-smoke-20261218")
REAL = os.path.join(ROOT, "tests", "fixtures", "real-fixture")

P0_COMMANDS = ["--version", "doctor", "capabilities", "schema", "mcp serve",
               "sheets merge", "sheets export silverstack", "material build",
               "verify compare", "rename plan", "rename apply", "rename undo",
               "rename history"]


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jdit-cli-test-")
        self.state = os.path.join(self.tmp, "state")
        self.env = dict(os.environ, JDIT_STATE_DIR=self.state)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *args):
        proc = subprocess.run([JDIT] + list(args), capture_output=True, text=True,
                              env=self.env, cwd=ROOT, timeout=120)
        return proc

    def run_json(self, *args):
        proc = self.run_cli(*args, "--json")
        try:
            data = json.loads(proc.stdout)
        except ValueError:
            self.fail("stdout 不是单个 JSON 对象：exit=%s stdout=%r stderr=%r"
                      % (proc.returncode, proc.stdout[:500], proc.stderr[:500]))
        return proc, data

    def out(self, name):
        return os.path.join(self.tmp, name)

    # ---- meta ----
    def test_version(self):
        proc = self.run_cli("--version")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("jdit", proc.stdout)

    def test_doctor(self):
        proc, data = self.run_json("doctor")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(data["result"]["ok"])
        names = [c["name"] for c in data["result"]["checks"]]
        for kw in ("python", "node", "engine", "Workbench", "xlsx", "重命名", "MCP"):
            self.assertTrue(any(kw in n for n in names), "doctor 缺检查项 " + kw)
        self.assertTrue(all(c["ok"] for c in data["result"]["checks"]))

    def test_capabilities(self):
        proc, data = self.run_json("capabilities")
        self.assertEqual(proc.returncode, 0)
        names = [c["name"] for c in data["result"]["commands"]]
        for cmd in P0_COMMANDS:
            self.assertIn(cmd, names)
        for c in data["result"]["commands"]:
            self.assertIn("risk", c)
            self.assertIn("params", c)
        self.assertIn("exit_codes", data["result"])

    def test_schema(self):
        proc, data = self.run_json("schema", "sheets", "merge")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(data["result"]["name"], "sheets merge")
        proc2, _ = self.run_json("schema", "不存在的命令")
        self.assertEqual(proc2.returncode, 2)

    def test_unknown_command_and_missing_param(self):
        self.assertEqual(self.run_cli("bogus").returncode, 2)
        self.assertEqual(self.run_cli("sheets", "merge", "--script", "x.csv").returncode, 2)
        proc, _ = self.run_json("sheets", "merge", "--script", self.out("nope.csv"),
                                "--camera", self.out("nope2.csv"), "--out", self.out("o.csv"))
        self.assertEqual(proc.returncode, 3)

    # ---- engine 命令 ----
    # engine commands
    def test_sheets_merge_smoke(self):
        out = self.out("merged.csv")
        proc, data = self.run_json(
            "sheets", "merge",
            "--script", os.path.join(SMOKE, "01-场记单-合成测试.csv"),
            "--camera", os.path.join(SMOKE, "02-摄影场记单-合成测试.csv"),
            "--out", out)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)  # 有未匹配 / has unmatched
        r = data["result"]
        self.assertEqual((r["script"], r["camera"]), (3, 3))
        self.assertEqual(r["merged"], 4)  # 2 匹配 + 1 仅场记 + 1 仅摄影 / 2 matched + 1 script-only + 1 camera-only
        self.assertEqual(len(r["unmatched"]), 2)
        statuses = sorted(u["status"] for u in r["unmatched"])
        self.assertTrue(any("script" in s for s in statuses), statuses)
        self.assertTrue(any("camera" in s for s in statuses), statuses)
        self.assertTrue(os.path.isabs(r["out"]))
        self.assertGreater(os.path.getsize(out), 0)

    def test_sheets_merge_real(self):
        out = self.out("real-merged.csv")
        proc, data = self.run_json(
            "sheets", "merge",
            "--script", os.path.join(REAL, "01-script.csv"),
            "--camera", os.path.join(REAL, "02-camera.csv"),
            "--out", out)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        r = data["result"]
        self.assertEqual(r["script"], 72)
        self.assertEqual(r["camera"], 61)
        matched = r["merged"] - len(r["unmatched"])
        self.assertEqual(matched, 61)
        self.assertGreater(os.path.getsize(out), 0)

    def test_silverstack_export_and_material_build(self):
        ss = self.out("silverstack.csv")
        proc, data = self.run_json(
            "sheets", "export", "silverstack",
            "--script", os.path.join(SMOKE, "01-场记单-合成测试.csv"),
            "--camera", os.path.join(SMOKE, "02-摄影场记单-合成测试.csv"),
            "--out", ss, "--date", "2026-12-18")
        # 合成样本有 2 条未匹配，收紧后导出也报异常（退出码 1）并给清单
        # Synthetic sample has 2 unmatched; tightened export also reports anomalies (exit 1) with
        # a list.
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertEqual(len(data["result"]["unmatched"]), 2)
        self.assertGreater(os.path.getsize(ss), 0)
        with open(ss, encoding="utf-8-sig") as f:
            header = f.readline()
        self.assertIn("Name", header)
        self.assertIn("Reel/Tape", header)

        mi = self.out("material.xlsx")
        proc, data = self.run_json(
            "material", "build",
            "--csv", os.path.join(SMOKE, "03-Silverstack导出-合成测试.csv"),
            "--out", mi)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertGreater(data["result"]["clips"], 0)
        self.assertGreater(os.path.getsize(mi), 0)

    def test_out_exists_without_force_exit4(self):
        out = self.out("merged.csv")
        with open(out, "w") as f:
            f.write("old")
        args = ("sheets", "merge",
                "--script", os.path.join(SMOKE, "01-场记单-合成测试.csv"),
                "--camera", os.path.join(SMOKE, "02-摄影场记单-合成测试.csv"),
                "--out", out)
        proc, _ = self.run_json(*args)
        self.assertEqual(proc.returncode, 4)
        with open(out) as f:
            self.assertEqual(f.read(), "old")  # 没被覆盖 / not covered
        proc, _ = self.run_json(*args, "--force")
        self.assertIn(proc.returncode, (0, 1))
        self.assertGreater(os.path.getsize(out), 3)

    def test_verify_compare_pass_and_tamper(self):
        src = os.path.join(self.tmp, "src")
        dst = os.path.join(self.tmp, "dst")
        os.makedirs(os.path.join(src, "sub"))
        os.makedirs(os.path.join(dst, "sub"))
        for d in (src, dst):
            with open(os.path.join(d, "a.txt"), "wb") as f:
                f.write(b"hello jdit")
            with open(os.path.join(d, "sub", "b.bin"), "wb") as f:
                f.write(b"\x00\x01\x02\x03")
        proc, data = self.run_json("verify", "compare", "--source", src, "--target", dst)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(data["result"]["pass"])
        self.assertEqual(data["result"]["ok"], 2)
        # 同大小篡改：size 模式查不出，hash 模式必须查出
        # Same-size tampering: size mode cannot see it, hash mode must.
        with open(os.path.join(dst, "a.txt"), "wb") as f:
            f.write(b"hello JDIT")
        proc, data = self.run_json("verify", "compare", "--source", src, "--target", dst,
                                   "--mode", "hash")
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(data["result"]["pass"])
        self.assertEqual(data["result"]["hashDiff"], ["a.txt"])
        # 目标多出文件也判不通过（收紧判定）
        # Extra files in target also fail (tightened verdict).
        with open(os.path.join(dst, "a.txt"), "wb") as f:
            f.write(b"hello jdit")
        with open(os.path.join(dst, "extra.txt"), "wb") as f:
            f.write(b"stray")
        proc, data = self.run_json("verify", "compare", "--source", src, "--target", dst)
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(data["result"]["pass"])
        self.assertEqual(data["result"]["extra"], ["extra.txt"])

    # ---- rename ----
    def make_files(self, names, dirname="files"):
        d = os.path.join(self.tmp, dirname)
        os.makedirs(d, exist_ok=True)
        for n in names:
            with open(os.path.join(d, n), "w") as f:
                f.write(n)
        return d

    def test_rename_plan_apply_undo_history(self):
        d = self.make_files(["a.txt", "b.txt"])
        plan = self.out("plan.json")
        proc, data = self.run_json("rename", "plan", d, "--prefix", "X{n}_",
                                   "--count-prefix", "--out", plan)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(data["result"]["planned"], 2)
        self.assertEqual(sorted(os.listdir(d)), ["a.txt", "b.txt"])  # plan 不改文件 / plan changes no files
        self.assertTrue(os.path.isfile(plan))

        proc, data = self.run_json("rename", "apply", "--plan", plan)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(data["result"]["applied"], 2)
        self.assertEqual(sorted(os.listdir(d)), ["X1_a.txt", "X2_b.txt"])

        proc, data = self.run_json("rename", "history")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(len(data["result"]["batches"]), 1)
        self.assertFalse(data["result"]["batches"][0]["undone"])

        proc, data = self.run_json("rename", "undo")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(data["result"]["undone"], 2)
        self.assertEqual(sorted(os.listdir(d)), ["a.txt", "b.txt"])

        proc, data = self.run_json("rename", "history")
        self.assertTrue(data["result"]["batches"][0]["undone"])

    def test_rename_conflict_plan_and_apply_refused(self):
        d = self.make_files(["a.txt", "Xa.txt"], dirname="conflict")
        plan = self.out("conflict-plan.json")
        # a.txt -> Xa.txt 与已有文件冲突
        # a.txt -> Xa.txt collides with an existing file
        proc, data = self.run_json("rename", "plan", os.path.join(d, "a.txt"),
                                   "--prefix", "X", "--out", plan)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertGreaterEqual(data["result"]["conflicts"], 1)
        proc, data = self.run_json("rename", "apply", "--plan", plan)
        self.assertEqual(proc.returncode, 4)
        self.assertEqual(sorted(os.listdir(d)), ["Xa.txt", "a.txt"])  # 没改 / unchanged

    def test_rename_plan_tamper_refused(self):
        d = self.make_files(["c.txt"], dirname="tamper")
        plan = self.out("tamper-plan.json")
        proc, _ = self.run_json("rename", "plan", d, "--prefix", "Y", "--out", plan)
        self.assertEqual(proc.returncode, 0)
        with open(plan, encoding="utf-8") as f:
            doc = json.load(f)
        doc["planned"][0]["dst_name"] = "evil.txt"
        doc["planned"][0]["dst"] = os.path.join(d, "evil.txt")
        with open(plan, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
        proc, _ = self.run_json("rename", "apply", "--plan", plan)
        self.assertEqual(proc.returncode, 4)
        self.assertEqual(os.listdir(d), ["c.txt"])

    def test_rename_rule_preset_and_cli_override(self):
        d = self.make_files(["m.mov"], dirname="preset")
        rule = self.out("rule.json")
        with open(rule, "w", encoding="utf-8") as f:
            json.dump({"prefix": "P_", "suffix": "_S"}, f)
        plan = self.out("preset-plan.json")
        proc, data = self.run_json("rename", "plan", d, "--rule", rule,
                                   "--prefix", "Q_", "--out", plan)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(data["result"]["items"][0]["dst_name"], "Q_m_S.mov")

P1_COMMANDS = ["sheets inspect", "sheets map save", "sheets map list", "sheets map show",
               "sheets check", "sheets export ok-list", "sheets export drylab",
               "material append", "material search", "material stats", "material export",
               "verify scan", "verify hash", "verify mhl parse", "verify mhl check",
               "verify report", "analyze profiles", "analyze image",
               "backup create", "backup restore", "backup list"]


class CliP1Test(unittest.TestCase):
    # 复用 CliTest 的夹具/运行助手，但不重复跑 P0 用例
    # Reuse CliTest fixtures/runner without re-running P0 cases.
    setUp = CliTest.setUp
    tearDown = CliTest.tearDown
    run_cli = CliTest.run_cli
    run_json = CliTest.run_json
    out = CliTest.out
    def test_capabilities_p1_and_version(self):
        proc = self.run_cli("--version")
        self.assertIn("0.3.0", proc.stdout)
        proc, data = self.run_json("capabilities")
        self.assertEqual(proc.returncode, 0)
        names = [c["name"] for c in data["result"]["commands"]]
        for cmd in P0_COMMANDS + P1_COMMANDS:
            self.assertIn(cmd, names)

    def test_sheets_inspect_map_merge_with_preset(self):
        proc, data = self.run_json(
            "sheets", "inspect", os.path.join(SMOKE, "01-场记单-合成测试.csv"))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        r = data["result"]
        self.assertEqual(r["kind"], "script")
        self.assertEqual(r["records"], 3)
        self.assertIn("filename", r["recognized"])
        self.assertEqual(r["unrecognized"], [])

        proc, data = self.run_json(
            "sheets", "map", "save", "--name", "测试组",
            "--script-map", "scene=0,shot=1,take=2,filename=3",
            "--camera-map", "filename=0,scene=1,shot=2,take=3")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        proc, data = self.run_json("sheets", "map", "list")
        self.assertIn("测试组", data["result"]["presets"])
        proc, data = self.run_json("sheets", "map", "show", "--name", "测试组")
        self.assertEqual(data["result"]["preset"]["script"]["scene"], 0)
        # 同名无 --force 拒绝覆盖
        # Same name without --force: refuse overwrite
        proc, _ = self.run_json("sheets", "map", "save", "--name", "测试组",
                                "--script-map", "scene=0")
        self.assertEqual(proc.returncode, 4)

        out = self.out("merged-preset.csv")
        proc, data = self.run_json(
            "sheets", "merge",
            "--script", os.path.join(SMOKE, "01-场记单-合成测试.csv"),
            "--camera", os.path.join(SMOKE, "02-摄影场记单-合成测试.csv"),
            "--out", out, "--map-preset", "测试组")
        self.assertEqual(proc.returncode, 1)  # 仍有未匹配 / still unmatched
        self.assertEqual(data["result"]["merged"], 4)

    def write_merged(self, name="merged.csv", extra_rows=()):
        path = self.out(name)
        lines = ["status,scene,shot,take,filename,reel,clip,cameraLabel,okNg,comment,notes,lens,iso,tStop,fps,mismatchDesc",
                 "matched,1,1,1,A001C001,A001,C001,A,OK,开场,,35mm,800,2.8,24,",
                 "matched,1,1,2,A001C002,A001,C002,A,KP,保一条,,35mm,800,2.8,24,",
                 "matched,1,2,1,A001C003,A001,C003,A,NG,重来,,35mm,800,2.8,24,"]
        lines.extend(extra_rows)
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        return path

    def test_sheets_check(self):
        clean = self.write_merged()
        proc, data = self.run_json("sheets", "check", "--merged", clean)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(data["result"]["rows"], 3)
        dirty = self.write_merged("dirty.csv", extra_rows=[
            "script_only,1,3,1,A001C009,A001,C009,A,OK,,,,,,,",
            "matched,,1,1,A001C001,A001,C001,A,OK,,,,,,,",
        ])
        proc, data = self.run_json("sheets", "check", "--merged", dirty)
        self.assertEqual(proc.returncode, 1)
        r = data["result"]
        self.assertEqual(len(r["unmatched"]), 1)
        self.assertEqual(len(r["missing_fields"]), 1)
        self.assertEqual(len(r["duplicates"]), 1)

    def test_ok_list_and_drylab(self):
        # 口径（2026-12-21 定版）：KEEP 算 OK、带斜杠组合也进；BOOK 含 OK 子串不算
        # Basis (settled 2026-12-21): KEEP counts as OK, slash combos included; BOOK containing OK
        # as substring does not.
        merged = self.write_merged(extra_rows=[
            "matched,1,2,2,A001C004,A001,C004,A,KEEP,保一条,,35mm,800,2.8,24,",
            "matched,1,2,3,A001C005,A001,C005,A,ng/ok,组合,,35mm,800,2.8,24,",
            "matched,1,2,4,A001C006,A001,C006,A,KEEP/OK,组合,,35mm,800,2.8,24,",
            "matched,1,2,5,A001C007,A001,C007,A,BOOK,子串误伤,,35mm,800,2.8,24,",
            "matched,1,2,6,A001C008,A001,C008,A,,空成绩,,35mm,800,2.8,24,",
        ])
        ok = self.out("ok.csv")
        proc, data = self.run_json("sheets", "export", "ok-list",
                                   "--merged", merged, "--out", ok)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(data["result"]["rows"], 5)  # OK+KP+KEEP+ng/ok+KEEP/OK
        with open(ok, encoding="utf-8-sig") as f:
            text = f.read()
        for clip in ("A001C001", "A001C002", "A001C004", "A001C005", "A001C006"):
            self.assertIn(clip, text)
        for clip in ("A001C003", "A001C007", "A001C008"):  # NG / BOOK / 空 / NG / BOOK / empty
            self.assertNotIn(clip, text)

        dry = self.out("drylab.csv")
        proc, data = self.run_json("sheets", "export", "drylab",
                                   "--merged", merged, "--out", dry)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(data["result"]["rows"], 8)
        with open(dry, encoding="utf-8") as f:
            self.assertIn("Drylab Set Report", f.readline())

        # Silverstack CSV 无 OK/KP 时明确报错，不假装成功
        # Silverstack CSV without OK/KP errors explicitly, never fakes success.
        proc, data = self.run_json(
            "sheets", "export", "ok-list",
            "--csv", os.path.join(SMOKE, "03-Silverstack导出-合成测试.csv"),
            "--out", self.out("ok-none.csv"))
        self.assertEqual(proc.returncode, 3)
        self.assertIn("OK", data["error"]["message"])

    def test_material_append_search_stats_export(self):
        csv_file = os.path.join(SMOKE, "03-Silverstack导出-合成测试.csv")
        xlsx = self.out("accumulated.xlsx")
        proc, data = self.run_json("material", "append", "--day", "2026-12-18",
                                   "--csv", csv_file, "--out", xlsx)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        r = data["result"]
        self.assertEqual((r["added"], r["duplicates"], r["total"]), (2, 0, 2))
        self.assertGreater(os.path.getsize(xlsx), 0)
        # 重复 append 同一天同文件：幂等，全部算重复
        # Re-append same day, same file: idempotent, all duplicates.
        proc, data = self.run_json("material", "append", "--day", "2026-12-18",
                                   "--csv", csv_file)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual((data["result"]["added"], data["result"]["duplicates"]), (0, 2))

        proc, data = self.run_json("material", "search", "A001C001")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(data["result"]["hits"], 1)
        proc, data = self.run_json("material", "search", "--camera", "A",
                                   "--day", "2026-12-18")
        self.assertEqual(data["result"]["hits"], 2)
        proc, data = self.run_json("material", "stats")
        self.assertEqual(data["result"]["total"], 2)
        self.assertEqual(data["result"]["by_day"], {"2026-12-18": 2})
        self.assertEqual(data["result"]["by_camera"], {"A": 2})

        out2 = self.out("export2.xlsx")
        proc, data = self.run_json("material", "export", "--out", out2)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(data["result"]["clips"], 2)
        self.assertGreater(os.path.getsize(out2), 0)

    def test_material_search_empty_state_exit3(self):
        proc, data = self.run_json("material", "search", "x")
        self.assertEqual(proc.returncode, 3)

    def test_verify_scan_hash_mhl_report(self):
        import hashlib
        root = os.path.join(self.tmp, "media")
        os.makedirs(os.path.join(root, "sub"))
        files = {"a.txt": b"hello jdit", os.path.join("sub", "b.bin"): b"\x00\x01\x02"}
        for rel, content in files.items():
            with open(os.path.join(root, rel), "wb") as f:
                f.write(content)
        proc, data = self.run_json("verify", "scan", root)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(data["result"]["files"], 2)
        self.assertEqual(data["result"]["total_bytes"], sum(len(c) for c in files.values()))

        manifest = self.out("hashes.json")
        proc, data = self.run_json("verify", "hash", root, "--out", manifest)
        self.assertEqual(proc.returncode, 0)
        by_path = {x["path"]: x for x in data["result"]["items"]}
        self.assertEqual(by_path["a.txt"]["sha256"],
                         hashlib.sha256(b"hello jdit").hexdigest())
        self.assertTrue(os.path.isfile(manifest))

        def mhl_entry(rel, content):
            return ("<hash><file>%s</file><size>%d</size><sha256>%s</sha256></hash>"
                    % (rel.replace(os.sep, "/"), len(content),
                       hashlib.sha256(content).hexdigest()))
        mhl = self.out("test.mhl")
        with open(mhl, "w", encoding="utf-8") as f:
            f.write('<?xml version="1.0"?><hashlist version="1.1">'
                    + "".join(mhl_entry(r, c) for r, c in files.items()) + "</hashlist>")
        proc, data = self.run_json("verify", "mhl", "parse", mhl)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(data["result"]["entries"], 2)
        proc, data = self.run_json("verify", "mhl", "check", "--mhl", mhl, "--dir", root)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(data["result"]["pass"])
        with open(os.path.join(root, "a.txt"), "wb") as f:
            f.write(b"hello JDIT")  # 同大小篡改 / same-size tampering
        proc, data = self.run_json("verify", "mhl", "check", "--mhl", mhl, "--dir", root)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(data["result"]["hashDiff"], ["a.txt"])

        result_json = self.out("compare.json")
        with open(result_json, "w", encoding="utf-8") as f:
            json.dump({"ok": False, "command": "verify compare",
                       "result": {"pass": False, "mode": "hash", "ok": 1,
                                  "missing": [], "extra": ["x.txt"],
                                  "sizeDiff": [], "hashDiff": ["a.txt"]}}, f)
        for name in ("report.csv", "report.xlsx"):
            out = self.out(name)
            proc, data = self.run_json("verify", "report", "--result", result_json,
                                       "--out", out)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertGreater(os.path.getsize(out), 0)
        with open(self.out("report.csv"), encoding="utf-8-sig") as f:
            self.assertIn("a.txt", f.read())

    def test_analyze_profiles_and_image(self):
        try:
            from PIL import Image
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("缺 numpy/Pillow")
        proc, data = self.run_json("analyze", "profiles")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        keys = [p["key"] for p in data["result"]["profiles"]]
        for k in ("display", "logc4", "logc3", "slog3", "log3g10", "dlog"):
            self.assertIn(k, keys)
        img = self.out("A001C001.png")  # Sony 命名 → auto 应识别 slog3 / Sony naming -> auto should detect slog3
        Image.new("RGB", (64, 64), (105, 105, 105)).save(img)
        proc, data = self.run_json("analyze", "image", img)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        r = data["result"]
        self.assertEqual(r["profile"], "slog3")
        self.assertEqual(r["detected_camera"]["maker"], "Sony")
        self.assertIn("summary", r)
        self.assertIn("midtones_skin", r["zones"])
        proc, data = self.run_json("analyze", "image", img, "--profile", "display")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(data["result"]["profile"], "display")
        proc, _ = self.run_json("analyze", "image", img, "--profile", "bogus")
        self.assertEqual(proc.returncode, 2)

    def test_backup_create_list_restore(self):
        proc, _ = self.run_json("sheets", "map", "save", "--name", "备份组",
                                "--script-map", "scene=0")
        self.assertEqual(proc.returncode, 0)
        proc, data = self.run_json("backup", "create")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        backup = data["result"]["out"]
        self.assertTrue(os.path.isfile(backup))
        self.assertTrue(any("presets" in f for f in data["result"]["files"]))
        proc, data = self.run_json("backup", "list")
        self.assertEqual(proc.returncode, 0)
        self.assertTrue(any(b["path"] == backup for b in data["result"]["backups"]))
        # 删掉预设后恢复
        # Delete preset, then restore
        os.remove(os.path.join(self.state, "presets", "备份组.json"))
        proc, data = self.run_json("backup", "restore", backup)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(os.path.isfile(data["result"]["pre_restore_backup"]))
        proc, data = self.run_json("sheets", "map", "list")
        self.assertIn("备份组", data["result"]["presets"])


class CliP2Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jdit-cli-p2-test-")
        self.state = os.path.join(self.tmp, "state")
        self.env = dict(os.environ, JDIT_STATE_DIR=self.state)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *args):
        return subprocess.run([JDIT] + list(args), capture_output=True, text=True,
                              env=self.env, cwd=ROOT, timeout=120)

    def run_json(self, *args):
        proc = self.run_cli(*args, "--json")
        try:
            data = json.loads(proc.stdout)
        except ValueError:
            self.fail("stdout 不是单个 JSON 对象：exit=%s stdout=%r stderr=%r"
                      % (proc.returncode, proc.stdout[:500], proc.stderr[:500]))
        return proc, data

    def out(self, name):
        return os.path.join(self.tmp, name)

    def test_version_p2_and_capabilities(self):
        proc = self.run_cli("--version")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("0.3.0 (P2)", proc.stdout)
        proc, data = self.run_json("capabilities")
        names = [c["name"] for c in data["result"]["commands"]]
        for cmd in ("skill export", "project init", "project open", "project status",
                    "project list", "day create", "day list", "day show",
                    "jobs list", "jobs status", "jobs cancel",
                    "analyze batch", "analyze resolve-current"):
            self.assertIn(cmd, names)

    def test_project_day_flow(self):
        proj = self.out("proj")
        # 无当前项目时 day create 明确报错
        # day create with no current project errors explicitly
        proc, _ = self.run_json("day", "create", "--date", "2026-12-18")
        self.assertEqual(proc.returncode, 2)
        proc, data = self.run_json("project", "init", proj, "--name", "测试片")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(os.path.isfile(os.path.join(proj, "jdit-project.json")))
        for sub in ("days", "presets", "exports", "material"):
            self.assertTrue(os.path.isdir(os.path.join(proj, sub)), sub)
        # 重复 init 拒绝覆盖清单
        # Repeated init refuses to overwrite the manifest
        proc, _ = self.run_json("project", "init", proj, "--name", "测试片")
        self.assertEqual(proc.returncode, 4)
        proc, data = self.run_json("project", "open", proj)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(data["result"]["name"], "测试片")
        proc, data = self.run_json("day", "create", "--date", "2026-12-18")
        self.assertEqual(proc.returncode, 0)
        self.assertFalse(data["result"]["existed"])
        day_dir = data["result"]["day_dir"]
        for sub in ("sheets", "material", "exports", "verify", "stills"):
            self.assertTrue(os.path.isdir(os.path.join(day_dir, sub)), sub)
        self.assertTrue(os.path.isfile(os.path.join(day_dir, "day.json")))
        # 再次 create 幂等不覆盖
        # Re-create is idempotent, no overwrite
        proc, data = self.run_json("day", "create", "--date", "2026-12-18")
        self.assertEqual(proc.returncode, 0)
        self.assertTrue(data["result"]["existed"])
        with open(os.path.join(day_dir, "sheets", "a.csv"), "w") as f:
            f.write("x")
        proc, data = self.run_json("day", "list")
        self.assertEqual(data["result"]["days"][0]["files"], 1)
        proc, data = self.run_json("day", "show", "--date", "2026-12-18")
        self.assertEqual(data["result"]["files_by_dir"]["sheets"], ["sheets/a.csv"])
        proc, data = self.run_json("project", "status")
        self.assertTrue(data["result"]["current"])
        self.assertEqual(len(data["result"]["days"]), 1)
        proc, data = self.run_json("project", "list")
        self.assertEqual(len(data["result"]["projects"]), 1)
        proc, _ = self.run_json("day", "create", "--date", "2026-13-40")
        self.assertEqual(proc.returncode, 2)
        proc, _ = self.run_json("day", "show", "--date", "2026-01-01")
        self.assertEqual(proc.returncode, 3)

    def test_jobs_record_status_cancel(self):
        self.run_cli("--version")
        proc, _ = self.run_json("bogus-command")
        self.assertEqual(proc.returncode, 2)
        proc, data = self.run_json("jobs", "list", "--limit", "10")
        self.assertEqual(proc.returncode, 0)
        jobs = data["result"]["jobs"]
        self.assertGreaterEqual(data["result"]["total"], 3)
        done = [j for j in jobs if j["command"] == "--version"]
        self.assertTrue(done and done[0]["status"] == "done" and done[0]["exit_code"] == 0)
        failed = [j for j in jobs if j["command"] == "bogus-command"]
        self.assertTrue(failed and failed[0]["exit_code"] == 2)
        proc, data = self.run_json("jobs", "status", done[0]["id"])
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(data["result"]["id"], done[0]["id"])
        # 已结束任务拒绝取消
        # Finished job refuses cancellation
        proc, _ = self.run_json("jobs", "cancel", done[0]["id"])
        self.assertEqual(proc.returncode, 4)
        proc, _ = self.run_json("jobs", "status", "不存在的id")
        self.assertEqual(proc.returncode, 3)

    def test_skill_export_matches_registry(self):
        out = self.out("SKILL.md")
        proc, data = self.run_json("skill", "export", "--out", out)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        with open(out, encoding="utf-8") as f:
            generated = f.read()
        with open(os.path.join(ROOT, "cli", "SKILL.md"), encoding="utf-8") as f:
            committed = f.read()
        self.assertEqual(generated, committed)  # 注册表与 SKILL.md 同步校验 / registry vs SKILL.md sync check
        self.assertIn("analyze batch", generated)
        self.assertIn("不生成日报", generated)

    def test_analyze_batch_and_resolve_current(self):
        try:
            from PIL import Image
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest("缺 numpy/Pillow")
        stills = self.out("stills")
        os.makedirs(os.path.join(stills, "sub"))
        Image.new("RGB", (64, 64), (105, 105, 105)).save(os.path.join(stills, "A001C001.png"))
        Image.new("RGB", (64, 64), (30, 30, 30)).save(os.path.join(stills, "sub", "B001C002.jpg"))
        with open(os.path.join(stills, "bad.png"), "wb") as f:
            f.write(b"not image")
        out = self.out("batch.json")
        proc, data = self.run_json("analyze", "batch", stills, "--out", out)
        self.assertEqual(proc.returncode, 1)  # bad.png 失败清单弹人工 / bad.png failure list escalates to human
        r = data["result"]
        self.assertEqual((r["images"], r["analyzed"], len(r["failed"])), (2, 1, 1))
        self.assertTrue(os.path.isfile(out))
        out2 = self.out("batch.xlsx")
        proc, data = self.run_json("analyze", "batch", stills, "--out", out2, "--recursive")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(data["result"]["analyzed"], 2)
        self.assertGreater(os.path.getsize(out2), 0)
        empty = self.out("empty")
        os.makedirs(empty)
        proc, _ = self.run_json("analyze", "batch", empty, "--out", self.out("e.json"))
        self.assertEqual(proc.returncode, 3)  # 0 张图明确报错 / zero images errors explicitly
        # 本机无达芬奇脚本接口时明确报错退出 3，不假成功
        # No DaVinci scripting API on this machine: explicit error, exit 3, no fake success.
        proc, data = self.run_json("analyze", "resolve-current")
        if proc.returncode != 0:
            self.assertEqual(proc.returncode, 3)
            self.assertIn("达芬奇", data["error"]["message"])
            self.assertIn("候选库", data["error"]["message"])  # 报错说清尝试的路径 / error states the paths tried


class ResolveScriptEnvTest(unittest.TestCase):
    """resolve-current 的达芬奇脚本路径选择：Studio 优先、尊重有效环境变量、纠正无效的。
    回归 2026-12-18 Jamie 的 Mac（Studio 版）dlopen 普通版路径失败。
    resolve-current DaVinci scripting path choice: Studio first, respect valid env vars, correct
    invalid ones. Regression for 2026-12-18 Jamie 的 Mac (Studio) dlopen failing on the
    free-edition path.
    """

    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "jdit_cli", os.path.join(ROOT, "cli", "jdit.py"))
        cls.jdit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.jdit)

    def fake_exists(self, existing):
        return lambda p: p in existing

    def test_studio_preferred_over_normal(self):
        j = self.jdit
        both = set(j.RESOLVE_LIB_CANDIDATES[:2])
        lib, src = j.pick_resolve_lib({}, exists=self.fake_exists(both))
        self.assertEqual(lib, j.RESOLVE_LIB_CANDIDATES[0])  # Studio
        self.assertIn("Studio", lib)

    def test_normal_when_no_studio(self):
        j = self.jdit
        lib, _ = j.pick_resolve_lib(
            {}, exists=self.fake_exists({j.RESOLVE_LIB_CANDIDATES[1]}))
        self.assertEqual(lib, j.RESOLVE_LIB_CANDIDATES[1])

    def test_valid_env_respected_invalid_env_corrected(self):
        j = self.jdit
        custom = "/custom/fusionscript.so"
        lib, src = j.pick_resolve_lib(
            {"RESOLVE_SCRIPT_LIB": custom},
            exists=self.fake_exists({custom, j.RESOLVE_LIB_CANDIDATES[0]}))
        self.assertEqual(lib, custom)
        lib, _ = j.pick_resolve_lib(
            {"RESOLVE_SCRIPT_LIB": "/不存在/fusionscript.so"},
            exists=self.fake_exists({j.RESOLVE_LIB_CANDIDATES[0]}))
        self.assertEqual(lib, j.RESOLVE_LIB_CANDIDATES[0])

    def test_none_when_no_candidate(self):
        lib, src = self.jdit.pick_resolve_lib({}, exists=self.fake_exists(set()))
        self.assertIsNone(lib)

    def test_setup_sets_env_and_path(self):
        j = self.jdit
        studio = j.RESOLVE_LIB_CANDIDATES[0]
        modules = os.path.join(j.RESOLVE_SCRIPT_API_DEFAULT, "Modules")
        env, paths = {}, []
        setup = j.setup_resolve_script_env(
            environ=env, exists=self.fake_exists({studio, modules}),
            path_list=paths)
        self.assertEqual(env["RESOLVE_SCRIPT_LIB"], studio)
        self.assertEqual(env["RESOLVE_SCRIPT_API"], j.RESOLVE_SCRIPT_API_DEFAULT)
        self.assertEqual(setup["lib"], studio)
        self.assertEqual(paths, [modules])

    def test_setup_respects_valid_api_env(self):
        j = self.jdit
        env = {"RESOLVE_SCRIPT_API": "/custom/Scripting"}
        setup = j.setup_resolve_script_env(
            environ=env,
            exists=self.fake_exists({"/custom/Scripting",
                                     "/custom/Scripting/Modules"}),
            path_list=[])
        self.assertEqual(setup["api"], "/custom/Scripting")
        self.assertEqual(setup["modules"], "/custom/Scripting/Modules")


if __name__ == "__main__":
    unittest.main()
