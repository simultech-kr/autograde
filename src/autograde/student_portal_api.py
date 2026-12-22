"""Cookie-bound course projection for the student Next.js shell.

The browser gets only its own public results. This adapter neither creates an
IDE bearer token nor exposes grader paths, private feedback or another student.
"""
import hmac
import re

from .platform_service import PlatformAPIError, PlatformBinaryResponse, PlatformResponse
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound, utc_iso
from .student_portal_data import submission_overview

_PATH = re.compile(r'/student/api/course/([a-z0-9_-]{1,96})(?:(/claims)|/assignments/([A-Za-z0-9_-]{1,256}))?')


def _json(status, result=None, *, code=None, message=None):
    body = ({'ok': True, 'result': result} if code is None else
            {'ok': False, 'error': {'code': code, 'message': message}})
    return PlatformResponse(status, body, {'Content-Type': 'application/json; charset=utf-8'})


def request(portal, method, path, form, cookies, origin):
    from . import lab_reports, python_lab_sharing, python_web_policy, python_web_submission, report_git
    report = lab_reports.API.fullmatch(path)
    if report:
        if method != 'POST':
            return _json(405, code='method_not_allowed', message='과제 화면에서 보고서를 여세요.')
        if origin != portal.web_url:
            return _json(403, code='invalid_origin', message='학생 포털 주소에서 다시 시도하세요.')
        try:
            result = lab_reports.request(portal, *report.groups(), cookies, form)
            return result if isinstance(result, PlatformBinaryResponse) else _json(200, result)
        except PlatformAPIError as exc:
            return _json(exc.status, code=exc.code, message=exc.safe_message)
        except PlatformNotFound:
            return _json(404, code='report_not_found', message='보고서 또는 연결할 제출본을 찾을 수 없습니다.')
        except PlatformAccessDenied:
            return _json(403, code='course_access_denied', message='로그인과 수강 상태를 확인하세요.')
        except PlatformConflict:
            return _json(409, code='report_changed', message='보고서나 양식이 바뀌었습니다. 작성 중인 내용을 복사한 뒤 최신본을 확인하세요.')
        except report_git.ReportGitError:
            return _json(503, code='report_unavailable', message='저장 이력을 확인하지 못했습니다. 교수자에게 문의하세요.')
    submission = python_web_submission.API.fullmatch(path)
    if submission:
        if method != 'POST':
            return _json(405, code='method_not_allowed', message='과제 화면에서 제출하세요.')
        if origin != portal.web_url:
            return _json(403, code='invalid_origin', message='학생 포털 주소에서 다시 시도하세요.')
        try:
            if form.get('action') == 'lookup':
                return _json(200, python_web_submission.lookup(portal, *submission.groups(), cookies, form))
            return _json(202, python_web_submission.submit(portal, *submission.groups(), cookies, form))
        except PlatformAPIError as exc:
            return _json(exc.status, code=exc.code, message=exc.safe_message)
        except PlatformNotFound:
            return _json(404, code='not_found', message='수업 또는 과제를 찾을 수 없습니다.')
        except PlatformAccessDenied:
            return _json(403, code='course_access_denied', message='로그인과 수강 상태를 확인하세요.')
        except PlatformConflict:
            return _json(409, code='submission_changed', message='과제 설정이 바뀌었습니다. 과제를 다시 열어 확인하세요.')
    from .student_workbench_api import material_catalog, request as workbench_request
    response = workbench_request(portal, method, path, form, cookies, origin)
    if response is not None:
        return response
    practice = python_lab_sharing.API.fullmatch(path)
    if practice:
        if method != 'POST':
            return _json(405, code='method_not_allowed', message='과제 화면에서 연습 ZIP을 요청하세요.')
        if origin != portal.web_url:
            return _json(403, code='invalid_origin', message='학생 포털 주소에서 다시 시도하세요.')
        try:
            return python_lab_sharing.download(portal, *practice.groups(), cookies, form, member_only=True)
        except PlatformAPIError as exc:
            return _json(exc.status, code=exc.code, message=exc.safe_message)
        except PlatformNotFound:
            return _json(404, code='practice_not_available', message='연습 ZIP 배포가 중단되었거나 수령 기간이 끝났습니다.')
        except PlatformAccessDenied:
            return _json(403, code='course_access_denied', message='학생 로그인과 수강 상태를 확인하세요.')
        except PlatformConflict:
            return _json(409, code='practice_changed', message='과제가 변경되었습니다. 과제 화면을 새로 열고 다시 받으세요.')
    match = _PATH.fullmatch(path)
    if match is None:
        return None
    course, claims, target = match.groups()
    if method != ('POST' if claims else 'GET'):
        return _json(405, code='method_not_allowed', message='지원하지 않는 요청입니다.')
    if method == 'POST' and origin != portal.web_url:
        return _json(403, code='invalid_origin', message='학생 포털 주소에서 다시 시도하세요.')
    if portal.members is None:
        return _json(404, code='not_found', message='학생 포털을 사용할 수 없습니다.')
    try:
        # Require the common account explicitly: a stale/absent member cookie
        # must never fall back to a previous person's legacy course grant.
        _, member, _account = portal.members.session(cookies)
    except PlatformAccessDenied:
        return _json(401, code='login_required', message='로그인이 만료되었습니다. 다시 로그인하세요.')
    try:
        if course not in portal.services or (portal.courses and not portal.courses.is_active(course)):
            raise PlatformNotFound()
        with portal.lock:
            _key, session = portal._session(course, cookies)
            service = portal.services[course]
            if claims:
                if (set(form) not in ({'csrf', 'assignment_id'}, {'csrf', 'assignment_id', 'request_id'}) or
                        not all(isinstance(value, str) for value in form.values()) or
                        not hmac.compare_digest(session.csrf.encode(), form['csrf'].encode())):
                    return _json(403, code='invalid_csrf', message='화면을 새로 열고 다시 시도하세요.')
                assignment = service.state.get_bundle_assignment(form['assignment_id'])
                if assignment.course_key != course:
                    raise PlatformNotFound()
                attempt = None
                if 'request_id' in form:
                    if not re.fullmatch(r'[0-9a-f]{32}', form['request_id']):
                        return _json(400, code='invalid_request', message='발급 요청을 새로 시작하세요.')
                    attempt = (session.csrf, form['request_id'])
                grant, code = service.create_authenticated_assignment_claim(session.credential, assignment.assignment_id,
                                                                            attempt_key=attempt)
                return _json(200, {'schema_version': 1, 'student_key': session.credential.student_key, 'csrf': session.csrf, 'claim': {
                    'code': code, 'expires_at': grant.expires_at, 'api_url': portal.api_url,
                    'assignment_id': assignment.assignment_id, 'title': assignment.title}})
            if form:
                return _json(400, code='invalid_request', message='불필요한 조회 조건이 있습니다.')
            overview = submission_overview(service.state, session.credential, assignment_id=target)
            shared = python_lab_sharing.shared_ids(portal, course, overview['assignments'])
            revisions = python_web_policy.available_revisions(portal, course, overview['assignments'])
            reports = lab_reports.enabled_assignments(service.state, course, overview['assignments'])
            for item in overview['assignments']:
                if item['assignment_id'] in reports:
                    item['report_enabled'] = True
                if item['assignment_id'] in revisions:
                    item['web_submission_revision'] = revisions[item['assignment_id']]
                if item['assignment_id'] in shared:
                    item['practice_zip'] = True
            gradebook = portal.gradebook.student_view(course, session.credential,
                member_verifier=member.member_verifier) if portal.gradebook and target is None else None
            details = portal.courses.get_course(course) if portal.courses else {}
            base = '/courses/' + course
            links = {'assignments': base + '/assignments'}
            if portal.student_materials is not None:
                links['materials'] = base + '/materials'
            if portal.exam_papers is not None:
                links['exam_papers'] = base + '/exam-papers'
            materials = material_catalog(portal, course, session.credential) if target is None else None
            portal._session(course, cookies)
            return _json(200, {
                'schema_version': 1,
                'student_key': session.credential.student_key,
                'course': {key: details.get(key, '') for key in ('name', 'code', 'section', 'year', 'semester')} | {'course_key': course},
                'assignment_scope': target, 'overview': overview, 'gradebook': gradebook, 'materials': materials, 'links': links, 'csrf': session.csrf,
                'server_time': utc_iso(), 'api_base_url': portal.api_url,
            })
    except PlatformAPIError as exc:
        message = ('수령 기간·수강 상태를 확인하고 다시 시도하세요.' if claims else
                   '이 수업을 이용할 수 없습니다. 수강 연결 상태를 확인하세요.')
        if exc.code == 'claim_attempt_closed':
            message = '이 요청의 수령 코드가 이미 사용되었거나 만료되었습니다. IDE 연결 상태를 확인하세요.'
        return _json(exc.status, code=exc.code, message=message)
    except PlatformNotFound:
        return _json(404, code='not_found', message='수업 또는 과제를 찾을 수 없습니다.')
    except PlatformAccessDenied:
        return _json(403, code='course_access_denied', message='수강 상태가 변경되었습니다. 내 수업에서 확인하세요.')
