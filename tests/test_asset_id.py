#!/usr/bin/env python3
"""稳定内部 ID（借法1）回归：向量、冲突、旧数据补生成、CLI 累积更新。

规范：jdit-asset-v1|<拍摄日或空>|<卷号大写去空格>|<normalizeClip(Clip)>
FNV-1a 64 UTF-8 → JD1-<16 位小写十六进制>。JS（Workbench/engine）与
Python（CLI）两边实现同一规范，向量两边都测。
Stable internal ID regression: vectors, conflicts, legacy backfill, CLI accumulation updates.
Spec: jdit-asset-v1|<shooting day or empty>|<reel uppercased, spaces
stripped>|<normalizeClip(Clip)>, FNV-1a 64 UTF-8 -> JD1-<16 lowercase hex>. JS
(Workbench/engine) and Python (CLI) implement the same spec; vectors tested on both sides.
"""
import importlib.util
import json
import os
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SMOKE = ROOT / 'tests' / 'fixtures' / 'mcp-smoke-20261218'

spec = importlib.util.spec_from_file_location('jdit_cli', ROOT / 'cli' / 'jdit.py')
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)

VECTORS = [
    ('2025-02-24', 'A001', 'C001', 'JD1-99b25e0a4a397f02'),
    ('2025-02-25', 'A001', 'C001', 'JD1-677464b8ef8733f9'),
    ('', 'A001', 'C014', 'JD1-8cd90edd3828672d'),
]


class TestPythonAssetId(unittest.TestCase):
    def test_vectors(self):
        for date, reel, clip, expected in VECTORS:
            self.assertEqual(cli.jd_asset_id(date, reel, clip), expected)

    def test_input_normalization(self):
        # 日期兼容 20250224 与 2025-02-24；卷号去空格大写；Clip 纯数字补 C001
        # Dates accept 20250224 and 2025-02-24; reel spaces stripped + uppercased; pure-numeric
        # clip padded to C001.
        self.assertEqual(cli.jd_asset_id('20250224', ' a001 ', '1'),
                         'JD1-99b25e0a4a397f02')
        self.assertEqual(cli.normalize_shooting_date('20260101-Day001'), '2026-01-01')
        self.assertEqual(cli.normalize_shooting_date('2025-13-40'), '')
        self.assertIsNone(cli.jd_asset_id('2025-02-24', 'A001', ''))
        self.assertIsNone(cli.jd_asset_id('2025-02-24', 'A001', None))

    def test_clip_from_asset_name(self):
        self.assertEqual(cli.clip_from_asset_name('A003C001_26082335', 'A003'), 'C001')
        self.assertEqual(cli.clip_from_asset_name('A0494C014.mov', 'A0494'), 'C014')
        self.assertEqual(cli.clip_from_asset_name('soundroll.wav', 'S001'), '')

    def test_stored_id_wins_and_provisional(self):
        row = {'jdId': 'JD1-99b25e0a4a397f02', 'Name': 'A999C009',
               'reelName': 'A999', 'Scene': '2'}
        self.assertEqual(cli.ensure_material_asset_id(row, '2026-01-01'),
                         'JD1-99b25e0a4a397f02')  # 字段修正不重新生成 / Field fixes never regenerate
        row2 = {'Name': 'ambience.wav', 'reelName': 'S001', 'Scene': '1'}
        jd = cli.ensure_material_asset_id(row2, '2026-01-01')
        self.assertTrue(jd.startswith('JD1-TMP-'))
        self.assertTrue(row2['_idProvisional'])
        row2['Name'] = 'A001C001'  # Clip 补齐后升级正式 ID / Clip completed -> upgrade to formal ID
        row2['reelName'] = 'A001'
        self.assertEqual(cli.ensure_material_asset_id(row2, '2025-02-24'),
                         'JD1-99b25e0a4a397f02')
        self.assertNotIn('_idProvisional', row2)

    def test_conflict_detection(self):
        rows = [
            {'jdId': 'JD1-99b25e0a4a397f02', 'Scene': '1', 'Shot': '1', 'Take': '1',
             'TC Start': '01:00:00:00'},
            {'jdId': 'JD1-99b25e0a4a397f02', 'Scene': '9', 'Shot': '1', 'Take': '1',
             'TC Start': '02:00:00:00'},
            {'jdId': 'JD1-677464b8ef8733f9', 'Scene': '1', 'Shot': '1', 'Take': '1'},
        ]
        conflicts = cli.asset_id_conflicts(rows)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(set(conflicts[0]['fields']), {'scene', 'tc'})
        # 同 ID 同场镜条不冲突；空值不算不一致
        # Same ID, same scene/shot/take: no conflict; empty values are not mismatches.
        rows[1]['Scene'] = '01'
        rows[1]['TC Start'] = ''
        self.assertEqual(cli.asset_id_conflicts(rows), [])


