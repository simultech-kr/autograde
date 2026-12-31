"""Public assignment notices, independent of the instructor's request and session."""
from datetime import datetime, timedelta, timezone
from html import escape
from ipaddress import ip_address
from math import isfinite
import re
from urllib.parse import urlencode, urlsplit

from .assignment_choice import display_title, due_label
from .course_labels import course_location_label


# The release controls know the grants, not which frontend the school's
# gateway serves. Never mark an external connection as tested on this basis.
WEB_ACCESS_CHECK = ('웹 제출 권한과 학생 포털 연결은 별개입니다. 수령 기간에 학생용 링크를 시험 계정으로 열어 '
                    '웹 제출 버튼을 확인하세요. 수령 코드 발급만 보이면 운영자에게 학생 포털 연결 점검을 요청하세요.')


def _result_notice(release):
    """Use only the public grading terms, never an individual's result."""
    rule = {
        'immediate': '채점이 끝나면 점수와 피드백을 볼 수 있습니다.',
        'after_deadline': '마감 후 채점이 완료된 결과를 볼 수 있습니다. 마감이 연장되면 공개도 늦어집니다.',
        'score_only': '채점이 끝나면 점수만 공개됩니다. 평가 항목과 힌트는 표시되지 않습니다.',
        'manual': '교수자가 공개하면 결과를 볼 수 있습니다.',
    }.get(release.get('result_policy'))
    if not rule:
        return ''
    maximum = release.get('max_score')
    if type(maximum) in (float, int) and isfinite(maximum) and maximum > 0:
        points = f'{maximum:.8f}'.rstrip('0').rstrip('.')
        if points != '0':
            rule = f'{points}점 만점 · {rule}'
    return rule


def can_share(course, release):
    return (course['status'] == 'active' and release.get('visibility') == 'open'
            and bool(release.get('active') and release.get('ready'))
            and bool(re.fullmatch(r'[A-Za-z0-9_-]{1,256}', release.get('assignment_id') or '')))


def can_schedule_browser(course, release):
    """Only a published, future web-authored Python exercise has a setup page."""
    return (course['status'] == 'active' and release.get('visibility') == 'scheduled'
            and release.get('language') == 'python' and release.get('origin', 'web') == 'web'
            and bool(release.get('active') and release.get('ready') and release.get('opens_at'))
            and bool(re.fullmatch(r'[A-Za-z0-9_-]{1,256}', release.get('assignment_id') or '')))


def opening_status(admin, course, release):
    """Confirm the exact course release without disclosing any roster rows or grades."""
    from .instructor_assignment_catalog import python_submission_methods
    from .platform_state import PlatformConflict, utc_iso

    state = release['visibility']
    if not (course['status'] == 'active' and release.get('language') == 'python'
            and release.get('origin') == 'web' and release.get('active') and release.get('ready')
            and state in {'scheduled', 'open', 'closed'}):
        state = 'unavailable'
    status = dict(course_key=course['course_key'], assignment_id=release['assignment_id'], state=state)
    if state == 'open':
        status['method'] = python_submission_methods(admin, course, [release]).get(release['assignment_id'], '')
    if state == 'scheduled':
        from .python_web_policy import _reservation

        # A second tab can cancel or replace an announcement without changing
        # the opening time. Reuse the form's revision, without reading any ZIP.
        with admin.state._connection() as db:
            db.execute('BEGIN')
            try:
                plan, _ = _reservation(db, admin, course['course_key'], release['assignment_id'])
            except PlatformConflict:
                # If the opening occurred between the two reads, recheck the
                # catalog after the boundary rather than declaring it hidden.
                now = utc_iso()
                if release['opens_at'] <= now:
                    return dict(status, opens_at=release['opens_at'], server_time=now, revision=None)
                return dict(status, state='unavailable')
        status.update(opens_at=release['opens_at'], server_time=utc_iso(), revision=plan.revision)
    return status


def opening_panel(path, detail_url, opens_at, revision):
    """Do not render a results URL before the server confirms the release is open."""
    from .platform_state import utc_iso

    return (f'<div data-testid="assignment-opening" data-opening-path="{escape(path)}" '
            f'data-opens-at="{escape(opens_at)}" data-server-time="{escape(utc_iso())}" '
            f'data-opening-revision="{escape(revision)}">'
            '<p role="status" data-opening-status>시작 후 이 과제의 제출 현황을 확인하세요.</p>'
            '<div class="actions"><button type="button" class="ui-action secondary" data-opening-check hidden>'
            '시작 여부 확인</button>'
            '<a class="ui-action primary" data-testid="opening-results" data-opening-results hidden target="_blank" rel="noopener">'
            '이 과제의 제출·미제출 명단 열기 ↗</a>'
            f'<a class="ui-action secondary" data-opening-details href="{escape(detail_url)}#browser-setup" '
            'target="_blank" rel="noopener">최신 설정 열기 ↗</a></div></div>')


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


