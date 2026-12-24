"""The teacher download page must only recommend ZIPs the importer can read."""
import io
import json
import zipfile

import pytest

from autograde import assignment_admin
from autograde.platform_bundle import BundleStore
from test_instructor_download_http import check_file
from test_instructor_python import isolated, unzip
from test_instructor_upload_http import download, http_setup
from test_instructor_web import BASE, setup


def packed(files, method):
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', compression=method) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return output.getvalue()


def exercise(admin):
    return admin.create_python_workshop('come2201', preset='python-addition', creation_key='transfer-source-01')


def root(draft):
    return BASE + '/drafts/' + draft['draft_id'] + '/downloads'


def upload(admin, draft, role, data):
    return admin.upload_zip('come2201', draft['draft_id'], draft['revision'], role, data)


def test_compatible_zip_keeps_one_existing_link_and_no_second_copy(isolated):
    server, browser, admin = isolated
    draft = exercise(admin)
    path = root(draft)
    page = browser.get(path).body
    assert '다른 수업으로 가져오기 가능' in page and '‘등록 자료 전체’ ZIP을 보관하세요' in page
    assert page.count(path + '/all.zip') == 1 and '/transfer.zip' not in page
    assert download(server, path + '/transfer.zip', browser=browser)[0] == 404
    source = download(server, path + '/all.zip', browser=browser)[2]
    assert admin.preview_assignment_archive('come3105', source)['title'] == draft['title']


def test_only_incompatible_roles_repacked_with_same_documents_and_auth(isolated):
    server, browser, admin = isolated
    draft = exercise(admin)
    path = root(draft)
    before = unzip(download(server, path + '/all.zip', browser=browser)[2])
    changed = {}
    for role, method in [('starter', zipfile.ZIP_BZIP2), ('solution', zipfile.ZIP_LZMA)]:
        name = role + '.zip'
        changed[name] = packed(unzip(before[name]) | {'notes/설명.txt': role.encode()}, method)
        draft = upload(admin, draft, role, changed[name])
    original = download(server, path + '/all.zip', browser=browser)[2]
    assert unzip(original) == before | changed
    with pytest.raises(ValueError):
        admin.preview_assignment_archive('come3105', original)

    page = browser.get(path).body
    endpoint = path + '/transfer.zip'
    assert '보관 전용' in page and '가져오기용 ZIP 받기' in page
    assert endpoint in page and '‘등록 자료 전체’ ZIP을 보관하세요' not in page
    assert download(server, endpoint, browser=browser, authorization=None)[0] == 401
    assert download(server, endpoint.replace('come2201', 'come3105'), browser=browser)[0] == 404
    status, headers, transfer = download(server, endpoint, browser=browser)
    check_file(status, headers, transfer)
    assert '-transfer.zip' in headers['Content-Disposition']
    files = unzip(transfer)
    assert files.keys() == before.keys() == {
        'document.json', 'download-info.json', 'starter.zip', 'solution.zip', 'negative.zip', 'grading.zip'}
    for name, content in files.items():
        if name in changed:
            assert unzip(content) == unzip(changed[name])
        else:
            assert content == before[name]
    copy = admin.import_assignment_archive('come3105', transfer, creation_key='transfer-target-01')
    assert copy['visibility'] == 'draft' and copy['tests'] == draft['tests']
    assert copy['accepted_count'] == copy['submission_count'] == 0
    assert admin.get_draft('come2201', draft['draft_id']) == draft
    assert download(server, path + '/all.zip', browser=browser)[2] == original
    # The server must not serve a cached transfer link after a later edit.
    upload(admin, draft, 'starter', before['solution.zip'])
    assert download(server, endpoint, browser=browser)[0] == 404


