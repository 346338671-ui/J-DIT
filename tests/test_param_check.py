#!/usr/bin/env python3
"""摄影机参数异常检查：正常调整不刷屏、突变全抓住、缺字段明确跳过。
Camera-parameter anomaly check: normal adjustments stay quiet, mutations all caught, missing
fields explicitly skipped.
"""
import csv
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COLS = ['status', 'scene', 'shot', 'take', 'filename', 'reel', 'clip', 'cameraLabel',
        'okNg', 'comment', 'notes', 'lens', 'iso', 'tStop', 'fps',
        'colorTemperature', 'zoom', 'mismatchDesc', 'JD-ID']


def row(scene, take, cam, iso, wb, tstop, zoom):
    return dict(status='matched', scene=scene, shot='1', take=str(take),
                filename='%s001C%03d' % (cam, take), reel='%s001' % cam,
                clip='C%03d' % take, cameraLabel=cam, okNg='OK', comment='',
                notes='', lens='', iso=iso, tStop=tstop, fps=24,
                colorTemperature=wb, zoom=zoom, mismatchDesc='',
                **{'JD-ID': 'JD1-test-%s-%s-%s' % (scene, cam, take)})


class TestParamCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='jdit-param-test-')
        self.env = dict(os.environ, JDIT_STATE_DIR=os.path.join(self.tmp, 'state'))

    def write_merged(self, rows, name='merged.csv'):
        p = os.path.join(self.tmp, name)
        with open(p, 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.DictWriter(f, fieldnames=COLS)
            w.writeheader()
            w.writerows(rows)
        return p

    def run_cli(self, *args):
        proc = subprocess.run([str(ROOT / 'jdit'), *args, '--json'],
                              capture_output=True, text=True, env=self.env, timeout=180)
        return proc, json.loads(proc.stdout)

    def test_mutation_caught_normal_adjust_ignored(self):
        rows = [row('1', 1, 'A', 800, 3200, 2.8, 35),
                row('1', 2, 'A', 800, 3200, 2.8, 35),
                row('1', 3, 'A', 1000, 3400, 3.2, 40),   # 正常微调，不报 / normal tweak, not reported
                row('1', 4, 'A', 800, 3200, 2.8, 35),
                row('1', 5, 'A', 6400, 5600, 8, 85),      # 四项全突变 / all four mutated
                row('2', 1, 'B', 12800, 9000, 16, 200),   # 单条组不报 / single-item group not reported
                row('3', 1, 'A', 800, 3200, 2.8, 35),     # 两条组不报 / two-item group not reported
                row('3', 2, 'A', 6400, 3200, 2.8, 35)]
        merged = self.write_merged(rows)
        out = os.path.join(self.tmp, 'anomalies.csv')
        proc, payload = self.run_cli('sheets', 'check-params', '--merged', merged,
                                     '--out', out)
        self.assertEqual(proc.returncode, 1)
        result = payload['result']
        fields = sorted(a['field'] for a in result['anomalies'])
        self.assertEqual(fields, ['colorTemperature', 'iso', 'tStop', 'zoom'])
        self.assertTrue(all(a['take'] == '5' and a['jd_id'] for a in result['anomalies']))
        # 合并数据没有快门字段：明确跳过，不编造
        # Merged data has no shutter field: explicitly skipped, never invented.
        self.assertEqual([s['field'] for s in result['skippedFields']], ['shutter'])
        with open(out, encoding='utf-8-sig') as f:
            exported = list(csv.DictReader(f))
        self.assertEqual(len(exported), 4)

    def test_clean_group_exit_zero_and_thresholds_adjustable(self):
        rows = [row('1', i, 'A', 800, 3200, 2.8, 35) for i in range(1, 5)]
        rows.append(row('1', 5, 'A', 1600, 3200, 2.8, 35))  # ISO 差 1 档，默认不报 / ISO off by 1 stop: not reported by default
        merged = self.write_merged(rows)
        proc, payload = self.run_cli('sheets', 'check-params', '--merged', merged)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(payload['result']['anomalies'], [])
        # 阈值收紧到 1 档就报
        # Tighten threshold to 1 stop and it reports
        proc, payload = self.run_cli('sheets', 'check-params', '--merged', merged,
                                     '--iso-stops', '1')
        self.assertEqual(proc.returncode, 1)
        self.assertEqual([a['field'] for a in payload['result']['anomalies']], ['iso'])

    def test_missing_params_not_reported(self):
        rows = [row('1', i, 'A', '', '', '', '') for i in range(1, 5)]
        merged = self.write_merged(rows)
        proc, payload = self.run_cli('sheets', 'check-params', '--merged', merged)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(payload['result']['anomalies'], [])
        self.assertEqual(len(payload['result']['skippedFields']), 5)


if __name__ == '__main__':
    unittest.main()
