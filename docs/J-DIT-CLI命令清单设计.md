# J-DIT CLI 命令清单设计（按 CLI-Anything 思路）

日期：2026-12-18
状态：设计稿，未实现。依据当前 J-DIT 现状：engine MCP 已有 4 个工具
（merge_sheets / material_index_export / verify_files / silverstack_export），
另有 Workbench（场记合并、素材检索表、校验、OK 清单、Drylab、备份）、
J-DIT重命名（规则引擎 + 预览/冲突/两阶段执行/撤销）、
Analyzer（达芬奇当前帧曝光/色偏分析）、verify_server（scan/compare/hash/MHL）。

## 设计原则（借 CLI-Anything，贴合 DIT 现场）

1. **一个入口**：`jdit <组> <命令>`，GUI、MCP、CLI 共用同一引擎，GUI 只是外壳。
2. **Agent 先发现、后调用**：`jdit capabilities --json` 列出全部命令、参数、风险等级；
   `jdit schema <命令>` 输出该命令的输入/输出结构。配套一份 `SKILL.md` 给 Agent 读。
3. **全部命令支持 `--json`**：stdout 只出 JSON（给 Agent），日志走 stderr（给人看）。
   JSON 里路径一律绝对路径，数量、未匹配清单、输出文件都结构化返回。
4. **原始文件只读，产出写新文件**；覆盖已有文件必须显式 `--force`。
5. **危险操作两阶段**：先 `plan` 出计划文件（dry-run），人工确认后 `apply --plan <文件>`。
   计划文件带内容哈希，apply 时校验计划未被改过、源文件未被外部动过。
6. **异常不静默**：解析出 0 条、文件格式不对、列对不上，一律明确报错并给清单，
   不返回假的 0/0 成功（2026-12-18 真实样本测试踩过的坑，写进规范）。
7. **退出码固定**：0 成功；1 业务异常（有未匹配/校验不一致，需人工看清单）；
   2 参数错误；3 文件不存在/格式不支持；4 冲突需人工决定。Agent 靠退出码决定停不停。
8. **每步先出清单、等人工确认**：与 `agent工作指令.md` 总原则一致，CLI 不绕过确认门。

风险等级：`只读`（不写任何文件）/ `写新文件`（产出新文件，不动原始）/
`改文件`（重命名等动原始文件，必须 plan+apply+可撤销）。

## 命令清单

### 0. meta（Agent 发现与自检）

| 命令 | 作用 | 风险 | 现状 |
|---|---|---|---|
| `jdit --version` | 版本号 | 只读 | 新建 |
| `jdit doctor` | 检查运行环境：Node/Python、引擎文件、达芬奇桥、目录权限，逐项报 OK/缺什么 | 只读 | 新建 |
| `jdit capabilities --json` | 列全部命令、参数、风险等级、输出字段 | 只读 | 新建 |
| `jdit schema <命令>` | 单条命令的输入/输出结构说明 | 只读 | 新建 |
| `jdit skill export --out SKILL.md` | 导出给 Agent 读的技能说明 | 写新文件 | 新建 |
| `jdit mcp serve` | 以 MCP server 方式启动（现有 jdit-mcp-server.js 并入） | — | 已有 MCP |

### 1. project / day（项目与日期包）

| 命令 | 作用 | 风险 | 现状 |
|---|---|---|---|
| `jdit project init <目录> --name <片名>` | 建项目结构与配置（列映射预设、导出预设存这里） | 写新文件 | 新建 |
| `jdit project open <目录>` / `project status` | 打开项目、看当前项目/日期/产出概况 | 只读 | 新建 |
| `jdit day create --date 2026-12-18` | 建当天日期包目录 | 写新文件 | 新建 |
| `jdit day list` | 列已有日期包及每包产出清单 | 只读 | 新建 |

说明：一天一个日期包、产出进对应日期文件夹，是现有工作指令的约定，CLI 把它变成结构。

### 2. sheets（场记单合并）