def test_published_transfer_uses_latest_instructions_but_keeps_original_delivery(isolated, tmp_path, monkeypatch):
    server, browser, admin = isolated
    draft = exercise(admin)
    initial = unzip(download(server, root(draft) + '/starter.zip', browser=browser)[2])
    draft = upload(admin, draft, 'starter', packed(initial, zipfile.ZIP_BZIP2))
    directory = tmp_path / 'delivery'
    directory.mkdir()
    for name, data in initial.items():
        (directory / name).write_bytes(data)
    bundle = BundleStore(admin.paths.bundles).create_from_directory(directory, kind='starter')
    identity = 'basn_transfer'
    admin.state.register_bundle_assignment_release(
        assignment_id=identity, course_key='come2201', assignment_key=identity,
        title=draft['title'], release_id='v1', runner_image='pilot-local:v1', rubric_version='v1',
        max_score=100, result_policy='immediate', ready=True, starter_path=str(bundle.path),
        starter_digest=bundle.digest, starter_size_bytes=bundle.compressed_bytes,
        assessment_path='/unused', assessment_digest='a' * 64)
    path = BASE + '/assignments/' + identity + '/downloads'
    assert 'CLI 등록본' in browser.get(path).body
    assert download(server, path + '/transfer.zip', browser=browser)[0] == 404
    with admin.state._write() as db:
        db.execute('UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?',
                   (identity, draft['draft_id']))
    admin.update_assignment_document('come2201', identity, 0, '정정한 덧셈 실습 안내', '오탈자')
    page = browser.get(path).body
    assert '최신 문제 설명을 적용합니다' in page and path + '/transfer.zip' in page
    raw = download(server, path + '/transfer.zip', browser=browser)[2]
    copy = admin.import_assignment_archive('come3105', raw, creation_key='transfer-public-01')
    assert copy['description'] == '정정한 덧셈 실습 안내'
    assert unzip(unzip(raw)['starter.zip']) == initial
    assert unzip(download(server, path + '/delivery.zip', browser=browser)[2]) == initial

    # A damaged revision in either ZIP
    # must still prevent the backup from being mistaken for a portable ZIP.
    from autograde import assignment_documents
    current = assignment_documents.current
    monkeypatch.setattr(assignment_documents, 'current', lambda *a, **kw:
                        dict(current(*a, **kw), content='damaged-instructions'))
    page = browser.get(path).body
    assert '최신 문제 설명을 확인할 수 없습니다' in page and path + '/transfer.zip' not in page
    assert download(server, path + '/transfer.zip', browser=browser)[0] == 404
    original = download(server, path + '/all.zip', browser=browser)[2]
    backup = unzip(original)
    assert b'damaged-instructions' not in backup['document.json']
    assert 'description' in json.loads(backup['download-info.json'])['unavailable']
    assert unzip(backup['starter.zip']) == initial
    with pytest.raises(ValueError):
        admin.import_assignment_archive('come3105', original, creation_key='transfer-damaged-01')


@pytest.mark.parametrize('case', ['template', 'partial', 'duplicate', 'damaged', 'trailing', 'size'])
def test_backup_only_never_advertises_an_unusable_transfer(isolated, case, monkeypatch):
    server, browser, admin = isolated
    if case in ('template', 'partial'):
        mode = 'template' if case == 'template' else 'direct'
        draft = admin.create_draft('come2201', language='python', mode=mode)
    else:
        draft = exercise(admin)
        files = unzip(download(server, root(draft) + '/all.zip', browser=browser)[2])
        source = unzip(files['solution.zip' if case == 'duplicate' else 'starter.zip'])
        payload = packed(source, zipfile.ZIP_BZIP2)
        draft = upload(admin, draft, 'starter', payload + (b'extra' if case == 'trailing' else b''))
        if case == 'damaged':
            with admin.state._write() as db:
                db.execute("UPDATE instructor_assignment_uploads SET archive=? WHERE draft_id=? AND role='starter'",
                           (b'broken', draft['draft_id']))
        if case == 'size':
            monkeypatch.setattr(assignment_admin, 'MAX_ASSIGNMENT_ARCHIVE_BYTES', 10)
    path = root(draft)
    page = browser.get(path).body
    assert '보관 전용' in page and '다른 수업으로 가져오기 가능' not in page and '/transfer.zip' not in page
    assert path + '/all.zip' in page and download(server, path + '/transfer.zip', browser=browser)[0] == 404
    archive = unzip(download(server, path + '/all.zip', browser=browser)[2])
    if case in ('damaged', 'partial', 'template'):
        assert 'starter' in json.loads(archive['download-info.json'])['unavailable']
