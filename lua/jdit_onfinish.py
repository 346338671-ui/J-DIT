#!/usr/bin/env python3
"""Silverstack Lab onFinish 助手：任务完成后自动归档 CSV、合并、更新素材检索表。

由 lua/silverstack_jdit_onfinish.lua 在 Silverstack post-step 里调用，也可手动跑：
  python3 lua/jdit_onfinish.py --working-path <Silverstack 导出的 CSV 所在目录> \
      --project <J-DIT 项目目录> [--date YYYY-MM-DD] [--success true]

红线：拷卡与校验仍由人工在 Silverstack 里做；本脚本只在任务成功后做归档与
数据处理，绝不删除/移动/改写原始素材与源 CSV（只复制），不碰擦卡决定。
异常一律写进报告并以非零退出码报错，不静默。
Silverstack Lab onFinish helper: after a job, auto-archive CSVs, merge, update the material
index. Called by lua/silverstack_jdit_onfinish.lua in a Silverstack post-step, or manually:
python3 lua/jdit_onfinish.py --working-path <Silverstack CSV export dir> --project <J-DIT
project dir> [--date YYYY-MM-DD] [--success true]. Red lines: copying and verification stay
manual in Silverstack; this script only archives/processes after success, never
deletes/moves/rewrites original media or source CSVs (copy only), never touches card formatting.
Every anomaly lands in the report with a non-zero exit, never silent.
"""
import argparse
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime

EXIT_OK = 0
EXIT_ATTENTION = 1   # 已处理但有未匹配/冲突，需人工确认 / Processed but with unmatched/conflicts; needs human confirmation
EXIT_ERROR = 3       # 没处理成（无 CSV、项目不存在、CLI 硬错误等） / Not processed (no CSV, missing project, hard CLI error, etc.)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_header_and_dates(path):
    """返回 (表头集合, Shooting Date 列里的日期集合)。读不了返回 (None, set())。
    Return (header set, set of dates in the Shooting Date column). Unreadable -> (None, set()).
    """
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames:
                return None, set()
            header = {h.strip() for h in reader.fieldnames if h}
            dates = set()
            for row in reader:
                for key in ("Shooting Date", "ShootingDate", "Date"):
                    val = (row.get(key) or "").strip()
                    if val:
                        try:
                            dates.add(datetime.strptime(val[:10], "%Y-%m-%d").strftime("%Y-%m-%d"))
                        except ValueError:
                            pass
                        break
            return header, dates
    except (OSError, UnicodeDecodeError, csv.Error):
        return None, set()


def is_silverstack_csv(header):
    if not header:
        return False
    markers = {"Reel/Tape", "Shooting Day", "Shooting Date", "File Type", "Bin Name"}
    return "Name" in header and len(header & markers) >= 2


def find_silverstack_csvs(working_path, project_dir):
    found = []
    project_real = os.path.realpath(project_dir) if project_dir else None
    for dirpath, dirnames, filenames in os.walk(working_path):
        # 不把项目目录自己扫进来（归档副本会重复触发）
        # Do not scan the project directory itself (archive copies would retrigger).
        if project_real and os.path.realpath(dirpath).startswith(project_real):
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in sorted(filenames):
            if not name.lower().endswith(".csv"):
                continue
            path = os.path.join(dirpath, name)
            header, dates = read_header_and_dates(path)
            if is_silverstack_csv(header):
                found.append({"path": path, "dates": sorted(dates)})
    return found


