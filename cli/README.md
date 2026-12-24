# J-DIT CLI（P2）

一个入口，GUI / MCP / CLI 共用同一引擎。设计稿：`docs/J-DIT-CLI命令清单设计.md`；
给 Agent 的使用说明：`cli/SKILL.md`。

## 调用方式

```bash
cd J-DIT            # 项目根目录
./jdit --version
./jdit doctor
./jdit capabilities --json
# 等价写法：
python3 cli/jdit.py doctor
```

依赖：**python3**（3.9+；`analyze` 另需 numpy + Pillow）和 **node**（engine 命令与 `mcp serve` 需要；
`rename` / `doctor` 的重命名部分只用 python3）。Mac 上系统自带 python3，
node 需自行安装（官网或 Homebrew `brew install node`），装好后先跑 `./jdit doctor` 逐项确认。

每条命令都支持 `--json`（放在子命令后或全局位置均可）：stdout 只输出一个 JSON 对象
`{ok, command, result|error}`，路径一律绝对路径；无 `--json` 时输出简洁中文结果。

## 命令一览（P0 + P1 + P2）

| 命令 | 作用 | 风险 |
|---|---|---|
| `jdit --version` | 版本号 | 只读 |
| `jdit doctor` | 环境自检：python/node、engine、Workbench HTML、xlsx 库、重命名模块、MCP server | 只读 |
| `jdit capabilities` | 全部命令、参数、风险等级、退出码（注册表单一事实源） | 只读 |
| `jdit schema <命令>` | 单条命令结构，如 `jdit schema sheets merge` | 只读 |
| `jdit changelog [--latest]` | 查看更新日志（根目录 CHANGELOG.md，最新在最上；--latest 只看最新版） | 只读 |
| `jdit mcp serve` | exec 现有 `node engine/jdit-mcp-server.js`，透传 stdio | 服务进程 |
| `jdit sheets merge --script <场记> --camera <摄影> --out <合并.csv> [--date YYYY-MM-DD] [--force]` | 合并场记/摄影单，返回统计与未匹配/ID冲突清单，合并 CSV 末尾带 JD-ID 列 | 写新文件 |
| `jdit sheets export silverstack --script <场记> --camera <摄影> --out <导入.csv> [--date YYYY-MM-DD] [--force]` | 导出 Silverstack 元数据导入 CSV | 写新文件 |
| `jdit material build --csv <CSV>... --out <检索表.xlsx> [--force]` | Silverstack CSV 整理成素材检索表 | 写新文件 |
| `jdit verify compare --source <源> --target <目标> [--mode hash\|size]` | 两目录一致性校验（小文件拷贝核对） | 只读 |
| `jdit rename plan <文件或目录>... [--rule 预设.json] [规则参数] --out <计划.json> [--force]` | 只出重命名计划，不改文件 | 写新文件 |
| `jdit rename apply --plan <计划.json>` | 按计划两阶段执行，写撤销日志 | 改文件 |
| `jdit rename undo` | 撤销上一批重命名 | 改文件 |
| `jdit rename history` | 列重命名批次 | 只读 |
| `jdit sheets inspect <文件> [--type script\|camera] [--map-preset <名>]` | 探查场记/摄影单：表头、识别/未识别列、解析条数 | 只读 |
| `jdit sheets map save/list/show` | 手动列映射预设（存状态目录 `presets/`，merge/export/inspect 用 `--map-preset <名>` 引用） | 写状态/只读 |
| `jdit sheets check --merged <合并.csv>` | 复查合并结果：未匹配、缺场镜条、重复、JD-ID 冲突清单 | 只读 |
| `jdit sheets check-params --merged <合并.csv> [--out <异常清单.csv>]` | 参数异常检查：同场次+机位内 ISO/色温/TStop/焦段突变清单（阈值可调） | 只读 |
| `jdit sheets export ok-list (--csv <Silverstack.csv>... \| --merged <合并.csv>) --out <OK清单.csv>` | OK 清单（成绩含 OK/KP/KEEP 即进，含组合；Workbench exportOkList 口径） | 写新文件 |
| `jdit sheets export drylab --merged <合并.csv> --out <Drylab.csv>` | Drylab Set Report CSV | 写新文件 |
| `jdit material append --day YYYY-MM-DD --csv <CSV>... [--out <累积表.xlsx>]` | 当日素材累积进状态库（按 JD-ID 去重：同 ID 内容变了更新、没变计重复，冲突进清单） | 写状态库 |
| `jdit material search [关键词] [--scene/--reel/--camera/--day]` | 查累积状态库 | 只读 |
| `jdit material stats` | 状态库总数/GB/按日期·机位·卷分布 | 只读 |
| `jdit material export --out <累积表.xlsx>` | 状态库导出素材检索表 | 写新文件 |
| `jdit verify scan <目录>` / `verify hash <目录> [--out <清单.json>]` | 递归清单 / SHA-256 清单 | 只读 |
| `jdit verify mhl create <目录> [--algo xxh64\|md5\|sha1\|c4] [--out <文件.mhl>]` | 生成 ASC MHL v2.0 清单：缺省在目录下建/追加 `ascmhl/` 历史（代号清单 + `ascmhl_chain.xml`），`--out` 生成独立清单；默认 xxh64（无 xxhash 库时 md5） | 写新文件 |
| `jdit verify mhl parse <文件.mhl>` / `verify mhl check --mhl <文件> --dir <目录>` | MHL 解析 / 按 MHL 核对（缺失/多出/大小/哈希不符判不通过；算法 c4/md5/sha1/xxh64/xxh3/xxh128，旧清单 sha256/sha512 兼容） | 只读 |
| `jdit verify report --result <结果.json> --out <报告.csv\|.xlsx>` | compare 结果导出报告 | 写新文件 |
| `jdit analyze profiles` / `analyze image <图片> [--profile auto\|...]` | Analyzer 曲线列表 / 单帧曝光·色偏·判定（需 numpy+Pillow） | 只读 |
| `jdit skill export [--out SKILL.md] [--force]` | 从注册表自动生成 SKILL.md（单一事实源，改命令先改注册表再生成） | 写新文件 |
| `jdit project init <目录> --name <片名>` / `project open <目录>` / `project status|list|show` | 项目结构（days/presets/exports/material + 清单）与当前项目 | 写新文件/只读 |
| `jdit day create --date YYYY-MM-DD` / `day list` / `day show --date ...` | 日期包 days/<日期>/{sheets,material,exports,verify,stills} | 写新文件/只读 |
| `jdit jobs list [--limit N]` / `jobs status <id>` / `jobs cancel <id>` | 命令执行记录（每条自动留档）查/取消运行中任务 | 只读/改进程 |
| `jdit analyze batch <目录> --out <报告.json\|.xlsx> [--recursive]` | 批量静帧分析汇总 | 写新文件 |
| `jdit analyze resolve-current [--profile ...]` | 达芬奇当前播放头帧分析（ResolveBridge 官方脚本接口，只读） | 只读 |
| `jdit backup create [--out <备份.zip>]` / `backup list` / `backup restore <备份.zip>` | CLI 状态备份/列/恢复（恢复前自动留 pre-restore 副本） | 写文件 |

