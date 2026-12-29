# J-DIT CLI command design (following the CLI-Anything approach)

Date: 2026-12-18
Status: design draft, not yet implemented. Based on J-DIT as it stands: the engine MCP already has 4 tools (merge_sheets / material_index_export / verify_files / silverstack_export); besides that there is the Workbench (report merging, material index, verification, OK list, Drylab, backup), J-DIT重命名 (rule engine + preview/conflicts/two-phase execution/undo), the Analyzer (current-frame exposure/color-cast analysis in DaVinci Resolve), and verify_server (scan/compare/hash/MHL).

## Design principles (borrowed from CLI-Anything, fitted to DIT set work)

1. **One entry point**: `jdit <group> <command>`; GUI, MCP and CLI share one engine, the GUI is just a shell.
2. **Agents discover first, call second**: `jdit capabilities --json` lists all commands, parameters and risk levels; `jdit schema <command>` outputs that command's input/output structure. A `SKILL.md` accompanies them for agents to read.
3. **Every command supports `--json`**: stdout carries JSON only (for agents), logs go to stderr (for humans). Paths in JSON are always absolute; counts, unmatched lists and output files all come back structured.
4. **Original files are read-only, output goes to new files**; overwriting an existing file requires an explicit `--force`.
5. **Dangerous operations in two phases**: first `plan` produces a plan file (dry-run); after human confirmation, `apply --plan <file>`. The plan file carries a content hash; apply verifies the plan was not edited and the source files were not touched externally.
6. **Anomalies are never silent**: parsing 0 rows, a wrong file format, columns that do not line up — all are explicit errors with a list, never a fake 0/0 success (a pitfall hit in real-fixture testing on 2026-12-18, now written into the spec).
7. **Fixed exit codes**: 0 success; 1 business anomaly (unmatched rows / verification mismatch, a human must look at the list); 2 bad parameters; 3 file not found / format unsupported; 4 conflict needing a human decision. Agents decide whether to stop based on the exit code.
8. **List first, human confirms, at every step**: consistent with the general principle in `agent工作指令.md`; the CLI does not bypass the confirmation gate.

Risk levels: `只读` read-only (writes no files) / `写新文件` writes new files (produces new files, originals untouched) / `改文件` modifies files (renaming and the like touch originals; plan+apply+undoable required).

## Command list

### 0. meta (agent discovery and self-check)

| Command | What it does | Risk | Status |
|---|---|---|---|
| `jdit --version` | Version number | Read-only | New |
| `jdit doctor` | Check the runtime: Node/Python, engine files, DaVinci bridge, directory permissions; reports OK/what is missing item by item | Read-only | New |
| `jdit capabilities --json` | List all commands, parameters, risk levels, output fields | Read-only | New |
| `jdit schema <command>` | Input/output structure of a single command | Read-only | New |
| `jdit skill export --out SKILL.md` | Export the skill instructions for agents to read | Writes new file | New |
| `jdit mcp serve` | Start as an MCP server (the existing jdit-mcp-server.js folded in) | — | MCP exists |

### 1. project / day (projects and day packages)

| Command | What it does | Risk | Status |
|---|---|---|---|
| `jdit project init <dir> --name <title>` | Create the project structure and config (column-mapping presets and export presets live here) | Writes new file | New |
| `jdit project open <dir>` / `project status` | Open a project; view current project/day/output overview | Read-only | New |
| `jdit day create --date 2026-12-18` | Create today's day-package directory | Writes new file | New |
| `jdit day list` | List existing day packages and each package's outputs | Read-only | New |

Note: one day package per day, outputs into the matching day folder, is the existing work-instruction convention; the CLI turns it into structure.

### 2. sheets (report merging)

