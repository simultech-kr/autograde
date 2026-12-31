"""Student workbench projections and private downloads, bound to web identity.

No IDE tokens are created. Every record is selected using the proved course
credential, and immutable submission receipts control result visibility.
"""
import hmac
import json
import re
from urllib.parse import quote

from .platform_grader import GradingError
from .platform_service import PlatformAPIError, PlatformFileResponse, PlatformResponse
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound, utc_iso
from .student_material_catalog import material_catalog
from .student_portal_data import published_attempt, submission_overview

MAX_HOME_COURSES = 20
MAX_HOME_ASSIGNMENTS = 20
_MATERIAL_SEARCH = re.compile(r'/student/api/course/([a-z0-9_-]{1,96})/materials/search')
_RECORDS = re.compile(r'/student/api/course/([a-z0-9_-]{1,96})/records')
_DETAIL = re.compile(r'/student/api/course/([a-z0-9_-]{1,96})/submissions/(bsub_[A-Za-z0-9_-]+)')
_ACK = re.compile(_DETAIL.pattern + '/guidance/acknowledge')
_SOURCE = re.compile(_DETAIL.pattern + '/source')
_DOWNLOAD = re.compile(r'/student/api/course/([a-z0-9_-]{1,96})/(materials|exam-papers)/((?:mat_|ep_)[A-Za-z0-9_-]+)/download')


def _json(status, result=None, *, code=None, message=None):
    return PlatformResponse(status, {'ok': True, 'result': result} if code is None else
        {'ok': False, 'error': {'code': code, 'message': message}},
        {'Content-Type': 'application/json; charset=utf-8'})


