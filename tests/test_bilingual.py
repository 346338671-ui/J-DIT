#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""双语化校验（2026-12-26 Jamie 拍板：公开仓全部中英文）。

规矩见 docs/同步流程.md「双语规矩」：新增/修改对外文档中英同批，
英文版并列命名（英文名 + .en 后缀），中英标题层级一致。

本文件维护对外文档中英映射表 DOC_PAIRS：enabled=True 的才校验，
随批次逐项启用；未启用的只登记、不校验，测试不会因此变红。
新文档对先登记进映射表，英文版交付时把 enabled 改 True。

分批启用状态：
- 第 0+1 批：对外文档成对存在 + 标题层级一致。
- 第 2 批（本批）：CLI 每条命令 description_en 与参数 description_en 非空、
  SKILL.md/SKILL.en.md 成对、CHANGELOG 中英版本号一致、--lang en 输出英文。
- 第 3 批：界面 i18n 字典中英 key 一致、data-i18n/t() 引用 key 存在、
  系统设置（语言两档+颜色三档）入口存在。
- 第 4 批：Analyzer + 重命名 GUI 字典中英 key 一致、t() 引用存在、
  无字典外中文字符串、系统设置入口与持久化、无头运行时语言/调色板。
- 第 5 批：代码注释/docstring 中英并列（静态审查，无新增开关）。
- 第 6 批（收尾）：英文表头合成样本成对登记；脚本输出中英并列；
  英文表头合并流程见 tests/test_english_headers.py。

