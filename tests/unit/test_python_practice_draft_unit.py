"""The practice editor owns one private main.py per student and assignment."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import re
from urllib.parse import urlencode

import pytest

from autograde import python_practice_store
from test_python_lab_sharing import permission
from test_python_web_submission import (
    API, COOKIE, COURSE, COURSE_PATH, DETAIL, KEY, RELEASE, SOURCE, WEB, assert_no_receipt,
    classroom, enabled, practice, publish,  # noqa: F401
    encode, form, grant, login, open_session, read, request, running_server, submit,
)

URL = DETAIL + '/practice-draft'


def call(room, action, version=None, *, source=SOURCE, override=None, **kwargs):
    fields = form(room)
    data = dict(action=action, revision=fields['revision'], csrf=fields['csrf'])
    if version is not None:
        data['version'] = version
    if action == 'save':
        data['source'] = encode(source)
    return submit(room, data | (override or {}), path=URL, **kwargs)


def get(response):
    assert response.status == 200, response.body.get("error")
    return response.body['result']


def draft(response):
    return get(response)['practice_draft']


def test_save_reopen_delete_without_official_submission_or_exposing_source(practice):
    room = practice
    assert draft(call(room, 'status')) is None
    fields = form(room)
    saved = get(call(room, 'save', 'none'))
    info = saved['practice_draft']
    assert set(info) == {'version', 'saved_at'} and info['saved_at'].endswith('Z')
    token = info['version']
    assert re.fullmatch('[0-9a-f]{32}', token)
    assert saved == dict(schema_version=1, student_key=KEY, course_key=COURSE, assignment_id=RELEASE,
                         revision=fields['revision'], practice_draft=info)
    assert get(call(room, 'status')) == saved
    for path in [DETAIL, COURSE_PATH]:
        data = read(room, path)
        item, = data['overview']['assignments']
        assert item['practice_draft'] == info
        assert not item['has_submission'] and not data['overview']['latest']
        assert encode(SOURCE) not in str(data) and 'source' not in str(data)
    room.portal._revoke_browser_sessions(room.cookies)
    room.cookies = open_session(room.portal, KEY)
    assert call(room, 'restore', token, override={'csrf':fields['csrf']}).status == 403
    assert get(call(room, 'restore', token)) == saved | {'source':encode(SOURCE)}
    assert draft(call(room, 'delete', token)) is None
    assert draft(call(room, 'status')) is None
    for action in ('save', 'restore', 'delete'):
        assert call(room, action, token).status == 409
    assert_no_receipt(room)


def test_another_student_cannot_read_change_or_remove_a_draft(practice):
    room = practice
    info = draft(call(room, 'save', 'none'))
    mine = room.cookies
    room.cookies = login(room.portal, key='990002')
    assert draft(call(room, 'status')) is None
    assert read(room)['overview']['assignments'][0]['practice_draft'] is None
    for action in ('save', 'restore', 'delete'):
        denied = call(room, action, info['version'])
        assert denied.status == 409 and denied.body['error']['code'] == 'draft_changed'
        assert encode(SOURCE) not in str(denied.body)
    other = draft(call(room, 'save', 'none', source=b'# other'))
    room.cookies = mine
    assert get(call(room, 'restore', info['version']))['source'] == encode(SOURCE)
    assert call(room, 'restore', other['version']).status == 409
    assert_no_receipt(room)


def test_wrong_scope_and_invalid_forms_never_stage_code(practice):
    room = practice
    assert room.portal.portal_request('GET', URL, {}, room.cookies).status == 405
    assert call(room, 'status', origin=API).status == 403
    assert call(room, 'status', cookies={}).status == 401
    assert call(room, 'save', 'none', override={'csrf':'bad'}).status == 403
    assert call(room, 'save', 'none', override={'revision':'f'*64}).status == 409
    fields = form(room)
    base = dict(csrf=fields['csrf'], revision=fields['revision'], version='none', action='save', source=encode(SOURCE))
    assert submit(room, base, path=URL.replace(RELEASE, 'other')).status in {404,409}
    for change in ({'student_key':KEY}, {'course_key':COURSE}, {'action':'submit'}, {'version':'*'},
                   {'source':False}, {'csrf':4}, {'revision':'oops'}):
        assert submit(room, base | change, path=URL).status == 400
    for key in base:
        assert submit(room, {k:v for k,v in base.items() if k != key}, path=URL).status == 400
    for action in ('status', 'restore', 'delete'):
        assert submit(room, base | {'version':'1'*32, 'action':action}, path=URL).status == 400
    for raw in (b'', b'\x00', b'\xef\xbb\xbfprint()', b'\xff'):
        assert call(room, 'save', 'none', source=raw).status == 422
    assert call(room, 'save', 'none', source=b'x'*32769).status == 413
    assert draft(call(room, 'status')) is None
    assert_no_receipt(room)


def test_conflicting_saves_never_overwrite_a_newer_version(practice):
    room = practice
    for expected in ('none', 'update'):
        version = 'none' if expected == 'none' else draft(call(room, 'status'))['version']
        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = [pool.submit(call, room, 'save', version, source=raw) for raw in (SOURCE, b'# second tab')]
            results = [r.result(10) for r in attempts]
        assert sorted(r.status for r in results) == [200,409]
        winner = next(i for i,r in enumerate(results) if r.status == 200)
        latest = draft(results[winner])
        assert latest['version'] != version and draft(call(room, 'status')) == latest
        assert get(call(room, 'restore', latest['version']))['source'] == encode((SOURCE, b'# second tab')[winner])
    assert_no_receipt(room)


def test_deadline_extension_keeps_code_but_invalidates_open_editor(practice):
    room = practice
    revision = form(room)['revision']
    info = draft(call(room, 'save', 'none'))
    room.admin.extend_deadline(COURSE, RELEASE, '2099-02-01T00:00:00Z', 'makeup')
    assert revision != form(room)['revision']
    assert call(room, 'save', info['version'], override={'revision':revision}).status == 409
    assert draft(call(room, 'status')) == info
    assert get(call(room, 'restore', info['version']))['source'] == encode(SOURCE)
    assert_no_receipt(room)


@pytest.mark.parametrize('classroom', ['score_only', 'manual', 'after_deadline'], indirect=True)
def test_restricted_results_never_enable_private_practice(practice):
    assert 'practice_draft' not in read(practice)['overview']['assignments'][0]
    response = call(practice, 'save', 'none')
    assert response.status == 409 and response.body['error']['code'] == 'practice_changed'
    assert_no_receipt(practice)


def test_grants_and_deadline_are_checked_on_each_request(practice):
    room = practice
    version = draft(call(room, 'save', 'none'))['version']
    pair = room.admin, room.service.bundle_store
    fields = form(room)
    fields = dict(action='restore', csrf=fields['csrf'], revision=fields['revision'], version=version)
    permission(pair, False)
    assert 'practice_draft' not in read(room)['overview']['assignments'][0]
    assert submit(room, fields, path=URL).status == 409
    permission(pair)
    assert get(submit(room, fields, path=URL))['source'] == encode(SOURCE)
    grant(room, False)
    assert submit(room, fields, path=URL).status == 409
    grant(room)
    assert draft(call(room, 'status')) is None
    assert call(room, 'restore', version).status == 409
    new = draft(call(room, 'save', 'none', source=b'# fresh'))
    fields.update(revision=form(room)['revision'], version=new['version'])
    room.service._now = lambda: datetime(2099, 1, 1, tzinfo=timezone.utc)
    for action in ('status','restore','delete','save'):
        data = fields | {'action':action}
        if action == 'save':
            data['source'] = encode(SOURCE)
        response = submit(room, data, path=URL)
        assert response.status == 409 and 'source' not in str(response.body)
    assert_no_receipt(room)


def test_lost_session_while_saving_rolls_back_private_code(practice, monkeypatch):
    room = practice
    original = python_practice_store.save

    def expire(*args):
        value = original(*args)
        end = room.portal.clock() + 601
        room.portal.clock = lambda: end
        return value

    monkeypatch.setattr(python_practice_store, 'save', expire)
    assert call(room, 'save', 'none').status == 403
    with room.admin.state._connection() as db:
        assert not db.execute('SELECT 1 FROM python_practice_drafts').fetchone()
    assert_no_receipt(room)


def test_largest_draft_round_trip_and_no_cache_on_real_http(practice):
    room = practice
    fields = form(room)
    data = dict(csrf=fields['csrf'], revision=fields['revision'])
    code = encode(b'#' + b'x'*32767)
    headers = {'Content-Type':'application/x-www-form-urlencoded', 'Origin':WEB,
               'Cookie':COOKIE + '=' + room.cookies[COOKIE]}
    with running_server(room.portal, public_base_url=WEB) as server:
        def post(**values):
            status, response, body = request(server, 'POST', URL, body=urlencode(data | values).encode(), headers=headers)
            assert status == 200 and 'no-store' in response['cache-control']
            return json.loads(body)['result']
        latest = post(action='save', version='none', source=code)
        assert 'source' not in latest and latest == post(action='status')
        assert post(action='restore', version=latest['practice_draft']['version'])['source'] == code
    assert_no_receipt(room)
