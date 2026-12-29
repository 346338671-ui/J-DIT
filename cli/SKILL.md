# J-DIT CLI — Agent 技能说明

<!-- 本文件由 `jdit skill export` 从 cli/jdit.py 的 COMMANDS 注册表自动生成，勿手改；
     改命令先改注册表，再重新生成。版本 0.3.0（P2），共 51 条命令。 -->

供任何 AI agent（缪斯 / Claude Code / Codex / Trae / Qoder 等）调用 J-DIT 工具时读取。
命令注册表以 `jdit capabilities --json` 为准，本文件与注册表保持一致；
单条命令结构用 `jdit schema <命令> --json` 查。

## 总原则

- 人工只做判断和确认，重复劳动交给工具和 agent。
- 每一步先出结果/清单，再等人工确认，不擅自跳步。
- 异常先列清单弹给人工，由人工决定人工处理还是 agent 处理；条数少时人工更快，不要抢。
- 原始文件只读，产出写新文件；一天一个日期包，产出进对应日期文件夹
  （`jdit project init/open`、`jdit day create --date YYYY-MM-DD` 建结构）。
- 调用一律带 `--json`，stdout 只解析一个 JSON 对象 `{ok, command, result|error}`；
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


## 命令表（注册表生成）

### `jdit --version` [只读]

输出版本号

- 用法：`jdit --version`
- 输出：`version`

### `jdit doctor` [只读]

检查运行环境：python/node 版本、engine 文件、Workbench HTML、xlsx 库、重命名模块可加载、MCP server 文件，逐项 OK/缺失

- 用法：`jdit doctor [--json]`
- 参数：`--json` JSON 输出
- 输出：`ok`, `checks[{name,ok,detail}]`

### `jdit capabilities` [只读]

列出全部命令、参数、风险等级与退出码说明（Agent 先发现后调用）

- 用法：`jdit capabilities [--json]`
- 参数：`--json` JSON 输出
- 输出：`version`, `commands`, `exit_codes`

### `jdit schema` [只读]

输出单条命令的结构，如 jdit schema sheets merge

- 用法：`jdit schema <命令> [--json]`
- 参数：`<命令>`（必填） 命令名，可多词；`--json` JSON 输出
- 输出：`name`, `usage`, `description`, `risk`, `params`, `output`

### `jdit changelog` [只读]

查看更新日志（仓库根 CHANGELOG.md，最新版在最上；--lang en 读 CHANGELOG.en.md）；--latest 只看最新一版

- 用法：`jdit changelog [--latest] [--json]`
- 参数：`--latest` 只看最新一版；`--json` JSON 输出
- 输出：`version`, `latest`, `changelog`

### `jdit mcp serve` [服务进程]

以 MCP server 方式启动（exec 现有 node engine/jdit-mcp-server.js，透传 stdio）

- 用法：`jdit mcp serve`
- 输出：`MCP stdio 协议`

### `jdit sheets merge` [写新文件]

合并场记单与摄影场记单，返回匹配统计、未匹配清单与没读进来的行清单（dropped，行号/原因）；合并 CSV 末尾带 JD-ID 列（--date 为拍摄日，缺省空日期段）；有未匹配、ID 冲突或丢弃行退出码 1

- 用法：`jdit sheets merge --script <场记单> --camera <摄影单> --out <合并.csv> [--date YYYY-MM-DD] [--map-preset <名>] [--force] [--json]`
- 参数：`--script`（必填） 场记单 CSV/XLSX；`--camera`（必填） 摄影场记单 CSV/XLSX；`--out`（必填） 合并结果 CSV；`--date` 拍摄日期 YYYY-MM-DD（JD-ID 身份的一部分）；`--force` 允许覆盖已有输出；`--json` JSON 输出
- 输出：`script`, `camera`, `merged`, `stats`, `unmatched`, `conflicts`, `dropped`, `skipped`, `out`

### `jdit sheets export silverstack` [写新文件]

合并后导出 Silverstack 可识别的元数据导入 CSV（场/镜/条/Label 成绩/Comment/Notes 回填，摄影参数在合并 CSV 各自成列、Silverstack 侧靠素材原生元数据）

- 用法：`jdit sheets export silverstack --script <场记单> --camera <摄影单> --out <导入.csv> [--date YYYY-MM-DD] [--map-preset <名>] [--force] [--json]`
- 参数：`--script`（必填） 场记单 CSV/XLSX；`--camera`（必填） 摄影场记单 CSV/XLSX；`--out`（必填） 输出 CSV；`--date` 拍摄日期 YYYY-MM-DD；`--force` 允许覆盖已有输出；`--json` JSON 输出
- 输出：`rows`, `stats`, `unmatched`, `conflicts`, `dropped`, `skipped`, `out`

