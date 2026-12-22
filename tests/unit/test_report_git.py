"""Exercise offline report revisions and ordinary Git interoperability."""
import hashlib
import io
import os
import shutil
import sqlite3
import subprocess
import zipfile
import zlib

import pytest

from autograde import report_git


SCOPE = 'a' * 64
OTHER = 'b' * 64
FILES = {
    'report.md': '# 관측값\n\n평균은 20.0입니다.\n'.encode(),
    'report.json': b'{"order":["b_1"]}\n',
    'blocks/b_1.md': b'first\n',
    'blocks.md': b'file before a similarly named directory\n',
    'blocks2.md': b'file after the directory\n',
    'evidence/main.py': b'print(20)\n',
}
STAMP = '2026-11-12T03:34:56.654321Z'


@pytest.fixture
def db():
    connection = sqlite3.connect(':memory:')
    connection.row_factory = sqlite3.Row
    report_git.initialize(connection)
    try:
        yield connection
    finally:
        connection.close()


def save(db, files=FILES, parent=None, scope=SCOPE, timestamp=STAMP, message='보고서 저장'):
    return report_git.write(db, scope, files, parent=parent, timestamp=timestamp, message=message)


def count(db, scope=SCOPE):
    return db.execute('SELECT count(rowid) FROM lab_report_objects WHERE scope=?', (scope,)).fetchone()[0]


def test_snapshot_dedup_order_and_idempotence(db):
    head = save(db)
    n = count(db)
    assert n == len(FILES) + 4  # Three trees, one commit.
    assert save(db, dict(reversed(list(FILES.items())))) == head
    assert save(db, parent=head, timestamp='2026-12-01T01:00:00+00:00', message='no change') == head
    assert count(db) == n
    edited = FILES | {'blocks/b_1.md': b'edited\n'}
    latest = save(db, edited, head)
    assert latest != head
    assert count(db) == n + 4  # One changed blob, its tree, the root and commit.
    assert report_git.read(db, SCOPE, head) == FILES
    assert report_git.read(db, SCOPE, latest) == edited


def test_transaction_boundaries_and_course_cleanup(db):
    db.execute('BEGIN IMMEDIATE')
    first = save(db)
    report_git.initialize(db)
    assert count(db)
    db.rollback()
    assert not count(db)
    with pytest.raises(report_git.ReportGitError):
        report_git.read(db, SCOPE, first)
    assert save(db) == first
    db.commit()
    for fn in (report_git.read, report_git.export_zip):
        with pytest.raises(report_git.ReportGitError):
            fn(db, OTHER, first)
    with pytest.raises(report_git.ReportGitError):
        save(db, parent=first, scope=OTHER)
    assert not count(db, OTHER)
    save(db, scope=OTHER)
    assert count(db, OTHER) == count(db)
    db.execute('DELETE FROM lab_report_objects WHERE scope=?', (SCOPE,))
    assert report_git.read(db, OTHER, first) == FILES
    assert not count(db)


def test_export_only_reachable_history(db):
    head = save(db)
    snapshot = report_git.export_zip(db, SCOPE, head)
    later = save(db, {'report.md': b'not in the original export'}, head)
    assert snapshot == report_git.export_zip(db, SCOPE, head)
    with zipfile.ZipFile(io.BytesIO(snapshot)) as archive:
        assert 'report.git/objects/' + later[:2] + '/' + later[2:] not in archive.namelist()
        assert archive.read('report.git/refs/heads/main') == head.encode() + b'\n'
        assert archive.testzip() is None
        assert all(name.startswith('report.git/') and '..' not in name for name in archive.namelist())


@pytest.mark.skipif(not shutil.which('git'), reason='Git CLI required only for interoperability check')
def test_bare_export_works_with_standard_git(db, tmp_path):
    first = save(db)
    second = save(db, {'report.md': b'# Version two\n'}, first, message='두 번째 버전')
    with zipfile.ZipFile(io.BytesIO(report_git.export_zip(db, SCOPE, second))) as archive:
        archive.extractall(tmp_path)

    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1', GIT_OPTIONAL_LOCKS='0')

    def git(*args):
        return subprocess.check_output(['git', '--git-dir=report.git', *args], cwd=tmp_path, env=env)

    assert git('fsck', '--strict', '--full', '--no-progress') == b''
    assert git('rev-parse', '--is-bare-repository') == b'true\n'
    assert git('log', '--format=%H').decode().splitlines() == [second, first]
    assert git('log', '-1', '--format=%s').decode().strip() == '두 번째 버전'
    assert git('log', '-1', '--format=%aI').replace(b'+00:00', b'Z') == b'2026-11-12T03:34:56Z\n'
    assert git('show', 'main:report.md') == b'# Version two\n'
    assert git('show', 'main^:report.md') == FILES['report.md']
    assert git('show', 'main^:evidence/main.py') == FILES['evidence/main.py']


