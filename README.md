# J-DIT

中文 | [English](README.en.md)

影视 DIT 现场工具：把每天收工后的杂活——合并场记单与摄影技术参数单、整理素材检索表、校验拷贝完整性——收进一个本地工具里。界面、命令行、MCP 共用同一套引擎和判定口径，原始文件只读，异常不静默。

作者是做了约 20 年影视、现在干 DIT 的 Jamie。这个工具先在自己的剧组里跑通，再公开出来。

![J-DIT Workbench 合并场记单与摄影单（合成数据）](docs/images/workbench-merge.png)

## 功能

- **合并场记单**：场记单 + 摄影单按卷号/Clip 合并，未匹配和冲突逐条列出；成绩口径 OK / KP / KEEP（含 NG/OK 这类组合）算 OK 条，NG 红、OK 绿、KEEP 黄。导出合并结果 CSV、OK 清单、Silverstack 元数据导入 CSV、Drylab Set Report。每条素材有稳定内部 ID（JD-ID，`JD1-` 开头，由拍摄日+卷号+Clip 生成，改场镜条不变）。
- **素材检索表**：导入 Silverstack 导出的 CSV，逐日累积、按 JD-ID 去重更新，导出检索表，支持按场/卷/机位/日期搜索。
- **文件数据校验**：源/目标目录逐文件比对（大小、哈希），差异标红；生成与核对 ASC MHL v2.0 清单（`ascmhl/` 历史链）。
- **Analyzer**：静帧曝光、色偏分析与判定。
- **批量重命名**（`J-DIT重命名/`）：先出计划、确认后两阶段执行，可撤销。
- **CLI + MCP**：51 条命令（`./jdit capabilities` 看全部），每条支持 `--json`；MCP server 供 AI agent 调用同一套引擎。
- **摄影机参数异常检查**：同一场次+同一机位内比 ISO/色温/TStop/焦段，突变的列清单（Workbench「参数检查」弹窗或 `./jdit sheets check-params`），只列不改。
- **Silverstack 接线**（`lua/`）：Silverstack Lab/XT 9.2+ 任务完成后 Lua 自动归档 CSV 进日期包、更新检索表、有两张单自动合并；拷卡校验仍人工，不碰擦卡。
- **更新日志**：Workbench「数据」菜单或 `./jdit changelog` 随时看最新版改了什么。

## 现状与诚实边界

- 以 macOS 为主，CLI 部分在 Linux 也可跑。
- 文档、界面与代码注释已双语化：英文版与中文版并列（文档 `*.en.md`，界面可切中文/English/双语，注释中文保留、英文并列）。豁免：`J-DIT重命名/original/批量重命名.v0.py` 是历史快照（差分测试的基准），不翻译、不改动；测试数据字符串、样本内容与第三方库同样不翻。
- 场记单/摄影单格式来自国内剧组。你的单子格式不一样，正是这个项目最想要的贡献：开 Issue 附合成或脱敏样本。
- 个人工具，按现状提供，**不承诺支持与响应时限**。

## 语言与外观设置

- **Workbench**：工具栏齿轮「系统设置」切换界面语言（中文 / English / 双语，默认双语）与界面颜色（自动跟随系统 / 明亮 / 暗色），选择保存在本机浏览器。
- **Analyzer / 重命名 GUI**：各自的「系统设置」入口切换语言（中文 / English / 双语，默认中文）与颜色（自动 / 明亮 / 暗色），保存在用户配置目录 `gui-settings.json`，重启生效。
- **CLI**：全局 `--lang zh|en`（默认中文，环境变量 `JDIT_LANG` 可设）；`--json` 键名、枚举值、退出码与导出 CSV 表头不随语言变。
- 脚本输出（Lua / 安装与打包脚本）中英并列；英文表头的场记单/摄影单可直接合并（合成样本见 `tests/fixtures/english-headers-20261226/`）。

## 怎么装、怎么跑

依赖：Python 3.9+；engine 命令与 MCP 需要 Node.js；`analyze` 另需 numpy + Pillow。macOS 为主，CLI 部分在 Linux 也可跑。

```bash
git clone https://github.com/346338671-ui/J-DIT.git
cd J-DIT
./jdit doctor          # 环境自检，逐项确认
./jdit --version
```

Workbench 界面：

```bash
python3 workbench/verify_server.py   # 本地服务，浏览器打开 http://127.0.0.1:8765
```

也可以直接用浏览器打开 `workbench/J-DIT_Workbench.html`（校验模块需要本地服务才能选文件夹跑哈希）。

## CLI 例子

```bash
# 合并场记/摄影单（--date 是拍摄日，进 JD-ID 身份）
./jdit sheets merge --script 场记单.csv --camera 摄影单.csv --out 合并.csv --date 2026-01-01

# 导出 OK 清单
./jdit sheets export ok-list --merged 合并.csv --out OK清单.csv

# 生成 ASC MHL 清单并核对
./jdit verify mhl create /Volumes/素材盘/A001
./jdit verify mhl check --mhl 清单.mhl --dir /Volumes/素材盘/A001

# 看更新日志
./jdit changelog --latest
```