| Command | What it does | Risk | Status |
|---|---|---|---|
| `jdit sheets inspect <file>` | Inspect a script/camera report: format, header row, recognized columns, row count; unrecognized columns listed explicitly | Read-only | Workbench has the parsing logic; needs extracting |
| `jdit sheets map --script <file> --camera <file> [--preset <name>]` | Specify column mapping manually and save it as a preset (formats differ between productions) | Writes new file (preset) | Workbench has a manual column-mapping panel |
| `jdit sheets merge --script <script> --camera <camera> --out <merged.csv>` | Merge; returns matched count plus script-only and camera-only lists | Writes new file | MCP `merge_sheets` exists |
| `jdit sheets check --merged <merged.csv>` | Re-check a merge result: unmatched, missing scene/shot/take, duplicate entries | Read-only | New (logic lives in merge) |
| `jdit sheets export silverstack --script <script> --camera <camera> --out <import.csv> [--date YYYY-MM-DD]` | Export a metadata CSV Silverstack understands (scene/shot/take/Label grade/Comment/Notes write-back; camera parameters each get their own column in the merged CSV) | Writes new file | MCP `silverstack_export` exists |
| `jdit sheets export ok-list --merged <merged.csv> --out <ok-list.xlsx>` | Export the OK list | Writes new file | Workbench has exportOkList |
| `jdit sheets export drylab --merged <merged.csv> --out <file>` | Export Drylab format | Writes new file | Workbench has exportDrylabCSV |

### 3. material (material index)

| Command | What it does | Risk | Status |
|---|---|---|---|
| `jdit material build --csv <Silverstack.csv>... --out <index.xlsx>` | Turn multiple Silverstack CSVs into a material index | Writes new file | MCP `material_index_export` exists |
| `jdit material append --day 2026-12-18 --csv <today.csv>` | Accumulate today's CSV into the project index (day by day; handed to production at wrap) | Writes new file | New |
| `jdit material search <keyword> [--scene --reel --camera]` | Search the cumulative index; returns the hit list | Read-only | Workbench has search; needs extracting |
| `jdit material stats` | Total rows; distribution by date/camera position/reel | Read-only | New |

Note: the material index is not an OK selection; OK takes are not filtered out of it (existing convention, written into SKILL.md).

### 4. verify (file verification)

| Command | What it does | Risk | Status |
|---|---|---|---|
| `jdit verify scan <dir>` | Recursive scan: file count, total size, inventory | Read-only | verify_server `/api/scan` |
| `jdit verify compare --source <src> --target <dst> --mode size\|hash` | Compare two locations for consistency; returns the difference list (missing/extra/size mismatch/hash mismatch listed separately) | Read-only | MCP `verify_files` + verify_server compare exist |
| `jdit verify hash <dir> [--out <manifest.json>]` | Compute a SHA-256 manifest | Read-only / writes new file | verify_server `/api/hash` |
| `jdit verify mhl parse <file.mhl>` | Parse an MHL; list entries and hashes | Read-only | verify_server `/api/mhl/parse` |
| `jdit verify mhl check --mhl <file.mhl> --dir <dir>` | Check actual files against an MHL; hash mismatches count as mismatch and are reported explicitly | Read-only | New (fix traces of the logic exist) |
| `jdit verify report --result <result.json> --out <report.xlsx\|pdf>` | Export a verification result as a report | Writes new file | Workbench has dvExportReport |

Positioning unchanged: media verification is done by Silverstack; `verify` is only for small-file copy checks and MHL re-checks. Hashing a large directory is a long job and goes through jobs (group 8), with progress queryable and cancellation possible.

### 5. rename (batch rename)

| Command | What it does | Risk | Status |
|---|---|---|---|
| `jdit rename plan <file-or-dir>... --rule <preset.json> --out <plan.json>` | Preview plan only: old name→new name, conflict list (duplicate names/already exists/illegal names reported separately); changes not one file | Read-only | The rename tool has plan_renames |
| `jdit rename apply --plan <plan.json>` | Execute the plan in two phases (temp names first, then final names); any step failing rolls everything back | Modifies files | execute_renames exists |
| `jdit rename undo` | Undo the last batch (likewise two-phase restore; refuses to overwrite and errors if an old path is occupied) | Modifies files | Undo stack exists |
| `jdit rename history` | Rename batch records | Read-only | New (persisted log) |

Rule parameters correspond one-to-one with the GUI: `--prefix --suffix --insert --insert-target --insert-after --replace-old --replace-new --pos-start --pos-end --pos-text --count-start`, plus the counter-application switches; common combinations are saved as `--rule` preset files, shared by agents and the GUI. The `{n}` counter semantics stay character-for-character identical to the current tool (unchanged files also +1, etc.); the CLI refactor does not change semantics along the way.

### 6. analyze (Analyzer frame analysis)