@pytest.mark.parametrize('bad', [
    {}, {'': b''}, {'report.md': 'not bytes'}, {'../report.md': b''}, {'/report.md': b''},
    {'.GiT/config': b'x'}, {'dir/.git': b'x'}, {'x\x00.md': b''}, {'dir//file': b''},
    {'a/b/c': b''}, {'dir/': b''}, {'C:\\abs': b''}, {'dir\\file': b''}, {'dir/aux.txt': b''},
    {'A': b'', 'a': b''}, {'x/y': b'', 'x/Y': b''}, {'a': b'', 'a/x': b''},
    {'dir/e': b'', 'Dir/f': b''}, {'a/x': b'', 'a': b''}, {'foo.': b''}, {'.gitmodules': b''},
    {'r': b'x' * (report_git._MAX_BYTES + 1)}, {f'b{i}': b'' for i in range(report_git._MAX_FILES + 1)},
])
def test_rejects_invalid_or_oversized_file_sets_before_insert(db, bad):
    with pytest.raises(report_git.ReportGitError):
        save(db, bad)
    assert count(db) == 0


@pytest.mark.parametrize('bad', [
    {'scope': ''}, {'scope': 'A' * 64}, {'scope': None}, {'parent': 'main'}, {'parent': '0' * 40},
    {'timestamp': '2026-01-01T00:00:00'}, {'timestamp': 'not-time'}, {'message': '\nparent fake'},
    {'message': 'abc\x00def'}, {'message': '가' * 200}, {'message': ' '},
])
def test_invalid_commit_fields(db, bad):
    with pytest.raises(report_git.ReportGitError):
        save(db, **bad)
    assert count(db) == 0


@pytest.mark.parametrize('change', ['different', 'oversize', 'corrupt', 'truncated', 'trailing', 'missing'])
def test_read_and_export_stop_at_bad_blob(db, change):
    head = save(db)
    raw = b'blob 6\0first\n'
    oid = hashlib.sha1(raw, usedforsecurity=False).hexdigest()
    if change == 'missing':
        db.execute('DELETE FROM lab_report_objects WHERE scope=? AND oid=?', (SCOPE, oid))
    else:
        data = {'different': zlib.compress(b'blob 6\0other\n'),
                'oversize': zlib.compress(b'z' * (report_git._MAX_BYTES + 200)),
                'corrupt': b'bad', 'truncated': zlib.compress(raw)[:-1],
                'trailing': zlib.compress(raw) + b'junk'}[change]
        db.execute('UPDATE lab_report_objects SET compressed=? WHERE scope=? AND oid=?', (data, SCOPE, oid))
    for fn in (report_git.read, report_git.export_zip):
        with pytest.raises(report_git.ReportGitError):
            fn(db, SCOPE, head)


@pytest.mark.parametrize('entry', [b'120000 link', b'100755 run', b'160000 sub', b'100644 ..',
                                  b'100644 .git', b'100644 x/y', b'100644 COM1', b'100644 a.'])
def test_malformed_tree_rejected_even_when_digest_matches(db, entry):
    objects = report_git._Objects(db, SCOPE)
    blob = objects.store(b'blob', b'payload')
    tree = objects.store(b'tree', entry + b'\0' + bytes.fromhex(blob))
    with pytest.raises(report_git.ReportGitError):
        objects.files(tree)


def test_archive_has_bounds(db, monkeypatch):
    head = save(db)
    monkeypatch.setattr(report_git, '_MAX_ARCHIVE', 10)
    with pytest.raises(report_git.ReportGitError):
        report_git.export_zip(db, SCOPE, head)


def test_export_reuses_unchanged_evidence_but_checks_ancestor_contents(db, monkeypatch):
    first = save(db)
    second = save(db, {'report.md': b'Two', 'evidence/main.py': FILES['evidence/main.py']}, first)
    loaded = []
    original = report_git._Objects.load

    def observe(self, kind, oid):
        if kind == b'blob':
            loaded.append(oid)
        return original(self, kind, oid)

    monkeypatch.setattr(report_git._Objects, 'load', observe)
    report_git.export_zip(db, SCOPE, second)
    assert len(loaded) == len(set(loaded)) == len(FILES) + 1
    db.execute('DELETE FROM lab_report_objects WHERE scope=? AND oid=?',
               (SCOPE, hashlib.sha1(b'blob 6\0first\n', usedforsecurity=False).hexdigest()))
    assert report_git.read(db, SCOPE, second)['report.md'] == b'Two'
    with pytest.raises(report_git.ReportGitError):
        report_git.export_zip(db, SCOPE, second)
