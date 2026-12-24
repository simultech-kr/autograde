"""HTTP review uses only public feedback and exact, previewable submitted lines."""
from dataclasses import asdict
import json
import re

import pytest

from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.instructor_web import InstructorWeb
from test_course_portal import WEB, connect, cookie, csrf, login, portal, request
from test_instructor_submission_review import AUTH, BASE, submit


def grade(portal, sid, *, line=2, path='main.py', extra=(), publish=True):
    state = portal[2]['come3105'].state
    state.transition_bundle_submission(sid, 'queued')
    state.transition_bundle_submission(sid, 'running')
    place = dict(path=path, line=line, column=3)
    state.record_bundle_graded_result(sid, result_id='bres_' + sid, score=0, max_score=10, rubric={
        'compile': {'title': '문법 검사', 'status': 'passed'},
        'case_1': dict(status='failed', title='경계 <em>입력</em>', feedback='계산 <b>확인</b>',
                       hint='계산식의 <tag> 확인', score=0, max_score=10, stderr='private-error',
                       expected='private-answer', **place),
    }, diagnostics=[
        dict(message='계산식의 <tag> 확인', **place),
        dict(message='메모 <script>invalid</script> token=private-token', raw='private-trace', **place),
        *extra,
    ])
    if publish:
        state.publish_bundle_result(sid)


def review(portal, sid, suffix='', status=200):
    code, headers, body = request(portal[0], f'{BASE}/{sid}{suffix}', authorization=AUTH)
    assert code == status and 'no-store' in headers['Cache-Control']
    html = body.decode()
    for private in ('private-error', 'private-answer', 'private-trace', 'private-token', str(portal[4].root)):
        assert private not in html
    for anchor in re.findall(r'href="#(source-line-[0-9]+)"', html):
        assert html.count(f'id="{anchor}"') == 1
    return html


@pytest.mark.parametrize('shell', [False, True])
def test_published_hints_open_the_right_escaped_line_only_for_instructors(portal, tmp_path, shell):
    web, _, services, facade, _ = portal
    service = services['come3105']
    if shell:
        facade.instructor = InstructorWeb(
            CourseAdminService(service.state), EnrollmentAdminService(service.state, b'p' * 32), None,
            authorize=service._authorize_instructor, secret=b'p' * 32, web_url=WEB,
            submission_review=lambda key, auth, sid, index: services[key].instructor_submission_page(
                auth, sid, index, fragment=True))
    source = '\ufeff# 설명\r\n  print("<from-source>")\r\n'.encode()
    sid, token, _ = submit(portal, tmp_path, {'main.py': source})
    grade(portal, sid, publish=False)
    for suffix in ('', '/files/0'):
        page = review(portal, sid, suffix)
        assert '아직 공개되지 않았습니다' in page
        assert '계산식의' not in page and 'source-line-2' not in page
    service.state.publish_bundle_result(sid)
    url = f'{BASE}/{sid}'
    for route, credentials, status in [(url, {}, 401), (url, {'token': token}, 401),
            (url.replace('come3105', 'come2201'), {'authorization': AUTH}, 404)]:
        code, _, raw = request(web, route, **credentials)
        assert code == status and '계산식의'.encode() not in raw and b'from-source' not in raw
        assert token.encode() not in raw
    for suffix in ('', '/files/0'):
        page = review(portal, sid, suffix)
        assert token not in page and '<script>invalid</script>' not in page and '<from-source>' not in page
        assert '경계 &lt;em&gt;입력&lt;/em&gt;' in page and '계산 &lt;b&gt;확인&lt;/b&gt;' in page
        assert '메모 &lt;script&gt;invalid&lt;/script&gt;' in page and '[REDACTED]' in page
        assert page.count('계산식의 &lt;tag&gt; 확인') == 1
        assert 'href="#source-line-2">main.py:2:3</a>' in page
        assert re.search(r'id="source-line-2"[^>]*> *2 \|   print\(&quot;&lt;from-source&gt;&quot;\)</span>', page)
        assert 'id="source-line-1"' not in page
    with service.state._write() as db:
        db.execute("UPDATE platform_enrollments SET active=0 WHERE course_key='come3105'")
    page = review(portal, sid, '/files/0')
    assert '계산식의' not in page and 'source-line-2' not in page and 'from-source' in page