def run_cli(jdit_home, argv):
    cmd = [sys.executable, os.path.join(jdit_home, "cli", "jdit.py")] + argv + ["--json"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    payload = None
    try:
        payload = json.loads(proc.stdout.strip().splitlines()[-1]) if proc.stdout.strip() else None
    except (ValueError, IndexError):
        payload = None
    return proc.returncode, payload, (proc.stderr or "").strip()


def archive_csv(src, material_dir, stamp):
    """复制 CSV 进日期包 material/。同名同内容跳过；同名不同内容加时间戳，绝不覆盖。
    Copy CSV into day-package material/. Same name + same content: skip; same name, different
    content: timestamp suffix, never overwrite.
    """
    os.makedirs(material_dir, exist_ok=True)
    dest = os.path.join(material_dir, os.path.basename(src))
    if os.path.exists(dest):
        if sha256(dest) == sha256(src):
            return dest, "duplicate-skip"
        base, ext = os.path.splitext(os.path.basename(src))
        dest = os.path.join(material_dir, "%s-%s%s" % (base, stamp, ext))
        n = 2
        while os.path.exists(dest):
            dest = os.path.join(material_dir, "%s-%s-%d%s" % (base, stamp, n, ext))
            n += 1
    shutil.copy2(src, dest)
    return dest, "copied"


def find_sheets(sheets_dir, script_sheet, camera_sheet):
    """场记/摄影单：配置优先，否则在日期包 sheets/ 里按文件名认。认不出返回 None。
    Script/camera sheets: config wins, else recognized by filename in day-package sheets/.
    Unrecognized -> None.
    """
    if script_sheet and camera_sheet:
        return script_sheet, camera_sheet
    script_found, camera_found = script_sheet, camera_sheet
    if os.path.isdir(sheets_dir):
        for name in sorted(os.listdir(sheets_dir)):
            if not name.lower().endswith((".csv", ".xlsx")):
                continue
            path = os.path.join(sheets_dir, name)
            if "摄影" in name and not camera_found:
                camera_found = path
            elif "场记" in name and "摄影" not in name and not script_found:
                script_found = path
    return script_found, camera_found


def main(argv=None):
    ap = argparse.ArgumentParser(description="Silverstack onFinish：归档 CSV + 合并 + 更新素材检索表 / archive CSVs + merge + update material index")
    ap.add_argument("--working-path", required=True, help="Silverstack post-step 的 Working Path（CSV 导出目录）/ Working Path (CSV export folder)")
    ap.add_argument("--project", required=True, help="J-DIT 项目目录（jdit project init 建的）/ J-DIT project directory (from jdit project init)")
    ap.add_argument("--jdit-home", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    help="J-DIT 根目录，缺省为本脚本上一级 / J-DIT root, default: parent of this script")
    ap.add_argument("--date", default="", help="拍摄日 YYYY-MM-DD，缺省从 CSV 的 Shooting Date 读 / shooting day, default from CSV Shooting Date")
    ap.add_argument("--success", default="true", help="Silverstack 任务是否成功（true/false）/ whether the Silverstack job succeeded")
    ap.add_argument("--assets", type=int, default=-1, help="onFinish 传入的素材数（仅记录）/ asset count from onFinish (record only)")
    ap.add_argument("--resources", type=int, default=-1, help="onFinish 传入的文件资源数（仅记录）/ resource count from onFinish (record only)")
    ap.add_argument("--script-sheet", default="", help="场记单路径，缺省在日期包 sheets/ 里按文件名找 / script sheet path, default: find in day-package sheets/")
    ap.add_argument("--camera-sheet", default="", help="摄影场记单路径，缺省同上 / camera sheet path, default as above")
    args = ap.parse_args(argv)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report = {
        "kind": "jdit-silverstack-onfinish",
        "at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "working_path": args.working_path,
        "project": args.project,
        "assets": args.assets,
        "resources": args.resources,
        "success": str(args.success).lower() not in ("false", "0", "no"),
        "days": [],
        "warnings": [],
        "errors": [],
    }

    def finish(code):
        # 报告落项目 exports/（项目不存在时落 working-path），并打一行摘要给 Lua
        # Report goes to project exports/ (working-path if project missing); print a one-line
        # summary for Lua.
        report["exit_code"] = code
        report_dir = os.path.join(args.project, "exports")
        if not os.path.isdir(args.project):
            report_dir = args.working_path
        report_path = None
        try:
            os.makedirs(report_dir, exist_ok=True)
            report_path = os.path.join(report_dir, "J-DIT-onFinish-%s.json" % stamp)
            with open(report_path, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=2)
        except OSError as e:
            print("J-DIT onFinish: 报告写入失败 / report write failed: %s" % e, file=sys.stderr)
        summary = "J-DIT onFinish %s：%s" % (
            "完成 done" if code == EXIT_OK else ("需人工确认 needs human confirmation" if code == EXIT_ATTENTION else "失败 failed"),
            "；".join(report["errors"] + report["warnings"]) or
            "，".join("%s 归档 %d 份 CSV / %s archived %d CSV(s)" % (d["date"], len(d["archived"]), d["date"], len(d["archived"])) for d in report["days"]))
        if report_path:
            summary += "（报告 / report %s）" % report_path
        print(summary)
        return code

    if not report["success"]:
        report["errors"].append("Silverstack 任务未成功，跳过归档/合并/检索表，未动任何文件 / Silverstack job did not succeed; archive/merge/index skipped, no files touched")
        return finish(EXIT_ATTENTION)
    if not os.path.isdir(args.working_path):
        report["errors"].append("Working Path 不存在 / Working Path does not exist: %s" % args.working_path)
        return finish(EXIT_ERROR)
    if not os.path.isfile(os.path.join(args.project, "jdit-project.json")):
        report["errors"].append("不是 J-DIT 项目目录（缺 jdit-project.json，先 jdit project init）/ Not a J-DIT project directory (missing jdit-project.json; run jdit project init first): %s" % args.project)
        return finish(EXIT_ERROR)
    if args.date:
        try:
            datetime.strptime(args.date, "%Y-%m-%d")
        except ValueError:
            report["errors"].append("--date 格式应为 YYYY-MM-DD / --date must be YYYY-MM-DD: %s" % args.date)
            return finish(EXIT_ERROR)

    csvs = find_silverstack_csvs(args.working_path, args.project)
    if not csvs:
        report["errors"].append(
            "Working Path 里没找到 Silverstack 导出的 CSV（表头需含 Name 与 Reel/Tape、Shooting Date 等列）：%s。"
            "确认 workflow 里有 CSV 导出步且导出目录就是 Working Path / No Silverstack-exported CSV found in "
            "Working Path (header needs Name plus Reel/Tape, Shooting Date, etc.): %s. Check the workflow has a "
            "CSV export step and its export folder is the Working Path" % (args.working_path, args.working_path))
        return finish(EXIT_ERROR)

    # 按拍摄日分组：一份 CSV 多个日期或读不出日期时明确报错，不猜
    # Group by shooting day: one CSV with several dates, or no readable date, errors explicitly;
    # never guess.
    by_day = {}
    for item in csvs:
        if args.date:
            day = args.date
        elif len(item["dates"]) == 1:
            day = item["dates"][0]
        elif not item["dates"]:
            report["errors"].append("CSV 读不出 Shooting Date 且未配 --date，不猜日期 / No Shooting Date readable and no --date given; not guessing: %s" % item["path"])
            continue
        else:
            report["errors"].append("CSV 含多个 Shooting Date %s，不猜归哪天 / CSV has multiple Shooting Dates %s; not guessing the day: %s" % (item["dates"], item["path"], item["dates"], item["path"]))
            continue
        by_day.setdefault(day, []).append(item["path"])
    if not by_day:
        return finish(EXIT_ERROR)

    attention = bool(report["errors"])
    for day in sorted(by_day):
        day_report = {"date": day, "archived": [], "material": None, "merge": None}
        report["days"].append(day_report)
        code, payload, err = run_cli(args.jdit_home, ["day", "create", "--date", day, "--project", args.project])
        if code != 0:
            report["errors"].append("建日期包失败 / day package creation failed %s：%s" % (day, (payload or {}).get("error") or err or code))
            attention = True
            continue
        day_dir = os.path.join(args.project, "days", day)
        archived_paths = []
        for src in by_day[day]:
            dest, how = archive_csv(src, os.path.join(day_dir, "material"), stamp)
            day_report["archived"].append({"source": src, "archived": dest, "how": how})
            archived_paths.append(dest)

        # 素材检索表：累积进状态库并导出累积表到日期包 exports/
        # Material index: accumulate into the state store and export the accumulated sheet to
        # day-package exports/.
        material_out = os.path.join(day_dir, "exports", "素材检索表-累积.xlsx")
        os.makedirs(os.path.dirname(material_out), exist_ok=True)
        argv_cli = ["material", "append", "--day", day, "--csv"] + archived_paths + \
                   ["--out", material_out, "--force"]
        code, payload, err = run_cli(args.jdit_home, argv_cli)
        day_report["material"] = {"exit_code": code, "result": (payload or {}).get("result"),
                                  "error": (payload or {}).get("error") or err or None,
                                  "out": material_out}
        if code == 1:
            report["warnings"].append("%s 素材累积有 ID 冲突，需人工确认（见报告）/ %s material accumulation has ID conflicts; human confirmation needed (see report)" % (day, day))
            attention = True
        elif code != 0:
            report["errors"].append("%s 素材检索表更新失败 / material index update failed: %s" % (day, day_report["material"]["error"]))
            attention = True

        # 自动合并：日期包 sheets/ 里有场记+摄影单才跑；缺单明确记警告，不静默
        # Auto-merge: only when day-package sheets/ holds script + camera sheets; a missing sheet
        # logs an explicit warning, never silent.
        script_sheet, camera_sheet = find_sheets(
            os.path.join(day_dir, "sheets"), args.script_sheet or None, args.camera_sheet or None)
        if script_sheet and camera_sheet:
            merge_out = os.path.join(day_dir, "exports", "合并结果.csv")
            code, payload, err = run_cli(args.jdit_home, [
                "sheets", "merge", "--script", script_sheet, "--camera", camera_sheet,
                "--out", merge_out, "--date", day, "--force"])
            day_report["merge"] = {"exit_code": code, "script": script_sheet, "camera": camera_sheet,
                                   "result": (payload or {}).get("result"),
                                   "error": (payload or {}).get("error") or err or None,
                                   "out": merge_out}
            if code == 1:
                report["warnings"].append("%s 合并有未匹配/ID 冲突，需人工确认（见报告）/ %s merge has unmatched/ID conflicts; human confirmation needed (see report)" % (day, day))
                attention = True
            elif code != 0:
                report["errors"].append("%s 自动合并失败 / auto-merge failed: %s" % (day, day_report["merge"]["error"]))
                attention = True
        else:
            missing = []
            if not script_sheet:
                missing.append("场记单 script sheet")
            if not camera_sheet:
                missing.append("摄影场记单 camera sheet")
            day_report["merge"] = {"skipped": "缺%s / missing %s" % ("、".join(missing), ", ".join(missing))}
            report["warnings"].append(
                "%s 未自动合并：日期包 sheets/ 里缺%s（放进去后下次 onFinish 或手动 jdit sheets merge）"
                "/ %s not auto-merged: day-package sheets/ is missing %s (add it, then next onFinish or manual jdit sheets merge)"
                % (day, "、".join(missing), day, ", ".join(missing)))

    if report["errors"] and not any(d["archived"] for d in report["days"]):
        return finish(EXIT_ERROR)
    return finish(EXIT_ATTENTION if attention else EXIT_OK)


if __name__ == "__main__":
    sys.exit(main())
