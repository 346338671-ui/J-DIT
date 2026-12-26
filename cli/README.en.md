# J-DIT CLI (P2)

One entry point; GUI / MCP / CLI share the same engine. Design doc: `docs/J-DIT-CLI命令清单设计.md`; instructions for agents: `cli/SKILL.md`.

## How to invoke

```bash
cd J-DIT            # project root
./jdit --version
./jdit doctor
./jdit capabilities --json
# Equivalent:
python3 cli/jdit.py doctor
```

Dependencies: **python3** (3.9+; `analyze` additionally needs numpy + Pillow) and **node** (needed by engine commands and `mcp serve`; `rename` and the rename part of `doctor` use python3 only). macOS ships python3; node must be installed separately (official site or Homebrew `brew install node`). After installing, run `./jdit doctor` to confirm item by item.

Every command supports `--json` (after the subcommand or in global position): stdout carries exactly one JSON object `{ok, command, result|error}`, paths are always absolute; without `--json`, concise Chinese output is printed.

## Command list (P0 + P1 + P2)

| Command | What it does | Risk |
|---|---|---|
| `jdit --version` | Version number | Read-only |
| `jdit doctor` | Environment self-check: python/node, engine, Workbench HTML, xlsx library, rename module, MCP server | Read-only |
| `jdit capabilities` | All commands, parameters, risk levels, exit codes (the registry is the single source of truth) | Read-only |
| `jdit schema <command>` | Structure of a single command, e.g. `jdit schema sheets merge` | Read-only |
| `jdit changelog [--latest]` | View the changelog (root CHANGELOG.md, newest first; --latest shows only the newest version) | Read-only |
| `jdit mcp serve` | exec the existing `node engine/jdit-mcp-server.js`, stdio passed through | Service process |
| `jdit sheets merge --script <script> --camera <camera> --out <merged.csv> [--date YYYY-MM-DD] [--force]` | Merge script/camera reports; returns statistics and the unmatched/ID-conflict lists; merged CSV carries a JD-ID column at the end | Writes new file |
| `jdit sheets export silverstack --script <script> --camera <camera> --out <import.csv> [--date YYYY-MM-DD] [--force]` | Export a Silverstack metadata import CSV | Writes new file |
| `jdit material build --csv <CSV>... --out <index.xlsx> [--force]` | Turn Silverstack CSVs into a material index | Writes new file |
| `jdit verify compare --source <src> --target <dst> [--mode hash\|size]` | Consistency check between two directories (small-file copy checks) | Read-only |
| `jdit rename plan <file-or-dir>... [--rule preset.json] [rule params] --out <plan.json> [--force]` | Produce a rename plan only; changes no files | Writes new file |
| `jdit rename apply --plan <plan.json>` | Execute the plan in two phases; writes an undo log | Modifies files |
| `jdit rename undo` | Undo the last batch of renames | Modifies files |
| `jdit rename history` | List rename batches | Read-only |
| `jdit sheets inspect <file> [--type script\|camera] [--map-preset <name>]` | Inspect a script/camera report: header, recognized/unrecognized columns, parsed row count | Read-only |
| `jdit sheets map save/list/show` | Manual column-mapping presets (stored in the state directory `presets/`; referenced from merge/export/inspect via `--map-preset <name>`) | Writes state / read-only |
| `jdit sheets check --merged <merged.csv>` | Re-check a merge result: unmatched, missing scene/shot/take, duplicates, JD-ID conflicts | Read-only |
| `jdit sheets check-params --merged <merged.csv> [--out <anomalies.csv>]` | Camera parameter anomaly check: ISO/white-balance/T-stop/focal-length jumps within the same scene + camera position (thresholds adjustable) | Read-only |
| `jdit sheets export ok-list (--csv <Silverstack.csv>... \| --merged <merged.csv>) --out <ok-list.csv>` | OK list (a grade containing OK/KP/KEEP counts, combinations included; Workbench exportOkList rule) | Writes new file |
| `jdit sheets export drylab --merged <merged.csv> --out <Drylab.csv>` | Drylab Set Report CSV | Writes new file |
| `jdit material append --day YYYY-MM-DD --csv <CSV>... [--out <cumulative.xlsx>]` | Accumulate a day's material into the state store (de-duplicated by JD-ID: same ID with changed content updates, unchanged counts as duplicate, conflicts go to a list) | Writes state store |
| `jdit material search [keyword] [--scene/--reel/--camera/--day]` | Query the cumulative state store | Read-only |
| `jdit material stats` | State store totals/GB/distribution by date, camera position, reel | Read-only |
| `jdit material export --out <cumulative.xlsx>` | Export the state store as a material index | Writes new file |
| `jdit verify scan <dir>` / `verify hash <dir> [--out <manifest.json>]` | Recursive inventory / SHA-256 manifest | Read-only |
| `jdit verify mhl create <dir> [--algo xxh64\|md5\|sha1\|c4] [--out <file.mhl>]` | Create an ASC MHL v2.0 manifest: by default builds/appends the `ascmhl/` history under the directory (generation manifests + `ascmhl_chain.xml`); `--out` creates a standalone manifest; default xxh64 (md5 when the xxhash library is absent) | Writes new file |
| `jdit verify mhl parse <file.mhl>` / `verify mhl check --mhl <file> --dir <dir>` | MHL parsing / check against an MHL (missing/extra/size/hash mismatch fails; algorithms c4/md5/sha1/xxh64/xxh3/xxh128, legacy sha256/sha512 manifests compatible) | Read-only |
| `jdit verify report --result <result.json> --out <report.csv\|.xlsx>` | Export a compare result as a report | Writes new file |
| `jdit analyze profiles` / `analyze image <image> [--profile auto\|...]` | Analyzer curve list / single-frame exposure, color cast, judgement (needs numpy+Pillow) | Read-only |
| `jdit skill export [--out SKILL.md] [--force]` | Generate SKILL.md from the registry (single source of truth; change the registry first, then regenerate) | Writes new file |
| `jdit project init <dir> --name <title>` / `project open <dir>` / `project status\|list\|show` | Project structure (days/presets/exports/material + manifest) and the current project | Writes new file / read-only |
| `jdit day create --date YYYY-MM-DD` / `day list` / `day show --date ...` | Day package days/<date>/{sheets,material,exports,verify,stills} | Writes new file / read-only |
| `jdit jobs list [--limit N]` / `jobs status <id>` / `jobs cancel <id>` | Command execution records (every command archived automatically): query / cancel a running job | Read-only / modifies process |
| `jdit analyze batch <dir> --out <report.json\|.xlsx> [--recursive]` | Batch still-frame analysis summary | Writes new file |
| `jdit analyze resolve-current [--profile ...]` | Analyze the current playhead frame in DaVinci Resolve (ResolveBridge official scripting interface, read-only) | Read-only |
| `jdit backup create [--out <backup.zip>]` / `backup list` / `backup restore <backup.zip>` | CLI state backup/list/restore (restore keeps a pre-restore copy automatically) | Writes files |

