# Contributing to J-DIT

J-DIT is a film-set DIT tool maintained by one person. Feedback and improvements are welcome, but no response time is promised.

## Filing an issue

Please state: which module (Workbench / CLI / Analyzer / rename), your operating system, the input file format (column names of the script report / camera report are enough — **never upload real production material, script reports or camera reports; reproduce with desensitized or synthetic data**), the expected result and the actual result.

## Especially welcome

- **Report-format adapters for other productions**: column names, column order and grade spellings (OK / KP / KEEP / NG and combinations) vary a lot between productions. Adapters with synthetic fixtures and a column-mapping note are the easiest to merge.
- Compatibility feedback on Silverstack / DaVinci Resolve export formats.
- Interoperability checks between ASC MHL verification and other tools.

## Sending a PR

1. Run the tests first: `python3 -m unittest discover -s tests -v` (the rename tool's tests run separately under `J-DIT重命名/tests/`).
2. If behavior changes, update `CHANGELOG.md` and run `python3 tools/sync-changelog.py` to inject the changelog into the Workbench interface.
3. Tests use synthetic fixtures only; never commit real shooting data (`.gitignore` already blocks `tests/fixtures/real-*/`).
4. Keep the rules consistent: grade judgement, verification judgement and export formats follow one rule set across the GUI, the CLI and MCP. Change one place, check the other two.
