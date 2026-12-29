# J-DIT Interchange Audit (2026-12-28)

> Step-two deliverable: audit J-DIT's current interchange surface — what already works, what is missing, and where what goes out is tidier than what comes in.
> The audit is based on reading the source repo code (`engine/jdit-engine.js`, `cli/jdit.py`, `workbench/J-DIT_Workbench.html`, `lua/jdit_onfinish.py`), not on memory. Published 2026-12-29 together with the open format specification (specification text CC BY 4.0; code remains PolyForm Shield).

## Scope and method

- Scope: Silverstack CSV in and out, script-sheet/camera-sheet column mapping, DaVinci Resolve Import & Append related formats, plus Drylab, the OK list, the material index and ASC MHL.
- Method: read every import/export function, compare against CLI command descriptions and the synthetic-sample headers; search the whole repo for any ALE/EDL/FCPXML/Resolve import-file generation.
- Ranking principle: gaps are ordered by "others benefit without changing their workflow" — fixes after which the other side changes nothing and simply loses a step or a class of mistakes come first.

## Summary

- **Working**: reading Silverstack export CSVs (by header name, reel splitting, date/day, audio reels), automatic Chinese/English header recognition for script/camera sheets plus manual column-mapping presets, Silverstack import CSV export (10 columns), Drylab Set Report CSV, OK list, material index, ASC MHL v2 creation and checking, Lua onFinish archiving hook.
- **Three chains working (corrected 2026-12-28 after Jamie's on-set correction)**: (1) the J-DIT merged CSV carries lens/iso/tStop/fps/white balance/focal length in their own columns, and the Silverstack import CSV writes back scene/shot/take/Label (OK/KP grade)/Comment/Notes, which Silverstack recognizes; (2) ISO and other camera parameters are often embedded camera metadata that Silverstack reads natively from the media, not something the write-back table must carry; (3) Silverstack exports a CSV for DaVinci Resolve and Resolve recognizes this information — the Resolve chain already works through Silverstack, so J-DIT not generating a Resolve file directly is not a gap in the current workflow.
- **By design (confirmed by Jamie, 2026-12-28)**: the material index is a finished table for humans (merged cells, grouped by day and card), not for machines, and is not listed as a gap; per-clip machine data travels in the merged CSV and the OK list. Adding a per-clip machine sheet to the index is an optional future item, not a priority.
- **Tidier out than in**: the merged CSV (fixed 19-column rule), the OK list, the parameter-anomaly list and verification reports — in come each production's idiosyncratic headers, out goes a fixed column order with JD-ID. That is exactly where a specification can stand.

## Silverstack CSV in (reading)

Working:

- Read by header name, column order free; core columns complete (Name/File Type/Camera/Scene/Shot/Take/Reel/Tape/Label/Tags/Comment/Notes/TC Start/Duration/File Size/Shooting Day/Shooting Date/Bin Name/Soundroll/Volumes/Look Info/Look Source Name), any other columns kept verbatim on the record.
- Reel-splitting chain complete: filename parse → Camera+Reel/Tape padded → Reel/Tape → Camera → Bin Name → Scene; audio wav takes Soundroll/Bin Name/Audio; reels carry the camera letter so A003 and D003 never merge.
- Date/day: filename `YYYYMMDD-DayN` first, then Shooting Date/Shooting Day columns; folder label unified as `YYYYMMDD-DayN`.
- Zero parsed media rows is an explicit error; the Lua onFinish hook recognizes a Silverstack CSV by header fingerprint (Name plus at least two of Reel/Tape/Shooting Day/Shooting Date/File Type/Bin Name) and archives it, updates the index and auto-merges.

Gaps (fixed 2026-12-28, all three approved by Jamie in one batch):

- ~~Only four File Types taken, other rows silently dropped~~ **Fixed**: non-media rows and rows with no derivable reel are listed with line/reason in `dropped`; the UI warns and the CLI exits 1. Script/camera rows with no readable scene/filename, malformed filenames and duplicate keys follow the same rule; blank and credit rows go to `skipped`, not flagged.
- Only populated columns survive into the header list; an entirely empty column disappears, so the column set no longer matches the original file on re-read. (Unchanged, low priority.)
- Date handling: the filename date still overrides the Shooting Date column (rule kept); the column-0 index-truthiness trap is **fixed** (`!= null`).
- Original Reel/Tape and Shooting Day are now **kept** (`_origReelTape`/`_origShootingDay`), so display normalization can be checked against the source.

## Silverstack CSV out (import write-back)

Working:

- Fixed 10 columns `Name, Scene, Shot, Take, Camera, Label, Comment, Notes, Reel/Tape, Shooting Date`, UTF-8 with BOM, Comment/Notes separate, Reel/Tape with camera letter and clip suffix removed.
- With unmatched rows or ID conflicts the file is still exported, exit code 1, with the list shown — never pretending everything matched.

Gaps:

- **Not a gap (corrected)**: the write-back table carrying no camera-parameter columns is a division of labor, not data loss — parameters sit in their own columns in the merged CSV (lens/iso/tStop/fps/white balance/focal length), and on the Silverstack side ISO/lens/aperture mostly come from embedded camera metadata read natively from the media; the write-back only supplies what the media itself lacks (scene/shot/take/grade/notes). The original audit calling this "parameters all dropped" was wrong. The one real issue: the CLI description "camera parameters stay in their own columns" could be read as describing the write-back table; it has been reworded to say it refers to the merged CSV and the write-back carries script fields plus the Label grade. Tags/TC/duration are not in the write-back; TC/duration come from the media in Silverstack, and whether anyone needs Tags written back is unverified, so it is not listed as a gap for now.
- Unmatched rows also enter the write-back table (a script-only row may have no matching clip name) with no status marker; whether Silverstack accepts them or errors is unverified.
- Reel/Tape is derived by stripping a trailing `C<digits>` from the filename by regex; filenames with tails (e.g. `_26082335`) have no sample verification for that derivation.

## Script-sheet / camera-sheet column mapping

Working:

- Automatic Chinese/English header recognition; aliases cover scene/shot/take/filename/reel/clip/camera/grade/content/notes/shot size/atmosphere, and on the camera side lens/focal length/focus/filters/external ND/LUT/white balance/shutter/ISO/aperture/frame rate/recording format/aspect ratio/movement/camera start and action in/out.
- Mis-match guards complete: Clip Name is never the clip number, Focal Length never a grade, lens type never poses as focal length, headers containing 镜头 (lens) never the shot number, and a grade sitting in Camera Label falls back to the reel's first letter.
- Header row located automatically (title rows skipped), merged-cell headers completed from the row above, headerless columns inferred from content (notes/content), multi-camera columns (A机/B机…) split into rows, separate Roll+Clip columns combined into a full filename, scene numbers like `A-008` never split.
- Manual column mapping: the UI maps the six identity fields (scene/shot/take/reel/clip/filename) and remembers by header signature; the CLI stores mapping presets (presets directory), and the inspect command reports which columns were recognized and which were not.
- Input formats: CSV/TSV/XLSX/XLS/XLSM/ODS; PDF is explicitly refused with a transcribe-first note, never a fake success.

Gaps:

- ~~Manual mapping covers only the six identity fields~~ **Fixed (2026-12-28)**: the UI mapping panel and CLI presets cover every parser field (14 script, 29 camera); grade/content/notes/camera parameters can be fixed without touching the original sheet; legacy preset `lens` normalizes to `lensType`.
- ~~Inspect and parser alias tables are two copies~~ **Fixed (2026-12-28)**: aliases live in the Workbench `JDIT_FIELD_ALIASES` single source of truth shared by parsing, inspect and the mapping panel; the engine's second copy is deleted; Camera ID, Remarks and the like agree on both sides.
- Recognition results are not written to a report file: after a merge only the unmatched list is given; which column was read as what, and which were ignored, cannot be checked afterwards.

## DaVinci Resolve Import & Append related formats

Working:

- **Already working through Silverstack (Jamie's on-set experience)**: after J-DIT merge results are written back into Silverstack, Silverstack exports a CSV for DaVinci Resolve and Resolve recognizes lens/aperture/ISO/OK·KP and the rest. Script information reaches Resolve through this existing chain; J-DIT does not need to emit ALE/EDL/FCPXML directly. The original audit claim that script information cannot enter Resolve was wrong and is corrected.
- CLI `analyze resolve-current` grabs the frame at Resolve's playhead through the official scripting interface for image analysis; doctor reports scripting-library status. The two conform routes are settled (series via Silverstack Lab, features only via Resolve Import & Append), with the Import & Append adaptation explicitly shelved.

Gaps:

- No format is read back from Resolve (timelines, markers, stills lists arrive as hand-fed JSON for the stills check). A real gap, but not a pain point in the current workflow, so it ranks later.
- J-DIT emits no direct Resolve file (ALE/EDL/FCPXML) anywhere in the repo — the current chain through Silverstack already works, so this is not listed as a gap; if bypassing Silverstack to reach the edit directly is ever wanted, verify the format on a real machine first.

## Other export surfaces

Working:

- Drylab Set Report CSV: semicolon-separated with version header lines, 40 columns, grade into tags, camera notes and script content separate.
- OK list: fixed 13 columns, grade-token rule, JD-ID included, explicit error when nothing qualifies.
- Parameter-anomaly list: JD-ID and location on every row, exportable as CSV.
- ASC MHL v2: creation/parsing/checking complete, history chain, algorithm fallback stated, strict check rule (extra files fail too).
- Verification report CSV/XLSX: verdict + mode + four difference lists.

Gaps:

- The material index XLSX is a merged-cell finished table: title row, group merges, ALL formula rows. It is for humans by design (confirmed by Jamie, 2026-12-28); machine-unreadability is not a gap, and per-clip machine data travels in the merged CSV and the OK list. A per-clip sheet can be added later if anyone asks — optional, not a priority. One code-hygiene note stays: the export function exists twice under the same name, the second definition overriding the first — dead code and an easy place to edit by mistake; delete it next time this code is touched.
- ~~OK list headers are Chinese with no English mapping~~ **Fixed (2026-12-28)**: bilingual headers in the same cell (`素材名 Name, 场 Scene, …`), 13 columns with count/order unchanged so positional readers are unaffected; specification updated in both languages.
- ~~Drylab empty columns unexplained~~ **Fixed (2026-12-28)**: 22 reserved columns (pan/tilt/dutch/distances/lat-long/episodes/crew/Color Tag, etc.) are stated as reserved and not filled by this tool — in the UI export toast and CLI `reserved_columns`; no note lines are added to the file, so Drylab import format is untouched.

## Where out is tidier than in

- Merged CSV: in come two sheets with mixed Chinese/English headers in arbitrary order; out goes a fixed 19-column rule with status enum, difference notes and JD-ID. This is the first format worth standardizing.
- OK list and parameter-anomaly list: fixed column order, fixed sorting, JD-ID and location included; nothing corresponding comes in — pure addition.
- Verification side: loose files come in; an ASC MHL standard manifest plus a verdict report go out, checkable by any MHL-aware tool.
- Material index: a raw Silverstack export comes in; a by-day, by-card finished table goes out — tidy for humans, which is its purpose (by design, not a gap).

## Gap ranking (most painful first)

| # | Gap | Fix | Effort | What the other side changes |
| --- | --- | --- | --- | --- |
| 1 | ~~Silverstack reading silently drops rows without reporting~~ | **Fixed (2026-12-28)**: dropped list with line/reason, UI + CLI exit code 1; column-0 date check fixed, originals kept | Small | Nothing; what was dropped becomes visible |
| 2 | ~~Manual mapping covers only six fields; alias tables in two copies~~ | **Fixed (2026-12-28)**: mapping covers every field; alias single source of truth shared by inspect/parsing | Medium | However odd the headers, the original sheet stays untouched |
| 3 | ~~OK list Chinese headers without English mapping; Drylab empty columns unexplained~~ | **Fixed (2026-12-28)**: bilingual same-cell headers; Drylab reserved columns listed in reserved_columns | Small | English tools map columns directly |

## Recommended order

All three were fixed in one batch on 2026-12-28 (approved by Jamie); regression tests in `tests/test_interchange_fixes.py`. A per-clip machine sheet in the index is an optional future item, not a priority; the dead export definition gets deleted next time the index code is touched. Silverstack write-back parameters and the Resolve chain are confirmed working per Jamie's on-set correction and are no longer listed as gaps. Each item, when done, aligns per specification section 11: change the implementation to match the specification, or change the specification to state current behavior — never leave two versions of the truth.

## Evidence index

- Silverstack reading: `workbench/J-DIT_Workbench.html` parseMaterialCSV; fingerprint recognition and archiving: `lua/jdit_onfinish.py` is_silverstack_csv.
- Silverstack export: `engine/jdit-engine.js` silverstackExport (10 columns); CLI description: `cli/jdit.py` sheets export silverstack.
- Merged CSV column order: `engine/jdit-engine.js` toCSV; OK list: Workbench exportOkList; material index: exportMaterialIndexXLSXFrom (defined twice, the second wins).
- Column mapping: Workbench parseScriptCSV/parseCameraCSV/findFieldIndex/showColMapPanel; engine inspectSheet sharing Workbench JDIT_FIELD_ALIASES (single source of truth).
- Resolve: repo-wide search finds no ALE/EDL/FCPXML generation; only CLI analyze resolve-current reading the current frame.
- MHL and verification: `cli/jdit.py` verify mhl create/parse/check, verify compare; `workbench/verify_server.py`.