If the output file exists and `--force` is not given, overwriting is refused (exit code 4). Original files are read-only; output goes to new files.

Rename rule parameters correspond one-to-one with the GUI: `--prefix --suffix --insert --insert-target --insert-after --replace-old --replace-new --pos-start --pos-end --pos-text --count-start`, plus the counter switches `--count-prefix --count-suffix --count-insert --count-replace --count-pos`. A `--rule` preset JSON uses `NamingRule` field names (e.g. `{"prefix":"A{n}_","count_prefix":true,"count_start":1}`); command-line parameters override the preset. The undo log defaults to `~/.j-dit/rename-undo.json`; the directory can be changed with the `JDIT_STATE_DIR` environment variable. State also lives in the state directory: the material accumulation store `material-index.json`, column-mapping presets `presets/`, backups `backups/`; `backup create` backs up only this CLI state, not original material. `material append` de-duplicates by JD-ID (the stable internal ID from shooting day + reel + clip): appending the same day and files again adds 0 and counts everything as duplicates; the same ID with inconsistent TC/scene/shot/take reports an ID conflict and does not update the original row. The merged CSV and the OK list carry a JD-ID column at the end; the finished material index format and the Silverstack import CSV do not. Export accumulated data as an index with `material export` or append's `--out`; query and count it with `material search/stats`.

