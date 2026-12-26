# 英文表头合成样本（2026-12-26）

全虚构数据，不是任何剧组的真实单据。验证英文表头的场记单、摄影单与
Silverstack 导出能被同一套解析器读入并合并（双语化第 6 批）。

## 输入
- `01-script-report-synthetic.csv`：英文场记单表头（Scene No. / Shot No. /
  Take No. / File Name / Camera / Rating / Shot Size / Int/Ext / Description /
  Remarks），3 条，含 OK/NG/KEEP。
- `02-camera-report-synthetic.csv`：英文摄影单表头（Clip Name / Camera ID /
  Lens / Focal Length / T-Stop / Frame Rate / White Balance / Shutter Angle
  等），3 条。设计意图：C001/C002 两边都有应匹配；C003 只有场记单；
  C004 只有摄影单。
- `03-silverstack-export-synthetic.csv`：Silverstack 英文导出列，2 条 mov
  加 1 条 wav 录音，含 Label / TC Start / Duration / Shooting Day 等。

## 复跑
`python3 -m unittest tests.test_english_headers -v`（项目根目录），或
`./jdit sheets merge --script <01> --camera <02> --out <合并.csv> --date 2026-12-26`
（有未匹配行，退出码 1 属预期）。