输出文件已存在且无 `--force` 时拒绝覆盖（退出码 4）。原始文件只读，产出写新文件。

重命名规则参数与 GUI 一一对应：`--prefix --suffix --insert --insert-target --insert-after
--replace-old --replace-new --pos-start --pos-end --pos-text --count-start`
及计数开关 `--count-prefix --count-suffix --count-insert --count-replace --count-pos`。
`--rule` 预设 JSON 字段用 `NamingRule` 字段名（如 `{"prefix":"A{n}_","count_prefix":true,"count_start":1}`），
命令行参数覆盖预设。撤销日志默认 `~/.j-dit/rename-undo.json`，
可用环境变量 `JDIT_STATE_DIR` 改目录。状态也都在状态目录：素材累积库
`material-index.json`、列映射预设 `presets/`、备份 `backups/`；`backup create`
只备份这些 CLI 状态，不备份原始素材。`material append` 以 JD-ID（拍摄日+卷号+Clip 的稳定内部 ID）去重，
重复 append 同一天同文件新增 0、全部计重复；同 ID 但 TC/场/镜/条不一致
报 ID 冲突、不更新原行。合并 CSV 与 OK 清单末尾带 JD-ID 列，
素材检索表成品格式与 Silverstack 导入 CSV 不加；
累积数据用 `material export` 或 append 的 `--out` 导出检索表，
用 `material search/stats` 查询统计。

