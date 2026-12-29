# J-DIT Open Format Specification

> Status: v0.1, published 2026-12-29.
> This specification covers formats and rules only. It contains no production's working templates, no real media data, and no personal workflow details. All examples are fictional.

## 0. The specification and the code are separate things

- **The specification is open**: anyone, and any tool, may read and write these formats under this specification, without permission and without using J-DIT. Implementations should note "per the J-DIT Open Format Specification v0.1".
- **The code is separate**: the J-DIT software code after v0.2.0 is PolyForm Shield 1.0.0 (source-available; free to use, modify and send PRs, not for providing a product that competes with J-DIT); v0.2.0 and earlier are MIT. An open specification does not license taking the code to build a competitor.
- **Name and icon are not licensed with the specification**: you may say "compatible with the J-DIT formats"; you may not call your product J-DIT.
- **Specification text license**: this specification text (Chinese and English editions) is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) — you may copy, redistribute and adapt it, including commercially, with attribution. CC BY 4.0 covers the specification text only, not the J-DIT software code (which remains PolyForm Shield 1.0.0, see above), and the name and icon are not licensed with the specification.

## 1. Principles

1. **Meet existing habits, don't change them**: script sheets, camera sheets and Silverstack exports are eaten as they are; the specification defines the formats J-DIT emits and the judgment rules, and on the input side only which column names are recognized.
2. **Original columns stay separate, never folded**: camera parameters each get their own column and are never folded into Comment; Comment, Notes, Label and Tags are four different things.
3. **Anomalies are listed, never silent**: unmatched rows, conflicts and missing fields go to a list for a human; nothing is auto-merged, fabricated, or papered over with a numeric suffix.
4. **Formats do not change with UI language**: headers, keys and enum values are fixed; Chinese/English UI only changes display text.
5. **UTF-8, CSV with BOM**: CSVs J-DIT exports are UTF-8 with BOM (opens cleanly in Excel), comma-separated, double-quote escaping (fields containing comma/quote/newline are quoted, inner quotes doubled).

## 2. Clip identity: JD-ID

### 2.1 Definition

Every clip gets a stable internal number whose identity is only three things: **shooting day + reel + clip**. Scene/shot/take/TC are attributes that can be corrected; identity does not change.

- Format: `JD1-<16 lowercase hex digits>`
- Canonical string: `jdit-asset-v1|<shooting day YYYY-MM-DD or empty>|<reel uppercased, spaces stripped>|<normalized clip>`
- Hash: FNV-1a 64-bit, offset 14695981039346656037, prime 1099511628211, over UTF-8 bytes, output as 16 lowercase hex digits (zero-padded).
- Clip normalization: pure digits become `C001` form (three digits below 1000, four at 1000+); existing `C001`/`C0001` uppercased and kept; anything else uppercased as-is.
- Reel normalization: strip all spaces, uppercase. Digit width is kept (`A001` and `A0001` are different reels; never auto-pad to align).
- Shooting-day normalization: accepts `YYYY-MM-DD`, `YYYY/MM/DD`, `YYYYMMDD`, validates a real calendar date, outputs `YYYY-MM-DD`; unrecognized input gives an empty segment. **IDs with and without a date differ** — that is the identity definition itself, not a bug.

Test vectors (implementations must match byte for byte):

| Shooting day | Reel | Clip | JD-ID |
| --- | --- | --- | --- |
| 2025-02-24 | A001 | C001 | `JD1-99b25e0a4a397f02` |
| 2025-02-25 | A001 | C001 | `JD1-677464b8ef8733f9` |
| (empty) | B002 | C014 | `JD1-5faf449505fa4463` |
| any | any | (empty) | no formal ID, see 2.2 |

### 2.2 Provisional IDs and upgrade

- Without a clip, issue a provisional ID: `JD1-TMP-<16 lowercase hex>`, canonical string `jdit-asset-provisional-v1|<seed>`, flagged provisional. The seed is implementation-defined (shooting day|reel|scene|shot|take|filename suggested); provisional IDs do not promise cross-tool agreement.
- Once the clip is filled in, the ID upgrades to the formal ID automatically.
- **A stored formal ID wins**: a record that already carries a formal JD-ID keeps it; later corrections to scene/shot/take/reel never regenerate it.