运行：python3 -m unittest tests.test_bilingual -v（项目根目录）
Bilingual audit (2026-12-26, Jamie's call: the public repo is fully zh/en). Rules in
docs/Sync-Process.en.md 'Bilingual rules': new/changed public docs land zh+en in the same batch,
English files parallel-named (English name + .en), heading levels aligned. This file holds the
DOC_PAIRS map: only enabled=True pairs are checked, enabled batch by batch; disabled pairs are
registered only and never redden the suite. Register new pairs first; flip enabled when the
English edition lands. Batch status: 0+1 doc pairs exist + heading parity; 2 CLI description_en
for every command/parameter, SKILL.md/SKILL.en.md pair, CHANGELOG version parity, --lang en
English output; 3 UI i18n dictionary key parity, data-i18n/t() keys exist, System Settings (3
language + 3 appearance tiers) entry exists; 4 Analyzer + Rename GUI dictionary parity, t() keys
exist, no stray Chinese literals, settings entry + persistence, headless language/palette;
5 bilingual code comments/docstrings (static audit, no new switch); 6 (wrap-up)
English-header synthetic samples registered as a pair, bilingual script output,
English-header merge flow in tests/test_english_headers.py. Run:
python3 -m unittest tests.test_bilingual -v (project root).
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent

# (中文文件, 英文文件, enabled, 备注)
# (Chinese file, English file, enabled, note)
DOC_PAIRS = [
    ("README.md", "README.en.md", True,
     "源仓中文版是内部单一事实源说明，与对外英文版非逐节对应，"
     "标题层级校验在源仓自动跳过（见 INTERNAL_README_MARKER）"),
    ("docs/同步流程.md", "docs/Sync-Process.en.md", True, ""),
    ("docs/未来系统蓝图.md", "docs/Future-System-Blueprint.en.md", True, ""),
    ("docs/界面规范.md", "docs/UI-Guidelines.en.md", True, "界面去AI味规范"),
    ("docs/J-DIT开放格式规范.md", "docs/J-DIT-Open-Format-Spec.en.md", True,
     "开放格式规范草案"),
    ("docs/J-DIT互通审计-2026-12-28.md",
     "docs/J-DIT-Interchange-Audit-2026-12-28.en.md", True, "互通审计清单"),
    ("CONTRIBUTING.md", "CONTRIBUTING.en.md", True, ""),
    ("docs/J-DIT-CLI命令清单设计.md",
     "docs/J-DIT-CLI-Command-Design.en.md", True, ""),
    ("cli/README.md", "cli/README.en.md", True, ""),
    ("J-DIT重命名/API_CONTRACT.md",
     "J-DIT重命名/API-CONTRACT.en.md", True, ""),
    ("J-DIT重命名/scripts/BUILD.md",
     "J-DIT重命名/scripts/BUILD.en.md", True, ""),
    ("lua/Silverstack安装说明.md", "lua/Silverstack-Install.en.md", True, ""),
    ("workbench/使用说明.txt", "workbench/User-Guide.en.txt", True, ""),
    ("J-DIT重命名/使用说明.txt", "J-DIT重命名/User-Guide.en.txt", True, ""),
    ("J-DIT重命名/tests/README.md",
     "J-DIT重命名/tests/README.en.md", True, ""),
    ("engine/README.md", "engine/README.en.md", True, ""),
    ("tests/fixtures/mcp-smoke-20261218/README.md",
     "tests/fixtures/mcp-smoke-20261218/README.en.md", True, ""),
    # 以下随后续批次启用，英文版交付时改 True
    # Enabled by later batches; flip to True when the English edition lands.
    ("tests/fixtures/english-headers-20261226/README.md",
     "tests/fixtures/english-headers-20261226/README.en.md", True, "第 6 批：英文表头样本"),
    ("cli/SKILL.md", "cli/SKILL.en.md", True, "第 2 批：生成器双输出"),
    ("CHANGELOG.md", "CHANGELOG.en.md", True, "第 2 批"),
]

# 源仓 README.md 是内部说明（含此标记），不是对外中文版；
# 对外中文版在干净仓，标题层级与英文版逐节对应、照常校验。
# Source-repo README.md is internal notes (carries this marker), not the public Chinese edition;
# the public Chinese edition lives in the clean repo with section-by-section heading parity and is
# checked as usual.
INTERNAL_README_MARKER = "单一事实源规则"

# 分批启用开关：对应批次落地时改 True，不要提前打开
# Per-batch switches: flip when the batch lands, never early.
CHANGELOG_EN_ENABLED = True       # 第 2 批已交付 CHANGELOG.en.md / Batch 2 delivered CHANGELOG.en.md
CLI_DESCRIPTION_EN_ENABLED = True   # 第 2 批已补齐 description_en / Batch 2 completed description_en
UI_DICT_ENABLED = True            # 第 3 批已交付界面 i18n 字典 / Batch 3 delivered the UI i18n dictionary
GUI_DICT_ENABLED = True           # 第 4 批已交付两 GUI i18n 字典 / Batch 4 delivered both GUI i18n dictionaries


def heading_levels_md(text):
    """Markdown 标题层级序列，跳过围栏代码块里的 #。
    Markdown heading-level sequence, skipping # inside fenced code blocks.
    """
    levels = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = re.match(r"^(#{1,6})\s+\S", line)
        if m:
            levels.append(len(m.group(1)))
    return levels


def section_count_txt(text, lang):
    """纯文本说明的节数：中文版【节名】行，英文版[SECTION]行。
    Plain-text guide section count: Chinese 【section】 lines, English [SECTION] lines.
    """
    if lang == "zh":
        return len(re.findall(r"^【.+】\s*$", text, re.M))
    return len(re.findall(r"^\[.+\]\s*$", text, re.M))


def changelog_versions(text):
    """CHANGELOG 的版本号序列，如 ['v0.1.0']（未发布段不计）。
    CHANGELOG version sequence, e.g. ['v0.1.0'] (Unreleased excluded).
    """
    return re.findall(r"^##\s+(v\d+\.\d+\.\d+)", text, re.M)


class TestBilingualDocs(unittest.TestCase):
    def test_enabled_pairs_exist(self):
        for zh, en, enabled, _note in DOC_PAIRS:
            if not enabled:
                continue
            with self.subTest(pair=(zh, en)):
                self.assertTrue((ROOT / zh).is_file(),
                                "中文版缺失：%s" % zh)
                self.assertTrue((ROOT / en).is_file(),
                                "英文版缺失：%s（中文版 %s 已启用双语）"
                                % (en, zh))

    def test_enabled_pairs_heading_levels_match(self):
        for zh, en, enabled, _note in DOC_PAIRS:
            if not enabled:
                continue
            zh_path, en_path = ROOT / zh, ROOT / en
            if not (zh_path.is_file() and en_path.is_file()):
                continue  # 缺失由 test_enabled_pairs_exist 报 / Missing files are reported by test_enabled_pairs_exist
            zh_text = zh_path.read_text(encoding="utf-8")
            en_text = en_path.read_text(encoding="utf-8")
            with self.subTest(pair=(zh, en)):
                if zh == "README.md" and INTERNAL_README_MARKER in zh_text:
                    continue  # 源仓内部版，见映射表备注 / Source-repo internal edition; see map note
                if zh.endswith(".txt"):
                    self.assertEqual(
                        section_count_txt(zh_text, "zh"),
                        section_count_txt(en_text, "en"),
                        "节数不一致：%s vs %s" % (zh, en))
                else:
                    self.assertEqual(
                        heading_levels_md(zh_text),
                        heading_levels_md(en_text),
                        "标题层级序列不一致：%s vs %s" % (zh, en))


class TestBilingualChangelog(unittest.TestCase):
    def test_changelog_versions_match(self):
        if not CHANGELOG_EN_ENABLED:
            self.skipTest("CHANGELOG_EN_ENABLED 未打开")
        zh = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        en = (ROOT / "CHANGELOG.en.md").read_text(encoding="utf-8")
        self.assertEqual(changelog_versions(zh), changelog_versions(en),
                         "CHANGELOG 中英版本号不一致")


class TestBilingualCli(unittest.TestCase):
    def test_cli_description_en_nonempty(self):
        if not CLI_DESCRIPTION_EN_ENABLED:
            self.skipTest("CLI_DESCRIPTION_EN_ENABLED 未打开")
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "jdit_cli", ROOT / "cli" / "jdit.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        missing = [c["name"] for c in cli.COMMANDS
                   if not str(c.get("description_en") or "").strip()]
        self.assertEqual(missing, [],
                         "以下命令缺 description_en：%s" % missing)
        missing_params = ["%s %s" % (c["name"], p["name"])
                          for c in cli.COMMANDS for p in c["params"]
                          if not str(p.get("description_en") or "").strip()]
        self.assertEqual(missing_params, [],
                         "以下参数缺 description_en：%s" % missing_params)

    def test_lang_en_and_zh_outputs(self):
        # --lang en：capabilities/schema/help 英文；默认 zh 保持中文。
        # --json 键名与退出码不随语言变。
        # --lang en: capabilities/schema/help in English; default zh stays Chinese. --json keys
        # and exit codes never change with language.
        import json
        import os
        import subprocess
        import tempfile
        env = dict(os.environ, JDIT_STATE_DIR=tempfile.mkdtemp(prefix="jdit-lang-"))
        env.pop("JDIT_LANG", None)
        jdit = str(ROOT / "jdit")
        proc = subprocess.run([jdit, "--lang", "en", "capabilities", "--json"],
                              capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["result"]["lang"], "en")
        self.assertTrue(all(c["description"] == c["description_en"]
                            for c in data["result"]["commands"]))
        proc = subprocess.run([jdit, "capabilities", "--json"],
                              capture_output=True, text=True, env=env, timeout=60)
        data = json.loads(proc.stdout)
        self.assertEqual(data["result"]["lang"], "zh")
        self.assertTrue(any("合并" in c["description"]
                            for c in data["result"]["commands"]))
        proc = subprocess.run([jdit, "--lang", "en", "--help"],
                              capture_output=True, text=True, env=env, timeout=60)
        self.assertIn("Usage:", proc.stdout)
        proc = subprocess.run([jdit, "--lang", "en", "bogus"],
                              capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Unknown command", proc.stderr)
        proc = subprocess.run([jdit, "--lang", "fr", "doctor"],
                              capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(proc.returncode, 2)


def ui_dict_keys(html, name):
    """从 Workbench HTML 抽 JDIT_I18N_* 字典的 key 集合（每条一行 "key": "value"）。
    Extract the JDIT_I18N_* dictionary key set from Workbench HTML (one "key": "value" per
    line).
    """
    m = re.search(r"const %s = \{(.*?)\n        \};" % name, html, re.S)
    assert m, "HTML 里找不到 %s 字典" % name
    return set(re.findall(r'^\s*"([^"]+)":', m.group(1), re.M))


class TestBilingualUiDict(unittest.TestCase):
    """第 3 批静态审计：字典完整性 + 界面引用防漏。

    新增界面字符串若只写进 HTML/JS 而没进字典：data-i18n/t() 引用不存在的
    key 会在这里红；字典 zh/en 任一侧漏加 key 也会红。
    Batch 3 static audit: dictionary completeness + UI reference leak-proofing. A new UI string
    written into HTML/JS without entering the dictionary reddens here via a missing
    data-i18n/t() key; a key missing on either zh/en side also reddens.
    """

    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "workbench" / "J-DIT_Workbench.html").read_text(
            encoding="utf-8")
        cls.zh = ui_dict_keys(cls.html, "JDIT_I18N_ZH")
        cls.en = ui_dict_keys(cls.html, "JDIT_I18N_EN")
        cls.both = ui_dict_keys(cls.html, "JDIT_LEGACY_LABELS")

    def test_ui_dict_keys_match(self):
        if not UI_DICT_ENABLED:
            self.skipTest("UI_DICT_ENABLED 未打开")
        self.assertGreater(len(self.zh), 400, "界面字典条目异常偏少")
        self.assertEqual(self.zh, self.en,
                         "i18n 字典 zh/en key 不一致：zh 独有 %s，en 独有 %s"
                         % (sorted(self.zh - self.en)[:10],
                            sorted(self.en - self.zh)[:10]))
        self.assertTrue(self.both <= self.zh,
                        "旧双语标签映射表出现字典外 key：%s"
                        % sorted(self.both - self.zh)[:10])

    def test_data_i18n_refs_exist(self):
        refs = set(re.findall(r'data-i18n(?:-title|-placeholder|-aria-label)?="([^"]+)"',
                              self.html))
        self.assertGreater(len(refs), 50, "data-i18n 静态标签异常偏少")
        self.assertEqual(refs - self.zh, set(),
                         "data-i18n 引用了字典不存在的 key：%s"
                         % sorted(refs - self.zh)[:10])

    def test_t_call_refs_exist(self):
        # t('col.' + key) 这类前缀拼接只取完整 key 校验
        # Prefix-built keys like t('col.' + key) check only complete keys.
        refs = {k for k in re.findall(r"\bt\('([a-zA-Z0-9_.]+)'", self.html)
                if not k.endswith('.')}
        self.assertGreater(len(refs), 100, "t(key) 动态引用异常偏少")
        self.assertEqual(refs - self.zh, set(),
                         "t() 引用了字典不存在的 key：%s"
                         % sorted(refs - self.zh)[:10])

    def test_language_option_labels_fixed(self):
        # 语言选项用各自母语名固定显示，不随界面语言变（Jamie 实测要求）
        # Language options keep their native names in every UI language.
        for name in ("JDIT_I18N_ZH", "JDIT_I18N_EN"):
            m = re.search(r"const %s = \{(.*?)\n        \};" % name,
                          self.html, re.S)
            self.assertIsNotNone(m, name)
            body = m.group(1)
            for key, val in (("settings.langZh", "中文"),
                             ("settings.langEn", "English")):
                self.assertIn('"%s": "%s"' % (key, val), body,
                              "%s %s 应固定为 %s" % (name, key, val))

    def test_settings_panel_and_theme(self):
        for token in ('id="systemSettingsBtn"', 'id="systemSettingsOverlay"',
                      'data-lang-option="zh"', 'data-lang-option="en"',
                      'data-theme-option="auto"',
                      'data-theme-option="light"', 'data-theme-option="dark"',
                      'theme-preview-auto', 'theme-preview-light',
                      'theme-preview-dark', 'html[data-theme="light"]',
                      "localStorage.setItem('jdit_lang'",
                      "localStorage.setItem('jdit_theme'",
                      'prefers-color-scheme: dark'):
            self.assertIn(token, self.html, "系统设置/主题缺失：%s" % token)
        # 双语档已删（Jamie 要求）：无双语按钮/字典档，默认中文，
        # 存量 localStorage 'both' 自动迁移中文并写回
        # Bilingual tier removed: no button/dict tier, Chinese default,
        # stored localStorage 'both' migrates to Chinese and is written back.
        self.assertNotIn('data-lang-option="both"', self.html)
        self.assertNotIn("JDIT_I18N_BOTH", self.html)
        self.assertNotIn("settings.langBoth", self.html)
        self.assertIn("let jditLang = 'zh';", self.html)
        self.assertIn("localStorage.setItem('jdit_lang', 'zh')", self.html)


# 第 4 批：Analyzer + 重命名两个 Tkinter GUI 的 i18n 字典与系统设置
# Batch 4: Analyzer + Rename Tkinter GUI i18n dictionaries and System Settings
GUI_I18N_FILES = [
    ("analyzer/jdit_analyzer_gui.py", 150),
    ("J-DIT重命名/J-DIT重命名.py", 80),
]


def gui_i18n_audit(path):
    """静态审计一个 GUI 文件：抽 I18N_ZH/EN 字典、t() 引用、字典外中文字符串。

    中文模板即 key（t('重命名规则')），key 本身不算漏网；docstring 与
    _LAYOUT_TEXT_ZH 模板表除外。新增界面字符串若没进字典会在这里红。
    Statically audit one GUI file: extract I18N_ZH/EN dictionaries, t() references, stray
    Chinese literals. The Chinese template is the key (t('...')), so keys themselves are not
    leaks; docstrings and the _LAYOUT_TEXT_ZH template table are exempt. New UI strings outside
    the dictionary redden here.
    """
    import ast
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef,
                             ast.AsyncFunctionDef, ast.ClassDef)):
            if (node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)):
                docs.add(id(node.body[0].value))
    dicts = {}
    excluded = set(docs)
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(
                node.targets[0], "id", "") in (
                "I18N_ZH", "I18N_EN", "_LAYOUT_TEXT_ZH"):
            for sub in ast.walk(node):
                excluded.add(id(sub))
            if node.targets[0].id.startswith("I18N"):
                dicts[node.targets[0].id] = ast.literal_eval(node.value)
    refs = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "t" and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)):
            refs.add(node.args[0].value)
            excluded.add(id(node.args[0]))
    cjk = re.compile(r"[\u4e00-\u9fff]")
    stray = [(node.lineno, node.value) for node in ast.walk(tree)
             if isinstance(node, ast.Constant)
             and isinstance(node.value, str) and cjk.search(node.value)
             and id(node) not in excluded]
    return src, dicts.get("I18N_ZH", {}), dicts.get("I18N_EN", {}), refs, stray