## 示例

```bash
# 每日场记合并（有未匹配退出码 1，未匹配清单在 result.unmatched）
./jdit sheets merge --script 场记单.xlsx --camera 摄影单.xlsx --out 2026-12-18/合并.csv --json
# 人工确认后导出 Silverstack 导入 CSV
./jdit sheets export silverstack --script 场记单.xlsx --camera 摄影单.xlsx \
    --out 2026-12-18/silverstack导入.csv --date 2026-12-18
# 素材检索表
./jdit material build --csv silverstack导出.csv --out 素材检索表.xlsx
# 小文件拷贝核对
./jdit verify compare --source /Volumes/源盘/交付 --target /Volumes/目标盘/交付 --mode hash --json
# 先探查再合并；列识别不对时存列映射预设，merge 引用
./jdit sheets inspect 场记单.xlsx --json
./jdit sheets map save --name 某剧组 --script-map scene=0,shot=1,take=2,filename=3
./jdit sheets merge --script 场记单.xlsx --camera 摄影单.xlsx --out 合并.csv --map-preset 某剧组
./jdit sheets check --merged 合并.csv --json
./jdit sheets export ok-list --merged 合并.csv --out OK清单.csv
./jdit sheets export drylab --merged 合并.csv --out Drylab.csv
# 素材逐日累积、查询、导出
./jdit material append --day 2026-12-18 --csv silverstack导出.csv --out 累积检索表.xlsx --force
./jdit material search A001C001 --json
./jdit material stats
# 校验与 MHL
./jdit verify scan /Volumes/交付盘
./jdit verify hash /Volumes/交付盘 --out 哈希清单.json
./jdit verify mhl check --mhl 素材.mhl --dir /Volumes/素材盘 --json
# 单帧分析与状态备份
./jdit analyze image A001C001.png --json
./jdit backup create
# 批量重命名：先 plan，人工确认，再 apply；改错整批 undo
./jdit rename plan ./stills --prefix 'A{n}_' --count-prefix --out 计划.json
./jdit rename apply --plan 计划.json
./jdit rename undo
```

## 退出码

| 码 | 含义 |
|---|---|
| 0 | 成功 |
| 1 | 业务异常：merge 有未匹配 / verify 不通过 / rename plan 有冲突（清单弹给人工） |
| 2 | 参数错误 |
| 3 | 文件不存在 / 格式不支持 / engine 报错 |
| 4 | 冲突需人工：拒绝覆盖、计划有冲突拒绝 apply、计划被篡改、undo 被占用 |

## 结构

- `cli/jdit.py`：CLI 本体，命令注册表 `COMMANDS` 是单一事实源（capabilities/schema 输出它）。
- `cli/engine-bridge.js`：stdin 读 JSON `{op,args}` 调 `engine/jdit-engine.js`；
  Workbench HTML 仍是解析/合并逻辑的单一事实源。P1/P2 给 engine 做了增量导出
  （inspectSheet/materialRows/materialExportRows/exportOkList*/exportDrylabFromMerged
  及 merge/silverstack 的可选列映射参数），4 个 MCP 工具行为不变；
  同步 Mac 时需带上 `engine/jdit-engine.js` 并留备份。
- `analyze` 直接加载 `analyzer/jdit_analyzer_gui.py` 纯逻辑（无 GUI 时 stub
  tkinter/ImageTk/达芬奇脚本模块），缺 numpy/Pillow 时明确报错退出 3。
- 重命名直接 importlib 加载 `J-DIT重命名/J-DIT重命名.py` 的纯逻辑
  （NamingRule/plan_renames/execute_renames），无 GUI 环境自动注入 tkinter stub。
- 测试：`python3 -m unittest tests.test_cli -v`（样本只读，输出写临时目录）。