JS_TEST = r'''
const assert = require('assert');
const engine = require(process.argv[2]);
const eng = engine.loadEngine();

// 向量（与 Python 同一组）
assert.strictEqual(eng.jdAssetId('2025-02-24', 'A001', 'C001'), 'JD1-99b25e0a4a397f02');
assert.strictEqual(eng.jdAssetId('20250225', ' a001 ', '1'), 'JD1-677464b8ef8733f9');
assert.strictEqual(eng.jdAssetId('', 'A001', 'C014'), 'JD1-8cd90edd3828672d');
assert.strictEqual(eng.jdAssetId('2025-02-24', 'A001', ''), null);
assert.strictEqual(eng.normalizeShootingDate('20260101-Day001'), '2026-01-01');

// 已存 ID 优先；无 Clip 临时 ID，补齐后升级
const stored = { jdId: 'JD1-99b25e0a4a397f02', reel: 'A999', clip: 'C009' };
assert.strictEqual(eng.ensureRecordAssetId(stored, '2026-01-01'), 'JD1-99b25e0a4a397f02');
const prov = { reel: 'A001', clip: '', scene: '1' };
const provId = eng.ensureRecordAssetId(prov, '2025-02-24', 'seed1');
assert.ok(provId.startsWith('JD1-TMP-') && prov._idProvisional === true);
prov.clip = 'C001';
assert.strictEqual(eng.ensureRecordAssetId(prov, '2025-02-24'), 'JD1-99b25e0a4a397f02');
assert.strictEqual(prov._idProvisional, undefined);

// 匹配行用摄影侧身份（场记侧卷/Clip 写错也不影响）；合并行 id 即 jdId
eng.setRecords(
  [{ id: 'script_0_x', source: 'script', scene: '1', shot: '1', take: '1', reel: 'A999', clip: 'C009', filename: 'A001C001' }],
  [{ id: 'camera_0_x', source: 'camera', scene: '1', shot: '1', take: '1', reel: 'A001', clip: 'C001', filename: 'A001C001' }]);
let merged = eng.mergeRecords('2025-02-24');
assert.strictEqual(merged.length, 1);
assert.strictEqual(merged[0].jdId, 'JD1-99b25e0a4a397f02');
assert.strictEqual(merged[0].id, merged[0].jdId);
assert.strictEqual(merged[0].status, 'matched');

// 仅场记行用自身卷/Clip；无 Clip 给临时 ID
eng.setRecords([
  { id: 's1', source: 'script', scene: '1', shot: '1', take: '1', reel: 'A001', clip: 'C014', filename: 'A001C014' },
  { id: 's2', source: 'script', scene: '2', shot: '1', take: '1', reel: '', clip: '', filename: '' },
], []);
merged = eng.mergeRecords('');
assert.strictEqual(merged[0].jdId, 'JD1-8cd90edd3828672d');
assert.ok(merged[1].jdId.startsWith('JD1-TMP-') && merged[1]._idProvisional === true);
assert.strictEqual(merged[1].id, merged[1].jdId);

// 同 ID 但场不一致 → 冲突标记进异常描述，不用序号后缀消解
eng.setRecords([], [
  { id: 'c1', source: 'camera', scene: '1', shot: '1', take: '1', reel: 'A001', clip: 'C001', filename: 'A001C001', cameraStart: '01:00:00:00' },
  { id: 'c2', source: 'camera', scene: '9', shot: '1', take: '1', reel: 'A001', clip: 'C001', filename: 'A001C001', cameraStart: '02:00:00:00' },
]);
merged = eng.mergeRecords('2025-02-24');
assert.strictEqual(merged.length, 2);
assert.strictEqual(merged[0].jdId, merged[1].jdId);
assert.ok(merged.every(r => r._idConflict && r.mismatchDesc.includes('ID冲突')));
const conflicts = eng.detectAssetIdConflicts(merged);
assert.strictEqual(conflicts.length, 1);
assert.deepStrictEqual(Object.keys(conflicts[0].fields).sort(), ['scene', 'tc']);

// 旧数据补生成：日期取文件夹名；第二次补 0 条；已存 ID 不被覆盖
const folderData = { f1: {
  scriptRecords: [{ scene: '1', reel: 'A001', clip: 'C001', filename: 'A001C001' }],
  cameraRecords: [{ scene: '1', reel: 'A999', clip: 'C009', jdId: 'JD1-99b25e0a4a397f02' }],
  mergedRecords: [{ scene: '2', reel: '', clip: '' }],
} };
const projects = [{ id: 'p1', folders: [{ id: 'f1', name: '2025-02-24' }] }];
assert.strictEqual(eng.backfillAssetIds(folderData, projects), 2);
assert.strictEqual(folderData.f1.scriptRecords[0].jdId, 'JD1-99b25e0a4a397f02');
assert.strictEqual(folderData.f1.cameraRecords[0].jdId, 'JD1-99b25e0a4a397f02');
assert.ok(folderData.f1.mergedRecords[0]._idProvisional);
assert.strictEqual(eng.backfillAssetIds(folderData, projects), 0);

// 素材导入生成 jdId；OK 清单末尾 JD-ID 列
(async () => {
  const csv = 'Name,File Type,Camera,Scene,Shot,Take,Reel/Tape,File Size,Shooting Day,Shooting Date,Label,TC Start\n' +
    'A001C001,mov,A,1,1,1,A001,1000,Day1,2025-02-24,OK,01:00:00:00\n';
  const parsed = await eng.parseMaterialCSV({ name: '20250224-Day1.csv', text: async () => csv });
  assert.strictEqual(parsed.rows[0].jdId, 'JD1-99b25e0a4a397f02');
  eng.miState.rows = parsed.rows;
  let captured = null;
  eng.setDownloadCapture((content, filename) => { captured = content; });
  eng.exportOkList();
  const lines = captured.replace(/^\ufeff/, '').trim().split(/\r?\n/);
  assert.ok(lines[0].endsWith(',JD-ID'), lines[0]);
  assert.ok(lines[1].endsWith(',JD1-99b25e0a4a397f02'), lines[1]);
  console.log('asset id js ok');
})().catch(e => { console.error(e); process.exit(1); });
'''


