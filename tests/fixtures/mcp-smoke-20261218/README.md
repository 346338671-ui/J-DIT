# MCP 合成测试样本（2026-12-18）

这些不是任何剧组的真实场记单，是缪斯为验证 J-DIT MCP 四个工具临时编的最小合成数据。

## 输入
- `01-场记单-合成测试.csv`：3 条，A001C001/A001C002/A001C003，含 OK/NG、Comment、Notes。
- `02-摄影场记单-合成测试.csv`：3 条，A001C001/A001C002/A001C004，含机位、焦段、ISO、光圈、FPS。
  - 设计意图：C001/C002 两边都有应匹配；C003 只有场记单；C004 只有摄影单。
- `03-Silverstack导出-合成测试.csv`：2 条 mov，模拟 Silverstack 导出列（Name/File Type/Camera/Scene/Shot/Take/Reel/Tape/File Size/Shooting Day 等）。
- `verify-src/` 与 `verify-dst/`：a.txt 相同；sub/b.txt 同大小不同内容（world! vs worle!），验证 SHA-256 能抓出。

## 输出（实测生成）
- `输出-合并结果.csv`：merge_sheets 结果，matched 2 / script_only 1 / camera_only 1。
- `输出-Silverstack导入.csv`：silverstack_export 结果，4 行。
- `输出-素材检索表.xlsx`：material_index_export 结果，2 条素材、1 组（修复后生成）。

## 复跑
在 J-DIT 根目录用 node engine/jdit-mcp-server.js（stdio MCP），或直接调 engine 函数，输入指向本目录文件即可。
