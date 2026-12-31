"""Authenticated instructor downloads, separate from student delivery routes."""
from html import escape
import re
from urllib.parse import quote

from .instructor_assignment_catalog import has_results_view
from .instructor_navigation import can_manage_courses
from .platform_state import PlatformNotFound


def file_response(artifact):
    from .platform_service import PlatformFileResponse
    # Preserve Korean source filenames with RFC 5987, without header controls or paths.
    filename = ''.join(c if c.isprintable() and c not in '/\\' else '_' for c in str(artifact['filename']))[:180]
    fallback = re.sub(r'[^A-Za-z0-9_.-]', '_', filename) or 'autograde-download.bin'
    disposition = f'attachment; filename="{fallback}"'
    if filename != fallback:
        disposition += "; filename*=UTF-8''" + quote(filename, safe='')
    digest = artifact['sha256'].removeprefix('sha256:')
    return PlatformFileResponse(200, artifact['path'], artifact.get('content_type', 'application/zip'), {
        'Content-Disposition': disposition,
        'ETag': f'"{digest}"', 'X-Autograde-SHA256': digest,
    })


def _services(ui):
    from .instructor_assignment_downloads import InstructorAssignmentDownloads
    from .instructor_submission_downloads import InstructorSubmissionDownloads
    from .platform_bundle import BundleStore
    if ui.assignments is None:
        raise PlatformNotFound('다운로드 서비스를 사용할 수 없습니다.')
    store = ui.bundle_store or BundleStore(ui.assignments.paths.bundles)
    return (InstructorAssignmentDownloads(ui.assignments, store),
            InstructorSubmissionDownloads(ui.assignments.state, store,
                                          ui.assignments.paths.cache / 'instructor-submission-downloads'))


def export_cache_notice(ui, error):
    body = (f'<div class="notice error" role="alert">{escape(str(error))}</div>'
            '<p>제출 원본과 점수는 변경되지 않았습니다. 문제가 계속되면 서버 관리자에게 '
            f'오류 코드 <code>{escape(error.code)}</code>를 알려 주세요.</p>')
    if getattr(ui, 'operations', None) is not None and can_manage_courses(ui):
        body += '<p><a href="/instructor/operations#classroom-readiness">수업 시작 준비 점검 열기</a></p>'
    return body


