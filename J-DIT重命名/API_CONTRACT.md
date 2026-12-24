# J-DIT重命名 v1 优化 — 内部接口契约（Lead 制定，禁止单方改动）

目标：**用户可见的功能与界面布局完全不变**，只修稳定性隐患 + 打磨交互细节。

## 1. 文件与角色

| 路径 | 所有者 | 说明 |
|---|---|---|
| `J-DIT重命名.py` | lead | 唯一入口，单文件应用；必须保持可直接 `python3 J-DIT重命名.py` 运行 |
| `original/批量重命名.v0.py` | 只读 | 用户原始版本，作为行为基准 |
| `tests/**` | verifier | 差分测试 + 回归测试 |
| `J-DIT重命名.spec`, `scripts/**` | packager | 打包配置与构建脚本 |
| `dist/**`, `build/**` | packager | 构建产物 |
| `reports/**` | reviewer | 基线行为清单与评审报告 |

任何人不得修改他人作用域内的文件。**桌面上的原始项目目录对本会话只读**，最终由 lead 统一同步（需用户授权），不要尝试写入。

## 2. 必须保持不变的对外行为

1. 窗口标题「J-DIT重命名」，初始 760x680，苹果设计风格界面（分组卡片、玻璃胶囊按钮）。
2. 规则语义（v0 的 `_generate_new_name` 逐字符一致）：
   - 前缀/后缀/插入文字/替换文字/位置替换，文本一律先 `.strip()`，空串表示不启用。
   - `{n}` 只在「启用计数」勾选**且**对应「应用计数」勾选时被替换为当前计数。
     （v0 的总开关只负责灰化勾选框、不参与 `{n}` 判定，取消勾选后预览编号不变；用户 2026-10-25 19:46
     反馈这是缺陷，v1.1.1 起改为真正的总开关，见 §6-27。）
   - 插入：取 `name.find(insert_target)` 第一处；「之前」插到该处前，「之后」插到该处后。
   - 替换：`str.replace` 全部替换，`replace_new` 空串即删除。
   - 位置替换：`pos_start`/`pos_end` 用 `int()` 解析，`ps = start-1, pe = end`；`pe > ps` 时删掉 `[ps, pe)`，否则在 `ps` 处插入；解析失败则整条规则跳过（v0 的 `except ValueError: pass`）。
   - 第一个参数是**含扩展名**的完整文件名，`os.path.splitext` 拆分，扩展名永远拼回末尾。
   - 计数从「起始数字」开始，**每处理一个文件 +1，文件名未变化的也 +1**。
3. 预览表两列「原文件名 / 新文件名」，红字标记冲突（tag 名 `conflict`，前景色 `#ff3b30`）。
4. 导入：macOS 原生 NSOpenPanel，可多选文件与文件夹，文件夹内按 `sorted(os.listdir)` 取普通文件。
5. 撤销：LIFO 栈，最多 50 组，⌘Z。
6. 底部按钮：「执行重命名」「撤销上一步 (⌘Z)」。
7. 快捷键 ⌘Q 退出、⌘M/⌘H 最小化。

## 3. v1 新增的内部结构（纯逻辑，可在无 GUI 下 import）

模块导入时**不得创建 Tk 根窗口**；GUI 仅在 `main()` 中建立。测试通过 `import J-DIT重命名`（文件名含连字符，实际用 importlib 加载） 使用下列接口。

```python
from dataclasses import dataclass

@dataclass(frozen=True)
class NamingRule:
    prefix: str = ""
    suffix: str = ""
    insert_text: str = ""
    insert_target: str = ""
    insert_after: bool = False          # False=之前, True=之后
    replace_old: str = ""
    replace_new: str = ""
    pos_start: str = "1"
    pos_end: str = "1"
    pos_text: str = ""
    count_prefix: bool = False
    count_suffix: bool = False
    count_insert: bool = False
    count_replace: bool = False
    count_pos: bool = False

def generate_new_name(filename: str, counter: int, rule: NamingRule) -> str: ...

def parse_counter(raw: str) -> int:
    """v0 为 int(raw.strip() or '1')；非法输入 v0 会抛 ValueError。
    v1 非法/空 → 1，不抛异常。"""

def validate_target_name(name: str) -> str | None:
    """返回中文错误描述或 None。禁止 '/'、NUL、':'（HFS 兼容）。"""

@dataclass(frozen=True)
class FileEntry:
    directory: str      # 绝对目录
    name: str           # 文件名

@dataclass(frozen=True)
class PlannedRename:
    src: str            # 绝对旧路径
    dst: str            # 绝对新路径
    src_name: str
    dst_name: str

@dataclass(frozen=True)
class Conflict:
    entry: FileEntry
    new_name: str
    reason: str         # "dup_target" | "exists_on_disk" | "invalid_name"

def generate_preview(entries, rule, count_start) -> list[tuple[str, str, str | None]]
    """返回 [(old_name, new_name, conflict_reason_or_None)]，长度 == len(entries)。"""

def plan_renames(entries, rule, count_start) -> tuple[list[PlannedRename], list[Conflict]]
    """规划全部改名；未变化的文件不进入 PlannedRename。"""

def execute_renames(planned) -> list[tuple[str, str]]
    """两阶段执行：src→临时名 全部完成后，再 临时名→dst。
    任一步失败则把已改的全部回滚（恢复原名）并抛出 RenameError。
    返回实际完成的 [(old_abs, new_abs)] 用于撤销栈。"""
```

