#!/usr/bin/env node
// J-DIT CLI ↔ engine 桥：stdin 读 JSON {op, args}，stdout 输出 JSON。
// 不修改 engine 本身，只调用 engine/jdit-engine.js 导出的函数。
// J-DIT CLI <-> engine bridge: read JSON {op, args} on stdin, write JSON on stdout. Does not
// modify the engine; only calls functions exported by engine/jdit-engine.js.
const path = require('path');
const engine = require(path.join(__dirname, '..', 'engine', 'jdit-engine.js'));

const fs = require('fs');
function reportXlsx(rows, out, sheet) {
  const XLSX = require(path.join(__dirname, '..', 'workbench', 'libs', 'xlsx.full.min.js'));
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(rows), sheet || 'report');
  fs.writeFileSync(out, Buffer.from(XLSX.write(wb, { type: 'buffer', bookType: 'xlsx' })));
  return { rows: rows.length - 1, out };
}

async function main() {
  let input = '';
  process.stdin.setEncoding('utf8');
  for await (const chunk of process.stdin) input += chunk;
  let req;
  try {
    req = JSON.parse(input || '{}');
  } catch (e) {
    process.stdout.write(JSON.stringify({ ok: false, error: 'bridge 输入不是合法 JSON / bridge input is not valid JSON: ' + e.message }) + '\n');
    return;
  }
  const { op, args } = req;
  const a = args || {};
  try {
    let result;
    if (op === 'merge') result = engine.mergeFiles(a.script, a.camera, a.out, a.colMaps || undefined, a.date || undefined);
    else if (op === 'silverstack') result = engine.silverstackExport(a.script, a.camera, a.out, a.date || undefined, a.colMaps || undefined);
    else if (op === 'inspect') result = engine.inspectSheet(a.file, a.type || undefined, a.colMap || undefined);
    else if (op === 'ok-list-csv') result = await engine.exportOkListFromCsv(a.csv, a.out);
    else if (op === 'ok-list-merged') result = engine.exportOkListFromMerged(a.merged, a.out);
    else if (op === 'check-params') result = engine.checkParamsFromMerged(a.merged, a.thresholds || undefined);
    else if (op === 'drylab') result = engine.exportDrylabFromMerged(a.merged, a.out, a.includeScript, a.includeCamera);
    else if (op === 'material-rows') result = await engine.materialRows(a.csv);
    else if (op === 'material-export-rows') result = engine.materialExportRows(a.rows, a.out);
    else if (op === 'report-xlsx') result = reportXlsx(a.rows, a.out, a.sheet);
    else if (op === 'material') result = await engine.materialIndex(a.csv, a.out);
    else if (op === 'verify') result = engine.verifyFiles(a.source, a.target, a.mode || 'hash');
    else throw new Error('未知 op / unknown op: ' + op);
    process.stdout.write(JSON.stringify({ ok: true, result }) + '\n');
  } catch (e) {
    process.stdout.write(JSON.stringify({ ok: false, error: String((e && e.message) || e) }) + '\n');
  }
}

main();
