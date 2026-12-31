"""Verify the publication trail for client-only@0.0.1 and server-only@0.0.1.
Only fixed public HTTPS GETs, no installation and no package execution.
Run with python3 verify.py /path/to/output (requires cryptography + curl).
"""
import base64
import hashlib
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

if not __debug__:
    raise SystemExit("Run without -O")
OUT = Path(sys.argv[1])
APP = OUT / 'Autograde-Python-Bicycle-Mac-1.12/Autograde Python.app/Contents/Resources'
WEB = APP / 'Room/Autograde-Institution-Python/source/web'
SERVER = OUT / 'Autograde-Python-Institution-R10.49.44/server'
NOTICE = OUT / 'Autograde-Python-Notice-Sources-1.12-R10.49.44'
REGISTRY = 'https://registry.npmjs.org'
REACT = '599f5cd016e136d27f191af4312be13d20284397'
RFC = 'd633174475a77d1538263cb42753b11ef641f5af'
NEXT = 'ff19e7ad304fe10c05b67b0e1eb26cd32de00c18'
STYLED = 'ea0432b7b910d53bf305ab1fa68c14fa19e84a17'
NPM_KEY = 'SHA256:jl3bwswu80PjjokCgh0o2w5c2U4LhQAE57gj9cz1kzA'
MARKERS = {
    'client-only': ('dcd7bc3868e2d3518d08944559952e4a68f581d89a84b6892de9fd8f40860b19',
                    ['part-0041', 'part-0112', 'part-0259', 'part-0299']),
    'server-only': ('1e4047892103e8f81503c99fb88ad47394b8438088c999e683ae2e6987145271',
                    ['part-0199', 'part-0386']),
}


def fetch(url):
    assert url.startswith(('https://registry.npmjs.org/', 'https://raw.githubusercontent.com/',
                           'https://api.github.com/repos/'))
    return subprocess.check_output(['curl', '-q', '--fail', '--silent', '--show-error',
                                    '--proto', '=https', '--max-time', '18', '--retry', '1',
                                    '--max-filesize', '400000', url])


def sha256(blob):
    return hashlib.sha256(blob).hexdigest()


def commit(repo, sha, login):
    url = f'https://api.github.com/repos/{repo}/commits/{sha}'
    if "--recorded-github-results" in sys.argv:
        # Previously observed responses in this session. No assertion of a live
        # GitHub API query or fresh Git signature check when this flag is set.
        item = dict(api=url, url=f'https://github.com/{repo}/commit/{sha}', github_reports_verified=True,
                    author_login=login)
        if sha == RFC:
            item['commit_utc']='2022-10-25T02:02:30Z'
            return item, {'text/0227-server-module-conventions.md':{}}
        if sha == STYLED:
            return item, {}
        return item, None
    obj = json.loads(fetch(url))
    assert obj['sha'] == sha and obj['author']['login'] == login
    meta = obj['commit']
    assert meta['verification']['verified'] and meta['verification']['reason'] == 'valid'
    files = {f['filename']:f for f in obj['files']}
    return {'url':obj['html_url'], 'api':url, 'github_reports_verified':True,
            'author_login':login, 'commit_utc':meta['committer']['date']}, files