class TestBilingualGuiDict(unittest.TestCase):
    """第 4 批静态审计：两 GUI 字典完整性 + 系统设置入口存在。
    Batch 4 static audit: both GUI dictionaries complete + System Settings entry exists.
    """

    def test_gui_dict_keys_match_and_refs_exist(self):
        for rel, min_entries in GUI_I18N_FILES:
            with self.subTest(file=rel):
                _src, zh, en, refs, stray = gui_i18n_audit(ROOT / rel)
                self.assertGreaterEqual(len(zh), min_entries,
                                        "GUI 字典条目异常偏少：%s" % rel)
                self.assertEqual(set(zh), set(en),
                                 "GUI 字典 zh/en key 不一致：%s" % rel)
                self.assertEqual(refs - set(zh), set(),
                                 "t() 引用了字典不存在的 key：%s %s"
                                 % (rel, sorted(refs - set(zh))[:5]))
                self.assertEqual(stray, [],
                                 "字典外中文字符串（没进 i18n 字典）：%s %s"
                                 % (rel, stray[:5]))
                empty = [k for k, v in en.items() if not str(v).strip()]
                self.assertEqual(empty, [], "英文文案为空：%s %s" % (rel, empty[:5]))
                bad = []
                for key in zh:
                    zi = set(re.findall(r"\{(\d+)", zh[key]))
                    ei = set(re.findall(r"\{(\d+)", en[key]))
                    if zi != ei or ("{n}" in zh[key]) != ("{n}" in en[key]):
                        bad.append(key)
                self.assertEqual(bad, [], "中英占位符不一致：%s %s" % (rel, bad[:5]))

    def test_gui_settings_entry_and_persistence_tokens(self):
        for rel, _min in GUI_I18N_FILES:
            with self.subTest(file=rel):
                src = (ROOT / rel).read_text(encoding="utf-8")
                for token in ("open_gui_settings_dialog", "load_gui_settings",
                              "save_gui_settings", "apply_gui_settings",
                              "detect_system_appearance", "resolve_appearance",
                              "gui-settings.json", "JDIT_GUI_SETTINGS_DIR",
                              'GUI_LANGUAGES = ("zh", "en")',
                              'GUI_APPEARANCES = ("auto", "light", "dark")'):
                    self.assertIn(token, src, "系统设置缺失 %s：%s" % (rel, token))


