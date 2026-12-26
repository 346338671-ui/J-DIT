# Silverstack Lab × J-DIT onFinish — Install Guide

When a copy/backup job finishes successfully in Silverstack, this hook automatically archives the exported CSV into the J-DIT day package, updates the cumulative material index, and (when both the script report and the camera report are present) merges them automatically.
**Copying and verification stay manual**: the script only does post-job archiving and data processing. It never deletes, moves or modifies original material or the source CSV, and never touches the card-formatting decision. A failed job or a missing CSV is reported explicitly.

Requirements: Silverstack XT or Lab **9.2+** (Lua scripting arrived in 9.2); J-DIT on the Mac (desktop `~/Desktop/J-DIT`) and a J-DIT project already created (`./jdit project init <project-dir> --name <title>`).

## 1. Edit the script config (three lines only)

Open `lua/silverstack_jdit_onfinish.lua`, the `CONFIG` block at the top:

| Setting | What to put |
|---|---|
| `jdit_home` | J-DIT root directory, default `~/Desktop/J-DIT`; change it if J-DIT lives elsewhere |
| `project_dir` | **Required.** Absolute path of the J-DIT project directory, e.g. `/path/to/MyFilm-JDIT-project` |
| `shooting_date` | Usually leave empty (read from the CSV's Shooting Date); fill in `YYYY-MM-DD` if the CSV has no date column |

Leave `script_sheet` / `camera_sheet` empty in general: the helper looks in the day package's `sheets/` folder for CSV/XLSX files whose names contain 「场记」(script report, excluding camera) and 「摄影」(camera report). If the script report has not been transcribed and dropped in yet, the merge is skipped and the report states exactly which sheet is missing; archiving and the material index still run.

## 2. Put the script into Silverstack

1. In Silverstack, open the Script Editor and create a new script, location **Shared** (usable across projects) or **Project** (tied to the current Silverstack project only).
2. Paste the full text of `silverstack_jdit_onfinish.lua` and save. The first line, `-- sst: post-step`, is a context marker — do not delete it, or the script will not be selectable in a workflow.
3. If the editor reports a syntax error, do not enable it yet; send a screenshot of the error back.

## 3. Attach it to a workflow

1. Edit the copy/backup workflow and add a **post-step (script)** step, selecting the script you just saved.
2. Point the post-step's **Working Path** at the directory Silverstack exports CSVs to: the workflow needs a CSV export step (a metadata CSV with Name, Reel/Tape, Shooting Date and similar columns), and Working Path is that export directory. The helper only recognizes CSVs with that header shape; script-report CSVs and the like are never mistaken for it.
3. For Input Files, select the destination; the script only records the clip count and does not read media files.
4. Save the workflow. From then on it runs automatically after every successful job; if a job fails, the script reports the failure explicitly and archives nothing.

## 4. Where to look afterwards

- Day package `days/<shooting-day>/material/`: archived CSV copies (same name and same content is not copied again; same name with different content gets a timestamp; never overwritten).
- `days/<shooting-day>/exports/素材检索表-累积.xlsx`: the updated cumulative material index.
- `days/<shooting-day>/exports/合并结果.csv`: the auto-merge result (when both sheets are present).
- Project `exports/J-DIT-onFinish-<time>.json`: the full report of every run.
- The post-step status in the right sidebar of Silverstack's jobs view: unmatched rows, ID conflicts or a missing sheet are flagged red or spelled out in the report for a human to confirm; the script never handles them on its own.

## 5. Verify it manually first (works without Silverstack)

```bash
cd ~/Desktop/J-DIT
python3 lua/jdit_onfinish.py --working-path <dir-with-silverstack-csv-export> \
    --project <jdit-project-dir>
```

Exit codes: 0 all good; 1 processed but unmatched rows / conflicts / a failed job need a human look; 3 nothing processed (no CSV, wrong project, etc.), with the reason in the output and the report.
