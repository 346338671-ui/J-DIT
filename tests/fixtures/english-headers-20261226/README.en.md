# English-header synthetic samples (2026-12-26)

Fully fictional data, not any production's real paperwork. Verifies that
English-header script reports, camera reports and Silverstack exports parse
and merge through the same parser (bilingual batch 6).

## Inputs
- `01-script-report-synthetic.csv`: English script-report headers (Scene No. /
  Shot No. / Take No. / File Name / Camera / Rating / Shot Size / Int/Ext /
  Description / Remarks), 3 rows with OK/NG/KEEP.
- `02-camera-report-synthetic.csv`: English camera-report headers (Clip Name /
  Camera ID / Lens / Focal Length / T-Stop / Frame Rate / White Balance /
  Shutter Angle, etc.), 3 rows. By design C001/C002 exist on both sides and
  match; C003 is script-only; C004 is camera-only.
- `03-silverstack-export-synthetic.csv`: Silverstack English export columns,
  2 mov rows plus 1 wav sound row, with Label / TC Start / Duration /
  Shooting Day, etc.

## Rerun
`python3 -m unittest tests.test_english_headers -v` (project root), or
`./jdit sheets merge --script <01> --camera <02> --out <merged.csv> --date 2026-12-26`
(unmatched rows exist, so exit code 1 is expected).
