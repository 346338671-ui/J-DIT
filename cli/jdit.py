#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""J-DIT CLI（P2）：一个入口，GUI / MCP / CLI 共用同一引擎。

命令注册表 COMMANDS 是单一事实源：capabilities / schema 直接输出它，
cli/SKILL.md 与它保持一致。规范见 docs/J-DIT-CLI命令清单设计.md。
J-DIT CLI (P2): one entry point; GUI / MCP / CLI share the same engine. The COMMANDS registry is
the single source of truth: capabilities / schema output it directly and cli/SKILL.md stays in
sync. See docs/J-DIT-CLI-Command-Design.en.md.
"""
import csv
import hashlib
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import types
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

VERSION = "0.3.0"
PHASE = "P2"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRIDGE = os.path.join(ROOT, "cli", "engine-bridge.js")


def rename_py_path():
    """重命名模块位置：工作副本在项目内，Mac 桌面版是 J-DIT 的同级目录。
    Rename module location: in-project working copy; the Mac desktop build sits beside J-DIT.
    """
    env = os.environ.get("JDIT_RENAME_PY")
    candidates = [env] if env else []
    candidates += [
        os.path.join(ROOT, "J-DIT重命名", "J-DIT重命名.py"),
        os.path.join(os.path.dirname(ROOT), "J-DIT重命名", "J-DIT重命名.py"),
    ]
    for p in candidates:
        if p and os.path.isfile(p):
            return p
    return candidates[-1]

EXIT_CODES = {
    "0": "成功",
    "1": "业务异常（merge 有未匹配 / verify 不通过 / rename plan 有冲突），清单弹给人工",
    "2": "参数错误",
    "3": "文件不存在 / 格式不支持 / engine 报错",
    "4": "冲突需人工（拒绝覆盖、计划有冲突拒绝 apply、undo 被占用、计划被篡改）",
}



# ---------------- 双语（i18n）：消息目录 + --lang / JDIT_LANG ----------------
# 默认中文（zh），--lang en 或环境变量 JDIT_LANG=en 切英文（--lang 优先）。
# 只改人类可读文本：--json 键名、枚举值、退出码不变。
# 核心消息走 MESSAGES 目录（msg()）；其余命令的人类可读文本（human/error）
# 仍以中文模板构造，emit 输出时按 TEXT_EN_PATTERNS 短语目录统一渲染成英文，
# 保证默认 zh 输出与双语化前逐字一致。
# Bilingual (i18n): message catalog + --lang / JDIT_LANG. Chinese (zh) by default; --lang en or
# JDIT_LANG=en switches to English (--lang wins). Only human-readable text changes: --json keys,
# enum values and exit codes stay. Core messages go through MESSAGES (msg()); other human/error
# text is still built from Chinese templates and rendered to English at emit time via
# TEXT_EN_PATTERNS, so default zh output is byte-identical to before.

EXIT_CODES_EN = {'0': 'Success',
 '1': 'Business anomaly (merge has unmatched rows / verify failed / rename plan has conflicts); '
      'the list is handed to a human',
 '2': 'Bad parameters',
 '3': 'File not found / unsupported format / engine error',
 '4': 'Conflict needs a human (overwrite refused, plan with conflicts refused, undo target '
      'occupied, plan tampered)'}

RISK_EN = {'只读': 'read-only',
 '写新文件': 'writes new file',
 '改文件': 'modifies files',
 '写新文件（状态目录）': 'writes new file (state dir)',
 '服务进程': 'server process',
 '写新文件（计划文件）': 'writes new file (plan file)',
 '只读（--out 时写新文件）': 'read-only (writes new file with --out)',
 '写新文件（状态库）': 'writes new file (state store)',
 '只读/写新文件': 'read-only / writes new file',
 '改文件（状态目录）': 'modifies files (state dir)',
 '改进程状态': 'changes process state'}

PARAM_DESCRIPTION_EN = {'JSON 输出': 'JSON output',
 '命令名，可多词': 'Command name, may be multiple words',
 '只看最新一版': 'Show only the newest release',
 '场记单 CSV/XLSX': 'Script sheet CSV/XLSX',
 '摄影场记单 CSV/XLSX': 'Camera sheet CSV/XLSX',
 '合并结果 CSV': 'Merged result CSV',
 '拍摄日期 YYYY-MM-DD（JD-ID 身份的一部分）': 'Shooting date YYYY-MM-DD (part of the JD-ID identity)',
 '允许覆盖已有输出': 'Allow overwriting existing output',
 '输出 CSV': 'Output CSV',
 '拍摄日期 YYYY-MM-DD': 'Shooting date YYYY-MM-DD',
 'Silverstack CSV，可重复或跟多个文件': 'Silverstack CSV; repeatable or followed by multiple files',
 '输出 XLSX': 'Output XLSX',
 '源文件夹': 'Source folder',
 '目标文件夹': 'Target folder',
 'hash（默认，大小+SHA-256）或 size（仅大小）': 'hash (default, size + SHA-256) or size (size only)',
 '可多个；目录按 sorted 取普通文件': 'One or more; directories contribute regular files in sorted order',
 '规则预设 JSON，字段用 NamingRule 字段名，命令行参数覆盖预设': 'Rule preset JSON using NamingRule field names; '
                                           'command-line options override the preset',
 '前缀/后缀，可含 {n}': 'Prefix/suffix, may contain {n}',
 '插入文字/插入目标/插在目标之后（开关）': 'Insert text / insert target / insert after target (flag)',
 '替换文字（replace-new 空串即删除）': 'Replace text (empty replace-new deletes)',
 '位置替换起止与文字': 'Positional replace start/end and text',
 '计数起始数字': 'Counter start number',
 '计数应用开关（{n} 在对应位置生效）': 'Counter placement flags ({n} takes effect at the chosen position)',
 '计划 JSON 输出': 'Plan JSON output',
 '允许覆盖已有计划': 'Allow overwriting an existing plan',
 'rename plan 生成的计划 JSON': 'Plan JSON produced by rename plan',
 '场记单或摄影单 CSV/XLSX': 'Script or camera sheet CSV/XLSX',
 'script 或 camera，缺省自动判断': 'script or camera; auto-detected if omitted',
 '按列映射预设校验': 'Validate against a column-mapping preset',
 '预设名': 'Preset name',
 '场记单列映射 字段=列下标 逗号分隔': 'Script-sheet column map, field=index, comma-separated',
 '摄影单列映射': 'Camera-sheet column map',
 '允许覆盖同名预设': 'Allow overwriting a preset with the same name',
 'sheets merge 输出的合并 CSV': 'Merged CSV produced by sheets merge',
 '异常清单 CSV 输出': 'Anomaly list CSV output',
 'ISO 阈值（档，默认 2）': 'ISO threshold (stops, default 2)',
 '色温阈值（K，默认 800）': 'Color-temperature threshold (K, default 800)',
 '光圈阈值（档，默认 2）': 'Aperture threshold (stops, default 2)',
 '焦段倍数阈值（默认 2）': 'Focal-length ratio threshold (default 2)',
 '允许覆盖 --out': 'Allow overwriting --out',
 'Silverstack CSV，可多份': 'Silverstack CSVs, one or more',
 '或合并 CSV': 'Or a merged CSV',
 '允许覆盖': 'Allow overwriting',
 '合并 CSV': 'Merged CSV',
 '不含场记 tags': 'Exclude script tags',
 '不含摄影备注': 'Exclude camera notes',
 '同时导出累积检索表 XLSX': 'Also export the accumulated index XLSX',
 '模糊匹配': 'Fuzzy match',
 '精确过滤': 'Exact filters',
 '要扫描的目录': 'Directory to scan',
 '目录': 'Directory',
 '清单 JSON 输出': 'Manifest JSON output',
 '素材目录（清单范围）': 'Media directory (manifest scope)',
 '哈希算法，缺省 xxh64，续写沿用上一代': 'Hash algorithm; default xxh64, continuation inherits previous generation',
 'in-place（缺省）或 transfer': 'in-place (default) or transfer',
 '独立清单输出路径，不建历史': 'Standalone manifest output path; no history is built',
 'MHL 文件': 'MHL file',
 '素材目录': 'Media directory',
 'compare 的 --json 输出或 result 对象 JSON': 'The --json output of compare, or a result-object JSON',
 '输出 .csv 或 .xlsx': 'Output .csv or .xlsx',
 'PNG/JPG/TIFF 等静帧': 'Still frame (PNG/JPG/TIFF etc.)',
 'auto 按文件名识别，缺省 auto': 'auto detects from the filename; default auto',
 '输出 zip，缺省状态目录 backups/ 下带时间戳': 'Output zip; default is a timestamped file under state-dir '
                                 'backups/',
 'backup create 生成的 zip': 'Zip produced by backup create',
 '输出路径，缺省 cli/SKILL.md（同时生成 .en.md）': 'Output path; default cli/SKILL.md (the .en.md edition is '
                                      'generated alongside)',
 '项目目录（不存在则创建）': 'Project directory (created if missing)',
 '片名': 'Production title',
 '已有 jdit-project.json 时允许覆盖清单': 'Allow overwriting the manifest when jdit-project.json already '
                                 'exists',
 'project init 建的项目目录': 'Project directory created by project init',
 '项目目录，缺省当前项目': 'Project directory; defaults to the current project',
 '最多列几条，缺省 20': 'Maximum rows to list; default 20',
 'jobs list 里的任务 id': 'Job id from jobs list',
 '任务 id': 'Job id',
 '静帧目录': 'Stills directory',
 '报告 .json 或 .xlsx': 'Report .json or .xlsx',
 '缺省 auto 按文件名识别': 'Default auto, detected from the filename',
 '含子目录': 'Include subdirectories',
 '缺省 display（缩略图已含输出变换）；auto 按当前片段名识别': 'Default display (the thumbnail already includes the '
                                        'output transform); auto detects from the current clip '
                                        'name'}

LABEL_EN = {'文件': 'File',
 '目录': 'Directory',
 '场记单': 'Script sheet',
 '摄影单': 'Camera sheet',
 '场记/摄影单': 'Script/camera sheet',
 '合并 CSV': 'Merged CSV',
 'MHL 文件': 'MHL file',
 '计划文件': 'Plan file',
 '结果 JSON': 'Result JSON',
 '规则预设': 'Rule preset',
 '图片': 'Image',
 '备份文件': 'Backup file',
 '素材目录': 'Media directory',
 '项目目录': 'Project directory',
 '源目录': 'Source directory',
 '目标目录': 'Target directory',
 '静帧目录': 'Stills directory',
 'engine 文件': 'engine file',
 'MCP server 文件': 'MCP server file',
 'xlsx 库': 'xlsx library',
 '重命名模块文件': 'rename module file',
 '重命名模块可加载': 'rename module loadable',
 '达芬奇脚本库（可选）': 'DaVinci Resolve scripting library (optional)'}

USAGE_PLACEHOLDERS_EN = {'<命令>': '<command>',
 '<场记单>': '<script-sheet>',
 '<摄影单>': '<camera-sheet>',
 '<合并.csv>': '<merged.csv>',
 '<导入.csv>': '<import.csv>',
 '<检索表.xlsx>': '<index.xlsx>',
 '<源目录>': '<source-dir>',
 '<目标目录>': '<target-dir>',
 '<文件或目录>': '<file-or-dir>',
 '预设.json': 'preset.json',
 '[规则参数]': '[rule options]',
 '<计划.json>': '<plan.json>',
 '<文件>': '<file>',
 '<名>': '<name>',
 '<异常清单.csv>': '<anomalies.csv>',
 '<OK清单.csv>': '<ok-list.csv>',
 '<累积检索表.xlsx>': '<accumulated-index.xlsx>',
 '[关键词]': '[keyword]',
 '<场>': '<scene>',
 '<卷>': '<reel>',
 '<机位>': '<camera>',
 '<目录>': '<dir>',
 '<清单.json>': '<manifest.json>',
 '<文件.mhl>': '<file.mhl>',
 '<结果.json>': '<result.json>',
 '<报告.csv|.xlsx>': '<report.csv|.xlsx>',
 '<图片>': '<image>',
 '<备份.zip>': '<backup.zip>',
 '<片名>': '<title>',
 '<报告.json|.xlsx>': '<report.json|.xlsx>'}

MESSAGES = {'error_prefix': {'zh': '错误：', 'en': 'Error: '},
 'unknown_option': {'zh': '未知参数：{name}', 'en': 'Unknown option: {name}'},
 'option_missing_value': {'zh': '参数 {name} 缺少值', 'en': 'Option {name} is missing a value'},
 'missing_required': {'zh': '缺少必填参数 {name}', 'en': 'Missing required option {name}'},
 'not_exist': {'zh': '{label}不存在：{path}', 'en': '{label} does not exist: {path}'},
 'output_exists': {'zh': '输出文件已存在，拒绝覆盖（加 --force 才覆盖）：{path}',
                   'en': 'Output file already exists; refusing to overwrite (add --force to '
                         'overwrite): {path}'},
 'unknown_command': {'zh': '未知命令：{name}\n{usage}', 'en': 'Unknown command: {name}\n{usage}'},
 'capabilities_title': {'zh': 'J-DIT CLI {version}（P2）命令一览：',
                        'en': 'J-DIT CLI {version} (P2) commands:'},
 'exit_codes_label': {'zh': '退出码：', 'en': 'Exit codes: '},
 'schema_human': {'zh': '{desc}\n用法：{usage}\n风险：{risk}\n参数：\n{params}\n输出：{output}',
                  'en': '{desc}\n'
                        'Usage: {usage}\n'
                        'Risk: {risk}\n'
                        'Parameters:\n'
                        '{params}\n'
                        'Output: {output}'},
 'required_mark': {'zh': '（必填）', 'en': ' (required)'},
 'none': {'zh': '  （无）', 'en': '  (none)'},
 'doctor_all_ok': {'zh': '全部正常。', 'en': 'All good.'},
 'doctor_missing': {'zh': '有缺失项，见上方 ✗。', 'en': 'Missing items above (marked ✗).'},
 'doctor_error': {'zh': 'doctor 检查有缺失项', 'en': 'doctor found missing items'}}

TEXT_EN_PATTERNS = [('有 (\\d+) 条未匹配、(\\d+) 组 ID 冲突、(\\d+) 行没读进来，需人工确认',
  '\\1 unmatched item(s), \\2 ID conflict group(s) and \\3 row(s) not read in; human confirmation needed'),
 ('有 (\\d+) 组 ID 冲突、(\\d+) 行没读进来，需人工确认',
  '\\1 ID conflict group(s) and \\2 row(s) not read in; human confirmation needed'),
 ('有 (\\d+) 行没读进来，需人工核对原文件',
  '\\1 row(s) were not read in; check the source file by hand'),
 ('没读进来的行清单（行号/原因，不静默丢弃）',
  'Rows not read in (line/reason, never silently dropped)'),
 ('第(\\d+)行', 'line \\1'),
 ('Drylab 预留列（本工具不填、导出为空）：(\\d+) 列',
  'Drylab reserved columns (not filled by this tool, exported empty): \\1 columns'),
 ('解析出 0 条记录或有行没读进来，检查表头/列映射（见 warnings/dropped_rows）',
  '0 records parsed or some rows were not read in; check header / column mapping (see warnings/dropped_rows)'),
 ('有 (\\d+) 条未匹配、(\\d+) 组 ID 冲突，需人工确认',
  '\\1 unmatched item(s) and \\2 ID conflict group(s); human confirmation needed'),
 ('有 (\\d+) 组 ID 冲突，需人工确认', '\\1 ID conflict group(s); human confirmation needed'),
 ('有 (\\d+) 条未匹配，需人工确认后再导入（不擅自删除或改名）',
  '\\1 unmatched item(s); confirm by hand before importing (nothing is deleted or renamed '
  'automatically)'),
 ('有 (\\d+) 个文件与上一代哈希不符（failed），清单弹给人工',
  '\\1 file(s) hash-mismatch the previous generation (failed); list handed to a human'),
 ('有 (\\d+) 张图分析失败，清单见 result\\.failed', '\\1 image(s) failed analysis; see result.failed'),
 ('复查发现 (\\d+) 处问题，清单见 result', 'Re-check found \\1 problem(s); see result'),
 ('查到 (\\d+) 处参数突变，清单见 result', 'Found \\1 parameter jump(s); see result'),
 ('计划有 (\\d+) 个冲突，需人工处理', 'Plan has \\1 conflict(s); human handling needed'),
 ('计划含 (\\d+) 个冲突，拒绝执行；先处理冲突再重新 plan',
  'Plan contains \\1 conflict(s); refusing to apply. Resolve the conflicts and re-run plan'),
 ('场记 (\\d+) 条，摄影 (\\d+) 条，合并 (\\d+) 条，未匹配 (\\d+) 条',
  'Script \\1, camera \\2, merged \\3, unmatched \\4'),
 ('Silverstack 导入 CSV 已导出 (\\d+) 行', 'Silverstack import CSV exported, \\1 rows'),
 ('素材检索表已生成：(\\d+) 份 CSV，(\\d+) 条素材，(\\d+) 组',
  'Material index generated: \\1 CSV file(s), \\2 clips, \\3 groups'),
 ('合并 CSV 共 (\\d+) 行，状态分布 (.+?)。未匹配 (\\d+)，缺场镜条/文件名 (\\d+)，重复 (\\d+)，ID冲突 (\\d+) 组',
  'Merged CSV: \\1 rows, status distribution \\2. Unmatched \\3, missing scene/shot/take/filename '
  '\\4, duplicates \\5, ID conflicts \\6 group(s)'),
 ('参数检查：(\\d+) 条带参数记录、(\\d+) 个场次\\+机位组，异常 (\\d+) 处',
  'Parameter check: \\1 records with parameters, \\2 scene+camera groups, \\3 anomalies'),
 ('OK 清单已导出 (\\d+) 条（源 (\\d+) 条）', 'OK list exported: \\1 items (from \\2 source rows)'),
 ('Drylab CSV 已导出 (\\d+) 行', 'Drylab CSV exported, \\1 rows'),
 ('累积完成：新增 (\\d+) 条，更新 (\\d+) 条，重复跳过 (\\d+) 条，状态库共 (\\d+) 条',
  'accumulation done: \\1 added, \\2 updated, \\3 duplicates skipped, \\4 total in store'),
 ('命中 (\\d+) 条（状态库共 (\\d+) 条）', '\\1 hit(s) (\\2 total in store)'),
 ('状态库共 (\\d+) 条，([\\d.]+) GB', 'State store: \\1 clips, \\2 GB'),
 ('累积检索表已导出：(\\d+) 条 / (\\d+) 组', 'Accumulated index exported: \\1 clips / \\2 groups'),
 ('累积检索表已导出：(.+?)（(\\d+) 条 / (\\d+) 组）',
  'Accumulated index exported: \\1 (\\2 clips / \\3 groups)'),
 ('校验通过（(.+?)）：(\\d+) 个文件一致', 'Verify passed (\\1): \\2 files match'),
 ('校验不通过：一致 (\\d+)，缺失 (\\d+)，大小不符 (\\d+)，哈希不符 (\\d+)，目标多出 (\\d+)。差异清单弹给人工，不擅自处理',
  'Verify failed: \\1 matching, \\2 missing, \\3 size mismatch, \\4 hash mismatch, \\5 extra in '
  'target. Difference list handed to a human; nothing handled automatically'),
 ('MHL 核对通过：(\\d+) 个文件一致', 'MHL check passed: \\1 files match'),
 ('MHL 核对不通过：一致 (\\d+)，缺失 (\\d+)，多出 (\\d+)，大小不符 (\\d+)，哈希不符 (\\d+)，不支持算法 (\\d+)，非法路径 (\\d+)。清单弹给人工',
  'MHL check failed: \\1 matching, \\2 missing, \\3 extra, \\4 size mismatch, \\5 hash mismatch, '
  '\\6 unsupported algorithm, \\7 invalid path. List handed to a human'),
 ('ASC MHL v2\\.0 清单已生成：(.+)\\n(\\d+) 个文件，算法 (.+?)，动作 (.+?)。',
  'ASC MHL v2.0 manifest created: \\1\\n\\2 files, algorithm \\3, actions \\4.'),
 ('历史链：(.+?)（第 (\\d+) 代）', 'History chain: \\1 (generation \\2)'),
 ('跳过符号链接 (\\d+) 个', 'Skipped \\1 symlink(s)'),
 ('支持 (\\d+) 条曲线', '\\1 supported curves'),
 ('备份 (\\d+) 个', '\\1 backup(s)'),
 ('状态备份已生成（(\\d+) 个文件，(\\d+) 字节）', 'State backup created (\\1 files, \\2 bytes)'),
 ('已恢复 (\\d+) 个状态文件。恢复前状态备份在', 'Restored \\1 state file(s). Pre-restore backup at'),
 ('计划已生成（未改任何文件）：将改名 (\\d+) 个，冲突 (\\d+) 个，未变化 (\\d+) 个',
  'Plan generated (no files changed): \\1 to rename, \\2 conflicts, \\3 unchanged'),
 ('确认无误后执行', 'After confirming, run'),
 ('已重命名 (\\d+) 个文件。撤销日志：(.+?)（jdit rename undo 可整批撤销）',
  'Renamed \\1 file(s). Undo log: \\2 (jdit rename undo reverts the batch)'),
 ('共 (\\d+) 个批次（日志 (.+?)）', '\\1 batch(es) (log \\2)'),
 ('已撤销批次 (.+?)，还原 (\\d+) 个文件', 'Undid batch \\1, restored \\2 file(s)'),
 ('任务记录共 (\\d+) 条，显示最近 (\\d+) 条', '\\1 job record(s) total, showing latest \\2'),
 ('退出码', 'exit code'),
 ('登记项目 (\\d+) 个', '\\1 registered project(s)'),
 ('已有 (\\d+) 个日期包', '\\1 existing day package(s)'),
 ('日期包 (\\d+) 个', '\\1 day package(s)'),
 ('共 (\\d+) 个日期包', '\\1 day package(s) total'),
 ('共 (\\d+) 个文件', '\\1 files total'),
 ('(\\d+) 个文件 SHA-256 已计算', 'SHA-256 computed for \\1 file(s)'),
 ('(\\d+) 个文件，共 (\\d+) 字节', '\\1 files, \\2 bytes total'),
 ('(\\d+) 个条目', '\\1 entries'),
 ('列映射预设已保存', 'Column-mapping preset saved'),
 ('列映射预设 (\\d+) 个', '\\1 column-mapping preset(s)'),
 ('批量分析 (\\d+) 张，成功 (\\d+)，失败 (\\d+)。报告', 'Batch analysis: \\1 images, \\2 ok, \\3 failed. Report'),
 ('SKILL\\.md 与 SKILL\\.en\\.md 已由注册表生成（(\\d+) 条命令）',
  'SKILL.md and SKILL.en.md generated from the registry (\\1 commands)'),
 ('SKILL\\.md 已由注册表生成（(\\d+) 条命令，(\\d+) 字节）',
  'SKILL.md generated from the registry (\\1 commands, \\2 bytes)'),
 ('校验报告已导出（(.+?)）', 'Verify report exported (\\1)'),
 ('异常清单已导出', 'Anomaly list exported'),
 ('清单', 'list'),
 ('其余 (\\d+) 条见 --json 输出', 'remaining \\1 in --json output'),
 ('其余 (\\d+) 个见 --json 输出', 'remaining \\1 in --json output'),
 ('场(\\S*) 镜(\\S*) 条(\\S*) 机位(\\S*) 卷(\\S*)', 'scene \\1 shot \\2 take \\3 camera \\4 reel \\5'),
 ('场(\\S*) 镜(\\S*) 条(\\S*)', 'scene \\1 shot \\2 take \\3'),
 ('第(\\d+)行', 'row \\1'),
 ('ID冲突 (.+?)：(.+?)不一致（(.+?)）', 'ID conflict \\1: \\2 mismatch (\\3)'),
 ('ID冲突', 'ID conflict'),
 ('多余参数：(.+?)（CSV 文件请跟在 --csv 后）', 'Extra arguments: \\1 (CSV files go after --csv)'),
 ('多余参数', 'Extra arguments'),
 ('未知参数', 'Unknown option'),
 ('参数 (.+?) 缺少值', 'Option \\1 is missing a value'),
 ('缺少必填参数', 'Missing required option'),
 ('输出文件已存在，拒绝覆盖（加 --force 才覆盖）',
  'Output file already exists; refusing to overwrite (add --force to overwrite)'),
 ('备份文件已存在，拒绝覆盖', 'Backup file already exists; refusing to overwrite'),
 ('项目清单已存在，拒绝覆盖（加 --force 才覆盖）',
  'Project manifest already exists; refusing to overwrite (add --force to overwrite)'),
 ('清单文件已存在（同秒重复生成？）', 'Manifest file already exists (generated twice within one second?)'),
 ('找不到 node，engine 命令需要 Node\\.js（见 cli/README\\.md）',
  'node not found; engine commands need Node.js (see cli/README.md)'),
 ('找不到 node，mcp serve 需要 Node\\.js', 'node not found; mcp serve needs Node.js'),
 ('未找到 node，engine 命令与 mcp serve 需要 Node\\.js',
  'node not found; engine commands and mcp serve need Node.js'),
 ('engine 无输出', 'engine produced no output'),
 ('engine 输出不可解析', 'engine output is not parseable'),
 ('engine 报错', 'engine error'),
 ('未知错误', 'unknown error'),
 ('撤销日志格式损坏', 'Undo log is corrupted'),
 ('更新日志不存在', 'Changelog does not exist'),
 ('CHANGELOG\\.en\\.md 里没有版本段（## 标题）', 'No release sections (## headings) in CHANGELOG.en.md'),
 ('CHANGELOG\\.md 里没有版本段（## 标题）', 'No release sections (## headings) in CHANGELOG.md'),
 ('未知命令：(.+?)（用 jdit capabilities 看全部命令）',
  'Unknown command: \\1 (see jdit capabilities for all commands)'),
 ('未知命令', 'Unknown command'),
 ('MCP server 文件不存在', 'MCP server file does not exist'),
 ('--date 格式应为 YYYY-MM-DD', '--date must be YYYY-MM-DD'),
 ('--day 格式应为 YYYY-MM-DD', '--day must be YYYY-MM-DD'),
 ('--date 必须是 YYYY-MM-DD', '--date must be YYYY-MM-DD'),
 ('--mode 只能是 hash 或 size', '--mode must be hash or size'),
 ('--type 只能是 script 或 camera', '--type must be script or camera'),
 ('--process 只支持 in-place 或 transfer', '--process only supports in-place or transfer'),
 ('预设名不合法', 'Invalid preset name'),
 ('列映射预设不存在：(.+?)（用 jdit sheets map list 看已有预设）',
  'Column-mapping preset does not exist: \\1 (see jdit sheets map list)'),
 ('列映射预设不是合法 JSON', 'Column-mapping preset is not valid JSON'),
 ('(.+?) 格式应为 字段=列下标，如 scene=0,shot=1', '\\1 must be field=index, e.g. scene=0,shot=1'),
 ('(.+?) 未知字段：(.+?)（可用：(.+?)）', '\\1 unknown field: \\2 (available: \\3)'),
 ('(.+?) 列下标必须是整数', '\\1 column index must be an integer'),
 ('(.+?) 列下标不能为负', '\\1 column index must not be negative'),
 ('至少给 --script-map 或 --camera-map 之一', 'Provide at least one of --script-map or --camera-map'),
 ('合并 CSV 没有数据行，未生成 Drylab CSV', 'Merged CSV has no data rows; Drylab CSV not generated'),
 ('合并 CSV 没有数据行', 'Merged CSV has no data rows'),
 ('不是 jdit sheets merge 的合并 CSV，缺列', 'Not a merged CSV from jdit sheets merge; missing columns'),
 ('(.+?) 要数字', '\\1 must be a number'),
 ('(.+?) 必须大于 0', '\\1 must be greater than 0'),
 ('--csv（Silverstack CSV）与 --merged（合并 CSV）二选一',
  'Choose one of --csv (Silverstack CSV) or --merged (merged CSV)'),
 ('素材状态库为空（(.+?) 不存在），先 jdit material append',
  'Material store is empty (\\1 does not exist); run jdit material append first'),
 ('素材状态库损坏', 'Material store is corrupted'),
 ('素材状态库格式不对', 'Material store format is wrong'),
 ('状态库里没有素材行，先 jdit material append',
  'No material rows in the store; run jdit material append first'),
 ('状态库里没有素材行，先 material append', 'No material rows in the store; run material append first'),
 ('关键词最多一个（带空格请加引号）', 'At most one keyword (quote it if it contains spaces)'),
 ('算法 (.+?) 需要 xxhash 库，本机未安装；请改用 --algo md5 或安装 xxhash',
  'Algorithm \\1 needs the xxhash library, which is not installed; use --algo md5 or install '
  'xxhash'),
 ('不支持的 MHL 算法：(.+?)（可选 (.+?)）', 'Unsupported MHL algorithm: \\1 (options: \\2)'),
 ('ascmhl_chain\\.xml 不是合法 XML', 'ascmhl_chain.xml is not valid XML'),
 ('目录里没有可收录文件（空目录或全被忽略），不生成空清单',
  'No includable files in the directory (empty or all ignored); not creating an empty manifest'),
 ('MHL 不是合法 XML', 'MHL is not valid XML'),
 ('MHL 里没有解析出任何 hash 条目', 'No hash entries parsed from the MHL file'),
 ('结果文件不是合法 JSON', 'Result file is not valid JSON'),
 ('结果 JSON 里没有 verify compare 的 result（缺 pass 字段）',
  'Result JSON has no verify compare result (missing pass field)'),
 ('报告输出只支持 \\.csv 或 \\.xlsx', 'Report output only supports .csv or .xlsx'),
 ('analyze 需要 (.+?)，当前 python 缺：(.+?)（pip install (.+?) 后重试）',
  'analyze needs \\1; current Python lacks: \\2 (pip install \\3 and retry)'),
 ('Analyzer 引擎文件不存在', 'Analyzer engine file does not exist'),
 ('Analyzer 引擎加载失败', 'Analyzer engine failed to load'),
 ('用法', 'Usage'),
 ('不是合法 zip 备份文件', 'Not a valid zip backup file'),
 ('不是 jdit backup create 生成的备份（缺 manifest）',
  'Not a backup created by jdit backup create (missing manifest)'),
 ('备份含不安全路径，拒绝恢复', 'Backup contains an unsafe path; refusing to restore'),
 ('缺少要重命名的文件或目录', 'No files or directories to rename'),
 ('规则预设不是合法 JSON', 'Rule preset is not valid JSON'),
 ('规则预设必须是 JSON 对象', 'Rule preset must be a JSON object'),
 ('规则预设含未知字段：(.+?)（字段用 NamingRule 字段名）',
  'Rule preset has unknown fields: \\1 (use NamingRule field names)'),
 ('--count-start 必须是整数', '--count-start must be an integer'),
 ('count_start 必须是整数', 'count_start must be an integer'),
 ('文件或目录不存在', 'File or directory does not exist'),
 ('没有可重命名的文件（目录为空或只有子目录）', 'No renamable files (directory empty or only subdirectories)'),
 ('计划文件不是合法 JSON', 'Plan file is not valid JSON'),
 ('不是 jdit rename plan 生成的计划文件', 'Not a plan file created by jdit rename plan'),
 ('计划文件已被修改（哈希不符），拒绝执行；请重新 rename plan',
  'Plan file was modified (hash mismatch); refusing to apply. Re-run rename plan'),
 ('源文件已不存在，拒绝执行', 'Source file no longer exists; refusing to apply'),
 ('目标已被占用，拒绝执行', 'Target is already occupied; refusing to apply'),
 ('重命名执行失败（已回滚）', 'Rename failed (rolled back)'),
 ('撤销失败：改名后的文件已不存在 (.+?)（日志保留）', 'Undo failed: renamed file no longer exists \\1 (log kept)'),
 ('撤销失败：旧路径已被外部文件占用，拒绝覆盖 (.+?)（日志保留）',
  'Undo failed: old path occupied by an external file; refusing to overwrite \\1 (log kept)'),
 ('撤销执行失败（已回滚，日志保留）', 'Undo failed (rolled back, log kept)'),
 ('没有可撤销的重命名批次', 'No rename batch to undo'),
 ('--limit 必须是整数', '--limit must be an integer'),
 ('--limit 必须大于 0', '--limit must be greater than 0'),
 ('没有这个任务 id：(.+?)（用 jdit jobs list 看）', 'No such job id: \\1 (see jdit jobs list)'),
 ('任务 (.+?) 已结束（状态 (.+?)），不能取消', 'Job \\1 already finished (status \\2); cannot cancel'),
 ('任务 (.+?) 没有可取消的进程', 'Job \\1 has no cancellable process'),
 ('已取消任务 (.+?)（(.+?)，pid (\\d+)）', 'Cancelled job \\1 (\\2, pid \\3)'),
 ('取消失败（进程可能已退出）', 'Cancel failed (process may have exited)'),
 ('被 jobs cancel 取消', 'cancelled by jobs cancel'),
 ('不是 J-DIT 项目目录（缺 (.+?)，先 jdit project init）',
  'Not a J-DIT project directory (missing \\1; run jdit project init first)'),
 ('项目清单损坏', 'Project manifest is corrupted'),
 ('没有当前项目：先 jdit project open <目录>，或加 --project <目录>',
  'No current project: run jdit project open <dir> first, or pass --project <dir>'),
 ('当前项目目录不存在了：(.+?)（重新 project open）',
  'Current project directory no longer exists: \\1 (run project open again)'),
 ('项目登记表损坏', 'Project registry is corrupted'),
 ('日期包不存在：(.+?)（先 jdit day create --date (.+?)）',
  'Day package does not exist: \\1 (run jdit day create --date \\2 first)'),
 ('未知 --profile：(.+?)（可用 auto/(.+?)）', 'Unknown --profile: \\1 (available: auto/\\2)'),
 ('图片打不开（格式不支持或文件损坏）', 'Cannot open image (unsupported format or corrupted file)'),
 ('批量报告只支持 \\.json 或 \\.xlsx', 'Batch report only supports .json or .xlsx'),
 ('目录里没有可分析的静帧（(.+?)）', 'No analyzable stills in the directory (\\1)'),
 ('连不上达芬奇脚本接口。实际使用 '
  'RESOLVE_SCRIPT_LIB=(.+?)（(.+?)）；候选库：(.+?)；脚本模块目录：(.+?)（(.+?)）。原始错误：(.+?)。确认达芬奇已打开，或导出静帧后用 jdit '
  'analyze image。',
  'Cannot connect to the DaVinci Resolve scripting interface. RESOLVE_SCRIPT_LIB used: \\1 (\\2); '
  'candidate libraries: \\3; script modules dir: \\4 (\\5). Original error: \\6. Make sure Resolve '
  'is open, or export a still and use jdit analyze image.'),
 ('Analyzer 拿到的是达芬奇脚本 stub 而非真实模块，拒绝假成功。',
  'Analyzer got a DaVinci Resolve scripting stub instead of the real module; refusing to fake '
  'success.'),
 ('达芬奇未连接（未打开/无项目/无时间线）：(.+?)。打开达芬奇项目后重试，或导出静帧用 analyze image。',
  'DaVinci Resolve not connected (not open / no project / no timeline): \\1. Open a Resolve '
  'project and retry, or export a still and use analyze image.'),
 ('抓不到达芬奇当前帧缩略图（播放头处可能无片段）',
  'Cannot grab the current-frame thumbnail from DaVinci Resolve (maybe no clip at the playhead)'),
 ('达芬奇当前帧数据不完整（(\\d+) 字节，期望 (\\d+)x(\\d+)x3）',
  'DaVinci Resolve current-frame data incomplete (\\1 bytes, expected \\2x\\3x3)'),
 ('达芬奇当前帧', 'DaVinci Resolve current frame'),
 ('未设置（候选都不存在）', 'not set (no candidate exists)'),
 ('环境变量 RESOLVE_SCRIPT_LIB', 'environment variable RESOLVE_SCRIPT_LIB'),
 ('自动探测', 'auto-detected'),
 ('未匹配list（弹给人工确认，不擅自删除或改名）',
  'Unmatched list (handed to a human; nothing deleted or renamed automatically)'),
 ('ID conflict清单（同 ID 但 TC/场/镜/条不一致，不静默合并）',
  'ID conflict list (same ID but TC/scene/shot/take differ; not merged silently)'),
 ('ID conflict清单（同 ID 但 TC/场/镜/条不一致，未更新原行）',
  'ID conflict list (same ID but TC/scene/shot/take differ; original row not updated)'),
 ('ID conflict清单（同 ID 但 TC/场/镜/条不一致）', 'ID conflict list (same ID but TC/scene/shot/take differ)'),
 ('同 ID 但 TC/场/镜/条不一致', 'same ID but TC/scene/shot/take differ'),
 ('校验不通过，差异list见 result', 'Verify failed; see result for the difference list'),
 ('MHL 核对不通过，list见 result', 'MHL check failed; see result for the list'),
 ('解析出 0 条记录，检查表头/列映射（见 warnings）', 'Parsed 0 records; check header/column mapping (see warnings)'),
 ('doctor 检查有缺失项', 'doctor found missing items'),
 ('全部正常。', 'All good.'),
 ('有缺失项，见上方 ✗。', 'Missing items above (marked ✗).'),
 ('未找到 fusionscript\\.so，analyze resolve-current 不可用，其余命令不受影响',
  'fusionscript.so not found; analyze resolve-current unavailable, other commands unaffected'),
 ('纯逻辑接口齐全', 'pure-logic interface complete'),
 ('接口不全', 'interface incomplete'),
 ('已存在，未覆盖', 'already exists, not overwritten'),
 ('已建', 'created'),
 ('缺失', 'missing'),
 ('不存在', 'does not exist'),
 ('存在', 'exists'),
 ('表头在第 (\\d+) 行，解析 (\\d+) 条', 'header at row \\1, \\2 records parsed'),
 ('共 (\\d+) 行', '\\1 rows total'),
 ('表头', 'header'),
 ('识别列', 'recognized columns'),
 ('未识别列', 'unrecognized columns'),
 ('警告', 'warning'),
 ('跳过 (.+?)：', 'skipped \\1: '),
 ('状态库', 'state store'),
 ('按日期', 'by day'),
 ('按机位', 'by camera'),
 ('按卷', 'by reel'),
 ('输出', 'output'),
 ('计划文件', 'plan file'),
 ('冲突', 'conflict'),
 ('未匹配', 'unmatched'),
 ('缺字段', 'missing fields'),
 ('重复', 'duplicate'),
 ('多出', 'extra'),
 ('非法路径', 'invalid path'),
 ('不支持算法', 'unsupported algorithm'),
 ('大小不符', 'size mismatch'),
 ('哈希不符', 'hash mismatch'),
 ('一致文件数', 'matching files'),
 ('目标多出', 'extra in target'),
 ('类别', 'category'),
 ('结论', 'verdict'),
 ('模式', 'mode'),
 ('不通过', 'failed'),
 ('通过', 'passed'),
 ('校验报告', 'verify report'),
 ('大小\\+SHA-256', 'size + SHA-256'),
 ('仅大小', 'size only'),
 ('18%灰', '18% gray'),
 ('黑位', 'black level'),
 ('中灰', 'mid gray'),
 ('高光截断', 'highlight clipping'),
 ('暗部截断', 'shadow clipping'),
 ('画面，IRE ([\\d.]+)，色偏', 'of frame, IRE \\1, color cast'),
 ('无像素', 'no pixels'),
 ('字节', 'bytes'),
 ('失败', 'failed'),
 ('错误', 'Error'),
 ('（无）', '(none)'),
 ('（空）', '(empty)'),
 ('（当前项目）', '(current project)'),
 ('（当前）', '(current)'),
 ('（目录已不存在）', '(directory no longer exists)'),
 ('（已撤销）', '(undone)'),
 ('（必填）', '(required)'),
 ('项目「(.+?)」已建：(.+)\\n结构：days/（日期包）presets/ exports/ material/\\n下一步',
  'Project \\"\\1\\" created: \\2\\nStructure: days/ (day packages) presets/ exports/ '
  'material/\\nNext'),
 ('当前项目：「(.+?)」', 'Current project: \\"\\1\\"'),
 ('项目「(.+?)」', 'Project \\"\\1\\"'),
 ('项目 (.+?) 共', 'Project \\1: '),
 ('日期包 (.+?) (.+?)：(.+)\\n子目录', 'Day package \\1 \\2: \\3\\nSubdirectories'),
 ('日期包', 'day package'),
 ('子目录', 'subdirectories'),
 ('命令：(.+?) (.+)\\n开始：(.+?)  结束：(.+)\\n状态：(.+?)  exit code：(.+?)  pid：(.+)',
  'Command: \\1 \\2\\nStarted: \\3  Finished: \\4\\nStatus: \\5  exit code: \\6  pid: \\7'),
 ('开始', 'started'),
 ('结束', 'finished'),
 ('状态', 'status'),
 ('个文件', 'files'),
 ('个', ''),
 ('条', ''),
 ('组', 'groups'),
 ('行', 'rows'),
 ('张', ''),
 ('份', ''),
 ('机位', 'camera'),
 ('无', 'none'),
 ('空', 'empty'),
 ('目标extra', 'extra in target'),
 ('场 mismatch', 'scene mismatch'),
 ('镜 mismatch', 'shot mismatch'),
 ('条 mismatch', 'take mismatch')]

LANG = "zh"


def normalize_lang(value):
    v = str(value or "").strip().lower()
    if v in ("zh", "zh-cn", "zh-tw", "cn", "chinese"):
        return "zh"
    if v in ("en", "en-us", "en-gb", "english"):
        return "en"
    return None


def extract_lang(argv):
    """从 argv 抽出全局 --lang zh|en（可出现在任意位置），返回 (lang, 其余参数)。

    无 --lang 时看环境变量 JDIT_LANG，再缺省 zh。值不合法抛 ValueError，
    消息中英并列（此时语言本身还没定下来）。
    Extract global --lang zh|en from argv (any position); return (lang, rest). Without --lang,
    fall back to JDIT_LANG, then zh. Invalid values raise ValueError with a bilingual message
    (language not yet settled).
    """
    lang, rest, i = None, [], 0
    while i < len(argv):
        a = argv[i]
        if a == "--lang":
            if i + 1 >= len(argv):
                raise ValueError("--lang 缺少值（可用 zh/en）/ --lang needs a value (zh or en)")
            lang = normalize_lang(argv[i + 1])
            if lang is None:
                raise ValueError("未知 --lang：%s（可用 zh/en）/ Unknown --lang: %s (use zh or en)"
                                 % (argv[i + 1], argv[i + 1]))
            i += 2
        elif a.startswith("--lang="):
            lang = normalize_lang(a.split("=", 1)[1])
            if lang is None:
                raise ValueError("未知 --lang：%s（可用 zh/en）/ Unknown --lang: %s (use zh or en)"
                                 % (a.split("=", 1)[1], a.split("=", 1)[1]))
            i += 1
        else:
            rest.append(a)
            i += 1
    if lang is None and os.environ.get("JDIT_LANG"):
        lang = normalize_lang(os.environ["JDIT_LANG"])
        if lang is None:
            raise ValueError("未知 JDIT_LANG：%s（可用 zh/en）/ Unknown JDIT_LANG: %s (use zh or en)"
                             % (os.environ["JDIT_LANG"], os.environ["JDIT_LANG"]))
    return lang or "zh", rest


def msg(key, **kw):
    return MESSAGES[key][LANG].format(**kw)


def localize_text(text):
    """把中文人类可读文本按短语目录渲染成英文（LANG=zh 时原样返回）。
    Render Chinese human-readable text to English via the phrase catalog (unchanged when
    LANG=zh).
    """
    if LANG != "en" or not text:
        return text
    out = str(text)
    for pattern, repl in TEXT_EN_PATTERNS:
        out = re.sub(pattern, repl, out)
    for zh, en in USAGE_PLACEHOLDERS_EN.items():
        out = out.replace(zh, en)
    for zh, en in (("：", ": "), ("。", ". "), ("；", "; "), ("，", ", "),
                   ("、", ", "), ("（", " ("), ("）", ")"), ("「", '"'),
                   ("」", '"'), ("……", "..."), ("？", "?")):
        out = out.replace(zh, en)
    return out


def localize_usage(usage):
    if LANG != "en":
        return usage
    out = usage
    for zh, en in USAGE_PLACEHOLDERS_EN.items():
        out = out.replace(zh, en)
    return out


def localized_command(c):
    """按当前语言返回命令注册表条目的视图（zh 原样，en 换英文描述/风险/用法）。
    View of a registry entry in the current language (zh verbatim; en swaps
    description/risk/usage).
    """
    if LANG != "en":
        return c
    view = dict(c)
    view["description_zh"] = c["description"]
    view["description"] = c.get("description_en") or c["description"]
    view["risk_zh"] = c["risk"]
    view["risk"] = RISK_EN.get(c["risk"], c["risk"])
    view["usage_zh"] = c["usage"]
    view["usage"] = localize_usage(c["usage"])
    view["params"] = [dict(p, description_zh=p["description"],
                           description=p.get("description_en") or p["description"])
                      for p in c["params"]]
    return view


def _p(name, required, desc, typ="string"):
    return {"name": name, "required": required, "type": typ, "description": desc,
            "description_en": PARAM_DESCRIPTION_EN.get(desc, desc)}


# ---------------- 稳定内部 ID（借法1，与 Workbench JS 同一规范） ----------------
# 规范串 jdit-asset-v1|<YYYY-MM-DD或空>|<卷号大写去空格>|<normalizeClip(Clip)>，
# FNV-1a 64（offset 14695981039346656037，prime 1099511628211，UTF-8）→ JD1-<16位小写hex>。
# 身份只含拍摄日+卷号+Clip，不参与匹配；已存 jdId 优先，字段修正不重新生成。
# Stable internal ID (same spec as Workbench JS). Canonical string jdit-asset-v1|<YYYY-MM-DD or
# empty>|<reel uppercased, spaces stripped>|<normalizeClip(Clip)>, FNV-1a 64 (offset
# 14695981039346656037, prime 1099511628211, UTF-8) -> JD1-<16 lowercase hex>. Identity is
# shooting day + reel + clip only and never participates in matching; a stored jdId wins and field
# fixes never regenerate it.

def normalize_shooting_date(value):
    raw = str(value or "").strip()
    if not raw:
        return ""
    m = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", raw) or \
        re.search(r"(?:^|\D)(\d{4})(\d{2})(\d{2})(?:\D|$)", raw)
    if not m:
        return ""
    y, mo, d = (int(x) for x in m.groups())
    try:
        datetime(y, mo, d)
    except ValueError:
        return ""
    return "%04d-%02d-%02d" % (y, mo, d)


def normalize_clip(clip):
    if clip is None:
        return ""
    t = str(clip).strip()
    if not t:
        return ""
    if re.fullmatch(r"C\d{3}", t, re.I) or re.fullmatch(r"C\d{4}", t, re.I):
        return t.upper()
    if re.fullmatch(r"\d+", t):
        return "C" + t.rjust(3 if int(t) < 1000 else 4, "0")
    return t.upper()


def _fnv1a64_hex(text):
    h = 14695981039346656037
    for b in str(text).encode("utf-8"):
        h ^= b
        h = (h * 1099511628211) & ((1 << 64) - 1)
    return "%016x" % h


def jd_asset_id(shooting_date, reel, clip):
    clip_norm = normalize_clip(clip)
    if not clip_norm:
        return None
    canonical = "jdit-asset-v1|%s|%s|%s" % (
        normalize_shooting_date(shooting_date),
        re.sub(r"\s+", "", str(reel or "")).upper(), clip_norm)
    return "JD1-" + _fnv1a64_hex(canonical)


def is_jd_asset_id(value):
    return bool(re.fullmatch(r"JD1-[0-9a-f]{16}", str(value or "")))


def clip_from_asset_name(name, reel_name=""):
    clean = re.sub(r"\.[A-Z0-9]{2,5}$", "", str(name or "").strip().upper())
    if not clean:
        return ""
    reel = re.sub(r"\s+", "", str(reel_name or "")).upper()
    if reel and clean.startswith(reel):
        m = re.match(r"C(\d{1,4})(?:[_\-.]|$)", clean[len(reel):])
        if m:
            return normalize_clip("C" + m.group(1))
    m = re.match(r"[A-Z]_?\d+C(\d{1,4})(?:[_\-.]|$)", clean) or \
        re.search(r"(?:^|[_\-])C(\d{3,4})(?:[_\-.]|$)", clean)
    return normalize_clip("C" + m.group(1)) if m else ""


def material_row_clip(row):
    if row.get("clip"):
        return normalize_clip(row["clip"])
    if row.get("Clip"):
        return normalize_clip(row["Clip"])
    return clip_from_asset_name(row.get("Name") or row.get("filename") or "",
                                row.get("reelName") or row.get("Reel/Tape") or row.get("reel") or "")


def material_row_reel(row):
    return row.get("reelName") or row.get("Reel/Tape") or row.get("reel") or ""


def ensure_material_asset_id(row, shooting_day):
    """已存正式 ID 沿用；无 Clip 给临时 ID 并标 _idProvisional。返回 jdId。
    Keep a stored formal ID; without a clip, issue a provisional ID flagged _idProvisional.
    Returns jdId.
    """
    if is_jd_asset_id(row.get("jdId")):
        row.pop("_idProvisional", None)
        return row["jdId"]
    generated = jd_asset_id(shooting_day, material_row_reel(row), material_row_clip(row))
    if generated:
        row["jdId"] = generated
        row.pop("_idProvisional", None)
        return generated
    if not (row.get("jdId") and row.get("_idProvisional")):
        seed = "|".join(str(x) for x in (normalize_shooting_date(shooting_day),
                                         material_row_reel(row), row.get("Scene", ""),
                                         row.get("Shot", ""), row.get("Take", ""),
                                         row.get("Name", "")))
        row["jdId"] = "JD1-TMP-" + _fnv1a64_hex("jdit-asset-provisional-v1|" + seed)
    row["_idProvisional"] = True
    return row["jdId"]


def _asset_compare_value(v):
    t = str(v if v is not None else "").strip()
    return str(int(t)) if re.fullmatch(r"\d+", t) else t.upper()


def _asset_check_fields(row):
    return {"tc": row.get("TC Start") or row.get("cameraStart") or row.get("TC") or "",
            "scene": row.get("scene", row.get("Scene", "")),
            "shot": row.get("shot", row.get("Shot", "")),
            "take": row.get("take", row.get("Take", ""))}


def asset_id_conflicts(rows):
    """同正式 ID 但 TC/场/镜/条有互相矛盾的非空值 → 冲突清单（不静默合并）。
    Same formal ID but contradictory non-empty TC/scene/shot/take values -> conflict list (never
    silently merged).
    """
    groups = {}
    for i, r in enumerate(rows):
        if is_jd_asset_id(r.get("jdId")):
            groups.setdefault(r["jdId"], []).append((i, r))
    labels = {"tc": "TC", "scene": "场", "shot": "镜", "take": "条"}
    conflicts = []
    for jd_id, items in groups.items():
        if len(items) < 2:
            continue
        differing = {}
        for field in ("tc", "scene", "shot", "take"):
            values = sorted({_asset_compare_value(_asset_check_fields(r)[field])
                             for _, r in items} - {""})
            if len(values) > 1:
                differing[field] = values
        if differing:
            desc = "ID冲突 %s：%s" % (jd_id, "；".join(
                "%s不一致（%s）" % (labels[f], " / ".join(v)) for f, v in differing.items()))
            conflicts.append({"jd_id": jd_id, "indexes": [i for i, _ in items],
                              "fields": differing, "desc": desc})
    return conflicts


COMMANDS = [
    {"name": "--version", "usage": "jdit --version", "description": "输出版本号", "description_en": 'Print the version number',
     "risk": "只读", "params": [], "output": ["version"]},
    {"name": "doctor", "usage": "jdit doctor [--json]",
     "description": "检查运行环境：python/node 版本、engine 文件、Workbench HTML、xlsx 库、重命名模块可加载、MCP server 文件，逐项 OK/缺失", "description_en": 'Check the runtime environment: Python/Node versions, engine files, Workbench HTML, xlsx library, rename module loadability, MCP server file; each item reported OK/missing',
     "risk": "只读", "params": [_p("--json", False, "JSON 输出", "flag")],
     "output": ["ok", "checks[{name,ok,detail}]"]},
    {"name": "capabilities", "usage": "jdit capabilities [--json]",
     "description": "列出全部命令、参数、风险等级与退出码说明（Agent 先发现后调用）", "description_en": 'List all commands, parameters, risk levels and exit-code meanings (agents discover before calling)',
     "risk": "只读", "params": [_p("--json", False, "JSON 输出", "flag")],
     "output": ["version", "commands", "exit_codes"]},
    {"name": "schema", "usage": "jdit schema <命令> [--json]",
     "description": "输出单条命令的结构，如 jdit schema sheets merge", "description_en": 'Print the structure of one command, e.g. jdit schema sheets merge',
     "risk": "只读", "params": [_p("<命令>", True, "命令名，可多词"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["name", "usage", "description", "risk", "params", "output"]},
    {"name": "changelog", "usage": "jdit changelog [--latest] [--json]",
     "description": "查看更新日志（仓库根 CHANGELOG.md，最新版在最上；--lang en 读 CHANGELOG.en.md）；--latest 只看最新一版", "description_en": 'Show the changelog (CHANGELOG.md at repo root, newest first; CHANGELOG.en.md with --lang en); --latest shows only the newest release',
     "risk": "只读",
     "params": [_p("--latest", False, "只看最新一版", "flag"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["version", "latest", "changelog"]},
    {"name": "mcp serve", "usage": "jdit mcp serve",
     "description": "以 MCP server 方式启动（exec 现有 node engine/jdit-mcp-server.js，透传 stdio）", "description_en": 'Start as an MCP server (exec the existing node engine/jdit-mcp-server.js, stdio passed through)',
     "risk": "服务进程", "params": [], "output": ["MCP stdio 协议"]},
    {"name": "sheets merge", "usage": "jdit sheets merge --script <场记单> --camera <摄影单> --out <合并.csv> [--date YYYY-MM-DD] [--map-preset <名>] [--force] [--json]",
     "description": "合并场记单与摄影场记单，返回匹配统计、未匹配清单与没读进来的行清单（dropped，行号/原因）；合并 CSV 末尾带 JD-ID 列（--date 为拍摄日，缺省空日期段）；有未匹配、ID 冲突或丢弃行退出码 1", "description_en": 'Merge the script sheet and camera sheet; returns match statistics, the unmatched list and rows that were not read in (dropped, line/reason). The merged CSV ends with a JD-ID column (--date is the shooting day; empty date segment if omitted). Exit code 1 if anything is unmatched, ID conflicts exist or rows were dropped',
     "risk": "写新文件",
     "params": [_p("--script", True, "场记单 CSV/XLSX"), _p("--camera", True, "摄影场记单 CSV/XLSX"),
                _p("--out", True, "合并结果 CSV"), _p("--date", False, "拍摄日期 YYYY-MM-DD（JD-ID 身份的一部分）"),
                _p("--force", False, "允许覆盖已有输出", "flag"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["script", "camera", "merged", "stats", "unmatched", "conflicts", "dropped", "skipped", "out"]},
    {"name": "sheets export silverstack",
     "usage": "jdit sheets export silverstack --script <场记单> --camera <摄影单> --out <导入.csv> [--date YYYY-MM-DD] [--map-preset <名>] [--force] [--json]",
     "description": "合并后导出 Silverstack 可识别的元数据导入 CSV（场/镜/条/Label 成绩/Comment/Notes 回填，摄影参数在合并 CSV 各自成列、Silverstack 侧靠素材原生元数据）", "description_en": 'Merge, then export a Silverstack metadata-import CSV (scene/shot/take/Label grade/Comment/Notes write-back; camera parameters stay in their own columns in the merged CSV and come from embedded media metadata on the Silverstack side)',
     "risk": "写新文件",
     "params": [_p("--script", True, "场记单 CSV/XLSX"), _p("--camera", True, "摄影场记单 CSV/XLSX"),
                _p("--out", True, "输出 CSV"), _p("--date", False, "拍摄日期 YYYY-MM-DD"),
                _p("--force", False, "允许覆盖已有输出", "flag"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["rows", "stats", "unmatched", "conflicts", "dropped", "skipped", "out"]},
    {"name": "material build", "usage": "jdit material build --csv <Silverstack.csv>... --out <检索表.xlsx> [--force] [--json]",
     "description": "把 Silverstack 导出的 CSV（可多份）整理成素材检索表 XLSX；检索表不是 OK 选择，不筛 OK 条目；非素材行/拆不出卷号的行列 dropped 清单（行号/原因）并退出码 1，不静默丢弃", "description_en": 'Turn Silverstack-exported CSVs (one or more) into a material index XLSX; the index is not an OK selection and does not filter OK takes. Non-media rows and rows with no derivable reel are listed in dropped (line/reason) with exit code 1, never silently discarded',
     "risk": "写新文件",
     "params": [_p("--csv", True, "Silverstack CSV，可重复或跟多个文件", "string[]"),
                _p("--out", True, "输出 XLSX"), _p("--force", False, "允许覆盖已有输出", "flag"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["files", "clips", "groups", "conflicts", "dropped", "out"]},
    {"name": "verify compare", "usage": "jdit verify compare --source <源目录> --target <目标目录> [--mode hash|size] [--json]",
     "description": "校验两个文件夹一致性（小文件拷贝核对；素材校验由 Silverstack 完成）。不通过退出码 1", "description_en": "Verify two folders match (small-file copy check; media verification is Silverstack's job). Exit code 1 on mismatch",
     "risk": "只读",
     "params": [_p("--source", True, "源文件夹"), _p("--target", True, "目标文件夹"),
                _p("--mode", False, "hash（默认，大小+SHA-256）或 size（仅大小）"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["pass", "mode", "ok", "missing", "extra", "sizeDiff", "hashDiff"]},
    {"name": "rename plan",
     "usage": "jdit rename plan <文件或目录>... [--rule 预设.json] [规则参数] --out <计划.json> [--force] [--json]",
     "description": "只出重命名计划（预览+冲突清单），一个文件都不改；计划带内容哈希。有冲突退出码 1", "description_en": 'Produce a rename plan only (preview + conflict list) without changing any file; the plan carries a content hash. Exit code 1 if conflicts exist',
     "risk": "写新文件（计划文件）",
     "params": [_p("<文件或目录>", True, "可多个；目录按 sorted 取普通文件"),
                _p("--rule", False, "规则预设 JSON，字段用 NamingRule 字段名，命令行参数覆盖预设"),
                _p("--prefix/--suffix", False, "前缀/后缀，可含 {n}"),
                _p("--insert/--insert-target/--insert-after", False, "插入文字/插入目标/插在目标之后（开关）"),
                _p("--replace-old/--replace-new", False, "替换文字（replace-new 空串即删除）"),
                _p("--pos-start/--pos-end/--pos-text", False, "位置替换起止与文字"),
                _p("--count-start", False, "计数起始数字", "int"),
                _p("--count-prefix/--count-suffix/--count-insert/--count-replace/--count-pos", False,
                   "计数应用开关（{n} 在对应位置生效）", "flag"),
                _p("--out", True, "计划 JSON 输出"), _p("--force", False, "允许覆盖已有计划", "flag"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["plan", "planned", "conflicts", "unchanged", "items", "conflict_items", "hash"]},
    {"name": "rename apply", "usage": "jdit rename apply --plan <计划.json> [--json]",
     "description": "按计划两阶段执行重命名；校验计划哈希、源文件仍在、目标未被占用；有冲突的计划拒绝执行；成功写撤销日志", "description_en": 'Execute a rename plan in two phases; verifies the plan hash, that sources still exist and targets are free; refuses plans with conflicts; writes an undo log on success',
     "risk": "改文件",
     "params": [_p("--plan", True, "rename plan 生成的计划 JSON"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["applied", "items", "plan", "undo_log"]},
    {"name": "rename undo", "usage": "jdit rename undo [--json]",
     "description": "撤销上一批重命名（两阶段还原）；旧路径被外部文件占用则拒绝覆盖并保留日志", "description_en": 'Undo the last rename batch (two-phase restore); refuses to overwrite if an old path is now occupied by an external file, keeping the log',
     "risk": "改文件", "params": [_p("--json", False, "JSON 输出", "flag")],
     "output": ["undone", "items", "batch_id"]},
    {"name": "rename history", "usage": "jdit rename history [--json]",
     "description": "列重命名批次记录（撤销日志）", "description_en": 'List rename batches (the undo log)',
     "risk": "只读", "params": [_p("--json", False, "JSON 输出", "flag")],
     "output": ["batches[{id,applied_at,count,undone,plan}]", "undo_log"]},
    {"name": "sheets inspect", "usage": "jdit sheets inspect <文件> [--type script|camera] [--map-preset <名>] [--json]",
     "description": "探查场记/摄影单：格式、行数、表头行、识别/未识别列（与解析共用别名单一事实源，全部字段可手动映射）、解析条数与没读进来的行清单；解析 0 条或有丢弃行退出码 1 并给警告清单", "description_en": 'Inspect a script/camera sheet: format, row count, header row, recognized/unrecognized columns (same alias single source of truth as parsing; every field can be mapped manually), parsed record count and rows not read in; exit code 1 with warnings if 0 records parse or rows were dropped',
     "risk": "只读",
     "params": [_p("<文件>", True, "场记单或摄影单 CSV/XLSX"), _p("--type", False, "script 或 camera，缺省自动判断"),
                _p("--map-preset", False, "按列映射预设校验"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["file", "format", "kind", "rows", "header_row", "header", "recognized", "unrecognized", "records", "parse_counts", "dropped_rows", "skipped_rows", "warnings"]},
    {"name": "sheets map save", "usage": "jdit sheets map save --name <名> [--script-map scene=0,shot=1,...] [--camera-map filename=0,...] [--force] [--json]",
     "description": "保存手动列映射预设到状态目录 presets（全部解析字段都可指定：场记 scene/shot/take/filename/reel/clip/cameraLabel/comment/notes/label/tags/atmosphere/shotSize/manufacture，摄影另含 cameraStart/actionStart/actionEnd/lensType/zoom/focus/filters/externalND/lut/cameraName/colorTemperature/shutterAngle/iso/tStop/fps/recordingFormat/aspectRatio/movement/description/shotNotes；值为列下标）", "description_en": 'Save a manual column-mapping preset under the state dir presets/ (every parser field can be assigned: script scene/shot/take/filename/reel/clip/cameraLabel/comment/notes/label/tags/atmosphere/shotSize/manufacture, camera also cameraStart/actionStart/actionEnd/lensType/zoom/focus/filters/externalND/lut/cameraName/colorTemperature/shutterAngle/iso/tStop/fps/recordingFormat/aspectRatio/movement/description/shotNotes; values are column indexes)',
     "risk": "写新文件（状态目录）",
     "params": [_p("--name", True, "预设名"), _p("--script-map", False, "场记单列映射 字段=列下标 逗号分隔"),
                _p("--camera-map", False, "摄影单列映射"), _p("--force", False, "允许覆盖同名预设", "flag"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["name", "preset", "path"]},
    {"name": "sheets map list", "usage": "jdit sheets map list [--json]",
     "description": "列列映射预设", "description_en": 'List column-mapping presets', "risk": "只读",
     "params": [_p("--json", False, "JSON 输出", "flag")], "output": ["presets", "dir"]},
    {"name": "sheets map show", "usage": "jdit sheets map show --name <名> [--json]",
     "description": "看单个列映射预设内容", "description_en": 'Show one column-mapping preset', "risk": "只读",
     "params": [_p("--name", True, "预设名"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["name", "preset", "path"]},
    {"name": "sheets check", "usage": "jdit sheets check --merged <合并.csv> [--json]",
     "description": "复查合并 CSV：未匹配、缺场/镜/条/文件名、重复条目、JD-ID 冲突清单；有问题退出码 1", "description_en": 'Re-check a merged CSV: unmatched rows, missing scene/shot/take/filename, duplicates, JD-ID conflicts; exit code 1 if problems exist',
     "risk": "只读",
     "params": [_p("--merged", True, "sheets merge 输出的合并 CSV"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["rows", "stats", "unmatched", "missing_fields", "duplicates", "id_conflicts"]},
    {"name": "sheets check-params", "usage": "jdit sheets check-params --merged <合并.csv> [--out <异常清单.csv>] [--iso-stops 2] [--wb-k 800] [--tstop-stops 2] [--focal-ratio 2] [--force] [--json]",
     "description": "摄影机参数异常检查：同一场次+同一机位内比 ISO/色温/TStop/焦段/快门，组内中位数为基准，阈值先宽后严（ISO差≥2档、色温差>800K、光圈差≥2档、焦段差≥2倍，可调）；缺参数不报、组内有效值<3不报，合并数据无快门字段时明确跳过；只列清单不改数据，有异常退出码 1", "description_en": 'Camera-parameter anomaly check: within the same scene + camera, compare ISO/color temperature/T-stop/focal length/shutter against the group median, thresholds wide before strict (ISO >=2 stops, white balance >800K, aperture >=2 stops, focal length >=2x, adjustable); missing values are not reported, groups with <3 valid values are not reported, and shutter is explicitly skipped when the merged data has no shutter field; list only, never edits data; exit code 1 if anomalies exist',
     "risk": "只读（--out 时写新文件）",
     "params": [_p("--merged", True, "sheets merge 输出的合并 CSV"), _p("--out", False, "异常清单 CSV 输出"),
                _p("--iso-stops", False, "ISO 阈值（档，默认 2）"), _p("--wb-k", False, "色温阈值（K，默认 800）"),
                _p("--tstop-stops", False, "光圈阈值（档，默认 2）"), _p("--focal-ratio", False, "焦段倍数阈值（默认 2）"),
                _p("--force", False, "允许覆盖 --out", "flag"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["rows", "groups", "checkedGroups", "thresholds", "skippedFields", "anomalies", "out"]},
    {"name": "sheets export ok-list",
     "usage": "jdit sheets export ok-list (--csv <Silverstack.csv>... | --merged <合并.csv>) --out <OK清单.csv> [--force] [--json]",
     "description": "导出 OK 清单（成绩 token 含 OK/KP/KEEP 即进，KEEP/OK、NG/OK 等组合也进，复用 Workbench exportOkList 口径；表头中英同格对照、列数列序不变）；--csv 读入有丢弃行列 dropped 清单并退出码 1；无符合条目明确报错退出 3", "description_en": 'Export the OK list (a take is included if its grade token contains OK/KP/KEEP, combinations like KEEP/OK and NG/OK included; same rule as Workbench exportOkList; bilingual headers in the same cell, column count/order unchanged). With --csv, dropped source rows are listed in dropped with exit code 1; explicit error exit 3 if nothing qualifies',
     "risk": "写新文件",
     "params": [_p("--csv", False, "Silverstack CSV，可多份", "string[]"), _p("--merged", False, "或合并 CSV"),
                _p("--out", True, "输出 CSV"), _p("--force", False, "允许覆盖", "flag"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["rows", "source_rows", "conflicts", "dropped", "out"]},
    {"name": "sheets export drylab",
     "usage": "jdit sheets export drylab --merged <合并.csv> --out <Drylab.csv> [--no-script] [--no-camera] [--force] [--json]",
     "description": "导出 Drylab Set Report CSV（复用 Workbench exportDrylabCSV）；pan/tilt/经纬度/人员等预留列本工具不填，结果 reserved_columns 明列", "description_en": 'Export a Drylab Set Report CSV (reuses Workbench exportDrylabCSV); reserved columns such as pan/tilt/lat-long/crew are not filled by this tool and are listed in reserved_columns',
     "risk": "写新文件",
     "params": [_p("--merged", True, "合并 CSV"), _p("--out", True, "输出 CSV"),
                _p("--no-script", False, "不含场记 tags", "flag"), _p("--no-camera", False, "不含摄影备注", "flag"),
                _p("--force", False, "允许覆盖", "flag"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["rows", "reserved_columns", "out"]},
    {"name": "material append", "usage": "jdit material append --day YYYY-MM-DD --csv <Silverstack.csv>... [--out <累积检索表.xlsx>] [--force] [--json]",
     "description": "当日 Silverstack CSV 累积进状态库（按 JD-ID 去重：同 ID 内容变了更新、没变算重复，TC/场/镜/条冲突进清单退出码 1；非素材行/拆不出卷号的行列 dropped 清单并退出码 1，不静默丢弃）；--out 同时导出累积检索表", "description_en": "Accumulate a day's Silverstack CSVs into the state store (deduplicated by JD-ID: changed content updates, unchanged counts as duplicate; TC/scene/shot/take conflicts go to a list with exit code 1; non-media rows and rows with no derivable reel are listed in dropped with exit code 1, never silently discarded); --out also exports the accumulated index",
     "risk": "写新文件（状态库）",
     "params": [_p("--day", True, "拍摄日期 YYYY-MM-DD"), _p("--csv", True, "Silverstack CSV，可多份", "string[]"),
                _p("--out", False, "同时导出累积检索表 XLSX"), _p("--force", False, "允许覆盖 --out", "flag"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["day", "added", "duplicates", "updated", "conflicts", "dropped", "total", "state", "export"]},
    {"name": "material search", "usage": "jdit material search [关键词] [--scene <场>] [--reel <卷>] [--camera <机位>] [--day YYYY-MM-DD] [--json]",
     "description": "在累积状态库查素材（关键词匹配文件名/场/镜/条/备注/JD-ID 等，结果带 jd_id）", "description_en": 'Search accumulated material in the state store (keyword matches filename/scene/shot/take/notes/JD-ID etc.; results carry jd_id)',
     "risk": "只读",
     "params": [_p("[关键词]", False, "模糊匹配"), _p("--scene/--reel/--camera/--day", False, "精确过滤"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["hits", "items", "total"]},
    {"name": "material stats", "usage": "jdit material stats [--json]",
     "description": "状态库统计：总数、总 GB、按日期/机位/卷分布", "description_en": 'State-store statistics: total clips, total GB, breakdown by day/camera/reel', "risk": "只读",
     "params": [_p("--json", False, "JSON 输出", "flag")],
     "output": ["total", "total_gb", "by_day", "by_camera", "by_reel", "state"]},
    {"name": "material export", "usage": "jdit material export --out <累积检索表.xlsx> [--force] [--json]",
     "description": "把状态库累积素材导出为素材检索表 XLSX（与 material build 同口径）", "description_en": 'Export accumulated material from the state store as a material index XLSX (same format as material build)',
     "risk": "写新文件",
     "params": [_p("--out", True, "输出 XLSX"), _p("--force", False, "允许覆盖", "flag"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["clips", "groups", "out"]},
    {"name": "verify scan", "usage": "jdit verify scan <目录> [--json]",
     "description": "递归扫描目录：文件数、总大小、相对路径清单", "description_en": 'Recursively scan a directory: file count, total size, relative-path list', "risk": "只读",
     "params": [_p("<目录>", True, "要扫描的目录"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["dir", "files", "total_bytes", "items[{path,size}]"]},
    {"name": "verify hash", "usage": "jdit verify hash <目录> [--out <清单.json>] [--force] [--json]",
     "description": "计算目录内全部文件 SHA-256 清单，可写 JSON 文件", "description_en": 'Compute a SHA-256 list for every file in a directory; can write a JSON file', "risk": "只读/写新文件",
     "params": [_p("<目录>", True, "目录"), _p("--out", False, "清单 JSON 输出"),
                _p("--force", False, "允许覆盖", "flag"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["dir", "files", "items[{path,size,sha256}]", "out"]},
    {"name": "verify mhl create", "usage": "jdit verify mhl create <目录> [--algo xxh64|xxh3|xxh128|md5|sha1|c4] [--process in-place|transfer] [--out <文件.mhl>] [--force] [--json]",
     "description": "生成 ASC MHL v2.0 清单：缺省在目录下建/追加 ascmhl 历史（NNNN_文件夹_日期_时间Z.mhl + ascmhl_chain.xml），--out 生成独立清单；默认算法 xxh64，续写沿用上一代算法（如 tuu 的 xxh3），无 xxhash 库时纯 Python 兜底不降级；忽略 .DS_Store、._* 与 ascmhl/.Spotlight-V100/.fseventsd/.Trashes 目录，符号链接跳过并报告", "description_en": 'Create an ASC MHL v2.0 manifest: by default builds/appends ascmhl history in the directory (NNNN_folder_date_timeZ.mhl + ascmhl_chain.xml); --out writes a standalone manifest. Default algorithm xxh64; continuation inherits the previous generation algorithm (e.g. tuu xxh3), with a pure-Python fallback instead of downgrading when xxhash is unavailable; ignores .DS_Store, ._* and ascmhl/.Spotlight-V100/.fseventsd/.Trashes directories; symlinks are skipped and reported',
     "risk": "写新文件",
     "params": [_p("<目录>", True, "素材目录（清单范围）"), _p("--algo", False, "哈希算法，缺省 xxh64，续写沿用上一代"),
                _p("--process", False, "in-place（缺省）或 transfer"), _p("--out", False, "独立清单输出路径，不建历史"),
                _p("--force", False, "允许覆盖 --out", "flag"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["dir", "manifest", "chain", "generation", "algorithm", "files", "actions", "skipped_symlinks"]},
    {"name": "verify mhl parse", "usage": "jdit verify mhl parse <文件.mhl> [--json]",
     "description": "解析 MHL：条目、文件、大小、哈希算法与值", "description_en": 'Parse an MHL file: entries, files, sizes, hash algorithms and values', "risk": "只读",
     "params": [_p("<文件.mhl>", True, "MHL 文件"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["file", "entries", "items[{file,size,hashes}]"]},
    {"name": "verify mhl check", "usage": "jdit verify mhl check --mhl <文件.mhl> --dir <目录> [--json]",
     "description": "按 MHL 核对目录：缺失/大小不符/哈希不符（mismatch）清单；不支持的哈希算法明确列出；有问题退出码 1", "description_en": 'Check a directory against an MHL file: missing/size-mismatch/hash-mismatch (mismatch) lists; unsupported hash algorithms are listed explicitly; exit code 1 if problems exist',
     "risk": "只读",
     "params": [_p("--mhl", True, "MHL 文件"), _p("--dir", True, "素材目录"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["pass", "ok", "missing", "extra", "sizeDiff", "hashDiff", "unsupported", "invalid"]},
    {"name": "verify report", "usage": "jdit verify report --result <结果.json> --out <报告.csv|.xlsx> [--force] [--json]",
     "description": "把 verify compare 的 JSON 结果导出为 CSV 或 XLSX 报告", "description_en": 'Export a verify compare JSON result as a CSV or XLSX report',
     "risk": "写新文件",
     "params": [_p("--result", True, "compare 的 --json 输出或 result 对象 JSON"),
                _p("--out", True, "输出 .csv 或 .xlsx"), _p("--force", False, "允许覆盖", "flag"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["rows", "out", "pass"]},
    {"name": "analyze profiles", "usage": "jdit analyze profiles [--json]",
     "description": "列 Analyzer 支持的 Log/显示曲线与文件名识别规则", "description_en": 'List the Log/display curves and filename-recognition rules the Analyzer supports', "risk": "只读",
     "params": [_p("--json", False, "JSON 输出", "flag")],
     "output": ["profiles[{key,name,gray,black,high_t,low_t,src,note}]", "camera_patterns"]},
    {"name": "analyze image", "usage": "jdit analyze image <图片> [--profile auto|display|logc4|logc3|slog3|log3g10|dlog] [--json]",
     "description": "单帧分析：曝光 EV、黑位、截断、三分区 IRE/色偏、综合判定（复用 Analyzer 纯逻辑，需 numpy+Pillow）", "description_en": 'Single-frame analysis: exposure EV, black level, clipping, three-zone IRE/color cast, overall verdicts (reuses Analyzer pure logic; needs numpy+Pillow)',
     "risk": "只读",
     "params": [_p("<图片>", True, "PNG/JPG/TIFF 等静帧"), _p("--profile", False, "auto 按文件名识别，缺省 auto"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["file", "profile", "detected_camera", "exposure", "zones", "verdicts", "summary"]},
    {"name": "backup create", "usage": "jdit backup create [--out <备份.zip>] [--force] [--json]",
     "description": "备份 CLI 状态（素材状态库、列映射预设、重命名撤销日志）为单个 zip；不备份原始素材", "description_en": 'Back up CLI state (material store, column-mapping presets, rename undo log) as one zip; original media is not backed up',
     "risk": "写新文件",
     "params": [_p("--out", False, "输出 zip，缺省状态目录 backups/ 下带时间戳"),
                _p("--force", False, "允许覆盖", "flag"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["out", "files", "bytes"]},
    {"name": "backup restore", "usage": "jdit backup restore <备份.zip> [--json]",
     "description": "恢复 CLI 状态；恢复前自动把当前状态备份到 backups/pre-restore-*.zip", "description_en": 'Restore CLI state; current state is automatically backed up to backups/pre-restore-*.zip first',
     "risk": "改文件（状态目录）",
     "params": [_p("<备份.zip>", True, "backup create 生成的 zip"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["restored_files", "pre_restore_backup", "state"]},
    {"name": "backup list", "usage": "jdit backup list [--json]",
     "description": "列状态目录 backups/ 下的备份", "description_en": 'List backups under the state dir backups/', "risk": "只读",
     "params": [_p("--json", False, "JSON 输出", "flag")], "output": ["backups[{path,bytes,modified}]", "dir"]},
    {"name": "skill export", "usage": "jdit skill export [--out SKILL.md] [--force] [--json]",
     "description": "从 COMMANDS 注册表自动生成给 Agent 读的 SKILL.md 与 SKILL.en.md（单一事实源）；缺省写 cli/ 下两份", "description_en": 'Generate the agent-facing SKILL.md and SKILL.en.md from the COMMANDS registry (single source of truth); by default writes both under cli/',
     "risk": "写新文件",
     "params": [_p("--out", False, "输出路径，缺省 cli/SKILL.md（同时生成 .en.md）"), _p("--force", False, "允许覆盖", "flag"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["out", "commands", "version", "bytes"]},
    {"name": "project init", "usage": "jdit project init <目录> --name <片名> [--force] [--json]",
     "description": "建项目结构：jdit-project.json 清单 + days/ presets/ exports/ material/；只建目录与清单，不动原始素材，不预设代理规格", "description_en": 'Create a project structure: jdit-project.json manifest + days/ presets/ exports/ material/; only creates directories and the manifest, never touches original media, presets no proxy specs',
     "risk": "写新文件",
     "params": [_p("<目录>", True, "项目目录（不存在则创建）"), _p("--name", True, "片名"),
                _p("--force", False, "已有 jdit-project.json 时允许覆盖清单", "flag"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["project", "name", "config", "dirs"]},
    {"name": "project open", "usage": "jdit project open <目录> [--json]",
     "description": "打开项目并记为当前项目（状态目录 current-project.json），day 等命令缺省作用于它", "description_en": 'Open a project and remember it as the current project (state dir current-project.json); day and similar commands default to it',
     "risk": "写新文件（状态目录）",
     "params": [_p("<目录>", True, "project init 建的项目目录"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["project", "name", "days"]},
    {"name": "project status", "usage": "jdit project status [<目录>] [--json]",
     "description": "看项目概况：片名、日期包数、每包产出文件数；缺省看当前项目", "description_en": 'Project overview: title, number of day packages, output file count per package; defaults to the current project',
     "risk": "只读",
     "params": [_p("[<目录>]", False, "项目目录，缺省当前项目"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["project", "name", "created_at", "days[{date,files,by_dir}]", "current"]},
    {"name": "project list", "usage": "jdit project list [--json]",
     "description": "列本机初始化/打开过的项目（状态目录登记表）", "description_en": 'List projects initialized/opened on this machine (state-dir registry)',
     "risk": "只读", "params": [_p("--json", False, "JSON 输出", "flag")],
     "output": ["projects[{name,project,last_opened_at,exists}]", "current"]},
    {"name": "project show", "usage": "jdit project show [<目录>] [--json]",
     "description": "project status 的别名", "description_en": 'Alias of project status',
     "risk": "只读",
     "params": [_p("[<目录>]", False, "项目目录，缺省当前项目"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["project", "name", "created_at", "days[{date,files,by_dir}]", "current"]},
    {"name": "day create", "usage": "jdit day create --date YYYY-MM-DD [--project <目录>] [--json]",
     "description": "建日期包 days/<日期>/{sheets,material,exports,verify,stills} + day.json 清单；一天一个日期包，产出进对应文件夹", "description_en": 'Create a day package days/<date>/{sheets,material,exports,verify,stills} + day.json manifest; one package per day, outputs go into the matching folders',
     "risk": "写新文件",
     "params": [_p("--date", True, "拍摄日期 YYYY-MM-DD"), _p("--project", False, "项目目录，缺省当前项目"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["project", "date", "day_dir", "dirs", "existed"]},
    {"name": "day list", "usage": "jdit day list [--project <目录>] [--json]",
     "description": "列已有日期包及每包产出清单（各子目录文件数）", "description_en": "List day packages with each package's output summary (file counts per subfolder)",
     "risk": "只读",
     "params": [_p("--project", False, "项目目录，缺省当前项目"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["project", "days[{date,day_dir,files,by_dir}]"]},
    {"name": "day show", "usage": "jdit day show --date YYYY-MM-DD [--project <目录>] [--json]",
     "description": "看单个日期包：清单与各子目录文件列表", "description_en": 'Show one day package: manifest and file lists per subfolder',
     "risk": "只读",
     "params": [_p("--date", True, "拍摄日期 YYYY-MM-DD"), _p("--project", False, "项目目录，缺省当前项目"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["project", "date", "day_dir", "manifest", "files_by_dir"]},
    {"name": "jobs list", "usage": "jdit jobs list [--limit N] [--json]",
     "description": "列最近命令执行记录（任务历史）：命令、开始时间、状态、退出码；每条 jdit 命令自动留记录", "description_en": 'List recent command runs (job history): command, start time, status, exit code; every jdit command records itself',
     "risk": "只读",
     "params": [_p("--limit", False, "最多列几条，缺省 20", "int"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["jobs[{id,command,argv,started_at,finished_at,status,exit_code,pid}]", "total"]},
    {"name": "jobs status", "usage": "jdit jobs status <id> [--json]",
     "description": "查单条任务记录详情（含结果摘要）；进程已不在但没留完成记录的标 interrupted", "description_en": 'Show one job record in detail (with result summary); a job whose process is gone without a finish record is marked interrupted',
     "risk": "只读",
     "params": [_p("<id>", True, "jobs list 里的任务 id"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["id", "command", "argv", "started_at", "finished_at", "status", "exit_code", "pid", "result_summary", "error"]},
    {"name": "jobs cancel", "usage": "jdit jobs cancel <id> [--json]",
     "description": "取消正在运行的任务（对记录的 pid 发 SIGTERM）；已结束的拒绝取消退出码 4", "description_en": 'Cancel a running job (SIGTERM to the recorded pid); exit code 4 if it already finished',
     "risk": "改进程状态",
     "params": [_p("<id>", True, "任务 id"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["id", "command", "status", "pid"]},
    {"name": "analyze batch", "usage": "jdit analyze batch <目录> --out <报告.json|.xlsx> [--profile auto|display|logc4|logc3|slog3|log3g10|dlog] [--recursive] [--force] [--json]",
     "description": "批量分析目录内静帧（png/jpg/tiff 等），逐张曝光/色偏/判定汇总成报告；有打不开的图列清单退出码 1，0 张图退出码 3", "description_en": 'Batch-analyze stills in a directory (png/jpg/tiff etc.), summarizing exposure/color cast/verdicts per frame into a report; unreadable images are listed with exit code 1, zero images exit code 3',
     "risk": "写新文件",
     "params": [_p("<目录>", True, "静帧目录"), _p("--out", True, "报告 .json 或 .xlsx"),
                _p("--profile", False, "缺省 auto 按文件名识别"), _p("--recursive", False, "含子目录", "flag"),
                _p("--force", False, "允许覆盖", "flag"), _p("--json", False, "JSON 输出", "flag")],
     "output": ["dir", "images", "analyzed", "failed", "items", "out"]},
    {"name": "analyze resolve-current", "usage": "jdit analyze resolve-current [--profile auto|display|logc4|logc3|slog3|log3g10|dlog] [--json]",
     "description": "分析达芬奇当前播放头帧（走 Analyzer 现有 ResolveBridge 官方脚本接口抓缩略图，含调色/输出变换，缺省 display）；达芬奇未开/无项目明确报错退出 3", "description_en": "Analyze the frame at DaVinci Resolve's playhead (via the Analyzer's existing ResolveBridge official scripting interface thumbnail, including grade/output transform; default display); explicit error exit 3 if Resolve is not open or has no project",
     "risk": "只读",
     "params": [_p("--profile", False, "缺省 display（缩略图已含输出变换）；auto 按当前片段名识别"),
                _p("--json", False, "JSON 输出", "flag")],
     "output": ["source", "clip_name", "timecode", "profile", "exposure", "zones", "verdicts", "summary"]},
]


class CliError(Exception):
    def __init__(self, message, code=2):
        super().__init__(message)
        self.code = code


def abspath(p):
    return os.path.abspath(os.path.expanduser(p))


_last_emit = {}


def emit(command, exit_code, json_mode, result=None, error=None, human=""):
    if LANG == "en":
        error = localize_text(error) if error else error
        human = localize_text(human) if human else human
    _last_emit.clear()
    _last_emit.update({"command": command, "exit_code": exit_code,
                       "result": result, "error": error})
    if json_mode:
        obj = {"ok": exit_code == 0, "command": command}
        if result is not None:
            obj["result"] = result
        if error is not None:
            obj["error"] = {"message": error, "code": exit_code}
        print(json.dumps(obj, ensure_ascii=False))
    else:
        if human:
            print(human, file=sys.stdout if exit_code == 0 else sys.stderr)
        elif error:
            print(msg("error_prefix") + error, file=sys.stderr)
    return exit_code


def parse_opts(args, value_opts, flag_opts, multi_opts=()):
    """极简参数解析：未知参数/缺值 → CliError(2)。multi_opts 可重复、可跟多个值。
    Minimal arg parsing: unknown option / missing value -> CliError(2). multi_opts may repeat
    and take several values.
    """
    opts, flags, pos = {}, set(), []
    i = 0
    while i < len(args):
        a = args[i]
        if a in flag_opts:
            flags.add(a)
            i += 1
        elif a in multi_opts:
            vals = []
            i += 1
            while i < len(args) and not args[i].startswith("--"):
                vals.append(args[i])
                i += 1
            if not vals:
                raise CliError(msg("option_missing_value", name=a), 2)
            opts.setdefault(a, []).extend(vals)
        elif a in value_opts:
            if i + 1 >= len(args):
                raise CliError(msg("option_missing_value", name=a), 2)
            opts[a] = args[i + 1]
            i += 2
        elif a.startswith("--") and "=" in a:
            k, v = a.split("=", 1)
            if k in multi_opts:
                opts.setdefault(k, []).append(v)
            elif k in value_opts:
                opts[k] = v
            else:
                raise CliError(msg("unknown_option", name=k), 2)
            i += 1
        elif a.startswith("--"):
            raise CliError(msg("unknown_option", name=a), 2)
        else:
            pos.append(a)
            i += 1
    return opts, flags, pos


def require_opts(opts, names):
    for n in names:
        if n not in opts or opts[n] in ("", []):
            raise CliError(msg("missing_required", name=n), 2)


def require_file(p, label="文件"):
    p = abspath(p)
    if not os.path.isfile(p):
        raise CliError(msg("not_exist", label=LABEL_EN.get(label, label) if LANG == "en" else label, path=p), 3)
    return p


def require_dir(p, label="目录"):
    p = abspath(p)
    if not os.path.isdir(p):
        raise CliError(msg("not_exist", label=LABEL_EN.get(label, label) if LANG == "en" else label, path=p), 3)
    return p


def prepare_out(p, force):
    p = abspath(p)
    if os.path.exists(p) and not force:
        raise CliError(msg("output_exists", path=p), 4)
    parent = os.path.dirname(p)
    if parent:
        os.makedirs(parent, exist_ok=True)
    return p


def call_bridge(op, args):
    node = shutil.which("node")
    if not node:
        raise CliError("找不到 node，engine 命令需要 Node.js（见 cli/README.md）", 3)
    proc = subprocess.run(
        [node, BRIDGE], input=json.dumps({"op": op, "args": args}, ensure_ascii=False),
        capture_output=True, text=True,
        env=dict(os.environ, JDIT_LANG=LANG))
    out = (proc.stdout or "").strip().splitlines()
    if not out:
        raise CliError("engine 无输出：%s" % (proc.stderr or "").strip()[-500:], 3)
    try:
        resp = json.loads(out[-1])
    except ValueError:
        raise CliError("engine 输出不可解析：%s" % out[-1][-500:], 3)
    if not resp.get("ok"):
        raise CliError("engine 报错：%s" % resp.get("error", "未知错误"), 3)
    return resp["result"]


# ---------------- 重命名模块加载（无 GUI 环境注入 tkinter stub） ----------------
# Rename module loading (tkinter stub injected without a GUI)

_rename_mod = None


class _StubModule(types.ModuleType):
    def __getattr__(self, name):
        cls = type(name, (), {"__init__": lambda self, *a, **k: None})
        setattr(self, name, cls)
        return cls


def _install_tk_stub():
    tk = _StubModule("tkinter")
    ttk = _StubModule("tkinter.ttk")
    msg = _StubModule("tkinter.messagebox")
    tk.ttk = ttk
    tk.messagebox = msg
    sys.modules.setdefault("tkinter", tk)
    sys.modules.setdefault("tkinter.ttk", ttk)
    sys.modules.setdefault("tkinter.messagebox", msg)


def load_rename_module():
    global _rename_mod
    if _rename_mod is not None:
        return _rename_mod
    try:
        import tkinter  # noqa: F401
    except Exception:
        _install_tk_stub()
    spec = importlib.util.spec_from_file_location("jdit_rename", rename_py_path())
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _rename_mod = mod
    return mod


def state_dir():
    d = os.environ.get("JDIT_STATE_DIR") or os.path.join(os.path.expanduser("~"), ".j-dit")
    return abspath(d)


def undo_log_path():
    return os.path.join(state_dir(), "rename-undo.json")


def load_undo_log():
    p = undo_log_path()
    if not os.path.isfile(p):
        return {"batches": []}
    with open(p, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or not isinstance(data.get("batches"), list):
        raise CliError("撤销日志格式损坏：%s" % p, 3)
    return data


def save_undo_log(data):
    p = undo_log_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    return p


def plan_hash(doc):
    body = {k: v for k, v in doc.items() if k != "hash"}
    canonical = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# ---------------- meta 命令 ----------------
# meta commands

def cmd_doctor(json_mode):
    checks = []

    def add(name, ok, detail):
        if LANG == "en":
            name = LABEL_EN.get(name, name)
            detail = localize_text(detail)
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    add("python", True, sys.version.split()[0] + " (" + sys.executable + ")")
    node = shutil.which("node")
    if node:
        try:
            v = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10)
            add("node", v.returncode == 0, (v.stdout or v.stderr).strip() + " (" + node + ")")
        except Exception as e:
            add("node", False, str(e))
    else:
        add("node", False, "未找到 node，engine 命令与 mcp serve 需要 Node.js")
    for label, rel in [
        ("engine 文件", "engine/jdit-engine.js"),
        ("MCP server 文件", "engine/jdit-mcp-server.js"),
        ("Workbench HTML", "workbench/J-DIT_Workbench.html"),
        ("xlsx 库", "workbench/libs/xlsx.full.min.js"),
        ("engine bridge", "cli/engine-bridge.js"),
    ]:
        p = os.path.join(ROOT, rel)
        add(label, os.path.isfile(p), p if os.path.isfile(p) else "缺失：" + p)
    rp = rename_py_path()
    add("重命名模块文件", os.path.isfile(rp), rp if os.path.isfile(rp) else "缺失：" + rp)
    try:
        mod = load_rename_module()
        ok = all(hasattr(mod, n) for n in ("NamingRule", "plan_renames", "execute_renames"))
        add("重命名模块可加载", ok, "纯逻辑接口齐全" if ok else "接口不全")
    except Exception as e:
        add("重命名模块可加载", False, str(e))
    # 达芬奇脚本库是可选依赖（只有 analyze resolve-current 用），只报状态不判失败
    # DaVinci scripting library is optional (only analyze resolve-current needs it); report
    # status, never fail on it.
    lib, lib_source = pick_resolve_lib()
    add("达芬奇脚本库（可选）", True,
        "%s（%s）" % (lib, lib_source) if lib else
        "未找到 fusionscript.so，analyze resolve-current 不可用，其余命令不受影响")
    all_ok = all(c["ok"] for c in checks)
    sep = ": " if LANG == "en" else "："
    human = "\n".join(("✓ " if c["ok"] else "✗ ") + c["name"] + sep + c["detail"] for c in checks)
    human += "\n" + (msg("doctor_all_ok") if all_ok else msg("doctor_missing"))
    return emit("doctor", 0 if all_ok else 1, json_mode,
                result={"ok": all_ok, "checks": checks},
                error=None if all_ok else msg("doctor_error"), human=human)


def changelog_sections(text):
    """按 ## 版本标题切段，返回 [(标题, 段落全文)]，最新在最上。
    Split by ## version headings; return [(title, section text)], newest first.
    """
    sections, title, buf = [], None, []
    for line in text.splitlines():
        if line.startswith("## "):
            if title is not None:
                sections.append((title, "\n".join(buf).strip()))
            title, buf = line[3:].strip(), [line]
        elif title is not None:
            buf.append(line)
    if title is not None:
        sections.append((title, "\n".join(buf).strip()))
    return sections


def cmd_changelog(args, json_mode):
    opts, flags, pos = parse_opts(args, set(), {"--latest"})
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    path = os.path.join(ROOT, "CHANGELOG.en.md" if LANG == "en" else "CHANGELOG.md")
    if not os.path.isfile(path):
        raise CliError("更新日志不存在：%s" % path, 3)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    sections = changelog_sections(text)
    if not sections:
        raise CliError("%s 里没有版本段（## 标题）：%s" % (os.path.basename(path), path), 3)
    latest_title, latest_text = sections[0]
    shown = latest_text if "--latest" in flags else text.strip()
    return emit("changelog", 0, json_mode,
                result={"version": latest_title, "latest": latest_text,
                        "changelog": shown},
                human=shown)


def cmd_capabilities(json_mode):
    exit_codes = EXIT_CODES_EN if LANG == "en" else EXIT_CODES
    commands = [localized_command(c) for c in COMMANDS]
    result = {"version": VERSION, "lang": LANG, "commands": commands,
              "exit_codes": exit_codes}
    lines = [msg("capabilities_title", version=VERSION)]
    for c in commands:
        lines.append("  %-28s [%s] %s" % (c["name"], c["risk"], c["description"]))
    lines.append(msg("exit_codes_label") + ("; " if LANG == "en" else "；").join(
        "%s=%s" % kv for kv in exit_codes.items()))
    return emit("capabilities", 0, json_mode, result=result, human="\n".join(lines))


def cmd_schema(args, json_mode):
    name = " ".join(args).strip()
    if not name:
        raise CliError("用法：jdit schema <命令>，如 jdit schema sheets merge", 2)
    for c in COMMANDS:
        if c["name"] == name:
            view = localized_command(c)
            human = msg("schema_human", desc=view["description"], usage=view["usage"],
                        risk=view["risk"],
                        params="\n".join(
                            "  %s%s %s" % (p["name"],
                                           msg("required_mark") if p["required"] else "",
                                           p["description"])
                            for p in view["params"]) or msg("none"),
                        output=", ".join(view["output"]))
            return emit("schema", 0, json_mode, result=view, human=human)
    raise CliError("未知命令：%s（用 jdit capabilities 看全部命令）" % name, 2)


def cmd_mcp_serve(extra_args):
    node = shutil.which("node")
    if not node:
        raise CliError("找不到 node，mcp serve 需要 Node.js", 3)
    server = os.path.join(ROOT, "engine", "jdit-mcp-server.js")
    if not os.path.isfile(server):
        raise CliError("MCP server 文件不存在：%s" % server, 3)
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(node, [node, server] + extra_args)
    return 0


# ---------------- engine 命令 ----------------
# engine commands

def dropped_human(dropped):
    # 没读进来的行清单：行号+原因+来源，不静默丢弃
    # Rows not read in: line + reason + source, never silently dropped.
    if not dropped:
        return ""
    return "\n没读进来的行清单（行号/原因，不静默丢弃）：\n" + "\n".join(
        "  %s 第%d行 %s %s" % (d.get("source", ""), d.get("line", 0),
                                d.get("reason", ""), d.get("detail", ""))
        for d in dropped)


def problems_error(unmatched, conflicts, dropped):
    # 异常汇总文案：未匹配/ID 冲突/丢弃行任一存在即退出码 1
    # Problem summary: exit code 1 when unmatched, ID conflicts or dropped
    # rows exist.
    if unmatched or conflicts:
        return ("有 %d 条未匹配、%d 组 ID 冲突、%d 行没读进来，需人工确认"
                % (len(unmatched), len(conflicts), len(dropped)))
    if dropped:
        return "有 %d 行没读进来，需人工核对原文件" % len(dropped)
    return None


def cmd_sheets_merge(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--script", "--camera", "--out", "--map-preset", "--date"}, {"--force"})
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    require_opts(opts, ["--script", "--camera", "--out"])
    script = require_file(opts["--script"], "场记单")
    camera = require_file(opts["--camera"], "摄影单")
    out = prepare_out(opts["--out"], "--force" in flags)
    date = normalize_shooting_date(opts.get("--date")) if opts.get("--date") else None
    if opts.get("--date") and not date:
        raise CliError("--date 格式应为 YYYY-MM-DD：%s" % opts["--date"], 2)
    r = call_bridge("merge", {"script": script, "camera": camera, "out": out, "date": date,
                              "colMaps": col_maps_from_opts(opts)})
    conflicts = r.get("conflicts") or []
    dropped = r.get("dropped") or []
    result = {"script": r["script"], "camera": r["camera"], "merged": r["merged"],
              "stats": r["stats"], "unmatched": r["unmatched"], "conflicts": conflicts,
              "dropped": dropped, "skipped": r.get("skipped") or [], "out": out}
    unmatched = r["unmatched"]
    human = "场记 %d 条，摄影 %d 条，合并 %d 条，未匹配 %d 条。\n输出：%s" % (
        r["script"], r["camera"], r["merged"], len(unmatched), out)
    if unmatched:
        human += "\n未匹配清单（弹给人工确认，不擅自删除或改名）：\n" + "\n".join(
            "  %s 场%s 镜%s 条%s %s %s" % (u["status"], u.get("scene", ""), u.get("shot", ""),
                                        u.get("take", ""), u.get("filename", ""),
                                        u.get("jd_id", "")) for u in unmatched)
    if conflicts:
        human += "\nID冲突清单（同 ID 但 TC/场/镜/条不一致，不静默合并）：\n" + "\n".join(
            "  " + c["desc"] for c in conflicts)
    human += dropped_human(dropped)
    problems = len(unmatched) + len(conflicts) + len(dropped)
    return emit("sheets merge", 1 if problems else 0, json_mode, result=result,
                error=problems_error(unmatched, conflicts, dropped),
                human=human)


def cmd_sheets_export_silverstack(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--script", "--camera", "--out", "--date", "--map-preset"}, {"--force"})
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    require_opts(opts, ["--script", "--camera", "--out"])
    script = require_file(opts["--script"], "场记单")
    camera = require_file(opts["--camera"], "摄影单")
    out = prepare_out(opts["--out"], "--force" in flags)
    r = call_bridge("silverstack", {"script": script, "camera": camera, "out": out,
                                    "date": opts.get("--date"),
                                    "colMaps": col_maps_from_opts(opts)})
    unmatched = r.get("unmatched") or []
    conflicts = r.get("conflicts") or []
    dropped = r.get("dropped") or []
    result = {"rows": r["rows"], "stats": r["stats"], "unmatched": unmatched,
              "conflicts": conflicts, "dropped": dropped,
              "skipped": r.get("skipped") or [], "out": out}
    human = "Silverstack 导入 CSV 已导出 %d 行：%s" % (r["rows"], out)
    if unmatched:
        human += "\n有 %d 条未匹配，需人工确认后再导入（不擅自删除或改名）：" % len(unmatched)
        for u in unmatched:
            human += "\n  %s 场%s 镜%s 条%s %s %s" % (u["status"], u["scene"], u["shot"], u["take"], u["filename"], u.get("jd_id", ""))
    if conflicts:
        human += "\nID冲突清单（同 ID 但 TC/场/镜/条不一致）：" + "".join(
            "\n  " + c["desc"] for c in conflicts)
    human += dropped_human(dropped)
    problems = len(unmatched) + len(conflicts) + len(dropped)
    return emit("sheets export silverstack", 1 if problems else 0, json_mode, result=result,
                error=problems_error(unmatched, conflicts, dropped),
                human=human)


def cmd_material_build(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--out"}, {"--force"}, multi_opts={"--csv"})
    if pos:
        raise CliError("多余参数：%s（CSV 文件请跟在 --csv 后）" % " ".join(pos), 2)
    require_opts(opts, ["--csv", "--out"])
    csvs = [require_file(f, "Silverstack CSV") for f in opts["--csv"]]
    out = prepare_out(opts["--out"], "--force" in flags)
    r = call_bridge("material", {"csv": csvs, "out": out})
    conflicts = r.get("conflicts") or []
    dropped = r.get("dropped") or []
    result = {"files": r["files"], "clips": r["clips"], "groups": r["groups"],
              "conflicts": conflicts, "dropped": dropped, "out": out}
    human = "素材检索表已生成：%d 份 CSV，%d 条素材，%d 组。\n输出：%s" % (
        r["files"], r["clips"], r["groups"], out)
    if conflicts:
        human += "\nID冲突清单（同 ID 但 TC/场/镜/条不一致）：" + "".join(
            "\n  " + c["desc"] for c in conflicts)
    human += dropped_human(dropped)
    return emit("material build", 1 if (conflicts or dropped) else 0, json_mode, result=result,
                error=problems_error([], conflicts, dropped),
                human=human)


def cmd_verify_compare(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--source", "--target", "--mode"}, set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    require_opts(opts, ["--source", "--target"])
    source = require_dir(opts["--source"], "源目录")
    target = require_dir(opts["--target"], "目标目录")
    mode = opts.get("--mode", "hash")
    if mode not in ("hash", "size"):
        raise CliError("--mode 只能是 hash 或 size", 2)
    r = call_bridge("verify", {"source": source, "target": target, "mode": mode})
    result = {"pass": r["pass"], "mode": r["mode"], "ok": r["ok"], "missing": r["missing"],
              "extra": r["extra"], "sizeDiff": r["sizeDiff"], "hashDiff": r["hashDiff"],
              "source": source, "target": target}
    if r["pass"]:
        human = "校验通过（%s）：%d 个文件一致。" % (
            "大小+SHA-256" if mode == "hash" else "仅大小", r["ok"])
    else:
        human = "校验不通过：一致 %d，缺失 %d，大小不符 %d，哈希不符 %d，目标多出 %d。差异清单弹给人工，不擅自处理。" % (
            r["ok"], len(r["missing"]), len(r["sizeDiff"]), len(r["hashDiff"]), len(r["extra"]))
        for label, key in (("缺失", "missing"), ("目标多出", "extra"), ("大小不符", "sizeDiff"), ("哈希不符", "hashDiff")):
            if r[key]:
                human += "\n%s：%s" % (label, ", ".join(r[key]))
    return emit("verify compare", 0 if r["pass"] else 1, json_mode, result=result,
                error=None if r["pass"] else "校验不通过，差异清单见 result", human=human)


# ---------------- sheets inspect / map / check / export ----------------

# 全部解析字段都可手动映射，与 Workbench JDIT_COLMAP_FIELDS 同口径；
# 旧预设字段 lens 归一到 lensType。
# Every parser field can be mapped manually, same scope as Workbench
# JDIT_COLMAP_FIELDS; legacy preset field "lens" normalizes to lensType.
SCRIPT_MAP_FIELDS = {"scene", "shot", "take", "filename", "reel", "clip",
                     "cameraLabel", "comment", "notes", "label", "tags",
                     "atmosphere", "shotSize", "manufacture"}
CAMERA_MAP_FIELDS = {"filename", "scene", "shot", "take", "clip", "reel",
                     "cameraStart", "actionStart", "actionEnd", "lensType",
                     "zoom", "focus", "filters", "externalND", "lut",
                     "cameraName", "cameraLabel", "colorTemperature",
                     "shutterAngle", "iso", "tStop", "fps",
                     "recordingFormat", "aspectRatio", "movement", "notes",
                     "description", "label", "shotNotes"}
MAP_FIELDS = SCRIPT_MAP_FIELDS | CAMERA_MAP_FIELDS | {"lens"}


def presets_dir():
    return os.path.join(state_dir(), "presets")


def preset_path(name):
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        raise CliError("预设名不合法：%s" % name, 2)
    return os.path.join(presets_dir(), name + ".json")


def load_map_preset(name):
    p = preset_path(name)
    if not os.path.isfile(p):
        raise CliError("列映射预设不存在：%s（用 jdit sheets map list 看已有预设）" % name, 3)
    try:
        with open(p, encoding="utf-8") as f:
            doc = json.load(f)
    except ValueError as e:
        raise CliError("列映射预设不是合法 JSON：%s" % e, 3)
    return doc.get("preset", doc), p


def parse_map_spec(spec, label, kind=None):
    out = {}
    if not spec:
        return out
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise CliError("%s 格式应为 字段=列下标，如 scene=0,shot=1：%s" % (label, part), 2)
        k, v = part.split("=", 1)
        k = k.strip()
        allowed = (SCRIPT_MAP_FIELDS if kind == "script"
                   else CAMERA_MAP_FIELDS | {"lens"} if kind == "camera"
                   else MAP_FIELDS)
        if k not in allowed:
            raise CliError("%s 未知字段：%s（可用：%s）" % (label, k, ", ".join(sorted(allowed))), 2)
        if k == "lens":
            k = "lensType"
        try:
            idx = int(v.strip())
        except ValueError:
            raise CliError("%s 列下标必须是整数：%s" % (label, part), 2)
        if idx < 0:
            raise CliError("%s 列下标不能为负：%s" % (label, part), 2)
        out[k] = idx
    return out


def col_maps_from_opts(opts):
    if "--map-preset" not in opts:
        return None
    preset, _ = load_map_preset(opts["--map-preset"])
    return {"script": preset.get("script") or None, "camera": preset.get("camera") or None}


def cmd_sheets_inspect(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--type", "--map-preset"}, set())
    if len(pos) != 1:
        raise CliError("用法：jdit sheets inspect <文件> [--type script|camera] [--map-preset <名>]", 2)
    f = require_file(pos[0], "场记/摄影单")
    typ = opts.get("--type")
    if typ and typ not in ("script", "camera"):
        raise CliError("--type 只能是 script 或 camera", 2)
    col_map = None
    if "--map-preset" in opts:
        preset, _ = load_map_preset(opts["--map-preset"])
        col_map = preset.get(typ) if typ else (preset.get("script") or preset.get("camera"))
    r = call_bridge("inspect", {"file": f, "type": typ, "colMap": col_map})
    result = dict(r)
    result["file"] = f
    human = "%s：%s，共 %d 行，表头在第 %d 行，解析 %d 条。\n表头：%s\n识别列：%s" % (
        f, ("camera sheet" if LANG == "en" else "摄影单") if r["kind"] == "camera" else ("script sheet" if LANG == "en" else "场记单"), r["rows"], r["header_row"] + 1,
        r["records"], " | ".join(r["header"]),
        ", ".join("%s=%s[%d]" % (k, v["header"], v["index"]) for k, v in r["recognized"].items()) or "（无）")
    if r["unrecognized"]:
        human += "\n未识别列：%s" % ", ".join("%s[%d]" % (u["header"], u["index"]) for u in r["unrecognized"])
    if r["warnings"]:
        human += "\n警告：%s" % "；".join(r["warnings"])
    dropped = r.get("dropped_rows") or []
    human += dropped_human([dict(d, source=r["kind"]) for d in dropped])
    bad = r["records"] == 0 or bool(dropped)
    return emit("sheets inspect", 1 if bad else 0, json_mode, result=result,
                error="解析出 0 条记录或有行没读进来，检查表头/列映射（见 warnings/dropped_rows）" if bad else None, human=human)


def cmd_sheets_map_save(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--name", "--script-map", "--camera-map"}, {"--force"})
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    require_opts(opts, ["--name"])
    script_map = parse_map_spec(opts.get("--script-map"), "--script-map", "script")
    camera_map = parse_map_spec(opts.get("--camera-map"), "--camera-map", "camera")
    if not script_map and not camera_map:
        raise CliError("至少给 --script-map 或 --camera-map 之一", 2)
    p = prepare_out(preset_path(opts["--name"]), "--force" in flags)
    preset = {"script": script_map, "camera": camera_map}
    doc = {"version": 1, "kind": "jdit-colmap-preset", "name": opts["--name"],
           "created_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
           "preset": preset}
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    return emit("sheets map save", 0, json_mode,
                result={"name": opts["--name"], "preset": preset, "path": p},
                human="列映射预设已保存：%s\n%s" % (p, json.dumps(preset, ensure_ascii=False)))


def cmd_sheets_map_list(args, json_mode):
    opts, flags, pos = parse_opts(args, set(), set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    d = presets_dir()
    names = []
    if os.path.isdir(d):
        names = sorted(fn[:-5] for fn in os.listdir(d) if fn.endswith(".json"))
    return emit("sheets map list", 0, json_mode, result={"presets": names, "dir": d},
                human="列映射预设 %d 个（%s）：%s" % (len(names), d, ", ".join(names) or "（无）"))


def cmd_sheets_map_show(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--name"}, set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    require_opts(opts, ["--name"])
    preset, p = load_map_preset(opts["--name"])
    return emit("sheets map show", 0, json_mode,
                result={"name": opts["--name"], "preset": preset, "path": p},
                human="%s：%s" % (p, json.dumps(preset, ensure_ascii=False)))


def read_merged_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise CliError("合并 CSV 没有数据行：%s" % path, 3)
    header = list(rows[0].keys())
    need = ["status", "scene", "shot", "take", "filename"]
    missing = [c for c in need if c not in header]
    if missing:
        raise CliError("不是 jdit sheets merge 的合并 CSV，缺列：%s" % ", ".join(missing), 3)
    return rows


def cmd_sheets_check(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--merged"}, set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    require_opts(opts, ["--merged"])
    merged = require_file(opts["--merged"], "合并 CSV")
    rows = read_merged_csv(merged)
    stats, unmatched, missing_fields, seen, duplicates = {}, [], [], {}, []
    for i, r in enumerate(rows, start=2):
        status = (r.get("status") or "").strip()
        stats[status] = stats.get(status, 0) + 1
        jd_id = (r.get("JD-ID") or r.get("jdId") or "").strip() or \
            jd_asset_id("", r.get("reel", ""),
                        r.get("clip") or clip_from_asset_name(r.get("filename", ""), r.get("reel", ""))) or ""
        item = {"line": i, "status": status, "scene": r.get("scene", ""), "shot": r.get("shot", ""),
                "take": r.get("take", ""), "filename": r.get("filename", ""), "jd_id": jd_id}
        if "only" in status:
            unmatched.append(item)
        miss = [k for k in ("scene", "shot", "take", "filename") if not str(r.get(k) or "").strip()]
        if miss:
            missing_fields.append(dict(item, missing=miss))
        key = (str(r.get("filename") or "").strip().upper(), status)
        if key[0]:
            if key in seen:
                duplicates.append(dict(item, first_line=seen[key]))
            else:
                seen[key] = i
    id_rows = [dict(r, jdId=(r.get("JD-ID") or r.get("jdId") or "").strip() or
                    jd_asset_id("", r.get("reel", ""),
                                r.get("clip") or clip_from_asset_name(r.get("filename", ""), r.get("reel", ""))) or "")
               for r in rows]
    id_conflicts = asset_id_conflicts(id_rows)
    result = {"merged": merged, "rows": len(rows), "stats": stats, "unmatched": unmatched,
              "missing_fields": missing_fields, "duplicates": duplicates,
              "id_conflicts": id_conflicts}
    problems = len(unmatched) + len(missing_fields) + len(duplicates) + len(id_conflicts)
    human = "合并 CSV 共 %d 行，状态分布 %s。未匹配 %d，缺场镜条/文件名 %d，重复 %d，ID冲突 %d 组。" % (
        len(rows), json.dumps(stats, ensure_ascii=False), len(unmatched),
        len(missing_fields), len(duplicates), len(id_conflicts))
    for c in id_conflicts:
        human += "\n  ID冲突 %s" % c["desc"]
    for label, items in (("未匹配", unmatched), ("缺字段", missing_fields), ("重复", duplicates)):
        for it in items:
            human += "\n  %s 第%d行 %s 场%s 镜%s 条%s %s" % (
                label, it["line"], it["status"], it["scene"], it["shot"], it["take"], it["filename"])
    return emit("sheets check", 1 if problems else 0, json_mode, result=result,
                error="复查发现 %d 处问题，清单见 result" % problems if problems else None, human=human)


def cmd_sheets_check_params(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--merged", "--out", "--iso-stops", "--wb-k",
                                         "--tstop-stops", "--focal-ratio"}, {"--force"})
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    require_opts(opts, ["--merged"])
    merged = require_file(opts["--merged"], "合并 CSV")
    thresholds = {}
    for opt, key in (("--iso-stops", "isoStops"), ("--wb-k", "wbK"),
                     ("--tstop-stops", "tStopStops"), ("--focal-ratio", "focalRatio")):
        if opt in opts:
            try:
                thresholds[key] = float(opts[opt])
            except ValueError:
                raise CliError("%s 要数字：%s" % (opt, opts[opt]), 2)
            if thresholds[key] <= 0:
                raise CliError("%s 必须大于 0：%s" % (opt, opts[opt]), 2)
    r = call_bridge("check-params", {"merged": merged, "thresholds": thresholds or None})
    anomalies = r.get("anomalies") or []
    out = None
    if opts.get("--out"):
        out = prepare_out(opts["--out"], "--force" in flags)
        cols = ["jd_id", "clip", "filename", "scene", "shot", "take", "camera",
                "field", "label", "value", "baseline", "desc"]
        with open(out, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(anomalies)
    result = dict(r, merged=merged, out=out)
    human = "参数检查：%d 条带参数记录、%d 个场次+机位组，异常 %d 处。" % (
        r.get("rows", 0), r.get("groups", 0), len(anomalies))
    for sk in r.get("skippedFields") or []:
        human += "\n  跳过 %s：%s" % (sk["label"], sk["reason"])
    for a in anomalies:
        human += "\n  %s（%s）" % (a["desc"], a["filename"] or a["clip"])
    if out:
        human += "\n异常清单已导出：%s" % out
    return emit("sheets check-params", 1 if anomalies else 0, json_mode, result=result,
                error="查到 %d 处参数突变，清单见 result" % len(anomalies) if anomalies else None,
                human=human)


def cmd_sheets_export_ok_list(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--merged", "--out"}, {"--force"}, multi_opts={"--csv"})
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    require_opts(opts, ["--out"])
    if bool(opts.get("--csv")) == bool(opts.get("--merged")):
        raise CliError("--csv（Silverstack CSV）与 --merged（合并 CSV）二选一", 2)
    out = prepare_out(opts["--out"], "--force" in flags)
    if opts.get("--csv"):
        csvs = [require_file(f, "Silverstack CSV") for f in opts["--csv"]]
        r = call_bridge("ok-list-csv", {"csv": csvs, "out": out})
    else:
        merged = require_file(opts["--merged"], "合并 CSV")
        r = call_bridge("ok-list-merged", {"merged": merged, "out": out})
    conflicts = r.get("conflicts") or []
    dropped = r.get("dropped") or []
    result = {"rows": r["rows"], "source_rows": r["source_rows"], "conflicts": conflicts,
              "dropped": dropped, "out": out}
    human = "OK 清单已导出 %d 条（源 %d 条）：%s" % (r["rows"], r["source_rows"], out)
    if conflicts:
        human += "\nID冲突清单（同 ID 但 TC/场/镜/条不一致）：" + "".join(
            "\n  " + c["desc"] for c in conflicts)
    human += dropped_human(dropped)
    return emit("sheets export ok-list", 1 if (conflicts or dropped) else 0, json_mode, result=result,
                error=problems_error([], conflicts, dropped),
                human=human)


def cmd_sheets_export_drylab(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--merged", "--out"}, {"--force", "--no-script", "--no-camera"})
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    require_opts(opts, ["--merged", "--out"])
    merged = require_file(opts["--merged"], "合并 CSV")
    out = prepare_out(opts["--out"], "--force" in flags)
    r = call_bridge("drylab", {"merged": merged, "out": out,
                               "includeScript": "--no-script" not in flags,
                               "includeCamera": "--no-camera" not in flags})
    reserved = r.get("reserved_columns") or []
    return emit("sheets export drylab", 0, json_mode,
                result={"rows": r["rows"], "reserved_columns": reserved, "out": out},
                human="Drylab CSV 已导出 %d 行：%s\nDrylab 预留列（本工具不填、导出为空）：%d 列 %s"
                      % (r["rows"], out, len(reserved), ", ".join(reserved)))


# ---------------- material 状态库 ----------------
# material state store

def material_state_path():
    return os.path.join(state_dir(), "material-index.json")


def load_material_state(required=False):
    p = material_state_path()
    if not os.path.isfile(p):
        if required:
            raise CliError("素材状态库为空（%s 不存在），先 jdit material append" % p, 3)
        return {"version": 1, "rows": [], "appends": []}, p
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
    except ValueError as e:
        raise CliError("素材状态库损坏：%s" % e, 3)
    if not isinstance(data, dict) or not isinstance(data.get("rows"), list):
        raise CliError("素材状态库格式不对：%s" % p, 3)
    data.setdefault("appends", [])
    for row in data["rows"]:
        if isinstance(row, dict):
            ensure_material_asset_id(row, row.get("_day") or row.get("date") or
                                     row.get("Shooting Date") or "")
    return data, p


def save_material_state(data):
    p = material_state_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)
    return p


def material_key(row):
    return "|".join([str(row.get("_day", "")), str(row.get("Name", "")).strip().upper(),
                     str(row.get("reelName") or row.get("Reel/Tape") or "").strip().upper()])


def cmd_material_append(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--day", "--out"}, {"--force"}, multi_opts={"--csv"})
    if pos:
        raise CliError("多余参数：%s（CSV 文件请跟在 --csv 后）" % " ".join(pos), 2)
    require_opts(opts, ["--day", "--csv"])
    day = opts["--day"]
    try:
        datetime.strptime(day, "%Y-%m-%d")
    except ValueError:
        raise CliError("--day 格式应为 YYYY-MM-DD：%s" % day, 2)
    csvs = [require_file(f, "Silverstack CSV") for f in opts["--csv"]]
    out = prepare_out(opts["--out"], "--force" in flags) if opts.get("--out") else None
    r = call_bridge("material-rows", {"csv": csvs})
    data, state_path = load_material_state()
    seen = {material_key(row) for row in data["rows"]}
    by_id = {row["jdId"]: row for row in data["rows"] if is_jd_asset_id(row.get("jdId"))}
    added, duplicates, updated = 0, 0, 0
    conflicts = []
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    ignore = {"_appended_at", "_updated_at", "_source", "id", "fileName"}
    for row in r["rows"]:
        row = dict(row)
        row["_day"] = day
        row["_source"] = row.get("fileName", "")
        row["_appended_at"] = now
        # --day 是累积的拍摄日口径：能算正式 ID 时以它为准（CSV 内日期应与之一致）
        # --day is the accumulation shooting-day basis: when a formal ID can be computed it wins
        # (CSV dates should agree).
        generated = jd_asset_id(day, material_row_reel(row), material_row_clip(row))
        if generated:
            row["jdId"] = generated
            row.pop("_idProvisional", None)
        else:
            ensure_material_asset_id(row, day)
        existing = by_id.get(row["jdId"]) if is_jd_asset_id(row.get("jdId")) else None
        if existing is not None:
            probe = asset_id_conflicts([existing, row])
            if probe:
                conflicts.extend(probe)
                continue
            comparable = [{k: v for k, v in x.items() if k not in ignore}
                          for x in (existing, row)]
            if comparable[0] == comparable[1]:
                duplicates += 1
                continue
            appended_at = existing.get("_appended_at", now)
            existing.clear()
            existing.update(row)
            existing["_appended_at"] = appended_at
            existing["_updated_at"] = now
            updated += 1
            continue
        k = material_key(row)
        if not is_jd_asset_id(row.get("jdId")) and k in seen:
            duplicates += 1
            continue
        seen.add(k)
        if is_jd_asset_id(row.get("jdId")):
            by_id[row["jdId"]] = row
        data["rows"].append(row)
        added += 1
    data["appends"].append({"day": day, "files": csvs, "added": added,
                            "duplicates": duplicates, "updated": updated,
                            "conflicts": len(conflicts), "at": now})
    save_material_state(data)
    export = None
    if out:
        er = call_bridge("material-export-rows", {"rows": data["rows"], "out": out})
        export = {"clips": er["clips"], "groups": er["groups"], "out": out}
    dropped = r.get("dropped") or []
    result = {"day": day, "added": added, "duplicates": duplicates, "updated": updated,
              "conflicts": conflicts, "dropped": dropped, "total": len(data["rows"]),
              "state": state_path, "export": export}
    human = "%s 累积完成：新增 %d 条，更新 %d 条，重复跳过 %d 条，状态库共 %d 条。\n状态库：%s" % (
        day, added, updated, duplicates, len(data["rows"]), state_path)
    if conflicts:
        human += "\nID冲突清单（同 ID 但 TC/场/镜/条不一致，未更新原行）：" + "".join(
            "\n  " + c["desc"] for c in conflicts)
    if export:
        human += "\n累积检索表已导出：%s（%d 条 / %d 组）" % (out, export["clips"], export["groups"])
    human += dropped_human(dropped)
    return emit("material append", 1 if (conflicts or dropped) else 0, json_mode, result=result,
                error=problems_error([], conflicts, dropped),
                human=human)


def material_item(row):
    return {"jd_id": row.get("jdId", ""), "day": row.get("_day", ""), "name": row.get("Name", ""), "scene": row.get("Scene", ""),
            "shot": row.get("Shot", ""), "take": row.get("Take", ""), "camera": row.get("Camera", ""),
            "reel": row.get("reelName") or row.get("Reel/Tape", ""), "folder": row.get("folder", ""),
            "label": row.get("Label", ""), "comment": row.get("Comment", ""),
            "gb": round(float(row.get("gb") or 0), 4)}


def cmd_material_search(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--scene", "--reel", "--camera", "--day"}, set())
    if len(pos) > 1:
        raise CliError("关键词最多一个（带空格请加引号）", 2)
    data, _ = load_material_state(required=True)
    keyword = pos[0].lower() if pos else ""
    hits = []
    for row in data["rows"]:
        if opts.get("--scene") and str(row.get("Scene", "")) != opts["--scene"]:
            continue
        if opts.get("--reel") and str(row.get("reelName") or row.get("Reel/Tape", "")).upper() != opts["--reel"].upper():
            continue
        if opts.get("--camera") and str(row.get("Camera", "")).upper() != opts["--camera"].upper():
            continue
        if opts.get("--day") and row.get("_day") != opts["--day"]:
            continue
        if keyword:
            hay = " ".join(str(row.get(k, "")) for k in
                           ("Name", "Scene", "Shot", "Take", "Camera", "reelName", "Reel/Tape",
                            "Comment", "Label", "Tags", "folder", "Bin Name", "jdId")).lower()
            if keyword not in hay:
                continue
        hits.append(material_item(row))
    result = {"hits": len(hits), "items": hits, "total": len(data["rows"])}
    human = "命中 %d 条（状态库共 %d 条）" % (len(hits), len(data["rows"]))
    for it in hits[:50]:
        human += "\n  %s %s 场%s 镜%s 条%s 机位%s 卷%s %s" % (
            it["day"], it["name"], it["scene"], it["shot"], it["take"], it["camera"], it["reel"],
            it.get("jd_id", ""))
    if len(hits) > 50:
        human += "\n  ……其余 %d 条见 --json 输出" % (len(hits) - 50)
    return emit("material search", 0, json_mode, result=result, human=human)


def cmd_material_stats(args, json_mode):
    opts, flags, pos = parse_opts(args, set(), set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    data, state_path = load_material_state(required=True)
    by_day, by_camera, by_reel = {}, {}, {}
    total_gb = 0.0
    for row in data["rows"]:
        by_day[row.get("_day", "?")] = by_day.get(row.get("_day", "?"), 0) + 1
        cam = str(row.get("Camera") or "?")
        by_camera[cam] = by_camera.get(cam, 0) + 1
        reel = str(row.get("reelName") or row.get("Reel/Tape") or "?")
        by_reel[reel] = by_reel.get(reel, 0) + 1
        total_gb += float(row.get("gb") or 0)
    result = {"total": len(data["rows"]), "total_gb": round(total_gb, 2),
              "by_day": dict(sorted(by_day.items())), "by_camera": dict(sorted(by_camera.items())),
              "by_reel": dict(sorted(by_reel.items())), "state": state_path}
    human = "状态库共 %d 条，%.2f GB。\n按日期：%s\n按机位：%s\n按卷：%s" % (
        result["total"], result["total_gb"],
        json.dumps(result["by_day"], ensure_ascii=False),
        json.dumps(result["by_camera"], ensure_ascii=False),
        json.dumps(result["by_reel"], ensure_ascii=False))
    return emit("material stats", 0, json_mode, result=result, human=human)


def cmd_material_export(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--out"}, {"--force"})
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    require_opts(opts, ["--out"])
    data, _ = load_material_state(required=True)
    if not data["rows"]:
        raise CliError("状态库里没有素材行，先 jdit material append", 3)
    out = prepare_out(opts["--out"], "--force" in flags)
    r = call_bridge("material-export-rows", {"rows": data["rows"], "out": out})
    return emit("material export", 0, json_mode,
                result={"clips": r["clips"], "groups": r["groups"], "out": out},
                human="累积检索表已导出：%d 条 / %d 组\n输出：%s" % (r["clips"], r["groups"], out))


# ---------------- verify scan/hash/mhl/report ----------------

def walk_files(root):
    items = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            if os.path.isfile(full) and not os.path.islink(full):
                items.append({"path": os.path.relpath(full, root), "full": full,
                              "size": os.path.getsize(full)})
    return items


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def cmd_verify_scan(args, json_mode):
    opts, flags, pos = parse_opts(args, set(), set())
    if len(pos) != 1:
        raise CliError("用法：jdit verify scan <目录>", 2)
    root = require_dir(pos[0], "目录")
    items = walk_files(root)
    total = sum(x["size"] for x in items)
    result = {"dir": root, "files": len(items), "total_bytes": total,
              "items": [{"path": x["path"], "size": x["size"]} for x in items]}
    human = "%s：%d 个文件，共 %d 字节。" % (root, len(items), total)
    for x in items[:50]:
        human += "\n  %s（%d）" % (x["path"], x["size"])
    if len(items) > 50:
        human += "\n  ……其余 %d 个见 --json 输出" % (len(items) - 50)
    return emit("verify scan", 0, json_mode, result=result, human=human)


def cmd_verify_hash(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--out"}, {"--force"})
    if len(pos) != 1:
        raise CliError("用法：jdit verify hash <目录> [--out <清单.json>]", 2)
    root = require_dir(pos[0], "目录")
    out = prepare_out(opts["--out"], "--force" in flags) if opts.get("--out") else None
    items = [{"path": x["path"], "size": x["size"], "sha256": sha256_of(x["full"])}
             for x in walk_files(root)]
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump({"dir": root, "algorithm": "sha256", "items": items}, f,
                      ensure_ascii=False, indent=2)
    result = {"dir": root, "files": len(items), "items": items, "out": out}
    human = "%s：%d 个文件 SHA-256 已计算。" % (root, len(items))
    if out:
        human += "\n清单：%s" % out
    return emit("verify hash", 0, json_mode, result=result, human=human)



# ---------------- ASC MHL v2.0 ----------------
# 规范：ASC MHL Specification v1.0（2022-03-15），XML version="2.0"、
# 命名空间 urn:ASC:MHL:v2.0。支持算法 c4/md5/sha1/xxh128/xxh3/xxh64；
# 目录哈希/roothash 为可选元素，本实现不生成（避免写错值误导互通工具）。
# Spec: ASC MHL Specification v1.0 (2022-03-15), XML version="2.0", namespace urn:ASC:MHL:v2.0.
# Algorithms c4/md5/sha1/xxh128/xxh3/xxh64; directory hash / roothash are optional and not
# generated here (avoid wrong values misleading interop tools).
MHL_NS = "urn:ASC:MHL:v2.0"
MHL_CHAIN_NS = "urn:ASC:MHL:DIRECTORY:v2.0"
MHL_ALGOS = ("c4", "md5", "sha1", "xxh128", "xxh3", "xxh64")
MHL_IGNORE_PATTERNS = [".DS_Store", "._*", ".Spotlight-V100", ".fseventsd",
                       ".Trashes", "ascmhl/"]
# 收集时整目录跳过的系统目录（与 tuu 等工具的 ignore 口径一致）
# System directories skipped whole during collection (same ignore basis as tuu etc.)
MHL_IGNORE_DIRS = {"ascmhl", ".Spotlight-V100", ".fseventsd", ".Trashes"}
_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _c4_of_digest(digest):
    n = int.from_bytes(digest, "big")
    chars = []
    while n:
        n, r = divmod(n, 58)
        chars.append(_B58[r])
    return "c4" + "".join(reversed(chars)).rjust(88, "1")


def _xxhash_module():
    try:
        import xxhash
        return xxhash
    except ImportError:
        return None

# 纯 Python xxHash 兜底（XXH64 / XXH3-64 / XXH3-128，seed 0、默认 secret）：本机没装
# xxhash 库时也能验别人（tuu/Silverstack 等）默认写的 xxh3 清单，不再降级 md5；
# 有库时仍走原生库（快得多，纯 Python 约 4MB/s 只作兜底）。按 xxHash 规格
# doc/xxhash_spec.md v0.2.0 实现，已用 tuu 官方示例三文件哈希核对一致。
# Pure-Python xxHash fallback (XXH64 / XXH3-64 / XXH3-128, seed 0, default secret): without
# the xxhash library, xxh3 manifests written by other tools (tuu/Silverstack etc.) still
# verify instead of downgrading to md5; the native library stays preferred when present
# (far faster; pure Python runs ~4MB/s and is only a fallback). Implemented from the
# xxHash specification doc/xxhash_spec.md v0.2.0, checked against tuu's example hashes.
# Implemented from the xxHash specification (doc/xxhash_spec.md v0.2.0).
_MASK = (1 << 64) - 1
_P32_1, _P32_2, _P32_3 = 0x9E3779B1, 0x85EBCA77, 0xC2B2AE3D
_P64_1 = 0x9E3779B185EBCA87
_P64_2 = 0xC2B2AE3D27D4EB4F
_P64_3 = 0x165667B19E3779F9
_P64_4 = 0x85EBCA77C2B2AE63
_P64_5 = 0x27D4EB2F165667C5
_PMX1 = 0x165667919E3779F9
_PMX2 = 0x9FB21C651E98DF25
_SECRET = bytes([
    0xb8,0xfe,0x6c,0x39,0x23,0xa4,0x4b,0xbe,0x7c,0x01,0x81,0x2c,0xf7,0x21,0xad,0x1c,
    0xde,0xd4,0x6d,0xe9,0x83,0x90,0x97,0xdb,0x72,0x40,0xa4,0xa4,0xb7,0xb3,0x67,0x1f,
    0xcb,0x79,0xe6,0x4e,0xcc,0xc0,0xe5,0x78,0x82,0x5a,0xd0,0x7d,0xcc,0xff,0x72,0x21,
    0xb8,0x08,0x46,0x74,0xf7,0x43,0x24,0x8e,0xe0,0x35,0x90,0xe6,0x81,0x3a,0x26,0x4c,
    0x3c,0x28,0x52,0xbb,0x91,0xc3,0x00,0xcb,0x88,0xd0,0x65,0x8b,0x1b,0x53,0x2e,0xa3,
    0x71,0x64,0x48,0x97,0xa2,0x0d,0xf9,0x4e,0x38,0x19,0xef,0x46,0xa9,0xde,0xac,0xd8,
    0xa8,0xfa,0x76,0x3f,0xe3,0x9c,0x34,0x3f,0xf9,0xdc,0xbb,0xc7,0xc7,0x0b,0x4f,0x1d,
    0x8a,0x51,0xe0,0x4b,0xcd,0xb4,0x59,0x31,0xc8,0x9f,0x7e,0xc9,0xd9,0x78,0x73,0x64,
    0xea,0xc5,0xac,0x83,0x34,0xd3,0xeb,0xc3,0xc5,0x81,0xa0,0xff,0xfa,0x13,0x63,0xeb,
    0x17,0x0d,0xdd,0x51,0xb7,0xf0,0xda,0x49,0xd3,0x16,0x55,0x26,0x29,0xd4,0x68,0x9e,
    0x2b,0x16,0xbe,0x58,0x7d,0x47,0xa1,0xfc,0x8f,0xf8,0xb8,0xd1,0x7a,0xd0,0x31,0xce,
    0x45,0xcb,0x3a,0x8f,0x95,0x16,0x04,0x28,0xaf,0xd7,0xfb,0xca,0xbb,0x4b,0x40,0x7e,
])

def _u64(b, o=0):
    return int.from_bytes(b[o:o+8], "little")
def _u32(b, o=0):
    return int.from_bytes(b[o:o+4], "little")
def _rot(x, r):
    return ((x << r) | (x >> (64 - r))) & _MASK
def _avalanche(x):
    x ^= x >> 37; x = x * _PMX1 & _MASK; x ^= x >> 32
    return x
def _avalanche64(x):
    x ^= x >> 33; x = x * _P64_2 & _MASK
    x ^= x >> 29; x = x * _P64_3 & _MASK
    x ^= x >> 32
    return x
def _bswap32(x):
    return int.from_bytes(x.to_bytes(4, "little"), "big")
def _bswap64(x):
    return int.from_bytes(x.to_bytes(8, "little"), "big")

class _Xxh64:
    def __init__(self):
        self.acc = [(_P64_1 + _P64_2) & _MASK, _P64_2, 0, (-_P64_1) & _MASK]
        self.buf = b""; self.total = 0
    def update(self, data):
        self.total += len(data)
        data = self.buf + data
        n = len(data) // 32 * 32
        for o in range(0, n, 32):
            for i in range(4):
                a = (self.acc[i] + _u64(data, o + i * 8) * _P64_2) & _MASK
                self.acc[i] = _rot(a, 31) * _P64_1 & _MASK
        self.buf = data[n:]
    def _merge(self, acc, val):
        val = _rot(val * _P64_2 & _MASK, 31) * _P64_1 & _MASK
        acc ^= val
        return (acc * _P64_1 + _P64_4) & _MASK
    def hexdigest(self):
        if self.total >= 32:
            acc = (_rot(self.acc[0], 1) + _rot(self.acc[1], 7) +
                   _rot(self.acc[2], 12) + _rot(self.acc[3], 18)) & _MASK
            for a in self.acc:
                acc = self._merge(acc, a)
        else:
            acc = _P64_5
        acc = (acc + self.total) & _MASK
        rest = self.buf; o = 0
        while len(rest) - o >= 8:
            k = _rot(_u64(rest, o) * _P64_2 & _MASK, 31) * _P64_1 & _MASK
            acc ^= k
            acc = (_rot(acc, 27) * _P64_1 + _P64_4) & _MASK
            o += 8
        if len(rest) - o >= 4:
            acc ^= _u32(rest, o) * _P64_1 & _MASK
            acc = (_rot(acc, 23) * _P64_2 + _P64_3) & _MASK
            o += 4
        while o < len(rest):
            acc ^= rest[o] * _P64_5 & _MASK
            acc = _rot(acc, 11) * _P64_1 & _MASK
            o += 1
        return "%016x" % _avalanche64(acc)

def _mix16(data, off, secret_off):
    m = (_u64(data, off) ^ _u64(_SECRET, secret_off)) * \
        (_u64(data, off + 8) ^ _u64(_SECRET, secret_off + 8))
    return (m & _MASK) ^ (m >> 64)

def _xxh3_small_medium(data, bits):
    n = len(data); s = _SECRET
    if n == 0:
        if bits == 64:
            return _avalanche64(_u64(s, 56) ^ _u64(s, 64))
        return (_avalanche64(_u64(s, 64) ^ _u64(s, 72)),
                _avalanche64(_u64(s, 80) ^ _u64(s, 88)))
    if n <= 3:
        combined = data[-1] | (n << 8) | (data[0] << 16) | (data[n >> 1] << 24)
        low = ((_u32(s, 0) ^ _u32(s, 4)) & _MASK) ^ combined
        if bits == 64:
            return _avalanche64(low)
        c = _bswap32(combined)
        high = ((_u32(s, 8) ^ _u32(s, 12)) & _MASK) ^ (((c << 13) | (c >> 19)) & 0xFFFFFFFF)
        return (_avalanche64(low), _avalanche64(high & _MASK))
    if n <= 8:
        first, last = _u32(data, 0), _u32(data, n - 4)
        if bits == 64:
            combined = last | (first << 32)
            v = ((_u64(s, 8) ^ _u64(s, 16)) & _MASK) ^ combined
            v ^= _rot(v, 49) ^ _rot(v, 24)
            v = v * _PMX2 & _MASK
            v ^= (v >> 35) + n
            v = v * _PMX2 & _MASK
            v ^= v >> 28
            return v & _MASK
        combined = first | (last << 32)
        v = ((_u64(s, 16) ^ _u64(s, 24)) & _MASK) ^ combined
        m = v * ((_P64_1 + (n << 2)) & _MASK)
        low, high = m & _MASK, m >> 64
        high = (high + ((low << 1) & _MASK)) & _MASK
        low ^= high >> 3
        low ^= low >> 35
        low = low * _PMX2 & _MASK
        low ^= low >> 28
        return (low & _MASK, _avalanche(high))
    if n <= 16:
        first, last = _u64(data, 0), _u64(data, n - 8)
        if bits == 64:
            low = ((_u64(s, 24) ^ _u64(s, 32)) & _MASK) ^ first
            high = ((_u64(s, 40) ^ _u64(s, 48)) & _MASK) ^ last
            m = low * high
            v = (n + _bswap64(low) + high + ((m & _MASK) ^ (m >> 64))) & _MASK
            return _avalanche(v)
        val1 = ((_u64(s, 32) ^ _u64(s, 40)) & _MASK) ^ first ^ last
        val2 = ((_u64(s, 48) ^ _u64(s, 56)) & _MASK) ^ last
        m = val1 * _P64_1
        low = (m & _MASK) + ((n - 1) << 54)
        high = (m >> 64) + ((val2 >> 32) << 32) + (val2 & 0xFFFFFFFF) * _P32_2
        low &= _MASK; high &= _MASK
        low ^= _bswap64(high)
        m2 = low * _P64_2
        low = m2 & _MASK
        high = ((m2 >> 64) + high * _P64_2) & _MASK
        return (_avalanche(low), _avalanche(high))
    # 17..240
    if bits == 64:
        acc = n * _P64_1 & _MASK
        if n <= 128:
            rounds = ((n - 1) >> 5) + 1
            for i in range(rounds - 1, -1, -1):
                acc = (acc + _mix16(data, i * 16, i * 32)) & _MASK
                acc = (acc + _mix16(data, n - i * 16 - 16, i * 32 + 16)) & _MASK
        else:
            chunks = n >> 4
            for i in range(8):
                acc = (acc + _mix16(data, i * 16, i * 16)) & _MASK
            acc = _avalanche(acc)
            for i in range(8, chunks):
                acc = (acc + _mix16(data, i * 16, (i - 8) * 16 + 3)) & _MASK
            acc = (acc + _mix16(data, n - 16, 119)) & _MASK
        return _avalanche(acc)
    acc = [n * _P64_1 & _MASK, 0]
    def mix_two(o1, o2, soff):
        acc[0] = (acc[0] + _mix16(data, o1, soff)) & _MASK
        acc[1] = (acc[1] + _mix16(data, o2, soff + 16)) & _MASK
        acc[0] ^= (_u64(data, o2) + _u64(data, o2 + 8)) & _MASK
        acc[1] ^= (_u64(data, o1) + _u64(data, o1 + 8)) & _MASK
    if n <= 128:
        rounds = ((n - 1) >> 5) + 1
        for i in range(rounds - 1, -1, -1):
            mix_two(i * 16, n - i * 16 - 16, i * 32)
    else:
        chunks = n >> 5
        for i in range(4):
            mix_two(i * 32, i * 32 + 16, i * 32)
        acc[0] = _avalanche(acc[0]); acc[1] = _avalanche(acc[1])
        for i in range(4, chunks):
            mix_two(i * 32, i * 32 + 16, (i - 4) * 32 + 3)
        mix_two(n - 16, n - 32, 103)
    low = (acc[0] + acc[1]) & _MASK
    high = (acc[0] * _P64_1 + acc[1] * _P64_4 + n * _P64_2) & _MASK
    return (_avalanche(low), (-_avalanche(high)) & _MASK)

class _Xxh3:
    def __init__(self, bits):
        self.bits = bits
        self.buf = b""; self.total = 0; self.tail = b""
        self.acc = None
    def _accumulate(self, stripe, secret_off):
        for i in range(8):
            lane = _u64(stripe, i * 8)
            v = lane ^ _u64(_SECRET, secret_off + i * 8)
            self.acc[i ^ 1] = (self.acc[i ^ 1] + lane) & _MASK
            self.acc[i] = (self.acc[i] + (v & 0xFFFFFFFF) * (v >> 32)) & _MASK
    def _scramble(self):
        for i in range(8):
            a = self.acc[i]
            a ^= a >> 47
            a ^= _u64(_SECRET, 128 + i * 8)
            self.acc[i] = a * _P32_1 & _MASK
    def update(self, data):
        self.total += len(data)
        self.tail = (self.tail + data)[-64:]
        data = self.buf + data
        if self.acc is None:
            if len(data) <= 240:
                self.buf = data; return
            self.acc = [_P32_3, _P64_1, _P64_2, _P64_3,
                        _P64_4, _P32_2, _P64_5, _P32_1]
        while len(data) > 1024:
            for n in range(16):
                self._accumulate(data[n*64:(n+1)*64], n * 8)
            self._scramble()
            data = data[1024:]
        self.buf = data
    def _merge(self, init, secret_off):
        result = init
        for i in range(4):
            m = (self.acc[i*2] ^ _u64(_SECRET, secret_off + i * 16)) * \
                (self.acc[i*2+1] ^ _u64(_SECRET, secret_off + i * 16 + 8))
            result = (result + ((m & _MASK) ^ (m >> 64))) & _MASK
        return _avalanche(result)
    def hexdigest(self):
        if self.acc is None:
            r = _xxh3_small_medium(self.buf, self.bits)
            if self.bits == 64:
                return "%016x" % r
            return "%016x%016x" % (r[1], r[0])
        # last block (1..1024 bytes in buf) + last 64 bytes of whole input
        saved = list(self.acc)
        block = self.buf
        for n in range((len(block) - 1) // 64):
            self._accumulate(block[n*64:(n+1)*64], n * 8)
        self._accumulate(self.tail, 192 - 71)
        low = self._merge(self.total * _P64_1 & _MASK, 11)
        if self.bits == 64:
            self.acc = saved
            return "%016x" % low
        high = self._merge((~(self.total * _P64_2 & _MASK)) & _MASK, 192 - 75)
        self.acc = saved
        return "%016x%016x" % (high, low)

def pure_xxhash(algo):
    if algo == "xxh64":
        return _Xxh64()
    if algo == "xxh3":
        return _Xxh3(64)
    if algo == "xxh128":
        return _Xxh3(128)
    raise ValueError(algo)


def mhl_hash_file(path, algo):
    """分块计算 ASC MHL 规范算法哈希；xxhash 缺库时纯 Python 兜底。
    Chunked hash with an ASC MHL algorithm; pure-Python fallback without xxhash.
    """
    if algo in ("md5", "sha1"):
        h = hashlib.new(algo)
    elif algo == "c4":
        h = hashlib.sha512()
    elif algo in ("xxh64", "xxh3", "xxh128"):
        xx = _xxhash_module()
        if xx is None:
            h = pure_xxhash(algo)
        else:
            h = {"xxh64": xx.xxh64, "xxh3": xx.xxh3_64, "xxh128": xx.xxh3_128}[algo]()
    else:
        raise CliError("不支持的 MHL 算法：%s（可选 %s）" % (algo, "/".join(MHL_ALGOS)), 2)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    if algo == "c4":
        return _c4_of_digest(h.digest())
    return h.hexdigest().lower()


def _mhl_collect(root, exclude_abs=None):
    """收集清单范围文件：忽略 .DS_Store、._* 与任意层 ascmhl/.Spotlight-V100/
    .fseventsd/.Trashes 目录；其余隐藏文件照常收录；符号链接跳过并计数，不跟随。
    Collect files in manifest scope: ignore .DS_Store, ._* and ascmhl/.Spotlight-V100/
    .fseventsd/.Trashes dirs at any depth; other hidden files included; symlinks skipped
    and counted, never followed.
    """
    items, skipped = [], []
    for dirpath, dirnames, filenames in os.walk(root):
        keep = []
        for d in sorted(dirnames):
            full = os.path.join(dirpath, d)
            if d in MHL_IGNORE_DIRS:
                continue
            if os.path.islink(full):
                skipped.append(os.path.relpath(full, root).replace(os.sep, "/"))
                continue
            keep.append(d)
        dirnames[:] = keep
        for name in sorted(filenames):
            if name == ".DS_Store" or name.startswith("._"):
                continue
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if os.path.islink(full):
                skipped.append(rel)
                continue
            if exclude_abs and os.path.abspath(full) == exclude_abs:
                continue
            if os.path.isfile(full):
                st = os.stat(full)
                items.append({"path": rel, "full": full, "size": st.st_size,
                              "mtime": st.st_mtime})
    items.sort(key=lambda x: x["path"])
    return items, skipped


def _iso_local(ts=None):
    dt = datetime.fromtimestamp(ts).astimezone() if ts else datetime.now().astimezone()
    return dt.isoformat(timespec="seconds")


def _mhl_manifest_xml(root, items, algo, process, actions):
    ET.register_namespace("", MHL_NS)
    ns = "{%s}" % MHL_NS
    root_el = ET.Element(ns + "hashlist", {"version": "2.0"})
    creator = ET.SubElement(root_el, ns + "creatorinfo")
    ET.SubElement(creator, ns + "creationdate").text = _iso_local()
    ET.SubElement(creator, ns + "hostname").text = socket.gethostname() or "unknown"
    tool = ET.SubElement(creator, ns + "tool", {"version": VERSION})
    tool.text = "J-DIT"
    proc = ET.SubElement(root_el, ns + "processinfo")
    ET.SubElement(proc, ns + "process").text = process
    ignore = ET.SubElement(proc, ns + "ignore")
    for pat in MHL_IGNORE_PATTERNS:
        ET.SubElement(ignore, ns + "pattern").text = pat
    hashes = ET.SubElement(root_el, ns + "hashes")
    for it in items:
        h_el = ET.SubElement(hashes, ns + "hash")
        p_el = ET.SubElement(h_el, ns + "path",
                             {"size": str(it["size"]),
                              "lastmodificationdate": _iso_local(it["mtime"])})
        p_el.text = it["path"]
        v_el = ET.SubElement(h_el, ns + algo,
                             {"action": actions.get(it["path"], "original"),
                              "hashdate": _iso_local()})
        v_el.text = it["hash"]
    ET.indent(root_el, space="  ")
    return ET.tostring(root_el, encoding="utf-8", xml_declaration=True) + b"\n"


def _mhl_chain_entries(chain_path):
    entries = []
    if os.path.isfile(chain_path):
        try:
            root_el = ET.parse(chain_path).getroot()
        except ET.ParseError as e:
            raise CliError("ascmhl_chain.xml 不是合法 XML：%s" % e, 3)
        for el in root_el.iter():
            if el.tag.rsplit("}", 1)[-1] != "hashlist":
                continue
            path = c4 = None
            for child in el:
                tag = child.tag.rsplit("}", 1)[-1].lower()
                if tag == "path":
                    path = (child.text or "").strip()
                elif tag == "c4":
                    c4 = (child.text or "").strip()
            if path and c4:
                try:
                    seq = int(el.get("sequencenr") or len(entries) + 1)
                except ValueError:
                    seq = len(entries) + 1
                entries.append({"sequencenr": seq, "path": path, "c4": c4})
    entries.sort(key=lambda x: x["sequencenr"])
    return entries


def _mhl_write_chain(chain_path, entries):
    ET.register_namespace("", MHL_CHAIN_NS)
    ns = "{%s}" % MHL_CHAIN_NS
    root_el = ET.Element(ns + "ascmhldirectory")
    for e in entries:
        h_el = ET.SubElement(root_el, ns + "hashlist",
                             {"sequencenr": str(e["sequencenr"])})
        ET.SubElement(h_el, ns + "path").text = e["path"]
        ET.SubElement(h_el, ns + "c4").text = e["c4"]
    ET.indent(root_el, space="  ")
    data = ET.tostring(root_el, encoding="utf-8", xml_declaration=True) + b"\n"
    tmp = chain_path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, chain_path)


def create_mhl(root, algo=None, process="in-place", out=None, force=False):
    """生成 ASC MHL v2.0 清单。out=None 时建/追加 ascmhl 历史并维护 chain；
    已有历史时新一代按上一代记录标 verified/failed，新文件标 original。
    Generate an ASC MHL v2.0 manifest. With out=None, create/append ascmhl history and maintain
    the chain; with existing history, the new generation marks verified/failed against the
    previous one and new files as original.
    """
    if process not in ("in-place", "transfer"):
        raise CliError("--process 只支持 in-place 或 transfer", 2)
    algo = algo.lower() if algo else None
    if algo and algo not in MHL_ALGOS:
        raise CliError("不支持的 MHL 算法：%s（可选 %s）" % (algo, "/".join(MHL_ALGOS)), 2)
    out_abs = prepare_out(out, force) if out else None
    items, skipped = _mhl_collect(root, exclude_abs=out_abs)
    if not items:
        raise CliError("目录里没有可收录文件（空目录或全被忽略），不生成空清单：%s" % root, 3)

    generation, chain_path, actions = None, None, {}
    if out_abs:
        manifest = out_abs
        algo = algo or "xxh64"
        for it in items:
            it["hash"] = mhl_hash_file(it["full"], algo)
        actions = {it["path"]: "original" for it in items}
    else:
        hist_dir = os.path.join(root, "ascmhl")
        os.makedirs(hist_dir, exist_ok=True)
        chain_path = os.path.join(hist_dir, "ascmhl_chain.xml")
        entries = _mhl_chain_entries(chain_path)
        if not entries:
            for name in sorted(os.listdir(hist_dir)):
                if name.lower().endswith(".mhl"):
                    entries.append({"sequencenr": len(entries) + 1, "path": name,
                                    "c4": mhl_hash_file(os.path.join(hist_dir, name), "c4")})
        prev = {}
        prev_algo = None
        for e in entries:
            prev_path = os.path.join(hist_dir, os.path.basename(e["path"]))
            if os.path.isfile(prev_path):
                for rec in parse_mhl(prev_path, allow_empty=True):
                    prev[rec["file"]] = rec["hashes"]
                    if rec["hashes"]:
                        prev_algo = next(iter(rec["hashes"]))
        # 续写沿用上一代算法（没指定 --algo 时）：不换算法、全标 original 断链义
        # Continuation inherits the previous generation's algorithm (when --algo is not
        # given): no algorithm switch, no all-original chain break.
        algo = algo or prev_algo or "xxh64"
        for it in items:
            it["hash"] = mhl_hash_file(it["full"], algo)
        for it in items:
            old = prev.get(it["path"]) or {}
            if not old:
                actions[it["path"]] = "original"
            elif algo in old:
                actions[it["path"]] = "verified" if old[algo] == it["hash"] else "failed"
            else:
                # 算法换了：用上一代可算的算法复算比对，定 verified/failed
                # Algorithm changed: recompute with a previous-generation algorithm to decide
                # verified/failed.
                check_algo = next((a for a in ("md5", "sha1", "c4", "xxh64", "xxh3", "xxh128")
                                   if a in old), None)
                if check_algo:
                    actions[it["path"]] = ("verified" if mhl_hash_file(it["full"], check_algo) == old[check_algo]
                                           else "failed")
                else:
                    actions[it["path"]] = "original"
        generation = (max([e["sequencenr"] for e in entries]) + 1) if entries else 1
        now_utc = datetime.now(timezone.utc)
        folder = os.path.basename(os.path.abspath(root)) or "root"
        name = "%04d_%s_%s_%sZ.mhl" % (generation, folder,
                                       now_utc.strftime("%Y-%m-%d"),
                                       now_utc.strftime("%H%M%S"))
        manifest = os.path.join(hist_dir, name)
        if os.path.exists(manifest):
            raise CliError("清单文件已存在（同秒重复生成？）：%s" % manifest, 4)

    data = _mhl_manifest_xml(root, items, algo, process, actions)
    tmp = manifest + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, manifest)
    if chain_path:
        entries.append({"sequencenr": generation,
                        "path": os.path.basename(manifest),
                        "c4": _c4_of_digest(hashlib.sha512(data).digest())})
        _mhl_write_chain(chain_path, entries)
    counts = {}
    for a in actions.values():
        counts[a] = counts.get(a, 0) + 1
    return {"dir": root, "manifest": manifest, "chain": chain_path,
            "generation": generation, "algorithm": algo, "process": process,
            "files": len(items), "actions": counts, "skipped_symlinks": skipped}


def cmd_verify_mhl_create(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--algo", "--process", "--out"}, {"--force"})
    if len(pos) != 1:
        raise CliError("用法：jdit verify mhl create <目录> [--algo xxh64|md5|sha1|c4] [--out <文件.mhl>]", 2)
    root = require_dir(pos[0], "目录")
    result = create_mhl(root, algo=opts.get("--algo"),
                        process=opts.get("--process") or "in-place",
                        out=opts.get("--out"), force="--force" in flags)
    human = ("ASC MHL v2.0 清单已生成：%s\n%d 个文件，算法 %s，动作 %s。"
             % (result["manifest"], result["files"], result["algorithm"],
                result["actions"]))
    if result["chain"]:
        human += "\n历史链：%s（第 %d 代）" % (result["chain"], result["generation"])
    if result["skipped_symlinks"]:
        human += "\n跳过符号链接 %d 个：%s" % (len(result["skipped_symlinks"]),
                                            ", ".join(result["skipped_symlinks"]))
    failed = result["actions"].get("failed", 0)
    return emit("verify mhl create", 1 if failed else 0, json_mode, result=result,
                error="有 %d 个文件与上一代哈希不符（failed），清单弹给人工" % failed if failed else None,
                human=human)


def parse_mhl(path, allow_empty=False):
    """解析 ASC MHL v2.0（path+size 属性）与旧版 MHL（file/size 子元素）。
    Parse ASC MHL v2.0 (path+size attributes) and legacy MHL (file/size child elements).
    """
    try:
        tree = ET.parse(path)
    except ET.ParseError as e:
        raise CliError("MHL 不是合法 XML：%s" % e, 3)
    entries = []
    for hash_el in tree.getroot().iter():
        if hash_el.tag.rsplit("}", 1)[-1] != "hash":
            continue
        entry = {"file": "", "size": None, "hashes": {}, "actions": {}}
        for child in hash_el:
            tag = child.tag.rsplit("}", 1)[-1].lower()
            text = (child.text or "").strip()
            if tag in ("path", "file"):
                entry["file"] = text.replace("\\", "/")
                if child.get("size"):
                    try:
                        entry["size"] = int(child.get("size"))
                    except ValueError:
                        entry["size"] = None
            elif tag == "size":
                try:
                    entry["size"] = int(text)
                except ValueError:
                    entry["size"] = None
            elif tag in MHL_ALGOS + ("sha256", "sha512", "xxhash64", "xxhash64be"):
                algo = {"xxhash64": "xxh64", "xxhash64be": "xxh64"}.get(tag, tag)
                entry["hashes"][algo] = text.lower() if algo != "c4" else text
                if child.get("action"):
                    entry["actions"][algo] = child.get("action")
        if entry["file"] and entry["hashes"]:
            entries.append(entry)
    if not entries and not allow_empty:
        raise CliError("MHL 里没有解析出任何 hash 条目：%s" % path, 3)
    return entries


def cmd_verify_mhl_parse(args, json_mode):
    opts, flags, pos = parse_opts(args, set(), set())
    if len(pos) != 1:
        raise CliError("用法：jdit verify mhl parse <文件.mhl>", 2)
    f = require_file(pos[0], "MHL 文件")
    entries = parse_mhl(f)
    result = {"file": f, "entries": len(entries), "items": entries}
    human = "%s：%d 个条目。" % (f, len(entries))
    for e in entries[:50]:
        human += "\n  %s（%s，%s）" % (e["file"], e["size"], ", ".join(sorted(e["hashes"])))
    return emit("verify mhl parse", 0, json_mode, result=result, human=human)


def cmd_verify_mhl_check(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--mhl", "--dir"}, set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    require_opts(opts, ["--mhl", "--dir"])
    mhl = require_file(opts["--mhl"], "MHL 文件")
    root = require_dir(opts["--dir"], "素材目录")
    entries = parse_mhl(mhl)
    ok, missing, size_diff, hash_diff, unsupported, invalid = 0, [], [], [], [], []
    recorded = set()
    for e in entries:
        rel = e["file"]
        # 路径穿越防护：清单里的路径必须留在素材目录内
        # Path-traversal guard: manifest paths must stay inside the material directory.
        norm = os.path.normpath(rel).replace(os.sep, "/")
        if os.path.isabs(rel) or norm == ".." or norm.startswith("../"):
            invalid.append(rel)
            continue
        recorded.add(norm)
        full = os.path.join(root, norm)
        if not os.path.isfile(full) or os.path.islink(full):
            missing.append(rel)
            continue
        if e["size"] is not None and os.path.getsize(full) != e["size"]:
            size_diff.append(rel)
            continue
        computable = [a for a in e["hashes"]
                      if a in ("md5", "sha1", "c4", "sha256", "sha512",
                               "xxh64", "xxh3", "xxh128")]
        if not computable:
            unsupported.append({"file": rel, "algorithms": sorted(e["hashes"])})
            continue
        bad = False
        for algo in computable:
            if algo in ("sha256", "sha512"):
                h = hashlib.new(algo)
                with open(full, "rb") as fh:
                    for chunk in iter(lambda: fh.read(8 * 1024 * 1024), b""):
                        h.update(chunk)
                value = h.hexdigest().lower()
            else:
                value = mhl_hash_file(full, algo)
            if value != e["hashes"][algo]:
                bad = True
                break
        if bad:
            hash_diff.append(rel)
        else:
            ok += 1
    on_disk, _skipped = _mhl_collect(root, exclude_abs=os.path.abspath(mhl))
    extra = sorted(x["path"] for x in on_disk if x["path"] not in recorded)
    passed = not (missing or extra or size_diff or hash_diff or unsupported or invalid)
    result = {"pass": passed, "ok": ok, "entries": len(entries), "missing": missing,
              "extra": extra, "sizeDiff": size_diff, "hashDiff": hash_diff,
              "unsupported": unsupported, "invalid": invalid,
              "mhl": mhl, "dir": root}
    if passed:
        human = "MHL 核对通过：%d 个文件一致。" % ok
    else:
        human = ("MHL 核对不通过：一致 %d，缺失 %d，多出 %d，大小不符 %d，"
                 "哈希不符 %d，不支持算法 %d，非法路径 %d。清单弹给人工。"
                 % (ok, len(missing), len(extra), len(size_diff),
                    len(hash_diff), len(unsupported), len(invalid)))
        for label, items in (("缺失", missing), ("多出", extra),
                             ("大小不符", size_diff), ("哈希不符", hash_diff),
                             ("非法路径", invalid)):
            if items:
                human += "\n%s：%s" % (label, ", ".join(items))
        for u in unsupported:
            human += "\n不支持算法 %s：%s" % (u["file"], ", ".join(u["algorithms"]))
    return emit("verify mhl check", 0 if passed else 1, json_mode, result=result,
                error=None if passed else "MHL 核对不通过，清单见 result", human=human)


def cmd_verify_report(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--result", "--out"}, {"--force"})
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    require_opts(opts, ["--result", "--out"])
    result_file = require_file(opts["--result"], "结果 JSON")
    try:
        with open(result_file, encoding="utf-8") as f:
            doc = json.load(f)
    except ValueError as e:
        raise CliError("结果文件不是合法 JSON：%s" % e, 3)
    r = doc.get("result", doc) if isinstance(doc, dict) else None
    if not isinstance(r, dict) or "pass" not in r:
        raise CliError("结果 JSON 里没有 verify compare 的 result（缺 pass 字段）", 3)
    out = prepare_out(opts["--out"], "--force" in flags)
    ext = os.path.splitext(out)[1].lower()
    if ext not in (".csv", ".xlsx"):
        raise CliError("报告输出只支持 .csv 或 .xlsx：%s" % out, 2)
    rows = [["类别", "文件"]]
    rows.append(["结论", "通过" if r.get("pass") else "不通过"])
    rows.append(["模式", str(r.get("mode", ""))])
    rows.append(["一致文件数", str(r.get("ok", ""))])
    for label, key in (("缺失", "missing"), ("目标多出", "extra"),
                       ("大小不符", "sizeDiff"), ("哈希不符", "hashDiff")):
        for name in r.get(key) or []:
            rows.append([label, str(name)])
    if ext == ".csv":
        with open(out, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows(rows)
    else:
        call_bridge("report-xlsx", {"rows": rows, "out": out, "sheet": "校验报告"})
    return emit("verify report", 0, json_mode,
                result={"rows": len(rows) - 1, "out": out, "pass": bool(r.get("pass"))},
                human="校验报告已导出（%s）：%s" % ("通过" if r.get("pass") else "不通过", out))


# ---------------- analyze ----------------

_analyzer_mod = None


def analyzer_py_path():
    env = os.environ.get("JDIT_ANALYZER_PY")
    candidates = [env] if env else []
    candidates += [os.path.join(ROOT, "analyzer", "jdit_analyzer_gui.py"),
                   os.path.join(os.path.dirname(ROOT), "analyzer", "jdit_analyzer_gui.py")]
    for p in candidates:
        if p and os.path.isfile(p):
            return p
    return candidates[-1]


# 达芬奇脚本接口路径：与 Analyzer 顶部同口径。Studio 版 fusionscript.so 在
# "DaVinci Resolve Studio.app" 下，不设 RESOLVE_SCRIPT_LIB 时 DaVinciResolveScript
# 默认去普通版路径找，Studio 机器上 dlopen 直接失败（2026-12-18 Jamie 的 Mac 实测）。
# DaVinci scripting path: same basis as the Analyzer header. Studio's fusionscript.so lives under
# "DaVinci Resolve Studio.app"; without RESOLVE_SCRIPT_LIB, DaVinciResolveScript looks in the
# free-edition path and dlopen fails outright on Studio machines (verified on Jamie's Mac,
# 2026-12-18).
RESOLVE_SCRIPT_API_DEFAULT = ("/Library/Application Support/Blackmagic Design/"
                              "DaVinci Resolve/Developer/Scripting")
RESOLVE_LIB_CANDIDATES = [
    "/Applications/DaVinci Resolve Studio.app/Contents/Libraries/Fusion/fusionscript.so",
    "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so",
    "/opt/resolve/libs/Fusion/fusionscript.so",
]
RESOLVE_MODULES_CANDIDATES = [
    os.path.join(RESOLVE_SCRIPT_API_DEFAULT, "Modules"),
    "/opt/resolve/Developer/Scripting/Modules",
]


def pick_resolve_lib(environ=None, exists=os.path.exists):
    """选 fusionscript.so：已有环境变量且指向存在路径时尊重它，否则候选 Studio 优先取存在的。
    返回 (路径或 None, 来源说明或 None)。纯函数，不改环境。
    Pick fusionscript.so: respect an existing env var pointing at a real path, else prefer an
    existing Studio candidate. Returns (path or None, source note or None). Pure function, no
    env changes.
    """
    env = os.environ if environ is None else environ
    cur = env.get("RESOLVE_SCRIPT_LIB")
    if cur and exists(cur):
        return cur, "环境变量 RESOLVE_SCRIPT_LIB"
    for cand in RESOLVE_LIB_CANDIDATES:
        if exists(cand):
            return cand, "自动探测"
    return None, None


def setup_resolve_script_env(environ=None, exists=os.path.exists, path_list=None):
    """import DaVinciResolveScript 前设置 RESOLVE_SCRIPT_API / RESOLVE_SCRIPT_LIB 并把
    Modules 目录加进 sys.path。已有环境变量指向存在路径时尊重它，指向不存在路径时纠正。
    返回实际采用的 api/modules/lib 及候选清单，供报错时说清尝试过什么。
    Before importing DaVinciResolveScript, set RESOLVE_SCRIPT_API / RESOLVE_SCRIPT_LIB and add
    Modules to sys.path. Respect env vars pointing at real paths; correct ones pointing nowhere.
    Returns the adopted api/modules/lib and candidate list so errors can say what was tried.
    """
    env = os.environ if environ is None else environ
    api_env = env.get("RESOLVE_SCRIPT_API")
    api = api_env if (api_env and exists(api_env)) else RESOLVE_SCRIPT_API_DEFAULT
    env["RESOLVE_SCRIPT_API"] = api
    modules = api if os.path.basename(api) == "Modules" else os.path.join(api, "Modules")
    if not exists(modules):
        for cand in RESOLVE_MODULES_CANDIDATES:
            if exists(cand):
                modules = cand
                break
    lib, lib_source = pick_resolve_lib(env, exists)
    if lib:
        env["RESOLVE_SCRIPT_LIB"] = lib
    paths = sys.path if path_list is None else path_list
    if exists(modules) and modules not in paths:
        paths.insert(0, modules)
    return {"api": api, "modules": modules, "lib": lib, "lib_source": lib_source,
            "lib_candidates": list(RESOLVE_LIB_CANDIDATES)}


def load_analyzer_module():
    global _analyzer_mod
    if _analyzer_mod is not None:
        return _analyzer_mod
    missing = []
    for name in ("numpy", "PIL"):
        try:
            __import__(name)
        except Exception:
            missing.append("numpy" if name == "numpy" else "Pillow")
    if missing:
        raise CliError("analyze 需要 %s，当前 python 缺：%s（pip install %s 后重试）"
                       % (" + ".join(missing), ", ".join(missing), " ".join(missing)), 3)
    path = analyzer_py_path()
    if not os.path.isfile(path):
        raise CliError("Analyzer 引擎文件不存在：%s" % path, 3)
    # 无 GUI 加载：stub 掉 tkinter / PIL.ImageTk / 达芬奇脚本模块
    # Headless loading: stub tkinter / PIL.ImageTk / DaVinci scripting modules.
    try:
        import tkinter  # noqa: F401
    except Exception:
        _install_tk_stub()
    for name in ("PIL.ImageTk", "DaVinciResolveScript"):
        if name not in sys.modules:
            sys.modules[name] = _StubModule(name)
    spec = importlib.util.spec_from_file_location("jdit_analyzer", path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception as e:
        raise CliError("Analyzer 引擎加载失败：%s" % e, 3)
    _analyzer_mod = mod
    return mod


def cmd_analyze_profiles(args, json_mode):
    opts, flags, pos = parse_opts(args, set(), set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    mod = load_analyzer_module()
    profiles = []
    for key in mod.DOMAIN_KEYS:
        p = mod.PROFILES[key]
        profiles.append({"key": key, "name": p["name"], "gray": round(p["gray"], 4),
                         "black": round(p["black"], 4), "high_t": round(p["high_t"], 4),
                         "low_t": round(p["low_t"], 4), "src": p["src"], "note": p["note"]})
    patterns = [{"pattern": pat, "profile": domain, "maker": maker}
                for pat, domain, maker in mod.CAM_PATTERNS]
    human = "支持 %d 条曲线：" % len(profiles)
    for p in profiles:
        human += "\n  %-8s %s（18%%灰 %.4f，黑位 %.4f）" % (p["key"], p["name"], p["gray"], p["black"])
    return emit("analyze profiles", 0, json_mode,
                result={"profiles": profiles, "camera_patterns": patterns}, human=human)


def cmd_analyze_image(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--profile"}, set())
    if len(pos) != 1:
        raise CliError("用法：jdit analyze image <图片> [--profile auto|display|logc4|logc3|slog3|log3g10|dlog]", 2)
    f = require_file(pos[0], "图片")
    mod = load_analyzer_module()
    result = analyze_image_file(mod, f, opts.get("--profile", "auto"))
    human = "%s（%dx%d，%s）\n%s\n中灰 P50 %.3f（%s），黑位 P1 %.3f（%+.0f 步），高光截断 %.2f%%，暗部截断 %.2f%%" % (
        f, result["size"][0], result["size"][1], result["profile_name"], result["summary"],
        result["exposure"]["p50"], result["exposure"]["ev_text"], result["exposure"]["p01"],
        result["exposure"]["black_steps"], result["exposure"]["clip_hi_pct"],
        result["exposure"]["clip_lo_pct"])
    for zone in mod.ZONE_ORDER:
        z = result["zones"][zone]
        human += "\n  %s：%s" % (mod.ZONE_SHORT[zone],
                                 "无像素" if z is None else "%.1f%% 画面，IRE %.1f，色偏 %s"
                                 % (z["pct"], z["ire"], z["cast"]))
    return emit("analyze image", 0, json_mode, result=result, human=human)


# ---------------- backup ----------------

def backups_dir():
    return os.path.join(state_dir(), "backups")


def state_files():
    """状态目录下除 backups/ 外的全部文件（相对路径）。
    All files under the state directory except backups/ (relative paths).
    """
    root = state_dir()
    out = []
    if not os.path.isdir(root):
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        if os.path.abspath(dirpath) == os.path.abspath(root) and "backups" in dirnames:
            dirnames.remove("backups")
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            out.append(os.path.relpath(full, root))
    return sorted(out)


def make_backup_zip(out_path):
    files = state_files()
    manifest = {"version": 1, "kind": "jdit-state-backup",
                "created_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
                "files": files}
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("jdit-backup-manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        for rel in files:
            z.write(os.path.join(state_dir(), rel), rel)
    return files


def cmd_backup_create(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--out"}, {"--force"})
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    if opts.get("--out"):
        out = prepare_out(opts["--out"], "--force" in flags)
    else:
        os.makedirs(backups_dir(), exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        out = os.path.join(backups_dir(), "jdit-backup-%s.zip" % stamp)
        if os.path.exists(out) and "--force" not in flags:
            raise CliError("备份文件已存在，拒绝覆盖：%s" % out, 4)
    files = make_backup_zip(out)
    result = {"out": out, "files": files, "bytes": os.path.getsize(out)}
    return emit("backup create", 0, json_mode, result=result,
                human="状态备份已生成（%d 个文件，%d 字节）：%s" % (len(files), result["bytes"], out))


def cmd_backup_list(args, json_mode):
    opts, flags, pos = parse_opts(args, set(), set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    d = backups_dir()
    items = []
    if os.path.isdir(d):
        for name in sorted(os.listdir(d)):
            full = os.path.join(d, name)
            if os.path.isfile(full):
                items.append({"path": full, "bytes": os.path.getsize(full),
                              "modified": datetime.fromtimestamp(
                                  os.path.getmtime(full)).astimezone().isoformat(timespec="seconds")})
    human = "备份 %d 个（%s）" % (len(items), d)
    for it in items:
        human += "\n  %s（%d 字节，%s）" % (it["path"], it["bytes"], it["modified"])
    return emit("backup list", 0, json_mode, result={"backups": items, "dir": d}, human=human)


def cmd_backup_restore(args, json_mode):
    opts, flags, pos = parse_opts(args, set(), set())
    if len(pos) != 1:
        raise CliError("用法：jdit backup restore <备份.zip>", 2)
    src = require_file(pos[0], "备份文件")
    try:
        z = zipfile.ZipFile(src)
    except zipfile.BadZipFile:
        raise CliError("不是合法 zip 备份文件：%s" % src, 3)
    names = z.namelist()
    if "jdit-backup-manifest.json" not in names:
        raise CliError("不是 jdit backup create 生成的备份（缺 manifest）：%s" % src, 3)
    for name in names:
        if name.startswith("/") or ".." in name.split("/"):
            raise CliError("备份含不安全路径，拒绝恢复：%s" % name, 4)
    # 恢复前自动留当前状态副本
    # Snapshot current state before restoring.
    os.makedirs(backups_dir(), exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    pre = os.path.join(backups_dir(), "pre-restore-%s.zip" % stamp)
    n = 1
    while os.path.exists(pre):
        n += 1
        pre = os.path.join(backups_dir(), "pre-restore-%s-%d.zip" % (stamp, n))
    make_backup_zip(pre)
    # 清掉当前状态（backups/ 除外）再解压
    # Clear current state (except backups/), then extract.
    root = state_dir()
    for rel in state_files():
        os.remove(os.path.join(root, rel))
    restored = []
    for name in names:
        if name == "jdit-backup-manifest.json" or name.endswith("/"):
            continue
        target = os.path.join(root, name)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with z.open(name) as fin, open(target, "wb") as fout:
            shutil.copyfileobj(fin, fout)
        restored.append(name)
    result = {"restored_files": sorted(restored), "pre_restore_backup": pre, "state": root}
    return emit("backup restore", 0, json_mode, result=result,
                human="已恢复 %d 个状态文件。恢复前状态备份在：%s" % (len(restored), pre))


# ---------------- rename 命令 ----------------
# rename commands

RULE_VALUE_OPTS = {
    "--prefix": "prefix", "--suffix": "suffix",
    "--insert": "insert_text", "--insert-target": "insert_target",
    "--replace-old": "replace_old", "--replace-new": "replace_new",
    "--pos-start": "pos_start", "--pos-end": "pos_end", "--pos-text": "pos_text",
}
RULE_FLAG_OPTS = {
    "--insert-after": "insert_after",
    "--count-prefix": "count_prefix", "--count-suffix": "count_suffix",
    "--count-insert": "count_insert", "--count-replace": "count_replace",
    "--count-pos": "count_pos",
}
RULE_FIELDS = ["prefix", "suffix", "insert_text", "insert_target", "insert_after",
               "replace_old", "replace_new", "pos_start", "pos_end", "pos_text",
               "count_prefix", "count_suffix", "count_insert", "count_replace", "count_pos"]


def cmd_rename_plan(args, json_mode):
    value_opts = set(RULE_VALUE_OPTS) | {"--rule", "--out", "--count-start"}
    opts, flags, pos = parse_opts(args, value_opts, set(RULE_FLAG_OPTS) | {"--force"})
    require_opts(opts, ["--out"])
    if not pos:
        raise CliError("缺少要重命名的文件或目录", 2)
    mod = load_rename_module()

    rule_data = {}
    count_start = 1
    if "--rule" in opts:
        rule_file = require_file(opts["--rule"], "规则预设")
        try:
            with open(rule_file, encoding="utf-8") as f:
                preset = json.load(f)
        except ValueError as e:
            raise CliError("规则预设不是合法 JSON：%s" % e, 2)
        if not isinstance(preset, dict):
            raise CliError("规则预设必须是 JSON 对象", 2)
        unknown = set(preset) - set(RULE_FIELDS) - {"count_start"}
        if unknown:
            raise CliError("规则预设含未知字段：%s（字段用 NamingRule 字段名）" % ", ".join(sorted(unknown)), 2)
        rule_data.update({k: preset[k] for k in RULE_FIELDS if k in preset})
        if "count_start" in preset:
            count_start = preset["count_start"]
    for opt, field in RULE_VALUE_OPTS.items():
        if opt in opts:
            rule_data[field] = opts[opt]
    for opt, field in RULE_FLAG_OPTS.items():
        if opt in flags:
            rule_data[field] = True
    if "--count-start" in opts:
        try:
            count_start = int(opts["--count-start"])
        except ValueError:
            raise CliError("--count-start 必须是整数：%s" % opts["--count-start"], 2)
    if not isinstance(count_start, int):
        raise CliError("count_start 必须是整数", 2)
    # pos_start/pos_end 在 NamingRule 里是字符串
    # pos_start/pos_end are strings in NamingRule.
    for f in ("pos_start", "pos_end"):
        if f in rule_data:
            rule_data[f] = str(rule_data[f])
    rule = mod.NamingRule(**rule_data)

    entries, seen = [], set()
    for raw in pos:
        p = abspath(raw)
        if os.path.isdir(p):
            real = os.path.realpath(p)
            for name in sorted(os.listdir(p)):
                full = os.path.join(p, name)
                if os.path.isfile(full):
                    key = os.path.join(real, name)
                    if key not in seen:
                        seen.add(key)
                        entries.append(mod.FileEntry(directory=real, name=name))
        elif os.path.isfile(p):
            real_dir = os.path.realpath(os.path.dirname(p))
            name = os.path.basename(p)
            key = os.path.join(real_dir, name)
            if key not in seen:
                seen.add(key)
                entries.append(mod.FileEntry(directory=real_dir, name=name))
        else:
            raise CliError("文件或目录不存在：%s" % p, 3)
    if not entries:
        raise CliError("没有可重命名的文件（目录为空或只有子目录）", 2)

    planned, conflicts = mod.plan_renames(entries, rule, count_start)
    planned_items = [{"src": os.path.abspath(x.src), "dst": os.path.abspath(x.dst),
                      "src_name": x.src_name, "dst_name": x.dst_name} for x in planned]
    conflict_items = [{"src": os.path.join(c.entry.directory, c.entry.name),
                       "name": c.entry.name, "new_name": c.new_name, "reason": c.reason}
                      for c in conflicts]
    unchanged = max(0, len(entries) - len(planned_items) - len(conflict_items))
    out = prepare_out(opts["--out"], "--force" in flags)
    doc = {
        "version": 1, "kind": "jdit-rename-plan",
        "created_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "rule": {f: getattr(rule, f) for f in RULE_FIELDS},
        "count_start": count_start,
        "entries": [os.path.join(e.directory, e.name) for e in entries],
        "planned": planned_items, "conflicts": conflict_items, "unchanged": unchanged,
    }
    doc["hash"] = plan_hash(doc)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    result = {"plan": out, "planned": len(planned_items), "conflicts": len(conflict_items),
              "unchanged": unchanged, "items": planned_items,
              "conflict_items": conflict_items, "hash": doc["hash"]}
    human = "计划已生成（未改任何文件）：将改名 %d 个，冲突 %d 个，未变化 %d 个。\n计划文件：%s" % (
        len(planned_items), len(conflict_items), unchanged, out)
    for it in planned_items:
        human += "\n  %s → %s" % (it["src_name"], it["dst_name"])
    for c in conflict_items:
        human += "\n  冲突 %s → %s（%s）" % (c["name"], c["new_name"], c["reason"])
    human += "\n确认无误后执行：jdit rename apply --plan %s" % out
    return emit("rename plan", 1 if conflict_items else 0, json_mode, result=result,
                error="计划有 %d 个冲突，需人工处理" % len(conflict_items) if conflict_items else None,
                human=human)


def cmd_rename_apply(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--plan"}, set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    require_opts(opts, ["--plan"])
    plan_file = require_file(opts["--plan"], "计划文件")
    try:
        with open(plan_file, encoding="utf-8") as f:
            doc = json.load(f)
    except ValueError as e:
        raise CliError("计划文件不是合法 JSON：%s" % e, 2)
    if not isinstance(doc, dict) or doc.get("kind") != "jdit-rename-plan":
        raise CliError("不是 jdit rename plan 生成的计划文件：%s" % plan_file, 2)
    if doc.get("hash") != plan_hash(doc):
        raise CliError("计划文件已被修改（哈希不符），拒绝执行；请重新 rename plan", 4)
    if doc.get("conflicts"):
        raise CliError("计划含 %d 个冲突，拒绝执行；先处理冲突再重新 plan" % len(doc["conflicts"]), 4)
    planned_items = doc.get("planned") or []
    srcs = {os.path.abspath(x["src"]) for x in planned_items}
    for x in planned_items:
        if not os.path.isfile(x["src"]):
            raise CliError("源文件已不存在，拒绝执行：%s" % x["src"], 4)
        dst = os.path.abspath(x["dst"])
        if os.path.lexists(dst) and dst not in srcs:
            # 大小写改名时 dst 与 src 是同一文件，lexists 为真但不算占用
            # Case-only rename: dst is the same file as src; lexists is true but not an
            # occupation.
            try:
                same = os.path.samefile(x["src"], dst)
            except OSError:
                same = False
            if not same:
                raise CliError("目标已被占用，拒绝执行：%s" % dst, 4)
    # 先确保撤销日志可写，再动文件
    # Make sure the undo log is writable before touching files.
    os.makedirs(state_dir(), exist_ok=True)
    mod = load_rename_module()
    planned = [mod.PlannedRename(src=x["src"], dst=x["dst"],
                                 src_name=x["src_name"], dst_name=x["dst_name"])
               for x in planned_items]
    try:
        done = mod.execute_renames(planned)
    except Exception as e:
        raise CliError("重命名执行失败（已回滚）：%s" % e, 4)
    items = [{"src": os.path.abspath(s), "dst": os.path.abspath(d)} for s, d in done]
    log = load_undo_log()
    batch = {"id": "batch-%d" % (len(log["batches"]) + 1),
             "applied_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
             "plan": plan_file, "items": items, "undone": False}
    log["batches"].append(batch)
    log_path = save_undo_log(log)
    result = {"applied": len(items), "items": items, "plan": plan_file, "undo_log": log_path}
    human = "已重命名 %d 个文件。撤销日志：%s（jdit rename undo 可整批撤销）" % (len(items), log_path)
    return emit("rename apply", 0, json_mode, result=result, human=human)


def cmd_rename_undo(args, json_mode):
    opts, flags, pos = parse_opts(args, set(), set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    log = load_undo_log()
    batch = None
    for b in reversed(log["batches"]):
        if not b.get("undone"):
            batch = b
            break
    if batch is None:
        return emit("rename undo", 1, json_mode, result={"undone": 0, "items": []},
                    error="没有可撤销的重命名批次", human="没有可撤销的重命名批次。")
    items = batch["items"]
    dsts = {os.path.abspath(x["dst"]) for x in items}
    for x in items:
        if not os.path.isfile(x["dst"]):
            raise CliError("撤销失败：改名后的文件已不存在 %s（日志保留）" % x["dst"], 4)
        src = os.path.abspath(x["src"])
        if os.path.lexists(src) and src not in dsts:
            try:
                same = os.path.samefile(x["dst"], src)
            except OSError:
                same = False
            if not same:
                raise CliError("撤销失败：旧路径已被外部文件占用，拒绝覆盖 %s（日志保留）" % src, 4)
    mod = load_rename_module()
    planned = [mod.PlannedRename(src=x["dst"], dst=x["src"],
                                 src_name=os.path.basename(x["dst"]),
                                 dst_name=os.path.basename(x["src"])) for x in items]
    try:
        done = mod.execute_renames(planned)
    except Exception as e:
        raise CliError("撤销执行失败（已回滚，日志保留）：%s" % e, 4)
    batch["undone"] = True
    batch["undone_at"] = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    save_undo_log(log)
    done_items = [{"from": os.path.abspath(s), "to": os.path.abspath(d)} for s, d in done]
    result = {"undone": len(done_items), "items": done_items, "batch_id": batch["id"]}
    return emit("rename undo", 0, json_mode, result=result,
                human="已撤销批次 %s，还原 %d 个文件。" % (batch["id"], len(done_items)))


def cmd_rename_history(args, json_mode):
    opts, flags, pos = parse_opts(args, set(), set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    log = load_undo_log()
    batches = [{"id": b.get("id"), "applied_at": b.get("applied_at"),
                "count": len(b.get("items", [])), "undone": bool(b.get("undone")),
                "plan": b.get("plan")} for b in log["batches"]]
    human = "共 %d 个批次（日志 %s）：" % (len(batches), undo_log_path())
    for b in batches:
        human += "\n  %s %s %d 个文件%s" % (b["id"], b["applied_at"], b["count"],
                                            "（已撤销）" if b["undone"] else "")
    return emit("rename history", 0, json_mode,
                result={"batches": batches, "undo_log": undo_log_path()}, human=human)


# ---------------- jobs 任务记录 ----------------
# jobs task records

_last_emit = {}


def jobs_path():
    return os.path.join(state_dir(), "jobs.jsonl")


def _now_iso():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _job_append(record):
    try:
        os.makedirs(state_dir(), exist_ok=True)
        with open(jobs_path(), "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        pass  # 记录失败不拖垮命令本身 / Recording failure must not sink the command itself.


def job_start(command, argv):
    job_id = "%s-%d" % (datetime.now().strftime("%Y%m%d%H%M%S"), os.getpid())
    _job_append({"event": "start", "id": job_id, "command": command,
                 "argv": argv, "pid": os.getpid(), "cwd": os.getcwd(),
                 "started_at": _now_iso()})
    return job_id


def job_finish(job_id, exit_code):
    summary = None
    if _last_emit.get("result") is not None:
        try:
            summary = json.dumps(_last_emit["result"], ensure_ascii=False)[:2000]
        except Exception:
            summary = None
    _job_append({"event": "finish", "id": job_id, "finished_at": _now_iso(),
                 "exit_code": exit_code,
                 "status": "done" if exit_code == 0 else "failed",
                 "result_summary": summary, "error": _last_emit.get("error")})


def load_jobs():
    """折叠 jobs.jsonl 的 start/finish/cancel 事件成任务列表（新→旧）。
    Fold jobs.jsonl start/finish/cancel events into a task list (newest first).
    """
    jobs = {}
    order = []
    p = jobs_path()
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                jid = rec.get("id")
                if not jid:
                    continue
                if rec.get("event") == "start":
                    if jid not in jobs:
                        order.append(jid)
                    jobs[jid] = {"id": jid, "command": rec.get("command"),
                                 "argv": rec.get("argv"), "pid": rec.get("pid"),
                                 "cwd": rec.get("cwd"), "started_at": rec.get("started_at"),
                                 "finished_at": None, "exit_code": None,
                                 "status": "running", "result_summary": None, "error": None}
                elif jid in jobs and rec.get("event") in ("finish", "cancel"):
                    jobs[jid].update({k: rec.get(k) for k in
                                      ("finished_at", "exit_code", "status",
                                       "result_summary", "error") if k in rec})
    out = []
    for jid in reversed(order):
        job = jobs[jid]
        if job["status"] == "running" and job.get("pid") and job["pid"] != os.getpid():
            try:
                os.kill(job["pid"], 0)
            except OSError:
                job = dict(job, status="interrupted")
        out.append(job)
    return out


def cmd_jobs_list(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--limit"}, set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    try:
        limit = int(opts.get("--limit", "20"))
    except ValueError:
        raise CliError("--limit 必须是整数", 2)
    if limit <= 0:
        raise CliError("--limit 必须大于 0", 2)
    jobs = load_jobs()
    shown = jobs[:limit]
    human = "任务记录共 %d 条，显示最近 %d 条：" % (len(jobs), len(shown))
    for j in shown:
        human += "\n  %s  %s  %s  退出码 %s  %s" % (
            j["id"], j["started_at"], j["command"],
            j["exit_code"] if j["exit_code"] is not None else "-", j["status"])
    return emit("jobs list", 0, json_mode,
                result={"jobs": shown, "total": len(jobs)}, human=human)


def cmd_jobs_status(args, json_mode):
    opts, flags, pos = parse_opts(args, set(), set())
    if len(pos) != 1:
        raise CliError("用法：jdit jobs status <id>", 2)
    for j in load_jobs():
        if j["id"] == pos[0]:
            human = "%s\n命令：%s %s\n开始：%s  结束：%s\n状态：%s  退出码：%s  pid：%s" % (
                j["id"], j["command"], " ".join(j.get("argv") or []),
                j["started_at"], j["finished_at"] or "-", j["status"],
                j["exit_code"] if j["exit_code"] is not None else "-", j["pid"])
            if j.get("error"):
                human += "\n错误：%s" % j["error"]
            return emit("jobs status", 0, json_mode, result=j, human=human)
    raise CliError("没有这个任务 id：%s（用 jdit jobs list 看）" % pos[0], 3)


def cmd_jobs_cancel(args, json_mode):
    opts, flags, pos = parse_opts(args, set(), set())
    if len(pos) != 1:
        raise CliError("用法：jdit jobs cancel <id>", 2)
    for j in load_jobs():
        if j["id"] == pos[0]:
            if j["status"] != "running":
                raise CliError("任务 %s 已结束（状态 %s），不能取消" % (j["id"], j["status"]), 4)
            if not j.get("pid") or j["pid"] == os.getpid():
                raise CliError("任务 %s 没有可取消的进程" % j["id"], 4)
            import signal
            try:
                os.kill(j["pid"], signal.SIGTERM)
            except OSError as e:
                raise CliError("取消失败（进程可能已退出）：%s" % e, 3)
            _job_append({"event": "cancel", "id": j["id"], "finished_at": _now_iso(),
                         "status": "cancelled", "exit_code": None,
                         "error": "被 jobs cancel 取消"})
            return emit("jobs cancel", 0, json_mode,
                        result={"id": j["id"], "command": j["command"],
                                "status": "cancelled", "pid": j["pid"]},
                        human="已取消任务 %s（%s，pid %d）。" % (j["id"], j["command"], j["pid"]))
    raise CliError("没有这个任务 id：%s（用 jdit jobs list 看）" % pos[0], 3)


# ---------------- project / day ----------------

PROJECT_CONFIG = "jdit-project.json"
PROJECT_DIRS = ["days", "presets", "exports", "material"]
DAY_DIRS = ["sheets", "material", "exports", "verify", "stills"]


def _valid_date(s):
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return True
    except (ValueError, TypeError):
        return False


def load_project(project_dir):
    cfg_path = os.path.join(project_dir, PROJECT_CONFIG)
    if not os.path.isfile(cfg_path):
        raise CliError("不是 J-DIT 项目目录（缺 %s，先 jdit project init）：%s"
                       % (PROJECT_CONFIG, project_dir), 3)
    try:
        with open(cfg_path, encoding="utf-8") as f:
            cfg = json.load(f)
    except ValueError as e:
        raise CliError("项目清单损坏：%s（%s）" % (cfg_path, e), 3)
    return cfg


def current_project():
    p = os.path.join(state_dir(), "current-project.json")
    if os.path.isfile(p):
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f).get("project")
        except ValueError:
            return None
    return None


def resolve_project(opts):
    if opts.get("--project"):
        d = require_dir(opts["--project"], "项目目录")
    else:
        d = current_project()
        if not d:
            raise CliError("没有当前项目：先 jdit project open <目录>，或加 --project <目录>", 2)
        if not os.path.isdir(d):
            raise CliError("当前项目目录不存在了：%s（重新 project open）" % d, 3)
    load_project(d)
    return d


def register_project(project_dir, name):
    os.makedirs(state_dir(), exist_ok=True)
    reg_path = os.path.join(state_dir(), "projects.json")
    reg = {"projects": []}
    if os.path.isfile(reg_path):
        try:
            with open(reg_path, encoding="utf-8") as f:
                reg = json.load(f)
        except ValueError:
            reg = {"projects": []}
    items = [x for x in reg.get("projects", []) if x.get("project") != project_dir]
    items.append({"name": name, "project": project_dir, "last_opened_at": _now_iso()})
    with open(reg_path, "w", encoding="utf-8") as f:
        json.dump({"projects": items}, f, ensure_ascii=False, indent=2)


def day_summary(project_dir, date):
    day_dir = os.path.join(project_dir, "days", date)
    by_dir = {}
    total = 0
    for sub in DAY_DIRS:
        d = os.path.join(day_dir, sub)
        files = []
        if os.path.isdir(d):
            for dirpath, _dirnames, filenames in os.walk(d):
                for name in sorted(filenames):
                    files.append(os.path.relpath(os.path.join(dirpath, name), day_dir))
        by_dir[sub] = files
        total += len(files)
    return {"date": date, "day_dir": day_dir, "files": total,
            "by_dir": {k: len(v) for k, v in by_dir.items()}}, by_dir


def list_days(project_dir):
    days_root = os.path.join(project_dir, "days")
    dates = []
    if os.path.isdir(days_root):
        for name in sorted(os.listdir(days_root)):
            if _valid_date(name) and os.path.isdir(os.path.join(days_root, name)):
                dates.append(name)
    return [day_summary(project_dir, d)[0] for d in dates]


def cmd_project_init(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--name"}, {"--force"})
    if len(pos) != 1:
        raise CliError("用法：jdit project init <目录> --name <片名>", 2)
    require_opts(opts, ["--name"])
    project_dir = abspath(pos[0])
    cfg_path = os.path.join(project_dir, PROJECT_CONFIG)
    if os.path.isfile(cfg_path) and "--force" not in flags:
        raise CliError("项目清单已存在，拒绝覆盖（加 --force 才覆盖）：%s" % cfg_path, 4)
    for sub in PROJECT_DIRS:
        os.makedirs(os.path.join(project_dir, sub), exist_ok=True)
    cfg = {"kind": "jdit-project", "version": 1, "name": opts["--name"],
           "created_at": _now_iso(),
           "layout": {"days": "days/<YYYY-MM-DD>/{sheets,material,exports,verify,stills}",
                      "presets": "列映射/导出预设", "exports": "跨日产出",
                      "material": "Silverstack CSV 归档"},
           "notes": "原始素材不进项目目录；代理规格不在此预设，按剪辑要求人工在达芬奇设置。"}
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    register_project(project_dir, opts["--name"])
    result = {"project": project_dir, "name": opts["--name"], "config": cfg_path,
              "dirs": [os.path.join(project_dir, d) for d in PROJECT_DIRS]}
    return emit("project init", 0, json_mode, result=result,
                human="项目「%s」已建：%s\n结构：days/（日期包）presets/ exports/ material/\n下一步：jdit project open %s"
                      % (opts["--name"], project_dir, project_dir))


def cmd_project_open(args, json_mode):
    opts, flags, pos = parse_opts(args, set(), set())
    if len(pos) != 1:
        raise CliError("用法：jdit project open <目录>", 2)
    project_dir = require_dir(pos[0], "项目目录")
    cfg = load_project(project_dir)
    os.makedirs(state_dir(), exist_ok=True)
    with open(os.path.join(state_dir(), "current-project.json"), "w", encoding="utf-8") as f:
        json.dump({"project": project_dir, "name": cfg.get("name"),
                   "opened_at": _now_iso()}, f, ensure_ascii=False, indent=2)
    register_project(project_dir, cfg.get("name"))
    days = list_days(project_dir)
    return emit("project open", 0, json_mode,
                result={"project": project_dir, "name": cfg.get("name"),
                        "days": [d["date"] for d in days]},
                human="当前项目：「%s」%s，已有 %d 个日期包。"
                      % (cfg.get("name"), project_dir, len(days)))


def cmd_project_status(args, json_mode, command="project status"):
    opts, flags, pos = parse_opts(args, set(), set())
    if len(pos) > 1:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    if pos:
        project_dir = require_dir(pos[0], "项目目录")
    else:
        project_dir = resolve_project({})
    cfg = load_project(project_dir)
    days = list_days(project_dir)
    result = {"project": project_dir, "name": cfg.get("name"),
              "created_at": cfg.get("created_at"), "days": days,
              "current": current_project() == project_dir}
    human = "项目「%s」%s%s\n日期包 %d 个：" % (
        cfg.get("name"), project_dir, "（当前项目）" if result["current"] else "", len(days))
    for d in days:
        human += "\n  %s  %d 个文件（%s）" % (
            d["date"], d["files"],
            "，".join("%s %d" % kv for kv in d["by_dir"].items() if kv[1]) or "空")
    return emit(command, 0, json_mode, result=result, human=human)


def cmd_project_list(args, json_mode):
    opts, flags, pos = parse_opts(args, set(), set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    reg_path = os.path.join(state_dir(), "projects.json")
    items = []
    if os.path.isfile(reg_path):
        try:
            with open(reg_path, encoding="utf-8") as f:
                items = json.load(f).get("projects", [])
        except ValueError:
            raise CliError("项目登记表损坏：%s" % reg_path, 3)
    cur = current_project()
    projects = [{"name": x.get("name"), "project": x.get("project"),
                 "last_opened_at": x.get("last_opened_at"),
                 "exists": os.path.isdir(x.get("project") or "")} for x in items]
    human = "登记项目 %d 个：" % len(projects)
    for x in projects:
        human += "\n  %s  %s%s%s" % (x["name"], x["project"],
                                     "（当前）" if x["project"] == cur else "",
                                     "" if x["exists"] else "（目录已不存在）")
    return emit("project list", 0, json_mode,
                result={"projects": projects, "current": cur}, human=human)


def cmd_day_create(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--date", "--project"}, set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    require_opts(opts, ["--date"])
    date = opts["--date"]
    if not _valid_date(date):
        raise CliError("--date 必须是 YYYY-MM-DD：%s" % date, 2)
    project_dir = resolve_project(opts)
    day_dir = os.path.join(project_dir, "days", date)
    existed = os.path.isdir(day_dir)
    for sub in DAY_DIRS:
        os.makedirs(os.path.join(day_dir, sub), exist_ok=True)
    manifest_path = os.path.join(day_dir, "day.json")
    if not os.path.isfile(manifest_path):
        cfg = load_project(project_dir)
        manifest = {"kind": "jdit-day", "version": 1, "date": date,
                    "project": cfg.get("name"), "created_at": _now_iso(),
                    "dirs": {"sheets": "场记单/摄影单（转录 CSV/XLSX）",
                             "material": "Silverstack 导出的 CSV",
                             "exports": "合并表/Silverstack 导入/OK 清单等产出",
                             "verify": "校验结果与报告",
                             "stills": "静帧/截图（analyze 用）"}}
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
    result = {"project": project_dir, "date": date, "day_dir": day_dir,
              "dirs": [os.path.join(day_dir, d) for d in DAY_DIRS], "existed": existed}
    return emit("day create", 0, json_mode, result=result,
                human="日期包 %s %s：%s\n子目录：%s" % (
                    date, "已存在，未覆盖" if existed else "已建", day_dir, "/".join(DAY_DIRS)))


def cmd_day_list(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--project"}, set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    project_dir = resolve_project(opts)
    days = list_days(project_dir)
    human = "项目 %s 共 %d 个日期包：" % (project_dir, len(days))
    for d in days:
        human += "\n  %s  %d 个文件（%s）" % (
            d["date"], d["files"],
            "，".join("%s %d" % kv for kv in d["by_dir"].items() if kv[1]) or "空")
    return emit("day list", 0, json_mode,
                result={"project": project_dir, "days": days}, human=human)


def cmd_day_show(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--date", "--project"}, set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    require_opts(opts, ["--date"])
    date = opts["--date"]
    if not _valid_date(date):
        raise CliError("--date 必须是 YYYY-MM-DD：%s" % date, 2)
    project_dir = resolve_project(opts)
    day_dir = os.path.join(project_dir, "days", date)
    if not os.path.isdir(day_dir):
        raise CliError("日期包不存在：%s（先 jdit day create --date %s）" % (day_dir, date), 3)
    summary, by_dir = day_summary(project_dir, date)
    manifest = None
    mp = os.path.join(day_dir, "day.json")
    if os.path.isfile(mp):
        try:
            with open(mp, encoding="utf-8") as f:
                manifest = json.load(f)
        except ValueError:
            manifest = None
    human = "日期包 %s：%s，共 %d 个文件" % (date, day_dir, summary["files"])
    for sub in DAY_DIRS:
        human += "\n  %s/：%s" % (sub, "，".join(by_dir[sub]) or "（空）")
    return emit("day show", 0, json_mode,
                result={"project": project_dir, "date": date, "day_dir": day_dir,
                        "manifest": manifest, "files_by_dir": by_dir}, human=human)


# ---------------- SKILL.md 自动生成 ----------------
# SKILL.md auto-generation

SKILL_HEADER = """# J-DIT CLI — Agent 技能说明

