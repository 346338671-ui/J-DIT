#!/usr/bin/env python3
"""Workbench 界面入口静态审计：防「点了没反应」回退。

- 所有 on* 处理器调用的函数必须有定义
- 所有 getElementById('...') 引用的 id 必须存在（静态或动态创建）
- 隐藏 file input 必须带 onchange
- 初始化必须填充导入/清除下拉（2026-12-20 导入/清除点开是空的根因）
- 批量编辑/导出面板首次点击必须能打开（toggle 不能拿 '' 当可见）
Workbench UI entry static audit: guard against 'clicked, nothing happened' regressions. Every
on* handler's function must be defined; every getElementById('...') id must exist (static or
dynamically created); hidden file inputs must carry onchange; init must populate import/clear
dropdowns (root cause of empty import/clear menus, 2026-12-20); batch-edit/export panels must
open on first click (toggle must not treat '' as visible).
"""
import collections
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
html = (ROOT / 'workbench' / 'J-DIT_Workbench.html').read_text(encoding='utf-8')

defined = set(re.findall(r'function\s+([A-Za-z_$][\w$]*)\s*\(', html))
defined |= set(re.findall(r'(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:function|\()', html))
defined |= set(re.findall(r'window\.([A-Za-z_$][\w$]*)\s*=', html))

handlers = re.findall(
    r'\bon(?:click|change|input|contextmenu|keydown|keyup|mousedown|mouseup|dblclick|submit|focus|blur)="([^"]*)"',
    html)
assert handlers, 'no inline handlers found - audit is broken'
builtins = {'if', 'for', 'while', 'return', 'confirm', 'prompt', 'alert',
            'parseInt', 'parseFloat', 'String', 'Number', 'Boolean'}
called = collections.Counter()
for h in handlers:
    for m in re.finditer(r'(?<![\w$.])([A-Za-z_$][\w$]*)\s*\(', h):
        called[m.group(1)] += 1
missing_fns = {k: v for k, v in called.items() if k not in defined and k not in builtins}
assert not missing_fns, f'handlers call undefined functions: {missing_fns}'

ids = set(re.findall(r'\bid="([^"${}]+)"', html))
ids |= set(re.findall(r"\.id\s*=\s*'([^']+)'", html))
ids |= set(re.findall(r'\bid=\\"([^"\\]+)\\"', html))
refs = collections.Counter(re.findall(r"getElementById\('([^']+)'\)", html))
refs += collections.Counter(re.findall(r'getElementById\("([^"]+)"\)', html))
missing_ids = {k: v for k, v in refs.items() if k not in ids and '${' not in k}
assert not missing_ids, f'getElementById references missing ids: {missing_ids}'

qs = set(re.findall(r"querySelector(?:All)?\('#([\w-]+)'\)", html))
assert not (qs - ids), f'querySelector references missing ids: {qs - ids}'

file_inputs = re.findall(r'<input type="file"[^>]*>', html)
assert file_inputs, 'no file inputs found - audit is broken'
for tag in file_inputs:
    assert 'onchange=' in tag, f'file input without onchange (选了文件没反应): {tag}'

# 初始化段必须填充工具栏下拉并刷新导出按钮状态
# Init section must populate toolbar dropdowns and refresh export-button state.
init = html.split('// ============ 初始化 ============', 1)[1].split('// 检查是否可以导入', 1)[0]
assert 'updateToolbarMenusForCurrentModule()' in init, \
    'init must populate import/clear dropdowns, else first open shows empty menu'
assert 'updateExportBtnState()' in init, 'init must refresh export button state'

# toggle 首次点击：面板靠 CSS display:none 隐藏，style.display 初始为 ''，不能当可见
# Toggle first click: panels hide via CSS display:none with style.display initially ''; that is
# not visible.
assert "panel.style.display === 'flex' ? 'none' : 'flex'" in html, \
    'toggleBatchEdit must treat only flex as visible (first click opens)'