### 2.3 Conflict rule

When rows sharing one formal JD-ID carry contradictory non-empty values in TC, scene, shot or take (pure digits compared numerically, so `01` vs `1` is not a contradiction), that is an **ID conflict**: it goes to the anomaly list, the rows are marked review, nothing is silently merged or overwritten, no numeric suffix resolves it, and a human decides.

### 2.4 Where JD-ID appears

- Merged CSV and OK list: trailing `JD-ID` column.
- Material accumulation/search: records carry `jd_id`, searchable by JD-ID and deduplicated by JD-ID (changed content updates the original row, unchanged counts as duplicate, conflicts never overwrite).
- The finished material index (section 5) and the Silverstack import CSV (section 7) carry **no** JD-ID column; those formats stay exactly as their readers expect.

## 3. Naming rules

### 3.1 Reel and clip

- Reel: camera letter + digits, e.g. `A001`, `B002`; the `A_0045` form keeps its underscore. Parsing uppercases and strips spaces; digit width is unchanged.
- Clip: `C` + digits, e.g. `C001`; pure-digit input is zero-padded to three digits (four at 1000+).
- Filename parsing: `A001C001`, `A001_C001`, `A_0045C001`, `A001C001_26082335` (the tail after the underscore is not the clip) and `A001C001.mov` all parse to reel `A001`, clip `C001`.
- A reel must carry its camera letter: `A003` and `D003` are two cards and must never aggregate or deduplicate into one row.

### 3.2 Dates and folders

- Shooting-day folder label: `YYYYMMDD-DayN`, e.g. `20261228-Day1`; day only gives `DayN`, date only gives `YYYYMMDD`.
- Silverstack CSV filenames should carry date and day: `20261228-Day1.csv` or `20261228_Day1.csv`; on read, date/day come from the filename first, then the `Shooting Date` / `Shooting Day` columns.
- Project layout: `days/<day package>/{sheets,material,exports,verify,stills}`, one package per day; the project root also holds `presets/`, `exports/`, `material/` and a `jdit-project.json` manifest.

### 3.3 Batch rename rules

Renaming is a generic file operation, not tied to clip semantics. Rule fields are fixed: `prefix`, `suffix`, `insert_text`, `insert_target`, `insert_after`, `replace_old`, `replace_new`, `pos_start`, `pos_end`, `pos_text`, counter switches `count_prefix`, `count_suffix`, `count_insert`, `count_replace`, `count_pos`, and `count_start`.

- Text is trimmed; empty means disabled; `{n}` is replaced by the current counter only where the matching counter switch is on.
- Insert targets the first occurrence; replace replaces all (empty replacement deletes); position replace works on a 1-based character range.
- The extension is always reattached at the end and never takes part in the rule.
- Execution rule: plan first, then apply; the plan carries a hash against tampering; a plan with conflicts (duplicate target / already exists / invalid name) is refused and no file is touched; execution is two-phase (temporary names first), any failure rolls the whole batch back; the batch can be undone as a whole.

## 4. Merged CSV

The per-clip result of merging the script sheet with the camera sheet, one row per clip. Fixed 19 columns, in order:

`status, scene, shot, take, filename, reel, clip, cameraLabel, okNg, comment, notes, lens, iso, tStop, fps, colorTemperature, zoom, mismatchDesc, JD-ID`

| Column | Meaning |
| --- | --- |
| status | `matched` both sides agree; `script_only` script sheet only; `camera_only` camera sheet only; `review` matched but with an ID conflict for a human |
| scene / shot / take | Scene / shot / take, kept verbatim, never split (e.g. `A-008` stays whole) |
| filename | Clip filename (no extension, e.g. `A001C001`) |
| reel / clip | Reel / clip, normalized |
| cameraLabel | Camera letter |
| okNg | Grade verbatim, e.g. `OK`, `NG`, `KEEP/OK` |
| comment | Script content |
| notes | Notes (script notes first, then camera notes; separate from comment) |
| lens / iso / tStop / fps | Lens type / sensitivity / aperture / frame rate, camera-sheet verbatim |
| colorTemperature / zoom | White balance / focal length, camera-sheet verbatim |
| mismatchDesc | Difference note; states the reason when unmatched or in conflict, empty when matched |
| JD-ID | See section 2 |