## Examples

```bash
# Daily report merge (unmatched rows exit 1; the list is in result.unmatched)
./jdit sheets merge --script script.xlsx --camera camera.xlsx --out 2026-12-18/merged.csv --json
# After human confirmation, export the Silverstack import CSV
./jdit sheets export silverstack --script script.xlsx --camera camera.xlsx \
    --out 2026-12-18/silverstack-import.csv --date 2026-12-18
# Material index
./jdit material build --csv silverstack-export.csv --out material-index.xlsx
# Small-file copy check
./jdit verify compare --source /Volumes/SourceDrive/delivery --target /Volumes/TargetDrive/delivery --mode hash --json
# Inspect first, then merge; when column recognition is off, save a mapping preset and reference it from merge
./jdit sheets inspect script.xlsx --json
./jdit sheets map save --name SomeProduction --script-map scene=0,shot=1,take=2,filename=3
./jdit sheets merge --script script.xlsx --camera camera.xlsx --out merged.csv --map-preset SomeProduction
./jdit sheets check --merged merged.csv --json
./jdit sheets export ok-list --merged merged.csv --out ok-list.csv
./jdit sheets export drylab --merged merged.csv --out Drylab.csv
# Accumulate material day by day, query, export
./jdit material append --day 2026-12-18 --csv silverstack-export.csv --out cumulative-index.xlsx --force
./jdit material search A001C001 --json
./jdit material stats
# Verification and MHL
./jdit verify scan /Volumes/DeliveryDrive
./jdit verify hash /Volumes/DeliveryDrive --out hash-manifest.json
./jdit verify mhl check --mhl material.mhl --dir /Volumes/MediaDrive --json
# Single-frame analysis and state backup
./jdit analyze image A001C001.png --json
./jdit backup create
# Batch rename: plan first, human confirms, then apply; undo the whole batch if wrong
./jdit rename plan ./stills --prefix 'A{n}_' --count-prefix --out plan.json
./jdit rename apply --plan plan.json
./jdit rename undo
```

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | Business anomaly: merge has unmatched rows / verify fails / rename plan has conflicts (list shown to a human) |
| 2 | Bad parameters |
| 3 | File not found / format unsupported / engine error |
| 4 | Conflict needing a human: overwrite refused, applying a conflicting plan refused, plan tampered with, undo target occupied |

## Structure

- `cli/jdit.py`: the CLI itself; the command registry `COMMANDS` is the single source of truth (capabilities/schema output it).
- `cli/engine-bridge.js`: reads JSON `{op,args}` from stdin and calls `engine/jdit-engine.js`; the Workbench HTML remains the single source of truth for parsing/merging logic. P1/P2 added incremental engine exports (inspectSheet/materialRows/materialExportRows/exportOkList*/exportDrylabFromMerged, plus optional column-mapping parameters for merge/silverstack); the 4 MCP tools behave unchanged. When syncing to the Mac, include `engine/jdit-engine.js` and keep a backup.
- `analyze` loads the pure logic of `analyzer/jdit_analyzer_gui.py` directly (stubbing tkinter/ImageTk/DaVinci scripting modules when there is no GUI); missing numpy/Pillow is an explicit error, exit 3.
- Rename loads the pure logic of `J-DIT重命名/J-DIT重命名.py` via importlib (NamingRule/plan_renames/execute_renames), auto-injecting a tkinter stub in GUI-less environments.
- Tests: `python3 -m unittest tests.test_cli -v` (fixtures read-only, output to a temp directory).
