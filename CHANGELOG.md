# J-DIT 更新日志

最新版在最上。未打包的改动记在「未发布」段，打包发布时改成版本号+日期。
每版分「新增 / 变更 / 修复」三类，没有的类不写。

## 未发布

### 修复

- Workbench 白屏：界面翻译对已翻译文本无条件重复赋值，同值赋值仍产生 DOM mutation，被 MutationObserver 异步回调反复自触发形成无限循环冻死页面。所有翻译/设置赋值改为同值不写（textContent、title/placeholder/aria-label、aria-checked、data-theme、html lang），observer 回调合并同批节点并丢弃自身翻译产生的 mutation 记录。新增防回归测试断言赋值守卫。
- 语言选项标签固定母语名：系统设置里「中文」按钮在英文界面显示成 Chinese，现三界面（Workbench/Analyzer/重命名）语言选项统一固定显示「中文 / English / 双语」，不随界面语言变。

### 变更

- Workbench 界面去模板味：新增界面规范 `docs/界面规范.md`（英文版 `docs/UI-Guidelines.en.md`），视觉层按规范收拾——间距统一 4/8/12/16/24/32/48 刻度、组内紧组间松；圆角分级（面板 16/菜单 12/按钮输入 8/表格 4/徽标全圆，内层随外层）；边框改发丝线、分区靠留白与面色差、阴影轻柔；按钮分层级（主实心/次描边/危险红字/工具图标安静），模块胶囊未选中段去实体面、选中段与导出主按钮的实体凸起保留；表头与分区标题降字重、辅助文字弱化可读、统计核心数字放大等宽对齐、卷号在明亮模式不再近乎看不见。核心功能逻辑不动，中文/English 与明亮/暗色两模式同套令牌。
- 许可证变更（2026-12-28）：v0.2.0 之后的版本由 MIT 改为 PolyForm Shield 1.0.0（源码可见）——可免费使用、修改、分发，包括商业现场自用；禁止拿去做与 J-DIT 竞争的产品。v0.2.0 及更早版本保持 MIT。J-DIT 名字与图标不随代码授权。

- README 补 App 下载入口：v0.2.0 Release 链接、附件 `J-DIT-Workbench-v0.2.0.zip` 直链与 SHA-256 校验和，注明仅 Apple 芯片（arm64）、未公证首次打开需右键「打开」。
- README 演示图更新：`docs/images/workbench-merge.png` 换成当前界面截图（中文、暗色，系统设置齿轮、凸起按钮、JD-ID 列与成绩颜色可见，虚构演示数据）；英文 README 改用英文界面图 `docs/images/workbench-merge.en.png`。

- Workbench 按钮凸起质感：明亮模式下工具栏按钮底色比工具栏还灰、看起来凹下去。全部按钮类（工具栏、弹窗、校验、项目栏 +、折叠按钮、模块胶囊、设置面板选项卡片）统一凸起：顶部内高光、底部轻投影、边框层次拉开，按下时才下沉；导出主按钮与胶囊选中段保持蓝色凸起。明亮/暗色两模式同一套令牌。实测反馈投影太飘、像漂浮，收成实体按键感：底部 2px 实边厚度、投影短而实（小偏移小模糊）、面色接近平面、高光克制，按下下沉保留。

- 删除界面「双语」语言档：Workbench/Analyzer/重命名语言只留中文 / English 两档，默认中文；旧版已存的双语选择（Workbench 浏览器 localStorage、两 GUI 配置文件）打开时自动迁移到中文，不白屏。更新日志弹窗随当前语言显示单份，不再中英连排。文档中英双份规矩不变。

## v0.2.0（2026-12-26）

### 新增

- macOS App 打包版：Workbench 以 `J-DIT-Workbench-v0.2.0.zip` 提供下载（GitHub Release 附件，含 App 与中英使用说明），解压后拖到「应用程序」即可用，不用装 Python。App 未做 Apple 公证，首次打开会被 Gatekeeper 拦，需右键「打开」或在「隐私与安全性」里点「仍要打开」，说明文件里写了步骤与 SHA-256 校验和。