def _page(ui, course, catalog, path):
    esc = lambda value: escape(str(value), quote=True)
    assignment_id = catalog.get('assignment_id')
    delivery = catalog['delivery']
    body = '<section><h3>학생 배포본</h3>'
    if delivery:
        release = ui._base(course) + '/assignments/' + quote(assignment_id, safe='')
        body += ('<p>학생이 IDE에서 수령하는 시작 파일을 ZIP으로 받습니다. '
                 '교수자가 내려받아도 학생의 수령·다운로드 횟수는 바뀌지 않습니다.</p>')
        if delivery['revision']:
            body += (f'<div class="notice warning">공개 후 문제 설명이 수정되었습니다 (수정 {int(delivery["revision"])}회). '
                     'ZIP의 README.md는 최초 배포 시점의 설명입니다. IDE에서 따로 제공하는 최신 설명과 수정 공지도 함께 안내하세요. '
                     f'<a href="{release}/document">최신 설명·수정 이력 확인</a></div>')
        if delivery['available']:
            body += f'<div class="actions"><a class="button" download href="{release}/downloads/delivery.zip">학생 배포본 ZIP 받기</a></div>'
        else:
            body += '<p class="notice warning">학생 배포본을 확인할 수 없습니다. 관리자에게 공개본 저장 상태 확인을 요청하세요.</p>'
    else:
        body += '<p>현재 공개 중인 과제에서만 학생 배포본을 받을 수 있습니다.</p>'
    body += ('</section><section><h3>교수자가 등록한 파일</h3>'
             '<div class="notice warning">교수자 보관용입니다. 등록한 원본과 학생 배포본의 README.md는 다를 수 있습니다. '
             '정답·오답·비공개 테스트, 등록 자료 전체 ZIP과 학생 제출물은 학생에게 전달하지 마세요.</div>'
             '<div class="download-list">')
    for item in catalog['items']:
        body += f'<div class="download-item"><div><strong>{esc(item["label"])}</strong>'
        if item.get('reason'):
            body += f'<p class="hint">{esc(item["reason"])}</p>'
        body += '</div>'
        if item['available']:
            body += (f'<a class="button secondary" download href="{path}/{quote(item["kind"], safe="")}.zip" '
                     f'aria-label="{esc(item["label"])} 다운로드">ZIP 받기</a>')
        else:
            body += '<span class="hint">다운로드 불가</span>'
        body += '</div>'
    body += '</div>'
    if catalog['transfer_kind'] == 'all':
        body += ('<p><strong>다른 수업으로 가져오기 가능</strong></p>'
                 '<p class="hint">이 과제를 다른 수업에서도 쓰려면 ‘등록 자료 전체’ ZIP을 보관하세요. '
                 '새 수업의 과제 관리에서 ‘이전 과제 가져오기’를 선택하면 비공개 초안으로 시작합니다.</p>')
    elif catalog['transfer_kind'] == 'transfer':
        body += ('<div class="download-item"><div><strong>다른 수업으로 가져오기 가능</strong>'
                 '<p>원본의 압축 방식 때문에 ‘등록 자료 전체’ ZIP은 보관 전용입니다. '
                 '가져오기용 ZIP은 파일 내용을 그대로 두고 압축 방식만 바꿨습니다.</p>'
                 '<p class="hint">새 수업의 과제 관리에서 ‘이전 과제 가져오기’를 선택하고 이 ZIP을 올리세요. '
                 '비공개 초안으로 시작합니다. 정답과 비공개 테스트가 포함되어 학생에게 전달하면 안 됩니다.</p></div>'
                 f'<a class="button" download href="{path}/transfer.zip">가져오기용 ZIP 받기</a></div>')
    else:
        if catalog['origin'] == 'cli':
            hint = 'CLI 등록본은 정답·오답 원본이 따로 없어 가져올 수 없습니다. 새 수업에서 직접 작성해 주세요.'
        elif catalog['mode'] == 'template':
            hint = '예제 과제는 새 수업의 과제 등록 화면에서 같은 예제를 선택해 주세요.'
        elif not catalog['document_intact']:
            hint = '최신 문제 설명을 확인할 수 없습니다. 관리자에게 저장 상태 확인을 요청하세요.'
        elif not all(item['available'] for item in catalog['items']):
            hint = '위 목록에서 다운로드할 수 없는 항목을 확인하세요. 학생용·정답·오답 원본과 채점 자료가 모두 필요합니다.'
        else:
            hint = ('가져오기 검사를 통과하지 못했습니다. ZIP 형식과 용량을 확인하세요. '
                    'Python은 시작 코드와 오답에 정답이 포함됐는지도 확인하세요.')
        body += f'<p><strong>보관 전용</strong></p><p class="hint">{hint}</p>'
    if catalog['transfer_kind'] and delivery and delivery['revision']:
        body += '<p class="hint">가져올 때는 원본 README.md 대신 최신 문제 설명을 적용합니다.</p>'
    body += '</section>'
    if assignment_id:
        item = ui.catalog.get_release(course['course_key'], assignment_id)
        body += '<section><h3>학생 제출물</h3>'
        body += f'<p>제출 학생 {int(item["submitted_students"])}명 · 접수 {int(item["submission_count"])}건</p>'
        body += ('<p>최신 제출은 학생별 가장 최근 접수 건입니다. 채점 실패·감점이 있어도 이전 고득점 제출로 바꾸지 않습니다. '
                 '전체 이력은 재제출을 포함합니다. ZIP의 manifest.json에서 학번·제출 시각·코드 버전·점수를 확인할 수 있습니다.</p>')
        if item['submission_count']:
            submissions_path = ui._base(course) + '/assignments/' + quote(assignment_id, safe='') + '/downloads'
            # Content-Disposition starts successful downloads. A download
            # attribute would also save a 413/503 recovery page as a ZIP.
            body += (f'<div class="actions"><a class="button" href="{submissions_path}/submissions-latest.zip">학생별 최신 제출 ZIP</a>'
                     f'<a class="button secondary" href="{submissions_path}/submissions-all.zip">전체 제출 이력 ZIP</a></div>')
        else:
            body += '<p role="status">아직 제출한 학생이 없습니다.</p>'
        body += ('<p class="hint">일괄 다운로드 한도를 초과하거나 보관 원본을 읽을 수 없으면 사유를 안내합니다. '
                 '일부 파일을 빠뜨린 ZIP을 제공하지 않습니다. 개별 제출은 제출·채점 현황에서 이력·코드 확인을 열어 받으세요.</p>')
        if has_results_view(item):
            body += f'<p><a href="{ui._base(course)}/submissions?assignment_id={quote(assignment_id, safe="")}">이 과제의 제출·채점 현황</a></p>'
        elif item['visibility'] == 'scheduled':
            body += '<p class="hint">수령 시작 후에 제출·채점 현황을 확인할 수 있습니다.</p>'
        body += '</section>'
    else:
        body += '<section><h3>학생 제출물</h3><p>미공개 초안입니다. 공개 후 접수된 제출물이 여기에 표시됩니다.</p></section>'
    body += f'<p><a href="{path.rsplit("/downloads", 1)[0]}">과제 상세로 돌아가기</a> · <a href="{ui._base(course)}/assignments">과제 목록</a></p>'
    return catalog['title'] + ' · 파일 다운로드', body