assert "const isVisible = panel.style.display === 'block';" in html, \
    'toggleExportPanel must treat only block as visible (first click opens)'

# 导入子项先查层级再开文件选择器，拦截提示立刻可见
# Import subitems check hierarchy before opening the file picker; blocking hints visible
# immediately.
assert "guardImportFile('scriptFile')" in html
assert "guardImportFile('cameraFile')" in html
assert "guardImportFile('miToolbarFileInput')" in html

# 面板拖拽：左右栏最小宽度 + 右栏手柄在左边缘 + 拖拽钳制保中间区
# Panel dragging: left/right min widths + right handle on its left edge + drag clamping preserves
# the center.
assert '#leftPanel { width: 240px; min-width: 190px; max-width: 420px;' in html
assert '#rightPanel { width: 320px; min-width: 240px; max-width: 520px;' in html
assert '#miLeftPanel { width: 240px; min-width: 190px; max-width: 420px;' in html
assert '#miRightPanel { width: 320px; min-width: 240px; max-width: 520px;' in html
assert '#rightPanel .panel-drag-handle, #miRightPanel .panel-drag-handle { left: 0; right: auto; }' in html
assert 'function clampPanelWidth(' in html and 'initOnePanelDrag(' in html
assert 'Math.max(120, Math.min(500, e.clientX))' not in html, 'old drag clamp let left panel crush to 120px'

# 详情残留：updateUI/renderMiResults 必须同步详情（切空文件夹/清除/删除后不残留）
# Detail residue: updateUI/renderMiResults must sync detail (no residue after switching to empty
# folder / clear / delete).
update_ui = html.split('function updateUI() {', 1)[1].split('function formatOkNg', 1)[0]
assert update_ui.count('updateDetailPanel()') >= 2, 'updateUI empty+normal paths must sync detail'
render_mi = html.split('function renderMiResults() {', 1)[1].split('let miSort', 1)[0]
assert render_mi.count('updateMiDetail()') >= 2, 'renderMiResults empty+normal paths must sync mi detail'


# 折叠后展开按钮：width:0 时按钮定位必须翻朝窗口内侧（否则被推出屏幕点不回来），且整栏内容收干净
# Expand button after collapse: at width:0 it must flip to face inside the window (else pushed
# off-screen, unclickable), and the whole column's content must tuck away cleanly.
assert '#leftPanel.collapsed .panel-collapse-btn, #miLeftPanel.collapsed .panel-collapse-btn { right: auto; left: 0;' in html, \
    'collapsed left panels must pin expand button to left edge inside viewport'
assert '#rightPanel.collapsed .panel-collapse-btn, #miRightPanel.collapsed .panel-collapse-btn { left: auto !important; right: 0 !important;' in html, \
    'collapsed right panels must pin expand button to right edge (inline left:0 must be overridden)'
assert '.collapsed > *:not(.panel-collapse-btn)' in html, \
    'collapsed panel must hide all content except expand button (no residual status text)'
for btn in ('leftCollapseBtn', 'rightCollapseBtn', 'miLeftCollapseBtn', 'miRightCollapseBtn'):
    assert f'id="{btn}"' in html, f'missing collapse button {btn}'


# 菜单/按钮质感（2026-12-21）：令牌、按下态、毛玻璃菜单、胶囊 tab、减弱动效、菜单键盘
# Menu/button finish (2026-12-21): tokens, pressed states, frosted-glass menus, capsule tabs,
# reduced motion, menu keyboard.
for token in ('--accent:', '--glass:', '--hairline:', '--r-menu:'):
    assert token in html, f'missing design token {token}'
assert '.btn:active' in html and 'scale(0.97)' in html, 'buttons need pointer-down press feedback'
assert 'backdrop-filter: blur(20px)' in html, 'menus need glass material'
assert 'jdit-menu-in 170ms' in html, 'menu open animation missing'
assert '.module-tab.active' in html and 'border-radius: 999px' in html, 'module tabs must be capsule segmented control'
assert 'prefers-reduced-motion' in html, 'must respect reduced motion'
assert "e.key !== 'ArrowDown'" in html, 'menu keyboard navigation missing'
assert 'class="btn btn-primary" id="exportBtn"' in html, 'export is the primary action'