<!-- 本文件由 `jdit skill export` 从 cli/jdit.py 的 COMMANDS 注册表自动生成，勿手改；
     改命令先改注册表，再重新生成。版本 {version}（{phase}），共 {count} 条命令。 -->

供任何 AI agent（缪斯 / Claude Code / Codex / Trae / Qoder 等）调用 J-DIT 工具时读取。
命令注册表以 `jdit capabilities --json` 为准，本文件与注册表保持一致；
单条命令结构用 `jdit schema <命令> --json` 查。

## 总原则

- 人工只做判断和确认，重复劳动交给工具和 agent。
- 每一步先出结果/清单，再等人工确认，不擅自跳步。
- 异常先列清单弹给人工，由人工决定人工处理还是 agent 处理；条数少时人工更快，不要抢。
- 原始文件只读，产出写新文件；一天一个日期包，产出进对应日期文件夹
  （`jdit project init/open`、`jdit day create --date YYYY-MM-DD` 建结构）。
- 调用一律带 `--json`，stdout 只解析一个 JSON 对象 `{{ok, command, result|error}}`；
  业务异常（退出码 1）时 result 里仍有完整清单，error 说明原因。
- 每条命令自动留任务记录；查刚才跑了什么用 `jdit jobs list/status <id> --json`。
- 界面语言：默认中文，`--lang en` 或环境变量 `JDIT_LANG=en` 切英文（help/capabilities/
  schema/错误提示）；--json 键名、枚举值、退出码不随语言变。英文版见 cli/SKILL.en.md。

