#!/usr/bin/env node
// J-DIT 合并引擎：直接加载 Workbench HTML 里的解析/合并逻辑（单一事实源），无界面运行。
// J-DIT merge engine: loads the parsing/merging logic straight from the Workbench HTML (single
// source of truth), runs headless.
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..');
const HTML = path.join(ROOT, 'workbench', 'J-DIT_Workbench.html');
const XLSX = require(path.join(ROOT, 'workbench', 'libs', 'xlsx.full.min.js'));
function loadEngine() {
  const html = fs.readFileSync(HTML, 'utf8');
  const scripts = [...html.matchAll(/<script(?![^>]*src)[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
  const doc = { getElementById: () => ({ style: {}, classList: { add() {}, remove() {} }, addEventListener() {}, appendChild() {}, querySelectorAll: () => [] }), querySelectorAll: () => [], addEventListener() {}, createElement: () => ({ style: {}, classList: { add() {}, remove() {} }, appendChild() {}, click() {}, remove() {} }), body: { appendChild() {} } };
  const code = scripts.join('\n') + '\n;module.exports={parseScriptCSV,parseCameraCSV,parseScriptReportFormat,mergeRecords,miState,parseMaterialCSV,aggregateMiRows,rebuildMiColumnDefs,exportMaterialIndexXLSXFrom,exportOkList,exportDrylabCSV,JDIT_FIELD_ALIASES,JDIT_COLMAP_FIELDS,DRYLAB_RESERVED_COLUMNS,findHeaderRowIndex,findFieldIndex,inferEmptyColumnNames,jdAssetId,ensureRecordAssetId,detectAssetIdConflicts,checkCameraParams,normalizeShootingDate,clipFromAssetName,backfillAssetIds,normalizeClip,setRecords:(s,c)=>{scriptRecords=s;cameraRecords=c;},setDownloadCapture:(f)=>{window.__downloadCapture=f;}};';
  const fn = new Function('module','exports','window','document','localStorage','navigator','alert','confirm','XLSX','console', code);
  const mod = { exports: {} };
  try { fn(mod, mod.exports, { addEventListener() {} }, doc, { getItem: () => null, setItem() {}, removeItem() {} }, {}, () => {}, () => true, XLSX, { log() {}, warn() {}, error() {} }); }
  catch (e) { if (!mod.exports.parseScriptCSV) throw e; }
  return mod.exports;
}
function rowsOf(file) {
  const ext = path.extname(file).toLowerCase();
  if (!['.csv', '.tsv', '.xlsx', '.xls', '.xlsm', '.ods'].includes(ext)) throw new Error('不支持直接读取 ' + (ext || '无扩展名') + ' 文件：' + path.basename(file) + '。场记单/摄影单请先转成 CSV/XLSX（手写扫描 PDF 需先转录），不要把 PDF 当表格传入。 / Cannot read ' + (ext || 'extensionless') + ' files directly: ' + path.basename(file) + '. Convert script/camera sheets to CSV/XLSX first (handwritten scanned PDFs must be transcribed); do not pass a PDF as a table.');
  const wb = XLSX.read(fs.readFileSync(file)); const ws = wb.Sheets[wb.SheetNames[0]];
  const rows = XLSX.utils.sheet_to_json(ws, { header: 1, defval: '' });
  if (!rows.length) throw new Error('文件里没有读到任何行：' + path.basename(file) + ' / No rows read from file: ' + path.basename(file));
  return rows;
}
function requireRecords(records, file, label) { if (!records.length) throw new Error(label + '没有解析出任何记录：' + path.basename(file) + '（检查表头列名/列映射）/ No records parsed from ' + label + ': ' + path.basename(file) + ' (check header names / column mapping)'); return records; }
// 丢弃行报告透传：解析器挂在记录数组上的 droppedRows/skippedRows 进结果清单，
// CLI 据此标退出码异常，不静默。原始文件只读。
// Dropped-row report pass-through: droppedRows/skippedRows attached by the
// parsers enter the result list so the CLI flags exit-code anomalies instead
// of staying silent. Source files stay read-only.
function droppedOf(records, source) {
  return ((records && records.droppedRows) || []).map(d => ({ source, line: d.line, reason: d.reason, detail: d.detail || d.name || '' }));
}
function skippedOf(records, source) {
  return ((records && records.skippedRows) || []).map(d => ({ source, line: d.line, reason: d.reason }));
}
function toCSV(records) {
  const cols = ['status','scene','shot','take','filename','reel','clip','cameraLabel','okNg','comment','notes','lens','iso','tStop','fps','colorTemperature','zoom','mismatchDesc','JD-ID'];
  const esc = v => { v = v === undefined || v === null ? '' : String(v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; };
  const val = (r, c) => c === 'JD-ID' ? (r.jdId || '') : c === 'notes' ? (r.notes || r.scriptNotes || r.cameraNotes || '') : c === 'lens' ? (r.lens || r.lensType || '') : c === 'zoom' ? (r.zoom || r.focalLength || '') : c === 'cameraLabel' ? (r.cameraLabel || r.cameraLetter || (r.filename || '')[0] || '') : r[c];
  return [cols.join(',')].concat(records.map(r => cols.map(c => esc(val(r, c))).join(','))).join('\n') + '\n';
}
function mergeFiles(scriptFile, cameraFile, outFile, colMaps, shootingDate) {
  const eng = loadEngine();
  const script = scriptFile ? requireRecords(eng.parseScriptCSV(rowsOf(scriptFile), colMaps && colMaps.script), scriptFile, '场记单') : [];
  const camera = cameraFile ? requireRecords(eng.parseCameraCSV(rowsOf(cameraFile), colMaps && colMaps.camera), cameraFile, '摄影单') : [];
  eng.setRecords(script, camera);
  const merged = eng.mergeRecords(shootingDate || '');
  const stats = {}; merged.forEach(m => stats[m.status] = (stats[m.status] || 0) + 1);
  if (outFile) fs.writeFileSync(outFile, '\ufeff' + toCSV(merged));
  return { script: script.length, camera: camera.length, merged: merged.length, stats, unmatched: merged.filter(m => m.status && m.status.includes('only')).map(m => ({ status: m.status, scene: m.scene, shot: m.shot, take: m.take, filename: m.filename || m.clip || '', jd_id: m.jdId || '' })), conflicts: eng.detectAssetIdConflicts(merged).map(c => ({ jd_id: c.jdId, desc: c.desc, fields: c.fields })), dropped: [...droppedOf(script, 'script'), ...droppedOf(camera, 'camera')], skipped: [...skippedOf(script, 'script'), ...skippedOf(camera, 'camera')] };
}
if (require.main === module) {
  const args = process.argv.slice(2);
  const get = k => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : null; };
  if (args[0] === 'merge') console.log(JSON.stringify(mergeFiles(get('--script'), get('--camera'), get('--out')), null, 2));
  else console.log('用法 / Usage: node jdit-engine.js merge --script <script-sheet.xlsx> --camera <camera-sheet.csv> --out <merged.csv>');
}
module.exports = { mergeFiles, rowsOf, loadEngine };
const crypto = require('crypto');
async function materialIndex(csvFiles, outXlsx) {
  const eng = loadEngine();
  eng.miState.files = csvFiles.map(f => ({ name: path.basename(f), text: async () => fs.readFileSync(f, 'utf8') }));
  eng.miState.parsedData = [];
  for (const f of eng.miState.files) eng.miState.parsedData.push(await eng.parseMaterialCSV(f));
  eng.miState.rows = []; eng.miState.parsedData.forEach(d => eng.miState.rows.push(...d.rows)); if (!eng.miState.rows.length) throw new Error('Silverstack CSV 没有解析出任何素材行（检查文件是否为 Silverstack 导出 CSV）/ No material rows parsed from the Silverstack CSV (check the file is a Silverstack export CSV)'); eng.rebuildMiColumnDefs();
  eng.miState.aggregated = eng.aggregateMiRows();
  let captured = null;
  eng.setDownloadCapture((bytes, filename) => { captured = { bytes, filename }; });
  eng.exportMaterialIndexXLSXFrom(eng.miState.aggregated, path.basename(outXlsx));
  if (!captured) throw new Error('导出失败：没有生成文件 / Export failed: no file was generated');
  fs.writeFileSync(outXlsx, Buffer.from(captured.bytes));
  return { files: csvFiles.length, clips: eng.miState.rows.length, groups: eng.miState.aggregated.length, conflicts: eng.detectAssetIdConflicts(eng.miState.rows).map(c => ({ jd_id: c.jdId, desc: c.desc, fields: c.fields })), dropped: eng.miState.parsedData.flatMap(d => (d.droppedRows || []).map(x => ({ source: d.fileName, line: x.line, reason: x.reason, detail: x.detail || x.name || '' }))), out: outXlsx };
}
function listFiles(dir, base, out) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name), rel = path.relative(base, p);
    if (e.isDirectory()) listFiles(p, base, out); else if (!e.name.endsWith('.mhl')) out.set(rel, p);
  }
  return out;
}
function hashFile(p) { const h = crypto.createHash('sha256'); h.update(fs.readFileSync(p)); return h.digest('hex'); }
function verifyFiles(srcDir, dstDir, mode) {
  mode = mode || 'hash';
  const src = listFiles(srcDir, srcDir, new Map()), dst = listFiles(dstDir, dstDir, new Map());
  const missing = [], extra = [], sizeDiff = [], hashDiff = []; let ok = 0;
  for (const [rel, p] of src) {
    const q = dst.get(rel);
    if (!q) { missing.push(rel); continue; }
    if (fs.statSync(p).size !== fs.statSync(q).size) { sizeDiff.push(rel); continue; }
    if (mode === 'hash' && hashFile(p) !== hashFile(q)) { hashDiff.push(rel); continue; }
    ok++;
  }
  for (const rel of dst.keys()) if (!src.has(rel)) extra.push(rel);
  const pass = !missing.length && !extra.length && !sizeDiff.length && !hashDiff.length;
  return { pass, mode, level: mode === 'hash' ? '大小 + SHA-256 哈希' : '仅大小', ok, missing, extra, sizeDiff, hashDiff };
}
module.exports.materialIndex = materialIndex;
module.exports.verifyFiles = verifyFiles;
function silverstackExport(scriptFile, cameraFile, outFile, shootingDate, colMaps) {
  const eng = loadEngine();
  const script = requireRecords(eng.parseScriptCSV(rowsOf(scriptFile), colMaps && colMaps.script), scriptFile, '场记单');
  const camera = requireRecords(eng.parseCameraCSV(rowsOf(cameraFile), colMaps && colMaps.camera), cameraFile, '摄影单');
  eng.setRecords(script, camera);
  const merged = eng.mergeRecords(shootingDate || '');
  const cols = ['Name','Scene','Shot','Take','Camera','Label','Comment','Notes','Reel/Tape','Shooting Date'];
  const esc = v => { v = v === undefined || v === null ? '' : String(v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; };
  const lines = [cols.join(',')];
  merged.forEach(m => {
    const name = m.filename || '';
    lines.push([name, m.scene || '', m.shot || '', m.take || '', (m.cameraLabel || name[0] || ''), m.okNg || m.label || '', m.comment || '', m.notes || m.scriptNotes || m.cameraNotes || '', m.reel || name.replace(/C\d+$/i, ''), shootingDate || ''].map(esc).join(','));
  });
  fs.writeFileSync(outFile, '\ufeff' + lines.join('\n') + '\n');
  const stats = {}; merged.forEach(m => stats[m.status] = (stats[m.status] || 0) + 1);
  return { rows: merged.length, stats, unmatched: merged.filter(m => m.status && m.status.includes('only')).map(m => ({ status: m.status, scene: m.scene, shot: m.shot, take: m.take, filename: m.filename || m.clip || '', jd_id: m.jdId || '' })), conflicts: eng.detectAssetIdConflicts(merged).map(c => ({ jd_id: c.jdId, desc: c.desc, fields: c.fields })), dropped: [...droppedOf(script, 'script'), ...droppedOf(camera, 'camera')], skipped: [...skippedOf(script, 'script'), ...skippedOf(camera, 'camera')], out: outFile };
}
module.exports.silverstackExport = silverstackExport;

// ===== CLI 增量（CLI 用；不改变上面 4 个 MCP 工具行为） =====
// CLI additions (for the CLI; do not change the 4 MCP tools above)
// 别名表单一事实源在 Workbench（JDIT_FIELD_ALIASES），inspect 与解析共用，
// 不再在 engine 另维护一份。旧预设字段 lens 归一到 lensType。
// The alias single source of truth lives in the Workbench
// (JDIT_FIELD_ALIASES); inspect and parsing share it, engine keeps no second
// copy. Legacy preset field "lens" normalizes to lensType.
function normalizeColMap(colMap) {
  if (!colMap) return colMap;
  const out = { ...colMap };
  if (out.lensType === undefined && out.lens !== undefined) out.lensType = out.lens;
  delete out.lens;
  return out;
}
function inspectSheet(file, typeHint, colMap) {
  colMap = normalizeColMap(colMap);
  const eng = loadEngine();
  const rows = rowsOf(file);
  const headerIdx = eng.findHeaderRowIndex(rows);
  let header = (rows[headerIdx] || []).map(h => String(h === undefined || h === null ? '' : h).trim());
  while (header.length && !header[header.length - 1]) header.pop();
  header = eng.inferEmptyColumnNames(header, rows.slice(headerIdx + 1));
  const lower = header.map(h => h.toLowerCase());
  let kind = typeHint;
  if (!kind) {
    const camScore = ['lens', 'iso', 'fps', 't stop', 'tstop', '镜头', '光圈'].filter(k => lower.some(h => h.includes(k))).length;
    const scriptScore = ['ok/ng', 'comment', '内容', '成绩', 'framing', '景别'].filter(k => lower.some(h => h.includes(k))).length;
    kind = camScore > scriptScore ? 'camera' : 'script';
  }
  const fields = eng.JDIT_FIELD_ALIASES[kind];
  const recognized = {}, usedIdx = new Set();
  for (const field of eng.JDIT_COLMAP_FIELDS[kind]) {
    let idx = (colMap && colMap[field] !== undefined && colMap[field] !== null) ? colMap[field] : eng.findFieldIndex(header, fields[field]);
    // 摄影 filename 与解析同口径：完整文件名列找不到才用兜底别名
    // Camera filename matches the parser: fallback aliases only when no
    // full filename column exists.
    if (idx < 0 && kind === 'camera' && field === 'filename') idx = eng.findFieldIndex(header, fields.filenameFallback);
    if (idx >= 0 && idx < header.length) { recognized[field] = { index: idx, header: header[idx] }; usedIdx.add(idx); }
  }
  const unrecognized = header.map((h, i) => ({ index: i, header: h })).filter(x => x.header && !usedIdx.has(x.index));
  let scriptCount = 0, cameraCount = 0, parseError = '', droppedRows = [], skippedRows = [];
  try { const recs = eng.parseScriptCSV(rows.map(r => r.slice()), kind === 'script' ? colMap : undefined); scriptCount = recs.length; if (kind === 'script') { droppedRows = recs.droppedRows || []; skippedRows = recs.skippedRows || []; } } catch (e) { parseError = String(e.message || e); }
  try { const recs = eng.parseCameraCSV(rows.map(r => r.slice()), kind === 'camera' ? colMap : undefined); cameraCount = recs.length; if (kind === 'camera') { droppedRows = recs.droppedRows || []; skippedRows = recs.skippedRows || []; } } catch (e) { if (!parseError) parseError = String(e.message || e); }
  const records = kind === 'camera' ? cameraCount : scriptCount;
  const warnings = [];
  if (!recognized.filename) warnings.push('未识别到文件名列（filename）/ Filename column not recognized (filename)');
  if (!recognized.scene) warnings.push('未识别到场号列（scene）/ Scene column not recognized (scene)');
  if (records === 0) warnings.push('按' + (kind === 'camera' ? '摄影单' : '场记单') + '解析出 0 条记录，检查表头/列映射 / Parsed 0 records as ' + kind + '; check header / column mapping');
  if (droppedRows.length) warnings.push('有 ' + droppedRows.length + ' 行没读进来，清单见 dropped_rows / ' + droppedRows.length + ' row(s) were not read in; see dropped_rows');
  return {
    file, format: path.extname(file).toLowerCase().replace('.', ''), kind,
    rows: rows.length, header_row: headerIdx, header, recognized, unrecognized,
    records, parse_counts: { script: scriptCount, camera: cameraCount },
    col_map_applied: colMap || null, dropped_rows: droppedRows, skipped_rows: skippedRows, warnings, parse_error: parseError || null,
  };
}
function captureDownload(eng) {
  const box = { captured: null };
  eng.setDownloadCapture((content, filename) => { box.captured = { content, filename }; });
  return box;
}
async function loadMaterialRows(csvFiles) {
  const eng = loadEngine();
  const rows = [], headers = [], dropped = [];
  for (const f of csvFiles) {
    const parsed = await eng.parseMaterialCSV({ name: path.basename(f), text: async () => fs.readFileSync(f, 'utf8') });
    parsed.headers.forEach(h => { if (!headers.includes(h)) headers.push(h); });
    parsed.rows.forEach(r => rows.push(r));
    (parsed.droppedRows || []).forEach(x => dropped.push({ source: parsed.fileName, line: x.line, reason: x.reason, detail: x.detail || x.name || '' }));
  }
  if (!rows.length) throw new Error('Silverstack CSV 没有解析出任何素材行（检查文件是否为 Silverstack 导出 CSV）/ No material rows parsed from the Silverstack CSV (check the file is a Silverstack export CSV)');
  return { eng, rows, headers, dropped };
}
async function materialRows(csvFiles) {
  const { eng, rows, headers, dropped } = await loadMaterialRows(csvFiles);
  return { files: csvFiles.length, clips: rows.length, headers, rows, dropped, conflicts: eng.detectAssetIdConflicts(rows).map(c => ({ jd_id: c.jdId, desc: c.desc, fields: c.fields })) };
}
function materialExportRows(rows, outXlsx) {
  if (!rows || !rows.length) throw new Error('状态库里没有素材行，先 material append / No material rows in the store; run material append first');
  const eng = loadEngine();
  const skip = new Set(['id', 'jdId', 'fileName', 'date', 'day', 'folder', 'reelName', 'isSound', 'gb']);
  const headers = [];
  rows.forEach(r => Object.keys(r).forEach(k => { if (!skip.has(k) && !k.startsWith('_') && !headers.includes(k)) headers.push(k); }));
  eng.miState.rows = rows;
  eng.miState.parsedData = [{ headers, rows }];
  eng.rebuildMiColumnDefs();
  eng.miState.aggregated = eng.aggregateMiRows();
  const box = captureDownload(eng);
  eng.exportMaterialIndexXLSXFrom(eng.miState.aggregated, path.basename(outXlsx));
  if (!box.captured) throw new Error('导出失败：没有生成文件 / Export failed: no file was generated');
  fs.writeFileSync(outXlsx, Buffer.from(box.captured.content));
  return { clips: rows.length, groups: eng.miState.aggregated.length, out: outXlsx };
}
function countCsvLines(text) {
  return String(text).replace(/^\ufeff/, '').split(/\r?\n/).filter(l => l.trim()).length;
}
async function exportOkListFromCsv(csvFiles, outFile) {
  const { eng, rows, dropped } = await loadMaterialRows(csvFiles);
  eng.miState.rows = rows;
  const box = captureDownload(eng);
  eng.exportOkList();
  if (!box.captured) throw new Error('没有找到 Label/Tags 为 OK/KP/KEEP 的条目，未生成 OK 清单 / No items with Label/Tags OK/KP/KEEP found; OK list not generated');
  fs.writeFileSync(outFile, box.captured.content);
  return { rows: countCsvLines(box.captured.content) - 1, source_rows: rows.length, dropped, conflicts: eng.detectAssetIdConflicts(rows).map(c => ({ jd_id: c.jdId, desc: c.desc, fields: c.fields })), out: outFile, suggested_name: box.captured.filename };
}
function mergedRecordsFromCsv(file) {
  const rows = rowsOf(file);
  if (rows.length < 2) throw new Error('合并 CSV 没有数据行：' + path.basename(file) + ' / Merged CSV has no data rows: ' + path.basename(file));
  const header = rows[0].map(h => String(h || '').trim());
  const need = ['status', 'scene', 'shot', 'take', 'filename'];
  const missing = need.filter(c => !header.includes(c));
  if (missing.length) throw new Error('不是 jdit sheets merge 的合并 CSV，缺列：' + missing.join(', ') + ' / Not a merged CSV from jdit sheets merge; missing columns: ' + missing.join(', '));
  return rows.slice(1).filter(r => r.some(c => String(c || '').trim())).map(r => {
    const o = {}; header.forEach((h, i) => { o[h] = r[i] === undefined ? '' : String(r[i]); }); return o;
  });
}
function exportOkListFromMerged(mergedFile, outFile) {
  const eng = loadEngine();
  const merged = mergedRecordsFromCsv(mergedFile);
  eng.miState.rows = merged.map(r => ({
    jdId: r['JD-ID'] || r.jdId || eng.jdAssetId('', r.reel || '', eng.clipFromAssetName(r.filename || '', r.reel || '')) || undefined,
    _idProvisional: (r['JD-ID'] || r.jdId) ? undefined : true,
    isSound: false, folder: '', day: '', reelName: r.reel || '',
    Name: r.filename || '', Scene: r.scene || '', Shot: r.shot || '', Take: r.take || '',
    Camera: r.cameraLabel || '', Label: r.okNg || '', Tags: r.tags || '',
    'TC Start': r.cameraStart || '', Duration: r.duration || '', Comment: r.comment || '',
  }));
  const box = captureDownload(eng);
  eng.exportOkList();
  if (!box.captured) throw new Error('合并结果里没有 OK/KP/KEEP 条目，未生成 OK 清单 / No OK/KP/KEEP items in the merged result; OK list not generated');
  fs.writeFileSync(outFile, box.captured.content);
  return { rows: countCsvLines(box.captured.content) - 1, source_rows: merged.length, conflicts: eng.detectAssetIdConflicts(eng.miState.rows).map(c => ({ jd_id: c.jdId, desc: c.desc, fields: c.fields })), out: outFile, suggested_name: box.captured.filename };
}
function exportDrylabFromMerged(mergedFile, outFile, includeScript, includeCamera) {
  const eng = loadEngine();
  const merged = mergedRecordsFromCsv(mergedFile);
  if (!merged.length) throw new Error('合并 CSV 没有数据行，未生成 Drylab CSV / Merged CSV has no data rows; Drylab CSV not generated');
  const records = merged.map(r => ({
    cameraLetter: r.cameraLabel || '', cameraName: r.cameraName || '',
    cameraStart: r.cameraStart || '', actionStart: r.actionStart || '', actionEnd: r.actionEnd || '',
    filename: r.filename || '', reel: r.reel || '', lensType: r.lens || '', filters: r.filters || '',
    colorTemperature: r.colorTemperature || '', iso: r.iso || '', tStop: r.tStop || '',
    scene: r.scene || '', shot: r.shot || '', take: r.take || '',
    okNg: r.okNg || '', tags: r.tags || '', shotNotes: r.shotNotes || '',
    cameraNotes: r.notes || '', comment: r.comment || '', manufacture: r.manufacture || '',
  }));
  const box = captureDownload(eng);
  const dry = eng.exportDrylabCSV(records, path.basename(outFile), includeScript !== false, includeCamera !== false);
  if (!box.captured) throw new Error('Drylab 导出失败：没有生成文件 / Drylab export failed: no file was generated');
  fs.writeFileSync(outFile, box.captured.content);
  return { rows: records.length, reserved_columns: (dry && dry.reservedColumns) || eng.DRYLAB_RESERVED_COLUMNS, out: outFile };
}
module.exports.inspectSheet = inspectSheet;
module.exports.materialRows = materialRows;
module.exports.materialExportRows = materialExportRows;
module.exports.exportOkListFromCsv = exportOkListFromCsv;
module.exports.exportOkListFromMerged = exportOkListFromMerged;
module.exports.exportDrylabFromMerged = exportDrylabFromMerged;

function checkParamsFromMerged(mergedFile, thresholds) {
  const eng = loadEngine();
  const merged = mergedRecordsFromCsv(mergedFile);
  if (!merged.length) throw new Error('合并 CSV 没有数据行 / Merged CSV has no data rows');
  const records = merged.map(r => ({
    jdId: r['JD-ID'] || r.jdId || '', clip: r.clip || '', filename: r.filename || '',
    scene: r.scene || '', shot: r.shot || '', take: r.take || '', reel: r.reel || '',
    cameraLetter: r.cameraLabel || r.cameraLetter || '',
    iso: r.iso || '', tStop: r.tStop || '', colorTemperature: r.colorTemperature || '',
    zoom: r.zoom || r.focalLength || '', shutter: r.shutter || r.shutterAngle || '',
  }));
  return eng.checkCameraParams(records, thresholds || undefined);
}
module.exports.checkParamsFromMerged = checkParamsFromMerged;