| 命令 | 作用 | 风险 | 现状 |
|---|---|---|---|
| `jdit sheets inspect <文件>` | 探查场记/摄影单：格式、表头行、识别出的列、条数；识别不了的列明确列出 | 只读 | Workbench 有解析逻辑，需抽出 |
| `jdit sheets map --script <文件> --camera <文件> [--preset <名>]` | 手动指定列映射并存为预设（不同剧组格式不同） | 写新文件（预设） | Workbench 有手动列映射面板 |
| `jdit sheets merge --script <场记> --camera <摄影> --out <合并.csv>` | 合并，返回匹配数、仅场记、仅摄影三份清单 | 写新文件 | 已有 MCP `merge_sheets` |
| `jdit sheets check --merged <合并.csv>` | 复查合并结果：未匹配、场镜条缺失、重复条目清单 | 只读 | 新建（逻辑在 merge 内） |
| `jdit sheets export silverstack --script <场记> --camera <摄影> --out <导入.csv> [--date YYYY-MM-DD]` | 导出 Silverstack 可识别的元数据 CSV（场/镜/条/Label 成绩/Comment/Notes 回填；摄影参数在合并 CSV 各自成列） | 写新文件 | 已有 MCP `silverstack_export` |
| `jdit sheets export ok-list --merged <合并.csv> --out <OK清单.xlsx>` | 导出 OK 清单 | 写新文件 | Workbench 有 exportOkList |
| `jdit sheets export drylab --merged <合并.csv> --out <文件>` | 导出 Drylab 格式 | 写新文件 | Workbench 有 exportDrylabCSV |

### 3. material（素材检索表）

| 命令 | 作用 | 风险 | 现状 |
|---|---|---|---|
| `jdit material build --csv <Silverstack.csv>... --out <检索表.xlsx>` | 多份 Silverstack CSV 整理成素材检索表 | 写新文件 | 已有 MCP `material_index_export` |
| `jdit material append --day 2026-12-18 --csv <当日.csv>` | 当日 CSV 累积进项目检索表（逐日累积、杀青交制片） | 写新文件 | 新建 |
| `jdit material search <关键词> [--scene --reel --camera]` | 在累积检索表里查素材，返回命中清单 | 只读 | Workbench 有搜索，需抽出 |
| `jdit material stats` | 总条数、按日期/机位/Reel 分布 | 只读 | 新建 |

注意：素材检索表不是 OK 选择，不从中筛 OK 条目（现有约定，写进 SKILL.md）。

### 4. verify（文件校验）

| 命令 | 作用 | 风险 | 现状 |
|---|---|---|---|
| `jdit verify scan <目录>` | 递归扫描：文件数、总大小、清单 | 只读 | verify_server `/api/scan` |
| `jdit verify compare --source <源> --target <目标> --mode size\|hash` | 比对两处一致性，返回差异清单（缺失/多余/大小不符/哈希不符分开列） | 只读 | 已有 MCP `verify_files` + verify_server compare |
| `jdit verify hash <目录> [--out <清单.json>]` | 计算 SHA-256 清单 | 只读/写新文件 | verify_server `/api/hash` |
| `jdit verify mhl parse <文件.mhl>` | 解析 MHL，列条目与哈希 | 只读 | verify_server `/api/mhl/parse` |
| `jdit verify mhl check --mhl <文件.mhl> --dir <目录>` | 按 MHL 核对实际文件，哈希不一致计入 mismatch 并明确报 | 只读 | 新建（逻辑已有修复痕迹） |
| `jdit verify report --result <结果.json> --out <报告.xlsx\|pdf>` | 校验结果导出报告 | 写新文件 | Workbench 有 dvExportReport |

定位不变：素材校验由 Silverstack 完成，`verify` 只用于小文件拷贝核对与 MHL 复核。
大目录 hash 是长任务，走 jobs（见第 8 组），可查进度、可取消。

### 5. rename（批量重命名）

| 命令 | 作用 | 风险 | 现状 |
|---|---|---|---|
| `jdit rename plan <文件或目录>... --rule <预设.json> --out <计划.json>` | 只出预览计划：原名→新名、冲突清单（重名/已存在/非法名分开报），一个文件都不改 | 只读 | 重命名工具已有 plan_renames |
| `jdit rename apply --plan <计划.json>` | 按计划两阶段执行（先临时名再落名），任一步失败全部回滚 | 改文件 | 已有 execute_renames |
| `jdit rename undo` | 撤销上一批（同样两阶段还原，旧路径被占则拒绝覆盖并报错） | 改文件 | 已有撤销栈 |
| `jdit rename history` | 改名批次记录 | 只读 | 新建（落盘日志） |

规则参数与 GUI 一一对应：`--prefix --suffix --insert --insert-target --insert-after
--replace-old --replace-new --pos-start --pos-end --pos-text --count-start`
及计数应用开关；常用组合存 `--rule` 预设文件，Agent 和 GUI 共用同一份预设。
`{n}` 计数语义保持与现工具逐字符一致（未变化文件也 +1 等），不借 CLI 重构改语义。

### 6. analyze（Analyzer 画面分析）