## 退出码怎么处理

| 码 | 含义 | Agent 动作 |
|---|---|---|
| 0 | 成功 | 报告结果，进入下一步 |
| 1 | 业务异常（未匹配/校验不通过/计划冲突/批量分析有失败图） | 把 result 里的清单弹给人工，停下等决定 |
| 2 | 参数错误 | 检查参数后重试，不要瞎猜 |
| 3 | 文件不存在/格式不支持/engine 报错/达芬奇未连接 | 报告原样错误，停下 |
| 4 | 冲突需人工（覆盖拒绝/计划冲突/计划被篡改/undo 被占用/取消已结束任务） | 弹给人工，不要加 `--force` 绕过，除非人工明确同意 |

## 关键约定（命令表之外必须知道的）

- 场记合并前先 `sheets inspect` 探查列识别；手写扫描 PDF 不能直接传入，先转录成
  CSV/XLSX，拿不准处标 (?)。未匹配条目不擅自删除或改名，清单弹给人工。
- Silverstack 导入在人工确认合并结果后跑；回填表只带场/镜/条/Label 成绩/
  Comment/Notes，摄影参数在合并 CSV 各自成列不拼进 Comment，Silverstack 侧
  靠素材原生元数据。导出有未匹配也会退出码 1 并给清单。
