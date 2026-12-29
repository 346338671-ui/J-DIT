#!/usr/bin/env python3
"""互通审计三项修复回归（2026-12-28 Jamie 批准）。

1. Silverstack/场记/摄影读入丢弃行列清单（行号/原因），CLI 退出码 1，
   界面同口径提示；空行/署名行有意跳过进 skipped，不标异常。
2. 手动列映射扩到全部解析字段；inspect 与解析共用别名单一事实源
   （Workbench JDIT_FIELD_ALIASES），engine 不再另维护一份。
3. OK 清单表头中英同格对照（列数列序不变）；Drylab 预留列明列
   reserved_columns，文件格式不动。

运行：python3 -m unittest tests.test_interchange_fixes -v（项目根目录）
Interchange-audit three-fix regression (approved by Jamie, 2026-12-28).
1. Dropped rows on Silverstack/script/camera import are listed
   (line/reason) with CLI exit code 1 and the same UI warning; blank and
   credit rows are intentional skips, not anomalies.
2. Manual column mapping covers every parser field; inspect and parsing
   share the alias single source of truth (Workbench JDIT_FIELD_ALIASES),
   engine keeps no second copy.
3. OK-list headers are bilingual in the same cell (count/order unchanged);
   Drylab reserved columns are listed in reserved_columns, file format
   untouched. Run: python3 -m unittest tests.test_interchange_fixes -v
"""
import csv
import json
import os
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def run_cli(*argv, state_dir=None):
    env = dict(os.environ)
    if state_dir:
        env["JDIT_STATE_DIR"] = state_dir
    proc = subprocess.run([str(ROOT / "jdit")] + list(argv),
                          capture_output=True, text=True, cwd=str(ROOT),
                          env=env, timeout=120)
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    return proc, data


def run_node(js):
    with tempfile.TemporaryDirectory() as tmp:
        js_path = pathlib.Path(tmp) / "check.js"
        js_path.write_text(js, encoding="utf-8")
        proc = subprocess.run(
            ["node", str(js_path), str(ROOT / "engine" / "jdit-engine.js")],
            capture_output=True, text=True, cwd=str(ROOT), timeout=120)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return proc.stdout


