"""Cross-section authoring via instructor HTTP, including stale and revoked forms."""
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from autograde import assignment_transfer
from autograde.instructor_identity import InstructorIdentityStore
from test_instructor_personal_auth import PASSWORD, basic
from test_instructor_python import isolated, set_languages
from test_instructor_upload_http import download, http_setup, send
from test_instructor_web import AUTH, Forms, setup


SOURCE, TARGET = 'come2201', 'come3105'
PATH = f'/courses/{TARGET}/instructor/assignments/from-course'
CONTEXT = {'q': '연습 & 실습', 'visibility': 'draft', 'page': '2'}


def view(env, authorization=AUTH, **params):
    server, browser, _ = env
    return download(server, PATH + ('?' + urlencode(params) if params else ''),
                    browser=browser, authorization=authorization)


def save(env, fields, **options):
    server, browser, _ = env
    return send(server, PATH, urlencode(fields).encode(), 'application/x-www-form-urlencoded',
                browser=browser, **options)


def posted_form(html):
    form, = [f for f in Forms(html.decode()).forms if f.get('data-form-kind') == 'course-transfer']
    assert form['method'] == 'post' and form['action'] == PATH
    return dict(form['fields'], confirm='yes', no_deadline='yes')


def assignment(env, key='transfer-source-001'):
    return env[2].create_python_workshop(SOURCE, creation_key=key, preset='python-addition')


def review(env, item, authorization=AUTH):
    code, headers, html = view(env, authorization, source=SOURCE, item=item['draft_id'],
                               keyword='정수', source_page='1', **CONTEXT)
    assert code == 200 and headers['Cache-Control'] == 'no-store', html[:300]
    if 'Set-Cookie' in headers:
        key, value = headers['Set-Cookie'].split(';', 1)[0].split('=', 1)
        env[1].cookies = {key: value}
    return posted_form(html)


def test_server_review_after_edit_reconfirms_retains_deadline_and_is_idempotent(isolated):
    _, _, admin = isolated
    original = assignment(isolated)
    fields = review(isolated, original)
    admin.update_draft(SOURCE, original['draft_id'], original['revision'], title='수정한 <새 과제>')
    fields.pop('no_deadline')
    fields['due_at'] = '2099-12-02T13:50'
    code, _, body = save(isolated, fields)
    assert code == 400 and not admin.list_drafts(TARGET)
    html = body.decode()
    assert '변경되었습니다' in html and '수정한 &lt;새 과제&gt;' in html
    assert 'value="2099-12-02T13:50"' in html and 'name="confirm" value="yes" required' in html
    retry = posted_form(body)
    assert retry['review_sha256'] != fields['review_sha256']
    assert save(isolated, dict(retry, confirm=''))[0] == 400
    assert not admin.list_drafts(TARGET)
    retry.pop('no_deadline')
    retry['due_at'] = fields['due_at']
    status, headers, _ = save(isolated, retry)
    assert status == 303 and save(isolated, retry)[1]['Location'] == headers['Location']
    draft, = admin.list_drafts(TARGET)
    url = urlsplit(headers['Location'])
    assert url.path == f'/courses/{TARGET}/instructor/drafts/' + draft['draft_id']
    assert parse_qs(url.query) == {k: [v] for k, v in CONTEXT.items()}
    assert admin.get_draft(TARGET, draft['draft_id'])['due_at'] == '2099-12-02T04:50:00.000000Z'


def test_transfer_needs_login_csrf_origin_and_server_selected_draft(isolated):
    original = assignment(isolated)
    fields = review(isolated, original)
    assert view(isolated, None)[0] == 401
    assert save(isolated, fields, origin=None)[0] == 403
    assert save(isolated, fields, authorization=None)[0] == 401
    assert save(isolated, dict(fields, csrf='wrong'))[0] == 403
    for change in (dict(source=TARGET), dict(item=''), dict(source=''), dict(item='unknown'),
                   dict(item='../somewhere'), dict(file='unexpected'), dict(publish='yes')):
        assert save(isolated, fields | change)[0] in (400, 404)
    for change in (dict(review_sha256='f' * 64), dict(no_deadline=''), dict(confirm='no'),
                   dict(due_at='2099-12-02T13:50'), dict(creation_key='bad')):
        assert save(isolated, fields | change)[0] == 400
    assert not isolated[2].list_drafts(TARGET)
    assert save(isolated, fields)[0] == 303
    draft, = isolated[2].list_drafts(TARGET)
    assert draft['visibility'] == 'draft' and draft['due_at'] is None