## 4. 相对 v0 的「有意的行为改进」（评审时不算功能变更）

| # | v0 表现 | v1 表现 | 性质 |
|---|---|---|---|
| 1 | `a.txt`→`A.txt` 被「文件已存在」误拒 | 允许（两阶段临时名），磁盘上真有同名他人文件仍拒绝 | 修 bug |
| 2 | 批量改名中途失败，前面的已改且未入撤销栈 | 全部回滚，报错，不留半成品 | 修 bug |
| 3 | 「起始数字」输入非数字 → 预览静默失效（异常打到不可见 stderr） | 按 1 处理，状态栏给出提示 | 修 bug |
| 4 | 目标名含 `/`、`:` → 执行时异常中断 | 执行前统一校验并用中文报错 | 修 bug |
| 5 | 同批内目标名重复必定先改坏再报错 | 执行前全部检出，冲突清单尽量列全（上限见 §6-26），一个文件都不改 | 修 bug |
| 6 | 一次导入多个目录时只用一个 `base_dir`，可能改错文件 | 每个文件记录自己的目录，各自目录内改名 | 修 bug |
| 7 | 每次按键全量 delete+insert 预览，滚动位置跳回顶部 | 80ms 防抖；行数不变时原地更新，保留滚动/选中 | 体验 |
| 8 | 预览固定只显示 300 行且无提示 | 仍最多 300 行，但状态栏标注「预览前 300/共 N」；冲突统计基于全部文件 | 体验 |
| 9 | ~~列宽固定 325，窗口放大后留白~~（**前提有误**：实测 v0 的 ttk.Treeview 列本就随窗口自动平分、手动拖列宽也生效） | 保持 ttk 原生 stretch 行为，v1 只让 Canvas 分割线跟随第一列右边界，做到与 v0 逐像素一致（初见版曾显式改列宽，导致分割线偏左 2px 且拖拽被重置，已回退） | 体验 |
| 10 | 标题字体硬编码 "SF Pro Text"，缺失时丢粗体 | 基于 TkDefaultFont 复制并加粗，跨机器稳定 | 体验 |
| 11 | 无最小窗口尺寸 | `minsize(680, 560)` | 体验 |
| 12 | 撤销时目标不存在直接静默跳过 | 汇报「已恢复 X 个，跳过 Y 个」 | 体验 |
| 13 | 状态栏只有「已导入 N 个文件」 | 增加冲突数量 / 预览截断 / 起始数字非法提示 | 体验 |
| 14 | NSOpenPanel 在工作线程里跑（AppKit 非线程安全） | 面板在主线程 runModal，目录扫描放后台线程 | 稳定性 |
| 15 | ⌘Z/⌘Q/⌘M 之外无快捷键 | 增加 ⌘O 导入、⌘R 执行、Esc 无操作 | 体验 |

## 5. 验收命令

```bash
/opt/homebrew/bin/python3.14 -m pytest tests -q   # 或 tests 里自带的 unittest 入口
/Library/Frameworks/Python.framework/Versions/3.10/bin/python3 tests/run_all.py
```
（测试必须能在**无 GUI 交互**下跑；允许创建隐藏 Tk 根窗口做控件级冒烟测试，跑完销毁。）

## 6. v1 最终实现补充（lead 已落地，2026-10-25）

源码：`J-DIT重命名.py`（单文件，导入时**不**创建 Tk 根窗口）。文件名含中文，测试请用
`importlib.util.spec_from_file_location("bnr", ".../J-DIT重命名.py")` 加载。

第 3 节之外额外公开的符号：

```python
MAX_PREVIEW_ROWS = 300
MAX_UNDO_BATCHES = 50
PREVIEW_DEBOUNCE_MS = 80
TEMP_PREFIX = ".~bnr_tmp_"
CONFLICT_TAG = "conflict"
CONFLICT_COLOR = "#ff3b30"

def counter_is_valid(raw: str) -> bool        # 空 = 合法（等价 1）
def create_app(root=None) -> App              # 传 None 时自行 tk.Tk()
class RenameError(Exception): rollback_errors: list[str]

def _is_case_insensitive(directory: str) -> bool   # 只读探测，带缓存
```