# 菜单可读性（2026-12-21 Jamie 截图：导入菜单被 tab/项目栏盖住、文字透出）
# Menu readability (2026-12-21, Jamie screenshot: import menu covered by tab/project bar, text
# showing through)
assert '--glass: rgba(40,40,48,0.94)' in html, 'menu glass must be opaque enough that text below does not show through'
assert '--z-toolbar: 900' in html and '--z-context: 1200' in html and '--z-dialog: 2000' in html and '--z-toast: 3000' in html, \
    'layer order tokens missing: batch < toolbar/menu < context < dialog < toast'
assert '.toolbar { position: relative; z-index: var(--z-toolbar); }' in html, \
    'toolbar backdrop-filter creates stacking context; toolbar itself needs z-index or dropdown is covered by tabs/panels'
assert '.module-tabs { position: relative; z-index: 1;' in html, 'module tabs must stay below toolbar dropdown'
assert 'z-index: var(--z-context);' in html, 'dropdown/context menus must use context layer token'
assert 'z-index: 9999' not in html, 'no stray topmost z-index above toast layer'

# 菜单可读性（2026-12-21 Jamie 截图：导入菜单被 tab/项目栏盖住、文字透出）
# Menu readability (2026-12-21, Jamie screenshot: import menu covered by tab/project bar, text
# showing through)
assert '--glass: rgba(40,40,48,0.94)' in html, 'menu glass must be opaque enough that text below does not show through'
assert '--z-toolbar: 900' in html and '--z-context: 1200' in html and '--z-dialog: 2000' in html and '--z-toast: 3000' in html, \
    'layer order tokens missing: batch < toolbar/menu < context < dialog < toast'
assert '.toolbar { position: relative; z-index: var(--z-toolbar); }' in html, \
    'toolbar backdrop-filter creates stacking context; toolbar itself needs z-index or dropdown is covered by tabs/panels'
assert '.module-tabs { position: relative; z-index: 1;' in html, 'module tabs must stay below toolbar dropdown'
assert 'z-index: var(--z-context);' in html, 'dropdown/context menus must use context layer token'
assert 'z-index: 9999' not in html, 'no stray topmost z-index above toast layer'

# 成绩颜色定版（2026-12-21 Jamie）：NG 红 / OK·KP 绿 / KEEP 黄，组合双色拼接
# Grade colors settled (2026-12-21, Jamie): NG red / OK-KP green / KEEP yellow, combos split
# two-tone.
assert '--keep:' in html and '.label-red { background: var(--rec' in html
assert '.label-green { background: var(--ok' in html
assert '.label-yellow { background: var(--keep' in html
assert 'function gradeBadge(val)' in html and 'label-badge-combo' in html
assert "tokens[0] === 'NG' ? 'label-red' : (tokens[0] === 'KEEP' ? 'label-yellow' : 'label-green')" in html, \
    'KP must be green like OK, KEEP yellow, NG red'
assert 'seg-ng' in html and 'seg-ok' in html and 'seg-keep' in html, 'combo grades need split-color segments'


# 显示设置缩放（2026-12-21 Jamie 录屏：右下角拖拽动画奇怪+边框太弱）
# Display-settings scaling (2026-12-21, Jamie recording: odd bottom-right drag animation + border
# too weak)
assert 'resize: vertical' not in html.split('#displaySettingsPanel {')[1].split('}')[0], \
    'native CSS resize only stretches height and repaints glass with ghosting; use custom grip'
assert 'id="displaySettingsResizeHandle"' in html and '.resize-handle { display: none; }' not in html, \
    'resize grip must exist and be visible'
assert '.panel-dragging' in html and 'backdrop-filter: none !important' in html and 'transition: none !important' in html, \
    'dragging must disable glass/transitions for 1:1 tracking without ghosting'
