#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
J-DIT Analyzer v4.9 - 独立窗口实时分析工具（引擎）
================================================
作者：Jamie

v4.9 更新（本次）：
  1. 三视图与主视图同框：共享"画面区域"取代共享缩放——四个视图显示
     同一画面区域（各自适配自己画布，"同一画面，只是小一点"），
     缩放/平移同步作用于所有视图的取景框
  2. 切换提速：分析域切换改为后台重算（UI 即时响应，数值约 0.1-0.5 秒
     后到达，随源图分辨率变化）；布局切换改为控件复用重排（即时，
     不再销毁重建）
  3. 显示域自动匹配项目色彩科学：读取达芬奇项目设置 colorSpaceOutput
     （Rec.709 Scene / 709-A / γ2.4 / γ2.2 / sRGB…），18% 灰参考值与
     EV 解码曲线随项目输出自动切换；HDR / Log 输出给出不适用警告

v4.8 更新：
  1. 布局增至 5 种（只增不减）：2×2 等大 / 源图左大·右列三小 /
     源图右大·左列三小 / 源图上大·下排三小 / 源图下大·上排三小
  2. 修复窗口越界 bug：恢复的位置/尺寸现在按屏幕钳制——
     此前状态文件异常会让窗口停在屏幕外，底部（评价面板+工具栏）
     被"裁掉"看不见；这是"信息显示和工具栏消失"的根因
  3. 修复窗口尺寸记忆失效：恢复的尺寸此前被启动默认值覆盖

v4.7 更新：
  1. 四视图画面全部为原始画面：优先显示源文件原图（原始分辨率）；
     视频素材显示达芬奇渲染图
  2. 布局可切换；每分区亮暗判定；实时调色双图架构（画面=源文件原图，
     数值=渲染图含调色；渲染图自动裁掉时间线黑边 letterbox）

v4.6 更新：
  1. 曝光 / 暗部评价面板：官方参考值 vs 画面实测（中灰 P50 / 黑位 P1），
     EV 偏差按各厂 Log 曲线官方公式精确解码换算
  2. 修正 v4.5 的 ARRI 参考值错误：0.391 是 LogC3（老机型）的 18% 灰；
     LogC4（ALEXA 35）的 18% 灰实为 0.2784（ARRI 官方白皮书公式计算）
  3. 取消 RGB 分列波形图，改为带参考/实测标记的亮度直方图

参考标准（详见界面"参考标准"按钮，全部经官方公式逐一验证）：
  - 显示域：随项目输出色彩科学自动匹配（弹窗顶部显示当前检测结果）
  - ARRI LogC4：18% 灰 0.2784；黑位 0.0929（95/1023）—— ARRI LogC4 白皮书（2022）
  - ARRI LogC3 EI800：18% 灰 0.3910；黑位 0.0928 —— ARRI LogC3 白皮书（SUP 3.x）
  - Sony S-Log3：18% 灰 0.4106（420/1023）；90% 白 0.5846（598/1023）—— Sony 技术概要
  - RED Log3G10：18% 灰 1/3；黑位 0.0916 —— RED 白皮书（2017）
  - DJI D-Log：18% 灰 0.3988；黑位 0.0929 —— DJI 白皮书（2017）
  - 分区边界（Log 域）= 中灰 ±2.5EV 按官方曲线精确编码计算
  - 肤色/高光/暗部目标范围：行业惯例（非官方强制标准，界面注明）

依赖：Python 3.10+ / numpy / Pillow / tkinter

