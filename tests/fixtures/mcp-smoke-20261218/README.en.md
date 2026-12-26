# MCP synthetic test fixture (2026-12-18)

These are not any production's real reports. They are minimal synthetic data made up to verify J-DIT's four MCP tools.

## Inputs
- `01-场记单-合成测试.csv`: 3 rows, A001C001/A001C002/A001C003, with OK/NG, Comment, Notes.
- `02-摄影场记单-合成测试.csv`: 3 rows, A001C001/A001C002/A001C004, with camera position, focal length, ISO, aperture, FPS.
  - Design intent: C001/C002 exist on both sides and should match; C003 is script-only; C004 is camera-only.
- `03-Silverstack导出-合成测试.csv`: 2 mov rows simulating Silverstack export columns (Name/File Type/Camera/Scene/Shot/Take/Reel/Tape/File Size/Shooting Day, etc.).
- `verify-src/` and `verify-dst/`: a.txt identical; sub/b.txt same size, different content (world! vs worle!), verifying SHA-256 catches it.

## Outputs (generated in a real run)
- `输出-合并结果.csv`: merge_sheets result, matched 2 / script_only 1 / camera_only 1.
- `输出-Silverstack导入.csv`: silverstack_export result, 4 rows.
- `输出-素材检索表.xlsx`: material_index_export result, 2 clips, 1 group (generated after the fix).

## Re-running
From the J-DIT root, run node engine/jdit-mcp-server.js (stdio MCP) or call the engine functions directly, pointing inputs at the files in this directory.
