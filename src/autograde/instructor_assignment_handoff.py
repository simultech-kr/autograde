"""Public assignment notices, independent of the instructor's request and session."""
from datetime import datetime, timedelta, timezone
from html import escape
from ipaddress import ip_address
import re
from urllib.parse import urlencode, urlsplit

from .assignment_choice import due_label
from .course_labels import course_location_label


def can_share(course, release):
    return (course['status'] == 'active' and release.get('visibility') == 'open'
            and bool(release.get('active') and release.get('ready'))
            and bool(re.fullmatch(r'[A-Za-z0-9_-]{1,256}', release.get('assignment_id') or '')))


def _unavailable(course, release):
    if course['status'] == 'archived':
        return '보관된 수업에서는 과제를 수령할 수 없습니다.'
    if course['status'] != 'active':
        return '수업을 운영 상태로 전환한 뒤 수령 안내를 복사하세요.'
    state = release.get('visibility')
    if state == 'scheduled' and release.get('opens_at'):
        start = datetime.fromisoformat(release['opens_at'].replace('Z', '+00:00'))
        local = start.astimezone(timezone(timedelta(hours=9)))
        return f'{local:%Y-%m-%d %H:%M} KST부터 수령할 수 있습니다. 시작 후 화면을 새로고침하세요.'
    return {
        'closed': '마감된 과제입니다. 다시 배포하려면 마감 연장 가능 여부를 확인하세요.',
        'hidden': '숨긴 과제입니다. 기존 링크에서도 새 수령 코드를 받을 수 없습니다.',
        'inactive': '보관된 과제입니다. 학생 수령이 중지되었습니다.',
        'deleted': '삭제된 과제입니다. 학생 수령이 중지되었습니다.',
    }.get(state, '과제 공개 상태를 확인한 뒤 수령 안내를 복사하세요.')


def _local_only(origin):
    host = (urlsplit(origin).hostname or '').rstrip('.')
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return host == 'localhost' or host.endswith('.localhost')


def student_assignment_url(web_url, course_key, assignment_id):
    """Construct the same non-credentialed link in the portal and local rehearsal."""
    query = urlencode({'course_key': course_key, 'assignment': assignment_id})
    return web_url.rstrip('/') + '/app/student?' + query


def practice_content(state, course_key, assignment_id):
    """Read the same examples as a student accepting this release could receive now."""
    with state._connection() as db:
        db.execute("BEGIN")
        return _practice_snapshot(db, course_key, assignment_id)


def _practice_snapshot(db, course_key, assignment_id):
    """Share the release gate with exports in the caller's read transaction."""
    from .assignment_documents import released_practice_examples
    from .platform_state import utc_iso

    row = db.execute("""
        SELECT a.title FROM bundle_assignment_releases a
        JOIN admin_courses c ON c.course_key=a.course_key AND c.status='active'
        WHERE a.course_key=:course AND a.assignment_id=:assignment AND a.active=1 AND a.ready=1
          AND a.environment_package='python-3.12'
          AND a.rubric_version IN ('fixed-stdio-v1','fixed-stdio-oci-v1')
          AND (a.opens_at IS NULL OR a.opens_at<=:now)
          AND (a.due_at IS NULL OR a.due_at>:now)
          AND NOT EXISTS (SELECT 1 FROM instructor_assignment_deletions x WHERE x.assignment_id=a.assignment_id)
    """, dict(course=course_key, assignment=assignment_id, now=utc_iso())).fetchone()
    if row is None:
        return None
    examples = released_practice_examples(db, course_key, assignment_id)
    return (row[0], examples) if examples else None


def _practice_setup(status):
    """Instructor guidance only. Never copy these diagnostics into the student notice."""
    if status == "no_examples":
        reason = "현재 제공할 수 있는 공개 연습 예제가 없습니다."
        action = ("수령 기간을 확인하세요. 예제를 추가하려면 새 초안의 ‘테스트·배점 직접 편집’에서 "
                  "연습용 테스트 한 개 이상에 ‘학생에게 이 케이스 공개’와 ‘제출 전 연습 예제로 제공’을 "
                  "함께 선택하세요. 검증 후 학생 미리보기에서 공개 범위를 확인하고 공개하세요.")
    elif status == "unsupported":
        reason = "학생 배포본을 연습 ZIP으로 만들 수 없습니다."
        action = ("등록 파일에서 학생용 ZIP을 확인하세요. README.md와 main.py 두 파일만 있어야 하며 "
                  "시작 코드는 24,000자 이내여야 합니다. 추가 파일이 필요하면 IDE로 실습하세요.")
    elif status == "unavailable":
        reason = "오프라인 실습실 버전을 확인할 수 없습니다."
        action = "운영자에게 서버 버전에 맞는 실습실 설치 파일 확인을 요청하세요."
    else:
        reason = "오프라인 실습실 설치 여부를 확인하세요."
        action = ("수령 기간 중이라면 운영자에게 서버용 Python 실습실 설치를 요청하세요. "
                  "설치 후 이 화면을 새로고침하세요.")
    return ('<section class="practice-launch" id="offline-practice" aria-label="연습용 ZIP 준비">'
            f'<div><h3>연습용 ZIP 준비</h3><p>{reason}</p><p class="hint">{action}</p></div></section>')