- 素材检索表逐日累积、杀青交制片；**这不是 OK 选择，不要从中筛 OK 条目**
  （OK 清单是单独命令 `sheets export ok-list`、单独产出）。
- verify 只用于小文件拷贝核对与 MHL 复核，素材校验由 Silverstack 完成；
  目标多出文件也判不通过。MHL 不支持的哈希算法列在 unsupported，不要当通过。
- 批量重命名必须两阶段：`rename plan` 出计划与冲突清单 → 人工明确同意 →
  `rename apply --plan`；改错 `rename undo` 整批撤销。计划文件不要手工编辑。
- analyze 缺 numpy/Pillow 会退出 3 并说明缺什么，报告人工不要硬跑；
  `analyze resolve-current` 需达芬奇开着且有项目/时间线，连不上退出 3，
  这时改让人工导出静帧后用 `analyze image`。
- backup restore 是改状态操作，先弹给人工确认（恢复前会自动留 pre-restore 备份）。
- MCP 客户端接入：`jdit mcp serve`（stdio，工具 merge_sheets / material_index_export /
  verify_files / silverstack_export，与 CLI 同一引擎）。

## 禁止事项

- 不生成日报初稿（人工写）。
- 不做截图核对。
- 素材检索表不筛 OK 条目。
- 原始文件只读：不覆盖原始场记/摄影单/Silverstack 导出；覆盖已有产出必须人工同意后才加 `--force`。
- 代理规格不在 CLI 预设，按剪辑要求人工在达芬奇设置，agent 不预设。
- 合板走达芬奇自动合板 + ResolveMCP 检查，J-DIT CLI 不做合板；
  场记单不标注声音对应关系，不要假设场记单上有合板信息。