class TestBilingualGuiRuntime(unittest.TestCase):
    """第 4 批无头运行时校验：字典/设置/调色板逻辑（不建真窗口）。

    真窗口构造冒烟在有显示环境时由重命名 tests/test_gui_smoke.py 与
    本类 test_analyzer_ui_construction_smoke（无 DISPLAY 时跳过）覆盖；
    无头环境不假装真机验过。
    Batch 4 headless runtime checks: dictionary/settings/palette logic (no real window).
    Real-window construction smoke is covered, when a display exists, by Rename
    tests/test_gui_smoke.py and test_analyzer_ui_construction_smoke here (skipped without
    DISPLAY); headless runs never pretend to be real-device verification.
    """

    def _load_module(self, name, rel):
        import importlib.util
        spec = importlib.util.spec_from_file_location(name, ROOT / rel)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_rename_settings_and_language(self):
        import os
        import tempfile
        mod = self._load_module("jdit_rename_i18n", "J-DIT重命名/J-DIT重命名.py")
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("JDIT_GUI_SETTINGS_DIR")
            os.environ["JDIT_GUI_SETTINGS_DIR"] = tmp
            try:
                self.assertEqual(mod.load_gui_settings(),
                                 {"language": "zh", "appearance": "auto"})
                mod.save_gui_settings("en", "dark")
                self.assertEqual(mod.load_gui_settings(),
                                 {"language": "en", "appearance": "dark"})
                with self.assertRaises(ValueError):
                    mod.save_gui_settings("fr", "dark")
            finally:
                if old is None:
                    os.environ.pop("JDIT_GUI_SETTINGS_DIR", None)
                else:
                    os.environ["JDIT_GUI_SETTINGS_DIR"] = old
        # 检测不到系统外观时自动模式默认暗色
        # Undetectable system appearance: auto mode defaults to dark.
        orig = mod.detect_system_appearance
        mod.detect_system_appearance = lambda: None
        try:
            self.assertEqual(mod.resolve_appearance("auto"), "dark")
            self.assertEqual(mod.resolve_appearance("light"), "light")
        finally:
            mod.detect_system_appearance = orig
        mod.apply_gui_settings({"language": "en", "appearance": "light"})
        self.assertEqual(mod.t('重命名规则'), "Rename rules")
        self.assertEqual(mod.CONFLICT_DESC["exists_on_disk"],
                         "Target file already exists")
        # 文件名生成不随语言变
        # Generated file names never change with language.
        rule = mod.NamingRule(prefix="X{n}_", count_prefix=True)
        self.assertEqual(mod.generate_new_name("A001C001.mov", 5, rule),
                         "X5_A001C001.mov")
        # 旧版双语档已删：存量 both 自动迁移中文
        # Legacy bilingual tier removed: stored 'both' migrates to Chinese.
        applied = mod.apply_gui_settings({"language": "both", "appearance": "dark"})
        self.assertEqual(applied["language"], "zh")
        self.assertEqual(mod.t('重命名规则'), "重命名规则")
        mod.apply_gui_settings({"language": "zh", "appearance": "auto"})
        self.assertEqual(mod.t('重命名规则'), "重命名规则")

    def test_analyzer_settings_and_language(self):
        import sys
        import types
        # 无达芬奇环境：stub 脚本模块（与 CLI load_analyzer_module 同法）
        # No DaVinci environment: stub the scripting module (same trick as CLI
        # load_analyzer_module).
        sys.modules.setdefault("DaVinciResolveScript",
                               types.ModuleType("DaVinciResolveScript"))
        mod = self._load_module("jdit_analyzer_i18n",
                                "analyzer/jdit_analyzer_gui.py")
        # 导入默认中文：CLI 无 GUI 加载时输出不变
        # Import defaults to Chinese: headless CLI loading output unchanged.
        self.assertIn("分区分析", mod.APP_TITLE)
        self.assertEqual(mod.ZONE_SHORT["highlights"], "高光")
        mod.apply_gui_settings({"language": "en", "appearance": "light"})
        self.assertIn("Zone Analysis", mod.APP_TITLE)
        self.assertEqual(mod.ZONE_TARGETS["highlights"]["name"], "Highlights")
        self.assertEqual(mod.BG, mod.PALETTES["light"]["BG"])
        self.assertIn("Reference standards", mod.REF_INFO)
        verdict = mod.eval_verdicts(
            {"ev_gray": 0.0, "black_steps": 0, "p01": 0.09,
             "clip_hi": 0, "clip_lo": 0}, mod.PROFILES["logc4"])
        self.assertIn("Exposure normal", verdict[3][0])
        mod.apply_gui_settings({"language": "zh", "appearance": "dark"})
        self.assertIn("分区分析", mod.APP_TITLE)
        self.assertEqual(mod.BG, mod.PALETTES["dark"]["BG"])
        self.assertIn("参考标准", mod.REF_INFO)

    def test_analyzer_ui_construction_smoke(self):
        # 有显示（真机/Xvfb）时构造 Analyzer 界面（不连达芬奇）；
        # 无显示跳过——验证边界如实标注，不假装验过。
        # With a display (real machine/Xvfb), construct the Analyzer UI (no DaVinci connection);
        # without, skip - verification boundary stated honestly, never faked.
        import os
        if not os.environ.get("DISPLAY"):
            self.skipTest("无 DISPLAY，跳过 Analyzer 窗口构造冒烟")
        import sys
        import types
        sys.modules.setdefault("DaVinciResolveScript",
                               types.ModuleType("DaVinciResolveScript"))
        mod = self._load_module("jdit_analyzer_ui",
                                "analyzer/jdit_analyzer_gui.py")
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        try:
            mod.apply_gui_settings({"language": "en", "appearance": "light"})
            app = object.__new__(mod.DITApp)
            app.root = root
            root.title(mod.APP_TITLE)
            app.poll_enabled = tk.BooleanVar(value=True)
            app.follow_grade = tk.BooleanVar(value=True)
            app.auto_fit = tk.BooleanVar(value=True)
            app.domain_var = tk.StringVar(value="display")
            app.layout_var = tk.StringVar(value="grid")
            app.region = None
            app.view_imgs = {}
            app._render_job = None
            app._drag_last = None
            app._build_ui()
            root.update_idletasks()
            texts = []

            def walk(widget):
                try:
                    text = widget.cget("text")
                    if text:
                        texts.append(str(text))
                except Exception:
                    pass
                for child in widget.winfo_children():
                    walk(child)

            walk(root)
            self.assertIn("System Settings", texts)
            self.assertIn("Follow playhead", texts)
            dlg = app._show_settings()
            root.update_idletasks()
            self.assertEqual(dlg["top"].title(), "System Settings")
            dlg["top"].destroy()
        finally:
            root.destroy()
            mod.apply_gui_settings({"language": "zh", "appearance": "auto"})



