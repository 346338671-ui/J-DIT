#!/usr/bin/env python3
import hashlib, json, os, pathlib, subprocess, sys, tempfile, time, urllib.request, urllib.error

ROOT = pathlib.Path(__file__).resolve().parent.parent / 'workbench'
sys.path.insert(0, str(ROOT))
os.environ['J_DIT_TOKEN'] = 'test-token-123'
import verify_server as vs

def write(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)

tmp = pathlib.Path(tempfile.mkdtemp(prefix='jdit-test-'))
src, tgt = tmp/'src', tmp/'tgt'
write(src/'a.mov', b'A'*1000)
write(tgt/'a.mov', b'A'*1000)          # identical
write(src/'b.mov', b'B'*1000)
write(tgt/'b.mov', b'C'*1000)          # same size, different content
write(src/'sub/c.mov', b'D'*500)
write(tgt/'sub/c.mov', b'D'*500)
write(src/'only_src.mov', b'E'*10)
write(tgt/'only_tgt.mov', b'F'*10)

for mode in ('size','full','mhl'):
    r = vs.perform_compare(str(src), [str(tgt)], mode)
    t = r['targets'][0]
    print(mode, 'status', t['status'], 'match', t['match_count'],
          'mismatch', t['mismatch_count'], 'hash_mismatch', t['hash_mismatch_count'],
          '|', r['verified_level'])
    if mode == 'size':
        assert t['hash_mismatch_count'] == 0  # size mode honestly does not hash
    else:
        assert t['hash_mismatch_count'] == 1, t
        assert t['status'] == 'fail'

# MHL on both sides with md5, b.mov hashes differ -> must fail via MHL alone
def mhl(folder, files):
    items = ''.join(
        f'<file><path>{name}</path><size>{(folder/name).stat().st_size}</size>'
        f'<hash>{hashlib.md5((folder/name).read_bytes()).hexdigest()}</hash>'
        f'<hashfunction>md5</hashfunction></file>' for name in files)
    (folder/'test.mhl').write_text(
        f'<?xml version="1.0"?><mhl xmlns="urn:test"><hashlist>{items}</hashlist></mhl>')
mhl(src, ['a.mov','b.mov','sub/c.mov'])
mhl(tgt, ['a.mov','b.mov','sub/c.mov'])
r = vs.perform_compare(str(src), [str(tgt)], 'mhl')
t = r['targets'][0]
print('mhl-both', t['status'], 'hash_mismatch', t['hash_mismatch_count'],
      'src_hit', r['source']['mhl_hit_count'], 'tgt_hit', t['mhl_hit_count'], '|', r['verified_level'])
assert t['hash_mismatch_count'] == 1 and r['source']['mhl_hit_count'] == 3

# MHL only on source: target hashed on the fly with md5
(tgt/'test.mhl').unlink()
r = vs.perform_compare(str(src), [str(tgt)], 'mhl')
t = r['targets'][0]
print('mhl-src-only', t['status'], 'hash_mismatch', t['hash_mismatch_count'], '|', r['verified_level'])
assert t['hash_mismatch_count'] == 1

# identical trees pass in full mode
tgt2 = tmp/'tgt2'
for name in ('a.mov','b.mov','sub/c.mov'):
    write(tgt2/name, (src/name).read_bytes())
r = vs.perform_compare(str(src), [str(tgt2)], 'full')
# src has only_src.mov extra -> fail expected; remove and retest
(src/'only_src.mov').unlink(); (src/'test.mhl').unlink()
r = vs.perform_compare(str(src), [str(tgt2)], 'full')
print('identical full', r['targets'][0]['status'], r['targets'][0]['match_count'])
assert r['targets'][0]['status'] == 'pass'

# HTTP auth / origin / async
env = dict(os.environ, J_DIT_TOKEN='test-token-123', J_DIT_HTML_FILE=str(ROOT/'J-DIT_Workbench.html'))
proc = subprocess.Popen([sys.executable, str(ROOT/'verify_server.py')],
                        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
try:
    for _ in range(50):
        try:
            with urllib.request.urlopen('http://127.0.0.1:8765/ping', timeout=1) as resp:
                print('ping', resp.status, json.loads(resp.read()))
                break
        except Exception:
            time.sleep(0.1)
    def post(path, body, headers=None):
        req = urllib.request.Request('http://127.0.0.1:8765'+path,
            data=json.dumps(body).encode(), method='POST',
            headers={'Content-Type':'application/json', **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    print('no-token compare', post('/api/compare', {'source':str(src),'targets':[str(tgt2)],'verify_mode':'full'}))
    print('bad-origin', post('/api/compare', {'source':str(src),'targets':[str(tgt2)]},
          {'X-JDIT-Token':'test-token-123','Origin':'https://evil.example'}))
    code, data = post('/api/compare', {'source':str(src),'targets':[str(tgt)],'verify_mode':'full','async':True},
                      {'X-JDIT-Token':'test-token-123'})
    print('async start', code, data)
    job = data['job_id']
    for _ in range(50):
        req = urllib.request.Request(f'http://127.0.0.1:8765/api/compare/status?job_id={job}',
                                     headers={'X-JDIT-Token':'test-token-123'})
        with urllib.request.urlopen(req, timeout=5) as resp:
            st = json.loads(resp.read())
        if st['done'] or st['error']:
            break
        time.sleep(0.1)
    print('async status', st)
    req = urllib.request.Request(f'http://127.0.0.1:8765/api/compare/result?job_id={job}',
                                 headers={'X-JDIT-Token':'test-token-123'})
    with urllib.request.urlopen(req, timeout=5) as resp:
        res = json.loads(resp.read())
    print('async result', res['targets'][0]['status'], res['targets'][0]['hash_mismatch_count'], res['verified_level'])
    assert res['targets'][0]['hash_mismatch_count'] == 1
    # token injection
    with urllib.request.urlopen('http://127.0.0.1:8765/', timeout=5) as resp:
        html = resp.read().decode()
    print('token injected', 'test-token-123' in html)
    assert 'test-token-123' in html
finally:
    proc.terminate()
    try: proc.wait(timeout=5)
    except Exception: proc.kill()
print('ALL TESTS PASSED')