assert 'setPointerCapture' in html and "beginDrag(e, 'resize')" in html, 'resize must use Pointer Events with capture'
assert '--panel-border: rgba(255,255,255,0.24)' in html, 'floating panels need a clearer border token'
assert 'border: 1px solid var(--panel-border)' in html, 'dialog/export/display panels must use panel border'

print(f'WORKBENCH STATIC AUDIT PASSED handlers={len(handlers)} '
      f'called_fns={len(called)} ids={len(ids)} id_refs={len(refs)} '
      f'file_inputs={len(file_inputs)}')

# Dribbble 前三组合（2026-12-21 Jamie 拍板）：菜单内嵌行/键帽、详情分组、浮层近黑、胶囊蓝选中
# Dribbble top-three combo (2026-12-21, Jamie's call): in-menu rows/keycaps, grouped detail,
# near-black overlays, capsule-blue selection.
html2 = (ROOT / 'workbench' / 'J-DIT_Workbench.html').read_text(encoding='utf-8')
assert '.menu-keycap {' in html2 and 'inset 0 1px 0 rgba(255,255,255,0.22)' in html2, 'keycap needs top highlight + bottom shadow'
assert 'min-height: 32px; padding: 5px 10px' in html2, 'menu rows compact but keep 32px hit area'
assert '--glass: rgba(40,40,48,0.94)' in html2, 'menu glass opacity must not regress below 94%'
assert '.detail-section {' in html2 and 'border-radius: 12px; padding: 10px 12px 6px' in html2, 'detail must be grouped inset panels'
assert 'background: rgba(24,24,29,0.95)' in html2, 'floating panels near-black glass'
assert '.module-track {' in html2 and 'class="module-track"' in html2, 'module segmented track missing'
assert '.module-tab.active {\n            background: var(--accent)' in html2, 'selected segment must be blue filled'
assert html2.count('menu-keycap">Esc') == 2, 'Esc keycap only where Esc really closes (export/display)'
print('DRIBBBLE COMBO AUDIT PASSED')

# 分隔条拖拽（2026-12-21 Jamie 录屏：校验左栏与比对结果之间拖不动——原先根本没手柄、宽度写死）
# Divider dragging (2026-12-21, Jamie recording: divider between verify left column and compare
# results would not drag - no handle existed, width was hardcoded)
html3 = (ROOT / 'workbench' / 'J-DIT_Workbench.html').read_text(encoding='utf-8')
assert 'id="dvDragHandle"' in html3 and 'id="dvLeftPanel"' in html3, 'verify module needs a drag handle on its left panel'
assert ".dv-left { width: 340px; min-width: 240px; max-width: 560px; position: relative;" in html3, \
    'dv-left must be positioning context with min/max width for dragging'
assert "{ min: 240, hardMax: 560, centerMin: 360 }" in html3, 'dv drag clamp: left >=240, results keep >=360'
for hid in ('leftDragHandle', 'rightDragHandle', 'miLeftDragHandle', 'miRightDragHandle', 'dvDragHandle'):
    assert f'id="{hid}"' in html3, f'missing drag handle {hid}'
assert '.panel-drag-handle { position: absolute; top: 0; right: 0; width: 10px;' in html3, \
    'drag hit area must be >=8px (10px), not the old 6px sliver'
assert '.panel-drag-handle:hover::after, .panel-drag-handle.dragging::after { background: #0a84ff; }' in html3, \
    'divider must highlight on hover/drag so it reads as draggable'
assert "handle.addEventListener('pointerdown'" in html3 and 'handle.setPointerCapture(e.pointerId)' in html3, \
    'panel drag must use Pointer Events with capture for 1:1 tracking'
assert "panel.classList.add('panel-dragging')" in html3, 'dragging must disable glass/transitions (no ghosting)'
assert '.dv-left .panel-drag-handle { display: none; }' in html3, 'narrow stacked layout must hide dv divider'
print('DIVIDER DRAG AUDIT PASSED')
