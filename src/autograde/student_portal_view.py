"""Student-facing display helpers, independent of authentication and storage."""
from datetime import datetime, timedelta, timezone
from html import escape

from .assignment_choice import display_title, due_label

KST = timezone(timedelta(hours=9))


def assignment_label(row):
    """Plain text for an assignment, including the public disambiguator when needed."""
    return display_title(row['title'], row.get('title_context'))


def instant(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def deadline(value):
    if not value:
        return '미지정'
    local = instant(value).astimezone(KST)
    weekday = '월화수목금토일'[local.weekday()]
    return f'{local.year}년 {local.month}월 {local.day}일({weekday}) {local:%H:%M} · 한국 시간'


def urgency(value, now):
    if not value:
        return ''
    remaining = instant(value) - instant(now)
    if timedelta(0) < remaining <= timedelta(days=1):
        return '<small class="warning deadline-badge">마감 임박 · 24시간 이내</small>'
    if timedelta(days=1) < remaining <= timedelta(days=7):
        return '<small class="notice deadline-badge">7일 이내 마감</small>'
    return ''


STYLE = """
*{box-sizing:border-box}[hidden]{display:none!important}
main{width:100%;max-width:640px;overflow-wrap:anywhere;background:var(--surface);color:var(--text);border-radius:0}
main.portal-wide{max-width:1080px}
.student-brand{font-size:.9rem;text-decoration:none;font-weight:650}
.student-back{display:flex;align-items:center;min-height:44px;gap:6px;margin:8px 0;color:var(--link);font-size:.9rem;text-decoration:none}.student-back:hover{text-decoration:underline}
.student-nav{display:flex;gap:4px;border-bottom:1px solid var(--border);padding:4px 0}
.student-nav a{display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:6px 12px;text-align:center;
    font-size:.94rem;line-height:1.4;font-weight:600;text-decoration:none;color:var(--muted);border-bottom:2px solid transparent}
.student-nav a:hover,.student-nav a[aria-current]{color:var(--link);background:var(--soft)}
.student-nav a[aria-current]{border-bottom-color:var(--accent)}
.student-nav a:focus-visible,.student-destination:target{outline:2px solid var(--focus);outline-offset:2px}
.student-destination{scroll-margin-top:16px}
.student-destination a,.student-context>a{display:inline-flex;align-items:center;min-height:44px}
.student-context{display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:.9rem}
.student-context a{flex-shrink:0}
.student-context a:first-child{flex-shrink:1}
.student-context .student-back{margin:4px 0}
.student-course-nav{margin-bottom:20px}
@media(max-width:620px){
 .student-nav{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
 .student-nav a{padding:6px 2px}
 .student-course-nav[data-count="3"]{grid-template-columns:repeat(3,minmax(0,1fr))}
}
.portal-intro{max-width:70ch;color:var(--muted)}
.portal-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:16px;margin:24px 0}
.portal-card{border:1px solid var(--border);padding:20px;background:var(--surface);min-width:0;display:flex;flex-direction:column}
.portal-card h2{margin:0 0 8px;font-size:1.15rem}.portal-card p{color:var(--muted)}
.portal-card a,.portal-action{display:inline-flex;align-items:center;justify-content:center;min-height:44px;font-weight:650;padding:10px 14px;border:1px solid var(--border);border-radius:4px;background:var(--soft);color:var(--link);text-decoration:none}
.portal-card>a{align-self:flex-start;margin-top:auto}.portal-card a:hover,.portal-action:hover{border-color:var(--accent)}
.portal-kpis{display:flex;flex-wrap:wrap;gap:12px;margin:20px 0}.portal-kpis div{flex:1 1 180px;padding:16px;border:1px solid var(--border)}
.portal-kpis dt{color:var(--muted);font-size:.9rem}.portal-kpis dd{font-size:1.45rem;font-weight:700;margin:4px 0 0}
.portal-section{margin:28px 0}.portal-section h2{font-size:1.2rem}
.portal-result{border:1px solid var(--border);padding:16px;margin:12px 0}
.portal-result h3{margin:0;font-size:1.05rem}.portal-result dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,180px),1fr));gap:12px}
.portal-result dt{font-size:.85rem;color:var(--muted)}.portal-result dd{margin:4px 0 0;font-weight:600}
.portal-result code{font-size:.85rem}.portal-result .portal-score{font-size:1.25rem}
.portal-result:target{outline:2px solid var(--accent);outline-offset:2px;scroll-margin:12px}
.attempt-actions{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0}
.records-pages{align-items:center}.records-pages p,.records-jump label{margin:0}
.records-jump{display:flex;align-items:center;flex-wrap:wrap;gap:8px;min-width:0}
.records-jump input[type=number],.records-jump button{width:6rem;min-height:44px;padding:10px;line-height:1.6}.records-jump button{width:auto;padding-inline:14px}
.attempt-overview{background:var(--soft);padding:16px 20px;border-inline-start:3px solid var(--accent)}
.attempt-overview h2,.attempt-overview p{margin:0 0 8px}.attempt-total{font-size:1.65rem}
.attempt-overview .attempt-change{margin:4px 0 0}
.attempt-feedback details{border-top:1px solid var(--border);padding:4px 0}
.attempt-feedback details:last-child{border-bottom:1px solid var(--border)}
.attempt-feedback summary{cursor:pointer}.attempt-feedback p{white-space:pre-wrap;margin:8px 0 14px}
.attempt-feedback details p{padding-inline-start:16px;border-inline-start:2px solid var(--border)}
.attempt-feedback details p strong{display:block;color:var(--link);margin-bottom:4px}
.student-score-values{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;padding-block:12px;border-block:1px solid var(--border)}
.student-score-values dt{color:var(--muted);font-size:.85rem}.student-score-values dd{margin:5px 0;font-size:1.2rem;font-weight:700}
.portal-help{padding:16px;border-left:3px solid var(--accent);background:var(--soft)}
.portal-empty{padding:16px;border:1px solid var(--border)}
.portal-footer{padding-top:20px;border-top:1px solid var(--border);margin-top:24px;color:var(--muted);font-size:.85rem}
h1{font-size:1.65rem;line-height:1.3}p{margin:12px 0}
select{width:100%;max-width:100%;min-height:44px;padding:10px;font:inherit;border:1px solid var(--border);background:var(--surface);color:var(--text)}
.progress-hint{font-size:.9rem;color:var(--muted)}
.assignment-choice{margin:10px 0;padding:12px;scroll-margin-bottom:180px}
.assignment-choice input[type=radio]{scroll-margin-bottom:180px}
.assignment-choice strong{font-size:1rem}.assignment-choice small{font-size:.85rem;word-break:keep-all}
.deadline-badge{width:fit-content;padding:2px 6px;border-radius:var(--radius-sm)}
.claim-action{position:sticky;bottom:0;z-index:1;background:var(--surface);border-top:1px solid var(--border);
padding:12px 0 max(12px,env(safe-area-inset-bottom));box-shadow:none}
.claim-action p{margin:0 0 8px;font-size:.9rem;max-height:3.2em;overflow:auto}
.claim-action button{margin:0}button{min-height:44px}
.assignment-links a{display:inline-block;min-height:44px;padding:8px 0}
summary{display:list-item;min-height:44px;padding:8px 0}
.error:not(:empty){padding:12px;border-left:4px solid var(--error)}
.code-box{background:var(--soft);border:0;border-inline-start:3px solid var(--accent);border-radius:var(--radius-sm);padding:16px;margin:16px 0}
#claim-code{font:700 1.45rem/1.5 ui-monospace,monospace;letter-spacing:.03em}
#claim-code code{font:inherit}#api-address{font-size:1rem}.code-box button{margin-top:12px}
.claim-expiry{font-weight:600}.ide-help li{margin:8px 0}.ide-help{padding-left:22px}
.claim-copy-status{min-height:1.6em;font-size:.9rem}details{margin:12px 0}
summary{cursor:pointer;font-weight:600}.secondary{border:1px solid var(--border)}
@media(max-width:640px){main{margin:0;min-height:100vh;padding:20px 16px;border-radius:0}}
@media(max-width:640px),(max-height:640px){.claim-action{position:static}}
.privacy-dialog{width:min(680px,calc(100vw - 32px));max-height:calc(100dvh - 48px);overflow:auto;padding:28px;border:1px solid var(--border);border-radius:8px;background:var(--surface);color:var(--text);box-shadow:none}
.privacy-dialog::backdrop{background:#0b142c99}.privacy-dialog h2{font-size:1.35rem;line-height:1.5;margin-top:0}.privacy-dialog h3{font-size:1rem;margin:16px 0 6px}.privacy-dialog p{line-height:1.7}.privacy-dialog .privacy-prompt-summary{padding:4px 18px;background:var(--soft);border:1px solid var(--border);border-radius:6px}.privacy-dialog details{margin:12px 0}.privacy-dialog summary{cursor:pointer;padding:10px 0}.privacy-choice-buttons{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:16px 0 10px}.privacy-dialog [data-privacy-later]{background:transparent;color:var(--muted);border-color:transparent}.privacy-dialog a{color:var(--link)}.privacy-dialog button:focus-visible,.privacy-dialog a:focus-visible{outline:3px solid var(--focus);outline-offset:3px}.privacy-dialog button:disabled{opacity:.65;cursor:default}
@media(max-width:560px){.privacy-dialog{padding:20px;max-height:calc(100dvh - 24px);width:calc(100vw - 24px)}.privacy-choice-buttons{grid-template-columns:1fr}}
"""


def _back(href, label):
    return (f'<a class="student-back" data-parent-link href="{href}">'
            f'<span aria-hidden="true">←</span> {label} 돌아가기</a>')


def member_navigation(current, *, google=False, privacy='/student/account#privacy-settings'):
    """GET destinations work with or without a Next.js proxy."""
    links = [('home', '내 수업', '/student'),
             ('catalog', '수업 연결' if google else '수강 선택', '/student/account#course-catalog'),
             ('account', '내 계정', '/student/account#account-settings'),
             ('privacy', '정보 활용 설정', privacy)]
    menu = '<nav class="student-nav" aria-label="학생 메뉴">'
    for key, title, href in links:
        active = ' aria-current="page"' if current == key else (
            ' aria-current="location"' if current == 'course' and key == 'home' else '')
        menu += f'<a href="{escape(href, quote=True)}"{active}>{title}</a>'
    return menu + '</nav>'


def account_navigation(*, google=False, password=False):
    back = _back('/student', '내 수업 목록으로') if password else _back('/', '포털 안내로')
    return member_navigation('account' if password else None, google=google) + back


def navigation(course, current, *, materials=False, exams=False, provider=None):
    """Only a verified member session can add links to account controls."""
    base = '/courses/' + escape(course, quote=True)
    menu = member_navigation('privacy' if current == 'privacy' else 'course',
                             google=provider == 'google', privacy=base + '/privacy') if provider else ''
    if current == 'attempt':
        current, back = 'results', _back(base + '/results', '내 점수로')
    elif current in ('portal', 'assignments'):
        back = _back('/student', '내 수업 목록으로')
    else:
        back = _back(base + '/assignments', '이 수업의 실습 과제로')
    overview = ' aria-current="page"' if current == 'portal' else ''
    menu += (f'<div class="student-context">{back}'
             f'<a href="{base}/portal"{overview}>수업 개요</a></div>')
    links = [('assignments', '실습 과제')]
    if materials:
        links.append(('materials', '학습 자료'))
    links.append(('results', '내 점수'))
    if exams:
        links.append(('exam-papers', '시험지'))
    return (menu + f'<nav class="student-nav student-course-nav" aria-label="수업 메뉴" data-count="{len(links)}">'
            + ''.join(f'<a href="{base}/{key}"' + (' aria-current="page"' if key == current else '') + f'>{label}</a>'
                      for key, label in links) + '</nav>')


def role_landing(*, instructors=True):
    body = ('<p class="portal-intro">학생은 과제와 자료를 받고 제출 현황을 확인합니다. '
            '교수자는 수업을 구성하고 실습 진행과 평가를 관리합니다.</p><div class="portal-grid">'
            '<section class="portal-card"><h2>학생 포털</h2><p>학번·비밀번호로 로그인하고 내 수업의 과제·자료·점수를 확인하세요.</p>'
            '<a href="/app/student">학생 포털 시작</a>'
            '<a href="/student/register">학생 회원가입</a></section>')
    if instructors:
        body += ('<section class="portal-card"><h2>교수자 포털</h2><p>수업과 학생 관리, 과제 등록, 실시간 교실, 제출·평가 확인</p>'
                 '<a href="/instructor">교수자 포털 시작</a></section>')
    return body + '</div><p class="portal-help">실습 코드는 Autograde IDE에서 작성하고 제출합니다. 웹에서 발급한 수령 코드로 IDE를 연결하세요.</p>'


def claim_body(course_label, assignment, code, api_url, expires_at, course, *, member_csrf, context=None):
    e = escape
    session_navigation = (
        '<p class="portal-help">공통 회원 로그인은 코드 발급 후에도 유지됩니다. '
        '로그인한 시점부터 최대 10분 동안 이용할 수 있으며, 공용 PC를 떠나기 전에 학생 웹에서도 로그아웃하세요.</p>'
        f'<nav class="assignment-links"><a href="/courses/{e(course, quote=True)}/portal">내 수업으로 돌아가기</a>'
        '<a href="/student/account">내 수강 교과목</a></nav>'
        '<form method="post" action="/student/logout">'
        f'<input type="hidden" name="csrf" value="{e(member_csrf, quote=True)}">'
        '<button class="secondary">학생 웹 로그아웃</button></form>')
    return (
        f'<p>{e(course_label)} · <strong>{e(display_title(assignment.title, context, include_due=False))}</strong></p>'
        f'<p>{e(due_label(assignment.due_at))}</p>'
        '<p class="progress-hint">다음 단계: 실습 PC의 Autograde 확장에 코드를 입력하세요.</p>'
        f'<div class="code-box"><div id="claim-code"><code>{e(code)}</code></div>'
        '<button type="button" data-copy-target="claim-code" data-copy-label="수령 코드" hidden>수령 코드 복사</button></div>'
        f'<p class="claim-expiry" data-claim-expires="{e(expires_at, quote=True)}">만료: {e(deadline(expires_at))}</p>'
        f'<p><small>만료 시각: {e(deadline(expires_at))}. 남은 시간은 기기 시계 기준이며, 서버에서 만료·사용 여부를 최종 확인합니다. 이미 사용한 코드는 다시 사용할 수 없습니다.</small></p>'
        '<p class="claim-copy-status" data-copy-status role="status" aria-live="polite"></p>'
        '<p>휴대전화에서 보고 있다면 실습 PC에 코드를 직접 입력하세요. 코드를 다른 사람과 공유하지 마세요.</p>'
        '<h2>확장 연결 안내</h2>'
        f'<p>확장 API 서버 주소 (웹 접속 주소와 다릅니다)<br><code id="api-address">{e(api_url)}</code></p>'
        '<button type="button" class="secondary" data-copy-target="api-address" data-copy-label="서버 주소" hidden>서버 주소 복사</button>'
        '<details open><summary>VS Code</summary><ol class="ide-help">'
        '<li>Autograde 확장을 설치하고 실습 파일을 저장할 수업 폴더를 여세요.</li>'
        '<li>Autograde 화면의 서버 설정에 위 API 서버 주소를 입력하세요.</li>'
        '<li>수령 코드를 입력하고 로그인하세요. 내려받은 과제 폴더가 열리면 README를 확인하세요.</li>'
        '</ol></details><details><summary>Visual Studio 2022 / 2026</summary><ol class="ide-help">'
        '<li>Autograde 확장을 설치하고 Autograde 과제 창을 여세요.</li>'
        '<li>설정에서 위 API 서버 주소를 적용한 뒤, 수령 코드를 입력하고 코드로 로그인하세요.</li>'
        '<li>과제 다운로드 · 열기를 누르고 저장할 위치를 선택하세요. IDE 열기가 실패하면 내려받은 폴더를 직접 여세요.</li>'
        '</ol></details><noscript><p>코드를 선택해서 직접 복사하세요. 만료 시각 이후에는 새 코드가 필요합니다.</p></noscript>'
        + session_navigation
    )