### `jdit material build` [写新文件]

把 Silverstack 导出的 CSV（可多份）整理成素材检索表 XLSX；检索表不是 OK 选择，不筛 OK 条目；非素材行/拆不出卷号的行列 dropped 清单（行号/原因）并退出码 1，不静默丢弃

- 用法：`jdit material build --csv <Silverstack.csv>... --out <检索表.xlsx> [--force] [--json]`
- 参数：`--csv`（必填） Silverstack CSV，可重复或跟多个文件；`--out`（必填） 输出 XLSX；`--force` 允许覆盖已有输出；`--json` JSON 输出
- 输出：`files`, `clips`, `groups`, `conflicts`, `dropped`, `out`

### `jdit verify compare` [只读]

校验两个文件夹一致性（小文件拷贝核对；素材校验由 Silverstack 完成）。不通过退出码 1

- 用法：`jdit verify compare --source <源目录> --target <目标目录> [--mode hash|size] [--json]`
- 参数：`--source`（必填） 源文件夹；`--target`（必填） 目标文件夹；`--mode` hash（默认，大小+SHA-256）或 size（仅大小）；`--json` JSON 输出
- 输出：`pass`, `mode`, `ok`, `missing`, `extra`, `sizeDiff`, `hashDiff`

### `jdit rename plan` [写新文件（计划文件）]

只出重命名计划（预览+冲突清单），一个文件都不改；计划带内容哈希。有冲突退出码 1

- 用法：`jdit rename plan <文件或目录>... [--rule 预设.json] [规则参数] --out <计划.json> [--force] [--json]`
- 参数：`<文件或目录>`（必填） 可多个；目录按 sorted 取普通文件；`--rule` 规则预设 JSON，字段用 NamingRule 字段名，命令行参数覆盖预设；`--prefix/--suffix` 前缀/后缀，可含 {n}；`--insert/--insert-target/--insert-after` 插入文字/插入目标/插在目标之后（开关）；`--replace-old/--replace-new` 替换文字（replace-new 空串即删除）；`--pos-start/--pos-end/--pos-text` 位置替换起止与文字；`--count-start` 计数起始数字；`--count-prefix/--count-suffix/--count-insert/--count-replace/--count-pos` 计数应用开关（{n} 在对应位置生效）；`--out`（必填） 计划 JSON 输出；`--force` 允许覆盖已有计划；`--json` JSON 输出
- 输出：`plan`, `planned`, `conflicts`, `unchanged`, `items`, `conflict_items`, `hash`

### `jdit rename apply` [改文件]

按计划两阶段执行重命名；校验计划哈希、源文件仍在、目标未被占用；有冲突的计划拒绝执行；成功写撤销日志

- 用法：`jdit rename apply --plan <计划.json> [--json]`
- 参数：`--plan`（必填） rename plan 生成的计划 JSON；`--json` JSON 输出
- 输出：`applied`, `items`, `plan`, `undo_log`

### `jdit rename undo` [改文件]

撤销上一批重命名（两阶段还原）；旧路径被外部文件占用则拒绝覆盖并保留日志

- 用法：`jdit rename undo [--json]`
- 参数：`--json` JSON 输出
- 输出：`undone`, `items`, `batch_id`

### `jdit rename history` [只读]

列重命名批次记录（撤销日志）

- 用法：`jdit rename history [--json]`
- 参数：`--json` JSON 输出
- 输出：`batches[{id,applied_at,count,undone,plan}]`, `undo_log`

### `jdit sheets inspect` [只读]

探查场记/摄影单：格式、行数、表头行、识别/未识别列（与解析共用别名单一事实源，全部字段可手动映射）、解析条数与没读进来的行清单；解析 0 条或有丢弃行退出码 1 并给警告清单

- 用法：`jdit sheets inspect <文件> [--type script|camera] [--map-preset <名>] [--json]`
- 参数：`<文件>`（必填） 场记单或摄影单 CSV/XLSX；`--type` script 或 camera，缺省自动判断；`--map-preset` 按列映射预设校验；`--json` JSON 输出
- 输出：`file`, `format`, `kind`, `rows`, `header_row`, `header`, `recognized`, `unrecognized`, `records`, `parse_counts`, `dropped_rows`, `skipped_rows`, `warnings`

