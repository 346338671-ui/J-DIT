# J-DIT重命名 — macOS 构建说明

本目录是打包工具链：`build.sh`（构建 + 自检）+ `scratch_v0/`（v0 回归验证用的独立构建区）。
源码、`.icns`、`.spec` 都在项目根目录，最终产物输出到根目录 `dist/J-DIT重命名.app`。

## 1. 环境要求

| 项 | 值 |
|---|---|
| 解释器 | `/Library/Frameworks/Python.framework/Versions/3.10/bin/python3`（**必须用绝对路径**，系统 `python3` 没有 PyInstaller/tkinter） |
| PyInstaller | 6.22.3（已装在该解释器） |
| 其他依赖 | tkinter（Tk 8.6）、pyobjc（AppKit/Foundation，用于原生打开对话框） |
| 机器 | macOS arm64（Apple Silicon），目标产物 `arm64` 原生 |
| UPX | **不要安装**：spec 中 `upx=False`，UPX 压缩会破坏 arm64 Mach-O 的签名/加载 |

## 2. 快速开始

```bash
cd J-DIT重命名

# 默认：版本 1.1.0，产出 dist/J-DIT重命名.app
./scripts/build.sh

# 指定版本号（写入 Info.plist CFBundleShortVersionString）
./scripts/build.sh --version 1.2.0

# 额外产出 dist/J-DIT重命名.zip（ditto，保留签名与资源分叉）
./scripts/build.sh --zip
```

脚本内部的实际打包命令（等价于直接用 pyinstaller，可手工复现）：

```bash
cd J-DIT重命名
BR_APP_VERSION=1.1.0 PYINSTALLER_CONFIG_DIR="$PWD/build/pyinstaller-cache" \
  /Library/Frameworks/Python.framework/Versions/3.10/bin/python3 -m PyInstaller \
  --noconfirm --clean \
  --distpath "$PWD/dist" --workpath "$PWD/build" \
  J-DIT重命名.spec
```

> `PYINSTALLER_CONFIG_DIR` 必须指向可写目录：PyInstaller 默认把缓存放在
> `~/Library/Application Support/pyinstaller`，在沙箱/CI 下不可写时 `--clean` 会报
> `PermissionError: 'index.dat'`。脚本已将其重定向到 `build/pyinstaller-cache`。

spec 参数说明（全部在 `J-DIT重命名.spec` 顶部常量区）：

| 常量 | 值 | 说明 |
|---|---|---|
| `APP_NAME` | `J-DIT重命名` | 产物名 `J-DIT重命名.app` |
| `BUNDLE_ID` | `com.jamie.jditrenamer` | 合法反 DNS 标识符（旧包是中文，非法） |
| `APP_VERSION` | 环境变量 `BR_APP_VERSION`，默认 `1.1.0` | 写入 `CFBundleShortVersionString` |
| `INFO_PLIST` | 见 spec | `CFBundleVersion=1`、`NSHighResolutionCapable=True`、`LSMinimumSystemVersion=11.0`、`NSHumanReadableCopyright=''` |
| `upx` | `False`（EXE/COLLECT） | arm64 上必须关闭 |
| `strip` | `False` | 保持 |
| `target_arch` | `'arm64'` | 只打 arm64 原生包 |
| `console` | `False` | GUI 应用 |

## 3. build.sh 做了什么（7 步，任一步失败非 0 退出并打印失败命令）

1. **清理** 旧 `dist/`、`build/`（带安全校验：拒绝删除 `/`、`$HOME`、项目根之外路径）
2. **PyInstaller 构建**（`--noconfirm --clean --distpath --workpath`），校验 `.app`/`Info.plist`/主二进制存在且为 arm64
3. **ad-hoc 临时签名**：`codesign --force --deep -s - dist/J-DIT重命名.app`，随后 `codesign -v` 必须通过
4. **`xattr -cr`** 清除扩展属性，并**复验签名仍有效**
5. **plutil 校验** Info.plist 五项：`CFBundleIdentifier`、`CFBundleShortVersionString`、`CFBundleVersion`、`NSHighResolutionCapable`、`LSMinimumSystemVersion`
6. **启动冒烟**：直接后台运行 `dist/J-DIT重命名.app/Contents/MacOS/J-DIT重命名` 8 秒（`--smoke-seconds` 可调），
   要求「进程存活」且「stderr 无 `Traceback (most recent call last)`」；随后 SIGTERM 结束进程并打印 stderr
7. **汇总**：打印产物路径、`du -sh` 体积、主二进制 sha256；`--zip` 时额外 `ditto -c -k --sequesterRsrc --keepParent`

> 本机 `screencapture` / System Events 无权限，冒烟验证**不使用**截图或 AppleScript。
> 需要额外确认 GUI 已注册时可用 `lsappinfo list | grep -A5 'bundleID="com.jamie.jditrenamer"'`，
> 应看到 `type="Foreground"`、`fileType="APPL"`、`Arch=ARM64`。

## 4. 用 v0 做链路回归（不污染最终产物）