class TestJsAssetId(unittest.TestCase):
    def test_js_logic_via_engine(self):
        with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False,
                                         encoding='utf-8') as f:
            f.write(JS_TEST)
            tmp = f.name
        proc = subprocess.run(['node', tmp, str(ROOT / 'engine' / 'jdit-engine.js')],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn('asset id js ok', proc.stdout)

    def test_export_column_boundaries(self):
        html = (ROOT / 'workbench' / 'J-DIT_Workbench.html').read_text(encoding='utf-8')
        # 素材搜索表成品格式不加 JD-ID：成品导出函数段内无 JD-ID
        # Finished material-index format gains no JD-ID: none inside the finished-export function
        # section.
        start = html.rindex('function exportMaterialIndexXLSXFrom')
        segment = html[start:start + 6000]
        self.assertIn("'文件夹名', '卡张数 '", segment)
        self.assertNotIn('JD-ID', segment)
        engine = (ROOT / 'engine' / 'jdit-engine.js').read_text(encoding='utf-8')
        # Silverstack 导入 CSV 列不变；合并 CSV 末尾 JD-ID
        # Silverstack import CSV columns unchanged; merged CSV ends with JD-ID.
        self.assertIn("const cols = ['Name','Scene','Shot','Take','Camera','Label',"
                      "'Comment','Notes','Reel/Tape','Shooting Date'];", engine)
        self.assertIn("'mismatchDesc','JD-ID'", engine)


class TestCliAssetId(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='jdit-asset-test-')
        self.env = dict(os.environ, JDIT_STATE_DIR=os.path.join(self.tmp, 'state'))

    def run_cli(self, *args):
        proc = subprocess.run([str(ROOT / 'jdit'), *args, '--json'],
                              capture_output=True, text=True, env=self.env, timeout=180)
        return proc, json.loads(proc.stdout)

    def test_material_append_update_conflict_search(self):
        csv_file = str(SMOKE / '03-Silverstack导出-合成测试.csv')
        proc, data = self.run_cli('material', 'append', '--day', '2026-12-18',
                                  '--csv', csv_file)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual((data['result']['added'], data['result']['updated']), (2, 0))

        # 同 ID 内容变化（加 Comment 列）→ 更新，不新增
        # Same ID, content changed (Comment column added) -> update, not insert.
        changed = os.path.join(self.tmp, 'changed.csv')
        lines = pathlib.Path(csv_file).read_text(encoding='utf-8').strip().splitlines()
        pathlib.Path(changed).write_text(
            lines[0] + ',Comment\n' + lines[1] + ',新备注\n' + lines[2] + ',\n',
            encoding='utf-8')
        proc, data = self.run_cli('material', 'append', '--day', '2026-12-18',
                                  '--csv', changed)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual((data['result']['added'], data['result']['updated'],
                          data['result']['duplicates']), (0, 2, 0))

        # 同 ID 场号冲突 → 退出码 1、冲突清单、原行不更新
        # Same ID, scene conflict -> exit 1, conflict list, original row not updated.
        conflict = os.path.join(self.tmp, 'conflict.csv')
        pathlib.Path(conflict).write_text(
            lines[0] + '\n' + lines[1].replace(',1,1,1,', ',9,1,1,') + '\n',
            encoding='utf-8')
        proc, data = self.run_cli('material', 'append', '--day', '2026-12-18',
                                  '--csv', conflict)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertEqual(len(data['result']['conflicts']), 1)
        expected_id = cli.jd_asset_id('2026-12-18', 'A001', 'C001')
        self.assertEqual(data['result']['conflicts'][0]['jd_id'], expected_id)

        # search 带 jd_id 且可按 JD-ID 搜；场号仍是原值 1（冲突未覆盖）
        # search carries jd_id and finds by JD-ID; scene stays original 1 (conflict did not
        # overwrite).
        proc, data = self.run_cli('material', 'search', expected_id)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(data['result']['hits'], 1)
        item = data['result']['items'][0]
        self.assertEqual(item['jd_id'], expected_id)
        self.assertEqual(item['scene'], '1')

    def test_sheets_merge_jd_id_column_and_check_conflict(self):
        out = os.path.join(self.tmp, 'merged.csv')
        proc, data = self.run_cli(
            'sheets', 'merge',
            '--script', str(SMOKE / '01-场记单-合成测试.csv'),
            '--camera', str(SMOKE / '02-摄影场记单-合成测试.csv'),
            '--out', out, '--date', '2025-02-24')
        self.assertIn(proc.returncode, (0, 1), proc.stdout + proc.stderr)
        header = pathlib.Path(out).read_text(encoding='utf-8-sig').splitlines()[0]
        self.assertTrue(header.endswith(',JD-ID'), header)
        self.assertIn('conflicts', data['result'])

        # sheets check：同 JD-ID 场不一致进 id_conflicts
        # sheets check: same JD-ID with differing scene lands in id_conflicts.
        bad = os.path.join(self.tmp, 'bad-merged.csv')
        pathlib.Path(bad).write_text(
            'status,scene,shot,take,filename,reel,clip,JD-ID\n'
            'matched,1,1,1,A001C001,A001,C001,JD1-99b25e0a4a397f02\n'
            'matched,9,1,1,A001C001,A001,C001,JD1-99b25e0a4a397f02\n',
            encoding='utf-8')
        proc, data = self.run_cli('sheets', 'check', '--merged', bad)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(len(data['result']['id_conflicts']), 1)
        self.assertEqual(data['result']['id_conflicts'][0]['jd_id'],
                         'JD1-99b25e0a4a397f02')


if __name__ == '__main__':
    unittest.main(verbosity=2)
