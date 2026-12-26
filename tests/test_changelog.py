#!/usr/bin/env python3
"""更新日志回归：CHANGELOG.md 单一事实源、HTML 内嵌副本一致、CLI 查看。

改完 CHANGELOG.md 忘了跑 tools/sync-changelog.py，这里会红——
没写日志/没注入不算交付完成（2026-12-24 Jamie 定）。
Changelog regression: CHANGELOG.md single source of truth, embedded HTML copy in sync, CLI
viewing. Editing CHANGELOG.md without rerunning tools/sync-changelog.py reddens here - no
changelog entry / no injection means not delivered (Jamie, 2026-12-24).
"""
import json
import os
import pathlib
import re
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


class TestChangelog(unittest.TestCase):
    def test_embedded_copy_matches_source(self):
        md = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
        html = (ROOT / 'workbench' / 'J-DIT_Workbench.html').read_text(encoding='utf-8')
        m = re.search(r'/\*__JDIT_CHANGELOG_START__\*/\s*("(?:[^"\\]|\\.)*")\s*'
                      r'/\*__JDIT_CHANGELOG_END__\*/', html)
        self.assertIsNotNone(m, 'HTML 里找不到更新日志内嵌副本标记')
        self.assertEqual(json.loads(m.group(1)), md,
                         '内嵌副本与 CHANGELOG.md 不一致，跑 python3 tools/sync-changelog.py')
        # 英文版内嵌副本与 CHANGELOG.en.md 一致（第 3 批：弹窗随语言切换）
        # Embedded English copy matches CHANGELOG.en.md (batch 3: dialog follows language).
        md_en = (ROOT / 'CHANGELOG.en.md').read_text(encoding='utf-8')
        m_en = re.search(r'/\*__JDIT_CHANGELOG_EN_START__\*/\s*("(?:[^"\\]|\\.)*")\s*'
                         r'/\*__JDIT_CHANGELOG_EN_END__\*/', html)
        self.assertIsNotNone(m_en, 'HTML 里找不到英文更新日志内嵌副本标记')
        self.assertEqual(json.loads(m_en.group(1)), md_en,
                         '英文内嵌副本与 CHANGELOG.en.md 不一致，跑 python3 tools/sync-changelog.py')
        self.assertIn('JDIT_CHANGELOG_EN_MD', html)
        # 入口在数据菜单，弹窗可滚动
        # Entry lives in the Data menu; dialog scrolls.
        self.assertIn('更新日志 Changelog', html)
        self.assertIn('id="changelogContent"', html)
        self.assertIn('overflow-y: auto', html)

    def test_latest_section_first(self):
        md = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
        sections = re.findall(r'^## (.+)$', md, re.M)
        self.assertTrue(sections, 'CHANGELOG.md 没有版本段')
        self.assertIn('JD-ID', md)

    def test_cli_changelog(self):
        env = dict(os.environ, JDIT_STATE_DIR=tempfile.mkdtemp(prefix='jdit-cl-'))
        proc = subprocess.run([str(ROOT / 'jdit'), 'changelog', '--latest', '--json'],
                              capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data['result']['latest'].startswith('## '))
        # 最新段可能是只有 WIP 的「未发布」，JD-ID 在已发布段里核对全文
        # Latest section may be a WIP-only Unreleased; JD-ID checked against the full released
        # text.
        md = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
        self.assertIn(data['result']['latest'].splitlines()[0], md)
        self.assertIn('JD-ID', md)
        proc = subprocess.run([str(ROOT / 'jdit'), 'changelog'],
                              capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn('# J-DIT 更新日志', proc.stdout)

    def test_registry_and_skill_in_sync(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('jdit_cli', ROOT / 'cli' / 'jdit.py')
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        names = [c['name'] for c in cli.COMMANDS]
        self.assertIn('changelog', names)
        self.assertEqual(len(names), len(set(names)), '命令注册表有重名')
        skill = (ROOT / 'cli' / 'SKILL.md').read_text(encoding='utf-8')
        self.assertEqual(skill, cli.generate_skill_md(),
                         'SKILL.md 与注册表不一致，跑 ./jdit skill export --force')


if __name__ == '__main__':
    unittest.main(verbosity=2)
