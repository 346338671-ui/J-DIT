# J-DIT 引擎 + MCP

引擎逻辑直接加载 `workbench/J-DIT_Workbench.html` 里的解析/合并函数，与界面同一套，单一事实源。依赖 Node.js。

## MCP server（供本机 AI agent 调用）

```bash
node engine/jdit-mcp-server.js   # stdio, JSON-RPC 2.0
```

4 个工具：

| 工具 | 作用 | 参数 |
|---|---|---|
| `merge_sheets` | 合并场记单与摄影场记单，返回匹配统计与未匹配清单 | `script_file`、`camera_file`、`out_file?`（合并 CSV） |
| `material_index_export` | Silverstack 导出的 CSV（可多份）整理为素材检索表 XLSX | `csv_files[]`、`out_file` |
| `verify_files` | 校验两个文件夹一致性（小文件拷贝核对） | `source_dir`、`target_dir`、`mode?`（`hash` 大小+SHA-256 / `size` 仅大小） |
| `silverstack_export` | 合并后导出 Silverstack 可识别的元数据导入 CSV | `script_file`、`camera_file`、`out_file`、`shooting_date?` |

输入只接受 CSV/XLSX 等表格文件；传 PDF/图片或解析出 0 条会明确报错（手写扫描件需先转录成 CSV），不会静默返回空结果。原始文件只读，产出写新文件。

配置示例（Codex `~/.codex/config.toml`）：

```toml
[mcp_servers.j_dit]
command = "node"
args = ["/path/to/J-DIT/engine/jdit-mcp-server.js"]
```

Claude Desktop / Cursor / Qoder / Trae 等：在 MCP 设置里添加 stdio server，command=node，args 同上（路径按实际位置改）。

## CLI 入口

同一套能力也有命令行版（50 条命令，含场记 inspect/列映射/OK 清单、素材检索表累积与搜索、校验 scan/hash/MHL、Analyzer、备份恢复）：

```bash
./jdit doctor          # 自检
./jdit capabilities    # 全部命令
./jdit sheets merge --script 场记单.csv --camera 摄影单.csv --out 合并结果.csv
```

详见 `cli/README.md` 与 `cli/SKILL.md`。固定退出码：0 成功 / 1 业务异常清单弹人工 / 2 参数错误 / 3 文件或格式问题 / 4 冲突需人工。

## 命令行引擎（旧入口，保留兼容）

```bash
node engine/jdit-engine.js merge --script 场记单.xlsx --camera 摄影单.csv --out 合并结果.csv
```

输出匹配统计与未匹配清单（JSON）。新用法优先走 CLI 或 MCP。
