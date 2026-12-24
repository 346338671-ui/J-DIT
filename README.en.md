# J-DIT

[中文](README.md) | English

A DIT toolkit for the paperwork after wrap: merge the script supervisor's report with the camera report, keep a searchable material index, and verify copies. The GUI, the CLI and the MCP server share one engine and one set of rules. Original files are read-only, and anomalies are listed, never silently swallowed.

Built by Jamie, who has worked in film for about 20 years and now works as a DIT. J-DIT was used on his own shoots first, then open-sourced.

![J-DIT Workbench merging a script report with a camera report (synthetic data)](docs/images/workbench-merge.png)

## Features

- **Merge daily reports**: script report + camera report, matched by reel and clip. Unmatched and conflicting rows are listed one by one. Grades OK / KP / KEEP (including combinations such as NG/OK) count as OK takes: NG in red, OK in green, KEEP in yellow. Exports the merged CSV, an OK-take list, a Silverstack metadata import CSV, and a Drylab Set Report. Every clip gets a stable internal ID (JD-ID, prefixed `JD1-`, derived from shooting day + reel + clip), so editing scene/shot/take does not change a clip's identity.
- **Material index**: import CSVs exported from Silverstack, accumulate them day by day, de-duplicate and update by JD-ID, export the index, and search by scene, reel, camera position or date.
- **Copy verification**: compare source and destination folders file by file (size and hash), flag differences in red; create and check ASC MHL v2.0 manifests (with the `ascmhl/` history chain).
- **Analyzer**: still-frame exposure and color-cast analysis with pass/fail judgement.
- **Batch rename** (`J-DIT重命名/`): plan first, confirm, then execute in two phases; undoable.
- **CLI + MCP**: 51 commands (`./jdit capabilities` lists them all), every command supports `--json`; the MCP server lets AI agents call the same engine.
- **Camera parameter check**: within the same scene and camera position, flag sudden jumps in ISO / white balance / T-stop / focal length (Workbench "Params" dialog or `./jdit sheets check-params`); lists only, never edits data.
- **Silverstack hook** (`lua/`): after a Silverstack Lab/XT 9.2+ job finishes, a Lua post-step archives the exported CSV into the day package, updates the material index and auto-merges when both reports are present. Copying and verification stay manual; it never touches card formatting.
- **Changelog**: see what changed in the latest version from the Workbench "Data" menu or `./jdit changelog`.

## Status and honest limits

- macOS-first. The CLI also runs on Linux.
- The interface and most documentation are currently in Chinese; this README is the English entry point.
- Report formats come from Chinese film sets. If your script or camera report looks different, that is exactly the contribution this project wants: open an issue with a synthetic or anonymized sample.
- This is a personal tool, provided as is, with **no promise of support or response time**.

## Install and run

Requirements: Python 3.9+. Engine commands and MCP need Node.js. `analyze` additionally needs numpy + Pillow.

```bash
git clone https://github.com/346338671-ui/J-DIT.git
cd J-DIT
./jdit doctor          # environment self-check, item by item
./jdit --version
```

Workbench GUI:

```bash
python3 workbench/verify_server.py   # local server, then open http://127.0.0.1:8765
```

You can also open `workbench/J-DIT_Workbench.html` directly in a browser (the verification module needs the local server to pick folders and run hashes).

## CLI examples

```bash
# Merge script + camera reports (--date is the shooting day, part of the JD-ID identity)
./jdit sheets merge --script script.csv --camera camera.csv --out merged.csv --date 2026-01-01

# Export the OK-take list
./jdit sheets export ok-list --merged merged.csv --out ok-list.csv

# Create and check an ASC MHL manifest
./jdit verify mhl create /Volumes/Media/A001
./jdit verify mhl check --mhl manifest.mhl --dir /Volumes/Media/A001

# Read the changelog
./jdit changelog --latest
```

Full command list: `cli/README.md`. Design notes: `docs/J-DIT-CLI命令清单设计.md`. Instructions for AI agents: `cli/SKILL.md` (currently in Chinese).

## Missing binary files

The first public release omits two binary files: the rename tool icon `J-DIT重命名/J-DIT重命名.icns` and a synthetic sample output `tests/fixtures/mcp-smoke-20261218/输出-素材检索表.xlsx` (regenerable by the tool). Their absence does not affect the source or the tests.

## Layout

| Directory | Contents |
|---|---|
| `workbench/` | Workbench GUI (single-file HTML) + local verification server |
| `cli/` | CLI entry point and command registry |
| `engine/` | Shared engine + MCP server |
| `analyzer/` | Still-frame analysis |
| `J-DIT重命名/` | Batch rename tool |
| `lua/` | Silverstack onFinish hook + DaVinci Resolve scripts |
| `tests/` | Tests (synthetic data only; real production data never enters this repo) |

## Third-party libraries

`workbench/libs/` bundles the following front-end libraries; license notices are kept in each file header:

- html2canvas 1.4.1 — MIT
- jsPDF 2.5.1 + jsPDF-AutoTable 3.5.31 — MIT
- PDF.js (pdf.min.js / pdf.worker.min.js) — Apache License 2.0 (Mozilla)
- SheetJS xlsx.full.min.js — Apache License 2.0 (SheetJS; the file header does not carry the full notice, source: sheetjs.com)

## Contributing and license

- Before opening an issue or PR, please read [CONTRIBUTING.md](CONTRIBUTING.md). Adapters for other productions' report formats are especially welcome. Use synthetic or anonymized data only; never upload real production material.
- License: [MIT](LICENSE).