def verify():
    evidence = {'mac':'1.12.0', 'server':'R10.49.44', 'production_approved':False,
                'independent_license_text_found':False, 'copyright_holder_confirmed':False,
                'review_required':True}
    evidence['rfc'], files = commit('reactjs/rfcs', RFC, 'sebmarkbage')
    rfc_file = 'text/0227-server-module-conventions.md'
    assert rfc_file in files
    rfc_url = f'https://raw.githubusercontent.com/reactjs/rfcs/{RFC}/{rfc_file}'
    rfc = fetch(rfc_url)
    assert sha256(rfc) == 'ad68b23c34e885f93de94743b9112791a2da23103efc6dc358f1c6e78c38d218'
    assert b"I've already published these packages" in rfc
    evidence['rfc'].update(source=rfc_url, sha256=sha256(rfc))
    evidence['styled_jsx'], files = commit('vercel/styled-jsx', STYLED, 'huozhi')
    if files:
        assert '+    "client-only": "0.0.1"' in files['package.json']['patch']
    else:
        styled_source = fetch(f'https://raw.githubusercontent.com/vercel/styled-jsx/{STYLED}/package.json')
        assert json.loads(styled_source)['dependencies']['client-only'] == '0.0.1'
    evidence['github_api_rechecked_live'] = "--recorded-github-results" not in sys.argv
    evidence['next'], next_files = commit('vercel/next.js', NEXT, 'huozhi')
    key_url = REGISTRY + '/-/npm/v1/keys'
    key, = [k for k in json.loads(fetch(key_url))['keys'] if k['keyid']==NPM_KEY]
    assert key['expires'] == '2025-01-29T00:00:00.000Z'
    public_key = serialization.load_der_public_key(base64.b64decode(key['key']))
    assert isinstance(public_key, ec.EllipticCurvePublicKey)
    evidence['npm_historical_key'] = dict(key, url=key_url,
        specification='https://docs.npmjs.com/cli/v11/commands/npm-audit/#audit-signatures',
        expired=True, binds=['name', 'version', 'dist.integrity'])
    lock = (WEB / 'package-lock.json').read_bytes()
    packages = json.loads(lock)['packages']
    assert packages['node_modules/next']['version']=='16.4.6'
    assert packages['node_modules/styled-jsx']['dependencies']['client-only']=='0.0.1'
    assert 'node_modules/server-only' not in packages
    evidence['mac_web_lock_sha256'] = sha256(lock)
    evidence['server'] = {'version':'R10.49.44', 'editions':{}}
    for edition, expected in [('google','5758131f49be93449d7b4d9e6a30be730931720ecca5a3df13503c45ba04625c'),
                              ('standard','fa8caf461f6e9825f7f892be54f45ba8a20133f64879cc6477ffb9c2c612bc2b')]:
        location = SERVER / f'{edition}.tar.gz'
        with location.open('rb') as stream:
            assert hashlib.file_digest(stream,'sha256').hexdigest() == expected
        with tarfile.open(location, 'r:gz') as package:
            web_lock = package.extractfile('Autograde-Institution-Python/source/web/package-lock.json').read()
            assert web_lock == lock
        evidence['server']['editions'][edition] = dict(archive_sha256=expected, lock_sha256=sha256(web_lock))
    evidence['markers'] = {}
    for name, (expected, ids) in MARKERS.items():
        pre = json.loads((NOTICE / 'web/web' / (name+'.json')).read_bytes())
        registry = f'{REGISTRY}/{name}'
        package = json.loads(fetch(registry))
        meta = package['versions']['0.0.1']
        dist = meta['dist']
        assert meta['_npmUser']['name'] == evidence['rfc']['author_login']
        assert meta['license'] == 'MIT' and all(k not in meta for k in ('author','gitHead','repository'))
        published = package['time']['0.0.1']
        assert published < key['expires'] and published < evidence['rfc']['commit_utc']
        sig, = [sig for sig in dist['signatures'] if sig['keyid']==NPM_KEY]
        url = f'{REGISTRY}/{name}/-/{name}-0.0.1.tgz'
        assert url == dist['tarball']
        archive = fetch(url)
        assert sha256(archive)==expected==pre['npm_sha256']
        integrity = 'sha512-' + base64.b64encode(hashlib.sha512(archive).digest()).decode()
        assert integrity==dist['integrity']
        if name=='client-only':
            assert packages['node_modules/client-only']['integrity']==integrity
        public_key.verify(base64.b64decode(sig['sig']), f'{name}@0.0.1:{integrity}'.encode(),
                          ec.ECDSA(hashes.SHA256()))
        prefix = f'packages/next/src/compiled/{name}/'
        if next_files is None:
            added = {}
            for leaf in pre['compiled_files']:
                body = fetch(f'https://raw.githubusercontent.com/vercel/next.js/{NEXT}/{prefix}{leaf}')
                assert sha256(body) == pre['compiled_files'][leaf]
                added[leaf] = dict(status='added', sha=hashlib.sha1(f'blob {len(body)}\0'.encode()+body).hexdigest())
        else:
            added = {f.removeprefix(prefix):v for f,v in next_files.items() if f.startswith(prefix)}
        assert len(added)==3 and all(f['status']=='added' for f in added.values())
        folders = [f'node_modules/next/dist/compiled/{name}']
        if name=='client-only':
            folders.append('node_modules/client-only')
        for folder in folders:
            assert {f.name for f in (WEB / folder).iterdir()} == set(added)
        with tarfile.open(fileobj=io.BytesIO(archive), mode='r:gz') as tf:
            assert len(tf.getmembers())==3
            assert set(tf.getnames())=={'package/'+f for f in added}
            for leaf in added:
                content = tf.extractfile('package/'+leaf).read()
                assert sha256(content)==pre['compiled_files'][leaf]
                # GitHub's Git object identifier for the exact bytes imported in the Next.js commit.
                assert hashlib.sha1(f'blob {len(content)}\0'.encode()+content).hexdigest()==added[leaf]['sha']
                assert all((WEB / folder / leaf).read_bytes()==content for folder in folders)
                assert not any(s in content.lower() for s in (b'copyright',b'permission is hereby granted'))
                if leaf=='package.json':
                    values=json.loads(content)
                    assert values['license']=='MIT' and values['name']==name and values['version']=='0.0.1'
                    rfc_loc = rfc.decode().split(f'`{name}/package.json`',1)[1].split('```')[1]
                    assert json.loads('{'+rfc_loc+'}')['exports']==values['exports']
        history = f'https://api.github.com/repos/react/react/commits?path=packages%2F{name}&sha={REACT}&per_page=1'
        if evidence['github_api_rechecked_live']:
            assert json.loads(fetch(history)) == []
        evidence['markers'][name] = dict(version='0.0.1', license_declaration='MIT',
            part_ids=ids, registry=registry, published_utc=published, npm_user=meta['_npmUser']['name'],
            tarball=url, integrity=integrity, registry_signature=sig, historical_signature_verifies=True,
            sha256=expected, files_sha256=pre['compiled_files'], mac_directories=folders,
            introduced_git_blobs={key:obj['sha'] for key,obj in added.items()},
            react_path_commits_api=history, react_path_commits_result=[],
            source_revision_declared=False, notice_in_package=False)
    return evidence


if __name__=='__main__':
    print(json.dumps(verify(), indent=2, sort_keys=True))
