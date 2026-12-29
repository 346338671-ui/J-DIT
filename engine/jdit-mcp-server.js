#!/usr/bin/env node
// J-DIT MCP server（stdio, JSON-RPC 2.0）：供本机 AI agent 调用合并引擎。
// J-DIT MCP server (stdio, JSON-RPC 2.0): lets local AI agents call the merge engine.
const readline = require('readline');
const { mergeFiles, materialIndex, verifyFiles, silverstackExport } = require('./jdit-engine.js');

const TOOLS = [{
  name: 'merge_sheets',
  description: '合并场记单与摄影场记单（CSV/XLSX），输出合并 CSV（末尾 JD-ID 列）并返回匹配统计、未匹配、ID 冲突与没读进来的行清单（dropped，行号/原因）。 / Merge the script sheet and camera sheet (CSV/XLSX), write the merged CSV (JD-ID column last) and return match statistics plus unmatched, ID-conflict and dropped-row (line/reason) lists.',
  inputSchema: { type: 'object', properties: {
    script_file: { type: 'string', description: '场记单文件绝对路径 / Absolute path of the script sheet file' },
    camera_file: { type: 'string', description: '摄影场记单文件绝对路径 / Absolute path of the camera sheet file' },
    out_file: { type: 'string', description: '合并结果 CSV 输出路径（可选）/ Merged CSV output path (optional)' },
    shooting_date: { type: 'string', description: '拍摄日期 YYYY-MM-DD（可选，JD-ID 身份的一部分）/ Shooting date YYYY-MM-DD (optional, part of the JD-ID identity)' }
  }, required: ['script_file', 'camera_file'] }
}, {
  name: 'material_index_export',
  description: '把 Silverstack 导出的 CSV（可多份）整理导出为素材检索表 XLSX（成品格式）；非素材行/拆不出卷号的行进 dropped 清单（行号/原因），不静默丢弃。 / Turn Silverstack-exported CSVs (one or more) into a material index XLSX (finished format); non-media rows and rows with no derivable reel go to the dropped list (line/reason), never silently discarded.',
  inputSchema: { type: 'object', properties: {
    csv_files: { type: 'array', items: { type: 'string' }, description: 'Silverstack CSV 文件绝对路径列表 / Absolute paths of the Silverstack CSV files' },
    out_file: { type: 'string', description: '输出 XLSX 路径 / Output XLSX path' }
  }, required: ['csv_files', 'out_file'] }
}, {
  name: 'verify_files',
  description: '校验两个文件夹的文件一致性（小文件拷贝核对）。mode=hash 时比大小+SHA-256，mode=size 时只比大小。返回是否通过及差异清单。 / Verify two folders match (small-file copy check). mode=hash compares size + SHA-256, mode=size compares size only. Returns pass/fail and the difference lists.',
  inputSchema: { type: 'object', properties: {
    source_dir: { type: 'string', description: '源文件夹 / Source folder' },
    target_dir: { type: 'string', description: '目标文件夹 / Target folder' },
    mode: { type: 'string', enum: ['hash', 'size'], description: '校验模式，默认 hash / Verify mode, default hash' }
  }, required: ['source_dir', 'target_dir'] }
}, {
  name: 'silverstack_export',
  description: '合并场记单与摄影单后，导出 Silverstack 可识别的元数据导入 CSV（Name/Scene/Shot/Take/Camera/Label/Comment/Notes/Reel/Tape/Shooting Date 列），返回含没读进来的行清单 dropped。 / Merge the script and camera sheets, then export a Silverstack metadata-import CSV (Name/Scene/Shot/Take/Camera/Label/Comment/Notes/Reel/Tape/Shooting Date columns); result includes dropped rows not read in.',
  inputSchema: { type: 'object', properties: {
    script_file: { type: 'string', description: '场记单文件绝对路径 / Absolute path of the script sheet file' },
    camera_file: { type: 'string', description: '摄影场记单文件绝对路径 / Absolute path of the camera sheet file' },
    out_file: { type: 'string', description: '输出 CSV 路径 / Output CSV path' },
    shooting_date: { type: 'string', description: '拍摄日期 YYYY-MM-DD（可选）/ Shooting date YYYY-MM-DD (optional)' }
  }, required: ['script_file', 'camera_file', 'out_file'] }
}];

function send(obj) { process.stdout.write(JSON.stringify(obj) + '\n'); }
const rl = readline.createInterface({ input: process.stdin });
rl.on('line', async line => {
  let msg; try { msg = JSON.parse(line); } catch (e) { return; }
  const { id, method, params } = msg;
  if (method === 'initialize') {
    send({ jsonrpc: '2.0', id, result: { protocolVersion: params && params.protocolVersion || '2024-11-05',
      capabilities: { tools: {} }, serverInfo: { name: 'j-dit-workbench', version: '1.0.0' } } });
  } else if (method === 'notifications/initialized') {
  } else if (method === 'tools/list') {
    send({ jsonrpc: '2.0', id, result: { tools: TOOLS } });
  } else if (method === 'tools/call') {
    try {
      const a = params.arguments || {};
      let r;
      if (params.name === 'merge_sheets') r = mergeFiles(a.script_file, a.camera_file, a.out_file, undefined, a.shooting_date);
      else if (params.name === 'material_index_export') r = await materialIndex(a.csv_files, a.out_file);
      else if (params.name === 'silverstack_export') r = silverstackExport(a.script_file, a.camera_file, a.out_file, a.shooting_date);
      else if (params.name === 'verify_files') r = verifyFiles(a.source_dir, a.target_dir, a.mode);
      else throw new Error('未知工具 / unknown tool: ' + params.name);
      send({ jsonrpc: '2.0', id, result: { content: [{ type: 'text', text: JSON.stringify(r, null, 2) }] } });
    } catch (e) {
      send({ jsonrpc: '2.0', id, result: { isError: true, content: [{ type: 'text', text: String(e.message || e) }] } });
    }
  } else if (id !== undefined) {
    send({ jsonrpc: '2.0', id, error: { code: -32601, message: '方法不存在 / method not found: ' + method } });
  }
});
