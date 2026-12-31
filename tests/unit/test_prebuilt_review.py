"""The offline review must not report replaced files or publish partial results."""
import importlib.util
import os
from pathlib import Path
import sys

import pytest

from scripts.portal_installer import prebuilt_runtime as runtime


@pytest.fixture
def review(monkeypatch):
    file = Path(__file__).resolve().parents[1] / 'isolated/classroom_vm/check_prebuilt.py'
    spec = importlib.util.spec_from_file_location('check_prebuilt', file)
    runner = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, 'path', sys.path[:])
    spec.loader.exec_module(runner)
    return runner


@pytest.fixture
def handout(review, tmp_path):
    root = tmp_path.resolve()
    media = root / 'original'
    media.mkdir()
    files = review.review_files('standard', b'program', b'{"example":true}\n')
    assert files.keys() == {'Autograde-Web.pyz', 'START.html', 'result.json', 'SHA256SUMS'}
    for name in ('Autograde-Web.pyz', 'START.html', 'result.json'):
        assert f"{review.digest(files[name])}  {name}\n".encode() in files['SHA256SUMS']
    assert review.digest(b'program').encode() in files['START.html']
    return media, root / 'review', files


def test_install_does_not_claim_that_existing_portal_was_verified():
    assert runtime.installation_result('install', 'already-installed', 'a' * 64, {}) == {
        'payload_sha256': None, 'payload_applied': False, 'http': {}}


@pytest.mark.parametrize('action,status', [('restore-setup', 'restore-pending'), ('install', 'installed')])
def test_new_install_requires_http_and_never_claims_recovered_data(action, status):
    digest = 'a' * 64
    checks = dict(health=True, instructor=True, student=True, classroom=True, assets=True, headers=True)
    result = runtime.installation_result(action, status, digest, checks)
    assert result['payload_applied'] and result['payload_sha256'] == digest and result['http'] == checks
    if action == 'restore-setup':
        assert result['restored'] is False
    with pytest.raises(ValueError):
        runtime.installation_result(action, status, digest, {})
    with pytest.raises(ValueError):
        runtime.installation_result(action, 'already-installed', digest, checks)


@pytest.mark.parametrize('name', ['result.json', 'Autograde-Web.pyz', 'SHA256SUMS', 'START.html', 'other'])
def test_published_files_are_all_rechecked_without_overwriting_changes(review, handout, name):
    media, target, files = handout
    review.publish(media, target, files)
    (target / name).write_bytes(b'changed')
    with pytest.raises(ValueError):
        review.compare(target, files)
    with pytest.raises(ValueError):
        review.publish(media, target, files)
    assert (target / name).read_bytes() == b'changed'


def test_interrupted_publish_keeps_no_scratch(review, handout, monkeypatch):
    media, target, files = handout
    write = review._write

    def fail(path, data):
        write(path, data)
        if path.name == 'START.html':
            raise OSError('interrupted')

    monkeypatch.setattr(review, '_write', fail)
    with pytest.raises(OSError):
        review.publish(media, target, files)
    assert os.listdir(media.parent) == [media.name]
    assert not os.listdir(media)


def test_read_only_replay_never_starts_a_container_or_writes_to_media(review, handout, monkeypatch):
    media, target, files = handout
    monkeypatch.setattr(review, 'trial', lambda *a: pytest.fail('container started'))
    monkeypatch.setattr(review.builder, 'assemble', lambda *a, **kw: b'placeholder')
    with pytest.raises(ValueError):
        review.run(media, 'standard', media / 'Autograde-Portal-Review')
    with pytest.raises(ValueError):
        review.publish(media, media / 'review', files)
    assert not os.listdir(media)
