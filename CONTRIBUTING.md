# 参与 J-DIT

J-DIT 是个人维护的影视 DIT 现场工具，欢迎反馈和改进，但不承诺响应时限。

## 提 Issue

请写清：用的模块（Workbench / CLI / Analyzer / 重命名）、操作系统、输入文件格式（场记单/摄影单的列名即可，**不要上传真实剧组素材、场记单或摄影单原件**，请用脱敏或合成数据复现）、期望结果与实际结果。

## 特别欢迎的方向

- **各剧组场记单 / 摄影技术参数单格式适配**：不同剧组的列名、列顺序、成绩写法（OK / KP / KEEP / NG 及组合）差异很大。带合成样本和列映射说明的适配最容易被合并。
- Silverstack / DaVinci Resolve 导出格式的兼容性反馈。
- ASC MHL 校验与其它工具的互通验证。

## 提 PR

1. 先跑测试：`python3 -m unittest discover -s tests -v`（重命名工具在 `J-DIT重命名/tests/` 下单独跑）。
2. 改了行为就同步更新 `CHANGELOG.md`，并跑 `python3 tools/sync-changelog.py` 把日志注入 Workbench 界面。
3. 测试只能用合成样本，真实拍摄数据不要提交进仓库（`.gitignore` 已拦截 `tests/fixtures/real-*/`）。
4. 保持口径一致：成绩判定、校验判定、导出格式在界面、CLI、MCP 三处同口径，改一处要查另外两处。