### `jdit sheets map save` [写新文件（状态目录）]

保存手动列映射预设到状态目录 presets（全部解析字段都可指定：场记 scene/shot/take/filename/reel/clip/cameraLabel/comment/notes/label/tags/atmosphere/shotSize/manufacture，摄影另含 cameraStart/actionStart/actionEnd/lensType/zoom/focus/filters/externalND/lut/cameraName/colorTemperature/shutterAngle/iso/tStop/fps/recordingFormat/aspectRatio/movement/description/shotNotes；值为列下标）

- 用法：`jdit sheets map save --name <名> [--script-map scene=0,shot=1,...] [--camera-map filename=0,...] [--force] [--json]`
- 参数：`--name`（必填） 预设名；`--script-map` 场记单列映射 字段=列下标 逗号分隔；`--camera-map` 摄影单列映射；`--force` 允许覆盖同名预设；`--json` JSON 输出
- 输出：`name`, `preset`, `path`

### `jdit sheets map list` [只读]

列列映射预设

- 用法：`jdit sheets map list [--json]`
- 参数：`--json` JSON 输出
- 输出：`presets`, `dir`

### `jdit sheets map show` [只读]

看单个列映射预设内容

- 用法：`jdit sheets map show --name <名> [--json]`
- 参数：`--name`（必填） 预设名；`--json` JSON 输出
- 输出：`name`, `preset`, `path`

### `jdit sheets check` [只读]

复查合并 CSV：未匹配、缺场/镜/条/文件名、重复条目、JD-ID 冲突清单；有问题退出码 1

- 用法：`jdit sheets check --merged <合并.csv> [--json]`
- 参数：`--merged`（必填） sheets merge 输出的合并 CSV；`--json` JSON 输出
- 输出：`rows`, `stats`, `unmatched`, `missing_fields`, `duplicates`, `id_conflicts`

### `jdit sheets check-params` [只读（--out 时写新文件）]

摄影机参数异常检查：同一场次+同一机位内比 ISO/色温/TStop/焦段/快门，组内中位数为基准，阈值先宽后严（ISO差≥2档、色温差>800K、光圈差≥2档、焦段差≥2倍，可调）；缺参数不报、组内有效值<3不报，合并数据无快门字段时明确跳过；只列清单不改数据，有异常退出码 1

- 用法：`jdit sheets check-params --merged <合并.csv> [--out <异常清单.csv>] [--iso-stops 2] [--wb-k 800] [--tstop-stops 2] [--focal-ratio 2] [--force] [--json]`
- 参数：`--merged`（必填） sheets merge 输出的合并 CSV；`--out` 异常清单 CSV 输出；`--iso-stops` ISO 阈值（档，默认 2）；`--wb-k` 色温阈值（K，默认 800）；`--tstop-stops` 光圈阈值（档，默认 2）；`--focal-ratio` 焦段倍数阈值（默认 2）；`--force` 允许覆盖 --out；`--json` JSON 输出
- 输出：`rows`, `groups`, `checkedGroups`, `thresholds`, `skippedFields`, `anomalies`, `out`

### `jdit sheets export ok-list` [写新文件]

导出 OK 清单（成绩 token 含 OK/KP/KEEP 即进，KEEP/OK、NG/OK 等组合也进，复用 Workbench exportOkList 口径；表头中英同格对照、列数列序不变）；--csv 读入有丢弃行列 dropped 清单并退出码 1；无符合条目明确报错退出 3

- 用法：`jdit sheets export ok-list (--csv <Silverstack.csv>... | --merged <合并.csv>) --out <OK清单.csv> [--force] [--json]`
- 参数：`--csv` Silverstack CSV，可多份；`--merged` 或合并 CSV；`--out`（必填） 输出 CSV；`--force` 允许覆盖；`--json` JSON 输出
- 输出：`rows`, `source_rows`, `conflicts`, `dropped`, `out`

### `jdit sheets export drylab` [写新文件]

导出 Drylab Set Report CSV（复用 Workbench exportDrylabCSV）；pan/tilt/经纬度/人员等预留列本工具不填，结果 reserved_columns 明列

- 用法：`jdit sheets export drylab --merged <合并.csv> --out <Drylab.csv> [--no-script] [--no-camera] [--force] [--json]`
- 参数：`--merged`（必填） 合并 CSV；`--out`（必填） 输出 CSV；`--no-script` 不含场记 tags；`--no-camera` 不含摄影备注；`--force` 允许覆盖；`--json` JSON 输出
- 输出：`rows`, `reserved_columns`, `out`

