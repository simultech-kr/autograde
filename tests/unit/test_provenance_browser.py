"""Browser runtime provenance is byte-based evidence, never a commercial approval."""
from base64 import b64encode
from io import BytesIO
import json
from pathlib import Path
import tarfile

import pytest

from scripts.portal_provenance import browser_packages as browser

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / 'docs/testing/assets/provenance56/browser/report.json'
CACHE = ROOT / 'build/provenance56/browser'
MEDIA = ROOT.parent / 'output'


def test_report_has_six_consistent_assignments_and_no_approval():
    data = json.loads(REPORT.read_text('utf-8'))
    pins = browser.inventory()
    assert data['index_sha256'] == browser.INDEX
    assert data['release'] == browser.RELEASE
    assert data['inputs_sha256'] == browser.LOCK
    assert [row['id'] for row in data['cases']] == list(browser.IDs.values())
    assert len(data['packages']['archives']) == 7
    assert len(data['compiler']['compiler_rt_paths']) == 14
    assert len(data['configuration']['objects']) == 6
    assert {k for k, v in data.items() if v is False} >= {
        'production_approved', 'redistribution_approved', 'signed', 'independent_binary_versions_confirmed'}
    assert set(pins) == {i['name'] for row in data['cases'] for i in row['sources']}
    for row in data['cases']:
        assert row['remaining'] and row['checks']
        for source in row['sources']:
            assert source['url'].startswith('https://')
            assert source['sha256'] == pins[source['name']]['sha256']
            assert source['url'] == pins[source['name']]['url']


@pytest.mark.parametrize('problem', ['truncated', 'same_size', 'alias'])
def test_cache_mismatch_never_triggers_network(tmp_path, monkeypatch, problem):
    raw = b'AB'
    path = tmp_path / 'blob'
    monkeypatch.setattr(browser, 'inventory', lambda: {'blob': {
        'url': 'https://example.invalid', 'bytes': len(raw), 'sha256': browser.sha(raw)}})
    monkeypatch.setattr(browser.subprocess, 'check_output', lambda args: pytest.fail(str(args)))
    if problem == 'alias':
        original = tmp_path / 'original'
        original.write_bytes(raw)
        path.symlink_to(original)
    else:
        path.write_bytes(b'A' if problem == 'truncated' else b'AA')
    with pytest.raises(ValueError):
        browser.source(tmp_path, 'blob', True)


def test_refuse_unpinned_remote_bytes_before_caching(tmp_path, monkeypatch):
    monkeypatch.setattr(browser.subprocess, 'check_output', lambda args: b'wrong')
    with pytest.raises(ValueError):
        browser.source(tmp_path, 'port.ts', True)
    assert not (tmp_path / 'port.ts').exists()


def test_untrusted_config_never_executed(tmp_path):
    path = tmp_path / 'should-never-exist'
    text = f'open({str(path)!r}, "w").close()'.encode()
    with pytest.raises(ValueError, match='configuration'):
        browser.configuration(text, {'python-3.12.7/sysconfigdata/' + browser.CONFIG: b'other'}, {}, {})
    assert not path.exists()


@pytest.mark.parametrize('problem', ['worker', 'embedded', 'npm', 'repeated'])
def test_reject_runtime_variations(problem):
    src = {key: key.encode() for key in browser.ASSETS}
    worker = ' '.join(key for key in src if key.endswith('.js'))
    data = dict(worker=worker, assets={k: b64encode(v) for k, v in src.items()})
    npm = src.copy()
    if problem == 'worker':
        data['worker'] = worker[1:]
    if problem == 'embedded':
        data['assets']['pyodide.asm.wasm'] = b64encode(b'other')
    if problem == 'npm':
        npm['pyodide.asm.wasm'] = b'other'
    if problem == 'repeated':
        data['worker'] += worker
    with pytest.raises(ValueError, match='pyodide'):
        browser.check_runtime(data, src, npm)


def test_refuse_duplicate_archive_names():
    out = BytesIO()
    with tarfile.open(mode='w', fileobj=out) as archive:
        for path in ('a/text', 'b/text'):
            archive.addfile(tarfile.TarInfo(path))
    with pytest.raises(ValueError, match='Duplicate'):
        browser.members(out.getvalue(), lambda p: True)


@pytest.mark.parametrize('bad', [b'bad', b'!<arch>\na', b'!<arch>\n' + b'0' * 60])
def test_malformed_object_table(bad):
    with pytest.raises(ValueError):
        browser.objects(bad)


def test_affected_inputs_rejected_before_comparison():
    raw = b'diff --git a/original b/system/lib/target\n'
    with pytest.raises(ValueError, match='patched input'):
        browser.patches({'emsdk/patches/one.patch': raw}, 'emsdk', ('system/lib/',))


def test_changed_source_map_cannot_pass():
    names = ['stackframe.ts', 'error-stack-parser.ts']
    folder = 'src/js/vendor/stackframe/'
    mapping = {'version': 3, 'sources': ['../' + folder + name for name in names],
               'sourcesContent': ['unverified', 'expected']}
    repo = {folder + k: b'expected' for k in [*names, 'LICENSE']}
    with pytest.raises(ValueError, match='mapped'):
        browser.stack(repo, {'pyodide.js.map': json.dumps(mapping)}, b'expected', b'expected')


@pytest.mark.parametrize("number", [56, 57, 58, 59])
def test_full_offline_reproduction(monkeypatch, number):
    if not (CACHE / 'pyodide.tgz').is_file() or not (MEDIA / f'Autograde-Server-R10.49.{number}').exists():
        pytest.skip('requires pinned release media and public archives')
    monkeypatch.setattr(browser.subprocess, 'check_output', lambda args: pytest.fail(str(args)))
    data = (REPORT.parents[2] / f"provenance{number}/browser/report.json").read_bytes()
    assert browser.report(MEDIA, CACHE, number=number) == json.loads(data)