- 双语化（第 0–2 批）：公开文档中英成对，英文版并列命名（如 `README.en.md`）；CLI 51 条命令补齐英文描述，新增全局 `--lang zh|en`（默认中文，环境变量 `JDIT_LANG` 可设，`--lang` 优先），capabilities/schema/help 与错误提示按语言输出，`--json` 键名、枚举值与退出码不变；`skill export` 同时生成 `cli/SKILL.md` 与 `cli/SKILL.en.md`；MCP 4 个工具描述与 engine 错误信息中英并列；新增英文更新日志 `CHANGELOG.en.md`。界面语言切换与颜色模式见下条（第 3 批）。
- 未来系统蓝图：新增 `docs/未来系统蓝图.md` 与英文版 `docs/Future-System-Blueprint.en.md`（2026-12-26 初版），记录系统分层、安全模式（observe/operate/never）、读回确认、证据分级、双路线与分阶段路线。蓝图是方向文档不是实施承诺，未批准项不自动进入开发。
- 双语化（第 3 批，Workbench 界面）：工具栏新增「系统设置」齿轮按钮，设置面板可切换界面语言（中文 / English / 双语，默认双语、现有双语标签原样保留）与界面颜色（自动跟随系统 / 明亮 / 暗色，三张预览卡片单选，暗色保持原外观，明亮模式完整适配面板/表格/弹窗/toast/菜单/详情，成绩颜色 NG 红 / OK·KP 绿 / KEEP 黄两模式一致）；选择保存在本机浏览器，自动模式实时跟随系统外观。界面文案走中英字典（静态 `data-i18n` + 动态 `t(key)`），更新日志弹窗随语言显示中文版/英文版（双语档中英连排）；导出 CSV 表头、Silverstack 导入格式与数据值不随界面语言变。
- 双语化（第 4 批，Analyzer + 重命名 GUI）：两个 Tkinter 界面新增「系统设置」入口，可切换界面语言（中文 / English / 双语，默认中文、原有界面不变）与界面颜色（自动跟随系统 / 明亮 / 暗色，启动时检测系统外观，检测不到默认暗色并在设置里说明；Analyzer 明亮模式为完整亮色配色、暗色保持原达芬奇风格，重命名沿用苹果风格亮/暗两套）；选择保存在用户配置目录 `gui-settings.json`（两 GUI 共用），重启应用后生效，设置弹窗内有说明。界面文案全部进中英字典（Analyzer 173 条、重命名 86 条，含弹窗/状态栏/判定文案与参考标准全文），注释与 docstring 中英并列；数据值、重命名规则与文件名生成、导出/导入格式不随语言变，CLI 无 GUI 加载两模块时输出保持中文不变。
- 双语化（第 5 批，代码注释）：生产代码与测试的中文注释、docstring 全部中英并列（中文保留、英文加行；CLI/engine/MCP、Workbench 后端与原生壳、Lua 脚本、Analyzer 启动器、构建/安装脚本、主测试与重命名测试），Analyzer 启动器告警弹窗与 Workbench 原生壳弹窗/菜单文案同步中英并列。豁免：`J-DIT重命名/original/批量重命名.v0.py` 历史快照不翻（README 已注明），测试数据字符串、样本内容、第三方库不动。只改注释与弹窗文案，逻辑、数据格式、退出码不变。
- 双语化（第 6 批，收尾）：新增英文表头合成样本一套（`tests/fixtures/english-headers-20261226/`，场记单/摄影单/Silverstack 导出全虚构，中英说明成对），英文表头可直接合并——解析器补齐 Rating/Grade、Camera、Int/Ext、White Balance、Shutter Angle、Focal Length 优先等英文别名，并修三个误配（Clip Name 不再当条号、Focal Length 不再误配成成绩、Lens 类型不再冒充焦段）；Lua print、onFinish 助手输出、安装/重打包/build.sh 脚本 echo 全部中英并列；README 中英目录表与文档对照表更新，新增语言/颜色设置说明与 App 下载预告位置（链接待打包批填）；.gitignore 与 spec 注释双语。导出格式、数据值、退出码不变。
- 双语化完成总结（第 0–6 批）：公开文档中英成对、CLI `--lang zh|en` 与 SKILL/CHANGELOG 英文版、Workbench/Analyzer/重命名三界面语言（中文/English/双语）与颜色（自动/明亮/暗色）设置、代码注释与脚本输出中英并列、英文表头样本与解析适配，全部落地。豁免不变：历史快照 `J-DIT重命名/original/批量重命名.v0.py`、测试数据字符串、样本内容、第三方库不翻。

