# J-DIT Engine + MCP

The engine loads the parsing/merging functions directly from `workbench/J-DIT_Workbench.html`, the same logic as the GUI — one source of truth. Requires Node.js.

## MCP server (for local AI agents)

```bash
node engine/jdit-mcp-server.js   # stdio, JSON-RPC 2.0
```

4 tools:

| Tool | What it does | Parameters |
|---|---|---|
| `merge_sheets` | Merge the script report with the camera report; returns match statistics and the unmatched list | `script_file`, `camera_file`, `out_file?` (merged CSV) |
| `material_index_export` | Turn Silverstack-exported CSVs (one or more) into a material index XLSX | `csv_files[]`, `out_file` |
| `verify_files` | Check two folders for consistency (small-file copy checks) | `source_dir`, `target_dir`, `mode?` (`hash` size+SHA-256 / `size` size only) |
| `silverstack_export` | After merging, export a metadata import CSV Silverstack understands | `script_file`, `camera_file`, `out_file`, `shooting_date?` |

Input accepts spreadsheet files such as CSV/XLSX only; a PDF/image or a file that parses to 0 rows is an explicit error (handwritten scans must be transcribed to CSV first), never a silently empty result. Original files are read-only; output goes to new files.

Config example (Codex `~/.codex/config.toml`):

```toml
[mcp_servers.j_dit]
command = "node"
args = ["/path/to/J-DIT/engine/jdit-mcp-server.js"]
```

Claude Desktop / Cursor / Qoder / Trae and similar: add a stdio server in the MCP settings, command=node, args as above (adjust the path to where J-DIT actually lives).

## CLI entry point

The same capabilities are available from the command line (51 commands, including sheet inspect/column mapping/OK list, material index accumulation and search, verify scan/hash/MHL, Analyzer, backup/restore):

```bash
./jdit doctor          # self-check
./jdit capabilities    # all commands
./jdit sheets merge --script script.csv --camera camera.csv --out merged.csv
```

See `cli/README.md` and `cli/SKILL.md`. Fixed exit codes: 0 success / 1 business anomaly, list shown to a human / 2 bad parameters / 3 file or format problem / 4 conflict needing a human decision.

## Command-line engine (legacy entry point, kept for compatibility)

```bash
node engine/jdit-engine.js merge --script script.xlsx --camera camera.csv --out merged.csv
```

Prints match statistics and the unmatched list (JSON). Prefer the CLI or MCP for new use.