- Silverstack / 达芬奇 / QTAKE 是闭源软件，不要试图用 CLI 控制其界面；
  只处理它们导出/导入的文件（resolve-current 走官方脚本接口只读当前帧，不控制界面）。
"""

SKILL_HEADER_EN = """# J-DIT CLI — Agent Skill Guide

<!-- Generated by `jdit skill export` from the COMMANDS registry in cli/jdit.py;
     do not edit by hand. Change the registry first, then regenerate.
     Version {version} ({phase}), {count} commands. Chinese edition: cli/SKILL.md. -->

For any AI agent (Muse / Claude Code / Codex / Trae / Qoder etc.) calling J-DIT.
The registry of record is `jdit capabilities --json`; this file stays in sync with it.
Look up one command with `jdit schema <command> --json`.

## Ground rules

- Humans only judge and confirm; repetitive work goes to tools and agents.
- Produce results/lists first at every step, then wait for human confirmation; never skip ahead.
- Surface anomalies as a list for a human to decide who handles them; when there are
  few, a human is faster — do not grab the work.
- Original files are read-only; outputs are new files. One day package per day, outputs
  go into the matching day folder (`jdit project init/open`,
  `jdit day create --date YYYY-MM-DD` build the structure).
- Always pass `--json`; parse exactly one JSON object from stdout,
  `{{ok, command, result|error}}`. On a business anomaly (exit code 1) result still
  carries the full list and error explains why.