## v0.1.0（2026-12-26）

### 新增

- 摄影机参数异常检查：同一场次+同一机位内比 ISO/色温/TStop/焦段（合并数据有快门字段时也查，没有明确跳过），组内中位数为基准，阈值先宽后严（ISO 差≥2 档、色温差>800K、光圈差≥2 档、焦段差≥2 倍），只列清单不改数据。Workbench 工具栏「参数检查」弹窗可看可导出 CSV；CLI `./jdit sheets check-params --merged <合并.csv>`（第 51 条命令，阈值可调，有异常退出码 1）。合并 CSV 新增 colorTemperature/zoom 两列，色温和焦段不再丢。

- Silverstack Lab/XT Lua onFinish 接线（`lua/silverstack_jdit_onfinish.lua` + `lua/jdit_onfinish.py`，安装见 `lua/Silverstack安装说明.md`）：Silverstack 9.2+ 拷卡/备份任务成功结束后自动把导出 CSV 复制归档进项目日期包、更新累积素材检索表，日期包里有场记单+摄影单时自动合并；每次运行在项目 `exports/` 留报告。拷卡与校验仍人工，脚本不删不移不改原始素材与源 CSV，不碰擦卡；任务失败、找不到 CSV、配置没填都明确报错。
- 素材稳定内部 ID（JD-ID）：每条素材按「拍摄日+卷号+Clip」生成不变的内部编号（`JD1-` 开头），合并结果 CSV 与 OK 清单末尾新增 JD-ID 列，合并表里也能看到这一列；素材检索表成品格式与 Silverstack 导入 CSV 不加列，格式不变。
- 更新日志：Workbench「数据」菜单里新增「更新日志」，点开最新版在最上、可滚动看历史；终端 `./jdit changelog` 看全部、`./jdit changelog --latest` 只看最新版。内容以仓库根目录 `CHANGELOG.md` 为单一事实源，界面内嵌由脚本生成，离线打开单文件也能看。

### 变更


- 合并结果行改用 JD-ID 作行标识，不再用每次合并都变的临时编号；已保存的 ID 优先，事后修正场/镜/条/卷号不重新生成。没有 Clip 的行给临时 ID 并标记，补齐 Clip 后自动升级。
- 素材逐日累积改按 JD-ID 去重：同一条素材内容变了会更新原行（报告更新条数），没变算重复；旧数据首次打开自动补生成 ID 并存回，项目包/日期包/整库备份/自动备份都带 ID。
- CLI `sheets merge` 新增 `--date`（拍摄日，是 JD-ID 身份的一部分）；`material search` 结果带 `jd_id` 且可按 JD-ID 搜索；合并、Silverstack 导出、素材累积、OK 清单、素材检索表构建的未匹配/异常清单都带 JD-ID。
- 同一个 JD-ID 但 TC 或场/镜/条对不上时报「ID 冲突」进异常清单（界面差异列、CLI 退出码 1 并列清单），不静默合并，也不用序号后缀糊弄过去；冲突行在累积时不覆盖原行，等人工核对。