def test_score_only_does_not_reveal_criteria_or_diagnostics_even_when_viewing_the_file(portal, tmp_path):
    web, api, services, _, store = portal
    state = services['come3105'].state
    assignment = asdict(state.get_bundle_assignment('asn_come3105'))
    del assignment['created_at'], assignment['updated_at']
    assignment.update(assignment_id='asn_points', assignment_key='points', result_policy='score_only')
    state.register_bundle_assignment_release(**assignment)
    status, headers, page = login(web, 'come3105')
    assert status == 200
    status, _, body = request(web, '/courses/come3105/claims', method='POST', cookie=cookie(headers),
                              origin=WEB, data={'csrf': csrf(page), 'assignment_id': 'asn_points'})
    assert status == 200
    _, session = connect(api, re.search(rb'<code>(AK1-[A-Z0-9-]+)</code>', body)[1].decode())
    source = tmp_path / 'points'
    source.mkdir()
    (source / 'main.py').write_text('a = 1\nprint(a)\n')
    bundle = store.create_from_directory(source, kind='submission')
    status, _, body = request(api, '/v1/assignments/asn_points/submissions', method='POST',
                              token=session['access_token'], raw=bundle.path.read_bytes())
    assert status == 202
    sid = json.loads(body)['submission']['submission_id']
    grade(portal, sid)
    for suffix in ('', '/files/0'):
        page = review(portal, sid, suffix)
        assert '점수만 공개' in page and '0 / 10' in page
        for text in ('계산식의', '경계 &lt;em', '메모 &lt;script', 'review-case-1', 'source-line-2', 'main.py:2'):
            assert text not in page


def test_file_selection_does_not_apply_diagnostics_to_an_unrelated_line(portal, tmp_path):
    sid, _, bundle = submit(portal, tmp_path, {'main.py': b'run()\n# wrong file\n',
                                              'util.py': b'load()\n# right file\n'})
    index = {entry.path: i for i, entry in enumerate(bundle.metadata.files)}
    grade(portal, sid, path='util.py', extra=[
        dict(message='없는 경로', path='missing/util.py', line=1),
        dict(message='경로 없는 진단', line=1),
        dict(message='잘못된 경로', path='https://test.invalid/source', line=1),
    ])
    page = review(portal, sid)
    assert 'right file' in page and 'wrong file' not in page and 'href="#source-line-2"' in page
    assert 'id="source-line-1"' not in page and 'test.invalid' not in page
    assert '없는 경로' in page and '경로 없는 진단' in page and '잘못된 경로' in page
    assert 'missing/util.py:1</span>' in page
    page = review(portal, sid, f'/files/{index["main.py"]}')
    assert 'wrong file' in page and 'right file' not in page and 'id="source-line-' not in page
    assert f'href="{BASE}/{sid}/files/{index["util.py"]}#review-source">util.py:2:3</a>' in page


def test_line_cap_does_not_generate_a_link_to_an_omitted_line(portal, tmp_path):
    source = b'#\n' * 4999 + b'# final visible line\n# omitted line\n'
    sid, _, _ = submit(portal, tmp_path, {'main.py': source})
    grade(portal, sid, line=5000, extra=[dict(message='다음 줄도 확인', path='main.py', line=5001)])
    page = review(portal, sid)
    assert '5,000줄' in page and 'final visible line' in page and 'omitted line' not in page
    assert 'href="#source-line-5000"' in page and 'source-line-5001' not in page
    assert 'main.py:5001</span>' in page


@pytest.mark.parametrize('content, notice', [
    (b'#\n\x00hidden', '바이너리'), (b'#\n\xffhidden', 'UTF-8'),
    (b'#\n' + b'x' * (256 * 1024 - 1), '256 KiB를 초과'),
    (b'#\n' + b'<' * (256 * 1024 - 2), '일부만 표시'),
])
def test_unpreviewable_and_partially_rendered_lines_have_no_jump_target(portal, tmp_path, content, notice):
    sid, _, _ = submit(portal, tmp_path, {'main.py': content})
    grade(portal, sid)
    page = review(portal, sid)
    assert notice in page and 'main.py:2:3</span>' in page
    assert 'source-line-2' not in page and '계산식의' in page
    assert f'href="{BASE}/{sid}/files/0/download"' in page
    preview = re.search(r'<pre class="source-code"[^>]*><code>(.*?)</code></pre>', page, re.S)
    if preview:
        assert len(preview[1].encode()) <= 256 * 1024


def test_unavailable_bundle_returns_a_safe_recoverable_page(portal, tmp_path, monkeypatch):
    sid, _, _ = submit(portal, tmp_path, {'main.py': b'#\nprint("student-example")\n'})
    grade(portal, sid)

    def unavailable(_digest):
        raise OSError('private-backend/location')

    monkeypatch.setattr(portal[4], 'get', unavailable)
    for suffix in ('', '/files/0'):
        page = review(portal, sid, suffix, status=503)
        assert '제출 원본을 읽을 수 없습니다' in page and 'review-history' in page
        for text in ('private-backend', '계산식의', 'student-example', 'source-line-2'):
            assert text not in page