- Every command records a job; check what just ran with `jdit jobs list/status <id> --json`.
- Language: Chinese by default; `--lang en` or env `JDIT_LANG=en` switches help,
  capabilities, schema and error messages to English. JSON keys, enum values and
  exit codes never change with language.

## Exit codes

| Code | Meaning | Agent action |
|---|---|---|
| 0 | Success | Report the result, move to the next step |
| 1 | Business anomaly (unmatched / verify failed / plan conflicts / batch analysis failures) | Hand the list in result to a human and stop |
| 2 | Bad parameters | Check parameters and retry; do not guess |
| 3 | File not found / unsupported format / engine error / Resolve not connected | Report the error verbatim and stop |
| 4 | Conflict needs a human (overwrite refused / plan conflicts / plan tampered / undo occupied / cancelling a finished job) | Hand it to a human; do not add `--force` unless a human explicitly agrees |

## Key conventions (beyond the command table)

- Before merging sheets, run `sheets inspect` to probe column recognition. Handwritten
  scanned PDFs cannot be passed directly; transcribe to CSV/XLSX first and mark
  uncertain spots with (?). Never delete or rename unmatched items automatically.
- Run the Silverstack import only after a human confirms the merge. The write-back
  carries scene/shot/take/Label grade/Comment/Notes only; camera parameters stay in
  their own columns in the merged CSV, never folded into Comment, and come from
  embedded media metadata on the Silverstack side. Unmatched rows still exit 1.