Matching rule: exact filename match first, then reel+clip fallback; rows matched by neither round go to the `script_only` / `camera_only` lists. With unmatched rows or ID conflicts, the tool ends in a "business anomaly" state and lists them (J-DIT CLI exit code 1); the file is still exported.

Example (fictional):

```csv
status,scene,shot,take,filename,reel,clip,cameraLabel,okNg,comment,notes,lens,iso,tStop,fps,colorTemperature,zoom,mismatchDesc,JD-ID
matched,12,3,1,B002C001,B002,C001,B,OK,Wide master,Good performance,Prime,800,2.8,24,5600K,35mm,,JD1-0000000000000000
script_only,12,3,2,,B002,C002,B,NG,Again,,,,,,,,,script only,JD1-0000000000000000
```

(The example JD-IDs are placeholders; real values follow 2.1.)

## 5. Material index

The finished table production and post use to find media: aggregated by day and by card, one row per card (reel). XLSX, single sheet, fixed structure:

- Row 1: title `<project name>素材检索表`, merged across the row.
- Row 2: 9 header columns — `文件夹名` (folder), `卡张数` (card #), `摄影机卷号` (camera reel), `大小（GB）` (size GB), `条数` (clips), `拍摄场号及色彩查找表编号（LUT）` (scenes and LUT, spanning two merged columns: scenes left, LUT right), `备份位置` (backup location), `备注` (notes). Headers are fixed Chinese regardless of UI language.
- Data rows: grouped by folder (day); within a group, camera-letter order (A, B, C, D, S, E, F, J, K, L, P, X, others last), then reel.
  - Folder: merged within the group, written on the group's first row only, e.g. `20261228-Day1`.
  - Card #: video-card sequence within the group, 1, 2, 3…; audio reels take no number (blank).
  - Camera reel: with camera letter, e.g. `A001`; audio rows carry the sound roll.
  - Size (GB): total bytes of the reel / 1024³, two decimals, numeric.
  - Clips: clip count of the reel, numeric.
  - Scenes: distinct scenes on the reel, joined with `、`.
  - LUT: distinct look names on the reel, joined with `、`.
  - Backup location: the day's distinct backup volume names, newline-joined, merged within the group.
  - Notes: left blank for humans.
- Each group ends with an `ALL` row: size and clips are formulas summing the group (not hard-coded values, so edits follow).
- The trailing notes cell holds a formula totalling the group sizes.

Rule: the index is a full inventory and **does not filter OK**; NG clips count toward clips and size. It is a finished table for humans, not for machines — by design — and is not a machine-exchange format; per-clip machine data travels in the merged CSV and the OK list. Adding a per-clip machine sheet to the index is an optional future item, not a current requirement of this specification.

## 6. Grades and the OK list

### 6.1 Grade rule

Grades are judged by tokens: uppercase the text, split on non-letters, and any token exactly equal to `OK`, `KP` or `KEEP` makes an OK clip. `KEEP`, `KEEP/OK` and `NG/OK` are all in; words merely containing OK, like `BOOK`, are not. Both Label and Tags are checked; a hit in either counts. Display colors: NG red, OK/KP green, KEEP yellow, combinations split two-tone.

### 6.2 OK list CSV

OK clips filtered from per-clip rows (audio rows excluded), sorted by shooting day, scene, shot, take, camera, clip name. Fixed 13 columns; headers are bilingual in the same cell and fixed regardless of UI language (since 2026-12-28; column count/order unchanged, so positional readers are unaffected):

`素材名 Name, 场 Scene, 镜 Shot, 条 Take, 机位 Camera, 卷号 Reel, Label, Tags, TC Start, 时长 Duration, 拍摄日 Shooting Day, 备注 Comment, JD-ID`

- Notes come from Comment.
- Suggested filename: `<DayN>_OK清单_<YYYYMMDD>.csv`.
- No qualifying clips is an explicit error; never emit an empty file pretending success.

## 7. Interchange with Silverstack

### 7.1 Reading a Silverstack export CSV

- Columns are read by header name, not position; column order is free. Core columns: `Name`, `File Type`, `Camera`, `Scene`, `Shot`, `Take`, `Reel/Tape`, `Label`, `Tags`, `Comment`, `Notes`, `TC Start`, `Duration`, `File Size`, `Shooting Day`, `Shooting Date`, `Bin Name`, `Soundroll`, `Volumes`, `Look Info`, `Look Source Name`. Any other columns present are kept verbatim, not dropped.
- Only media rows are taken: `File Type` of `mov`, `mp4`, `mxf`, `wav`; `wav` is an audio row whose reel is `Soundroll`, else `Bin Name`, else `Audio`.
- Video reel: parsed from the filename first (`A001C001` → `A001`); failing that, `Camera` + `Reel/Tape` (pure digits padded to three); then, in order, `Reel/Tape`, `Camera`, `Bin Name`, `Scene`. Rows with no derivable reel are not taken.
- Date/day: filename first (3.2), then the `Shooting Date` / `Shooting Day` columns.
- A CSV that parses to zero media rows is an explicit error, never a fake success.
- Non-media rows (`File Type` outside the four) and rows with no derivable reel are never silently dropped: line and reason go to the dropped list (`dropped`) and the tool ends in a business-anomaly state; source files stay read-only. Script/camera rows with no readable scene/filename, malformed filenames and duplicate keys are listed the same way; blank and credit rows are intentional skips recorded separately as `skipped`, not anomalies.

### 7.2 Exporting a Silverstack import CSV

Merged results exported for Silverstack metadata write-back, fixed 10 columns:

`Name, Scene, Shot, Take, Camera, Label, Comment, Notes, Reel/Tape, Shooting Date`

- `Name` is the clip filename; `Label` is the grade verbatim; `Comment` and `Notes` stay separate; `Reel/Tape` is the reel with camera letter (clip suffix removed); `Shooting Date` is `YYYY-MM-DD`.
- No JD-ID, no camera-parameter columns — this write-back table only supplies what the media itself lacks (scene/shot/take/grade/notes); grades such as OK/KP in `Label` are recognized by Silverstack. Camera parameters (lens/aperture/ISO and the like) sit in their own columns in the merged CSV, and on the Silverstack side they mostly come from embedded camera metadata read natively from the media, not from the write-back table.
- Resolve chain: Silverstack exports a CSV for DaVinci Resolve and Resolve recognizes the above information; this specification defines no direct J-DIT-to-Resolve format, as the current workflow already works through Silverstack.
- With unmatched rows or conflicts the file is still exported, but the tool ends in a business-anomaly state and lists them.

## 8. Verification checklist rules

### 8.1 Folder comparison

Source and target are compared file by file (aligned by relative path); the verdict is pass or fail, nothing between:

- Missing, extra, size mismatch, hash mismatch: any non-empty list fails. **Extra files in the target also fail**; "everything from the source is there" is not a pass.
- Modes: `size` compares sizes only; `hash` compares size + SHA-256. Reports state the mode and the verified level; a size-only check is never described as hash verification.
- `.mhl` files do not take part in the comparison (they are verification metadata, parsed separately); symlinks are not followed and are listed with a note.

### 8.2 ASC MHL v2

Verification manifest files use the industry standard ASC MHL, not an invented format:

- XML `version="2.0"`, namespace `urn:ASC:MHL:v2.0`, directory chain `urn:ASC:MHL:DIRECTORY:v2.0`.
- Algorithms: `xxh64` (default), `xxh3`, `xxh128`, `md5`, `sha1`, `c4`; any fallback for a missing library must state which algorithm was actually used.
- History mode: an `ascmhl/` folder inside the media directory, manifests named `NNNN_<folder>_<date>_<time>Z.mhl`, `ascmhl_chain.xml` maintaining the generation chain, each generation sealing the previous manifest's hash; a standalone manifest file is also allowed.
- `.DS_Store` and `ascmhl/` directories at any depth are ignored; symlinks are skipped and reported.
- Check rule: missing, extra, size mismatch, hash mismatch, unsupported algorithm, invalid path — any non-empty list fails, with the list shown.
- directoryhash / roothash are optional elements; this specification does not require generating them, and anything generated must be correct — never wrong values that mislead interchange tools.

### 8.3 Verification report

A report (CSV/XLSX) carries at least: verdict (pass/fail), mode, matching-file count, and the four lists (missing / extra / size mismatch / hash mismatch). Verdict and lists must agree; no pass verdict over a non-empty difference list.

## 9. Camera-parameter anomaly check

List only, never edits data. Grouped by scene + camera, judged against the group median, thresholds wide before strict:

| Field | Flag when (vs group median) |
| --- | --- |
| ISO | differs by ≥2 stops (4×) |
| White balance | differs by >800K |
| TStop | differs by ≥2 stops |
| Focal length | differs by ≥2× |
| Shutter | angle differs by ≥90°, or ratio ≥4× (only when the data has a shutter field) |

- Missing or unparseable values are not flagged; a field with fewer than 3 valid values in the group is not flagged (no way to tell which one jumped); fields absent from the data are explicitly skipped with a note, never fabricated.
- Each anomaly carries JD-ID, clip, filename, scene/shot/take, camera, field, measured value, baseline and a description, exportable as CSV.
- Thresholds are adjustable; defaults are the table above.

## 10. Script-sheet / camera-sheet column names (input side)

The input side never asks anyone to change their headers: columns are recognized by alias, Chinese and English alike, and unrecognized layouts can be mapped manually and saved as a preset. Manual mapping can assign every parser field (not just scene/shot/take/reel/clip/filename — grade, content, notes and camera parameters included); the alias table is a single source of truth shared by inspect and parsing, so inspect never claims a column the parser does not recognize. Core aliases (excerpt; the full table lives in the implementation):

| Field | Recognized headers |
| --- | --- |
| Scene | Scene, Scenes, 场, 景, Scene No. |
| Shot | Shot, 镜, Shot No. |
| Take | Take, 次, 条, Take No. |
| Filename | Filename, File Name, Clip Name, 文件名, 素材号, 硬盘号/文件号 |
| Reel | Reel, Reel Number, 卷号 |
| Clip | Clip, Clip Number, 条号 (note: Clip Name is the filename column, not the clip number) |
| Camera | Camera, Camera Label, Camera ID, 机位 |
| Grade | OK/NG, Label, Rating, Grade, 成绩, 结果 |
| Content | Comment, Content, Description, 内容 |
| Notes | Notes, Note, Remarks, 备注 |
| Lens / focal | Lens, Focal Length (focal length prefers Focal Length; Lens may be a lens type) |
| White balance | White Balance, Color Temp, 色温 |
| Shutter | Shutter Angle, Shutter, 快门 |
| Aperture | T-Stop, T Stop, 光圈 |
| Frame rate | FPS, Frame Rate, 帧率 |

Mis-match guards: `Clip Name` is never the clip number; `Focal Length` is never a grade; a lens type (Prime/Zoom) never poses as focal length; headers containing 镜头 (lens) are never the shot number. The header row is located automatically (title rows skipped), and merged-cell headers can be completed from the row above.

## 11. Conformance and versioning

- A tool claiming compatibility must at least: match the JD-ID test vectors byte for byte; match the merged CSV, OK list and Silverstack import CSV column order and headers byte for byte; follow the grade rule and the verification pass rule; list anomalies instead of staying silent.
- The specification version is independent of the software version. Changing column order, judgment rules or the identity definition requires a specification version bump with a change note; adding optional columns or aliases does not bump the major version.
- Where this specification and the current implementation disagree, the interchange audit marks it; it is one or the other: change the implementation to match the specification, or change the specification to state the current behavior.