def request(ui, method, course, route, *, reauthorize):
    assignment = re.fullmatch(r'(assignments|drafts)/([A-Za-z0-9_-]+)/downloads(?:/(delivery|practice|starter|solution|negative|grading|all|transfer|submissions-latest|submissions-all)\.zip)?', route)
    submission = re.fullmatch(r'submissions/(bsub_[A-Za-z0-9_-]+)/(?:download\.zip|files/([0-9]{1,5})/download)', route)
    if not assignment and not submission:
        return None
    from .platform_service import PlatformAPIError
    from .instructor_assignment_downloads import AssignmentDownloadUnavailable
    from .instructor_submission_downloads import (InstructorDownloadUnavailable, InstructorDownloadLimitError,
                                                 InstructorExportCacheError)
    if method != 'GET':
        raise PlatformAPIError(405, 'method_not_allowed', '파일 다운로드는 조회 요청만 허용합니다.')
    try:
        registered, submitted = _services(ui)
        key = course['course_key']
        if submission:
            artifact = submitted.download(key, submission[1], int(submission[2]) if submission[2] else None)
        else:
            group, identifier, kind = assignment.groups()
            target = {'assignment_id' if group == 'assignments' else 'draft_id': identifier}
            if kind is None:
                catalog = registered.catalog(key, **target)
                return _page(ui, course, catalog, ui._base(course) + '/' + route)
            if kind == 'practice':
                if group != 'assignments':
                    raise PlatformNotFound()
                from .python_lab_browser import LabUnavailable, attachment
                try:
                    return attachment(ui.assignments, registered.bundle_store, key, identifier, reauthorize)
                except (LabUnavailable, AssignmentDownloadUnavailable):
                    return ui._page('학생용 연습 ZIP을 준비할 수 없습니다',
                        '<p role="alert">시작 코드가 main.py 한 파일인지, 공개 예제와 실습실 설치 파일이 '
                        '올바른지 확인하세요. 기존 과제 수령과 제출은 계속 이용할 수 있습니다.</p>'
                        f'<p><a href="{ui._base(course)}/assignments/{identifier}">과제 상세로 돌아가기</a></p>',
                        course=course, status=503, current_path=ui._base(course) + '/assignments')
            if kind.startswith('submissions-'):
                if group != 'assignments':
                    raise PlatformNotFound()
                ui.catalog.get_release(key, identifier)
                artifact = submitted.batch(key, identifier, mode=kind.removeprefix('submissions-'))
            else:
                artifact = registered.download(key, kind, **target)
        reauthorize()
        return file_response(artifact)
    except InstructorDownloadLimitError as error:
        return ui._page('다운로드 범위 확인 필요',
            f'<div class="notice warning" role="alert">{escape(str(error))}</div>'
            '<p>제출·채점 현황에서 개별 제출을 선택해 다운로드해 주세요.</p>'
            f'<p><a href="{ui._base(course)}/submissions">제출·채점 현황으로</a></p>',
            course=course, status=413, current_path=ui._base(course) + '/assignments')
    except InstructorExportCacheError as error:
        reauthorize()
        if submission:
            path = ui._base(course) + '/submissions/' + submission[1]
            if submission[2]:
                path += '/files/' + submission[2]
            url = path + ('#review-source' if submission[2] else '')
            label = '제출 코드로 돌아가기' if submission[2] else '제출 이력으로 돌아가기'
        else:
            path = url = ui._base(course) + '/' + route.rsplit('/', 1)[0]
            label = '과제 파일 다운로드로 돌아가기'
        return ui._page('제출물 다운로드를 준비하지 못했습니다',
            export_cache_notice(ui, error) + f'<p><a class="button" href="{escape(url)}">{label}</a></p>',
            course=course, status=503, current_path=path)
    except (InstructorDownloadUnavailable, AssignmentDownloadUnavailable):
        return ui._page('다운로드할 원본 확인 필요',
            '<div class="notice error" role="alert">등록 또는 제출 원본을 읽을 수 없습니다. '
            '파일 보관 상태와 서버 저장 공간·권한을 확인해 주세요. 원본은 변경하지 않았습니다.</div>'
            f'<p><a href="{ui._base(course)}/assignments">과제 목록으로 돌아가기</a></p>',
            course=course, status=503, current_path=ui._base(course) + '/assignments')