class TestI18nWriteGuards(unittest.TestCase):
    """防白屏回归：翻译赋值必须同值不写，observer 必须丢弃自身 mutation。

    Blank-page regression guard: translation writes must skip unchanged
    values (an equal textContent assignment still queues a childList
    mutation) and the observer must drop records from its own pass,
    otherwise it retriggers itself forever and freezes the page.
    """

    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "workbench" / "J-DIT_Workbench.html").read_text(encoding="utf-8")

    def test_write_guard_helpers_exist(self):
        self.assertIn("function jditSetText(el, text)", self.html)
        self.assertIn("el.textContent !== text", self.html)
        self.assertIn("function jditSetAttr(el, attr, value)", self.html)
        self.assertIn("el.getAttribute(attr) !== value", self.html)

    def test_no_unguarded_translation_writes(self):
        for pattern in (
            r"el\.textContent\s*=\s*t\(",
            r"setAttribute\(attr,\s*t\(",
            r"setAttribute\('aria-checked'",
            r"setAttribute\('data-theme',\s*resolvedTheme\(\)\)",
        ):
            self.assertIsNone(re.search(pattern, self.html), pattern)

    def test_observer_drops_own_mutations(self):
        self.assertIn("observer.takeRecords()", self.html)


if __name__ == "__main__":
    unittest.main()
