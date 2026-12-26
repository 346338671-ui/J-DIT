# J-DIT重命名 v1 test suite

Standard-library **unittest** only (pytest is not installed). Target interpreter is the packaging/runtime environment:

```bash
/Library/Frameworks/Python.framework/Versions/3.10/bin/python3 tests/run_all.py
```

Also supported: `python3 run_all.py` inside `tests/`, and running selected modules only:

```bash
.../python3 tests/run_all.py test_diff_naming test_gui_smoke
```

- Exit code: `0` = no FAIL/ERROR (SKIP allowed, prominently flagged in the summary); `1` = failures present.
- The summary includes per-module PASS/FAIL/ERROR/SKIP counts, pass rate, failing case ids, and skip reasons.
- GUI cases use a hidden `tk.Tk()` + `create_app(root)` and end with `close()/destroy()`; async cases carry a `root.after` timeout fallback so the main process never hangs.

## Files and responsibilities

| File | Contents |
|---|---|
| `_support.py` | v0 reference (single-function AST extraction), Stub variables, canonical case → v0 kwargs / v1 NamingRule adapters, v1 loading and static import-contract checks, failure-message formatting |
| `test_v0_snapshot.py` | v0 reference behavior snapshot (independent of v1): pins v0 quirks — strip, `int()` silently skipping, `{n}` looking only at "apply counter", etc. — with hand-derived expected values, so the differential baseline is trustworthy |
| `test_diff_naming.py` | v0 vs v1 large-scale differential fuzz: **8320 cases** compared character by character (33 hand-written rules × 21 filenames × 2 counters = 1386; 6000 random; 934 focused on position/extension/counter switches/multi-file counter sequences); on failure prints the full rule + filename + counter + both results. Also a self-check case: "deliberately break v1 → the comparison must catch it" |
| `test_01_contract.py` | Importing the module creates no Tk root window (verified in a separate subprocess), section 3/6 symbols and fields, constants, `create_app(root)` |
| `test_regressions.py` | This round's reviewer must-fix regressions: 3 updated existing assertions (realpath import normalization, two-phase rollback no longer asserting rename call counts, honest rollback wording) + 10 new BUG-1~BUG-9 focused cases (A chained undo, B swap undo, C swap + partial rollback failure without data loss, D stderr=None, E undo with old path occupied, F realpath same-group name clash, G broken-symlink lexists, H NUL target ValueError rollback, I conflict list capped at 20, J `_flip_ascii_case` flips ASCII only); includes the P3 race regression `ClearDuringImportRaceTest` (clear during scan → stale result not rendered back; no clear → renders normally; hidden Tk root). Logic-layer assertions for contract section 4 #1-#6, #18-#20: case-only rename, two-phase rollback (3 failure injection points / swap / chain), invalid start counter, illegal characters, same-batch duplicate pre-check, multiple directories, case-sensitivity probing, import de-duplication, pre-execution re-validation |
| `test_gui_smoke.py` | v1.1.3 async-preview regressions (contract §6-29): `test_checkbox_click_handler_is_fast` (3000 files, invoke <10ms, no synchronous computation), `test_async_result_lands_and_drops_stale` (rapid clicks render only the last, seq monotonic), `test_post_to_ui_uses_queue_not_tk` (enqueue only, main thread consumes and keeps polling), `test_worker_does_not_touch_tk` (snapshot/render on main thread, delivery from worker), plus the async rework of greying interaction/hints/debounce; v1.1.2 checkbox-response regressions (contract §6-28): `test_count_checkboxes_never_disabled` (never disabled at startup/on/off), `test_enable_count_toggle_updates_preview_immediately` (synchronous refresh after a real widget invoke), `test_per_rule_checkbox_click_always_responds` (with the master switch off, each of the 5 apply-counter boxes flips + hints on every click), `test_master_switch_hint_lifecycle`, `test_text_input_still_debounced` (debounce kept for text fields only); v1.1.1 master-switch regressions (contract §6-27): `test_enable_count_is_master_switch`, `test_invalid_start_counter_hint_in_status` (both on/off directions), `test_enable_count_toggle_updates_preview_immediately` (real widget invoke + debounce tick + the 5 apply-counter boxes greying in sync); plus the pure-logic-unchanged case `MasterSwitchPureLayerTest`. Contract section 2 interface-must-not-change + section 4 #7-#15: debounce merging, in-place update, scroll restoration, 300-row truncation with full conflict statistics, adaptive column widths, title font, minsize, undo reporting/LIFO/50 cap, status-bar wording, panel on main thread + background scan, shortcuts, Tk callback exception fallback |

## Key design points

1. **Never import v0**: `original/批量重命名.v0.py` creates a Tk root window and calls `mainloop()` at top level. `_support.v0_generate_function()` uses `ast.parse` to extract only the `_generate_new_name` definition, then `compile/exec`; variable objects are replaced by `StubVar`, which provides only `.get()`.
2. **Loading v1**: `importlib.util.spec_from_file_location` (the filename contains Chinese characters). A static check runs before loading: still the v0 baseline → whole class SKIP (with a note to wait for v1); syntax error / top-level Tk creation / missing symbol → FAIL with the reason.
3. **Failure message = minimal reproduction**: a differential mismatch prints the full canonical case, filename, counter, v0 expectation and v1 actual.

## Known limits

- NSOpenPanel's **real dialog** cannot be clicked unattended; section 4 #14 is asserted behaviorally as "`_pick_paths` is called on the main thread + directory scanning completes on a background thread and renders back".
- "Column widths adapt to the window" needs a real window size; windowless environments SKIP (measurable on this machine).
- The undo stack has no module-level API by contract; cases assert LIFO and the 50-batch cap through `App._push_undo/do_undo/_undo_stack`.

## Current status

Against `J-DIT重命名.py` (v1.1.3 final, sha256 `5145881b…cd0de3`): **all 116 cases pass, 0 failures, 0 skips** (including 2 P3 race cases + 10 reviewer must-fix focused cases + 9 counter-interaction/async-preview cases).
