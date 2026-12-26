#!/usr/bin/env python3
"""项目/日期包导出导入纯逻辑 + 删除残留修复的静态回归。
Project/day-package export-import pure logic + deletion-residue fix static regression.
"""
import pathlib, re, subprocess, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
html = (ROOT / 'workbench' / 'J-DIT_Workbench.html').read_text(encoding='utf-8')

m = re.search(r'// __JDIT_PACKAGE_LOGIC_START__([\s\S]*?)// __JDIT_PACKAGE_LOGIC_END__', html)
assert m, 'package logic markers missing'
logic = m.group(1)

node_test = logic + r'''
const assert = require('assert');
const proj = {id:'p1', name:'测试片', folders:[{id:'f1', name:'2026-12-20'},{id:'f2', name:'2026-12-21'}]};
const data = {
  f1:{scriptRecords:[{filename:'A001C001'}], cameraRecords:[{filename:'A001C001'}], mergedRecords:[{filename:'A001C001'}]},
  f2:{scriptRecords:[], cameraRecords:[], mergedRecords:[]},
  orphan:{scriptRecords:[{filename:'X'}], cameraRecords:[], mergedRecords:[]}
};
const pkg = buildProjectPackage(proj, data, '2026-12-20T00:00:00Z');
assert.strictEqual(pkg.format, 'jdit-project');
assert.strictEqual(pkg.version, 1);
assert.strictEqual(pkg.project.days.length, 2);
assert.strictEqual(packageRecordTotal(pkg.project.days), 3);
assert.ok(!JSON.stringify(pkg).includes('orphan'), 'orphan data must not leak into project package');
const parsed = parseProjectPackage(JSON.parse(JSON.stringify(pkg)));
assert.strictEqual(parsed.kind, 'project');
assert.strictEqual(parsed.projectName, '测试片');
assert.strictEqual(parsed.days[0].records.scriptRecords[0].filename, 'A001C001');

const dayPkg = buildDayPackage(proj, proj.folders[0], data.f1, '2026-12-20T00:00:00Z');
assert.strictEqual(dayPkg.format, 'jdit-day');
const parsedDay = parseProjectPackage(dayPkg);
assert.strictEqual(parsedDay.kind, 'day');
assert.strictEqual(parsedDay.days.length, 1);

assert.strictEqual(uniquePackageName('测试片', []), '测试片');
assert.strictEqual(uniquePackageName('测试片', ['测试片']), '测试片（导入）');
assert.strictEqual(uniquePackageName('测试片', ['测试片', '测试片（导入）']), '测试片（导入）2');
assert.strictEqual(uniquePackageName('2026-12-20', ['2026-12-20']), '2026-12-20（导入）');

assert.throws(() => parseProjectPackage({format:'nope'}), /无法识别/);
assert.throws(() => parseProjectPackage({format:'jdit-project', project:{name:'x', days:[{name:'d', records:{scriptRecords:[]}}]}}), /不是数组/);
assert.throws(() => parseProjectPackage(null), /不是 J-DIT/);
console.log('package logic ok');
'''
with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, encoding='utf-8') as f:
    f.write(node_test)
    tmp = f.name
subprocess.run(['node', tmp], check=True)

# 删除残留修复静态断言：先取 proj 再 splice；deleteFolder 清 folderData；初始化 sanitize
# Deletion-residue fix static asserts: grab proj before splice; deleteFolder clears folderData;
# init sanitizes.
assert 'const proj = projects[idx];' in html
assert html.index('const proj = projects[idx];') < html.index('projects.splice(idx, 1);')
assert 'delete folderData[fid];' in html
assert 'sanitizeProjectState()' in html
assert '未归属数据恢复（删除残留）' in html
# 层级：新建项目不再自动建默认文件夹；canImport 要求选中有效日期文件夹
# Hierarchy: new projects no longer auto-create a default folder; canImport requires a valid day
# folder selected.
assert "name: '默认文件夹 Default'" not in html
assert 'return !!(currentFolderId && findFolderOwner(currentFolderId));' in html
# 导出导入入口
# Export/import entries
for token in ('exportProjectPackage', 'exportDayPackage', 'importProjectPackage',
              '.jdit-project.json', '.jdit-day.json', '导入项目/日期包'):
    assert token in html, token
print('PROJECT PACKAGE TESTS PASSED')
