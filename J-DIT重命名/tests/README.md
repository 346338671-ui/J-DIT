# J-DIT重命名 v1 测试套件

仅使用 **标准库 unittest**（pytest 未安装），目标解释器为打包/运行环境：

```bash
/Library/Frameworks/Python.framework/Versions/3.10/bin/python3 tests/run_all.py
```

也支持在 `tests/` 目录内 `python3 run_all.py`，以及只跑指定模块：

```bash
.../python3 tests/run_all.py test_diff_naming test_gui_smoke
```

- 退出码：`0` = 无 FAIL/ERROR（允许 SKIP，汇总会显著标出）；`1` = 存在失败。
- 汇总含每个模块的 PASS/FAIL/ERROR/SKIP 数量、通过率、失败用例 id、跳过原因。
- GUI 用例使用隐藏 `tk.Tk()` + `create_app(root)`，结束 `close()/destroy()`；异步用例带
  `root.after` 超时兜底，不会挂住主进程。

## 文件与职责

| 文件 | 内容 |
|---|---|
| `_support.py` | v0 reference（AST 单函数提取）、Stub 变量、规范 case → v0 kwargs / v1 NamingRule 适配、v1 加载与静态导入契约检查、失败信息格式化 |
| `test_v0_snapshot.py` | v0 reference 行为快照（不依赖 v1）：把 v0 的 strip / `int()` 静默跳过 / `{n}` 只看「应用计数」等怪癖用人工推导的期望值钉死，保证差分基准可信 |
| `test_diff_naming.py` | v0 vs v1 大规模差分 fuzz：**8320 组**逐字符比对（33 条人工规则 × 21 个文件名 × 2 计数器 = 1386；随机 6000；位置/扩展名/计数开关/多文件计数序列专项 934），失败时打印完整 rule + filename + counter + 双方结果；另有「故意改坏 v1 → 比对必须发现」的自检用例 |
| `test_01_contract.py` | 模块导入不建 Tk 根窗口（独立子进程验证）、第 3/6 节符号与字段、常量、`create_app(root)` |
| `test_regressions.py` | 本轮 reviewer must-fix 回归更新 3 条既有断言（realpath 导入归一、回滚两阶段不再断言 rename 调用次数、如实回滚文案）+ 新增 10 条 BUG-1~BUG-9 专项用例（A 撤销链式、B 撤销互换、C 互换+回滚部分失败无损、D stderr=None、E 撤销旧路径被占用、F realpath 同组重名、G 断链软链 lexists、H NUL 目标 ValueError 回滚、I 冲突清单 20 条上限、J `_flip_ascii_case` 仅翻转 ASCII）；含 P3 竞态回归 `ClearDuringImportRaceTest`（扫描中清空→旧结果不回填；不清空→正常回填，隐藏 Tk 根窗口）。契约第 4 节 #1-#6、#18-#20 的逻辑层断言：仅大小写改名、两阶段回滚（3 种失败注入点/交换/链式）、非法起始数字、非法字符、同批重名预检、多目录、大小写探测、导入去重、执行前二次校验 |
| `test_gui_smoke.py` | v1.1.3 异步预览回归（契约 §6-29）：`test_checkbox_click_handler_is_fast`（3000 文件 invoke<10ms 且不同步算）、`test_async_result_lands_and_drops_stale`（连点只渲染最后一次、seq 单调）、`test_post_to_ui_uses_queue_not_tk`（只入队、主线程消费后继续轮询）、`test_worker_does_not_touch_tk`（快照/渲染在主线程，投递来自 worker）、以及灰化交互/提示/防抖的异步改造；v1.1.2 勾选响应回归（契约 §6-28）：`test_count_checkboxes_never_disabled`（启动/开/关均不禁用）、`test_enable_count_toggle_updates_preview_immediately`（真实控件 invoke 后同步刷新）、`test_per_rule_checkbox_click_always_responds`（总开关关闭时 5 个应用计数每击均翻转+提示）、`test_master_switch_hint_lifecycle`、`test_text_input_still_debounced`（防抖只保留给文本框）；v1.1.1 总开关回归（契约 §6-27）：`test_enable_count_is_master_switch`、`test_invalid_start_counter_hint_in_status`（开/关两向）、`test_enable_count_toggle_updates_preview_immediately`（真实控件 invoke + 防抖 tick + 5 个应用计数灰化同步）；另有纯逻辑口径不变用例 `MasterSwitchPureLayerTest`。契约第 2 节界面必须保持不变 + 第 4 节 #7-#15：防抖合并、原地更新、滚动恢复、300 行截断与全量冲突统计、列宽自适应、标题字体、minsize、撤销汇报/LIFO/50 上限、状态栏文案、面板主线程 + 后台扫描、快捷键、Tk 回调异常兜底 |

## 关键设计

1. **绝不 import v0**：`original/批量重命名.v0.py` 顶层会建 Tk 根窗口并 `mainloop()`。
   `_support.v0_generate_function()` 用 `ast.parse` 只截取 `_generate_new_name` 定义再
   `compile/exec`，变量对象用只提供 `.get()` 的 `StubVar` 代替。
2. **v1 加载**：`importlib.util.spec_from_file_location`（文件名含中文）。加载前做静态检查：
   仍是 v0 基线 → 整类 SKIP（并提示等待 v1）；语法错误/顶层建 Tk/缺符号 → FAIL 并给出原因。
3. **失败信息即最小复现**：差分不一致会打印规范 case 全量、文件名、计数器、v0 期望与 v1 实际。

## 已知限制

- NSOpenPanel 的**真实弹窗**无法无人值守点击；第 4 节 #14 以「`_pick_paths` 在主线程被调用 +
  目录扫描在后台线程完成并回填」行为断言。
- 「列宽随窗口自适应」需要真实窗口尺寸；无窗口环境会 SKIP（本机可正常测量）。
- 撤销栈按契约没有模块级 API，用例通过 `App._push_undo/do_undo/_undo_stack` 断言 LIFO 与 50 组上限。

## 当前状态

对 `J-DIT重命名.py`（v1.1.3 定稿，sha256 `5145881b…cd0de3`）：**116 个用例全部通过，0 失败 0 跳过**（含 P3 竞态 2 例 + reviewer must-fix 专项 10 例 + 计数交互/异步预览 9 例）。