class TestDroppedRows(unittest.TestCase):
    def test_parsers_report_dropped_and_skipped(self):
        # 三个解析入口：异常丢弃列清单，空行/署名行进 skipped 不标异常
        # All three parsers: anomalous drops listed, blank/credit rows are
        # skipped without being flagged.
        js = r"""
const assert = require('assert');
const engine = require(process.argv[2]);
const eng = engine.loadEngine();
(async () => {
  const csv = 'Name,File Type,Camera,Reel/Tape,Shooting Date\n'
    + 'A001C001,mov,A,A001,2026-12-28\n'
    + 'still.jpg,jpg,A,A001,2026-12-28\n'
    + 'X001,mov,,,2026-12-28\n';
  const mat = await eng.parseMaterialCSV(
    { name: '20261228-Day1.csv', text: async () => csv });
  assert.strictEqual(mat.rows.length, 1);
  assert.deepStrictEqual(mat.droppedRows.map(d => [d.line, d.reason]),
    [[3, 'unsupported-file-type'], [4, 'missing-reel']]);
  assert.strictEqual(mat.rows[0]._origReelTape, 'A001');

  const script = eng.parseScriptCSV([
    ['Scene', 'Shot', 'Take', 'Filename', 'Comment'],
    ['1', '1', '1', 'A001C001', ''],
    ['', '', '', '', ''],
    ['', '', '', '', '场记：某人'],
    ['2', '1', '1', 'A001C002', '']]);
  assert.strictEqual(script.length, 2);
  assert.deepStrictEqual(script.droppedRows, []);
  assert.deepStrictEqual(script.skippedRows.map(d => d.reason),
    ['blank-row', 'metadata-row']);

  const camera = eng.parseCameraCSV([
    ['Filename', 'Scene'], ['A001C001', '1'], ['bad-name', '1']]);
  assert.strictEqual(camera.length, 1);
  assert.deepStrictEqual(camera.droppedRows.map(d => [d.line, d.reason]),
    [[3, 'invalid-filename']]);
  console.log('dropped js ok');
})().catch(e => { console.error(e); process.exit(1); });
"""
        self.assertIn("dropped js ok", run_node(js))

    def test_cli_material_build_and_ok_list_flag_dropped(self):
        # Silverstack CSV 混附属行：material build 与 ok-list 都列 dropped
        # 清单并退出码 1，文件照常生成。
        # Silverstack CSV with a sidecar row: material build and ok-list
        # both list dropped with exit code 1; outputs still generated.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            src = tmp / "20261228-Day1.csv"
            src.write_text(
                "Name,File Type,Camera,Scene,Shot,Take,Reel/Tape,Label,"
                "File Size,Shooting Day,Shooting Date\n"
                "A001C001,mov,A,1,1,1,A001,OK,100,Day 1,2026-12-28\n"
                "still.jpg,jpg,A,,,,,,0,Day 1,2026-12-28\n",
                encoding="utf-8")
            proc, data = run_cli("material", "build", "--csv", str(src),
                                 "--out", str(tmp / "index.xlsx"), "--json")
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            dropped = data["result"]["dropped"]
            self.assertEqual([(d["line"], d["reason"]) for d in dropped],
                             [(3, "unsupported-file-type")])
            self.assertTrue((tmp / "index.xlsx").is_file())

            proc, data = run_cli("sheets", "export", "ok-list",
                                 "--csv", str(src),
                                 "--out", str(tmp / "ok.csv"), "--json")
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertEqual(len(data["result"]["dropped"]), 1)
            with open(tmp / "ok.csv", encoding="utf-8-sig", newline="") as f:
                header = next(csv.reader(f))
            # 表头中英同格，13 列列序不变 / Bilingual headers, 13 cols same order
            self.assertEqual(header, [
                "素材名 Name", "场 Scene", "镜 Shot", "条 Take",
                "机位 Camera", "卷号 Reel", "Label", "Tags", "TC Start",
                "时长 Duration", "拍摄日 Shooting Day", "备注 Comment",
                "JD-ID"])