### `jdit material append` [写新文件（状态库）]

当日 Silverstack CSV 累积进状态库（按 JD-ID 去重：同 ID 内容变了更新、没变算重复，TC/场/镜/条冲突进清单退出码 1；非素材行/拆不出卷号的行列 dropped 清单并退出码 1，不静默丢弃）；--out 同时导出累积检索表

- 用法：`jdit material append --day YYYY-MM-DD --csv <Silverstack.csv>... [--out <累积检索表.xlsx>] [--force] [--json]`
- 参数：`--day`（必填） 拍摄日期 YYYY-MM-DD；`--csv`（必填） Silverstack CSV，可多份；`--out` 同时导出累积检索表 XLSX；`--force` 允许覆盖 --out；`--json` JSON 输出
- 输出：`day`, `added`, `duplicates`, `updated`, `conflicts`, `dropped`, `total`, `state`, `export`

### `jdit material search` [只读]

在累积状态库查素材（关键词匹配文件名/场/镜/条/备注/JD-ID 等，结果带 jd_id）

- 用法：`jdit material search [关键词] [--scene <场>] [--reel <卷>] [--camera <机位>] [--day YYYY-MM-DD] [--json]`
- 参数：`[关键词]` 模糊匹配；`--scene/--reel/--camera/--day` 精确过滤；`--json` JSON 输出
- 输出：`hits`, `items`, `total`

### `jdit material stats` [只读]

状态库统计：总数、总 GB、按日期/机位/卷分布

- 用法：`jdit material stats [--json]`
- 参数：`--json` JSON 输出
- 输出：`total`, `total_gb`, `by_day`, `by_camera`, `by_reel`, `state`

### `jdit material export` [写新文件]

把状态库累积素材导出为素材检索表 XLSX（与 material build 同口径）

- 用法：`jdit material export --out <累积检索表.xlsx> [--force] [--json]`
- 参数：`--out`（必填） 输出 XLSX；`--force` 允许覆盖；`--json` JSON 输出
- 输出：`clips`, `groups`, `out`

### `jdit verify scan` [只读]

递归扫描目录：文件数、总大小、相对路径清单

- 用法：`jdit verify scan <目录> [--json]`
- 参数：`<目录>`（必填） 要扫描的目录；`--json` JSON 输出
- 输出：`dir`, `files`, `total_bytes`, `items[{path,size}]`

### `jdit verify hash` [只读/写新文件]

计算目录内全部文件 SHA-256 清单，可写 JSON 文件

- 用法：`jdit verify hash <目录> [--out <清单.json>] [--force] [--json]`
- 参数：`<目录>`（必填） 目录；`--out` 清单 JSON 输出；`--force` 允许覆盖；`--json` JSON 输出
- 输出：`dir`, `files`, `items[{path,size,sha256}]`, `out`

### `jdit verify mhl create` [写新文件]

生成 ASC MHL v2.0 清单：缺省在目录下建/追加 ascmhl 历史（NNNN_文件夹_日期_时间Z.mhl + ascmhl_chain.xml），--out 生成独立清单；默认算法 xxh64，续写沿用上一代算法（如 tuu 的 xxh3），无 xxhash 库时纯 Python 兜底不降级；忽略 .DS_Store、._* 与 ascmhl/.Spotlight-V100/.fseventsd/.Trashes 目录，符号链接跳过并报告

- 用法：`jdit verify mhl create <目录> [--algo xxh64|xxh3|xxh128|md5|sha1|c4] [--process in-place|transfer] [--out <文件.mhl>] [--force] [--json]`
- 参数：`<目录>`（必填） 素材目录（清单范围）；`--algo` 哈希算法，缺省 xxh64，续写沿用上一代；`--process` in-place（缺省）或 transfer；`--out` 独立清单输出路径，不建历史；`--force` 允许覆盖 --out；`--json` JSON 输出
- 输出：`dir`, `manifest`, `chain`, `generation`, `algorithm`, `files`, `actions`, `skipped_symlinks`

### `jdit verify mhl parse` [只读]

解析 MHL：条目、文件、大小、哈希算法与值

- 用法：`jdit verify mhl parse <文件.mhl> [--json]`
- 参数：`<文件.mhl>`（必填） MHL 文件；`--json` JSON 输出
- 输出：`file`, `entries`, `items[{file,size,hashes}]`

### `jdit verify mhl check` [只读]

