#!/usr/bin/env python3
import json, os, pathlib, subprocess, sys, tempfile, time, urllib.request, urllib.error
ROOT = pathlib.Path(__file__).resolve().parent.parent / 'workbench'
backup_dir = tempfile.mkdtemp(prefix='jdit-backup-')
env = dict(os.environ, J_DIT_TOKEN='test-token-123',
           J_DIT_HTML_FILE=str(ROOT/'J-DIT_Workbench.html'),
           J_DIT_BACKUP_DIR=backup_dir)
proc = subprocess.Popen([sys.executable, str(ROOT/'verify_server.py')],
                        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
H = {'X-JDIT-Token': 'test-token-123'}
def req(path, body=None, headers=None, method=None):
    r = urllib.request.Request('http://127.0.0.1:8765'+path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method or ('POST' if body is not None else 'GET'),
        headers={'Content-Type': 'application/json', **(headers or {})})
    try:
        with urllib.request.urlopen(r, timeout=5) as resp:
            return resp.status, resp.headers.get('Content-Type'), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get('Content-Type'), e.read()
try:
    for _ in range(50):
        try:
            code, _, body = req('/ping'); break
        except Exception: time.sleep(0.1)
    print('ping', code, json.loads(body))
    assert json.loads(body)['version'] == '2.5'
    for name in ('xlsx.full.min.js','pdf.min.js','pdf.worker.min.js',
                 'jspdf.umd.min.js','jspdf.plugin.autotable.min.js','html2canvas.min.js'):
        code, ctype, body = req('/libs/'+name)
        print('lib', name, code, len(body), ctype)
        assert code == 200 and len(body) > 10000
    code, _, _ = req('/libs/evil.js'); print('lib whitelist reject', code); assert code == 404
    code, _, _ = req('/libs/../verify_server.py'); print('traversal', code); assert code in (404, 403)
    # backup roundtrip
    code, _, body = req('/api/backup/latest', headers=H)
    print('latest before', code, json.loads(body)); assert json.loads(body)['exists'] is False
    code, _, body = req('/api/backup', {'data': {'scriptmerge_projects': '[{"id":1}]',
                                                  'evil_key': 'x'}}, H)
    print('backup save', code, json.loads(body)); assert code == 200
    code, _, body = req('/api/backup/latest', headers=H)
    data = json.loads(body); print('latest after', data['exists'], data['saved_at'], data['data'])
    assert data['data'] == {'scriptmerge_projects': '[{"id":1}]'}
    code, _, _ = req('/api/backup', {'data': {'scriptmerge_projects': '[]'}})
    print('backup no-token', code); assert code == 401
    print('backup dir files', sorted(os.listdir(backup_dir)))
finally:
    proc.terminate()
    try: proc.wait(timeout=5)
    except Exception: proc.kill()
print('V2.5 TESTS PASSED')