def _bounded(items, count, maximum_bytes):
    """Keep JSON comfortably below the browser's total response ceiling."""
    result, size = [], 0
    for item in items[:count]:
        encoded = len(json.dumps(item, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
        if size + encoded > maximum_bytes:
            break
        result.append(item)
        size += encoded
    return result, len(result) < len(items)


def _home(portal, cookies, account):
    rows = [row for row in portal.members.store.summary(account)
            if account['verified'] and row['enrolled'] and row['course_key'] in portal.services]
    courses = []
    grants = []
    for row in rows[:MAX_HOME_COURSES]:
        course = row['course_key']
        if portal.courses and not portal.courses.is_active(course):
            continue
        with portal.lock:
            key, session = portal._session(course, cookies)
        grants.append((course, key, session))
        overview = submission_overview(portal.services[course].state, session.credential,
                                       limit=MAX_HOME_ASSIGNMENTS, include_history=False)
        courses.append({'course_key': course, 'overview': {key: overview[key] for key in
            ('assignments', 'latest', 'assignments_truncated', 'latest_truncated', 'limit')}})
    courses, truncated = _bounded(courses, MAX_HOME_COURSES, 1024 * 1024)
    # Do not return a completed snapshot if its login was revoked during the read.
    for course, key, session in grants:
        portal._confirm_student_session(course, cookies, key, session)
    portal.members.session(cookies)
    return {'schema_version': 1, 'student_key': account['student_key'], 'server_time': utc_iso(),
            'courses': courses, 'courses_truncated': truncated or len(rows) > MAX_HOME_COURSES}


def published_feedback(state, credential, submission_id):
    _, payload = published_attempt(state, credential, submission_id, now=utc_iso())
    return payload


def acknowledge_form(state, session, submission_id, form):
    from .submission_guidance import acknowledge_guidance
    if not isinstance(form.get('csrf'), str) or not hmac.compare_digest(session.csrf.encode(), form['csrf'].encode()):
        raise PlatformAPIError(403, 'invalid_csrf', '학생 포털을 새로 열고 다시 확인하세요.')
    if (set(form) != {'csrf', 'revision'} or not isinstance(form['revision'], str)
            or not re.fullmatch(r'[1-9][0-9]{0,9}', form['revision'])):
        raise PlatformAPIError(400, 'invalid_revision', '피드백 버전을 다시 확인하세요.')
    return acknowledge_guidance(state, session.credential, submission_id, int(form['revision']))


def _download(portal, course, kind, identifier, session, form):
    if (set(form) != {'csrf', 'revision', 'file_revision'} or not all(isinstance(value, str) for value in form.values())
            or not hmac.compare_digest(session.csrf.encode(), form['csrf'].encode())):
        raise PlatformAPIError(403, 'invalid_csrf', '자료 목록을 새로고침한 뒤 다시 시도하세요.')
    if any(not re.fullmatch(r'[1-9][0-9]{0,9}', form[key]) for key in ('revision', 'file_revision')):
        raise PlatformAPIError(400, 'invalid_revision', '자료 버전을 확인할 수 없습니다. 목록을 새로고침하세요.')
    revision, file_revision = int(form['revision']), int(form['file_revision'])
    if kind == 'materials' and identifier.startswith('mat_') and portal.student_materials is not None:
        artifact, metadata = portal.student_materials.download_snapshot(course, identifier, session.credential.student_id,
            expected_revision=revision, expected_file_revision=file_revision)
        suffix, filename = metadata['format'], metadata['filename']
    elif kind == 'exam-papers' and identifier.startswith('ep_') and portal.exam_papers is not None:
        if file_revision != 1:
            raise PlatformConflict('자료 버전이 변경되었습니다.')
        artifact = portal.exam_papers.download(course, identifier, session.credential.student_id, expected_revision=revision)
        suffix, filename = 'pdf', identifier + '.pdf'
    else:
        raise PlatformNotFound()
    return PlatformFileResponse(200, artifact, 'application/pdf' if suffix == 'pdf' else 'application/zip', {
        'Content-Disposition': f'attachment; filename="material.{suffix}"; filename*=UTF-8\'\'{quote(filename, safe="")}',
    })


def request(portal, method, path, form, cookies, origin):
    detail, download = _DETAIL.fullmatch(path), _DOWNLOAD.fullmatch(path)
    search, ack = _MATERIAL_SEARCH.fullmatch(path), _ACK.fullmatch(path)
    records = _RECORDS.fullmatch(path)
    source = _SOURCE.fullmatch(path)
    form_route = download or search or ack or source
    home = path == '/student/api/home'
    if not (home or detail or form_route or records):
        return None
    if method != ('POST' if form_route else 'GET'):
        return _json(405, code='method_not_allowed', message='지원하지 않는 요청입니다.')
    if form_route and origin != portal.web_url:
        return _json(403, code='invalid_origin', message='학생 포털 주소에서 다시 시도하세요.')
    if portal.members is None:
        return _json(404, code='not_found', message='학생 포털을 사용할 수 없습니다.')
    try:
        _digest, _member, account = portal.members.session(cookies)
    except PlatformAccessDenied:
        return _json(401, code='login_required', message='로그인이 만료되었습니다. 다시 로그인하세요.')
    try:
        if not form_route and not records and form:
            return _json(400, code='invalid_request', message='불필요한 조회 조건이 있습니다.')
        if home:
            return _json(200, _home(portal, cookies, account))
        with portal.lock:
            course = (detail or form_route or records)[1]
            if course not in portal.services or portal.courses and not portal.courses.is_active(course):
                raise PlatformNotFound()
            key, session = portal._session(course, cookies)
            if ack:
                response = _json(200, acknowledge_form(portal.services[course].state, session, ack[2], form))
        # Reading large results and files must not block logout on a shared seat.
        if source:
            from .student_source import download as source_download
            response = source_download(portal, course, source[2], session, form)
        elif records:
            from .student_records import confirm_records, read_records
            try:
                page = read_records(portal.services[course].state, session.credential, form)
            except ValueError:
                return _json(400, code='invalid_request', message='조회 범위와 페이지를 다시 확인하세요.')
            response = _json(200, {**page, 'schema_version': 1, 'course_key': course,
                                   'student_key': session.credential.student_key,
                                   'csrf': session.csrf, 'server_time': utc_iso()})
        elif search:
            if not isinstance(form.get('csrf'), str) or not hmac.compare_digest(session.csrf.encode(), form['csrf'].encode()):
                return _json(403, code='invalid_csrf', message='학생 포털을 새로 열고 다시 검색하세요.')
            if (set(form) != {'csrf', 'query', 'format', 'page'} or not all(isinstance(value, str) for value in form.values())
                    or len(form['query']) > 200 or form['format'] not in ('all', 'pdf', 'zip')
                    or not re.fullmatch(r'[1-9][0-9]{0,8}', form['page'])):
                return _json(400, code='invalid_request', message='검색어, 파일 형식과 페이지를 확인하세요.')
            catalog = material_catalog(portal, course, session.credential, query=form['query'],
                                       file_format=form['format'], page=int(form['page']))
            response = _json(200, {'student_key': session.credential.student_key, 'course_key': course, **catalog})
        elif download:
            response = _download(portal, course, download[2], download[3], session, form)
        elif detail:
            response = _json(200, published_feedback(portal.services[course].state, session.credential, detail[2]))
        portal._confirm_student_session(course, cookies, key, session)
        if records:
            confirm_records(portal.services[course].state, session.credential, page)
            portal._confirm_student_session(course, cookies, key, session)
        return response
    except PlatformAPIError as exc:
        return _json(exc.status, code=exc.code, message=exc.safe_message)
    except PlatformAccessDenied:
        return _json(403, code='course_access_denied', message='수강 상태 또는 배포 기간이 변경되었습니다. 내 수업에서 확인하세요.')
    except PlatformNotFound:
        if records:
            return _json(404, code='records_unavailable', message='수업이나 과제의 기록을 현재 확인할 수 없습니다.')
        if ack:
            return _json(404, code='guidance_unavailable', message='현재 확인할 수 없는 피드백입니다.')
        return _json(404, code='result_not_available' if detail else 'not_found',
                     message='아직 공개되지 않았거나 현재 확인할 수 없는 결과입니다.' if detail else '배포 자료 또는 수업을 찾을 수 없습니다.')
    except PlatformConflict:
        if records:
            return _json(409, code='records_changed', message='기록이 변경되었습니다. 첫 페이지부터 다시 확인하세요.')
        if ack:
            return _json(409, code='guidance_changed', message='교수자 피드백이 변경되었습니다. 최신 내용을 다시 확인하세요.')
        return _json(409, code='material_changed', message='자료가 변경되었습니다. 목록을 새로고침한 뒤 다시 다운로드하세요.')
    except (GradingError, json.JSONDecodeError):
        return _json(503, code='result_unavailable', message='채점 결과의 형식을 확인할 수 없습니다. 잠시 후 다시 확인하고 반복되면 교수자에게 문의하세요.')
