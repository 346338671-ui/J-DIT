-- sst: post-step
--[[
J-DIT × Silverstack Lab/XT：任务完成后自动归档 + 合并 + 更新素材检索表
Silverstack 9.2+ Lua post-step 脚本（onFinish）。

做什么：拷卡/备份任务成功结束后，调用 J-DIT 的 lua/jdit_onfinish.py——
  1. 把 Working Path 里的 Silverstack 导出 CSV 复制归档进 J-DIT 项目日期包 material/
  2. material append 更新累积素材检索表（exports/素材检索表-累积.xlsx）
  3. 日期包 sheets/ 里有场记单+摄影单时自动 sheets merge（exports/合并结果.csv）
红线：拷卡与校验仍人工；本脚本只做完成后的归档与数据处理，绝不删除/移动/
改写原始素材与源 CSV，不碰擦卡决定。任务失败、找不到 CSV、配置没填都会
明确报错（Silverstack jobs 视图可见），不静默。

安装见同目录《Silverstack安装说明.md》。先改下面 CONFIG 三行再启用。
J-DIT x Silverstack Lab/XT: auto-archive + merge + update material index after a job.
Silverstack 9.2+ Lua post-step (onFinish). What it does: after a successful copy/backup job,
calls lua/jdit_onfinish.py to (1) copy Silverstack export CSVs from the Working Path into the
J-DIT project day package material/, (2) material append to update the accumulated index
(exports/素材检索表-累积.xlsx, accumulated material index), (3) auto sheets merge when the day package
sheets/ holds script + camera sheets (exports/合并结果.csv, merged result). Red lines: copying and
verification stay manual; this script only archives and processes data afterwards, never
deletes/moves/rewrites original media or source CSVs, never touches card formatting. Failed
jobs, missing CSVs and unfilled config error explicitly (visible in Silverstack jobs view),
never silently. Install: see Silverstack-Install.en.md in this folder. Edit the CONFIG lines
below before enabling.
--]]

local CONFIG = {
    -- J-DIT 根目录（Mac 桌面版默认位置；不在桌面就改成实际路径）
    -- J-DIT root (Mac desktop default; change if it lives elsewhere)
    jdit_home = (os.getenv("HOME") or "") .. "/Desktop/J-DIT",
    -- J-DIT 项目目录（jdit project init 建的那个）——必填，留空会明确报错
    -- J-DIT project directory (created by jdit project init) - required; empty errors explicitly
    project_dir = "",
    -- 拍摄日 YYYY-MM-DD；留空 = 从 CSV 的 Shooting Date 自动读
    -- Shooting day YYYY-MM-DD; empty = read Shooting Date from the CSV
    shooting_date = "",
    -- 场记单/摄影单固定路径（可选）；留空 = 在日期包 sheets/ 里按文件名找
    -- Fixed script/camera sheet paths (optional); empty = find by filename in day-package sheets/
    script_sheet = "",
    camera_sheet = "",
    python = "/usr/bin/python3",
}

local function shell_quote(s)
    return "'" .. tostring(s):gsub("'", "'\\''") .. "'"
end

local function count_of(t)
    local ok, n = pcall(function() return #t end)
    if ok and type(n) == "number" then return n end
    return -1
end

function onFinish(assets, resources, workingPath, success)
    if CONFIG.project_dir == "" then
        error("J-DIT onFinish: CONFIG.project_dir 没填，先在脚本顶部填 J-DIT 项目目录再启用 / CONFIG.project_dir is empty; fill in the J-DIT project directory at the top of the script before enabling")
    end
    if not workingPath or workingPath == "" then
        error("J-DIT onFinish: post-step 没配 Working Path（应指向 Silverstack CSV 导出目录）/ post-step has no Working Path (should point at the Silverstack CSV export folder)")
    end

    local helper = CONFIG.jdit_home .. "/lua/jdit_onfinish.py"
    local cmd = table.concat({
        shell_quote(CONFIG.python),
        shell_quote(helper),
        "--working-path", shell_quote(workingPath),
        "--project", shell_quote(CONFIG.project_dir),
        "--jdit-home", shell_quote(CONFIG.jdit_home),
        "--success", success and "true" or "false",
        "--assets", tostring(count_of(assets)),
        "--resources", tostring(count_of(resources)),
        CONFIG.shooting_date ~= "" and ("--date " .. shell_quote(CONFIG.shooting_date)) or "",
        CONFIG.script_sheet ~= "" and ("--script-sheet " .. shell_quote(CONFIG.script_sheet)) or "",
        CONFIG.camera_sheet ~= "" and ("--camera-sheet " .. shell_quote(CONFIG.camera_sheet)) or "",
    }, " ")

    -- 助手把一行摘要打到 stdout、报告 JSON 落项目 exports/；
    -- 退出码非 0（失败或需人工确认）时 error() 让 jobs 视图标红，不静默。
    -- Helper prints a one-line summary to stdout and drops a report JSON in project exports/;
    -- non-zero exit (failure or needs human confirmation) error()s so the jobs view flags red,
    -- never silent.
    local ok, _, code = os.execute(cmd)
    if not ok then
        error(string.format(
            "J-DIT onFinish 需处理（助手退出码 %s）：看项目 exports/ 下最新 J-DIT-onFinish-*.json 报告；"
            .. "原始素材与源 CSV 未被改动 / J-DIT onFinish needs attention (helper exit code %s): see the latest "
            .. "J-DIT-onFinish-*.json report in project exports/; original media and source CSVs untouched", tostring(code), tostring(code)))
    end
    return "J-DIT onFinish 完成：CSV 已归档、检索表已更新（报告在项目 exports/）/ J-DIT onFinish done: CSVs archived, material index updated (report in project exports/)"
end