- The material index accumulates day by day and goes to production at wrap;
  **it is not an OK selection — never filter OK takes from it** (the OK list is the
  separate `sheets export ok-list` command and output).
- verify is only for small-file copy checks and MHL re-checks; media verification is
  Silverstack's job. Extra files in the target also fail. Unsupported MHL hash
  algorithms are listed under unsupported — never treat them as passed.
- Batch rename is two-phase: `rename plan` produces the plan and conflict list, a human
  explicitly agrees, then `rename apply --plan`. `rename undo` reverts a whole batch.
  Never hand-edit a plan file.
- analyze without numpy/Pillow exits 3 and says what is missing; report it instead of
  forcing a run. `analyze resolve-current` needs Resolve open with a project/timeline;
  if it cannot connect it exits 3 — have a human export a still and use `analyze image`.
- backup restore changes state: get human confirmation first (a pre-restore backup is
  kept automatically).
- MCP clients: `jdit mcp serve` (stdio; tools merge_sheets / material_index_export /
  verify_files / silverstack_export, same engine as the CLI).

## Prohibited

- Do not draft the daily report (a human writes it).
- No screenshot checking.
- Do not filter OK takes from the material index.
- Original files are read-only: never overwrite original script/camera sheets or
  Silverstack exports; overwriting existing outputs needs human agreement before `--force`.