`App` 关键属性：`root`、`files`、`last_preview`、`preview_tree`、`status_var`、
`prefix_var`/`suffix_var`/`insert_txt_var`/`insert_target_var`/`insert_pos_option_var`/
`rep_old_var`/`rep_new_var`/`pos_start_var`/`pos_end_var`/`pos_txt_var`/
`count_start_var`/`enable_count_var`/`count_prefix_var`/`count_suffix_var`/
`count_insert_var`/`count_rep_var`/`count_pos_var`；方法：`_refresh_preview()`、
`_rule()`、`do_rename()`、`do_undo()`、`clear_files()`、`import_target()`、`close()`。

契约第 4 节之外，v1 还做了这些（同样属于「有意的改进」）：

| # | 改进 |
|---|---|
| 16 | Tk 回调未捕获异常不再静默：写 stderr（`console=False` 的 .app 里 `sys.stderr is None` 时自动跳过，不再因此自身崩溃）+ 弹「程序出错」对话框（v0 在 .app 里完全无提示） |
| 17 | 预览红字冲突判定与执行前校验统一为同一套：`dup_target` / `exists_on_disk` / `invalid_name`；冲突统计覆盖**全部**文件而不只是前 300 行 |
| 18 | 同一次导入中重复选中的同一文件自动去重（v0 会重复出现并互相冲突） |
| 19 | `execute_renames` 执行前再校验一次源文件存在与目标未被占用（预览后文件可能被外部改动） |
| 20 | 大小写敏感性用「路径大小写翻转 + samefile」只读探测并缓存，不写任何探针文件；只翻转 ASCII 字母（避免 ß→SS 之类长度变化），并优先用目录内真实文件探测 |
| 21 | **撤销也走两阶段还原**：执行端支持链式/互换改名后，单步撤销会互相覆盖导致静默丢数据；v1 撤销「先把现存的新名搬到临时名，再落回旧名」，失败全部回滚且保留撤销栈可重试 |
| 22 | 撤销时若旧路径已被外部文件占用：拒绝覆盖、如实报错、保留撤销栈（v0 会静默覆盖） |
| 23 | 回滚与撤回的文案如实描述结果：不再出现「已回滚全部改动」式误导，失败时列出未还原的文件 |
| 24 | 导入目录用 `realpath` 归一：`/var` 与 `/private/var`、软链目录等不同拼写落到同一分组，不再绕过重名检测 |
| 25 | 目标是否存在的判断改用 `lexists`（覆盖断链软链）；`execute_renames` 捕获 `ValueError`（如 NUL 文件名）并回滚，不再留下临时文件 |
| 26 | 导入扫描期间状态栏显示「正在读取文件…」；冲突清单最多列 20 条并注明剩余数量 |
| 27 | **用户反馈修正（2026-10-25 19:46）**：「启用计数」改为真正的总开关。取消勾选时 `{n}` 立即恢复为字面量（等价于所有「应用计数」未勾选），重新勾选立即恢复编号；「起始数字无效」的状态栏提示也只在启用计数时出现。纯函数 `generate_new_name` 的口径不变（`NamingRule` 里没有 enable 字段，差分测试依旧逐字符对齐 v0），gating 只发生在 GUI 取规则快照时 |
| 28 | ~~用户反馈修正（2026-10-25 19:57）：6 个勾选框一律不再禁用~~ **已被 #29 取代**（用户 20:09 明确要求保留 v0 的灰化交互） |
| 29 | **用户反馈修正（2026-10-25 20:09，最终交互）**：恢复 v0 语义——「启用计数」关闭时下面 5 个「应用计数」**灰色禁用、无法勾选**；开启后 5 个可任意单选/多选。为解决"点击不实时"：勾选框点击时主线程只做规则快照，**预览计算移到后台线程**，经**线程安全 queue + 主线程 20ms 轮询**回填渲染（实测 5000 文件目录下点击处理耗时 0.00ms，旧版同步刷新约 50ms）；连续点击用 `_preview_seq` 丢弃过期结果。顺带修掉「worker 线程直接调 `root.after()` 在 mainloop 外抛 `RuntimeError` 被静默吞掉」的隐患。总开关关闭且已有勾选时，状态栏提示「计数未启用，{n} 不替换」 |

已知的、有意保留的 v0 行为：计数自增对未变化文件同样 +1；`{n}` 只受各行「应用计数」控制；
位置替换参数非法时整条规则跳过；撤销栈在重新导入后不清空（路径是绝对的，仍可正确回滚老目录）。
