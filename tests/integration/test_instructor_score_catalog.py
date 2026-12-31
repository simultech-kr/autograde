"""Native exercise selection and ZIP import share a single private-draft transaction."""
from hashlib import sha256
import json

from autograde import python_score_catalog as catalog
from test_instructor_python import isolated, set_languages
from test_instructor_term_import import DEST, IMPORT, transfer, upload
from test_instructor_upload_http import download, http_setup, multipart, send
from test_instructor_web import setup


SPEC = 'count-85,streak-70,best-3'


def _forms(review, save, spec=SPEC):
    values = dict(catalog=spec, csrf=review['csrf'])
    confirm = dict(values, creation_key=save['creation_key'], confirmed='yes',
                   selection='0,2', review_sha256=sha256(catalog.catalog(spec)).hexdigest())
    return dict(values, preview='yes'), confirm


def test_native_presets_keep_filters_and_calendar_and_share_offline_identity(transfer):
    server, browser, service, original, dest, _ = transfer
    query = '?q=quiz&visibility=draft&page=2'
    status, _, body = download(server, DEST + '/assignments/new' + query, browser=browser)
    assert status == 200
    assert (IMPORT + query.replace('&', '&amp;') + '#examples').encode() in body
    review, save = _forms(original, dest)
    status, headers, body = upload(server, browser, review)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    preview = json.loads(body)['preview']
    assert preview['workbook'] is True and preview['sha256'] == save['review_sha256']
    assert [i['title'] for i in preview['items']] == [catalog.public_examples()[k]['title'] for k in SPEC.split(',')]
    assert all(i['public_count'] == i['practice_count'] == 3 and i['test_count'] == 5 for i in preview['items'])
    assert not service.list_drafts('come3105')
    save.update(q='quiz', visibility='draft', page='2',
                schedule='0@2099-05-01T09:00/2099-05-01T13:50,2@2099-05-08T09:00/2099-05-08T13:50')
    status, headers, _ = upload(server, browser, save)
    assert status == 303 and headers['Location'].endswith(query)
    assert upload(server, browser, save)[1]['Location'] == headers['Location']
    assert len(service.list_drafts('come3105')) == 2
    result = download(server, headers['Location'], browser=browser)[2].decode()
    assert '2099-05-01 13:50' in result and '2099-05-08 09:00' in result
    for data in (review, dict(file=catalog.catalog(SPEC), preview='yes', csrf=review['csrf'])):
        items = json.loads(upload(server, browser, data)[2])['preview']['items']
        assert [bool(i['blocked']) for i in items] == [True, False, True]
    # Another teacher creating one of these variants invalidates the whole mixed selection.
    assert upload(server, browser, dict(save, creation_key='new-catalog-attempt-01', selection='0,1',
                                       schedule=save['schedule'].replace(',2@', ',1@')))[0] == 409
    assert len(service.list_drafts('come3105')) == 2


def test_catalog_is_exclusive_and_scoped_to_authorized_python_course(transfer):
    server, browser, service, original, dest, _ = transfer
    preview, save = _forms(original, dest)
    for fields in (preview, save):
        assert upload(server, browser, fields, authorization=None)[0] == 401
        assert upload(server, browser, fields, origin=None)[0] == 403
        assert upload(server, browser, dict(fields, csrf='bad'))[0] == 403
        for extra in (dict(file=original['file']), dict(catalog='count-85,count-85'),
                      dict(catalog=''), dict(catalog='x' * 33), dict(catalog=b'count-85'),
                      dict(catalog='<img src=x>'), dict(catalog='streak-70,count-85')):
            status, _, body = upload(server, browser, fields | extra)
            assert status == 400 and b'<img src=x>' not in body
    for path in (IMPORT, DEST + '/assignments/import'):
        fields = list(preview.items()) + ([('catalog', SPEC)] if path == IMPORT else [])
        mime, body = multipart(fields)
        assert send(server, path, body, mime, browser=browser)[0] == 400
    assert upload(server, browser, dict(preview, selection='0'))[0] == 400
    for extra in (dict(confirmed='no'), dict(catalog='count-80,streak-70,best-3'), dict(selection='1,1')):
        status, _, body = upload(server, browser, save | extra)
        assert status == 400 and b'data-restore-catalog' in body
    set_languages(browser, ('c', 'cpp'))
    assert upload(server, browser, preview)[0] == 404
    assert upload(server, browser, save)[0] == 404
    assert not service.list_drafts('come3105')


def test_catalog_damage_never_causes_a_default_import_or_a_zip_outage(transfer, monkeypatch):
    server, browser, service, original, dest, _ = transfer
    preview, save = _forms(original, dest)

    def missing():
        raise ValueError('점수 실습 예제를 불러올 수 없습니다.')

    monkeypatch.setattr(catalog, '_lessons', missing)
    status, _, body = download(server, IMPORT, browser=browser)
    assert status == 200 and '설치 파일 확인'.encode() in body
    assert upload(server, browser, preview)[0] == 400
    assert upload(server, browser, save)[0] == 400
    assert not service.list_drafts('come3105')
    assert upload(server, browser, original)[0] == 200
    assert upload(server, browser, dest)[0] == 303
