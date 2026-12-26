# J-DIT重命名 v1 optimization — internal interface contract (set by the lead; no unilateral changes)

Goal: **user-visible features and interface layout stay completely unchanged**; only stability hazards are fixed and interaction details polished.

## 1. Files and roles

| Path | Owner | Notes |
|---|---|---|
| `J-DIT重命名.py` | lead | Sole entry point, single-file app; must remain directly runnable via `python3 J-DIT重命名.py` |
| `original/批量重命名.v0.py` | read-only | The user's original version, the behavioral baseline |
| `tests/**` | verifier | Differential tests + regression tests |
| `J-DIT重命名.spec`, `scripts/**` | packager | Packaging config and build scripts |
| `dist/**`, `build/**` | packager | Build artifacts |
| `reports/**` | reviewer | Baseline behavior inventory and review reports |

Nobody modifies files outside their own scope. **The original project directory on the desktop is read-only for this session**; the lead syncs it at the end (with the user's authorization). Do not attempt to write there.

## 2. External behavior that must not change

1. Window title 「J-DIT重命名」, initial size 760x680, Apple-design-style interface (grouped cards, glass capsule buttons).
2. Rule semantics (character-for-character identical to v0's `_generate_new_name`):
   - Prefix/suffix/insert text/replace text/position replace: text is always `.strip()`-ed first; empty string means disabled.
   - `{n}` is replaced by the current counter only when "enable counter" is checked **and** the corresponding "apply counter" is checked. (In v0 the master switch only greyed out the checkboxes and took no part in the `{n}` decision, so unchecking it left preview numbers unchanged; the user reported this as a defect on 2026-10-25 19:46, and from v1.1.1 it is a real master switch — see §6-27.)
   - Insert: take the first `name.find(insert_target)`; "before" inserts ahead of that spot, "after" inserts behind it.
   - Replace: `str.replace` replaces all; empty `replace_new` means delete.
   - Position replace: `pos_start`/`pos_end` parsed with `int()`, `ps = start-1, pe = end`; when `pe > ps` delete `[ps, pe)`, otherwise insert at `ps`; on parse failure the whole rule is skipped (v0's `except ValueError: pass`).
   - The first parameter is the full filename **including extension**; `os.path.splitext` splits it and the extension is always appended back at the end.
   - The counter starts at "start number" and **increments by 1 per file processed, including files whose name did not change**.
3. Preview table with two columns 「原文件名 / 新文件名」(original filename / new filename), conflicts marked in red (tag name `conflict`, foreground `#ff3b30`).
4. Import: macOS native NSOpenPanel, multi-select files and folders; inside a folder, regular files are taken in `sorted(os.listdir)` order.
5. Undo: LIFO stack, at most 50 batches, ⌘Z.
6. Bottom buttons: 「执行重命名」(execute rename), 「撤销上一步 (⌘Z)」(undo last step).
7. Shortcuts: ⌘Q quit, ⌘M/⌘H minimize.

## 3. New internal structure in v1 (pure logic, importable without a GUI)

Importing the module **must not create a Tk root window**; the GUI is built only in `main()`. Tests use the interfaces below via `import J-DIT重命名` (the filename contains a hyphen, so in practice it is loaded with importlib).

```python
from dataclasses import dataclass

@dataclass(frozen=True)
class NamingRule:
    prefix: str = ""
    suffix: str = ""
    insert_text: str = ""
    insert_target: str = ""
    insert_after: bool = False          # False=before, True=after
    replace_old: str = ""
    replace_new: str = ""
    pos_start: str = "1"
    pos_end: str = "1"
    pos_text: str = ""
    count_prefix: bool = False
    count_suffix: bool = False
    count_insert: bool = False
    count_replace: bool = False
    count_pos: bool = False

def generate_new_name(filename: str, counter: int, rule: NamingRule) -> str: ...

def parse_counter(raw: str) -> int:
    """v0 was int(raw.strip() or '1'); illegal input raised ValueError in v0.
    v1 illegal/empty -> 1, never raises."""

def validate_target_name(name: str) -> str | None:
    """Returns a Chinese error description or None. Forbids '/', NUL, ':' (HFS compatibility)."""

@dataclass(frozen=True)
class FileEntry:
    directory: str      # absolute directory
    name: str           # filename

@dataclass(frozen=True)
class PlannedRename:
    src: str            # absolute old path
    dst: str            # absolute new path
    src_name: str
    dst_name: str

@dataclass(frozen=True)
class Conflict:
    entry: FileEntry
    new_name: str
    reason: str         # "dup_target" | "exists_on_disk" | "invalid_name"

def generate_preview(entries, rule, count_start) -> list[tuple[str, str, str | None]]
    """Returns [(old_name, new_name, conflict_reason_or_None)], length == len(entries)."""

def plan_renames(entries, rule, count_start) -> tuple[list[PlannedRename], list[Conflict]]
    """Plan all renames; unchanged files do not enter PlannedRename."""

def execute_renames(planned) -> list[tuple[str, str]]
    """Two-phase execution: all src->temp names first, then temp->dst.
    Any step failing rolls back everything already renamed (restoring
    original names) and raises RenameError.
    Returns the completed [(old_abs, new_abs)] for the undo stack."""
```

## 4. "Deliberate behavior improvements" over v0 (not counted as feature changes in review)

| # | v0 behavior | v1 behavior | Kind |
|---|---|---|---|
| 1 | `a.txt`→`A.txt` wrongly rejected as "file already exists" | Allowed (two-phase temp names); a genuinely different same-name file on disk is still rejected | Bug fix |
| 2 | Batch rename failing midway left earlier files renamed and off the undo stack | Full rollback, error reported, no half-finished state | Bug fix |
| 3 | Non-numeric "start number" → preview silently dead (exception went to invisible stderr) | Treated as 1, status bar shows a hint | Bug fix |
| 4 | Target name containing `/` or `:` → exception aborted execution | Validated up front, error reported in Chinese | Bug fix |
| 5 | Duplicate target names within a batch were guaranteed to corrupt first, error later | All detected before execution; conflict list as complete as possible (cap in §6-26); not one file changed | Bug fix |
| 6 | Importing multiple directories at once used a single `base_dir`, possibly renaming the wrong files | Each file records its own directory and is renamed inside it | Bug fix |
| 7 | Every keystroke did a full delete+insert of the preview; scroll position jumped to the top | 80ms debounce; in-place update when row count is unchanged, preserving scroll/selection | UX |
| 8 | Preview fixed at 300 rows with no indication | Still at most 300 rows, but the status bar notes "previewing first 300 of N"; conflict statistics cover all files | UX |
| 9 | ~~Fixed 325 column width, whitespace when the window grows~~ (**premise was wrong**: measured v0 ttk.Treeview columns already split the window evenly and manual column dragging works) | Keep ttk's native stretch behavior; v1 only makes the Canvas divider follow the first column's right edge, pixel-identical to v0 (the first-seen build explicitly set column widths, putting the divider 2px left and resetting drags; reverted) | UX |
| 10 | Title font hard-coded "SF Pro Text"; bold lost when missing | Copy TkDefaultFont and bold it; stable across machines | UX |
| 11 | No minimum window size | `minsize(680, 560)` | UX |
| 12 | Undo silently skipped missing targets | Reports "restored X, skipped Y" | UX |
| 13 | Status bar only showed "imported N files" | Adds conflict count / preview truncation / invalid start-number hints | UX |
| 14 | NSOpenPanel ran on a worker thread (AppKit is not thread-safe) | Panel runModal on the main thread; directory scanning on a background thread | Stability |
| 15 | No shortcuts beyond ⌘Z/⌘Q/⌘M | Adds ⌘O import, ⌘R execute, Esc no-op | UX |

## 5. Acceptance commands

```bash
/opt/homebrew/bin/python3.14 -m pytest tests -q   # or the unittest entry point bundled in tests
/Library/Frameworks/Python.framework/Versions/3.10/bin/python3 tests/run_all.py
```
(Tests must run **without GUI interaction**; creating a hidden Tk root window for widget-level smoke tests is allowed, destroyed afterwards.)

## 6. v1 final implementation supplement (landed by the lead, 2026-10-25)

Source: `J-DIT重命名.py` (single file; importing it does **not** create a Tk root window). The filename contains Chinese characters; tests load it with `importlib.util.spec_from_file_location("bnr", ".../J-DIT重命名.py")`.

Symbols additionally public beyond section 3:

```python
MAX_PREVIEW_ROWS = 300
MAX_UNDO_BATCHES = 50
PREVIEW_DEBOUNCE_MS = 80
TEMP_PREFIX = ".~bnr_tmp_"
CONFLICT_TAG = "conflict"
CONFLICT_COLOR = "#ff3b30"

def counter_is_valid(raw: str) -> bool        # empty = valid (equivalent to 1)
def create_app(root=None) -> App              # pass None to create tk.Tk() itself
class RenameError(Exception): rollback_errors: list[str]

def _is_case_insensitive(directory: str) -> bool   # read-only probe, cached
```

Key `App` attributes: `root`, `files`, `last_preview`, `preview_tree`, `status_var`, `prefix_var`/`suffix_var`/`insert_txt_var`/`insert_target_var`/`insert_pos_option_var`/`rep_old_var`/`rep_new_var`/`pos_start_var`/`pos_end_var`/`pos_txt_var`/`count_start_var`/`enable_count_var`/`count_prefix_var`/`count_suffix_var`/`count_insert_var`/`count_rep_var`/`count_pos_var`; methods: `_refresh_preview()`, `_rule()`, `do_rename()`, `do_undo()`, `clear_files()`, `import_target()`, `close()`.

Beyond contract section 4, v1 also did the following (likewise "deliberate improvements"):

| # | Improvement |
|---|---|
| 16 | Uncaught exceptions in Tk callbacks are no longer silent: written to stderr (skipped automatically when `sys.stderr is None` in a `console=False` .app, so it no longer crashes itself doing so) + a "program error" dialog (v0 gave no indication at all inside the .app) |
| 17 | Preview red-conflict judgement and pre-execution validation unified into one rule set: `dup_target` / `exists_on_disk` / `invalid_name`; conflict statistics cover **all** files, not just the first 300 rows |
| 18 | The same file selected repeatedly in one import is de-duplicated automatically (in v0 it appeared repeatedly and conflicted with itself) |
| 19 | `execute_renames` re-validates before executing that sources exist and targets are unoccupied (files may have been changed externally after the preview) |
| 20 | Case sensitivity probed read-only via "case-flipped path + samefile" and cached, writing no probe files; only ASCII letters are flipped (avoiding length changes like ß→SS), preferring a real file in the directory for the probe |
| 21 | **Undo also restores in two phases**: once the executor supports chained/swap renames, single-step undo would overwrite each other and silently lose data; v1 undo "moves existing new names to temp names first, then lands them back on the old names", rolling back fully on failure and keeping the undo stack for retry |
| 22 | If the old path is occupied by an external file at undo time: refuse to overwrite, report honestly, keep the undo stack (v0 silently overwrote) |
| 23 | Rollback and undo wording describes the result honestly: no more misleading "all changes rolled back"; failures list the files not restored |
| 24 | Import directories normalized with `realpath`: different spellings such as `/var` vs `/private/var` and symlinked directories land in the same group, no longer bypassing duplicate detection |
| 25 | Target-existence checks use `lexists` (covers broken symlinks); `execute_renames` catches `ValueError` (e.g. NUL in a filename) and rolls back, leaving no temp files |
| 26 | Status bar shows "reading files…" during import scanning; the conflict list shows at most 20 entries with the remaining count noted |
| 27 | **User-feedback fix (2026-10-25 19:46)**: "enable counter" became a real master switch. Unchecking it immediately restores `{n}` to a literal (equivalent to every "apply counter" unchecked); re-checking restores numbering immediately; the "invalid start number" status-bar hint also appears only while the counter is enabled. The pure function `generate_new_name` keeps its rule unchanged (there is no enable field in `NamingRule`; differential tests still align character-for-character with v0); gating happens only when the GUI snapshots the rule |
| 28 | ~~User-feedback fix (2026-10-25 19:57): none of the 6 checkboxes is ever disabled~~ **Superseded by #29** (the user explicitly asked at 20:09 to keep v0's greying interaction) |
| 29 | **User-feedback fix (2026-10-25 20:09, final interaction)**: v0 semantics restored — with "enable counter" off, the 5 "apply counter" boxes below are **greyed out and uncheckable**; with it on, the 5 can be checked in any combination. To fix "clicks not taking effect in real time": on a checkbox click the main thread only snapshots the rule, and **preview computation moves to a background thread**, rendered back through a **thread-safe queue + 20ms main-thread polling** (measured: click handling took 0.00ms in a 5000-file directory, vs about 50ms for the old synchronous refresh); rapid clicks drop stale results via `_preview_seq`. Also fixed along the way: "a worker thread calling `root.after()` directly outside the mainloop raised `RuntimeError`, silently swallowed" |

Known, deliberately kept v0 behaviors: the counter increments for unchanged files too; `{n}` is governed only by each row's "apply counter"; invalid position-replace parameters skip the whole rule; the undo stack is not cleared on re-import (paths are absolute, so old directories still roll back correctly).