完整命令见 `cli/README.md`，设计说明见 `docs/J-DIT-CLI命令清单设计.md`，给 AI agent 的使用说明见 `cli/SKILL.md`。

## App 下载

macOS App 打包版 v0.2.0 已发布：[Release 页面](https://github.com/346338671-ui/J-DIT/releases/tag/v0.2.0)，或直接下载 [J-DIT-Workbench-v0.2.0.zip](https://github.com/346338671-ui/J-DIT/releases/download/v0.2.0/J-DIT-Workbench-v0.2.0.zip)。解压后把 App 拖到「应用程序」即可用，不用装 Python。

- 仅支持 Apple 芯片（arm64），Intel Mac 不能运行。
- App 未做 Apple 公证，首次打开会被 Gatekeeper 拦：右键 App 选「打开」再点「打开」，或到「系统设置 → 隐私与安全性」点「仍要打开」。
- SHA-256：`82244a2cb2282720efe2d19480b79f3288c1f75341babf7c422ed683d2ea4c2d`

## 二进制文件说明

本仓库首版未包含两个二进制文件：重命名工具图标 `J-DIT重命名/J-DIT重命名.icns` 与合成样本输出 `tests/fixtures/mcp-smoke-20261218/输出-素材检索表.xlsx`（可由工具再生）。缺失不影响源码使用与测试逻辑。

## 目录

| 目录 | 内容 |
|---|---|
| `workbench/` | Workbench 界面（单文件 HTML）+ 本地校验服务 |
| `cli/` | CLI 入口与命令注册表 |
| `engine/` | 共享引擎 + MCP server |
| `analyzer/` | 静帧分析 |
| `J-DIT重命名/` | 批量重命名工具 |
| `lua/` | Silverstack onFinish 接线 + DaVinci Resolve 脚本 |
| `docs/` | 设计说明、同步流程、未来系统蓝图（中英成对） |
| `tools/` | 维护脚本（更新日志注入等） |
| `tests/` | 测试（合成样本，真实剧组数据不入库；含英文表头样本） |

## 文档中英对照

| 中文 | English |
|---|---|
| `README.md` | `README.en.md` |
| `CHANGELOG.md` | `CHANGELOG.en.md` |
| `CONTRIBUTING.md` | `CONTRIBUTING.en.md` |
| `cli/README.md`、`cli/SKILL.md` | `cli/README.en.md`、`cli/SKILL.en.md` |
| `engine/README.md` | `engine/README.en.md` |
| `docs/J-DIT-CLI命令清单设计.md` | `docs/J-DIT-CLI-Command-Design.en.md` |
| `docs/同步流程.md` | `docs/Sync-Process.en.md` |
| `docs/未来系统蓝图.md` | `docs/Future-System-Blueprint.en.md` |
| `lua/Silverstack安装说明.md` | `lua/Silverstack-Install.en.md` |
| `workbench/使用说明.txt` | `workbench/User-Guide.en.txt` |
| `J-DIT重命名/使用说明.txt`、`J-DIT重命名/API_CONTRACT.md` | `J-DIT重命名/User-Guide.en.txt`、`J-DIT重命名/API-CONTRACT.en.md` |
| `J-DIT重命名/scripts/BUILD.md`、`J-DIT重命名/tests/README.md` | `J-DIT重命名/scripts/BUILD.en.md`、`J-DIT重命名/tests/README.en.md` |

## 第三方库

`workbench/libs/` 随附以下前端库，许可证声明保留在各自文件头：

- html2canvas 1.4.1 — MIT
- jsPDF 2.5.1 + jsPDF-AutoTable 3.5.31 — MIT
- PDF.js (pdf.min.js / pdf.worker.min.js) — Apache License 2.0（Mozilla）
- SheetJS xlsx.full.min.js — Apache License 2.0（SheetJS，文件头未带完整声明，来源 sheetjs.com）

## 参与贡献与许可证

- 提 Issue / PR 前请看 [CONTRIBUTING.md](CONTRIBUTING.md)，尤其欢迎各剧组场记单格式适配（请用合成/脱敏数据，不要上传真实剧组素材）。
- 许可证：[PolyForm Shield 1.0.0](LICENSE)（源码可见）。可以免费使用、修改、分发，包括用在自己干活的商业现场；不能拿去做与 J-DIT 竞争的产品。v0.2.0 及更早版本为 MIT 许可证，保持不变。J-DIT 名字与图标不随代码授权。
- 开放格式规范文本（`docs/J-DIT开放格式规范.md` 与英文版）采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 授权，可复制、传播、改编（包括商业用途，须注明出处）；CC BY 4.0 只覆盖规范文本，不覆盖软件代码，名字与图标不随规范授权。