def _practice_snapshot(db, course_key, assignment_id, *, upcoming=False, student_id=None):
    """Share the release gate with exports in the caller's read transaction."""
    from .assignment_documents import released_practice_examples
    from .platform_state import utc_iso
    from .student_deadlines import due_sql

    due = due_sql(':student') if student_id is not None else 'a.due_at'
    row = db.execute(f"""
        SELECT a.title FROM bundle_assignment_releases a
        JOIN admin_courses c ON c.course_key=a.course_key AND c.status='active'
        WHERE a.course_key=:course AND a.assignment_id=:assignment AND a.active=1 AND a.ready=1
          AND a.environment_package='python-3.12'
          AND a.rubric_version IN ('fixed-stdio-v1','fixed-stdio-oci-v1')
          AND ((:upcoming=0 AND (a.opens_at IS NULL OR a.opens_at<=:now))
               OR (:upcoming=1 AND a.opens_at>:now))
          AND (a.due_at IS NULL OR {due}>CASE WHEN :upcoming=1 THEN a.opens_at ELSE :now END)
          AND NOT EXISTS (SELECT 1 FROM instructor_assignment_deletions x WHERE x.assignment_id=a.assignment_id)
    """, dict(course=course_key, assignment=assignment_id, now=utc_iso(), upcoming=upcoming,
              student=student_id)).fetchone()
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
            submit = ('학생 포털에 웹 제출 버튼이 보이면 저장한 main.py를 제출할 수 있습니다. IDE에서도 제출할 수 있습니다.'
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
                    web_enabled=None, browser_setup=None, setup_url=None, read_only=False, schedule_form=None):
    scheduled = admin is not None and can_schedule_browser(course, release)
    if not can_share(course, release) and not scheduled:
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
    if scheduled:
        from .platform_state import PlatformConflict
        from .python_web_policy import browser_reservation

        try:
            plan = browser_reservation(admin, store, course['course_key'], release['assignment_id'])
        except PlatformConflict:
            return ('<p id="browser-setup" class="notice"><span id="student-handoff">'
                    '공개 상태가 바뀌었습니다. 새로고침 후 수령 안내를 확인하세요.</span></p>')
        start = datetime.fromisoformat(release['opens_at'].replace('Z', '+00:00'))
        local = start.astimezone(timezone(timedelta(hours=9)))
        opening = f'{local:%Y-%m-%d %H:%M} KST'
        size_warning = starter_size_warning(plan.starter_bytes)
        enabled = plan.practice and plan.availability == 'available'
        web_enabled = plan.web and plan.eligible
        setup = schedule_form(plan, opening, size_warning) if schedule_form else ''
        launch = _practice_setup(plan.availability) if schedule_form and plan.availability != 'available' else ''
    else:
        if web_enabled is None and admin is not None and release.get('language') == 'python':
            from .python_web_policy import status
            _, granted, eligible = status(admin, course['course_key'], release['assignment_id'])
            web_enabled = granted and eligible
        launch, enabled, setup, size_warning = _practice_launch(
            state, course, release, admin, store, sharing_form, web_enabled, browser_setup)
    setup_note = _handoff_setup(setup_url, read_only, enabled, web_enabled, size_warning)
    if web_enabled:
        setup_note += f'<p class="hint" data-web-access-check>{WEB_ACCESS_CHECK}</p>'
    # Never forward filters, session parameters, credentials or instructor-only fields.
    url = student_assignment_url(web_url, course['course_key'], release['assignment_id'])
    location = ' '.join(course_location_label(course).split())
    # The instructor catalog includes private drafts. Count only siblings a
    # student could see when this announcement opens, on either instructor page.
    context = None
    if state is not None:
        from .platform_state import utc_iso
        from .student_portal_data import visible_title_contexts

        at = release['opens_at'] if scheduled else utc_iso()
        with state._connection() as db:
            db.execute('BEGIN')
            key = release['assignment_id']
            context = visible_title_contexts(db, course['course_key'], at, {key}).get(key)
    title = ' '.join(display_title(release['title'], context, include_due=False).split())
    deadline = due_label(release.get('due_at'))
    if scheduled:
        deadline = f'수령 시작 {opening} · {deadline}'
    notice = f'[{location}] {title}\n{deadline}\n{url}\n\n'
    terms = _result_notice(release)
    if terms:
        notice += terms + '\n\n'
    if scheduled:
        if web_enabled and enabled:
            notice += ('수강생 계정으로 로그인한 뒤 이 과제의 대기 화면이 보이면 열어 두세요. '
                       '시작 후 자동으로 열리지 않으면 위 링크를 다시 여세요.\n'
                       '분반이나 과제가 다르거나 예약이 취소된 경우 교수자에게 최신 공지를 확인하세요.\n')
        else:
            notice += '시작 시각부터 수령할 수 있습니다. 미리 열었다면 시작 후 위 링크를 다시 여세요.\n'
    if web_enabled and enabled:
        method = ('‘브라우저에서 실습’이 보이면 시작 코드를 줄인 뒤 실행하고 제출할 수 있습니다.' if size_warning else
                  '‘브라우저에서 실습’이 보이면 코드 작성부터 공식 제출까지 한 화면에서 진행할 수 있습니다.')
        step = ('main.py를 UTF-8 기준 32 KiB 이하로 줄이고' if size_warning else 'main.py를 작성하고')
        notice += (
            '학생 계정으로 로그인하세요. ‘브라우저에서 실습’ 또는 ‘작성한 코드 이어서 실습’이 보이면 수령 코드 없이 시작하세요.\n'
            f'1. {step} ‘예제 실행’으로 출력을 확인하세요. 연습은 점수에 포함되지 않습니다.\n'
            '2. ‘제출 전 확인하기’에서 과제명과 코드를 확인하고 본인 작성 확인란을 선택하세요.\n'
            '3. ‘이 코드로 공식 제출’을 누른 뒤 ‘내 점수’에서 접수 여부를 확인하세요.\n'
            '연습 코드는 이 탭에만 남습니다. 보관하려면 새로고침, 로그아웃 또는 로그인 만료 전에 ‘main.py 저장’을 누르세요.\n'
            '오프라인 연습은 ‘연습 ZIP 받기’를 이용하세요. 저장한 .py 파일 한 개(BOM 없는 UTF-8, 최대 32 KiB)를 '
            '제출하려면 ‘웹에서 공식 제출’ 또는 ‘웹에서 다시 제출’을 선택하세요.')
    elif web_enabled:
        method = '웹 제출 버튼이 보이면 답안 파일을 바로 제출할 수 있습니다.'
        notice += ('학생 계정으로 로그인하세요. ‘웹에서 공식 제출’ 또는 ‘웹에서 다시 제출’이 보이면 선택하세요. '
                   '웹 제출에는 수령 코드가 필요 없습니다.\n'
                   'Python 파일 한 개(.py, BOM 없는 UTF-8, 최대 32 KiB)를 선택하고 코드를 확인하세요. '
                   '직접 작성한 답안임을 확인한 뒤 ‘이 코드로 공식 제출’을 누르면 ‘내 점수’로 이동합니다.')
    else:
        method = '수령 코드는 학생이 직접 발급받습니다.'
        notice += ('위 링크에서 학생 계정으로 로그인하고 이 과제의 수령 코드를 발급받으세요.\n'
                   'Autograde IDE에 코드를 입력해 과제를 여세요. 개인 수령 코드는 다른 사람에게 보내지 마세요.')
        if enabled:
            notice += ('\n설치 없이 연습하려면 과제에서 연습 ZIP을 받아 압축을 풀고 HTML을 Chrome에서 여세요. '
                       '연습은 점수에 포함되지 않습니다. 저장한 main.py를 같은 과제의 IDE 폴더로 옮겨 공식 제출하세요.')
    if web_enabled:
        notice += ('\n웹 제출 버튼이 보이지 않으면 이 과제의 수령 코드를 발급받아 Autograde IDE에 입력하세요. '
                   '해당 과제 폴더의 main.py를 저장한 뒤 ‘공식 제출 · 서버 채점’을 누르세요. '
                   '코드도 발급할 수 없으면 담당 교수자에게 문의하세요.')
    warning = ('<p class="handoff-local">이 주소는 현재 컴퓨터에서만 열립니다. '
               '실습실에 배포하기 전에 학생용 포털 주소를 설정하세요.</p>'
               if _local_only(web_url) else '')
    heading = '학생 수령 안내 · 사전 공지' if scheduled else '학생 수령 안내'
    access = ('지금 링크를 공유할 수 있습니다. 수령 시작 전에는 과제가 열리지 않습니다.' if scheduled else
              '학생이 로그인하면 이 과제가 열립니다.')
    return setup + f"""<section id="student-handoff" data-student-handoff aria-labelledby="handoff-heading">
<h3 id="handoff-heading">{heading}</h3>
<p class="handoff-course">{escape(location)}</p>
<p class="handoff-title"><strong>{escape(title)}</strong> · {escape(deadline)}</p>
{f'<p data-handoff-policy>{escape(terms)}</p>' if terms else ''}
<p>{access} {method}</p>
{setup_note}
{warning}
<input aria-label="학생용 과제 링크" data-handoff-url readonly dir="ltr" value="{escape(url)}">
<div class="handoff-actions">
<button type="button" data-copy-notice hidden>수령 안내 복사</button>
<button type="button" data-copy-url class="secondary" hidden>링크만 복사</button>
{'' if scheduled else f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">학생 화면 열기<span> (새 탭)</span></a>'}
</div>
<p role="status" aria-live="polite" data-handoff-status></p>
<details><summary>수업 공지용 문구 확인</summary>
<textarea aria-label="수업 공지용 문구" data-handoff-notice readonly rows="7">{escape(notice)}</textarea>
</details></section>""" + launch