def starter_size_warning(size):
    """Only the browser runner and official web submission impose this byte limit."""
    from .python_web_submission import MAX_SOURCE

    if size is None or size <= MAX_SOURCE:
        return ""
    return (f"시작 코드가 UTF-8 기준 {size:,}바이트입니다. "
            f"브라우저에서 예제를 실행하거나 웹으로 제출하려면 main.py를 {MAX_SOURCE // 1024} KiB 이하로 줄여야 합니다.")


def _practice_launch(state, course, release, admin, store, sharing_form, web_enabled, browser_setup):
    if state is None or release.get("language") != "python":
        return "", False, "", ""
    content = practice_content(state, course["course_key"], release["assignment_id"])
    base = f'/courses/{course["course_key"]}/instructor/assignments/{release["assignment_id"]}'
    offline = ""
    enabled = False
    setup = ""
    size_warning = ""
    if admin is not None:
        from .python_lab_browser import availability_details
        from .python_lab_sharing import status as sharing_status
        revision, granted = sharing_status(admin, course["course_key"], release["assignment_id"])
        status, size = (availability_details(admin, store, course["course_key"], release["assignment_id"])
                        if content else ("no_examples", None))
        size_warning = starter_size_warning(size)
        enabled = status == "available" and granted
        if browser_setup:
            setup = browser_setup(revision, granted, status, size_warning)
        if status == "available":
            submit = ('저장한 main.py를 학생 포털이나 IDE에서 공식 제출하세요.'
                      if web_enabled else '공식 제출은 IDE에서 진행하세요.')
            offline = (
                '<section class="practice-launch" aria-label="오프라인 실습 배포" id="offline-practice"><div>'
                '<h3>학생용 연습 파일</h3>'
                '<p>학생은 ZIP을 풀고 HTML을 열어 설치 없이 연습할 수 있습니다. '
                f'현재 문제 설명과 시작 코드, 공개 연습 예제만 담깁니다. {submit}</p>'
                '<p class="hint">직접 전달한 ZIP은 자동으로 업데이트되지 않습니다.</p></div>'
                f'<a class="button" href="{escape(base)}/downloads/practice.zip" download '
                'data-testid="practice-download">학생용 연습 ZIP 받기</a></section>')
        else:
            offline = _practice_setup(status)
        if sharing_form and (status == "available" or granted):
            offline += sharing_form(revision, granted, enabled)
    if not content:
        return offline, False, setup, size_warning
    return (f'<section class="practice-launch" aria-label="수업 시작"><div>'
            f'<h3>제출 전 연습 예제 {len(content[1])}개</h3>'
            '<p>학생에게 공개한 예제로 먼저 설명하세요. 입력을 보여 준 뒤 예상 출력을 펼칠 수 있습니다.</p></div>'
            f'<a class="button secondary" href="{escape(base)}/practice/1" target="_blank" rel="noopener noreferrer" '
            'data-testid="practice-teach">예제로 수업 시작<span aria-hidden="true"> ↗</span></a></section>' + offline), enabled, setup, size_warning


def _handoff_setup(url, read_only, practice, web, size_warning):
    """Keep the settings shortcut and diagnostics outside the copyable announcement."""
    if not url:
        return ''
    count = int(practice) + int(web)
    if practice and web:
        detail = '시작 코드 수정 필요' if size_warning else '공지에 브라우저 실습 순서가 포함됩니다.'
    elif web:
        detail = '브라우저에서 실습하려면 연습 ZIP 배포를 확인하세요.'
    elif practice:
        detail = '브라우저에서 실습하려면 웹 공식 제출을 확인하세요.'
    else:
        detail = '브라우저에서 실습하려면 연습 ZIP 배포와 웹 공식 제출을 확인하세요.'
    label = '실습 상태 확인' if read_only else '실습 설정 열기'
    warning = f'<p class="notice warning">{escape(size_warning)}</p>' if size_warning else ''
    return (f'<p data-handoff-setup><strong>브라우저 실습 · {count}/2</strong> · {detail} '
            f'<a href="{escape(url)}">{label}</a></p>' + warning)