| Command | What it does | Risk | Status |
|---|---|---|---|
| `jdit analyze image <image> [--profile auto\|<Log curve>]` | Analyze a single frame: exposure EV, IRE zones, color-cast judgement, overall conclusion, structured output | Read-only | The Analyzer engine has analyze_frame etc.; needs a GUI-less entry point extracted |
| `jdit analyze batch <dir> --out <report.json\|xlsx>` | Batch-analyze screenshots/stills; summary report | Writes new file | New |
| `jdit analyze profiles` | List supported camera Log curves and recognition rules | Read-only | Built into the Analyzer |
| `jdit analyze resolve-current` | Analyze the current playhead frame in DaVinci Resolve (via the existing ResolveBridge) | Read-only | The Analyzer has the bridge |

### 7. backup (Workbench data backup)

| Command | What it does | Risk | Status |
|---|---|---|---|
| `jdit backup create --out <backup-file>` | Back up project data (reports, index, presets, column mappings) | Writes new file | Workbench has collectDataBackup |
| `jdit backup restore <backup-file>` | Restore (automatically keeps a copy of the current state first) | Writes new file | Workbench has importDataBackup |
| `jdit backup list` | List backups | Read-only | New |

### 8. jobs (long jobs)

| Command | What it does | Risk | Status |
|---|---|---|---|
| `jdit jobs list` / `jobs status <id>` | Query long-job progress (large-directory hashing, batch analysis) | Read-only | verify_server has a status endpoint |
| `jdit jobs cancel <id>` | Cancel a job | — | verify_server has cancel |

## Existing MCP tools → CLI mapping

| Current MCP tool | CLI command |
|---|---|
| `merge_sheets` | `jdit sheets merge` |
| `silverstack_export` | `jdit sheets export silverstack` |
| `material_index_export` | `jdit material build` |
| `verify_files` | `jdit verify compare` |

MCP is not deprecated: `jdit mcp serve` and the CLI call the same engine, and the command list is a superset of the MCP tool list; `capabilities --json` generates the documentation for both, avoiding two places drifting apart (the lesson of the outdated engine README).

## Typical workflows (agent executes, human confirms)

Daily report merge:
```bash
jdit sheets inspect script.xlsx
jdit sheets inspect camera.xlsx
jdit sheets merge --script script.xlsx --camera camera.xlsx --out 2026-12-18/merged.csv --json
# Agent reports matched count and unmatched list -> human confirms
jdit sheets export silverstack --script script.xlsx --camera camera.xlsx --out 2026-12-18/silverstack-import.csv --date 2026-12-18
```

Material index accumulation:
```bash
jdit material append --day 2026-12-18 --csv silverstack-export.csv --json
jdit material stats --json
```

Small-file copy check:
```bash
jdit verify compare --source /Volumes/SourceDrive/delivery --target /Volumes/TargetDrive/delivery --mode hash --json
# Exit code 1 = differences exist; the agent shows the difference list to the human and does not handle it unprompted
```

Batch rename:
```bash
jdit rename plan ./stills --rule presets/still-naming.json --out plan.json --json
# Human reviews the preview and conflict list -> confirms
jdit rename apply --plan plan.json
jdit rename undo   # renamed wrong: undo the whole batch
```

## Explicitly not doing (following existing conventions)

- No generating daily-report drafts (written by hand); no screenshot-checking module.
- Proxy specs are not preset in the CLI; set by hand in DaVinci Resolve per editorial requirements.
- Syncing (合板) goes through DaVinci Resolve's automatic sync + ResolveMCP checks; the J-DIT CLI does not reimplement it. The CLI only receives/summarizes check results and does not assume the script report carries sound-correspondence information.
- Silverstack / DaVinci Resolve / QTAKE are closed-source; the CLI does not try to drive their interfaces. It only handles files they export/import (CSV etc.) — that is J-DIT's boundary.

## Landing order

- **P0 (wrap existing capabilities)**: `doctor`, `capabilities`, sheets merge/export silverstack, material build, verify compare, rename plan/apply/undo. The engine logic all exists; mostly shelling and JSON-ification.
- **P1 (fill in Workbench capabilities)**: sheets inspect/map/check, ok-list/drylab export, material append/search/stats, verify scan/hash/mhl/report, analyze image/profiles, backup.
- **P2 (project-ification)**: project/day, jobs, analyze batch/resolve-current, rename history, SKILL.md auto-generation with capabilities sync checks.

Each command landing syncs three things: `capabilities` registration, a SKILL.md entry, and regression tests with real fixtures (the existing `synthetic fixtures under tests/fixtures/` and `mcp-smoke-20261218/` reused directly).