按 MHL 核对目录：缺失/大小不符/哈希不符（mismatch）清单；不支持的哈希算法明确列出；有问题退出码 1

- 用法：`jdit verify mhl check --mhl <文件.mhl> --dir <目录> [--json]`
- 参数：`--mhl`（必填） MHL 文件；`--dir`（必填） 素材目录；`--json` JSON 输出
- 输出：`pass`, `ok`, `missing`, `extra`, `sizeDiff`, `hashDiff`, `unsupported`, `invalid`

### `jdit verify report` [写新文件]

把 verify compare 的 JSON 结果导出为 CSV 或 XLSX 报告

- 用法：`jdit verify report --result <结果.json> --out <报告.csv|.xlsx> [--force] [--json]`
- 参数：`--result`（必填） compare 的 --json 输出或 result 对象 JSON；`--out`（必填） 输出 .csv 或 .xlsx；`--force` 允许覆盖；`--json` JSON 输出
- 输出：`rows`, `out`, `pass`

### `jdit analyze profiles` [只读]

列 Analyzer 支持的 Log/显示曲线与文件名识别规则

- 用法：`jdit analyze profiles [--json]`
- 参数：`--json` JSON 输出
- 输出：`profiles[{key,name,gray,black,high_t,low_t,src,note}]`, `camera_patterns`

### `jdit analyze image` [只读]

单帧分析：曝光 EV、黑位、截断、三分区 IRE/色偏、综合判定（复用 Analyzer 纯逻辑，需 numpy+Pillow）

- 用法：`jdit analyze image <图片> [--profile auto|display|logc4|logc3|slog3|log3g10|dlog] [--json]`
- 参数：`<图片>`（必填） PNG/JPG/TIFF 等静帧；`--profile` auto 按文件名识别，缺省 auto；`--json` JSON 输出
- 输出：`file`, `profile`, `detected_camera`, `exposure`, `zones`, `verdicts`, `summary`

### `jdit backup create` [写新文件]

备份 CLI 状态（素材状态库、列映射预设、重命名撤销日志）为单个 zip；不备份原始素材

- 用法：`jdit backup create [--out <备份.zip>] [--force] [--json]`
- 参数：`--out` 输出 zip，缺省状态目录 backups/ 下带时间戳；`--force` 允许覆盖；`--json` JSON 输出
- 输出：`out`, `files`, `bytes`

### `jdit backup restore` [改文件（状态目录）]

恢复 CLI 状态；恢复前自动把当前状态备份到 backups/pre-restore-*.zip

- 用法：`jdit backup restore <备份.zip> [--json]`
- 参数：`<备份.zip>`（必填） backup create 生成的 zip；`--json` JSON 输出
- 输出：`restored_files`, `pre_restore_backup`, `state`

### `jdit backup list` [只读]

列状态目录 backups/ 下的备份

- 用法：`jdit backup list [--json]`
- 参数：`--json` JSON 输出
- 输出：`backups[{path,bytes,modified}]`, `dir`

### `jdit skill export` [写新文件]

从 COMMANDS 注册表自动生成给 Agent 读的 SKILL.md 与 SKILL.en.md（单一事实源）；缺省写 cli/ 下两份

- 用法：`jdit skill export [--out SKILL.md] [--force] [--json]`
- 参数：`--out` 输出路径，缺省 cli/SKILL.md（同时生成 .en.md）；`--force` 允许覆盖；`--json` JSON 输出
- 输出：`out`, `commands`, `version`, `bytes`

### `jdit project init` [写新文件]

建项目结构：jdit-project.json 清单 + days/ presets/ exports/ material/；只建目录与清单，不动原始素材，不预设代理规格

- 用法：`jdit project init <目录> --name <片名> [--force] [--json]`
- 参数：`<目录>`（必填） 项目目录（不存在则创建）；`--name`（必填） 片名；`--force` 已有 jdit-project.json 时允许覆盖清单；`--json` JSON 输出
- 输出：`project`, `name`, `config`, `dirs`

### `jdit project open` [写新文件（状态目录）]

打开项目并记为当前项目（状态目录 current-project.json），day 等命令缺省作用于它

- 用法：`jdit project open <目录> [--json]`
- 参数：`<目录>`（必填） project init 建的项目目录；`--json` JSON 输出
- 输出：`project`, `name`, `days`

### `jdit project status` [只读]

看项目概况：片名、日期包数、每包产出文件数；缺省看当前项目

- 用法：`jdit project status [<目录>] [--json]`
- 参数：`[<目录>]` 项目目录，缺省当前项目；`--json` JSON 输出
- 输出：`project`, `name`, `created_at`, `days[{date,files,by_dir}]`, `current`