`scratch_v0/` 是独立构建区：`J-DIT重命名.py` 是 `original/批量重命名.v0.py` 的副本，
`.icns`/`.spec` 也是副本；构建输出全部落在 `scratch_v0/dist|build`，绝不覆盖根目录 `dist/`。

> 注：v1 最终构建完成后，已按 lead 要求删除 `scripts/scratch_v0/`、`scripts/scratch_v1/`
> （共约 193MB，均为可重建的临时产物）。需要再做 v0 回归时，按本节命令从
> `original/批量重命名.v0.py` + 根目录 `.spec`/`.icns` 重建 scratch 目录即可。

```bash
cd J-DIT重命名
mkdir -p scripts/scratch_v0
cp original/批量重命名.v0.py scripts/scratch_v0/J-DIT重命名.py
cp J-DIT重命名.icns J-DIT重命名.spec scripts/scratch_v0/
./scripts/build.sh --project scripts/scratch_v0 \
  --version 0.0.0-scratch --distpath dist --workpath build --smoke-seconds 8
```

实测（2026-10-25，arm64 / Python 3.10.10 / PyInstaller 6.22.3）：

- PyInstaller 打包约 6.5s，全流程（含 8s 冒烟）约 20s
- 产物 `scripts/scratch_v0/dist/J-DIT重命名.app`，`du -sh` = 25M，379 个文件
- `codesign -v` 通过，`Identifier=com.jamie.jditrenamer`，`Signature=adhoc`
- `plutil -p` 五项校验全绿（scratch 版本号 = `0.0.0-scratch`）
- 主二进制启动后存活 8s、stderr 为空、LaunchServices 注册为 Foreground APPL

## 5. 常见问题

| 现象 | 原因 / 处理 |
|---|---|
| `PermissionError: ... 'index.dat'` | PyInstaller 缓存目录不可写；确认 `PYINSTALLER_CONFIG_DIR` 指向工作区内（build.sh 已处理） |
| `codesign -v` 失败 | 检查是否在签名后又修改了 `.app` 内容（改 `Info.plist`/换图标后必须重新签名） |
| 双击提示「无法验证开发者」 | 本脚本只做本机 ad-hoc 临时签名，分发给他人需 Developer ID 签名 + `notarytool` 公证；本机自用可直接右键打开或 `xattr -cr` |
| 进程起来但秒退 | 看 `build/smoke.log` 与 `plutil -p Contents/Info.plist`；多为 Tk/Display 问题或缺少 `-` 签名 |
| 想确认没有 UPX | spec 已 `upx=False`；主二进制中不应出现 `UPX!` 标记 |

## 6. 最终产物记录（v1，2026-10-25）

构建命令：`./scripts/build.sh --version 1.1.0 --zip`（源码 `J-DIT重命名.py`，
1068 行，sha256 = `6bd0a920106b8feecdaa5a12f1c01fe0ca5cb6e72a34af785648611fab236d13`）。

| 产物 | 路径 | 体积 | sha256 |
|---|---|---|---|
| app | `dist/J-DIT重命名.app` | 25M（du -sk 25748 KB，380 文件） | 主二进制 `5ec59737158e307ae2f3a84cde0de596423bfa9300c3315ac47c8a13ffe056d3` |
| zip | `dist/J-DIT重命名.zip` | 10,786,044 B（10M，432 条目，唯一顶层 `J-DIT重命名.app/`） | `35ed3fe29620fe0c85e5905b95c5dd9d8e1e73bf700db8a954dd6083525f35ac` |

验证结论（全部通过）：

- 启动冒烟：直接运行 `Contents/MacOS/J-DIT重命名` 后台 8s 进程存活、stderr 0 字节；`open dist/J-DIT重命名.app`（双击等价）同样启动成功
- LaunchServices：`lsappinfo` 中 `bundleID="com.jamie.jditrenamer"`、`type="Foreground"`、`fileType="APPL"`、`Arch=ARM64`
- Info.plist：`CFBundleIdentifier=com.jamie.jditrenamer`、`CFBundleShortVersionString=1.1.0`、`CFBundleVersion=1`、`NSHighResolutionCapable=true`、`LSMinimumSystemVersion=11.0`（共 12 项）
- 签名：`codesign --force --deep -s -` 后 `codesign -v` 通过（`Identifier=com.jamie.jditrenamer`，adhoc，Sealed Resources files=392）；`xattr -cr` 后复验仍通过；`xattr` 列表为空
- 源码一致性：从 app 内嵌 PyInstaller 归档提取主脚本字节码，与 v1 源码编译结果逐项一致（仅 `co_filename` 为 `J-DIT重命名.py`），docstring 为 v1 开头
- zip：`unzip -t` 无错误；ditto 解压出的 `.app` `codesign -v` 通过且主二进制 sha256 与 dist 内一致

> `dist/J-DIT重命名/`（COLLECT 中间目录，23M）是 PyInstaller BUNDLE 的副产物，与旧 dist 布局一致，可安全删除；`dist/J-DIT重命名.zip` 内只含 `.app`。
> 本机 ad-hoc 签名仅在本机有效；对外分发需 Developer ID + 公证。
