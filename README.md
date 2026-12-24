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
| `tests/` | 测试（合成样本，真实剧组数据不入库） |

## 第三方库

`workbench/libs/` 随附以下前端库，许可证声明保留在各自文件头：

- html2canvas 1.4.1 — MIT
- jsPDF 2.5.1 + jsPDF-AutoTable 3.5.31 — MIT
- PDF.js (pdf.min.js / pdf.worker.min.js) — Apache License 2.0（Mozilla）
- SheetJS xlsx.full.min.js — Apache License 2.0（SheetJS，文件头未带完整声明，来源 sheetjs.com）

## 说明

- 个人工具，按现状提供，**不承诺支持与响应时限**。提 Issue / PR 前请看 [CONTRIBUTING.md](CONTRIBUTING.md)，尤其欢迎各剧组场记单格式适配（请用合成/脱敏数据，不要上传真实剧组素材）。
- 许可证：[MIT](LICENSE)。
