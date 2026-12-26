#!/usr/bin/env python3
"""英文表头合成样本回归（双语化第 6 批）：英文场记单/摄影单/Silverstack 导出
走同一套解析器合并，导出格式不变。样本全虚构，见
tests/fixtures/english-headers-20261226/README.md。
English-header synthetic regression (bilingual batch 6): English script report,
camera report and Silverstack export merge through the same parser with export
formats unchanged. Fully fictional samples; see the fixture README.en.md.

运行：python3 -m unittest tests.test_english_headers -v（项目根目录）
Run: python3 -m unittest tests.test_english_headers -v (project root).
"""
import csv
import json
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures" / "english-headers-20261226"
SCRIPT = FIX / "01-script-report-synthetic.csv"
CAMERA = FIX / "02-camera-report-synthetic.csv"
SILVERSTACK = FIX / "03-silverstack-export-synthetic.csv"


def run_cli(*argv):
    proc = subprocess.run(
        [str(ROOT / "jdit")] + list(argv),
        capture_output=True, text=True, cwd=str(ROOT))
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    return proc, data


class TestEnglishHeaders(unittest.TestCase):
    def test_inspect_recognizes_all_english_headers(self):
        # 两张英文单 inspect 全部表头都被识别，无未识别列、无警告
        # Inspect recognizes every English header on both sheets: no
        # unrecognized columns, no warnings.
        for path, kind in ((SCRIPT, "script"), (CAMERA, "camera")):
            proc, data = run_cli("sheets", "inspect", str(path), "--json")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            r = data["result"]
            self.assertEqual(r["kind"], kind)
            self.assertEqual(r["records"], 3)
            self.assertEqual(r["unrecognized"], [])
            self.assertEqual(r["warnings"], [])
        # 关键英文别名落到正确字段 / Key English aliases land on right fields
        _, data = run_cli("sheets", "inspect", str(CAMERA), "--json")
        rec = data["result"]["recognized"]
        self.assertEqual(rec["zoom"]["header"], "Focal Length")
        self.assertEqual(rec["colorTemperature"]["header"], "White Balance")
        self.assertEqual(rec["shutterAngle"]["header"], "Shutter Angle")
        self.assertNotIn("clip", rec)  # Clip Name 是文件名列 / filename column
        _, data = run_cli("sheets", "inspect", str(SCRIPT), "--json")
        rec = data["result"]["recognized"]
        self.assertEqual(rec["label"]["header"], "Rating")
        self.assertEqual(rec["atmosphere"]["header"], "Int/Ext")

    def test_merge_english_sheets(self):
        # 合并：matched 2 / script_only 1 / camera_only 1，未匹配退出码 1
        # Merge: matched 2 / script_only 1 / camera_only 1, exit 1 on unmatched.
        with tempfile.TemporaryDirectory() as tmp:
            out = str(pathlib.Path(tmp) / "merged.csv")
            proc, data = run_cli(
                "sheets", "merge", "--script", str(SCRIPT),
                "--camera", str(CAMERA), "--out", out,
                "--date", "2026-12-26", "--json")
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            r = data["result"]
            self.assertEqual((r["script"], r["camera"], r["merged"]), (3, 3, 4))
            self.assertEqual(r["stats"], {"matched": 2, "camera_only": 1,
                                           "script_only": 1})
            with open(out, encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
            by_name = {row["filename"]: row for row in rows}
            c1 = by_name["B002C001"]
            self.assertEqual(c1["status"], "matched")
            self.assertEqual(c1["clip"], "C001")  # 不是 B002C001 / not the filename
            self.assertEqual(c1["okNg"], "OK")    # Rating 列 / Rating column
            self.assertEqual(c1["comment"], "Wide master")
            self.assertEqual(c1["lens"], "Prime")
            self.assertEqual(c1["zoom"], "35mm")  # Focal Length，不是 Lens 类型
            self.assertEqual(c1["colorTemperature"], "5600K")  # White Balance
            self.assertEqual(c1["tStop"], "2.8")  # T-Stop
            self.assertEqual(c1["fps"], "24")     # Frame Rate
            self.assertTrue(c1["JD-ID"].startswith("JD1-"))
            self.assertEqual(by_name["B002C002"]["okNg"], "NG")
            self.assertEqual(by_name["B002C003"]["status"], "script_only")
            self.assertEqual(by_name["B002C003"]["okNg"], "KEEP")
            self.assertEqual(by_name["B002C004"]["status"], "camera_only")
            self.assertEqual(by_name["B002C004"]["zoom"], "50mm")

    def test_parser_fields_and_silverstack_export(self):
        # 解析器字段级断言 + Silverstack 英文导出素材行（含 wav 录音）
        # Field-level parser assertions + Silverstack English export rows
        # (including the wav sound row).
        js = r"""
const assert = require('assert');
const fs = require('fs');
const engine = require(process.argv[2]);
const eng = engine.loadEngine();
const script = eng.parseScriptCSV(engine.rowsOf(process.argv[3]));
assert.strictEqual(script.length, 3);
assert.strictEqual(script[0].okNg, 'OK');
assert.strictEqual(script[0].atmosphere, 'INT');
assert.strictEqual(script[0].shotSize, 'WS');
assert.strictEqual(script[0].cameraLetter, 'B');
const camera = eng.parseCameraCSV(engine.rowsOf(process.argv[4]));
assert.strictEqual(camera.length, 3);
assert.strictEqual(camera[0].clip, 'C001');
assert.strictEqual(camera[0].label, '');  // Focal Length 不得误配成成绩 / never a grade
assert.strictEqual(camera[0].zoom, '35mm');
assert.strictEqual(camera[0].lensType, 'Prime');
assert.strictEqual(camera[0].colorTemperature, '5600K');
assert.strictEqual(camera[0].shutterAngle, '172.8');
assert.strictEqual(camera[0].filters, 'ND0.6');
(async () => {
  const parsed = await eng.parseMaterialCSV({
    name: '03-silverstack-export-synthetic.csv',
    text: async () => fs.readFileSync(process.argv[5], 'utf8')});
  assert.strictEqual(parsed.rows.length, 3);
  const mov = parsed.rows.find(r => r.Name === 'B002C001');
  assert.strictEqual(mov.Label, 'OK');
  assert.strictEqual(mov['Reel/Tape'], 'B002');
  assert.strictEqual(mov['Shooting Day'], 'Day1');
  assert.ok(mov.jdId && mov.jdId.startsWith('JD1-'));
  const wav = parsed.rows.find(r => r['File Type'] === 'wav');
  assert.strictEqual(wav.isSound, true);
  assert.strictEqual(wav.reelName, 'S001');
  console.log('english-headers js ok');
})().catch(e => { console.error(e); process.exit(1); });
"""
        with tempfile.TemporaryDirectory() as tmp:
            js_path = pathlib.Path(tmp) / "check.js"
            js_path.write_text(js, encoding="utf-8")
            proc = subprocess.run(
                ["node", str(js_path), str(ROOT / "engine" / "jdit-engine.js"),
                 str(SCRIPT), str(CAMERA), str(SILVERSTACK)],
                capture_output=True, text=True, cwd=str(ROOT))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("english-headers js ok", proc.stdout)


if __name__ == "__main__":
    unittest.main()
