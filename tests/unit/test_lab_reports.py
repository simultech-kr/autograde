"""Personal reports reuse the authenticated portal and the gradebook release gate."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
import json
from urllib.parse import urlencode

import pytest

from autograde import lab_reports, report_git
from test_python_web_submission import (COOKIE, COURSE, COURSE_PATH, DETAIL, RELEASE, SOURCE, WEB,
    assert_no_receipt, classroom, encode, form, grant, login, publish, read, request, running_server, submit)

PATH = DETAIL + '/report'


def configure(room, enabled=True, title=None):
    state = room.admin.state
    cfg = lab_reports.setting(state, COURSE, RELEASE)
    if title:
        cfg['blocks'][0]['title'] = title
    return lab_reports.configure(state, COURSE, RELEASE, enabled=enabled, version=cfg['version'],
                                 blocks=cfg['blocks'], actor='test')


def call(room, action='load', **fields):
    return submit(room, dict(csrf=room.csrf, action=action) | fields, path=PATH)


def result(response):
    assert response.status == 200, response.body
    return response.body['result']


def save(room, blocks, base='', version='1'):
    return call(room, 'save', base=base, template_version=version, blocks=encode(
        json.dumps(blocks, separators=(',', ':'), ensure_ascii=False).encode()))


@pytest.fixture
def room(classroom):
    classroom.cookies = login(classroom.portal)
    classroom.csrf = read(classroom)['csrf']
    configure(classroom)
    return classroom


def test_autosave_conflict_restore_no_receipt_and_pinned_template(room):
    for path in (COURSE_PATH, DETAIL):
        assert read(room, path)['overview']['assignments'][0]['report_enabled'] is True
    blank = result(call(room))
    assert not blank['history'] and blank['head'] == '' and blank['editable']
    blocks = blank['blocks'][::-1]
    blocks[0]['markdown'] = '## 실험 1\n**입력**과 출력'
    blocks.append(dict(id='extra_' + 'f' * 32, title='추가', prompt='', required=False, markdown='메모',
                       evidence=dict(kind='browser', source='print(input())', stdin='<code>', stdout='<code>\n')))
    first = result(save(room, blocks))
    assert first['blocks'] == blocks and first['head'] == first['commit']
    assert result(save(room, blocks)) == first
    assert result(save(room, blocks, first['head'])) == first
    configure(room, title='변경한 제목')
    assert result(call(room)) == first
    next_blocks = deepcopy(blocks)
    next_blocks[0]['markdown'] = '다른 관찰'
    assert save(room, next_blocks).status == 409
    second = result(save(room, next_blocks, first['head']))
    old = result(call(room, 'version', commit=first['head']))
    assert old['head'] == second['head'] and old['blocks'] == blocks
    restored = result(save(room, blocks, second['head']))
    assert [v['version'] for v in restored['history']] == [3, 2, 1]
    assert len({v['commit'] for v in restored['history']}) == 3
    configure(room, enabled=False)
    assert 'report_enabled' not in read(room)['overview']['assignments'][0]
    assert call(room).status == 404 and save(room, blocks, restored['head']).status == 404
    configure(room)
    assert result(call(room))['blocks'] == blocks
    room.cookies = login(room.portal, key='990002', personal=True)
    room.csrf = read(room)['csrf']
    fresh = result(call(room))
    assert fresh['blocks'][0]['title'] == '변경한 제목' and fresh['template_version'] == 4
    assert save(room, blank['blocks']).status == 409 and not fresh['head']
    assert_no_receipt(room)


def test_two_tabs_only_one_head_and_failure_rolls_back(room, monkeypatch):
    blank = result(call(room))['blocks']

    def race(n):
        blocks = deepcopy(blank)
        blocks[0]['markdown'] = str(n)
        return save(room, blocks)

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(v.status for v in workers.map(race, range(2))) == [200, 409]
    current = result(call(room))
    with room.admin.state._connection() as db:
        count = db.execute('SELECT COUNT(*) FROM lab_report_objects').fetchone()[0]
    with monkeypatch.context() as patch:
        patch.setattr(lab_reports, '_MAX_REPOSITORY', 1)
        assert save(room, blank, current['head']).status == 413
    with monkeypatch.context() as patch:
        patch.setattr(report_git, '_MAX_OBJECTS', count)
        assert save(room, blank, current['head']).status == 413
    assert call(room, 'export', commit=current['head']).status == 200
    assert result(call(room)) == current
    with room.admin.state._connection() as db:
        assert db.execute('SELECT COUNT(*) FROM lab_report_objects').fetchone()[0] == count


def test_evidence_binds_exact_receipt_grade_and_owner(room):
    grant(room)
    fields = form(room)
    sid = submit(room, fields).body['result']['submission_id']
    proof = dict(kind='submission', submission_id=sid)
    card = result(call(room, 'source', submission_id=sid))['evidence']
    assert card['source'].encode() == SOURCE and card['score'] is None
    blocks = result(call(room))['blocks']
    blocks[1]['evidence'] = proof | {'score': 4, 'source': 'forged'}
    assert save(room, blocks).status == 400
    blocks[1]['evidence'] = proof
    initial = result(save(room, blocks))
    assert initial['blocks'][1]['evidence'] == card
    state = room.admin.state
    state.transition_bundle_submission(sid, 'queued')
    state.transition_bundle_submission(sid, 'running')
    state.record_bundle_graded_result(sid, result_id='result_01', score=3, max_score=4)
    assert result(call(room))['blocks'][1]['evidence']['score'] is None
    state.publish_bundle_result(sid)
    other = submit(room, fields | {'request_id': 'b' * 32, 'source': encode(b'print(99)')})
    assert other.status == 202
    active = result(call(room))
    assert active['head'] == initial['head']
    assert active['submissions'][0]['version'] == 2 and active['submissions'][0]['score'] is None
    assert active['blocks'][1]['evidence'] == card | dict(score=3, max_score=4)
    with state._connection() as db:
        scope = db.execute('SELECT scope FROM lab_report_revisions').fetchone()[0]
        files = report_git.read(db, scope, active['head'])
        assert files['evidence/part_2.py'] == SOURCE
        assert b'score' not in files['report.json'] and b'student' not in files['report.json']
    room.cookies = login(room.portal, key='990002')
    room.csrf = read(room)['csrf']
    assert not result(call(room))['submissions']
    assert call(room, 'source', submission_id=sid).status == 404
    assert save(room, blocks).status == 404
    for action in ('version', 'export'):
        assert call(room, action, commit=initial['head']).status == 404


def test_access_and_deadline(room, monkeypatch):
    assert call(room, csrf='stale').status == 403
    for kwargs, expected in ((dict(origin='https://other.example'), 403), (dict(cookies={}), 401)):
        assert submit(room, dict(csrf=room.csrf, action='load'), path=PATH, **kwargs).status == expected
    assert room.portal.portal_request('GET', PATH, {}, room.cookies).status == 405
    assert call(room, 'version', commit='..').status == 400
    data = result(call(room))
    first = result(save(room, data['blocks']))
    monkeypatch.setattr(room.service, '_now', lambda: datetime(2099, 1, 1, tzinfo=timezone.utc))
    assert not result(call(room))['editable']
    assert call(room, 'export', commit=first['head']).status == 200
    response = save(room, data['blocks'], first['head'])
    assert response.status == 403 and response.body['error']['code'] == 'report_closed'
    with room.admin.state._write() as db:
        db.execute("UPDATE bundle_assignment_releases SET active=0")
    assert call(room).status == 404
    assert call(room, 'export', commit=first['head']).status == 404


def test_reject_unsafe_or_ambiguous_content_and_tampered_template(room):
    blocks = result(call(room))['blocks']
    invalid = [blocks[:-1], blocks + [blocks[0]], [{}], None]
    for changes in (dict(id='../main.py'), dict(title='제목 바꾸기'), dict(required=1), dict(prompt='대체'),
                    dict(markdown='a\x00b'), dict(markdown='가' * 3000), dict(evidence={}),
                    dict(evidence=dict(kind='browser', source='x', stdin='', stdout='', score=3))):
        invalid.append([blocks[0] | changes, *blocks[1:]])
    invalid.append([b | dict(evidence=dict(kind='browser', source='x', stdin='', stdout='')) for b in blocks])
    for data in invalid:
        assert save(room, data).status == 400
    for data in ('a', encode(b'{"x": 1, "x": 2}'), encode(b'\xff'), encode(b'[' * 5000)):
        assert call(room, 'save', base='', template_version='1', blocks=data).status == 400
    assert not result(call(room))['history']


def test_real_http_full_size_and_export_are_private(room):
    blocks = result(call(room))['blocks']
    for b in blocks:
        b['markdown'] = '가' * 2700
    blocks[0]['evidence'] = dict(kind='browser', source='a' * 5200, stdin='', stdout='')
    body = urlencode(dict(action='save', base='', template_version=1, csrf=room.csrf, blocks=encode(
        json.dumps(blocks, ensure_ascii=False).encode()))).encode()
    assert 60 * 1024 < len(body) <= 65536
    headers = {'Content-Type': 'application/x-www-form-urlencoded', 'Origin': WEB,
               'Cookie': COOKIE + '=' + room.cookies[COOKIE]}
    with running_server(room.portal, public_base_url=WEB) as server:
        status, response, payload = request(server, 'POST', PATH, body=body, headers=headers)
        assert status == 200 and 'no-store' in response['cache-control']
        commit = json.loads(payload)['result']['head']
        body = urlencode(dict(action='export', commit=commit, csrf=room.csrf)).encode()
        status, response, payload = request(server, 'POST', PATH, body=body, headers=headers)
        assert status == 200 and payload[:2] == b'PK'
        assert 'no-store' in response['cache-control'] and 'attachment' in response['content-disposition']
