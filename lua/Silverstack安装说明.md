# Silverstack Lab × J-DIT onFinish 安装说明

拷卡/备份任务在 Silverstack 里成功结束后，自动把导出的 CSV 归档进 J-DIT
日期包、更新累积素材检索表、（有场记单+摄影单时）自动合并。
**拷卡与校验仍是人工的**：脚本只做完成后的归档与数据处理，不删、不移、
不改原始素材和源 CSV，不碰擦卡决定。任务失败或找不到 CSV 会明确报错。

要求：Silverstack XT 或 Lab **9.2+**（Lua 脚本功能 9.2 才有）；Mac 上有
J-DIT（桌面 `~/Desktop/J-DIT`）和已建好的 J-DIT 项目
（`./jdit project init <项目目录> --name <片名>`）。

## 一、改脚本配置（只改三行）

打开 `lua/silverstack_jdit_onfinish.lua`，顶部 `CONFIG`：

| 配置 | 填什么 |
|---|---|
| `jdit_home` | J-DIT 根目录，默认 `~/Desktop/J-DIT`，不在桌面改实际路径 |
| `project_dir` | **必填**，J-DIT 项目目录绝对路径，如 `/path/to/某片-JDIT项目` |
| `shooting_date` | 一般留空（从 CSV 的 Shooting Date 读）；CSV 没日期列时填 `YYYY-MM-DD` |

`script_sheet` / `camera_sheet` 一般留空：助手自动在日期包 `sheets/` 里按
文件名找含「场记」（非摄影）和「摄影」的 CSV/XLSX。场记单还没转录放进去时，
合并会跳过并在报告里明确写缺哪张单，归档和检索表照常做。

## 二、把脚本放进 Silverstack

1. Silverstack 里打开脚本编辑器（Script Editor），新建脚本，位置选
   **Shared**（跨项目可用）或 **Project**（只跟当前 Silverstack 项目走）。
2. 把 `silverstack_jdit_onfinish.lua` 全文粘进去保存。第一行
   `-- sst: post-step` 是上下文标记，别删——删了 workflow 里选不到它。
3. 编辑器里如有语法校验报错先别启用，把报错截图发回来。

## 三、挂到 workflow 上

1. 编辑拷卡/备份的 workflow，加一个 **post-step（脚本）** 步骤，选刚存的脚本。
2. post-step 的 **Working Path** 指向 Silverstack 导出 CSV 的目录：
   workflow 里要有 CSV 导出步（导出含 Name、Reel/Tape、Shooting Date 等列的
   元数据 CSV），Working Path 就填那个导出目录。助手只认这种表头的 CSV，
   场记单之类的 CSV 不会被误认。
3. Input Files 选目的地（destination）即可，脚本只记录素材数、不读素材文件。
4. 保存 workflow。之后每次任务成功结束自动跑；任务失败时脚本明确报错、
   不做任何归档。

## 四、跑完看哪里

- 日期包 `days/<拍摄日>/material/`：归档的 CSV 副本（同名同内容不重复拷，
  同名不同内容加时间戳，绝不覆盖）。
- `days/<拍摄日>/exports/素材检索表-累积.xlsx`：更新后的累积检索表。
- `days/<拍摄日>/exports/合并结果.csv`：自动合并结果（有两张单时）。
- 项目 `exports/J-DIT-onFinish-<时间>.json`：每次运行的完整报告。
- Silverstack jobs 视图右侧栏看 post-step 状态：有未匹配/ID 冲突/缺单时
  会标红或在报告里写明，等人工确认，脚本不擅自处理。

## 五、先手动验一遍（不进 Silverstack 也能测）

```bash
cd ~/Desktop/J-DIT
python3 lua/jdit_onfinish.py --working-path <放了Silverstack导出CSV的目录> \
    --project <J-DIT项目目录>
```

退出码：0 全好；1 已处理但有未匹配/冲突/任务失败需人工看；3 没处理成
（无 CSV、项目不对等），原因在输出和报告里。
