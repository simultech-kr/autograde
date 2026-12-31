"""Recheck the unistore 3.4.1 review candidate from public inputs. No downloaded code is executed."""
import concurrent.futures, gzip, hashlib, io, json, pathlib, subprocess, tarfile
root = pathlib.Path(__file__).resolve().parent
def ok(test,reason):
    if not test:
        raise ValueError(reason)
def sha(b):
    return hashlib.sha256(b).hexdigest()
def load(key):
    url = sources[key]['url']
    raw = (root/'github-tag.json').read_bytes() if key=='tag' else subprocess.run(['curl','-q','--proto','=https','--silent','--show-error','--fail','--compressed',
                          '--max-time','25','--max-filesize','300000','--',url],capture_output=True,timeout=30,check=True).stdout
    j = json.loads(raw) if key in ('npm','tag','versions') else {}
    if key == 'npm':
        p=j['versions']['3.4.1']
        raw=json.dumps([j['time']['3.4.1'],p['name'],p['version'],p['gitHead'],p['license'],p['dist']['tarball']],separators=(',',':')).encode()
    if key=='tag':
        raw=json.dumps([j['ref'],j['object']['type'],j['object']['sha']],separators=(',',':')).encode()
    if key=='versions':
        raw=json.dumps(sorted([x for x in j['versions'] if x.startswith('2.') and int(x.split('.')[1])>=1]),separators=(',',':')).encode()
    ok(sha(raw)==sources[key]['sha256'],key)
    return raw
def member(src,path):
    with tarfile.open(fileobj=io.BytesIO(src),mode='r:gz') as t:
        item=t.getmember('package/'+path)
        ok(item.isfile() and item.size<50000,path)
        return t.extractfile(item).read()
def terms(src):
    return src[src.index(b'Permission is hereby granted'):].strip()
record=json.loads((root/'sources.json').read_bytes())
sources=record['sources']
with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
    b=dict(zip(sources,pool.map(load,sources)))
ok(json.loads(b['npm'])[3]==json.loads(b['tag'])[2]==record['commit'],'tag')
ok(member(b['dist'],'README.md')==b['readme'] and record['license_line'].encode() in b['readme'],'README')
ok(b['page2018']==b['page2020'] and b'bundle.e0a79.js' in b['page2018'],'pages')
ok(all(x in b['bundle'] for x in (b'route-license',b'c8eeb',b'ossninja.worker.js')),'bundle')
ok(b'licenses/MIT.txt' in b['worker'] and b'api.github.com/users/' in b['worker'],'worker')
ok(b'getFullYear()' in b['route'] and b'organization=t.name||t.login' in b['route'],'dynamic')
ok(json.loads(b['generator'])['dependencies']['license.js']=='^2.1.0' and json.loads(b['versions'])==['2.1.0'],'versions')
grant=terms(member(b['template'],'licenses/MIT.txt'))
ok(b' '.join(grant.split())==b' '.join(terms(b['previous']).split()),'terms')
ok(sha(b' '.join(grant.split()))==record['normalized_grant_sha256'],'normalized grant')
notice='MIT License © Jason Miller\n\n'.encode()+grant+b'\n'
ok(notice==(root/'candidate.txt').read_bytes() and sha(notice)==record['candidate_sha256'],'candidate')
ok(record['production_approved'] is False and record['exact_license_file_obtained'] is False,'status')
print('UNISTORE_EVIDENCE_OK review_required=true')