- Proxy specs are not preset in the CLI; a human sets them in Resolve per editorial
  requirements. Agents do not preset them.
- Syncing (conforming) goes through Resolve auto-sync + ResolveMCP checks; the J-DIT CLI
  does not conform. Script sheets do not annotate sound sync; do not assume they do.
- Silverstack / DaVinci Resolve / QTAKE are closed-source; do not try to drive their UIs
  from the CLI. Only process files they export/import (resolve-current reads the current
  frame via the official scripting interface; it does not drive the UI).
"""


def generate_skill_md(lang="zh"):
    header = SKILL_HEADER_EN if lang == "en" else SKILL_HEADER
    lines = [header.format(version=VERSION, phase=PHASE, count=len(COMMANDS)),
             "\n## Command table (generated from the registry)\n" if lang == "en"
             else "\n## 命令表（注册表生成）\n"]
    for c in COMMANDS:
        if lang == "en":
            lines.append("### `jdit %s` [%s]\n" % (c["name"], RISK_EN.get(c["risk"], c["risk"])))
            lines.append("%s\n" % (c.get("description_en") or c["description"]))
            usage = c["usage"]
            for zh, en in USAGE_PLACEHOLDERS_EN.items():
                usage = usage.replace(zh, en)
            lines.append("- Usage: `%s`" % usage)
            if c["params"]:
                lines.append("- Parameters: " + "; ".join(
                    "`%s`%s %s" % (p["name"], " (required)" if p["required"] else "",
                                   p.get("description_en") or p["description"])
                    for p in c["params"]))
            lines.append("- Output: %s\n" % ", ".join("`%s`" % o for o in c["output"]))
        else:
            lines.append("### `jdit %s` [%s]\n" % (c["name"], c["risk"]))
            lines.append("%s\n" % c["description"])
            lines.append("- 用法：`%s`" % c["usage"])
            if c["params"]:
                lines.append("- 参数：" + "；".join(
                    "`%s`%s %s" % (p["name"], "（必填）" if p["required"] else "", p["description"])
                    for p in c["params"]))
            lines.append("- 输出：%s\n" % ", ".join("`%s`" % o for o in c["output"]))
    return "\n".join(lines)


def cmd_skill_export(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--out"}, {"--force"})
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    out = abspath(opts.get("--out") or os.path.join(ROOT, "cli", "SKILL.md"))
    if out.endswith(".en.md"):
        out, out_en = out[:-len(".en.md")] + ".md", out
    elif out.endswith(".md"):
        out_en = out[:-len(".md")] + ".en.md"
    else:
        out_en = out + ".en.md"
    out = prepare_out(out, "--force" in flags)
    out_en = prepare_out(out_en, "--force" in flags)
    text, text_en = generate_skill_md("zh"), generate_skill_md("en")
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    with open(out_en, "w", encoding="utf-8") as f:
        f.write(text_en)
    result = {"out": out, "out_en": out_en, "commands": len(COMMANDS),
              "version": VERSION, "bytes": len(text.encode("utf-8")),
              "bytes_en": len(text_en.encode("utf-8"))}
    return emit("skill export", 0, json_mode, result=result,
                human="SKILL.md 与 SKILL.en.md 已由注册表生成（%d 条命令）：%s / %s"
                      % (len(COMMANDS), out, out_en))


# ---------------- analyze batch / resolve-current ----------------

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}


def analyze_rgb(mod, rgb, profile_key, detected):
    """对 float RGB 数组（0-1）跑 Analyzer 纯逻辑，返回结构化结果（不含 file）。
    Run Analyzer pure logic on a float RGB array (0-1); return structured result (no file key).
    """
    profile = mod.PROFILES[profile_key]
    zones, hist, masks, luma = mod.analyze_frame(rgb, profile)
    exposure = mod.measure_exposure(luma, profile)
    gray_v, black_v, clip_v, summary = mod.eval_verdicts(exposure, profile)
    zone_out = {}
    for zone in mod.ZONE_ORDER:
        z = zones.get(zone)
        zone_out[zone] = None if z is None else {
            "name": mod.ZONE_SHORT[zone], "pct": round(z["pct"], 2), "ire": round(z["ire"], 1),
            "r": round(z["r"], 1), "g": round(z["g"], 1), "b": round(z["b"], 1),
            "diff_pct": round(z["diff"], 2), "cast": z["cast"]}
    return {
        "profile": profile_key, "profile_name": profile["name"],
        "detected_camera": ({"maker": detected[0], "suggested_profile": detected[1]}
                            if detected else None),
        "exposure": {"p50": round(exposure["p50"], 4), "p01": round(exposure["p01"], 4),
                     "ev_gray": None if exposure["ev_gray"] is None else round(exposure["ev_gray"], 2),
                     "ev_text": mod.format_ev(exposure["ev_gray"]),
                     "black_steps": round(exposure["black_steps"], 1),
                     "clip_hi_pct": round(exposure["clip_hi"], 2),
                     "clip_lo_pct": round(exposure["clip_lo"], 2)},
        "zones": zone_out,
        "verdicts": {"gray": gray_v[0], "black": black_v[0], "clip": clip_v[0]},
        "summary": summary[0],
    }


def resolve_profile(mod, profile_opt, detected, default="display"):
    key = profile_opt or "auto"
    if key == "auto":
        key = detected[1] if detected else default
    if key not in mod.PROFILES:
        raise CliError("未知 --profile：%s（可用 auto/%s）" % (key, "/".join(mod.DOMAIN_KEYS)), 2)
    return key


def analyze_image_file(mod, f, profile_opt):
    import numpy as np
    from PIL import Image
    detected = mod.detect_camera(os.path.basename(f))
    profile_key = resolve_profile(mod, profile_opt, detected)
    try:
        img = Image.open(f)
        img.load()
    except Exception as e:
        raise CliError("图片打不开（格式不支持或文件损坏）：%s" % e, 3)
    arr = np.asarray(img)
    if arr.ndim == 2:
        arr = np.stack([arr] * 3, axis=-1)
    if arr.shape[-1] > 3:
        arr = arr[:, :, :3]
    if arr.dtype == np.uint16:
        rgb = arr.astype(np.float64) / 65535.0
    elif arr.dtype == np.uint8:
        rgb = arr.astype(np.float64) / 255.0
    else:
        rgb = np.clip(arr.astype(np.float64), 0.0, 1.0)
    result = analyze_rgb(mod, rgb, profile_key, detected)
    result.update({"file": f, "size": [int(img.size[0]), int(img.size[1])], "mode": img.mode})
    return result


def cmd_analyze_batch(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--out", "--profile"}, {"--force", "--recursive"})
    if len(pos) != 1:
        raise CliError("用法：jdit analyze batch <目录> --out <报告.json|.xlsx>", 2)
    require_opts(opts, ["--out"])
    d = require_dir(pos[0], "静帧目录")
    out = prepare_out(opts["--out"], "--force" in flags)
    ext = os.path.splitext(out)[1].lower()
    if ext not in (".json", ".xlsx"):
        raise CliError("批量报告只支持 .json 或 .xlsx：%s" % out, 2)
    files = []
    if "--recursive" in flags:
        for dirpath, _dirnames, filenames in os.walk(d):
            for name in sorted(filenames):
                if os.path.splitext(name)[1].lower() in IMAGE_EXTS:
                    files.append(os.path.join(dirpath, name))
    else:
        for name in sorted(os.listdir(d)):
            full = os.path.join(d, name)
            if os.path.isfile(full) and os.path.splitext(name)[1].lower() in IMAGE_EXTS:
                files.append(full)
    if not files:
        raise CliError("目录里没有可分析的静帧（%s）：%s"
                       % ("/".join(sorted(IMAGE_EXTS)), d), 3)
    mod = load_analyzer_module()
    items, failed = [], []
    for f in files:
        try:
            items.append(analyze_image_file(mod, f, opts.get("--profile", "auto")))
        except CliError as e:
            failed.append({"file": f, "error": str(e)})
    report = {"dir": d, "images": len(files), "analyzed": len(items),
              "failed": failed, "items": items}
    if ext == ".json":
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
    else:
        rows = [["文件", "曲线", "中灰P50", "EV", "黑位步", "高光截断%", "暗部截断%", "结论"]]
        for it in items:
            e = it["exposure"]
            rows.append([os.path.basename(it["file"]), it["profile"], e["p50"], e["ev_text"],
                         e["black_steps"], e["clip_hi_pct"], e["clip_lo_pct"], it["summary"]])
        for bad in failed:
            rows.append([os.path.basename(bad["file"]), "", "", "", "", "", "",
                         "失败：" + bad["error"]])
        call_bridge("report-xlsx", {"rows": rows, "out": out, "sheet": "批量分析"})
    result = dict(report, out=out)
    human = "批量分析 %d 张，成功 %d，失败 %d。报告：%s" % (
        len(files), len(items), len(failed), out)
    for it in items:
        human += "\n  %s [%s] %s" % (os.path.basename(it["file"]), it["profile"], it["summary"])
    for bad in failed:
        human += "\n  失败 %s：%s" % (os.path.basename(bad["file"]), bad["error"])
    return emit("analyze batch", 1 if failed else 0, json_mode, result=result,
                error="有 %d 张图分析失败，清单见 result.failed" % len(failed) if failed else None,
                human=human)


def cmd_analyze_resolve_current(args, json_mode):
    opts, flags, pos = parse_opts(args, {"--profile"}, set())
    if pos:
        raise CliError("多余参数：%s" % " ".join(pos), 2)
    # 先找真实的达芬奇脚本模块（官方接口）；找不到明确报错，不用 stub 冒充。
    # import 前必须先设 RESOLVE_SCRIPT_LIB（Studio 优先），否则模块默认找普通版路径。
    # Find the real DaVinci scripting module (official API) first; if missing, error explicitly,
    # never pass off a stub. RESOLVE_SCRIPT_LIB must be set before import (Studio first), else the
    # module defaults to the free-edition path.
    if isinstance(sys.modules.get("DaVinciResolveScript"), _StubModule):
        del sys.modules["DaVinciResolveScript"]  # stub 不能冒充真实模块 / A stub must not pass as the real module.
    setup = setup_resolve_script_env()
    try:
        import DaVinciResolveScript  # noqa: F401
    except Exception as e:
        tried = "；".join("%s（%s）" % (p, "存在" if os.path.exists(p) else "不存在")
                           for p in setup["lib_candidates"])
        detail = str(e)
        if len(detail) > 160:
            detail = detail[:160] + "…"
        raise CliError("连不上达芬奇脚本接口。实际使用 RESOLVE_SCRIPT_LIB=%s（%s）；"
                       "候选库：%s；脚本模块目录：%s（%s）。原始错误：%s。"
                       "确认达芬奇已打开，或导出静帧后用 jdit analyze image。"
                       % (setup["lib"] or "未设置（候选都不存在）",
                          setup["lib_source"] or "无", tried, setup["modules"],
                          "存在" if os.path.isdir(setup["modules"]) else "不存在",
                          detail), 3)
    mod = load_analyzer_module()
    if isinstance(getattr(mod, "dvr", None), _StubModule):
        raise CliError("Analyzer 拿到的是达芬奇脚本 stub 而非真实模块，拒绝假成功。", 3)
    try:
        bridge = mod.ResolveBridge()
    except Exception as e:
        raise CliError("达芬奇未连接（未打开/无项目/无时间线）：%s。"
                       "打开达芬奇项目后重试，或导出静帧用 analyze image。" % e, 3)
    payload = bridge.get_thumbnail_payload()
    if not payload:
        raise CliError("抓不到达芬奇当前帧缩略图（播放头处可能无片段）", 3)
    raw, w, h = payload
    import numpy as np
    arr = np.frombuffer(raw, dtype=np.uint8)
    if arr.size < w * h * 3:
        raise CliError("达芬奇当前帧数据不完整（%d 字节，期望 %dx%dx3）" % (arr.size, w, h), 3)
    rgb = arr[:w * h * 3].reshape(h, w, 3).astype(np.float64) / 255.0
    clip_name = bridge.get_current_clip_name()
    detected = mod.detect_camera(clip_name or "")
    profile_key = resolve_profile(mod, opts.get("--profile", "display"), detected)
    result = analyze_rgb(mod, rgb, profile_key, detected)
    result.update({"source": "resolve-current", "clip_name": clip_name,
                   "timecode": bridge.get_playhead_tc(), "size": [int(w), int(h)]})
    human = "达芬奇当前帧 %s @ %s（%dx%d，%s）\n%s" % (
        clip_name or "?", result["timecode"] or "?", w, h,
        result["profile_name"], result["summary"])
    return emit("analyze resolve-current", 0, json_mode, result=result, human=human)


# ---------------- 入口 ----------------
# entry point

USAGE = """J-DIT CLI %s（P2）
用法：jdit <命令> [参数] [--json]
命令：doctor / capabilities / schema <命令> / changelog [--latest] / skill export / mcp serve
      project init|open|status|list|show / day create|list|show / jobs list|status|cancel
      sheets inspect / map save|list|show / merge / check / check-params / export silverstack|ok-list|drylab
      material build / append / search / stats / export
      verify compare / scan / hash / mhl create|parse|check / report
      analyze profiles / image / batch / resolve-current
      backup create / restore / list
      rename plan / rename apply / rename undo / rename history
详细：jdit capabilities
语言：--lang zh|en（默认 zh，环境变量 JDIT_LANG 可设，--lang 优先）""" % VERSION

USAGE_EN = """J-DIT CLI %s (P2)
Usage: jdit <command> [options] [--json] [--lang zh|en]
Commands: doctor / capabilities / schema <command> / changelog [--latest] / skill export / mcp serve
      project init|open|status|list|show / day create|list|show / jobs list|status|cancel
      sheets inspect / map save|list|show / merge / check / check-params / export silverstack|ok-list|drylab
      material build / append / search / stats / export
      verify compare / scan / hash / mhl create|parse|check / report
      analyze profiles / image / batch / resolve-current
      backup create / restore / list
      rename plan / rename apply / rename undo / rename history
Details: jdit capabilities
Language: --lang zh|en (default zh; env JDIT_LANG also works, --lang wins)""" % VERSION


def usage_text():
    return USAGE_EN if LANG == "en" else USAGE


def _main_inner(argv):
    global LANG
    LANG, argv = extract_lang(argv)
    os.environ["JDIT_LANG"] = LANG
    json_mode = "--json" in argv
    args = [a for a in argv if a != "--json"]
    command = " ".join(args[:3]) if args else ""
    try:
        if not args or args[0] in ("-h", "--help", "help"):
            print(usage_text())
            return 0 if args else 2
        if args[0] in ("--version", "-V", "version"):
            return emit("--version", 0, json_mode, result={"version": VERSION},
                        human="jdit %s (P2)" % VERSION)
        if args[:2] == ["mcp", "serve"]:
            return cmd_mcp_serve(args[2:])
        if args[0] == "doctor" and len(args) == 1:
            return cmd_doctor(json_mode)
        if args[0] == "capabilities" and len(args) == 1:
            return cmd_capabilities(json_mode)
        if args[0] == "changelog":
            return cmd_changelog(args[1:], json_mode)
        if args[0] == "schema":
            return cmd_schema(args[1:], json_mode)
        if args[:2] == ["sheets", "inspect"]:
            return cmd_sheets_inspect(args[2:], json_mode)
        if args[:3] == ["sheets", "map", "save"]:
            return cmd_sheets_map_save(args[3:], json_mode)
        if args[:3] == ["sheets", "map", "list"]:
            return cmd_sheets_map_list(args[3:], json_mode)
        if args[:3] == ["sheets", "map", "show"]:
            return cmd_sheets_map_show(args[3:], json_mode)
        if args[:2] == ["sheets", "check-params"]:
            return cmd_sheets_check_params(args[2:], json_mode)
        if args[:2] == ["sheets", "check"]:
            return cmd_sheets_check(args[2:], json_mode)
        if args[:3] == ["sheets", "export", "ok-list"]:
            return cmd_sheets_export_ok_list(args[3:], json_mode)
        if args[:3] == ["sheets", "export", "drylab"]:
            return cmd_sheets_export_drylab(args[3:], json_mode)
        if args[:2] == ["sheets", "merge"]:
            return cmd_sheets_merge(args[2:], json_mode)
        if args[:3] == ["sheets", "export", "silverstack"]:
            return cmd_sheets_export_silverstack(args[3:], json_mode)
        if args[:2] == ["material", "build"]:
            return cmd_material_build(args[2:], json_mode)
        if args[:2] == ["material", "append"]:
            return cmd_material_append(args[2:], json_mode)
        if args[:2] == ["material", "search"]:
            return cmd_material_search(args[2:], json_mode)
        if args[:2] == ["material", "stats"]:
            return cmd_material_stats(args[2:], json_mode)
        if args[:2] == ["material", "export"]:
            return cmd_material_export(args[2:], json_mode)
        if args[:2] == ["verify", "compare"]:
            return cmd_verify_compare(args[2:], json_mode)
        if args[:2] == ["verify", "scan"]:
            return cmd_verify_scan(args[2:], json_mode)
        if args[:2] == ["verify", "hash"]:
            return cmd_verify_hash(args[2:], json_mode)
        if args[:3] == ["verify", "mhl", "create"]:
            return cmd_verify_mhl_create(args[3:], json_mode)
        if args[:3] == ["verify", "mhl", "parse"]:
            return cmd_verify_mhl_parse(args[3:], json_mode)
        if args[:3] == ["verify", "mhl", "check"]:
            return cmd_verify_mhl_check(args[3:], json_mode)
        if args[:2] == ["verify", "report"]:
            return cmd_verify_report(args[2:], json_mode)
        if args[:2] == ["analyze", "profiles"]:
            return cmd_analyze_profiles(args[2:], json_mode)
        if args[:2] == ["analyze", "image"]:
            return cmd_analyze_image(args[2:], json_mode)
        if args[:2] == ["backup", "create"]:
            return cmd_backup_create(args[2:], json_mode)
        if args[:2] == ["backup", "restore"]:
            return cmd_backup_restore(args[2:], json_mode)
        if args[:2] == ["backup", "list"]:
            return cmd_backup_list(args[2:], json_mode)
        if args[:2] == ["rename", "plan"]:
            return cmd_rename_plan(args[2:], json_mode)
        if args[:2] == ["rename", "apply"]:
            return cmd_rename_apply(args[2:], json_mode)
        if args[:2] == ["rename", "undo"]:
            return cmd_rename_undo(args[2:], json_mode)
        if args[:2] == ["rename", "history"]:
            return cmd_rename_history(args[2:], json_mode)
        if args[:2] == ["skill", "export"]:
            return cmd_skill_export(args[2:], json_mode)
        if args[:2] == ["project", "init"]:
            return cmd_project_init(args[2:], json_mode)
        if args[:2] == ["project", "open"]:
            return cmd_project_open(args[2:], json_mode)
        if args[:2] == ["project", "status"]:
            return cmd_project_status(args[2:], json_mode)
        if args[:2] == ["project", "show"]:
            return cmd_project_status(args[2:], json_mode, command="project show")
        if args[:2] == ["project", "list"]:
            return cmd_project_list(args[2:], json_mode)
        if args[:2] == ["day", "create"]:
            return cmd_day_create(args[2:], json_mode)
        if args[:2] == ["day", "list"]:
            return cmd_day_list(args[2:], json_mode)
        if args[:2] == ["day", "show"]:
            return cmd_day_show(args[2:], json_mode)
        if args[:2] == ["jobs", "list"]:
            return cmd_jobs_list(args[2:], json_mode)
        if args[:2] == ["jobs", "status"]:
            return cmd_jobs_status(args[2:], json_mode)
        if args[:2] == ["jobs", "cancel"]:
            return cmd_jobs_cancel(args[2:], json_mode)
        if args[:2] == ["analyze", "batch"]:
            return cmd_analyze_batch(args[2:], json_mode)
        if args[:2] == ["analyze", "resolve-current"]:
            return cmd_analyze_resolve_current(args[2:], json_mode)
        raise CliError(msg("unknown_command", name=" ".join(args), usage=usage_text()), 2)
    except CliError as e:
        # 命令名取已识别的最长前缀，便于 Agent 对号
        # Command name = longest recognized prefix, so agents can match it.
        known = [c["name"] for c in COMMANDS if command.startswith(c["name"])]
        name = max(known, key=len) if known else (args[0] if args else "")
        return emit(name, e.code, json_mode, error=str(e))


def main(argv):
    global LANG
    try:
        LANG, argv = extract_lang(argv)
    except ValueError as e:
        return emit("", 2, "--json" in argv, error=str(e))
    os.environ["JDIT_LANG"] = LANG
    # 每条命令留任务记录（mcp serve 是长驻服务进程，exec 后不返回，不记录）
    # Record a job per command (mcp serve is a long-lived server that never returns after exec;
    # not recorded).
    args = [a for a in argv if a != "--json"]
    if args[:2] == ["mcp", "serve"] or not args or args[0] in ("-h", "--help", "help"):
        return _main_inner(argv)
    command = " ".join(args[:3])
    known = [c["name"] for c in COMMANDS if command.startswith(c["name"])]
    name = max(known, key=len) if known else args[0]
    job_id = job_start(name, argv)
    try:
        code = _main_inner(argv)
    except BaseException:
        job_finish(job_id, 1)
        raise
    job_finish(job_id, code)
    return code


if __name__ == "__main__":
    try:
        import signal
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    except Exception:
        pass
    sys.exit(main(sys.argv[1:]))