### `jdit project list` [只读]

列本机初始化/打开过的项目（状态目录登记表）

- 用法：`jdit project list [--json]`
- 参数：`--json` JSON 输出
- 输出：`projects[{name,project,last_opened_at,exists}]`, `current`

### `jdit project show` [只读]

project status 的别名

- 用法：`jdit project show [<目录>] [--json]`
- 参数：`[<目录>]` 项目目录，缺省当前项目；`--json` JSON 输出
- 输出：`project`, `name`, `created_at`, `days[{date,files,by_dir}]`, `current`

### `jdit day create` [写新文件]

建日期包 days/<日期>/{sheets,material,exports,verify,stills} + day.json 清单；一天一个日期包，产出进对应文件夹

- 用法：`jdit day create --date YYYY-MM-DD [--project <目录>] [--json]`
- 参数：`--date`（必填） 拍摄日期 YYYY-MM-DD；`--project` 项目目录，缺省当前项目；`--json` JSON 输出
- 输出：`project`, `date`, `day_dir`, `dirs`, `existed`

### `jdit day list` [只读]

列已有日期包及每包产出清单（各子目录文件数）

- 用法：`jdit day list [--project <目录>] [--json]`
- 参数：`--project` 项目目录，缺省当前项目；`--json` JSON 输出
- 输出：`project`, `days[{date,day_dir,files,by_dir}]`

### `jdit day show` [只读]

看单个日期包：清单与各子目录文件列表

- 用法：`jdit day show --date YYYY-MM-DD [--project <目录>] [--json]`
- 参数：`--date`（必填） 拍摄日期 YYYY-MM-DD；`--project` 项目目录，缺省当前项目；`--json` JSON 输出
- 输出：`project`, `date`, `day_dir`, `manifest`, `files_by_dir`

### `jdit jobs list` [只读]

列最近命令执行记录（任务历史）：命令、开始时间、状态、退出码；每条 jdit 命令自动留记录

- 用法：`jdit jobs list [--limit N] [--json]`
- 参数：`--limit` 最多列几条，缺省 20；`--json` JSON 输出
- 输出：`jobs[{id,command,argv,started_at,finished_at,status,exit_code,pid}]`, `total`

### `jdit jobs status` [只读]

查单条任务记录详情（含结果摘要）；进程已不在但没留完成记录的标 interrupted

- 用法：`jdit jobs status <id> [--json]`
- 参数：`<id>`（必填） jobs list 里的任务 id；`--json` JSON 输出
- 输出：`id`, `command`, `argv`, `started_at`, `finished_at`, `status`, `exit_code`, `pid`, `result_summary`, `error`

### `jdit jobs cancel` [改进程状态]

取消正在运行的任务（对记录的 pid 发 SIGTERM）；已结束的拒绝取消退出码 4

- 用法：`jdit jobs cancel <id> [--json]`
- 参数：`<id>`（必填） 任务 id；`--json` JSON 输出
- 输出：`id`, `command`, `status`, `pid`

### `jdit analyze batch` [写新文件]

批量分析目录内静帧（png/jpg/tiff 等），逐张曝光/色偏/判定汇总成报告；有打不开的图列清单退出码 1，0 张图退出码 3

- 用法：`jdit analyze batch <目录> --out <报告.json|.xlsx> [--profile auto|display|logc4|logc3|slog3|log3g10|dlog] [--recursive] [--force] [--json]`
- 参数：`<目录>`（必填） 静帧目录；`--out`（必填） 报告 .json 或 .xlsx；`--profile` 缺省 auto 按文件名识别；`--recursive` 含子目录；`--force` 允许覆盖；`--json` JSON 输出
- 输出：`dir`, `images`, `analyzed`, `failed`, `items`, `out`

### `jdit analyze resolve-current` [只读]

分析达芬奇当前播放头帧（走 Analyzer 现有 ResolveBridge 官方脚本接口抓缩略图，含调色/输出变换，缺省 display）；达芬奇未开/无项目明确报错退出 3

- 用法：`jdit analyze resolve-current [--profile auto|display|logc4|logc3|slog3|log3g10|dlog] [--json]`
- 参数：`--profile` 缺省 display（缩略图已含输出变换）；auto 按当前片段名识别；`--json` JSON 输出
- 输出：`source`, `clip_name`, `timecode`, `profile`, `exposure`, `zones`, `verdicts`, `summary`
