# J-DIT Sync Process (fixed rules)

Three places: the source repo (Mac `~/Desktop/J-DIT` and the working copy `workspace/projects/J-DIT`, two copies of the same source), the clean repo `workspace/projects/J-DIT-public/`, and the public repo on GitHub, `346338671-ui/J-DIT`.

## When one side changes, sync the other

1. **Features first, docs protected from overwrite**: feature changes flow from the source repo to the public repo. Documentation changes made on the public side (README.en.md, demo images, the English entry point in the Chinese README, etc.) are pulled back to the source repo and the Mac first, then merged with new feature notes. Never overwrite the other side's newer changes wholesale; merge conflicts file by file.
2. **Whitelist**: sync only the workbench/cli/engine/analyzer/lua/tools source, the jdit entry point, tests and synthetic fixtures, publishable docs (README.md, README.en.md, CHANGELOG.md, CONTRIBUTING.md, LICENSE, cli/README, cli/SKILL, engine/README, docs/CLI command design, docs/sync process, docs/future system blueprint, docs/UI guidelines, docs/images demo images, and the English edition of every public document, `*.en.md` / `*.en.txt`), and the J-DIT重命名 source and tests.
3. **Never into the public repo**: real fixtures `tests/fixtures/real-*/`, 备份/ (backups), .bak files, packaged app/build/dist/__pycache__, handover notes, agent work instructions, audit and development records, workbench-v2.4-fix. The old repo's Git history contains real fixtures and must never be pushed public; public updates go through the clean repo only.
4. **Desensitization check (mandatory before pushing; zero hits or no push)**: search the whole repo for real fixture filenames and reel numbers, personal absolute paths, hard-coded secret assignments, and the old name. On a hit, change only the public copy (placeholder/generic value), never the source repo.
5. **Binaries**: the connector pushes UTF-8 text only; binaries such as icns, xlsx and demo png files are omitted or uploaded via the browser, and noted in the README.
6. **CHANGELOG**: update the source repo's CHANGELOG.md first and run `tools/sync-changelog.py` to inject it into the HTML; the public CHANGELOG matches the source.
7. **Tests**: run the full test suite in the public repo (synthetic fixtures). Tests that need real fixtures are skipped or covered synthetically; never copy real fixtures in to make up numbers.
8. **Push and read back**: after committing in the clean repo locally, push with the GitHub connector's push-files, then read back the remote recursively and verify the file list matches local. Write the sync record to `.muse-github-snapshot-sync.json` next to the clean repo.
9. **Mac sync**: sync source changes to the Mac desktop copy, backups go in the desktop copy's `备份/<date-task>/` subfolder, read back and verify byte counts. If a backend change needs the Workbench repackaged, say so explicitly.
10. **Git rules**: never commit the source repo unprompted; wait for Jamie's instruction. The clean repo may be committed.
11. **Bilingual rules (2026-12-26, Jamie's decision: the public repo is fully Chinese/English)**:
    - New or changed public documents ship in both languages in the same batch; never change only one side.
    - English files sit next to the Chinese ones, English name + `.en` suffix (e.g. `lua/Silverstack安装说明.md` → `lua/Silverstack-Install.en.md`, `cli/README.md` → `cli/README.en.md`). Heading levels match between the two editions; register new document pairs in the `tests/test_bilingual.py` mapping table before delivery.
    - New CLI commands must carry a non-empty `description_en`; without one they do not merge.
    - New interface strings go into the i18n dictionary in both languages; no hard-coded single-language strings. UI language is Chinese/English only (Chinese by default), no bilingual tier (removed 2026-12-26).
    - When a code comment changes in Chinese, change the English with it; bilingual comments stay in sync.
    - The CHANGELOG is written in both languages (`CHANGELOG.md` + `CHANGELOG.en.md`) and both editions are injected into the Workbench.