def test_list_pagination_search_no_reflected_html_and_restricted_language(isolated):
    _, browser, admin = isolated
    for i in range(13):
        item = assignment(isolated, f'pagination-example-{i}')
    first = view(isolated, source=SOURCE, keyword='정수', **CONTEXT)[2].decode()
    assert first.count('data-source-item') == 12 and 'source_page=2' in first
    last = view(isolated, source=SOURCE, keyword='정수', source_page='99')[2].decode()
    assert last.count('data-source-item') == 1 and '2 / 2 페이지' in last
    for term in ('%', '_', '<svg onload="1">'):
        result = view(isolated, source=SOURCE, keyword=term)[2].decode()
        assert '일치하는 과제가 없습니다' in result and '<svg onload=' not in result
    fields = review(isolated, item)
    set_languages(browser, ('c', 'cpp'))
    assert b'data-source-item' not in view(isolated, source=SOURCE)[2]
    assert view(isolated, source=SOURCE, item=item['draft_id'])[0] == 400
    assert save(isolated, fields)[0] == 400 and not admin.list_drafts(TARGET)


def setup_identity(env, tmp_path, role='instructor', sources=(SOURCE, TARGET)):
    accounts = InstructorIdentityStore(tmp_path / 'identities.sqlite3')
    accounts.initialize()
    accounts.create('teacher', '교수자', role, PASSWORD)
    for key in sources:
        accounts.set_grant('teacher', key, allowed=True)
    env[1].web.identities = accounts
    return accounts


@pytest.mark.parametrize('role,scope,status', [
    ('instructor', (TARGET,), 404), ('instructor', (SOURCE,), 404),
    ('assistant', (SOURCE, TARGET), 403), ('evaluator', (SOURCE, TARGET), 403),
])
def test_no_review_outside_both_write_scopes(isolated, tmp_path, role, scope, status):
    original = assignment(isolated)
    setup_identity(isolated, tmp_path, role, scope)
    code, _, html = view(isolated, basic('teacher'), source=SOURCE, item=original['draft_id'])
    assert code == status and original['title'] not in html.decode()
    if scope == (TARGET,):
        code, _, html = view(isolated, basic('teacher'))
        assert code == 200 and '접근할 수 있는 다른 수업이 없습니다' in html.decode()
    assert not isolated[2].list_drafts(TARGET)


@pytest.mark.parametrize('revoked', [SOURCE, TARGET])
def test_permissions_rechecked_after_read_and_before_creation(isolated, tmp_path, monkeypatch, revoked):
    original = assignment(isolated)
    accounts = setup_identity(isolated, tmp_path)
    fields = review(isolated, original, basic('teacher'))
    validate = assignment_transfer._validate

    def lose_grant(*args):
        result = validate(*args)
        accounts.set_grant('teacher', revoked, allowed=False)
        return result

    monkeypatch.setattr(assignment_transfer, '_validate', lose_grant)
    assert save(isolated, fields, authorization=basic('teacher'))[0] == 403
    assert not isolated[2].list_drafts(TARGET)


def test_destination_rename_requires_review_and_new_consent(isolated):
    _, browser, admin = isolated
    original = assignment(isolated)
    saved = review(isolated, original)
    browser.web.courses.update_course(TARGET, name='Python 신규 분반')
    code, _, body = save(isolated, saved)
    assert code == 400 and not admin.list_drafts(TARGET)
    assert '변경되었습니다' in body.decode() and 'Python 신규 분반' in body.decode()
    renewed = posted_form(body)
    assert renewed['review_sha256'] != saved['review_sha256']
    assert save(isolated, renewed)[0] == 303
    assert len(admin.list_drafts(TARGET)) == 1


def test_same_title_drafts_distinguishable_by_escaped_student_instructions(isolated):
    admin = isolated[2]
    for key in ('variant-left', 'variant-right'):
        original = assignment(isolated, f'copy-match-{key}')
        admin.update_draft(SOURCE, original['draft_id'], original['revision'],
                           description=f'{key} <img src="x">')
    drafts = admin.list_drafts(SOURCE)
    assert len(drafts) == 2 and drafts[0]['title'] == drafts[1]['title']
    for draft in drafts:
        status, _, raw = view(isolated, source=SOURCE, item=draft['draft_id'])
        assert status == 200
        html = raw.decode()
        assert '학생용 문제 설명 확인' in html and '<img src="x">' not in html
        assert ' &lt;img src=&quot;x&quot;&gt;' in html
        assert ('variant-left' in html) != ('variant-right' in html)