| 命令 | 作用 | 风险 | 现状 |
|---|---|---|---|
| `jdit analyze image <图片> [--profile auto\|<Log曲线>]` | 分析单帧：曝光 EV、IRE 分区、色偏判定、综合结论，结构化输出 | 只读 | Analyzer 引擎有 analyze_frame 等，需抽出无 GUI 入口 |
| `jdit analyze batch <目录> --out <报告.json\|xlsx>` | 批量分析截图/静帧，出汇总 | 写新文件 | 新建 |
| `jdit analyze profiles` | 列支持的摄影机 Log 曲线与识别规则 | 只读 | Analyzer 内置 |
| `jdit analyze resolve-current` | 分析达芬奇当前播放头帧（走现有 ResolveBridge） | 只读 | Analyzer 已有桥 |

### 7. backup（Workbench 数据备份）

| 命令 | 作用 | 风险 | 现状 |
|---|---|---|---|
| `jdit backup create --out <备份文件>` | 备份项目数据（场记、检索表、预设、列映射） | 写新文件 | Workbench 有 collectDataBackup |
| `jdit backup restore <备份文件>` | 恢复（恢复前自动留一份当前状态） | 写新文件 | Workbench 有 importDataBackup |
| `jdit backup list` | 列备份 | 只读 | 新建 |

### 8. jobs（长任务）

| 命令 | 作用 | 风险 | 现状 |
|---|---|---|---|
| `jdit jobs list` / `jobs status <id>` | 查长任务（大目录 hash、批量分析）进度 | 只读 | verify_server 已有 status 接口 |
| `jdit jobs cancel <id>` | 取消任务 | — | verify_server 已有 cancel |

## 现有 MCP 工具 → CLI 对照

| 现 MCP 工具 | CLI 命令 |
|---|---|
| `merge_sheets` | `jdit sheets merge` |
| `silverstack_export` | `jdit sheets export silverstack` |
| `material_index_export` | `jdit material build` |
| `verify_files` | `jdit verify compare` |

MCP 不废弃：`jdit mcp serve` 与 CLI 调同一引擎，命令清单即 MCP 工具清单的超集，
`capabilities --json` 同时供两者生成说明，避免两处文档不一致（engine README 已过时的教训）。

## 典型工作流（Agent 执行，人确认）

每日场记合并：
```bash
jdit sheets inspect 场记单.xlsx
jdit sheets inspect 摄影单.xlsx
jdit sheets merge --script 场记单.xlsx --camera 摄影单.xlsx --out 2026-12-18/合并.csv --json
# Agent 报告匹配数与未匹配清单 → 人确认
jdit sheets export silverstack --script 场记单.xlsx --camera 摄影单.xlsx --out 2026-12-18/silverstack导入.csv --date 2026-12-18
```

素材检索表累积：
```bash
jdit material append --day 2026-12-18 --csv silverstack导出.csv --json
jdit material stats --json
```

小文件拷贝核对：
```bash
jdit verify compare --source /Volumes/源盘/交付 --target /Volumes/目标盘/交付 --mode hash --json
# 退出码 1 = 有差异，Agent 把差异清单弹给人，不擅自处理
```

批量重命名：
```bash
jdit rename plan ./stills --rule 预设/剧照命名.json --out 计划.json --json
# 人看预览与冲突清单 → 确认
jdit rename apply --plan 计划.json
jdit rename undo   # 改错了可整批撤销
```

## 明确不做的（沿用现有约定）

- 不生成日报初稿（人工写）；不做截图核对模块。
- 代理规格不在 CLI 预设，按剪辑要求人工在达芬奇设置。
- 合板走达芬奇自动合板 + ResolveMCP 检查，J-DIT CLI 不重复实现；
  CLI 只接收/汇总检查结果，不假设场记单上有声音对应信息。
- Silverstack / 达芬奇 / QTAKE 是闭源软件，CLI 不试图控制其界面；
  只处理它们导出/导入的文件（CSV 等），这是 J-DIT 的边界。

## 落地顺序

- **P0（包现有能力）**：`doctor`、`capabilities`、sheets merge/export silverstack、
  material build、verify compare、rename plan/apply/undo。全部已有引擎逻辑，主要是套壳与 JSON 化。
- **P1（补齐 Workbench 能力）**：sheets inspect/map/check、ok-list/drylab 导出、
  material append/search/stats、verify scan/hash/mhl/report、analyze image/profiles、backup。
- **P2（项目化）**：project/day、jobs、analyze batch/resolve-current、rename history、
  SKILL.md 自动生成与 capabilities 同步校验。

每条命令落地时同步三件事：`capabilities` 注册、SKILL.md 条目、用真实样本的回归测试
（现有 `tests/fixtures/ 合成样本` 与 `mcp-smoke-20261218/` 直接复用）。