class TestColumnMappingAllFields(unittest.TestCase):
    def test_alias_single_source_and_all_fields_mappable(self):
        # 别名只在 Workbench 一份；engine 无第二份；映射字段覆盖全部解析字段
        # Aliases live only in the Workbench; engine has no second copy;
        # mapping fields cover every parser field.
        html = (ROOT / "workbench" / "J-DIT_Workbench.html").read_text(
            encoding="utf-8")
        engine_js = (ROOT / "engine" / "jdit-engine.js").read_text(
            encoding="utf-8")
        self.assertIn("JDIT_FIELD_ALIASES", html)
        self.assertNotIn("SCRIPT_FIELDS", engine_js)
        self.assertNotIn("CAMERA_FIELDS", engine_js)
        js = r"""
const assert = require('assert');
const engine = require(process.argv[2]);
const eng = engine.loadEngine();
assert.strictEqual(eng.JDIT_COLMAP_FIELDS.script.length, 14);
assert.strictEqual(eng.JDIT_COLMAP_FIELDS.camera.length, 29);
// 手动指定成绩/内容/ISO/光圈等非身份字段生效
// Manual assignment of non-identity fields (grade/content/ISO/T-stop) works.
const script = eng.parseScriptCSV([
  ['Scene', 'Shot', 'Take', 'Filename', 'X1', 'X2'],
  ['1', '1', '1', 'A001C001', 'KEEP', '开场']], { label: 4, comment: 5 });
assert.strictEqual(script[0].okNg, 'KEEP');
assert.strictEqual(script[0].comment, '开场');
const camera = eng.parseCameraCSV([
  ['Filename', 'Scene', 'X1', 'X2'],
  ['A001C001', '1', '800', '2.8']], { iso: 2, tStop: 3 });
assert.strictEqual(camera[0].iso, '800');
assert.strictEqual(camera[0].tStop, '2.8');
// 旧预设 lens 归一到 lensType / Legacy preset lens normalizes to lensType.
const legacy = eng.parseCameraCSV([
  ['Filename', 'Scene', 'X1'], ['A001C001', '1', 'Prime']], { lens: 2 });
assert.strictEqual(legacy[0].lensType, 'Prime');
console.log('colmap js ok');
"""
        self.assertIn("colmap js ok", run_node(js))

    def test_cli_map_preset_all_fields_and_inspect_same_aliases(self):
        # CLI 预设可存全部字段；场记预设拒绝摄影字段；inspect 与解析同口径
        # 认 Camera ID / Remarks。
        # CLI presets accept every field; a script preset rejects camera
        # fields; inspect recognizes Camera ID / Remarks like the parser.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            state = str(tmp / "state")
            proc, data = run_cli(
                "sheets", "map", "save", "--name", "全字段",
                "--script-map", "scene=0,shot=1,take=2,filename=3,label=4,comment=5",
                "--camera-map", "filename=0,scene=1,iso=2,tStop=3,zoom=4",
                "--json", state_dir=state)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(data["result"]["preset"]["camera"]["tStop"], 3)

            proc, _ = run_cli("sheets", "map", "save", "--name", "错字段",
                              "--script-map", "iso=0", "--json",
                              state_dir=state)
            self.assertEqual(proc.returncode, 2)

            cam = tmp / "camera.csv"
            cam.write_text(
                "Clip Name,Scene,Shot,Take,Camera ID,Lens,Focal Length,"
                "ISO,T-Stop,Frame Rate,White Balance,Shutter Angle,Filter,"
                "Remarks\n"
                "B002C001,12,3,1,B,Prime,35mm,800,2.8,24,5600K,172.8,"
                "ND0.6,ok\n", encoding="utf-8")
            proc, data = run_cli("sheets", "inspect", str(cam), "--json",
                                 state_dir=state)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            rec = data["result"]["recognized"]
            self.assertEqual(rec["cameraName"]["header"], "Camera ID")
            self.assertEqual(rec["notes"]["header"], "Remarks")
            self.assertEqual(data["result"]["dropped_rows"], [])


class TestDrylabReserved(unittest.TestCase):
    def test_reserved_columns_listed_file_format_unchanged(self):
        # Drylab 预留列明列 reserved_columns；文件头三行格式不变
        # Drylab reserved columns are listed; the file's header lines keep
        # their format.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            merged = tmp / "merged.csv"
            merged.write_text(
                "status,scene,shot,take,filename,reel,clip,cameraLabel,"
                "okNg,comment,notes,lens,iso,tStop,fps,colorTemperature,"
                "zoom,mismatchDesc,JD-ID\n"
                "matched,1,1,1,A001C001,A001,C001,A,OK,开场,,35mm,800,"
                "2.8,24,5600,35,,JD1-0000000000000000\n",
                encoding="utf-8")
            out = tmp / "drylab.csv"
            proc, data = run_cli("sheets", "export", "drylab",
                                 "--merged", str(merged),
                                 "--out", str(out), "--json")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            reserved = data["result"]["reserved_columns"]
            for col in ("pan", "tilt", "latitude", "longitude", "director",
                        "dit", "dop", "Color Tag"):
                self.assertIn(col, reserved)
            lines = out.read_text(encoding="utf-8").splitlines()
            self.assertTrue(lines[0].startswith("Drylab Set Report CSV"))
            self.assertIn("cameraLetter", lines[2])
            self.assertEqual(len(lines), 4)


if __name__ == "__main__":
    unittest.main()