def student_handoff(course, release, web_url, *, state=None, admin=None, store=None, sharing_form=None,
                    web_enabled=None, browser_setup=None, setup_url=None, read_only=False):
    if not can_share(course, release):
        controls = ''
        if (sharing_form and admin and release.get('language') == 'python' and course['status'] != 'archived'
                and release.get('visibility') in {'closed', 'open', 'scheduled'}):
            from .python_lab_sharing import status
            revision, granted = status(admin, course['course_key'], release['assignment_id'])
            if granted:
                controls = sharing_form(revision, True, False)
        return ('<p id="student-handoff" class="notice"><strong>학생 수령 안내</strong> · '
                + escape(_unavailable(course, release)) + '</p>' + controls)
    # The published draft view has no grant controls. Its copyable announcement
    # must still follow the same permissions as the assignment operations view.
    if web_enabled is None and admin is not None and release.get('language') == 'python':
        from .python_web_policy import status
        _, granted, eligible = status(admin, course['course_key'], release['assignment_id'])
        web_enabled = granted and eligible
    launch, enabled, setup, size_warning = _practice_launch(
        state, course, release, admin, store, sharing_form, web_enabled, browser_setup)
    setup_note = _handoff_setup(setup_url, read_only, enabled, web_enabled, size_warning)
    # Never forward filters, session parameters, credentials or instructor-only fields.
    url = student_assignment_url(web_url, course['course_key'], release['assignment_id'])
    location = ' '.join(course_location_label(course).split())
    title = ' '.join(release['title'].split())
    deadline = due_label(release.get('due_at'))
    notice = f'[{location}] {title}\n{deadline}\n{url}\n\n'
    if web_enabled and enabled:
        method = ('‘브라우저에서 실습’에서 시작 코드를 줄인 뒤 실행하고 제출할 수 있습니다.' if size_warning else
                  '‘브라우저에서 실습’으로 바로 작성하고 제출할 수 있습니다. 파일 제출과 IDE도 이용할 수 있습니다.')
        step = ('main.py를 UTF-8 기준 32 KiB 이하로 줄이고' if size_warning else 'main.py를 작성하고')
        notice += (
            '학생 계정으로 로그인한 뒤 ‘브라우저에서 실습’을 선택하세요. 수령 코드를 발급받거나 파일을 따로 받을 필요가 없습니다.\n'
            f'1. {step} ‘예제 실행’으로 출력을 확인하세요. 연습은 점수에 포함되지 않습니다.\n'
            '2. ‘제출 전 확인하기’에서 과제명과 코드를 확인하고 본인 작성 확인란을 선택하세요.\n'
            '3. ‘이 코드로 공식 제출’을 누른 뒤 ‘내 점수’에서 접수와 채점 결과를 확인하세요.\n'
            '연습 코드는 이 탭에만 남습니다. 보관하려면 새로고침, 로그아웃 또는 로그인 만료 전에 ‘main.py 저장’을 누르세요.\n'
            '오프라인 연습은 ‘연습 ZIP 받기’를 이용하세요. 저장한 .py 파일 한 개(BOM 없는 UTF-8, 최대 32 KiB)는 '
            '‘웹에서 공식 제출’로 제출할 수 있습니다.')
    elif web_enabled:
        method = '웹에서 바로 제출하거나 수령 코드를 발급받아 IDE에서 작업할 수 있습니다.'
        notice += ('학생 계정으로 로그인한 뒤 ‘웹에서 공식 제출’을 선택하세요.\n'
                   'Python 파일 한 개(.py, BOM 없는 UTF-8, 최대 32 KiB)를 선택하고 코드를 확인하세요. '
                   '직접 작성한 답안임을 확인한 뒤 ‘이 코드로 공식 제출’을 누르면 ‘내 점수’로 이동합니다.\n'
                   '웹 제출에는 수령 코드가 필요 없습니다. IDE에서 작업하려면 수령 코드를 발급받으세요.')
    else:
        method = '수령 코드는 학생이 직접 발급받습니다.'
        notice += ('위 링크에서 학생 계정으로 로그인하고 이 과제의 수령 코드를 발급받으세요.\n'
                   'Autograde IDE에 코드를 입력해 과제를 여세요. 개인 수령 코드는 다른 사람에게 보내지 마세요.')
        if enabled:
            notice += ('\n설치 없이 연습하려면 과제에서 연습 ZIP을 받아 압축을 풀고 HTML을 Chrome에서 여세요. '
                       '연습은 점수에 포함되지 않습니다. 저장한 main.py를 같은 과제의 IDE 폴더로 옮겨 공식 제출하세요.')
    warning = ('<p class="handoff-local">이 주소는 현재 컴퓨터에서만 열립니다. '
               '실습실에 배포하기 전에 학생용 포털 주소를 설정하세요.</p>'
               if _local_only(web_url) else '')
    return setup + f"""<section id="student-handoff" data-student-handoff aria-labelledby="handoff-heading">
<h3 id="handoff-heading">학생 수령 안내</h3>
<p class="handoff-course">{escape(location)}</p>
<p class="handoff-title"><strong>{escape(title)}</strong> · {escape(deadline)}</p>
<p>학생이 로그인하면 이 과제가 열립니다. {method}</p>
{setup_note}
{warning}
<input aria-label="학생용 과제 링크" data-handoff-url readonly dir="ltr" value="{escape(url)}">
<div class="handoff-actions">
<button type="button" data-copy-notice hidden>수령 안내 복사</button>
<button type="button" data-copy-url class="secondary" hidden>링크만 복사</button>
<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">학생 화면 열기<span> (새 탭)</span></a>
</div>
<p role="status" aria-live="polite" data-handoff-status></p>
<details><summary>수업 공지용 문구 확인</summary>
<textarea aria-label="수업 공지용 문구" data-handoff-notice readonly rows="7">{escape(notice)}</textarea>
</details></section>""" + launch