English summary: J-DIT Analyzer v4.9 — standalone real-time zone-analysis
window for DaVinci Resolve (author: Jamie). Four views share one frame
region; the display domain auto-matches the project colour science;
exposure/shadow verdicts decode through each maker's official Log curve.
UI language (Chinese/English/bilingual) and appearance
(auto/light/dark) live in System Settings, persisted to the user config
directory and applied on restart. Requires Python 3.10+ / numpy /
Pillow / tkinter.
"""
import os
import sys
import re
import csv
import glob
import json
import time
import base64
import math
import queue
import hashlib
import threading
import traceback
import subprocess

VERSION = "4.9"

# ============================================================
# 双语（i18n）与系统设置：界面语言 + 界面颜色
# Bilingual UI (i18n) and system settings: UI language + appearance
# ------------------------------------------------------------
# 文案字典以中文模板为 key（gettext msgid 式），t() 按当前语言取文案；
# 新增界面字符串必须同时进 I18N_ZH / I18N_EN（tests/test_bilingual.py 校验
# key 一致、t() 引用存在、无字典外中文字符串）。
# 选择保存在用户配置目录 gui-settings.json，重启应用后生效。
# 只改界面文案：数据值、文件名生成、导出/导入格式不随语言变。
# UI text is keyed by its Chinese template (gettext-msgid style); t()
# renders by current language. New UI strings must land in both dicts
# (tests/test_bilingual.py audits key parity and stray literals).
# Choices persist in gui-settings.json under the user config directory
# and take effect on restart. Data values, generated file names and
# export/import formats never change with language.
# ============================================================
I18N_ZH = {
    '[{0}] [诊断] {1}\n': '[{0}] [诊断] {1}\n',
    'J-DIT Analyzer v{0} — DIT 分区分析': 'J-DIT Analyzer v{0} — DIT 分区分析',
    'ARRI Rec.709-A（γ1.95 幂函数，官方定义）': 'ARRI Rec.709-A（γ1.95 幂函数，官方定义）',
    'ITU-R BT.1886 官方换算': 'ITU-R BT.1886 官方换算',
    '幂函数 γ2.2': '幂函数 γ2.2',
    'IEC 61966-2-1（sRGB）官方分段函数': 'IEC 61966-2-1（sRGB）官方分段函数',
    'ITU-R BT.709 摄影机 OETF（官方公式）': 'ITU-R BT.709 摄影机 OETF（官方公式）',
    '项目输出为 HDR（{0}）：SDR 显示域参考不适用，数值仅供参考': '项目输出为 HDR（{0}）：SDR 显示域参考不适用，数值仅供参考',
    '项目输出为 Log/宽色域（{0}）：显示域参考不适用，建议按对应 Log 曲线评价': '项目输出为 Log/宽色域（{0}）：显示域参考不适用，建议按对应 Log 曲线评价',
    '未检测到': '未检测到',
    '未识别项目输出，按 BT.1886 γ2.4 假定': '未识别项目输出，按 BT.1886 γ2.4 假定',
    '显示域 (BT.1886 Gamma 2.4)': '显示域 (BT.1886 Gamma 2.4)',
    '官方': '官方',
    '18% 灰 = 48.9 IRE（0.18^(1/2.4)）；分区 25/75 IRE = 达芬奇 Lift/Gamma/Gain 官方作用区': '18% 灰 = 48.9 IRE（0.18^(1/2.4)）；分区 25/75 IRE = 达芬奇 Lift/Gamma/Gain 官方作用区',
    '18% 灰 0.2784（285/1023）；黑位 0.0929（95/1023）；1.0 = 灰上 +11.4EV——ARRI LogC4 白皮书（2022）': '18% 灰 0.2784（285/1023）；黑位 0.0929（95/1023）；1.0 = 灰上 +11.4EV——ARRI LogC4 白皮书（2022）',
    '18% 灰 0.3910（400/1023）；黑位 0.0928——ARRI LogC3 白皮书（SUP 3.x）': '18% 灰 0.3910（400/1023）；黑位 0.0928——ARRI LogC3 白皮书（SUP 3.x）',
    '18% 灰 0.4106（420/1023）；90% 白 0.5846（598/1023）；黑位 0.0929——Sony S-Log3 技术概要': '18% 灰 0.4106（420/1023）；90% 白 0.5846（598/1023）；黑位 0.0929——Sony S-Log3 技术概要',
    '18% 灰 1/3（341/1023）；黑位 0.0916；1.0 = 灰上恰好 +10EV——RED Log3G10 白皮书（2017）': '18% 灰 1/3（341/1023）；黑位 0.0916；1.0 = 灰上恰好 +10EV——RED Log3G10 白皮书（2017）',
    '18% 灰 0.3988（408/1023）；黑位 0.0929——DJI D-Log 白皮书（2017）': '18% 灰 0.3988（408/1023）；黑位 0.0929——DJI D-Log 白皮书（2017）',
    '高光': '高光',
    '中间调（含肤色）': '中间调（含肤色）',
    '暗部': '暗部',
    '中间调': '中间调',
    'ref_info': '【参考标准与数据来源】（v4.6：全表经官方曲线公式逐一验证）\n\n▎曝光 / 暗部评价方法\n• 中灰实测 = 画面亮度中位值（P50）\n  黑位实测 = 最暗 1% 像素基准（P1）\n  —— 全画面统计：画面中没有灰卡时，它代表整体曝光水平而非精确曝光点；\n     精确校准请在画面内放置 18% 灰卡\n• EV 偏差 = 按各厂 Log 曲线官方公式解码为场景线性后计算\n  log2(实测场景线性 / 0.18) —— 精确换算；\n  各 Log 曲线"每档增量"并非常数（如 LogC4 灰处约 0.056、趋上限约 0.065），\n  故不用"每档≈常数"近似\n• 判定阈值（工程惯例，非官方标准）：\n  —— 中灰 ±1/3EV 内正常；超 ±2/3EV 判偏亮/偏暗（配合截断→过曝/欠曝倾向）\n  —— 黑位 ±15 步（10bit 码值）内正常（含噪点底）；\n     超过 ±40 步为明显异常——偏低=压黑、偏高=抬黑（雾感）\n  —— 高光/暗部截断 ≥1% 提示溢出（0.2–1% 为轻微）；\n     截断 = 渲染图在 1.0/0.0 极值的像素占比（8bit 渲染估计值）\n\n▎各域官方参考锚点（18% 中灰 / 黑位 / 分区界）\n• ARRI LogC4（ALEXA 35）：中灰 0.2784（285/1023）· 黑位 0.0929（95/1023）\n  分区 [0.163, 0.429] · 编码 1.0 = 中灰上 +11.4EV\n  —— ARRI LogC4 白皮书（2022）公式精确计算\n  ⚠ v4.5 及以前曾误用 0.391 作 LogC4 中灰（0.391 实为 LogC3 的中灰），\n    v4.6 已修正；黑位也按官方曲线重定\n• ARRI LogC3（ALEXA Classic / Mini / Amira，EI800）：\n  中灰 0.3910（400/1023）· 黑位 0.0928 · 分区 [0.227, 0.573]\n  —— ARRI LogC3 白皮书（SUP 3.x）\n• Sony S-Log3：中灰 0.4106（420/1023）· 90% 白 0.5846（598/1023）\n  黑位 0.0929 · 分区 [0.243, 0.598]\n  —— Sony S-Log3 技术概要官方码值表（95/420/598）\n• RED Log3G10：中灰 0.3333（1/3，341/1023）· 黑位 0.0916（94/1023）\n  分区 [0.197, 0.495] · 编码 1.0 = 中灰上恰好 +10EV\n  —— RED Log3G10 白皮书（2017）\n• DJI D-Log：中灰 0.3988（408/1023）· 黑位 0.0929 · 分区 [0.232, 0.587]\n  —— DJI D-Log 白皮书（2017）曲线公式\n• 显示域（随项目输出自动匹配）：18% 灰随输出曲线变化——\n  Rec.709 (Scene) 40.9 IRE / Rec.709-A 41.5 / γ2.2 45.9 /\n  sRGB 46.1 / BT.1886 γ2.4 48.9；分区 25/75 IRE 恒定\n  （对应达芬奇 Lift/Gamma/Gain 官方作用区）\n  —— 项目设置 colorSpaceOutput 自动检测；\n     HDR（PQ/HLG）与 Log/宽色域输出不适用，界面会给出警告\n• 行业共识：四家厂商的 Log 黑位全部锚定在 94–95/1023（约 9.2%）\n\n▎分区边界\n• 各 Log 域 = 中灰 ±2.5EV（Zone System 区域曝光法），按官方曲线精确编码计算\n• 显示域 = 25/75 IRE（达芬奇 Lift/Gamma/Gain 作用区）\n\n▎亮度目标范围（行业惯例，非官方强制标准）\n• 高光 70-90 IRE / 中间调·肤色 40-65 IRE / 暗部 2-10 IRE\n  —— 调色行业惯例（参考：Alexis Van Hurkman《Color Correction\n     Handbook》、Netflix 制作实践）；肤色实际范围因人种、\n     光线、LUT 而异，此处给出通用区间\n• RGB 通道偏差阈值（高5% / 中3% / 暗12%）—— 工程经验值\n• 分区亮暗判定：各分区 IRE 超出目标区间时按超出距离标注\n  偏亮 +N / 偏暗 −N（±5 IRE 内橙色提示，超过红色警示）\n\n▎图源说明（v4.7 双图架构）\n• 画面显示：优先源文件原图（原始分辨率，画质优先）；\n  视频素材显示达芬奇渲染图\n• 数值分析（默认"分析跟随调色"开）：取达芬奇渲染图（含调色与\n  输出变换），调色、播放头、切片段均实时刷新（约 0.3 秒检测间隔）；\n  渲染图自动裁掉时间线黑边（letterbox），分区/曝光统计不含黑边\n  ⚠ Log 域参考此时仅适用于 Log 直通时间线；\n    常规 Rec.709 输出的时间线请按显示域评价\n• 关闭"分析跟随调色"：数值分析改用源文件原图（不跟随调色，\n  适合 Log 原始素材 QC）\n• 素材已含显示 LUT（如现场调色导出的 TIFF/QuickTime）→ 选"显示域"\n• 界面按素材文件名自动识别拍摄机型并给出建议，但不会自动切换分析域\n• 镜头数据（焦段/光圈等）仅作元数据展示，不参与曝光参考判断\n',
    '正常': '正常',
    '偏品(紫)': '偏品(紫)',
    '偏红': '偏红',
    '偏蓝': '偏蓝',
    '偏绿': '偏绿',
    '偏品红': '偏品红',
    '偏绿黄': '偏绿黄',
    '偏蓝紫': '偏蓝紫',
    '偏黄': '偏黄',
    '低于黑位': '低于黑位',
    '严重偏暗（低于黑位）': '严重偏暗（低于黑位）',
    '曝光正常': '曝光正常',
    '亮': '亮',
    '暗': '暗',
    '轻微偏{0}': '轻微偏{0}',
    '偏亮': '偏亮',
    '偏暗': '偏暗',
    '过曝': '过曝',
    '欠曝': '欠曝',
    '（{0}倾向）': '（{0}倾向）',
    '画面无暗部（最暗像素已达中间调）': '画面无暗部（最暗像素已达中间调）',
    '黑位贴零（{0:.0f}% 压在黑位）': '黑位贴零（{0:.0f}% 压在黑位）',
    '黑位正常': '黑位正常',
    '黑位偏高（抬黑明显）+{0:.0f} 步': '黑位偏高（抬黑明显）+{0:.0f} 步',
    '黑位偏高（抬黑）+{0:.0f} 步': '黑位偏高（抬黑）+{0:.0f} 步',
    '黑位偏低（压黑明显）{0:.0f} 步': '黑位偏低（压黑明显）{0:.0f} 步',
    '黑位偏低（压黑）{0:.0f} 步': '黑位偏低（压黑）{0:.0f} 步',
    '高光溢出 {0:.1f}%': '高光溢出 {0:.1f}%',
    '高光截断轻微 {0:.2f}%': '高光截断轻微 {0:.2f}%',
    '暗部压黑 {0:.1f}%': '暗部压黑 {0:.1f}%',
    '暗部截断轻微 {0:.2f}%': '暗部截断轻微 {0:.2f}%',
    '无截断': '无截断',
    '曝光：{0} ｜ 黑位：{1} ｜ {2}': '曝光：{0} ｜ 黑位：{1} ｜ {2}',
    '偏暗 −{0:.1f}': '偏暗 −{0:.1f}',
    '偏亮 +{0:.1f}': '偏亮 +{0:.1f}',
    '场': '场',
    '镜': '镜',
    '条': '条',
    '白平衡': '白平衡',
    '镜头': '镜头',
    '焦段': '焦段',
    '光圈': '光圈',
    '快门': '快门',
    '滤镜': '滤镜',
    '无法连接达芬奇': '无法连接达芬奇',
    '达芬奇没有打开的项目': '达芬奇没有打开的项目',
    '项目没有时间线': '项目没有时间线',
    'refresh 异常: {0}: {1}': 'refresh 异常: {0}: {1}',
    '缩略图异常: {0}: {1}': '缩略图异常: {0}: {1}',
    '缩略图为空: {0!r}': '缩略图为空: {0!r}',
    '缩略图 keys={0} w={1} h={2} data_len={3}': '缩略图 keys={0} w={1} h={2} data_len={3}',
    '缩略图类型异常: {0}': '缩略图类型异常: {0}',
    'ExportFrame 空结果 offset={0}': 'ExportFrame 空结果 offset={0}',
    'ExportFrame 结果无 data: {0} keys={1}': 'ExportFrame 结果无 data: {0} keys={1}',
    'ExportFrame 成功 offset={0} size={1}': 'ExportFrame 成功 offset={0} size={1}',
    'ExportFrame 异常: {0}: {1}': 'ExportFrame 异常: {0}: {1}',
    '2×2 等大': '2×2 等大',
    '源图左大 · 右列三小': '源图左大 · 右列三小',
    '源图右大 · 左列三小': '源图右大 · 左列三小',
    '源图上大 · 下排三小': '源图上大 · 下排三小',
    '源图下大 · 上排三小': '源图下大 · 上排三小',
    '已连接达芬奇': '已连接达芬奇',
    '连接失败': '连接失败',
    '无法连接达芬奇：{0}\n\n请确认达芬奇已打开且有项目。': '无法连接达芬奇：{0}\n\n请确认达芬奇已打开且有项目。',
    '当前片段：—': '当前片段：—',
    '元数据：等待播放头…': '元数据：等待播放头…',
    ' 曝光 / 暗部评价 ': ' 曝光 / 暗部评价 ',
    '综合判定：等待画面…': '综合判定：等待画面…',
    '指标': '指标',
    '官方参考': '官方参考',
    '画面实测': '画面实测',
    '偏差': '偏差',
    '判定': '判定',
    '18% 中灰（曝光）': '18% 中灰（曝光）',
    '黑位（暗部基准）': '黑位（暗部基准）',
    '高光 / 暗部截断': '高光 / 暗部截断',
    '实测：中灰 = 亮度中位值 P50 · 黑位 = 最暗 1% 基准 P1；EV 按官方曲线精确解码换算；阈值为工程惯例': '实测：中灰 = 亮度中位值 P50 · 黑位 = 最暗 1% 基准 P1；EV 按官方曲线精确解码换算；阈值为工程惯例',
    '跟随播放头': '跟随播放头',
    '分析跟随调色': '分析跟随调色',
    '新帧自动适应': '新帧自动适应',
    '分析域：': '分析域：',
    '布局：': '布局：',
    '缩放：': '缩放：',
    '适应': '适应',
    '参考标准': '参考标准',
    '就绪': '就绪',
    ' 主视图 ': ' 主视图 ',
    ' {0}区域 ': ' {0}区域 ',
    '布局：{0}': '布局：{0}',
    '参考标准与数据来源': '参考标准与数据来源',
    '未知': '未知',
    '【当前项目色彩科学（实时检测）】\n• 色彩科学模式：{0}\n• 输出色彩空间：{1}\n• 显示域参考：{2}，18% 灰 = {3:.1f} IRE（{4}）\n': '【当前项目色彩科学（实时检测）】\n• 色彩科学模式：{0}\n• 输出色彩空间：{1}\n• 显示域参考：{2}，18% 灰 = {3:.1f} IRE（{4}）\n',
    '关闭': '关闭',
    '轮询线程启动': '轮询线程启动',
    '轮询 tc={0!r} clip={1!r} follow_grade={2}': '轮询 tc={0!r} clip={1!r} follow_grade={2}',
    '轮询异常: {0}: {1}': '轮询异常: {0}: {1}',
    '无法获取画面（播放头可能不在片段上）': '无法获取画面（播放头可能不在片段上）',
    '画面：源文件原图 · 分析：达芬奇渲染（跟随调色）': '画面：源文件原图 · 分析：达芬奇渲染（跟随调色）',
    '画面与分析：源文件原图（不跟随调色）': '画面与分析：源文件原图（不跟随调色）',
    '达芬奇渲染图（源文件不可读）': '达芬奇渲染图（源文件不可读）',
    '源文件原图': '源文件原图',
    '分析出错: {0}': '分析出错: {0}',
    'Log 原始素材选 {0}': 'Log 原始素材选 {0}',
    '机型：{0}（{1} ✓）': '机型：{0}（{1} ✓）',
    '机型：{0}（建议：{1}；当前 {2}）': '机型：{0}（建议：{1}；当前 {2}）',
    '机型：未识别（显示域适用于已 bake LUT 的素材）': '机型：未识别（显示域适用于已 bake LUT 的素材）',
    '当前片段：{0}   |   播放头 {1}   |   {2}   |   图源：{3}': '当前片段：{0}   |   播放头 {1}   |   {2}   |   图源：{3}',
    '片场元数据（CSV）：': '片场元数据（CSV）：',
    '片场元数据：CSV 中未找到此素材': '片场元数据：CSV 中未找到此素材',
    '图源：{0} · {1}×{2} · 域：{3}': '图源：{0} · {1}×{2} · 域：{3}',
    '{0}：画面中无此区域': '{0}：画面中无此区域',
    '{0}  IRE {1:.1f}%{2}  偏差 {3:.1f}%{4} {5}  占比 {6:.0f}%  亮暗：{7}': '{0}  IRE {1:.1f}%{2}  偏差 {3:.1f}%{4} {5}  占比 {6:.0f}%  亮暗：{7}',
    '已分析 {0}（{1}）': '已分析 {0}（{1}）',
    ' 曝光 / 暗部评价 · 域：{0}（参考：{1}） ': ' 曝光 / 暗部评价 · 域：{0}（参考：{1}） ',
    '贴黑': '贴黑',
    '{0:.4f}（{1}/1023 · 灰下{2}）': '{0:.4f}（{1}/1023 · 灰下{2}）',
    '{0:+.0f} 步（10bit）': '{0:+.0f} 步（10bit）',
    '高 {0:.2f}% · 暗 {1:.2f}%': '高 {0:.2f}% · 暗 {1:.2f}%',
    '综合判定：{0}': '综合判定：{0}',
    '实测：中灰 = 亮度中位值 P50 · 黑位 = 最暗 1% 基准 P1；EV 按官方曲线精确解码；统计已剔除时间线黑边；阈值为工程惯例': '实测：中灰 = 亮度中位值 P50 · 黑位 = 最暗 1% 基准 P1；EV 按官方曲线精确解码；统计已剔除时间线黑边；阈值为工程惯例',
    ' ｜ 显示域随项目输出：{0}': ' ｜ 显示域随项目输出：{0}',
    ' ｜ 分析图含调色：Log 域仅适用于 Log 直通时间线': ' ｜ 分析图含调色：Log 域仅适用于 Log 直通时间线',
    '绿▏参考灰·黑   橙▏实测P50·P1': '绿▏参考灰·黑   橙▏实测P50·P1',
    '正在重算 {0}…': '正在重算 {0}…',
    '显示域（{0} · 随项目输出）': '显示域（{0} · 随项目输出）',
    '项目输出：{0}；18% 灰 = {1:.1f} IRE（{2}）': '项目输出：{0}；18% 灰 = {1:.1f} IRE（{2}）',
    '项目输出检测：{0} → 显示域 = {1}，18% 灰 {2:.1f} IRE{3}': '项目输出检测：{0} → 显示域 = {1}，18% 灰 {2:.1f} IRE{3}',
    'J-DIT Analyzer v{0} 子进程启动 (PID {1})': 'J-DIT Analyzer v{0} 子进程启动 (PID {1})',
    'Tk 主窗口创建成功': 'Tk 主窗口创建成功',
    '恢复窗口: {0}x{1}+{2}+{3}（记录 {4}x{5}+{6}+{7}，已按屏幕校验）': '恢复窗口: {0}x{1}+{2}+{3}（记录 {4}x{5}+{6}+{7}，已按屏幕校验）',
    '界面构建完成，进入主循环': '界面构建完成，进入主循环',
    '窗口已关闭': '窗口已关闭',
    '[提示] J-DIT Analyzer v{0} 已在运行。': '[提示] J-DIT Analyzer v{0} 已在运行。',
    '[启动] J-DIT Analyzer v{0} 窗口已拉起': '[启动] J-DIT Analyzer v{0} 窗口已拉起',
    '系统设置': '系统设置',
    '界面语言': '界面语言',
    '中文': '中文',
    '双语': '双语',
    '界面颜色': '界面颜色',
    '自动跟随系统': '自动跟随系统',
    '明亮': '明亮',
    '暗色': '暗色',
    '保存': '保存',
    '取消': '取消',
    '设置已保存，重启应用后生效。': '设置已保存，重启应用后生效。',
    '语言与颜色在重启应用后生效（当前窗口不重建，避免丢失正在进行的工作）。': '语言与颜色在重启应用后生效（当前窗口不重建，避免丢失正在进行的工作）。',
    '当前系统外观：{0}': '当前系统外观：{0}',
    '检测不到系统外观时，自动模式默认使用暗色。': '检测不到系统外观时，自动模式默认使用暗色。',
    '保存设置失败：{0}': '保存设置失败：{0}',
}

I18N_EN = {
    '[{0}] [诊断] {1}\n': '[{0}] [diag] {1}\n',
    'J-DIT Analyzer v{0} — DIT 分区分析': 'J-DIT Analyzer v{0} — DIT Zone Analysis',
    'ARRI Rec.709-A（γ1.95 幂函数，官方定义）': 'ARRI Rec.709-A (γ1.95 power function, official definition)',
    'ITU-R BT.1886 官方换算': 'ITU-R BT.1886 official conversion',
    '幂函数 γ2.2': 'Power function γ2.2',
    'IEC 61966-2-1（sRGB）官方分段函数': 'IEC 61966-2-1 (sRGB) official piecewise function',
    'ITU-R BT.709 摄影机 OETF（官方公式）': 'ITU-R BT.709 camera OETF (official formula)',
    '项目输出为 HDR（{0}）：SDR 显示域参考不适用，数值仅供参考': 'Project output is HDR ({0}): SDR display-domain references do not apply; values are indicative only',
    '项目输出为 Log/宽色域（{0}）：显示域参考不适用，建议按对应 Log 曲线评价': 'Project output is Log/wide gamut ({0}): display-domain references do not apply; evaluate with the matching Log curve',
    '未检测到': 'not detected',
    '未识别项目输出，按 BT.1886 γ2.4 假定': 'Project output not recognised; assuming BT.1886 γ2.4',
    '显示域 (BT.1886 Gamma 2.4)': 'Display domain (BT.1886 Gamma 2.4)',
    '官方': 'Official',
    '18% 灰 = 48.9 IRE（0.18^(1/2.4)）；分区 25/75 IRE = 达芬奇 Lift/Gamma/Gain 官方作用区': '18% gray = 48.9 IRE (0.18^(1/2.4)); zone split 25/75 IRE = DaVinci Lift/Gamma/Gain official working ranges',
    '18% 灰 0.2784（285/1023）；黑位 0.0929（95/1023）；1.0 = 灰上 +11.4EV——ARRI LogC4 白皮书（2022）': '18% gray 0.2784 (285/1023); black 0.0929 (95/1023); 1.0 = +11.4 EV above gray — ARRI LogC4 white paper (2022)',
    '18% 灰 0.3910（400/1023）；黑位 0.0928——ARRI LogC3 白皮书（SUP 3.x）': '18% gray 0.3910 (400/1023); black 0.0928 — ARRI LogC3 white paper (SUP 3.x)',
    '18% 灰 0.4106（420/1023）；90% 白 0.5846（598/1023）；黑位 0.0929——Sony S-Log3 技术概要': '18% gray 0.4106 (420/1023); 90% white 0.5846 (598/1023); black 0.0929 — Sony S-Log3 technical summary',
    '18% 灰 1/3（341/1023）；黑位 0.0916；1.0 = 灰上恰好 +10EV——RED Log3G10 白皮书（2017）': '18% gray 1/3 (341/1023); black 0.0916; 1.0 = exactly +10 EV above gray — RED Log3G10 white paper (2017)',
    '18% 灰 0.3988（408/1023）；黑位 0.0929——DJI D-Log 白皮书（2017）': '18% gray 0.3988 (408/1023); black 0.0929 — DJI D-Log white paper (2017)',
    '高光': 'Highlights',
    '中间调（含肤色）': 'Midtones (incl. skin)',
    '暗部': 'Shadows',
    '中间调': 'Midtones',
    'ref_info': '[Reference standards and sources] (v4.6: every entry verified against the official curve formulas)\n\n▎Exposure / shadow evaluation method\n• Measured mid gray = frame luma median (P50)\n  Measured black = darkest-1% pixel reference (P1)\n  —— Whole-frame statistics: with no gray card in frame this represents\n     overall exposure level, not an exact exposure point;\n     for precise calibration place an 18% gray card in frame\n• EV deviation = decode to scene-linear with each maker\'s official Log\n  curve formula, then log2(measured scene-linear / 0.18) —— exact\n  conversion; "increment per stop" is not constant on Log curves\n  (e.g. LogC4 ≈0.056 at gray, ≈0.065 near the top), so no\n  "per-stop ≈ constant" approximation is used\n• Verdict thresholds (engineering convention, not an official standard):\n  —— Mid gray within ±1/3 EV is normal; beyond ±2/3 EV is bright/dark\n     (with clipping → over/underexposure tendency)\n  —— Black within ±15 steps (10-bit code values) is normal (noise floor\n     included); beyond ±40 steps is clearly abnormal — low = crushed\n     blacks, high = lifted blacks (haze)\n  —— Highlight/shadow clipping ≥1% flags overflow (0.2–1% is slight);\n     clipping = share of render pixels at the 1.0/0.0 extremes\n     (8-bit render estimate)\n\n▎Official reference anchors per domain (18% mid gray / black / zone split)\n• ARRI LogC4 (ALEXA 35): mid gray 0.2784 (285/1023) · black 0.0929 (95/1023)\n  zone [0.163, 0.429] · encoding 1.0 = +11.4 EV above mid gray\n  —— ARRI LogC4 white paper (2022), exact formula calculation\n  ⚠ v4.5 and earlier mistakenly used 0.391 as LogC4 mid gray (0.391 is\n    LogC3 mid gray); fixed in v4.6, black re-derived from the official curve\n• ARRI LogC3 (ALEXA Classic / Mini / Amira, EI800):\n  mid gray 0.3910 (400/1023) · black 0.0928 · zone [0.227, 0.573]\n  —— ARRI LogC3 white paper (SUP 3.x)\n• Sony S-Log3: mid gray 0.4106 (420/1023) · 90% white 0.5846 (598/1023)\n  black 0.0929 · zone [0.243, 0.598]\n  —— Sony S-Log3 technical summary official code-value table (95/420/598)\n• RED Log3G10: mid gray 0.3333 (1/3, 341/1023) · black 0.0916 (94/1023)\n  zone [0.197, 0.495] · encoding 1.0 = exactly +10 EV above mid gray\n  —— RED Log3G10 white paper (2017)\n• DJI D-Log: mid gray 0.3988 (408/1023) · black 0.0929 · zone [0.232, 0.587]\n  —— DJI D-Log white paper (2017) curve formula\n• Display domain (auto-matched to project output): 18% gray follows the\n  output curve — Rec.709 (Scene) 40.9 IRE / Rec.709-A 41.5 / γ2.2 45.9 /\n  sRGB 46.1 / BT.1886 γ2.4 48.9; zone split stays 25/75 IRE\n  (DaVinci Lift/Gamma/Gain official working ranges)\n  —— Project setting colorSpaceOutput is auto-detected;\n     HDR (PQ/HLG) and Log/wide-gamut outputs do not apply and warn in the UI\n• Industry consensus: all four makers anchor Log black at 94–95/1023 (≈9.2%)\n\n▎Zone boundaries\n• Log domains = mid gray ±2.5 EV (Zone System), encoded exactly per curve\n• Display domain = 25/75 IRE (DaVinci Lift/Gamma/Gain working ranges)\n\n▎Luma target ranges (industry convention, not an official standard)\n• Highlights 70-90 IRE / midtones·skin 40-65 IRE / shadows 2-10 IRE\n  —— Colour-grading convention (refs: Alexis Van Hurkman, Color Correction\n     Handbook; Netflix production practice); actual skin range varies with\n     person, lighting and LUT — a generic interval is shown here\n• RGB channel deviation thresholds (high 5% / mid 3% / shadow 12%)\n  —— engineering experience values\n• Zone level verdict: when a zone\'s IRE leaves its target interval it is\n  marked Bright +N / Dark −N by distance outside (orange within ±5 IRE,\n  red beyond)\n\n▎Image sources (v4.7 dual-image architecture)\n• Display: source file original first (full resolution, quality first);\n  video material shows the DaVinci render\n• Numeric analysis (default "Analysis follows grade" on): DaVinci render\n  (grade + output transform included); grade, playhead and clip changes\n  refresh live (≈0.3 s detection interval); timeline letterbox is cropped\n  automatically so zone/exposure statistics exclude black bars\n  ⚠ Log-domain references then only suit Log pass-through timelines;\n    for regular Rec.709 output timelines evaluate in the display domain\n• "Analysis follows grade" off: analysis uses the source file original\n  (no grade following; suits Log original QC)\n• Material with a baked display LUT (e.g. on-set graded TIFF/QuickTime)\n  → choose "Display domain"\n• The UI recognises the camera from the clip file name and suggests a\n  domain, but never switches the analysis domain automatically\n• Lens data (focal length / T-stop etc.) is metadata display only and\n  does not take part in exposure reference verdicts\n',
    '正常': 'Normal',
    '偏品(紫)': 'Magenta (purple) cast',
    '偏红': 'Red cast',
    '偏蓝': 'Blue cast',
    '偏绿': 'Green cast',
    '偏品红': 'Magenta cast',
    '偏绿黄': 'Green-yellow cast',
    '偏蓝紫': 'Blue-purple cast',
    '偏黄': 'Yellow cast',
    '低于黑位': 'Below black',
    '严重偏暗（低于黑位）': 'Severely dark (below black)',
    '曝光正常': 'Exposure normal',
    '亮': 'bright',
    '暗': 'dark',
    '轻微偏{0}': 'Slightly {0}',
    '偏亮': 'Too bright',
    '偏暗': 'Too dark',
    '过曝': 'overexposure',
    '欠曝': 'underexposure',
    '（{0}倾向）': ' ({0} tendency)',
    '画面无暗部（最暗像素已达中间调）': 'No shadows in frame (darkest pixel already midtone)',
    '黑位贴零（{0:.0f}% 压在黑位）': 'Black pinned at zero ({0:.0f}% crushed to black)',
    '黑位正常': 'Black level normal',
    '黑位偏高（抬黑明显）+{0:.0f} 步': 'Black level high (lifted blacks, pronounced) +{0:.0f} steps',
    '黑位偏高（抬黑）+{0:.0f} 步': 'Black level high (lifted blacks) +{0:.0f} steps',
    '黑位偏低（压黑明显）{0:.0f} 步': 'Black level low (crushed blacks, pronounced) {0:.0f} steps',
    '黑位偏低（压黑）{0:.0f} 步': 'Black level low (crushed blacks) {0:.0f} steps',
    '高光溢出 {0:.1f}%': 'Highlight clipping {0:.1f}%',
    '高光截断轻微 {0:.2f}%': 'Slight highlight clipping {0:.2f}%',
    '暗部压黑 {0:.1f}%': 'Shadow crushing {0:.1f}%',
    '暗部截断轻微 {0:.2f}%': 'Slight shadow clipping {0:.2f}%',
    '无截断': 'No clipping',
    '曝光：{0} ｜ 黑位：{1} ｜ {2}': 'Exposure: {0} | Black: {1} | {2}',
    '偏暗 −{0:.1f}': 'Dark −{0:.1f}',
    '偏亮 +{0:.1f}': 'Bright +{0:.1f}',
    '场': 'Scene',
    '镜': 'Shot',
    '条': 'Take',
    '白平衡': 'White balance',
    '镜头': 'Lens',
    '焦段': 'Focal length',
    '光圈': 'T-stop',
    '快门': 'Shutter',
    '滤镜': 'Filter',
    '无法连接达芬奇': 'Cannot connect to DaVinci Resolve',
    '达芬奇没有打开的项目': 'No project is open in DaVinci Resolve',
    '项目没有时间线': 'The project has no timeline',
    'refresh 异常: {0}: {1}': 'refresh error: {0}: {1}',
    '缩略图异常: {0}: {1}': 'thumbnail error: {0}: {1}',
    '缩略图为空: {0!r}': 'thumbnail empty: {0!r}',
    '缩略图 keys={0} w={1} h={2} data_len={3}': 'thumbnail keys={0} w={1} h={2} data_len={3}',
    '缩略图类型异常: {0}': 'thumbnail type error: {0}',
    'ExportFrame 空结果 offset={0}': 'ExportFrame empty result offset={0}',
    'ExportFrame 结果无 data: {0} keys={1}': 'ExportFrame result has no data: {0} keys={1}',
    'ExportFrame 成功 offset={0} size={1}': 'ExportFrame ok offset={0} size={1}',
    'ExportFrame 异常: {0}: {1}': 'ExportFrame error: {0}: {1}',
    '2×2 等大': '2×2 equal',
    '源图左大 · 右列三小': 'Source large left · three small right',
    '源图右大 · 左列三小': 'Source large right · three small left',
    '源图上大 · 下排三小': 'Source large top · three small below',
    '源图下大 · 上排三小': 'Source large bottom · three small above',
    '已连接达芬奇': 'Connected to DaVinci Resolve',
    '连接失败': 'Connection failed',
    '无法连接达芬奇：{0}\n\n请确认达芬奇已打开且有项目。': 'Cannot connect to DaVinci Resolve: {0}\n\nMake sure DaVinci Resolve is open with a project loaded.',
    '当前片段：—': 'Current clip: —',
    '元数据：等待播放头…': 'Metadata: waiting for playhead…',
    ' 曝光 / 暗部评价 ': ' Exposure / shadow evaluation ',
    '综合判定：等待画面…': 'Overall: waiting for frame…',
    '指标': 'Metric',
    '官方参考': 'Official reference',
    '画面实测': 'Measured',
    '偏差': 'Deviation',
    '判定': 'Verdict',
    '18% 中灰（曝光）': '18% mid gray (exposure)',
    '黑位（暗部基准）': 'Black level (shadow reference)',
    '高光 / 暗部截断': 'Highlight / shadow clipping',
    '实测：中灰 = 亮度中位值 P50 · 黑位 = 最暗 1% 基准 P1；EV 按官方曲线精确解码换算；阈值为工程惯例': 'Measured: mid gray = luma median P50 · black = darkest-1% reference P1; EV decoded exactly via the official curve; thresholds are engineering convention',
    '跟随播放头': 'Follow playhead',
    '分析跟随调色': 'Analysis follows grade',
    '新帧自动适应': 'Auto-fit new frames',
    '分析域：': 'Domain:',
    '布局：': 'Layout:',
    '缩放：': 'Zoom:',
    '适应': 'Fit',
    '参考标准': 'Reference',
    '就绪': 'Ready',
    ' 主视图 ': ' Main view ',
    ' {0}区域 ': ' {0} zone ',
    '布局：{0}': 'Layout: {0}',
    '参考标准与数据来源': 'Reference standards and sources',
    '未知': 'unknown',
    '【当前项目色彩科学（实时检测）】\n• 色彩科学模式：{0}\n• 输出色彩空间：{1}\n• 显示域参考：{2}，18% 灰 = {3:.1f} IRE（{4}）\n': '[Current project colour science (live detection)]\n• Colour science mode: {0}\n• Output colour space: {1}\n• Display-domain reference: {2}, 18% gray = {3:.1f} IRE ({4})\n',
    '关闭': 'Close',
    '轮询线程启动': 'poll thread started',
    '轮询 tc={0!r} clip={1!r} follow_grade={2}': 'poll tc={0!r} clip={1!r} follow_grade={2}',
    '轮询异常: {0}: {1}': 'poll error: {0}: {1}',
    '无法获取画面（播放头可能不在片段上）': 'Cannot get a frame (playhead may not be on a clip)',
    '画面：源文件原图 · 分析：达芬奇渲染（跟随调色）': 'View: source file original · Analysis: Resolve render (follows grade)',
    '画面与分析：源文件原图（不跟随调色）': 'View and analysis: source file original (does not follow grade)',
    '达芬奇渲染图（源文件不可读）': 'Resolve render (source file unreadable)',
    '源文件原图': 'Source file original',
    '分析出错: {0}': 'Analysis error: {0}',
    'Log 原始素材选 {0}': 'for Log originals choose {0}',
    '机型：{0}（{1} ✓）': 'Camera: {0} ({1} ✓)',
    '机型：{0}（建议：{1}；当前 {2}）': 'Camera: {0} (suggested: {1}; current {2})',
    '机型：未识别（显示域适用于已 bake LUT 的素材）': 'Camera: not recognised (display domain suits material with a baked LUT)',
    '当前片段：{0}   |   播放头 {1}   |   {2}   |   图源：{3}': 'Current clip: {0}   |   Playhead {1}   |   {2}   |   Source: {3}',
    '片场元数据（CSV）：': 'On-set metadata (CSV): ',
    '片场元数据：CSV 中未找到此素材': 'On-set metadata: clip not found in CSV',
    '图源：{0} · {1}×{2} · 域：{3}': 'Source: {0} · {1}×{2} · Domain: {3}',
    '{0}：画面中无此区域': '{0}: no pixels in this zone',
    '{0}  IRE {1:.1f}%{2}  偏差 {3:.1f}%{4} {5}  占比 {6:.0f}%  亮暗：{7}': '{0}  IRE {1:.1f}%{2}  deviation {3:.1f}%{4} {5}  share {6:.0f}%  level: {7}',
    '已分析 {0}（{1}）': 'Analysed {0} ({1})',
    ' 曝光 / 暗部评价 · 域：{0}（参考：{1}） ': ' Exposure / shadow evaluation · Domain: {0} (reference: {1}) ',
    '贴黑': 'at black',
    '{0:.4f}（{1}/1023 · 灰下{2}）': '{0:.4f} ({1}/1023 · {2} below gray)',
    '{0:+.0f} 步（10bit）': '{0:+.0f} steps (10-bit)',
    '高 {0:.2f}% · 暗 {1:.2f}%': 'High {0:.2f}% · Low {1:.2f}%',
    '综合判定：{0}': 'Overall: {0}',
    '实测：中灰 = 亮度中位值 P50 · 黑位 = 最暗 1% 基准 P1；EV 按官方曲线精确解码；统计已剔除时间线黑边；阈值为工程惯例': 'Measured: mid gray = luma median P50 · black = darkest-1% reference P1; EV decoded exactly via the official curve; timeline letterbox excluded; thresholds are engineering convention',
    ' ｜ 显示域随项目输出：{0}': ' | Display domain follows project output: {0}',
    ' ｜ 分析图含调色：Log 域仅适用于 Log 直通时间线': ' | Analysis image includes the grade: Log domains only suit Log pass-through timelines',
    '绿▏参考灰·黑   橙▏实测P50·P1': 'Green: reference gray/black   Orange: measured P50/P1',
    '正在重算 {0}…': 'Recomputing {0}…',
    '显示域（{0} · 随项目输出）': 'Display domain ({0} · follows project output)',
    '项目输出：{0}；18% 灰 = {1:.1f} IRE（{2}）': 'Project output: {0}; 18% gray = {1:.1f} IRE ({2})',
    '项目输出检测：{0} → 显示域 = {1}，18% 灰 {2:.1f} IRE{3}': 'Project output detected: {0} → display domain = {1}, 18% gray {2:.1f} IRE{3}',
    'J-DIT Analyzer v{0} 子进程启动 (PID {1})': 'J-DIT Analyzer v{0} child process started (PID {1})',
    'Tk 主窗口创建成功': 'Tk main window created',
    '恢复窗口: {0}x{1}+{2}+{3}（记录 {4}x{5}+{6}+{7}，已按屏幕校验）': 'Restored window: {0}x{1}+{2}+{3} (recorded {4}x{5}+{6}+{7}, validated against screen)',
    '界面构建完成，进入主循环': 'UI built, entering main loop',
    '窗口已关闭': 'Window closed',
    '[提示] J-DIT Analyzer v{0} 已在运行。': '[notice] J-DIT Analyzer v{0} is already running.',
    '[启动] J-DIT Analyzer v{0} 窗口已拉起': '[start] J-DIT Analyzer v{0} window launched',
    '系统设置': 'System Settings',
    '界面语言': 'UI language',
    '中文': '中文',
    '双语': 'Bilingual',
    '界面颜色': 'Appearance',
    '自动跟随系统': 'Auto (follow system)',
    '明亮': 'Light',
    '暗色': 'Dark',
    '保存': 'Save',
    '取消': 'Cancel',
    '设置已保存，重启应用后生效。': 'Settings saved. Restart the app for them to take effect.',
    '语言与颜色在重启应用后生效（当前窗口不重建，避免丢失正在进行的工作）。': 'Language and appearance take effect after restarting the app (the current window is not rebuilt, so work in progress is not lost).',
    '当前系统外观：{0}': 'Current system appearance: {0}',
    '检测不到系统外观时，自动模式默认使用暗色。': 'If the system appearance cannot be detected, Auto falls back to dark.',
    '保存设置失败：{0}': 'Failed to save settings: {0}',
}


# 界面语言：zh 中文 / en English / both 双语（默认中文，保持原有界面）
# UI language: zh Chinese / en English / both bilingual (Chinese by default)
_LANG = "zh"
# 界面颜色：auto 自动跟随系统 / light 明亮 / dark 暗色（默认自动）
# Appearance: auto follow system / light / dark (auto by default)
_APPEARANCE = "auto"
_RESOLVED_APPEARANCE = "dark"
_SETTINGS = {"language": "zh", "appearance": "auto"}
GUI_LANGUAGES = ("zh", "en", "both")
GUI_APPEARANCES = ("auto", "light", "dark")


def t(key, *args):
    """按当前界面语言取文案；key 为中文模板（{0} 等占位符），双语档中英并列。
    Look up UI text by its Chinese template key; bilingual mode joins both.
    数据值/导出格式不走这里，不随语言变。
    Data values and export formats never go through here."""
    zh = I18N_ZH.get(key, key)
    en = I18N_EN.get(key, key)
    if args:
        zh = zh.format(*args)
        en = en.format(*args)
    if _LANG == "en":
        return en
    if _LANG == "both":
        if zh == en:
            return zh
        sep = "\n" if ("\n" in zh or len(zh) > 24) else " / "
        return zh + sep + en
    return zh


def gui_settings_dir():
    """用户配置目录（可用环境变量 JDIT_GUI_SETTINGS_DIR 覆盖，测试隔离用）。
    User config directory (JDIT_GUI_SETTINGS_DIR overrides, for tests)."""
    override = os.environ.get("JDIT_GUI_SETTINGS_DIR")
    if override:
        return override
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/J-DIT")
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "J-DIT")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "j-dit")


def gui_settings_path():
    """两个 Tkinter GUI 共用的系统设置文件（语言+颜色）。
    Shared system-settings file (language + appearance) for both Tk GUIs."""
    return os.path.join(gui_settings_dir(), "gui-settings.json")


def load_gui_settings():
    """读系统设置；文件缺失/损坏/取值非法一律回默认（中文+自动），不报错。
    Read settings; missing/corrupt/invalid values fall back to defaults."""
    settings = {"language": "zh", "appearance": "auto"}
    try:
        with open(gui_settings_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            if data.get("language") in GUI_LANGUAGES:
                settings["language"] = data["language"]
            if data.get("appearance") in GUI_APPEARANCES:
                settings["appearance"] = data["appearance"]
    except Exception:
        pass
    return settings


def save_gui_settings(language, appearance):
    """把语言/颜色选择写进用户配置目录；非法取值抛 ValueError。
    Persist language/appearance to the user config directory."""
    if language not in GUI_LANGUAGES:
        raise ValueError("language must be one of %r" % (GUI_LANGUAGES,))
    if appearance not in GUI_APPEARANCES:
        raise ValueError("appearance must be one of %r" % (GUI_APPEARANCES,))
    path = gui_settings_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {"language": language, "appearance": appearance}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    _SETTINGS.update(data)
    return path


def detect_system_appearance():
    """启动时检测系统外观，返回 "dark"/"light"；检测不到返回 None。
    Detect the system appearance at startup; None when undetectable."""
    try:
        if sys.platform == "darwin":
            r = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"],
                               capture_output=True, text=True, timeout=2)
            if r.returncode == 0:
                return "dark" if r.stdout.strip() == "Dark" else "light"
            if "does not exist" in (r.stderr or ""):
                return "light"   # mac 上无此键即浅色外观
            return None
        if sys.platform.startswith("win"):
            import winreg
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return "light" if value else "dark"
        r = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
            capture_output=True, text=True, timeout=2)
        out = (r.stdout or "").strip().strip("'").lower()
        if out in ("prefer-dark", "dark"):
            return "dark"
        if out in ("prefer-light", "light"):
            return "light"
        r = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface", "gtk-theme"],
            capture_output=True, text=True, timeout=2)
        if r.returncode == 0 and r.stdout.strip():
            return "dark" if "dark" in r.stdout.lower() else "light"
    except Exception:
        pass
    return None


def resolve_appearance(appearance=None):
    """把颜色模式解析成实际的 "dark"/"light"：自动=跟随系统，
    检测不到系统外观时默认暗色（设置面板里有说明）。
    Resolve to the effective "dark"/"light"; Auto follows the system and
    falls back to dark when the system appearance cannot be detected."""
    mode = appearance or _APPEARANCE
    if mode in ("light", "dark"):
        return mode
    return detect_system_appearance() or "dark"


def open_gui_settings_dialog(root, colors):
    """系统设置弹窗：语言（中文/English/双语）+ 颜色（自动/明亮/暗色）。
    保存只写配置，重启应用后生效（弹窗内有说明）；返回控件 dict 供测试。
    System-settings dialog; saving writes config only and takes effect on
    restart (explained in the dialog). Returns a widget dict for tests."""
    top = tk.Toplevel(root)
    top.title(t('系统设置'))
    top.configure(bg=colors["bg"])
    top.transient(root)
    top.resizable(False, False)
    frame = tk.Frame(top, bg=colors["bg"], padx=18, pady=14)
    frame.pack(fill="both", expand=True)
    lang_var = tk.StringVar(value=_SETTINGS["language"])
    appearance_var = tk.StringVar(value=_SETTINGS["appearance"])

    def _label(text, bold=False, dim=False):
        return tk.Label(frame, text=text, bg=colors["bg"],
                        fg=colors["dim"] if dim else colors["fg"],
                        font=("PingFang SC", 12, "bold") if bold else ("PingFang SC", 11),
                        anchor="w", justify="left", wraplength=440)

    def _radio(text, var, value):
        return tk.Radiobutton(
            frame, text=text, variable=var, value=value, bg=colors["bg"],
            fg=colors["fg"], selectcolor=colors["card"],
            activebackground=colors["bg"], activeforeground=colors["fg"],
            font=("PingFang SC", 12), anchor="w")

    _label(t('界面语言'), bold=True).pack(fill="x")
    _radio(t('中文'), lang_var, "zh").pack(fill="x", padx=(12, 0))
    _radio("English", lang_var, "en").pack(fill="x", padx=(12, 0))
    _radio(t('双语'), lang_var, "both").pack(fill="x", padx=(12, 0))
    _label(t('界面颜色'), bold=True).pack(fill="x", pady=(12, 0))
    _radio(t('自动跟随系统'), appearance_var, "auto").pack(fill="x", padx=(12, 0))
    _radio(t('明亮'), appearance_var, "light").pack(fill="x", padx=(12, 0))
    _radio(t('暗色'), appearance_var, "dark").pack(fill="x", padx=(12, 0))
    detected = detect_system_appearance()
    detected_text = (t('暗色') if detected == "dark"
                     else t('明亮') if detected == "light" else t('未检测到'))
    _label(t('当前系统外观：{0}', detected_text), dim=True).pack(fill="x", pady=(12, 0))
    _label(t('检测不到系统外观时，自动模式默认使用暗色。'), dim=True).pack(fill="x")
    _label(t('语言与颜色在重启应用后生效（当前窗口不重建，避免丢失正在进行的工作）。'),
           dim=True).pack(fill="x", pady=(6, 0))

    btns = tk.Frame(frame, bg=colors["bg"])
    btns.pack(fill="x", pady=(14, 0))

    def _save():
        try:
            save_gui_settings(lang_var.get(), appearance_var.get())
        except Exception as exc:
            messagebox.showerror(t('系统设置'), t('保存设置失败：{0}', exc),
                                 parent=top)
            return
        messagebox.showinfo(t('系统设置'), t('设置已保存，重启应用后生效。'),
                            parent=top)
        top.destroy()

    save_btn = ttk.Button(btns, text=t('保存'), command=_save)
    save_btn.pack(side="right")
    ttk.Button(btns, text=t('取消'), command=top.destroy).pack(
        side="right", padx=(0, 8))
    return {"top": top, "language_var": lang_var,
            "appearance_var": appearance_var, "save_button": save_btn}


_dbg_last = {}
def _dbg(msg):
    """诊断日志（同类消息 5 秒节流），写 /tmp/jdit_analyzer_gui.log"""
    import time as _t
    key = msg[:24]
    now = _t.time()
    if now - _dbg_last.get(key, 0) < 5:
        return
    _dbg_last[key] = now
    try:
        with open("/tmp/jdit_analyzer_gui.log", "a") as f:
            f.write(t('[{0}] [诊断] {1}\n', _t.strftime('%H:%M:%S'), msg))
    except Exception:
        pass
APP_TITLE = t('J-DIT Analyzer v{0} — DIT 分区分析', VERSION)
GUI_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = "/tmp/jdit_analyzer_gui.log"
LOCK_PATH = f"/tmp/jdit_analyzer_v{VERSION.replace('.', '_')}.lock"
STATE_PATH = os.path.expanduser("~/.jdit_analyzer_state.json")
STATE_PATH_LEGACY = os.path.expanduser("~/.dit_analyzer_state.json")  # v4.4 及以前
RESOLVE_PROC_PATTERN = r"DaVinci Resolve( Studio)?\.app/Contents/MacOS/Resolve"  # 21.2.1 Studio 版路径带 Studio
RESOLVE_BUNDLE_ID = "com.blackmagic-design.DaVinciResolve"

# 达芬奇脚本 API（外部进程连接）
# DaVinci Resolve scripting API (external process connection)
RESOLVE_API = "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting"
RESOLVE_LIB_CANDIDATES = [
    "/Applications/DaVinci Resolve Studio.app/Contents/Libraries/Fusion/fusionscript.so",
    "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so",
]
RESOLVE_LIB = next((p for p in RESOLVE_LIB_CANDIDATES if os.path.exists(p)), RESOLVE_LIB_CANDIDATES[-1])
os.environ["RESOLVE_SCRIPT_API"] = RESOLVE_API
os.environ["RESOLVE_SCRIPT_LIB"] = RESOLVE_LIB
sys.path.insert(0, os.path.join(RESOLVE_API, "Modules"))

import numpy as np
from PIL import Image, ImageTk
import tkinter as tk
from tkinter import ttk, messagebox

import DaVinciResolveScript as dvr

CSV_SEARCH_ROOTS = [
    os.path.expanduser("~/Desktop/metastills"),
    os.path.expanduser("~/Desktop"),
]
IMAGE_EXTS = {".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp", ".dpx"}

# ============================================================
# 各家 Log 曲线（官方公式）
# Log curves per maker (official formulas)
# ------------------------------------------------------------
# 公式转录自各厂商白皮书，并与 colour-science 开源库逐点交叉核对：
#   S-Log3 10bit 码值 [0%,18%,90%] = [95,420,598] ✓（Sony 官方表）
#   Log3G10 18% 灰 = 1/3 ✓、y=1.0 解码 = 184.32 = 0.18·2^10 ✓
#   LogC4 18% 灰 = 0.2783958 ✓、LogC3 18% 灰 = 0.3910068 ✓
#   D-Log 18% 灰 = 0.3987645 ✓
# 全部黑位锚定在 94-95/1023（约 9.2%）
# ============================================================
_L2 = math.log(2)

# --- ARRI LogC4（ALEXA 35）---
_C4A = (2 ** 18 - 16) / 117.45
_C4B = (1023 - 95) / 1023.0
_C4C = 95 / 1023.0
_C4S = (7 * _L2 * 2 ** (7 - 14 * _C4C / _C4B)) / (_C4A * _C4B)
_C4T = (2 ** (14 * (-_C4C / _C4B) + 6) - 64) / _C4A

def _logc4_enc(x):
    if x >= _C4T:
        return (math.log2(_C4A * x + 64) - 6) / 14 * _C4B + _C4C
    return (x - _C4T) / _C4S

def _logc4_dec(y):
    if y >= 0:
        return (2 ** (14 * ((y - _C4C) / _C4B) + 6) - 64) / _C4A
    return y * _C4S + _C4T

# --- ARRI LogC3（EI800，SUP 3.x，Linear Scene Exposure Factor）---
_C3 = dict(cut=0.010591, a=5.555556, b=0.052272,
           c=0.247190, d=0.385537, e=5.367655, f=0.092809)
_C3YCUT = _C3["c"] * math.log10(_C3["a"] * _C3["cut"] + _C3["b"]) + _C3["d"]

def _logc3_enc(x):
    if x > _C3["cut"]:
        return _C3["c"] * math.log10(_C3["a"] * x + _C3["b"]) + _C3["d"]
    return _C3["e"] * x + _C3["f"]

def _logc3_dec(y):
    if y >= _C3YCUT:
        return (10 ** ((y - _C3["d"]) / _C3["c"]) - _C3["b"]) / _C3["a"]
    return (y - _C3["f"]) / _C3["e"]

# --- Sony S-Log3 ---
def _slog3_enc(x):
    if x < 0.0112500:
        return (95 + x * (171.2102946929 - 95) / 0.0112500) / 1023.0
    return (420 + 261.5 * math.log10((x + 0.01) / 0.19)) / 1023.0

def _slog3_dec(y):
    if y < 171.2102946929 / 1023.0:
        return (y * 1023.0 - 95) * 0.0112500 / (171.2102946929 - 95)
    return 10 ** ((y * 1023.0 - 420) / 261.5) * 0.19 - 0.01

# --- RED Log3G10（v3，白皮书现行版 2017）---
_G10 = dict(a=0.224282, b=155.975327, c=0.01, g=15.1927)

def _log3g10_enc(x):
    xp = x + _G10["c"]
    if xp < 0:
        return xp * _G10["g"]
    return math.copysign(_G10["a"] * math.log10(abs(xp) * _G10["b"] + 1), xp)

def _log3g10_dec(y):
    if y < 0:
        return y / _G10["g"] - _G10["c"]
    return math.copysign((10 ** (abs(y) / _G10["a"]) - 1) / _G10["b"], y) - _G10["c"]

# --- DJI D-Log（白皮书 2017）---
def _dlog_enc(x):
    if x <= 0.0078:
        return 6.025 * x + 0.0929
    return math.log10(x * 0.9892 + 0.0108) * 0.256663 + 0.584555

def _dlog_dec(y):
    if y <= 0.14:
        return (y - 0.0929) / 6.025
    return (10 ** (3.89616 * y - 2.27752) - 0.0108) / 0.9892

# --- 显示域 BT.1886（gamma 2.4）/ Display domain BT.1886 ---
def _disp_enc(x):
    return x ** (1 / 2.4)

def _disp_dec(y):
    return y ** 2.4

# --- 显示域其他官方曲线（随项目输出自动匹配）
# --- Other official display curves (auto-matched to project output) ---
def _srgb_enc(x):
    return 12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055

def _srgb_dec(y):
    return y / 12.92 if y <= 0.04045 else ((y + 0.055) / 1.055) ** 2.4

def _r709_enc(x):
    return 4.5 * x if x < 0.018 else 1.099 * x ** 0.45 - 0.099

def _r709_dec(y):
    return y / 4.5 if y < 0.081 else ((y + 0.099) / 1.099) ** (1 / 0.45)


# 显示域曲线匹配表：按顺序匹配项目输出色彩空间名称（小写子串）
# —— 709-A 与 γ2.4/γ2.2 必须先于 "scene"/通用 709 匹配
DISPLAY_CURVES = [
    (("709-a", "709a"), "Rec.709-A γ1.95",
     lambda x: x ** (1 / 1.95), lambda y: y ** 1.95,
     t('ARRI Rec.709-A（γ1.95 幂函数，官方定义）')),
    (("gamma 2.4", "bt.1886", "1886"), "BT.1886 γ2.4",
     _disp_enc, _disp_dec, t('ITU-R BT.1886 官方换算')),
    (("gamma 2.2",), "γ2.2",
     lambda x: x ** (1 / 2.2), lambda y: y ** 2.2,
     t('幂函数 γ2.2')),
    (("srgb",), "sRGB",
     _srgb_enc, _srgb_dec, t('IEC 61966-2-1（sRGB）官方分段函数')),
    (("scene", "rec.709", "rec709"), "Rec.709 (Scene)",
     _r709_enc, _r709_dec, t('ITU-R BT.709 摄影机 OETF（官方公式）')),
]


def detect_display_profile(cs):
    """按项目色彩科学设置（colorSpaceOutput 等）返回显示域参数。
    返回 dict：label / gray / enc / dec / src / detected / warning。
    Display-domain parameters from the project colour science settings."""
    out = (cs or {}).get("output") or ""
    name_l = out.lower()
    warn = ""
    if any(k in name_l for k in ("hlg", "pq", "2084", "2100")):
        warn = t('项目输出为 HDR（{0}）：SDR 显示域参考不适用，数值仅供参考', out)
    elif any(k in name_l for k in ("intermediate", "wide gamut", "davinci")):
        warn = t('项目输出为 Log/宽色域（{0}）：显示域参考不适用，建议按对应 Log 曲线评价', out)
    for keys, label, enc, dec, src in DISPLAY_CURVES:
        if any(k in name_l for k in keys):
            return {"label": label, "gray": enc(0.18), "enc": enc, "dec": dec,
                    "src": t(src), "detected": out, "warning": warn}
    return {"label": "BT.1886 γ2.4", "gray": 0.18 ** (1 / 2.4),
            "enc": _disp_enc, "dec": _disp_dec,
            "src": "ITU-R BT.1886", "detected": out or t('未检测到'),
            "warning": warn or ("" if out else t('未识别项目输出，按 BT.1886 γ2.4 假定'))}


def _mk_log_profile(key, name, enc, dec, per_stop, src, note):
    """Log 域通用档案：分区边界 = 中灰 ±2.5EV（按官方曲线精确编码）"""
    gray, black = enc(0.18), enc(0.0)
    return {
        "key": key, "name": name, "enc": enc, "dec": dec,
        "gray": gray, "black": black,
        "high_t": enc(0.18 * 2 ** 2.5), "low_t": enc(0.18 * 2 ** -2.5),
        "per_stop": per_stop,   # 灰处局部斜率（仅供参考显示，非常数）
        "src": src, "note": note,
    }

PROFILES = {
    "display": {
        "key": "display", "name": t('显示域 (BT.1886 Gamma 2.4)'),
        "enc": _disp_enc, "dec": _disp_dec,
        "gray": 0.18 ** (1 / 2.4), "black": 0.0,
        "high_t": 0.75, "low_t": 0.25,
        "per_stop": None, "src": t('官方'),
        "note": t('18% 灰 = 48.9 IRE（0.18^(1/2.4)）；分区 25/75 IRE = 达芬奇 Lift/Gamma/Gain 官方作用区'),
    },
    "logc4": _mk_log_profile(
        "logc4", "ARRI LogC4（ALEXA 35）", _logc4_enc, _logc4_dec, 0.056, t('官方'),
        t('18% 灰 0.2784（285/1023）；黑位 0.0929（95/1023）；1.0 = 灰上 +11.4EV——ARRI LogC4 白皮书（2022）')),
    "logc3": _mk_log_profile(
        "logc3", "ARRI LogC3（EI800）", _logc3_enc, _logc3_dec, 0.071, t('官方'),
        t('18% 灰 0.3910（400/1023）；黑位 0.0928——ARRI LogC3 白皮书（SUP 3.x）')),
    "slog3": _mk_log_profile(
        "slog3", "Sony S-Log3", _slog3_enc, _slog3_dec, 0.073, t('官方'),
        t('18% 灰 0.4106（420/1023）；90% 白 0.5846（598/1023）；黑位 0.0929——Sony S-Log3 技术概要')),
    "log3g10": _mk_log_profile(
        "log3g10", "RED Log3G10", _log3g10_enc, _log3g10_dec, 0.062, t('官方'),
        t('18% 灰 1/3（341/1023）；黑位 0.0916；1.0 = 灰上恰好 +10EV——RED Log3G10 白皮书（2017）')),
    "dlog": _mk_log_profile(
        "dlog", "DJI D-Log", _dlog_enc, _dlog_dec, 0.073, t('官方'),
        t('18% 灰 0.3988（408/1023）；黑位 0.0929——DJI D-Log 白皮书（2017）')),
}
DOMAIN_KEYS = list(PROFILES.keys())
# 导入时（默认中文）快照各域/分区文案的中文模板，apply_gui_settings 按语言刷新；
# CLI 无 GUI 加载本模块时不调用 apply，输出保持中文不变。
# Snapshot the Chinese templates at import; apply_gui_settings re-renders
# them per language. Headless CLI loading never calls apply, so its
# output stays Chinese exactly as before.
_PROFILE_TEXT_ZH = {k: (v["name"], v["src"], v["note"]) for k, v in PROFILES.items()}

# 摄影机厂商识别：文件名模式 → (厂商, 建议 Log 域 key)
# Camera maker detection: file-name pattern -> (maker, suggested Log domain)
# 注意：识别的是"拍摄机型"；素材若已 bake LUT（如现场调色 TIFF/QuickTime）仍应选显示域
CAM_PATTERNS = [
    # ARRI: A_0005C004_260405_…（字母_四位卡号C三位条号_日期）——ALEXA 35 与老机型命名相同
    (r"^[A-Za-z]_\d{4}C\d{3}_\d{6}", "logc4", "ARRI"),
    # Sony: A001C001_260405…（AXS 卡：三位卷号+三位条号，无下划线）
    (r"^[A-Za-z]\d{3}C\d{3}", "slog3", "Sony"),
    # RED: A001_C001_…（下划线分隔）
    (r"^[A-Za-z]\d{3}_C\d{3}", "log3g10", "RED"),
    # DJI: DJI_0001 / DJI_0123…
    (r"^DJI_?\d+", "dlog", "DJI"),
]


def detect_camera(filename):
    """按素材文件名识别摄影机厂商。返回 (厂商名, Log域key) 或 None。
    Camera maker from the clip file name: (maker, Log domain key) or None."""
    base = os.path.basename(filename or "")
    for pat, domain, maker in CAM_PATTERNS:
        if re.match(pat, base):
            return maker, domain
    return None


# 目标范围（行业惯例，非官方强制标准）
# Target ranges (industry convention, not an official standard)
ZONE_TARGETS = {
    "highlights":    {"name": t('高光'),          "ire": (70, 90), "diff_limit": 5},
    "midtones_skin": {"name": t('中间调（含肤色）'), "ire": (40, 65), "diff_limit": 3},
    "shadows":       {"name": t('暗部'),          "ire": (2, 10),  "diff_limit": 12},
}
ZONE_ORDER = ["highlights", "midtones_skin", "shadows"]
ZONE_SHORT = {"highlights": t('高光'), "midtones_skin": t('中间调'), "shadows": t('暗部')}
_ZONE_TEXT_ZH = {k: v["name"] for k, v in ZONE_TARGETS.items()}
_ZONE_SHORT_ZH = dict(ZONE_SHORT)

REF_INFO = t("ref_info")   # apply_gui_settings 按语言刷新 / refreshed per language


def classify_color_cast(r, g, b, diff_pct, diff_limit):
    if diff_pct <= diff_limit:
        return t('正常'), "#3a8a3a"
    mean = (r + g + b) / 3
    if mean <= 0:
        return t('正常'), "#3a8a3a"
    dr = (r - g) * 100
    db = (b - g) * 100
    thresh = 1.5
    if dr > thresh and db > thresh:
        return t('偏品(紫)'), "#a05ac0"
    if dr > thresh and db < -thresh:
        return t('偏红'), "#d05050"
    if dr < -thresh and db > thresh:
        return t('偏蓝'), "#5070d0"
    if dr < -thresh and db < -thresh:
        return t('偏绿'), "#50a050"
    if dr > thresh:
        return t('偏品红'), "#c05090"
    if dr < -thresh:
        return t('偏绿黄'), "#90a030"
    if db > thresh:
        return t('偏蓝紫'), "#7060c0"
    return t('偏黄'), "#c0a030"


def analyze_frame(rgb_float, profile):
    """返回 (每区统计 dict, 亮度直方图, 每区掩码 dict, 亮度数组)"""
    luma = 0.2126 * rgb_float[:, :, 0] + 0.7152 * rgb_float[:, :, 1] + 0.0722 * rgb_float[:, :, 2]
    high_t, low_t = profile["high_t"], profile["low_t"]
    masks = {
        "highlights": luma > high_t,
        "midtones_skin": (luma <= high_t) & (luma >= low_t),
        "shadows": luma < low_t,
    }
    results = {}
    total = luma.size
    for zone, mask in masks.items():
        px = rgb_float[mask]
        if px.size == 0:
            results[zone] = None
            continue
        r, g, b = float(px[:, 0].mean()), float(px[:, 1].mean()), float(px[:, 2].mean())
        ire = (0.2126 * r + 0.7152 * g + 0.0722 * b) * 100
        cmax = max(r, g, b)
        diff = ((cmax - min(r, g, b)) / cmax * 100) if cmax > 0 else 0
        cast, cast_color = classify_color_cast(r, g, b, diff, ZONE_TARGETS[zone]["diff_limit"])
        results[zone] = {
            "pct": mask.sum() / total * 100, "ire": ire,
            "r": r * 100, "g": g * 100, "b": b * 100,
            "diff": diff, "cast": cast, "cast_color": cast_color,
        }
    hist = np.histogram(luma, bins=32, range=(0, 1))[0]
    return results, hist, masks, luma


# ============================================================
# 曝光 / 暗部评价
# Exposure / shadow evaluation
# ============================================================
def measure_exposure(luma, profile):
    """曝光/暗部测量。返回 dict（详见 REF_INFO 评价方法）。"""
    flat = np.ravel(luma)
    p50 = float(np.percentile(flat, 50))
    p01 = float(np.percentile(flat, 1))
    clip_hi = float((flat >= 0.996).mean() * 100)
    clip_lo = float((flat <= 0.004).mean() * 100)

    def ev_below_gray(v):
        """按官方曲线解码为场景线性后，计算相对 18% 灰的 EV；无法解码返回 None"""
        try:
            x = profile["dec"](max(float(v), 0.0))
        except Exception:
            return None
        if x is None or x <= 0:
            return None
        return math.log2(x / 0.18)

    ev_gray = ev_below_gray(p50)
    ev_below_gray_p1 = ev_below_gray(p01)   # 黑位深度（灰下几档）
    black_steps = (p01 - profile["black"]) * 1023.0
    return {
        "p50": p50, "p01": p01,
        "clip_hi": clip_hi, "clip_lo": clip_lo,
        "ev_gray": ev_gray, "black_steps": black_steps,
        "ev_below_gray_p1": ev_below_gray_p1,
    }


def format_ev(ev):
    """EV 数值格式化：超范围截断显示"""
    if ev is None:
        return t('低于黑位')
    if ev > 10:
        return "＞+10EV"
    if ev < -10:
        return "＜-10EV"
    return f"{ev:+.2f}EV"


def eval_verdicts(m, profile):
    """根据测量值生成判定文案与颜色。返回 (中灰, 黑位, 截断, 综合) 各 (文本, 颜色)。
    Verdict text+colour per measurement: (gray, black, clipping, summary)."""
    # --- 曝光（中灰）---
    ev = m["ev_gray"]
    if ev is None:
        gray_v = (t('严重偏暗（低于黑位）'), WARN_RED)
    elif abs(ev) <= 1.0 / 3:
        gray_v = (t('曝光正常'), OK_GREEN)
    elif abs(ev) <= 2.0 / 3:
        gray_v = (t('轻微偏{0}', t('亮') if ev > 0 else t('暗')), ORANGE)
    else:
        word = t('偏亮') if ev > 0 else t('偏暗')
        if (ev > 2.0 / 3 and m["clip_hi"] >= 1.0) or (ev < -2.0 / 3 and m["clip_lo"] >= 1.0):
            word += t('（{0}倾向）', t('过曝') if ev > 0 else t('欠曝'))
        gray_v = (word, WARN_RED if abs(ev) > 1.0 else ORANGE)

    # --- 黑位 ---
    steps = m["black_steps"]
    if m["p01"] >= profile["low_t"]:
        black_v = (t('画面无暗部（最暗像素已达中间调）'), FG_DIM)
    elif abs(steps) <= 15 and m["clip_lo"] >= 5:
        black_v = (t('黑位贴零（{0:.0f}% 压在黑位）', m['clip_lo']),
                   WARN_RED if m["clip_lo"] >= 20 else ORANGE)
    elif abs(steps) <= 15:
        black_v = (t('黑位正常'), OK_GREEN)
    elif steps > 0:
        if steps > 40:
            black_v = (t('黑位偏高（抬黑明显）+{0:.0f} 步', steps), WARN_RED)
        else:
            black_v = (t('黑位偏高（抬黑）+{0:.0f} 步', steps), ORANGE)
    else:
        if steps < -40:
            black_v = (t('黑位偏低（压黑明显）{0:.0f} 步', steps), WARN_RED)
        else:
            black_v = (t('黑位偏低（压黑）{0:.0f} 步', steps), ORANGE)

    # --- 截断 ---
    hi, lo = m["clip_hi"], m["clip_lo"]
    parts = []
    if hi >= 1.0:
        parts.append(t('高光溢出 {0:.1f}%', hi))
    elif hi >= 0.2:
        parts.append(t('高光截断轻微 {0:.2f}%', hi))
    if lo >= 1.0:
        parts.append(t('暗部压黑 {0:.1f}%', lo))
    elif lo >= 0.2:
        parts.append(t('暗部截断轻微 {0:.2f}%', lo))
    if not parts:
        clip_v = (t('无截断'), OK_GREEN)
    else:
        clip_v = ("；".join(parts), WARN_RED if (hi >= 1.0 or lo >= 1.0) else ORANGE)

    # --- 综合 ---
    colors = [gray_v[1], black_v[1], clip_v[1]]
    worst = WARN_RED if WARN_RED in colors else (ORANGE if ORANGE in colors else OK_GREEN)
    summary = (t('曝光：{0} ｜ 黑位：{1} ｜ {2}', gray_v[0], black_v[0], clip_v[0]), worst)
    return gray_v, black_v, clip_v, summary


def make_zone_images(arr8, masks):
    """arr8: HxWx3 uint8。生成每区隔离视图：区内原色，区外暗灰。"""
    gray = (arr8.mean(axis=2, keepdims=True) * 0.25).astype(np.uint8)
    out = {}
    for zone, mask in masks.items():
        img_arr = np.where(mask[:, :, None], arr8, gray)
        out[zone] = Image.fromarray(img_arr.astype(np.uint8))
    return out


def compute_content_box(tw, th, cw, ch, rot, W, H):
    """几何计算缩略图中有效画面区（时间线 fit 居中）。
    返回浮点 (x0, y0, x1, y1)；无法计算返回 None。"""
    if not (tw and th and cw and ch and W and H):
        return None
    if rot in (90, 270):
        cw, ch = ch, cw
    s = min(tw / float(cw), th / float(ch))
    rw, rh = cw * s, ch * s
    kx, ky = W / float(tw), H / float(th)
    return ((tw - rw) / 2 * kx, (th - rh) / 2 * ky,
            (tw + rw) / 2 * kx, (th + rh) / 2 * ky)


def shrink_to_black(img, box, max_frac=0.08):
    """将内容区向内收紧到纯黑边内侧（处理细黑缝/非满幅缩放），
    每边最多收紧 max_frac（防止吃掉画面真实的暗部内容）。"""
    try:
        arr = np.asarray(img)
        W, H = img.size
        if arr.ndim == 3:
            rowmx = arr.max(axis=(1, 2))
            colmx = arr.max(axis=(0, 2))
        else:
            rowmx = arr.max(axis=1)
            colmx = arr.max(axis=0)
        x0, y0, x1, y1 = box
        top, bot = int(math.floor(y0)), int(math.ceil(y1))
        left, right = int(math.floor(x0)), int(math.ceil(x1))
        lim_y, lim_x = H * max_frac, W * max_frac
        while top < bot - 1 and rowmx[top] < 4 and (top - y0) < lim_y:
            top += 1
        while bot > top + 1 and rowmx[bot - 1] < 4 and (y1 - bot) < lim_y:
            bot -= 1
        while left < right - 1 and colmx[left] < 4 and (left - x0) < lim_x:
            left += 1
        while right > left + 1 and colmx[right - 1] < 4 and (x1 - right) < lim_x:
            right -= 1
        if right - left < 8 or bot - top < 8:
            return None
        return (left, top, right, bot)
    except Exception:
        return None


def upscale_mask(mask, size):
    """布尔掩码缩放到指定 (w, h)：BILINEAR 平滑后阈值化（边缘平滑）。"""
    if (mask.shape[1], mask.shape[0]) == tuple(size):
        return mask
    m = Image.fromarray(np.where(mask, 255, 0).astype(np.uint8))
    m = m.resize(size, Image.BILINEAR)
    return np.asarray(m) >= 128


def zone_light_dark(ire, lo, hi):
    """分区亮暗判定：正常 / 偏亮 +N / 偏暗 −N（N = 偏离目标区间的 IRE 距离）。
    偏离 ≤5 IRE 橙色提示，>5 红色警示。"""
    if ire < lo:
        d = lo - ire
        return t('偏暗 −{0:.1f}', d), (ORANGE if d <= 5 else WARN_RED)
    if ire > hi:
        d = ire - hi
        return t('偏亮 +{0:.1f}', d), (ORANGE if d <= 5 else WARN_RED)
    return t('正常'), OK_GREEN


def build_view_data(disp_img, ana_img, profile):
    """由显示图 + 分析图生成视图数据（分区统计/曝光评价/直方图/分区隔离视图）。
    disp_img：显示用图（优先源文件原图）；ana_img：分析用图（默认达芬奇渲染图）。
    分析掩码与分析图同尺寸；显示图尺寸不同时上采样掩码。
    返回 dict 含 main/arr8/ana/results/hist/ev/zones。"""
    ana_arr = np.asarray(ana_img, dtype=np.float32) / 255.0
    results, hist, masks, luma = analyze_frame(ana_arr, profile)
    ev = measure_exposure(luma, profile)
    disp_arr8 = np.asarray(disp_img, dtype=np.uint8)
    dw, dh = disp_img.size
    m0 = masks["highlights"]
    if (m0.shape[1], m0.shape[0]) != (dw, dh):
        masks = {z: upscale_mask(m, (dw, dh)) for z, m in masks.items()}
    zones = make_zone_images(disp_arr8, masks)
    return {"main": disp_img, "arr8": disp_arr8, "ana": ana_img,
            "results": results, "hist": hist, "ev": ev, "zones": zones}


# ============================================================
# CSV 元数据
# CSV metadata
# ============================================================
class MetadataDB:
    def __init__(self):
        self.rows = {}
        self.csv_files = []
        self.load()

    def load(self):
        for root in CSV_SEARCH_ROOTS:
            if not os.path.isdir(root):
                continue
            for path in glob.glob(os.path.join(root, "**", "*.csv"), recursive=True):
                try:
                    self._load_csv(path)
                    self.csv_files.append(path)
                except Exception:
                    pass
            if self.csv_files:
                break

    def _load_csv(self, path):
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            for row in csv.DictReader(f):
                name = (row.get("Name") or "").strip()
                if name:
                    self.rows[name] = row

    def lookup(self, filename):
        if not filename:
            return None
        base = os.path.basename(filename)
        stem = base.split(".")[0].strip()
        if stem in self.rows:
            return self.rows[stem]
        for name, row in self.rows.items():
            if base.startswith(name + "."):
                return row
        return None

    @staticmethod
    def summary(row):
        if not row:
            return {}
        return {
            t('场'): row.get("Scene", ""), t('镜'): row.get("Shot", ""), t('条'): row.get("Take", ""),
            "ISO": row.get("EI/ISO (clip)", "") or row.get("EI/ISO (current)", ""),
            t('白平衡'): (row.get("WB (clip)", "") or row.get("WB (current)", "")).replace(" K", "K"),
            t('镜头'): row.get("Lens Model", ""), t('焦段'): row.get("Focal Length", ""),
            t('光圈'): row.get("T-Stop", ""), t('快门'): row.get("Shutter Angle", ""),
            t('滤镜'): row.get("Lens Filter", ""),
        }


# ============================================================
# 达芬奇连接
# DaVinci Resolve connection
# ============================================================
class ResolveBridge:
    def __init__(self):
        self.lock = threading.Lock()
        self.resolve = None
        self.project = None
        self.timeline = None
        self.connect()

    def connect(self):
        with self.lock:
            self.resolve = dvr.scriptapp("Resolve")
            if not self.resolve:
                raise ConnectionError(t('无法连接达芬奇'))
            pm = self.resolve.GetProjectManager()
            self.project = pm.GetCurrentProject()
            if not self.project:
                raise ConnectionError(t('达芬奇没有打开的项目'))
            self.timeline = self.project.GetCurrentTimeline()
            if not self.timeline:
                raise ConnectionError(t('项目没有时间线'))

    def refresh(self):
        try:
            with self.lock:
                pm = self.resolve.GetProjectManager()
                proj = pm.GetCurrentProject()
                tl = proj.GetCurrentTimeline() if proj else None
                self.project, self.timeline = proj, tl
                _dbg(f"refresh proj={proj is not None} tl={tl is not None}")
                return tl is not None
        except Exception as e:
            _dbg(t('refresh 异常: {0}: {1}', type(e).__name__, e))
            return False

    def get_playhead_tc(self):
        with self.lock:
            try:
                return self.timeline.GetCurrentTimecode()
            except Exception:
                return None

    def get_timeline_res(self):
        """时间线分辨率 (w, h)；失败返回 (0, 0)"""
        with self.lock:
            try:
                w = int(self.timeline.GetSetting("timelineResolutionWidth"))
                h = int(self.timeline.GetSetting("timelineResolutionHeight"))
                return w, h
            except Exception:
                return 0, 0

    def get_color_science(self):
        """项目色彩科学（输出色彩空间等）；失败返回空 dict"""
        with self.lock:
            try:
                proj = self.project
                if not proj:
                    return {}
                return {
                    "mode": proj.GetSetting("colorScienceMode") or "",
                    "output": proj.GetSetting("colorSpaceOutput") or "",
                }
            except Exception:
                return {}

    def get_current_clip_name(self):
        with self.lock:
            try:
                item = self.timeline.GetCurrentVideoItem()
                return item.GetName() if item else None
            except Exception:
                return None

    def get_current_clip(self):
        with self.lock:
            try:
                item = self.timeline.GetCurrentVideoItem()
            except Exception:
                return None, {}
        if not item:
            return None, {}
        props = {}
        try:
            mpi = item.GetMediaPoolItem()
            if mpi:
                props = mpi.GetClipProperty() or {}
        except Exception:
            pass
        return item, props

    def get_thumbnail_payload(self):
        """抓取当前渲染缩略图（含调色/输出变换）。返回 (raw_bytes, w, h) 或 None"""
        with self.lock:
            try:
                thumb = self.timeline.GetCurrentClipThumbnailImage()
            except Exception as e:
                _dbg(t('缩略图异常: {0}: {1}', type(e).__name__, e))
                return None
        if not thumb:
            _dbg(t('缩略图为空: {0!r}', thumb))
        elif isinstance(thumb, dict):
            _dbg(t('缩略图 keys={0} w={1} h={2} data_len={3}', list(thumb.keys()), thumb.get('width'), thumb.get('height'), len(thumb.get('data') or '')))
        else:
            _dbg(t('缩略图类型异常: {0}', type(thumb).__name__))
        if not thumb:
            return self._export_frame_payload()
        try:
            w, h = int(thumb["width"]), int(thumb["height"])
            raw = base64.b64decode(thumb["data"])
            if len(raw) < w * h * 3:
                return None
            return raw, w, h
        except Exception:
            return None

    def _export_frame_payload(self):
        """剪辑页回退：缩略图为空时用 Timeline.ExportFrame 抓当前帧（21.1.2+）。
        frameOffset 相对时间线起点；返回 (raw_rgb, w, h) 或 None。"""
        try:
            with self.lock:
                tc = self.timeline.GetCurrentTimecode()
                fps = float(self.timeline.GetSetting("timelineFrameRate") or 24)
                start = int(self.timeline.GetStartFrame())
                parts = [int(x) for x in str(tc).replace(";", ":").split(":")]
                if len(parts) != 4:
                    return None
                abs_frame = int(round(((parts[0] * 3600 + parts[1] * 60 + parts[2]) * fps) + parts[3]))
                offset = abs_frame - start
                if offset < 0:
                    return None
                result = self.timeline.ExportFrame(offset)
            if not result:
                _dbg(t('ExportFrame 空结果 offset={0}', offset))
                return None
            data = result.get("data") if isinstance(result, dict) else None
            if not data:
                _dbg(t('ExportFrame 结果无 data: {0} keys={1}', type(result).__name__, list(result.keys()) if isinstance(result, dict) else '-'))
                return None
            import io
            img = Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")
            _dbg(t('ExportFrame 成功 offset={0} size={1}', offset, img.size))
            return img.tobytes(), img.width, img.height
        except Exception as e:
            _dbg(t('ExportFrame 异常: {0}: {1}', type(e).__name__, e))
            return None

    def list_timeline_items(self):
        out = []
        with self.lock:
            try:
                n = self.timeline.GetTrackCount("video")
                for ti in range(1, n + 1):
                    items = self.timeline.GetItemListInTrack("video", ti) or []
                    track_name = self.timeline.GetTrackName("video", ti)
                    for it in items:
                        entry = {"item": it, "track": track_name, "name": it.GetName(),
                                 "start": it.GetStart(), "end": it.GetEnd(), "props": {}}
                        try:
                            mpi = it.GetMediaPoolItem()
                            if mpi:
                                entry["props"] = mpi.GetClipProperty() or {}
                        except Exception:
                            pass
                        out.append(entry)
            except Exception:
                pass
        return out

    def seek(self, tc):
        with self.lock:
            try:
                return bool(self.timeline.SetCurrentTimecode(tc))
            except Exception:
                return False


def payload_to_image(payload):
    """(raw_bytes, w, h) → PIL RGB 图像"""
    raw, w, h = payload
    arr = np.frombuffer(raw, dtype=np.uint8)
    if arr.size < w * h * 3:
        return None
    return Image.fromarray(arr[:w * h * 3].reshape(h, w, 3).copy())


def frame_to_tc(frame, fps=24.0):
    ff = int(round(frame % fps))
    s = int(frame // fps)
    return "%02d:%02d:%02d:%02d" % (s // 3600, (s % 3600) // 60, s % 60, ff)


# ============================================================
# 窗口位置记忆
# Window position memory
# ============================================================
def load_window_state():
    try:
        with open(STATE_PATH, "r") as f:
            return json.load(f)
    except Exception:
        pass
    # 迁移：读取 v4.4 及以前的旧状态文件
    try:
        with open(STATE_PATH_LEGACY, "r") as f:
            return json.load(f)
    except Exception:
        return None


DEFAULT_GEO = (1280, 880, 60, 45)   # w, h, x, y（无有效记忆时的默认）


def sane_geometry(state, root):
    """校验并钳制窗口几何到屏幕内（v4.8）。
    防两类事故：① 状态文件被异常数据污染（尺寸过小/超大）；
    ② 位置在屏幕外 → 底部工具栏被裁掉看不见。
    返回 (x, y, w, h)。"""
    try:
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    except Exception:
        sw, sh = 1920, 1080
    w, h = DEFAULT_GEO[0], DEFAULT_GEO[1]
    if isinstance(state, dict):
        try:
            tw, th = int(state.get("w", 0)), int(state.get("h", 0))
            if 1020 <= tw and 680 <= th:          # 低于最小尺寸视为垃圾数据
                w, h = tw, th
        except (TypeError, ValueError):
            pass
    w = max(1020, min(w, sw))                      # 宽不超屏
    h = max(680, min(h, sh - 110))                 # 高留出菜单栏/程序坞
    x, y = DEFAULT_GEO[2], DEFAULT_GEO[3]
    if isinstance(state, dict):
        try:
            tx, ty = int(state.get("x", -1)), int(state.get("y", -1))
            if tx >= 0 and ty >= 0:
                x, y = tx, ty
        except (TypeError, ValueError):
            pass
    x = max(0, min(x, sw - w))                     # 整窗横向在屏内
    y = max(25, min(y, sh - h - 50))               # 整窗纵向在屏内（留程序坞余量）
    return x, y, w, h


def save_window_state(root, layout=None):
    try:
        state = {"x": root.winfo_x(), "y": root.winfo_y(),
                 "w": root.winfo_width(), "h": root.winfo_height()}
        if layout:
            state["layout"] = layout
        with open(STATE_PATH, "w") as f:
            json.dump(state, f)
    except Exception:
        pass


def get_frontmost_bundle_id():
    """返回当前前台应用 bundle ID（lsappinfo，无需辅助权限）；失败返回 ''"""
    try:
        r = subprocess.run(["lsappinfo", "front"], capture_output=True,
                           text=True, timeout=5)
        asn = r.stdout.strip()
        if not asn:
            return ""
        r2 = subprocess.run(["lsappinfo", "info", "-only", "bundleid", asn],
                            capture_output=True, text=True, timeout=5)
        return r2.stdout.strip()
    except Exception:
        return ""


# ============================================================
# GUI（界面语言/颜色见上方系统设置）
# GUI (UI language/appearance: see System Settings above)
# ============================================================
# 配色：暗色（达芬奇风格，原外观）/ 明亮 两套，系统设置里切换（重启生效）
# Palettes: dark (DaVinci-style, original look) / light, switched in
# System Settings (takes effect on restart). 语义色（判定绿/红/橙）两套
# 各自调对比度，含义不变。Semantic verdict colours keep their meaning.
PALETTES = {
    "dark": {
        "BG": "#232323", "BG2": "#2e2e2e", "BG3": "#383838",
        "BORDER": "#3c3c3c", "FG": "#d4d4d4", "FG_DIM": "#9a9a9a",
        "FG_STRONG": "#e8e8e8", "FG_FAINT": "#777777",
        "BG_HOVER": "#484848", "BG_PRESSED": "#2a2a2a",
        "CANVAS_BG": "#101010", "HIST_BAR": "#7a7a7a",
        "ACCENT": "#e64b3d", "OK_GREEN": "#5cb85c",
        "WARN_RED": "#e06060", "ORANGE": "#d09040",
    },
    "light": {
        "BG": "#f5f5f7", "BG2": "#ffffff", "BG3": "#e9e9ed",
        "BORDER": "#d1d1d6", "FG": "#1d1d1f", "FG_DIM": "#6e6e73",
        "FG_STRONG": "#000000", "FG_FAINT": "#8e8e93",
        "BG_HOVER": "#dedee4", "BG_PRESSED": "#d1d1d6",
        "CANVAS_BG": "#e5e5ea", "HIST_BAR": "#8e8e93",
        "ACCENT": "#d63a2c", "OK_GREEN": "#2e7d32",
        "WARN_RED": "#c62828", "ORANGE": "#b26a00",
    },
}
# 当前配色全局（apply_gui_settings 在建界面前按设置赋值；默认暗色原外观）
# Active palette globals, assigned by apply_gui_settings before the UI
# is built; dark (original look) until then.
BG = PALETTES["dark"]["BG"]
BG2 = PALETTES["dark"]["BG2"]
BG3 = PALETTES["dark"]["BG3"]
BORDER = PALETTES["dark"]["BORDER"]
FG = PALETTES["dark"]["FG"]
FG_DIM = PALETTES["dark"]["FG_DIM"]
FG_STRONG = PALETTES["dark"]["FG_STRONG"]
FG_FAINT = PALETTES["dark"]["FG_FAINT"]
BG_HOVER = PALETTES["dark"]["BG_HOVER"]
BG_PRESSED = PALETTES["dark"]["BG_PRESSED"]
CANVAS_BG = PALETTES["dark"]["CANVAS_BG"]
HIST_BAR = PALETTES["dark"]["HIST_BAR"]
ACCENT = PALETTES["dark"]["ACCENT"]
OK_GREEN = PALETTES["dark"]["OK_GREEN"]
WARN_RED = PALETTES["dark"]["WARN_RED"]
ORANGE = PALETTES["dark"]["ORANGE"]


def apply_gui_settings(settings=None):
    """应用系统设置（语言+颜色）到本进程：刷新模块级文案与配色全局。
    必须在建界面前调用；运行中改设置只写配置、重启后由这里生效。
    Apply settings (language + appearance) to this process: refresh
    module-level text and palette globals. Call before building the UI;
    changing settings at runtime only writes config until restart."""
    global _LANG, _APPEARANCE, _RESOLVED_APPEARANCE, APP_TITLE, REF_INFO
    if settings is None:
        settings = load_gui_settings()
    _SETTINGS.update(settings)
    _LANG = settings.get("language") if settings.get("language") in GUI_LANGUAGES else "zh"
    _APPEARANCE = (settings.get("appearance")
                   if settings.get("appearance") in GUI_APPEARANCES else "auto")
    _RESOLVED_APPEARANCE = resolve_appearance(_APPEARANCE)
    globals().update(PALETTES[_RESOLVED_APPEARANCE])
    APP_TITLE = t('J-DIT Analyzer v{0} — DIT 分区分析', VERSION)
    REF_INFO = t("ref_info")
    for key, (name, src, note) in _PROFILE_TEXT_ZH.items():
        PROFILES[key]["name"] = t(name)
        PROFILES[key]["src"] = t(src)
        PROFILES[key]["note"] = t(note)
    for key, name in _ZONE_TEXT_ZH.items():
        ZONE_TARGETS[key]["name"] = t(name)
    for key, name in _ZONE_SHORT_ZH.items():
        ZONE_SHORT[key] = t(name)
    # DISPLAY_CURVES 的 src 是中文模板，detect_display_profile 返回时 t() 翻译
    cls = globals().get("DITApp")
    if cls is not None:
        cls.LAYOUTS = [(key, t(name)) for key, name in _LAYOUT_TEXT_ZH]
    return {"language": _LANG, "appearance": _APPEARANCE,
            "resolved_appearance": _RESOLVED_APPEARANCE}


def setup_theme(root):
    """按当前配色（暗色达芬奇风格 / 明亮）设置 ttk 主题。
    Apply the active palette (dark DaVinci-style / light) to ttk."""
    root.configure(bg=BG)
    style = ttk.Style(root)
    try:
        style.theme_use("clam")   # clam 支持最深度的颜色定制
    except Exception:
        pass
    style.configure(".", background=BG, foreground=FG,
                    fieldbackground=BG2, bordercolor=BORDER,
                    lightcolor=BG2, darkcolor=BORDER)
    style.configure("TFrame", background=BG)
    style.configure("TLabelframe", background=BG, bordercolor=BORDER,
                    relief="solid", borderwidth=1)
    style.configure("TLabelframe.Label", background=BG, foreground=FG_DIM)
    style.configure("TLabel", background=BG, foreground=FG)
    style.configure("TButton", background=BG3, foreground=FG,
                    bordercolor=BORDER, lightcolor=BG3, darkcolor=BORDER,
                    padding=(8, 3))
    style.map("TButton",
              background=[("active", BG_HOVER), ("pressed", BG_PRESSED)],
              foreground=[("active", FG_STRONG)])
    style.configure("TCheckbutton", background=BG, foreground=FG)
    style.map("TCheckbutton",
              background=[("active", BG)],
              indicatorcolor=[("selected", ACCENT), ("!selected", BG2)])
    style.configure("TRadiobutton", background=BG, foreground=FG)
    style.map("TRadiobutton",
              background=[("active", BG)],
              indicatorcolor=[("selected", ACCENT), ("!selected", BG2)])
    # 下拉框（分析域选择）深色化
    style.configure("TCombobox", fieldbackground=BG2, background=BG3,
                    foreground=FG, bordercolor=BORDER, lightcolor=BG2,
                    darkcolor=BORDER, arrowcolor=FG, selectbackground=BG3,
                    selectforeground=FG_STRONG, padding=(6, 2))
    style.map("TCombobox",
              fieldbackground=[("readonly", BG2)],
              background=[("active", BG3)],
              foreground=[("active", FG_STRONG)])
    style.configure("TSeparator", background=BORDER)
    root.option_add("*Font", ("PingFang SC", 12))


setup_dark_theme = setup_theme   # 旧名兼容 / legacy alias


_LAYOUT_TEXT_ZH = [
    ("grid", '2×2 等大'),
    ("leftbig", '源图左大 · 右列三小'),
    ("rightbig", '源图右大 · 左列三小'),
    ("topbig", '源图上大 · 下排三小'),
    ("bottombig", '源图下大 · 上排三小'),
]


class DITApp:
    LAYOUTS = [
        ("grid", t('2×2 等大')),
        ("leftbig", t('源图左大 · 右列三小')),
        ("rightbig", t('源图右大 · 左列三小')),
        ("topbig", t('源图上大 · 下排三小')),
        ("bottombig", t('源图下大 · 上排三小')),
    ]
    POLL_MS = 300
    UI_TICK_MS = 120

    def __init__(self, root, settings=None):
        # 系统设置（语言/颜色）在建界面前应用；运行中改设置重启后生效
        apply_gui_settings(settings)
        self.root = root
        self.root.title(APP_TITLE)
        # 注意：不在此处设置窗口尺寸——由 run_gui 按状态文件恢复
        # （尺寸记忆 + 屏幕钳制），否则会覆盖恢复值
        self.root.minsize(1020, 680)

        self.bridge = None
        self.meta_db = MetadataDB()
        self.result_q = queue.Queue()
        self.poll_enabled = tk.BooleanVar(value=True)
        self.follow_grade = tk.BooleanVar(value=True)   # 分析跟随调色（数值取达芬奇渲染图）
        self.auto_fit = tk.BooleanVar(value=True)
        self.domain_var = tk.StringVar(value="display")
        self.layout_var = tk.StringVar(value="grid")
        try:
            _st = load_window_state() or {}
            if _st.get("layout") in dict(self.LAYOUTS):
                self.layout_var.set(_st["layout"])
        except Exception:
            pass
        self.last_tc = None
        self.dv_dead = False

        # 画面变化检测（哈希）与缓存
        self._last_hash = None
        self._last_clip_name = None
        self._analysis_busy = False
        self._raw_cache = None    # 最近一帧完整数据（供分析域切换即时重算）
        self._cs_dirty = False    # 项目色彩科学待刷新（检测线程置位，UI 线程应用）

        # 相对置顶：达芬奇前台 → 窗口浮起；其他应用前台 → 窗口正常层级
        self._float_wanted = False   # 检测线程写入的目标状态
        self._float_applied = False  # UI 线程已应用的状态

        # 四视图共享画面区域 (rx0, ry0, rx1, ry1)——四视图同框
        self.region = None
        self.view_imgs = {}
        self._render_job = None
        self._drag_last = None

        self._build_ui()

        try:
            self.bridge = ResolveBridge()
            self.status(t('已连接达芬奇'))
        except Exception as e:
            messagebox.showerror(t('连接失败'), t('无法连接达芬奇：{0}\n\n请确认达芬奇已打开且有项目。', e))
            raise

        # 显示域匹配项目色彩科学（启动时检测一次）
        try:
            self._refresh_display_profile(announce=True)
        except Exception:
            traceback.print_exc()

        threading.Thread(target=self._poll_loop, daemon=True).start()
        threading.Thread(target=self._watchdog_loop, daemon=True).start()
        self.root.after(self.UI_TICK_MS, self._tick)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------------- UI ----------------
    def _build_ui(self):
        setup_theme(self.root)
        mono = ("Menlo", 11)

        info = ttk.Frame(self.root, padding=(10, 5))
        info.pack(side="top", fill="x")
        self.lbl_clip = tk.Label(info, text=t('当前片段：—'), bg=BG, fg=FG_STRONG,
                                 font=("PingFang SC", 13, "bold"), anchor="w")
        self.lbl_clip.pack(fill="x")
        self.lbl_meta = tk.Label(info, text=t('元数据：等待播放头…'), bg=BG, fg=FG_DIM,
                                 anchor="w", justify="left")
        self.lbl_meta.pack(fill="x")

        # 曝光 / 暗部评价面板（取代原 RGB 波形区；构建后 pack 到底部）
        evalf = ttk.LabelFrame(self.root, text=t(' 曝光 / 暗部评价 '), padding=(8, 2))
        self.eval_frame = evalf

        left = tk.Frame(evalf, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        self.lbl_summary = tk.Label(left, text=t('综合判定：等待画面…'), bg=BG, fg=FG_DIM,
                                    font=("PingFang SC", 12, "bold"), anchor="w")
        self.lbl_summary.grid(row=0, column=0, columnspan=5, sticky="w", pady=(0, 2))
        for ci, htxt in enumerate([t('指标'), t('官方参考'), t('画面实测'), t('偏差'), t('判定')]):
            tk.Label(left, text=htxt, bg=BG, fg=FG_DIM,
                     font=("PingFang SC", 10)).grid(row=1, column=ci, sticky="w", padx=(0, 16))
        # 数据行：[官方参考, 画面实测, 偏差, 判定]
        self.eval_cells = {}
        rows = [("gray", t('18% 中灰（曝光）')), ("black", t('黑位（暗部基准）')), ("clip", t('高光 / 暗部截断'))]
        for ri, (key, label) in enumerate(rows, start=2):
            tk.Label(left, text=label, bg=BG, fg=FG,
                     font=("PingFang SC", 11)).grid(row=ri, column=0, sticky="w", padx=(0, 16))
            cells = []
            for ci in range(1, 5):
                c = tk.Label(left, text="—", bg=BG, fg=FG_DIM, font=("PingFang SC", 11))
                c.grid(row=ri, column=ci, sticky="w", padx=(0, 16))
                cells.append(c)
            self.eval_cells[key] = cells
        self.lbl_evalnote = tk.Label(
            left, text=t('实测：中灰 = 亮度中位值 P50 · 黑位 = 最暗 1% 基准 P1；EV 按官方曲线精确解码换算；阈值为工程惯例'),
            bg=BG, fg=FG_FAINT, font=("PingFang SC", 9), anchor="w")
        self.lbl_evalnote.grid(row=5, column=0, columnspan=5, sticky="w")

        self.canvas_hist = tk.Canvas(evalf, width=330, height=124, bg=CANVAS_BG,
                                     highlightthickness=0)
        self.canvas_hist.pack(side="right", fill="y", padx=(10, 0), pady=(0, 2))

        bar = ttk.Frame(self.root, padding=(10, 4))
        bar.pack(side="bottom", fill="x", pady=(4, 2))
        ttk.Checkbutton(bar, text=t('跟随播放头'), variable=self.poll_enabled).pack(side="left")
        ttk.Checkbutton(bar, text=t('分析跟随调色'), variable=self.follow_grade,
                        command=self._on_source_mode_change).pack(side="left", padx=(14, 0))
        ttk.Checkbutton(bar, text=t('新帧自动适应'), variable=self.auto_fit).pack(side="left", padx=(14, 0))
        ttk.Label(bar, text=t('分析域：')).pack(side="left", padx=(14, 0))
        self.domain_combo = ttk.Combobox(
            bar, state="readonly", width=26,
            values=[PROFILES[k]["name"] for k in DOMAIN_KEYS],
            font=("PingFang SC", 11))
        self.domain_combo.set(PROFILES[self.domain_var.get()]["name"])
        self.domain_combo.pack(side="left")
        self.domain_combo.bind("<<ComboboxSelected>>", self._on_combo_change)
        ttk.Label(bar, text=t('布局：')).pack(side="left", padx=(14, 0))
        self.layout_combo = ttk.Combobox(
            bar, state="readonly", width=16,
            values=[name for _, name in self.LAYOUTS],
            font=("PingFang SC", 11))
        self.layout_combo.set(dict(self.LAYOUTS)[self.layout_var.get()])
        self.layout_combo.pack(side="left")
        self.layout_combo.bind("<<ComboboxSelected>>", self._on_layout_change)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Label(bar, text=t('缩放：')).pack(side="left")
        ttk.Button(bar, text="−", width=3, command=lambda: self._zoom_center(1 / 1.25)).pack(side="left", padx=1)
        ttk.Button(bar, text="＋", width=3, command=lambda: self._zoom_center(1.25)).pack(side="left", padx=1)
        ttk.Button(bar, text="1:1", width=5, command=lambda: self._set_zoom(1.0)).pack(side="left", padx=1)
        ttk.Button(bar, text=t('适应'), width=5,
                   command=lambda: (self.auto_fit.set(True), self._fit_all())).pack(side="left", padx=1)
        self.lbl_zoom = tk.Label(bar, text="—", bg=BG, fg=FG_DIM, font=mono)
        self.lbl_zoom.pack(side="left", padx=(10, 0))
        ttk.Button(bar, text=t('参考标准'), command=self._show_ref_info).pack(side="right")
        ttk.Button(bar, text=t('系统设置'),
                   command=self._show_settings).pack(side="right", padx=(0, 6))
        self.lbl_status = tk.Label(bar, text=t('就绪'), bg=BG, fg=FG_DIM,
                                   font=("PingFang SC", 10))
        self.lbl_status.pack(side="right", padx=10)

        # 评价面板 pack 到底部（bar 先 pack 占最底边，evalf 在其上方；
        # 二者先于视图区分配空间 → 任何布局/窗口尺寸下都保证可见）
        evalf.pack(side="bottom", fill="x", padx=10, pady=(4, 0))

        # 中部四视图（最后 pack，占据剩余全部空间；布局可切换：
        # 2×2 / 左大 / 右大 / 上大 / 下大）
        mid = ttk.Frame(self.root, padding=(10, 0))
        mid.pack(side="top", fill="both", expand=True)
        self.mid = mid
        self._ensure_view_widgets()
        self._apply_layout()

    def _ensure_view_widgets(self):
        """创建四视图控件（仅一次）。布局切换只重排不重建（v4.9 提速）。"""
        if getattr(self, "_views_created", False):
            return

        def make_lf(title):
            lf = ttk.LabelFrame(self.mid, text=title, padding=3)
            cap = tk.Label(lf, text="—", bg=BG, fg=FG_DIM,
                           font=("PingFang SC", 11), anchor="w")
            cap.pack(fill="x")
            # 请求尺寸设小：画布实际大小由网格权重拉伸决定。
            # 若用 Tk 默认请求(283×198)，三行布局的最小总高会超出窗口，
            # 把底部评价面板/工具栏挤出屏幕外
            cv = tk.Canvas(lf, bg=CANVAS_BG, highlightthickness=0, cursor="fleur",
                           width=10, height=10)
            cv.pack(fill="both", expand=True)
            return lf, cap, cv

        lf_main, self.cap_main, self.canvas_main = make_lf(t(' 主视图 '))
        self._lf_main = lf_main
        self.zone_canvases = {}
        self.zone_captions = {}
        self._zone_lfs = {}
        for zone in ZONE_ORDER:
            lf, cap, cv = make_lf(t(' {0}区域 ', ZONE_SHORT[zone]))
            self._zone_lfs[zone] = lf
            self.zone_canvases[zone] = cv
            self.zone_captions[zone] = cap

        # 视图交互（四视图同框同步，一次绑定长期有效）
        for cv in [self.canvas_main] + list(self.zone_canvases.values()):
            cv.bind("<MouseWheel>", self._on_wheel)
            cv.bind("<Button-2>", self._on_press)
            cv.bind("<B2-Motion>", self._on_drag)
            cv.bind("<ButtonPress-1>", self._on_press)
            cv.bind("<B1-Motion>", self._on_drag)
            cv.bind("<Configure>", lambda e: self._schedule_render())
        self._views_created = True

    def _apply_layout(self):
        """按当前布局重排四视图（控件复用，即时切换）"""
        self._ensure_view_widgets()
        lf_main = self._lf_main
        zone_lfs = self._zone_lfs
        for w in self.mid.winfo_children():
            w.grid_forget()
        # 清除旧网格行列配置（防残留权重产生空条）
        for i in range(4):
            self.mid.rowconfigure(i, weight=0, uniform="")
            self.mid.columnconfigure(i, weight=0, uniform="")

        layout = self.layout_var.get()
        if layout == "leftbig":
            # 源图左大（约 3/4 宽），右列三个小图
            for i in range(3):
                self.mid.rowconfigure(i, weight=1, uniform="v")
            self.mid.columnconfigure(0, weight=3, uniform="h")
            self.mid.columnconfigure(1, weight=1, uniform="h")
            lf_main.grid(row=0, column=0, rowspan=3, sticky="nsew",
                         padx=(0, 4), pady=4)
            for i, zone in enumerate(ZONE_ORDER):
                zone_lfs[zone].grid(row=i, column=1, sticky="nsew", padx=(4, 0),
                                    pady=(0, 4) if i < 2 else (4, 0))
        elif layout == "rightbig":
            # 源图右大（约 3/4 宽），左列三个小图
            for i in range(3):
                self.mid.rowconfigure(i, weight=1, uniform="v")
            self.mid.columnconfigure(0, weight=1, uniform="h")
            self.mid.columnconfigure(1, weight=3, uniform="h")
            lf_main.grid(row=0, column=1, rowspan=3, sticky="nsew",
                         padx=(4, 0), pady=4)
            for i, zone in enumerate(ZONE_ORDER):
                zone_lfs[zone].grid(row=i, column=0, sticky="nsew", padx=(0, 4),
                                    pady=(0, 4) if i < 2 else (4, 0))
        elif layout == "topbig":
            # 源图上大（约 3/4 高），下排三个小图
            for i in range(3):
                self.mid.columnconfigure(i, weight=1, uniform="h")
            self.mid.rowconfigure(0, weight=3, uniform="v")
            self.mid.rowconfigure(1, weight=1, uniform="v")
            lf_main.grid(row=0, column=0, columnspan=3, sticky="nsew",
                         padx=4, pady=(0, 4))
            for i, zone in enumerate(ZONE_ORDER):
                zone_lfs[zone].grid(row=1, column=i, sticky="nsew",
                                    padx=(4, 0) if i == 0 else 4, pady=(4, 0))
        elif layout == "bottombig":
            # 源图下大（约 3/4 高），上排三个小图
            for i in range(3):
                self.mid.columnconfigure(i, weight=1, uniform="h")
            self.mid.rowconfigure(0, weight=1, uniform="v")
            self.mid.rowconfigure(1, weight=3, uniform="v")
            lf_main.grid(row=1, column=0, columnspan=3, sticky="nsew",
                         padx=4, pady=(4, 0))
            for i, zone in enumerate(ZONE_ORDER):
                zone_lfs[zone].grid(row=0, column=i, sticky="nsew",
                                    padx=(4, 0) if i == 0 else 4, pady=(0, 4))
        else:
            # 2×2 等大：主视图左上，高光右上、中间调左下、暗部右下
            self.mid.columnconfigure(0, weight=1, uniform="views")
            self.mid.columnconfigure(1, weight=1, uniform="views")
            self.mid.rowconfigure(0, weight=1, uniform="views")
            self.mid.rowconfigure(1, weight=1, uniform="views")
            lf_main.grid(row=0, column=0, sticky="nsew", padx=(0, 4), pady=(0, 4))
            grid_slots = {"highlights": (0, 1), "midtones_skin": (1, 0), "shadows": (1, 1)}
            for zone, (r_, c_) in grid_slots.items():
                zone_lfs[zone].grid(row=r_, column=c_, sticky="nsew",
                                    padx=(4, 0) if c_ == 1 else (0, 4),
                                    pady=(0, 4) if r_ == 0 else (4, 0))

    def _on_layout_change(self, _event=None):
        sel = self.layout_combo.get()
        for key, name in self.LAYOUTS:
            if name == sel:
                self.layout_var.set(key)
                break
        self._apply_layout()
        self.status(t('布局：{0}', sel))

    def _show_settings(self):
        """系统设置弹窗：语言/颜色选择，保存后重启生效。
        System-settings dialog; saving applies on restart."""
        return open_gui_settings_dialog(
            self.root, {"bg": BG, "fg": FG, "dim": FG_DIM, "card": BG2})

    def _show_ref_info(self):
        top = tk.Toplevel(self.root)
        top.title(t('参考标准与数据来源'))
        top.geometry("680x660")
        top.configure(bg=BG)
        top.transient(self.root)
        txt = tk.Text(top, wrap="word", font=("PingFang SC", 11), padx=12, pady=10,
                      bg=BG2, fg=FG, relief="flat", insertbackground=FG,
                      selectbackground=ACCENT, selectforeground="#ffffff")
        txt.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        # 顶部动态显示当前项目色彩科学检测结果（打开时重新检测）
        head = ""
        try:
            cs = self.bridge.get_color_science() if self.bridge else {}
            dp = detect_display_profile(cs)
            head = (t('【当前项目色彩科学（实时检测）】\n• 色彩科学模式：{0}\n• 输出色彩空间：{1}\n• 显示域参考：{2}，18% 灰 = {3:.1f} IRE（{4}）\n', cs.get('mode') or t('未知'), dp['detected'], dp['label'], dp['gray'] * 100, dp['src'])
                    + (f"• ⚠ {dp['warning']}\n" if dp["warning"] else "")
                    + "\n")
        except Exception:
            head = ""
        txt.insert("1.0", head + REF_INFO)
        txt.config(state="disabled")
        ttk.Button(top, text=t('关闭'), command=top.destroy).pack(pady=8)

    # ---------------- 变换（四视图同步） ----------------
    def _schedule_render(self):
        if self._render_job:
            return
        self._render_job = self.root.after_idle(self._do_render)

    def _do_render(self):
        self._render_job = None
        self._render_all()

    def _lock_zoom(self):
        """手动缩放/平移后锁定缩放，不再被新帧"自动适应"重置"""
        if self.auto_fit.get():
            self.auto_fit.set(False)

    def _on_wheel(self, event):
        if self.region is None:
            return
        self._lock_zoom()
        factor = 1.1 ** max(-6, min(6, event.delta))
        self._zoom_at(factor, event.widget, event.x, event.y)

    def _on_press(self, event):
        self._drag_last = (event.x, event.y)

    def _on_drag(self, event):
        if self.region is None or not self._drag_last:
            return
        self._lock_zoom()
        rw, rh = self._region_wh()
        s, ox, oy, dw, dh = self._canvas_fit(event.widget, rw, rh)
        if s <= 0:
            return
        dx = event.x - self._drag_last[0]
        dy = event.y - self._drag_last[1]
        self._drag_last = (event.x, event.y)
        self._pan(-dx / s, -dy / s)
        self._render_all()

    # ---------------- 共享画面区域（四视图同框） ----------------
    def _region_wh(self):
        r = self.region
        return (r[2] - r[0], r[3] - r[1]) if r else (0.0, 0.0)

    def _canvas_fit(self, canvas, rw, rh):
        """区域在画布上的等比适配。返回 (scale, ox, oy, dw, dh)。"""
        cw, ch = canvas.winfo_width(), canvas.winfo_height()
        if rw <= 0 or rh <= 0 or cw < 1 or ch < 1:
            return 0.0, 0.0, 0.0, 0.0, 0.0
        s = min(cw / rw, ch / rh)
        dw, dh = rw * s, rh * s
        return s, (cw - dw) / 2.0, (ch - dh) / 2.0, dw, dh

    def _pan(self, dx_img, dy_img):
        img = self.view_imgs.get("main")
        if img is None:
            return
        rx0, ry0, rx1, ry1 = self.region
        iw, ih = img.size
        rw, rh = rx1 - rx0, ry1 - ry0
        nx0 = min(max(rx0 + dx_img, 0.0), iw - rw)
        ny0 = min(max(ry0 + dy_img, 0.0), ih - rh)
        self.region = (nx0, ny0, nx0 + rw, ny0 + rh)

    def _zoom_at(self, factor, canvas, mx, my):
        """以光标处图像坐标为锚缩放画面区域"""
        rx0, ry0, rx1, ry1 = self.region
        rw, rh = rx1 - rx0, ry1 - ry0
        s, ox, oy, dw, dh = self._canvas_fit(canvas, rw, rh)
        if s <= 0:
            return
        px = rx0 + (mx - ox) / s
        py = ry0 + (my - oy) / s
        self._set_region_about(px, py, factor)
        self._render_all()

    def _set_region_about(self, px, py, factor):
        """以图像坐标 (px,py) 为锚缩放区域（factor>1 放大）；区域保持
        图像宽高比并钳制在图像范围内（最小 8 图像像素宽）。"""
        img = self.view_imgs.get("main")
        if img is None:
            return
        iw, ih = img.size
        rx0, ry0, rx1, ry1 = self.region
        rw, rh = rx1 - rx0, ry1 - ry0
        rw2 = min(max(rw / factor, 8.0), float(iw))
        rh2 = rw2 * ih / float(iw)
        if rh2 < 1.0:
            rh2 = 1.0
            rw2 = rh2 * iw / float(ih)
        nx0 = px - (px - rx0) * (rw2 / rw)
        ny0 = py - (py - ry0) * (rh2 / rh)
        nx0 = min(max(nx0, 0.0), iw - rw2)
        ny0 = min(max(ny0, 0.0), ih - rh2)
        self.region = (nx0, ny0, nx0 + rw2, ny0 + rh2)

    def _zoom_center(self, factor):
        if self.region is None:
            return
        self._lock_zoom()
        rx0, ry0, rx1, ry1 = self.region
        self._set_region_about((rx0 + rx1) / 2.0, (ry0 + ry1) / 2.0, factor)
        self._render_all()

    def _set_zoom(self, scale):
        """按主画布目标比例设置（1.0 = 1:1，主视图一个图像像素一屏像素）"""
        if self.region is None:
            return
        self._lock_zoom()
        img = self.view_imgs.get("main")
        if img is None:
            return
        iw, ih = img.size
        rx0, ry0, rx1, ry1 = self.region
        cx, cy = (rx0 + rx1) / 2.0, (ry0 + ry1) / 2.0
        cw = max(self.canvas_main.winfo_width(), 10)
        rw2 = min(max(cw / scale, 8.0), float(iw))
        rh2 = rw2 * ih / float(iw)
        nx0 = min(max(cx - rw2 / 2.0, 0.0), iw - rw2)
        ny0 = min(max(cy - rh2 / 2.0, 0.0), ih - rh2)
        self.region = (nx0, ny0, nx0 + rw2, ny0 + rh2)
        self._render_all()

    def _fit_all(self):
        img = self.view_imgs.get("main")
        if img is None:
            return
        self.region = (0.0, 0.0, float(img.width), float(img.height))
        self._render_all()

    def _render_all(self):
        try:
            self._render_one(self.canvas_main, self.view_imgs.get("main"), "_photo_main")
            for zone in ZONE_ORDER:
                self._render_one(self.zone_canvases[zone], self.view_imgs.get(zone),
                                 f"_photo_{zone}")
            img = self.view_imgs.get("main")
            if img is not None and self.region is not None:
                s, *_ = self._canvas_fit(self.canvas_main, *self._region_wh())
                self.lbl_zoom.config(text=f"{img.width}×{img.height} · {s * 100:.0f}%")
        except Exception:
            traceback.print_exc()

    def _render_one(self, canvas, img, photo_attr):
        """渲染共享画面区域到画布：等比适配、居中（必要时留黑边）。
        四个画布用同一区域 → 同一画面，只是大小不同。"""
        cw, ch = canvas.winfo_width(), canvas.winfo_height()
        if img is None or cw < 10 or ch < 10 or self.region is None:
            return
        iw, ih = img.size
        rx0, ry0, rx1, ry1 = self.region
        rx0, rx1 = min(max(rx0, 0.0), iw), min(max(rx1, 0.0), iw)
        ry0, ry1 = min(max(ry0, 0.0), ih), min(max(ry1, 0.0), ih)
        rw, rh = rx1 - rx0, ry1 - ry0
        if rw < 0.5 or rh < 0.5:
            return
        s, ox, oy, dw, dh = self._canvas_fit(canvas, rw, rh)
        if s <= 0:
            return
        canvas.delete("all")
        cx0, cy0 = int(math.floor(rx0)), int(math.floor(ry0))
        cx1, cy1 = min(iw, int(math.ceil(rx1))), min(ih, int(math.ceil(ry1)))
        if cx1 <= cx0 or cy1 <= cy0:
            return
        crop = img.crop((cx0, cy0, cx1, cy1))
        dw_i, dh_i = max(1, int(round(dw))), max(1, int(round(dh)))
        resample = Image.NEAREST if s >= 0.999 else Image.BILINEAR
        photo = ImageTk.PhotoImage(crop.resize((dw_i, dh_i), resample))
        setattr(self, photo_attr, photo)
        canvas.create_image(ox + (cx0 - rx0) * s, oy + (cy0 - ry0) * s,
                            anchor="nw", image=photo)

    # ---------------- 后台 ----------------
    def _poll_loop(self):
        """轮询达芬奇：播放头 / 片段 / 画面内容（哈希）任一变化 → 重新分析"""
        _dbg(t('轮询线程启动'))
        while True:
            try:
                if self.poll_enabled.get() and self.bridge:
                    if not self.bridge.refresh():
                        time.sleep(1.0)
                        continue
                    tc = self.bridge.get_playhead_tc()
                    clip_name = self.bridge.get_current_clip_name()
                    _dbg(t('轮询 tc={0!r} clip={1!r} follow_grade={2}', tc, clip_name, self.follow_grade.get()))
                    changed = (tc != self.last_tc) or (clip_name != self._last_clip_name)
                    if clip_name != self._last_clip_name:
                        # 切片段（可能也切了时间线/项目）→ 项目色彩科学待刷新
                        self._cs_dirty = True
                    payload = None
                    new_hash = None
                    if self.follow_grade.get():
                        # 跟随调色：每轮抓渲染图做内容哈希（调色/播放头/切片段都会变化）
                        payload = self.bridge.get_thumbnail_payload()
                        if payload is not None:
                            new_hash = hashlib.md5(payload[0]).hexdigest()
                            if new_hash != self._last_hash:
                                changed = True
                    if changed and not self._analysis_busy:
                        self.last_tc = tc
                        self._last_clip_name = clip_name
                        if new_hash is not None:
                            self._last_hash = new_hash
                        self._spawn_analysis(tc, clip_name, payload)
            except Exception as e:
                _dbg(t('轮询异常: {0}: {1}', type(e).__name__, e))
                pass
            time.sleep(self.POLL_MS / 1000.0)

    def _watchdog_loop(self):
        """系统监控：① 达芬奇退出 → 通知 UI 关闭；② 达芬奇前台 → 窗口浮起"""
        while True:
            # 达芬奇存活检测
            try:
                r = subprocess.run(["pgrep", "-f", RESOLVE_PROC_PATTERN],
                                   capture_output=True, timeout=5)
                if r.returncode != 0 or not r.stdout.strip():
                    self.dv_dead = True
                    return
            except Exception:
                pass
            # 前台应用检测（达芬奇前台 → 请求浮起）
            try:
                bid = get_frontmost_bundle_id()
                self._float_wanted = RESOLVE_BUNDLE_ID in bid
            except Exception:
                pass
            time.sleep(0.4)

    def _spawn_analysis(self, tc, clip_name, payload):
        self._analysis_busy = True
        try:
            threading.Thread(target=self._analyze_worker,
                             args=(tc, clip_name, payload), daemon=True).start()
        except Exception:
            self._analysis_busy = False

    def _content_box(self, props, img):
        """渲染缩略图中的有效画面区（裁掉时间线黑边 letterbox）。
        几何：时间线分辨率 vs 片段分辨率（fit 居中），再用纯黑行列收紧。"""
        W, H = img.size
        box = None
        try:
            res = (props.get("Resolution") or "").replace(" ", "")
            if "x" in res.lower():
                cw, ch = [int(v) for v in res.lower().split("x")]
                try:
                    rot = int(float(props.get("Rotation") or 0))
                except Exception:
                    rot = 0
                tw, th = self.bridge.get_timeline_res()
                box = compute_content_box(tw, th, cw, ch, rot, W, H)
        except Exception:
            box = None
        if box is None:
            box = (0, 0, W, H)
        shrunk = shrink_to_black(img, box)
        return shrunk if shrunk else (int(math.floor(box[0])), int(math.floor(box[1])),
                                      int(math.ceil(box[2])), int(math.ceil(box[3])))

    def _analyze_worker(self, tc, clip_name, payload):
        """后台分析（v4.7 双图架构）：
        画面显示 = 源文件原图（原始分辨率，画质优先）；
        数值分析 = 达芬奇渲染图（含调色，实时跟随；自动裁掉时间线黑边）。
        勾掉"分析跟随调色"则改用源文件原图分析（Log 原始素材 QC）。"""
        try:
            item, props = self.bridge.get_current_clip()
            fpath = props.get("File Path") or ""
            # 摄影机机型识别（按素材文件名；仅提示，不自动切换分析域）
            cam = detect_camera(fpath or props.get("Clip Name") or "")

            # ---- 达芬奇渲染图（含调色）+ 内容区裁剪 ----
            if payload is None:
                payload = self.bridge.get_thumbnail_payload()
            rendered = None
            if payload is not None:
                img = payload_to_image(payload)
                if img is not None:
                    box = self._content_box(props, img)
                    if box != (0, 0, img.size[0], img.size[1]):
                        img = img.crop(box)
                    rendered = img

            # ---- 源文件原图（原始分辨率，可选） ----
            src_img = None
            ext = os.path.splitext(fpath)[1].lower()
            if ext in IMAGE_EXTS and os.path.exists(fpath):
                try:
                    src_img = Image.open(fpath).convert("RGB")
                except Exception:
                    src_img = None

            follow = self.follow_grade.get()
            # 分析用图：跟随调色 → 渲染图；否则源文件（不可读时回退渲染图）
            ana_img = rendered if (follow or src_img is None) else src_img
            # 显示用图：优先源文件原图（画质），不可读 → 渲染图
            disp_img = src_img if src_img is not None else rendered
            if disp_img is None:
                self.result_q.put({"error": t('无法获取画面（播放头可能不在片段上）')})
                return
            if ana_img is None:
                ana_img = disp_img

            if src_img is not None and follow:
                src_note = t('画面：源文件原图 · 分析：达芬奇渲染（跟随调色）')
            elif src_img is not None:
                src_note = t('画面与分析：源文件原图（不跟随调色）')
            elif rendered is not None:
                src_note = t('达芬奇渲染图（源文件不可读）')
            else:
                src_note = t('源文件原图')

            profile = PROFILES[self.domain_var.get()]
            view = build_view_data(disp_img, ana_img, profile)

            meta_row = self.meta_db.lookup(fpath or props.get("Clip Name") or "")
            meta = MetadataDB.summary(meta_row)
            name = props.get("Clip Name") or (item.GetName() if item else "—")
            self.result_q.put({
                "tc": tc, "name": name, "meta": meta, "src_note": src_note,
                "cam": cam, "profile_key": self.domain_var.get(),
                **view,
            })
        except Exception as e:
            self.result_q.put({"error": str(e)})
        finally:
            self._analysis_busy = False

    # ---------------- UI 主循环 ----------------
    def _tick(self):
        try:
            if self.dv_dead:
                self._on_close()
                return
            # 应用相对置顶状态（检测线程决定，UI 线程执行）
            if self._float_wanted != self._float_applied:
                self.root.attributes("-topmost", self._float_wanted)
                self._float_applied = self._float_wanted
            # 项目色彩科学刷新（检测线程置位；UI 线程执行——涉及 Tk 控件）
            if self._cs_dirty:
                self._cs_dirty = False
                try:
                    if self._refresh_display_profile(announce=True) and \
                            self.domain_var.get() == "display":
                        self._on_domain_change()
                except Exception:
                    traceback.print_exc()
            latest = None
            try:
                while True:
                    latest = self.result_q.get_nowait()
            except queue.Empty:
                pass
            if latest is not None:
                if "error" in latest:
                    self.status(t('分析出错: {0}', latest['error']))
                elif "_dseq" in latest and latest["_dseq"] < getattr(self, "_domain_seq", 0):
                    pass   # 陈旧的域切换结果（用户已切到别的域）→ 丢弃；普通帧结果不受影响
                else:
                    self._update_view(latest)
        except Exception:
            traceback.print_exc()
        finally:
            if not self.dv_dead:
                self.root.after(self.UI_TICK_MS, self._tick)

    def _update_view(self, data):
        self._raw_cache = data
        self._apply_view(data)

    def _apply_view(self, data):
        meta = data["meta"]
        cam = data.get("cam")
        profile = PROFILES[data["profile_key"]]
        # 机型提示：识别到的厂商 + 对应 Log 域建议（是否已 bake LUT 由 DIT 判断）
        if cam:
            maker, dom = cam
            dom_name = PROFILES[dom]["name"]
            cur_name = profile["name"]
            if maker == "ARRI":
                suggest = "ALEXA 35 → LogC4 / Classic·Mini·Amira → LogC3"
            else:
                suggest = t('Log 原始素材选 {0}', dom_name)
            if data["profile_key"] == dom:
                cam_txt = t('机型：{0}（{1} ✓）', maker, dom_name)
            else:
                cam_txt = t('机型：{0}（建议：{1}；当前 {2}）', maker, suggest, cur_name)
        else:
            cam_txt = t('机型：未识别（显示域适用于已 bake LUT 的素材）')
        self.lbl_clip.config(
            text=t('当前片段：{0}   |   播放头 {1}   |   {2}   |   图源：{3}', data['name'], data['tc'], cam_txt, data['src_note']))
        if meta:
            parts = [f"{k} {v}" for k, v in meta.items() if v not in ("", None)]
            self.lbl_meta.config(text=t('片场元数据（CSV）：') + "  |  ".join(parts))
        else:
            self.lbl_meta.config(text=t('片场元数据：CSV 中未找到此素材'))

        self.view_imgs = {"main": data["main"], **data["zones"]}
        img = data["main"]
        self.cap_main.config(
            text=t('图源：{0} · {1}×{2} · 域：{3}', data['src_note'], img.width, img.height, profile['name']))

        for zone in ZONE_ORDER:
            r = data["results"].get(zone)
            cap = self.zone_captions[zone]
            zt = ZONE_TARGETS[zone]
            if not r:
                cap.config(text=t('{0}：画面中无此区域', zt['name']), fg=FG_DIM)
                continue
            ire_ok = zt["ire"][0] <= r["ire"] <= zt["ire"][1]
            diff_ok = r["diff"] <= zt["diff_limit"]
            ld_txt, _ld_col = zone_light_dark(r["ire"], *zt["ire"])
            cap.config(text=(t('{0}  IRE {1:.1f}%{2}  偏差 {3:.1f}%{4} {5}  占比 {6:.0f}%  亮暗：{7}', zt['name'], r['ire'], '✓' if ire_ok else '⚠', r['diff'], '✓' if diff_ok else '⚠', r['cast'], r['pct'], ld_txt)),
                       fg=OK_GREEN if (ire_ok and diff_ok) else WARN_RED)

        # 曝光 / 暗部评价面板 + 直方图
        self._update_eval(data)

        if self.auto_fit.get() or self.region is None:
            self._fit_all()
        else:
            self._render_all()

        self.status(t('已分析 {0}（{1}）', data['tc'], profile['name']))

    # ---------------- 曝光 / 暗部评价 ----------------
    def _update_eval(self, data):
        profile = PROFILES[data["profile_key"]]
        m = data["ev"]
        self.eval_frame.config(
            text=t(' 曝光 / 暗部评价 · 域：{0}（参考：{1}） ', profile['name'], profile['src']))

        def fmt_code(v):
            return f"{v:.4f}（{round(v * 1023)}/1023）"

        gray_v, black_v, clip_v, summary = eval_verdicts(m, profile)

        c = self.eval_cells["gray"]
        c[0].config(text=fmt_code(profile["gray"]), fg=FG)
        c[1].config(text=fmt_code(m["p50"]), fg=FG)
        c[2].config(text=format_ev(m["ev_gray"]), fg=FG)
        c[3].config(text=gray_v[0], fg=gray_v[1])

        # 黑位行（实测附"灰下几档"深度信息）
        c = self.eval_cells["black"]
        c[0].config(text=fmt_code(profile["black"]), fg=FG)
        if data["profile_key"] == "display":
            meas = f"{m['p01']:.4f}（{round(m['p01'] * 1023)}/1023 · {m['p01'] * 100:.1f} IRE）"
            dev = f"{m['p01'] * 100:+.1f} IRE"
        else:
            depth = format_ev(m["ev_below_gray_p1"]) if m["ev_below_gray_p1"] is not None else t('贴黑')
            meas = t('{0:.4f}（{1}/1023 · 灰下{2}）', m['p01'], round(m['p01'] * 1023), depth)
            dev = t('{0:+.0f} 步（10bit）', m['black_steps'])
        c[1].config(text=meas, fg=FG)
        c[2].config(text=dev, fg=FG)
        c[3].config(text=black_v[0], fg=black_v[1])

        c = self.eval_cells["clip"]
        c[0].config(text="—", fg=FG_DIM)
        c[1].config(text=t('高 {0:.2f}% · 暗 {1:.2f}%', m['clip_hi'], m['clip_lo']), fg=FG)
        c[2].config(text="—", fg=FG_DIM)
        c[3].config(text=clip_v[0], fg=clip_v[1])

        self.lbl_summary.config(text=t('综合判定：{0}', summary[0]), fg=summary[1])
        note = (t('实测：中灰 = 亮度中位值 P50 · 黑位 = 最暗 1% 基准 P1；EV 按官方曲线精确解码；统计已剔除时间线黑边；阈值为工程惯例'))
        if data["profile_key"] == "display":
            det = profile.get("detected", "")
            if det:
                note += t(' ｜ 显示域随项目输出：{0}', det)
            if profile.get("warning"):
                note += f" ｜ ⚠ {profile['warning']}"
        if self.follow_grade.get():
            note += t(' ｜ 分析图含调色：Log 域仅适用于 Log 直通时间线')
        self.lbl_evalnote.config(text=note)

        self._draw_hist(data["hist"], profile, m)

    def _draw_hist(self, hist, profile, m):
        """亮度直方图 + 参考线（绿=官方参考：中灰/黑位）+ 实测线（橙=P50/P1）"""
        c = self.canvas_hist
        c.delete("all")
        w = max(c.winfo_width(), 100)
        h = max(c.winfo_height(), 80)
        bins = len(hist)
        max_v = max(1, int(hist.max()))
        bw = w / float(bins)
        top_pad, bottom_pad = 16, 3
        for i in range(bins):
            v = math.sqrt(hist[i] / max_v)   # sqrt 缩放，暗部/亮部尖峰更易读
            bh = v * (h - top_pad - bottom_pad)
            if bh > 0.5:
                c.create_rectangle(i * bw + 0.5, h - bottom_pad - bh,
                                   (i + 1) * bw - 0.5, h - bottom_pad,
                                   fill=HIST_BAR, outline="")
        for v in (profile["gray"], profile["black"]):
            x = min(max(v, 0.0), 1.0) * w
            c.create_line(x, top_pad, x, h - bottom_pad, fill=OK_GREEN, dash=(5, 3))
        for v, dash in ((m["p50"], None), (m["p01"], (2, 3))):
            x = min(max(v, 0.0), 1.0) * w
            c.create_line(x, top_pad, x, h - bottom_pad, fill=ACCENT, dash=dash)
        c.create_text(5, 3, text=t('绿▏参考灰·黑   橙▏实测P50·P1'), fill=FG_DIM,
                      anchor="nw", font=("PingFang SC", 9))

    def _on_combo_change(self, _event=None):
        """分析域下拉框切换：显示名 → profile key"""
        sel = self.domain_combo.get()
        for k in DOMAIN_KEYS:
            if PROFILES[k]["name"] == sel:
                self.domain_var.set(k)
                break
        self._on_domain_change()

    def _on_domain_change(self):
        """分析域切换 → 即时反馈 + 后台重算（UI 不冻结，v4.9 提速）。
        域 key 在 UI 线程捕获（Tk 变量禁止跨线程读取）；
        结果经 result_q 由 UI 主循环应用（带序号，陈旧结果丢弃）。"""
        cache = self._raw_cache
        if cache is None or "ana" not in cache:
            self.last_tc = None   # 尚无缓存：下一轮询自然分析
            return
        domain_key = self.domain_var.get()
        profile = PROFILES[domain_key]
        self._domain_seq = getattr(self, "_domain_seq", 0) + 1
        self.status(t('正在重算 {0}…', profile['name']))
        try:
            threading.Thread(target=self._recompute_domain_bg,
                             args=(dict(cache), domain_key, self._domain_seq),
                             daemon=True).start()
        except Exception:
            traceback.print_exc()
            self.last_tc = None

    def _recompute_domain_bg(self, cache, domain_key, seq):
        """后台重算指定域（纯 numpy/PIL，无 Tk 访问，线程安全）"""
        try:
            profile = PROFILES[domain_key]
            view = build_view_data(cache["main"], cache["ana"], profile)
            data = dict(cache)
            data.update(view)
            data["profile_key"] = domain_key
            data["_dseq"] = seq
            self.result_q.put(data)
        except Exception:
            traceback.print_exc()
            self.last_tc = None

    # ---------------- 显示域匹配项目色彩科学 ----------------
    def _refresh_display_profile(self, announce=True):
        """读取项目色彩科学（colorSpaceOutput），更新显示域参考值。
        返回 True 表示参考值有变化（需要重算评价）。必须在 UI 线程调用。"""
        cs = self.bridge.get_color_science() if self.bridge else {}
        dp = detect_display_profile(cs)
        p = PROFILES["display"]
        changed = (p.get("label") != dp["label"]) or (p.get("detected") != dp["detected"])
        p["label"] = dp["label"]
        p["name"] = t('显示域（{0} · 随项目输出）', dp['label'])
        p["gray"] = dp["gray"]
        p["enc"] = dp["enc"]
        p["dec"] = dp["dec"]
        p["src"] = dp["src"]
        p["detected"] = dp["detected"]
        p["warning"] = dp["warning"]
        p["note"] = (t('项目输出：{0}；18% 灰 = {1:.1f} IRE（{2}）', dp['detected'], dp['gray'] * 100, dp['src']))
        # 刷新下拉框条目（显示域名称动态变化）
        try:
            self.domain_combo.config(values=[PROFILES[k]["name"] for k in DOMAIN_KEYS])
            if self.domain_var.get() == "display":
                self.domain_combo.set(PROFILES["display"]["name"])
        except Exception:
            pass
        if changed and announce:
            w = f"（⚠ {dp['warning']}）" if dp["warning"] else ""
            self.status(t('项目输出检测：{0} → 显示域 = {1}，18% 灰 {2:.1f} IRE{3}', dp['detected'], dp['label'], dp['gray'] * 100, w))
        return changed

    def _on_source_mode_change(self):
        """图源模式（跟随调色开/关）切换：清除标记，下一轮询立即按新模式分析"""
        self.last_tc = None
        self._last_hash = None

    def status(self, msg):
        try:
            self.lbl_status.config(text=msg)
        except Exception:
            pass

    def _on_close(self):
        save_window_state(self.root, self.layout_var.get())
        try:
            if os.path.exists(LOCK_PATH):
                os.remove(LOCK_PATH)
        except Exception:
            pass
        self.root.destroy()


# ============================================================
# 入口：单实例 + 守护进程化 + 位置记忆
# ============================================================
def _log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def is_running():
    try:
        with open(LOCK_PATH) as f:
            pid = int(f.read().strip())
        os.kill(pid, 0)
        return True
    except (FileNotFoundError, ValueError, ProcessLookupError, PermissionError):
        return False


def run_gui():
    apply_gui_settings()
    _log(t('J-DIT Analyzer v{0} 子进程启动 (PID {1})', VERSION, os.getpid()))
    with open(LOCK_PATH, "w") as f:
        f.write(str(os.getpid()))
    try:
        root = tk.Tk()
        _log(t('Tk 主窗口创建成功'))
        # 恢复上次窗口位置与尺寸（按屏幕钳制，防越界/污染数据）
        state = load_window_state()
        x, y, w, h = sane_geometry(state, root)
        root.geometry(f"{w}x{h}+{x}+{y}")
        if isinstance(state, dict) and "w" in state:
            _log(t('恢复窗口: {0}x{1}+{2}+{3}（记录 {4}x{5}+{6}+{7}，已按屏幕校验）', w, h, x, y, state.get('w'), state.get('h'), state.get('x'), state.get('y')))
        app = DITApp(root)
        _log(t('界面构建完成，进入主循环'))
        root.mainloop()
        _log(t('窗口已关闭'))
    except Exception:
        traceback.print_exc()
    finally:
        try:
            if os.path.exists(LOCK_PATH):
                os.remove(LOCK_PATH)
        except Exception:
            pass


def main():
    if os.environ.get("DIT_ANALYZER_CHILD") != "1":
        if is_running():
            _log(t('[提示] J-DIT Analyzer v{0} 已在运行。', VERSION))
            return
        env = dict(os.environ)
        env["DIT_ANALYZER_CHILD"] = "1"
        with open(LOG_PATH, "w") as logf:
            subprocess.Popen(
                [sys.executable, os.path.abspath(__file__)],
                env=env, start_new_session=True,
                stdout=logf, stderr=subprocess.STDOUT,
                cwd=GUI_DIR,
            )
        _log(t('[启动] J-DIT Analyzer v{0} 窗口已拉起', VERSION))
        return
    run_gui()


if __name__ == "__main__":
    main()
