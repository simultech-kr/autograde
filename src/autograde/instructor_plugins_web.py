"""Administrator selection of built-in plugins for this institution only."""
from html import escape

from .instructor_navigation import can_manage_courses
from .instructor_page import InstructorPageFragment
from .instructor_responsive import result_table
from .platform_auth import InvalidSignedValue, secret_digest, sign_browser_value, verify_browser_value
from .platform_state import PlatformAccessDenied, PlatformConflict
from .student_portal_view import deadline


_PATH = '/instructor/admin/plugins'
_PURPOSE = 'institution-plugin-preview'
_OPTIONS = (
    ('google_login', 'Google 로그인', '학생', '교수자가 등록한 학번과 이메일을 대조합니다. '
     '명단과 일치하는 학생은 별도 포털 비밀번호를 만들지 않고 Google 계정으로 참여합니다.'),
    ('classroom', 'Google Classroom 연동', '교수자', '담당 수업을 분반에 연결하고 수강 명단을 불러옵니다. '
     '과제와 점수를 Google에 전송하지 않습니다.'),
)
_STYLE = """
.plugin-settings{min-width:0;padding:0;margin:0;border:0}
.plugin-settings legend{font-size:17px;font-weight:700;padding:0}
.plugin-settings .plugin-choice{display:grid;grid-template-columns:auto minmax(0,1fr);gap:12px;
    align-items:start;padding:18px 0;margin:0;border-bottom:1px solid var(--border);cursor:pointer}
.plugin-settings .plugin-choice input{margin:3px 0 0;accent-color:var(--accent)}
.plugin-choice strong{font-size:16px}.plugin-choice strong,.plugin-choice small{display:block;overflow-wrap:anywhere}
.plugin-choice small{font-size:14px;font-weight:400;line-height:1.6;color:var(--muted);margin-top:6px}
.plugin-choice .ui-badge{margin-inline-start:8px;vertical-align:middle}
.plugin-settings .plugin-choice:focus-within{outline:2px solid var(--accent);outline-offset:3px}
.plugin-settings+.ui-actions{margin-top:18px}.plugin-context{overflow-wrap:anywhere}
.plugin-context .ui-badge{margin-inline-start:8px}
.plugin-preview .cell-value,.plugin-choice small,.plugin-context{word-break:keep-all}
"""


def _mode(login, classroom):
    if login and classroom:
        return '연결된 분반은 교수자의 학번·이메일 명단과 Classroom 수강 명단을 모두 대조합니다.'
    if login:
        return '교수자의 학번·이메일 명단으로 학생이 Google 계정을 사용합니다.'
    if classroom:
        return '교수자는 Classroom 명단을 불러올 수 있습니다. 학생은 포털 계정으로 로그인합니다.'
    return '학생은 포털 계정으로 로그인하고 교수자는 포털에서 명단을 관리합니다.'


def _label(enabled):
    return '사용' if enabled else '사용 안 함'


def _context(current):
    ready = '<span class="ui-badge" data-tone="success">Google 클라이언트 설정 완료</span>' if current.configured else ''
    body = (f'<p class="plugin-context"><strong>기관 {escape(current.institution_id)}</strong> · 설정 버전 {current.revision}{ready}</p>'
            '<p class="plugin-context">이 설정은 기관의 모든 분반에 적용됩니다. 기존 포털 계정은 그대로 사용할 수 있습니다.</p>')
    if not current.configured:
        body += ('<div class="notice warning" role="status"><strong>Google 연결 설정이 필요합니다.</strong>'
                 '<p>두 기능 모두 작동하지 않습니다. 저장된 선택은 해제할 수 있습니다.</p>'
                 '<p>서버 설정 CSV에 <code>google_client_enabled,true</code>를 지정하고 같은 폴더에 웹 클라이언트 파일 '
                 '<code>google-oauth.local.json</code>을 준비한 뒤 서버를 재시작하세요.</p></div>')
    return body


def _history(current):
    if not current.history:
        return '<p>아직 관리자가 변경한 설정이 없습니다.</p>'
    rows = []
    for entry in current.history:
        actor = {'system.install': '최초 설치', 'system.configuration': '서버 설정 변경',
                 'shared_operator': '공유 운영자'}.get(entry['actor'], entry['actor'])
        rows.append([str(entry['revision']), deadline(entry['changed_at']), escape(actor),
                     '준비 완료' if entry['configured'] else '설정 필요',
                     _label(entry['google_login']), _label(entry['classroom'])])
    return result_table(['버전', '변경 시각', '변경 주체', '클라이언트', '학생 로그인', 'Classroom'],
                        rows, '기관 플러그인 변경 이력')


def _editor(web, session, current, *, notice='', status=200):
    fields = ('<input type="hidden" name="stage" value="preview">'
              f'<input type="hidden" name="revision" value="{current.revision}">'
              '<fieldset class="plugin-settings"><legend>사용할 기능 선택</legend>')
    for name, label, audience, description in _OPTIONS:
        selected = getattr(current, name)
        tone = 'success' if selected and current.configured else 'neutral'
        state = '설정 대기' if selected and not current.configured else _label(selected)
        control = ' checked' if selected else ''
        if not current.configured and not selected:
            control = ' disabled'
        fields += (f'<label class="plugin-choice"><input type="checkbox" name="{name}" value="yes"{control} '
                   f'aria-labelledby="choice-{name}" aria-describedby="help-{name}">'
                   f'<span><strong id="choice-{name}">{label} · {audience}'
                   f'<span class="ui-badge" data-tone="{tone}">현재 {state}</span></strong>'
                   f'<small id="help-{name}">{description}</small></span></label>')
    fields += '</fieldset>'
    if current.configured or current.google_login or current.classroom:
        fields += '<div class="ui-actions"><button class="ui-action primary">변경 내용 확인</button></div>'
    body = notice + _context(current) + '<section class="ui-panel">' + web._form(_PATH, session, fields) + '</section>'
    body += ('<section class="ui-panel"><h3>현재 적용 범위</h3>'
             f'<p>{_mode(current.configured and current.google_login, current.configured and current.classroom)}</p>'
             '<dl class="ui-metrics">'
             f'<div><dt>Google 연결 학생</dt><dd>{current.google_students}명</dd></div>'
             f'<div><dt>Classroom 연결 분반</dt><dd>{current.linked_courses}개</dd></div></dl></section>'
             '<section class="ui-panel"><h3>최근 변경 이력</h3>' + _history(current) + '</section>')
    return InstructorPageFragment('기관 플러그인 설정', body, status=status, styles=_STYLE)


def _binding(web, session):
    return secret_digest(web.secret, 'institution-plugin-session', session['sid'])


def _preview(web, session, current, form):
    if (not {'csrf', 'stage', 'revision'} <= form.keys()
            or form.keys() - {'csrf', 'stage', 'revision', 'google_login', 'classroom'}
            or any(name in form and form[name] != 'yes' for name, *_ in _OPTIONS)):
        raise ValueError('기능 선택 항목을 다시 확인하세요.')
    if form['revision'] != str(current.revision):
        raise PlatformConflict('다른 관리자가 변경한 설정이 있습니다. 최신 선택을 확인하세요.')
    choices = {name: name in form for name, *_ in _OPTIONS}
    if all(choices[name] == getattr(current, name) for name in choices):
        return _editor(web, session, current, notice='<p class="notice" role="status">변경된 항목이 없습니다.</p>')
    if not current.configured and any(choices[key] and not getattr(current, key) for key in choices):
        raise ValueError('Google 연결을 설정한 뒤 기능을 켜세요.')
    changes = [[label, _label(getattr(current, name)), _label(choices[name])] for name, label, *_ in _OPTIONS]
    body = _context(current) + '<section class="ui-panel plugin-preview"><h3>변경 후 사용 방식</h3>'
    body += result_table(['기능', '현재 선택', '변경 후 선택'], changes, '저장할 플러그인 선택')
    if current.configured:
        body += f'<p>{_mode(choices["google_login"], choices["classroom"])}</p>'
    if current.google_login and not choices['google_login']:
        body += (f'<p class="notice warning">Google 연결 학생 {current.google_students}명은 Google로 다시 로그인할 수 없습니다. '
                 '기존 Google 계정에 포털 비밀번호가 생기지 않습니다. 수업 중이라면 먼저 대체 접속 방법을 준비하세요.</p>')
    if current.classroom and not choices['classroom']:
        body += (f'<p class="notice warning">Classroom 연결 분반 {current.linked_courses}개 · 새 수업 연결과 명단 동기화를 중지합니다. '
                 '기존 분반 연결과 수강 기록은 유지됩니다.</p>')
    token = sign_browser_value(web.secret, _PURPOSE,
        {**choices, 'institution': current.institution_id, 'revision': current.revision, 'session': _binding(web, session)},
        lifetime_seconds=600)
    body += web._form(_PATH, session, '<input type="hidden" name="stage" value="apply">'
        f'<input type="hidden" name="preview" value="{token}">'
        '<label><input type="checkbox" name="confirm" value="yes" required> 기관과 변경 내용을 확인했습니다.</label>'
        '<div class="ui-actions"><button class="ui-action primary">이 기관에 적용</button>'
        f'<a class="ui-action secondary" href="{_PATH}">다시 선택</a></div>')
    return InstructorPageFragment('기관 플러그인 변경 확인', body + '</section>', styles=_STYLE)


def _apply(web, session, current, form, reauthorize):
    if set(form) != {'csrf', 'stage', 'preview', 'confirm'} or form['confirm'] != 'yes':
        raise ValueError('기관과 변경 내용을 확인한 뒤 적용하세요.')
    token = form['preview']
    try:
        if not isinstance(token, str) or not token.isascii() or len(token) > 2048:
            raise InvalidSignedValue('invalid preview')
        selection = verify_browser_value(web.secret, _PURPOSE, token)
    except InvalidSignedValue:
        raise ValueError('확인 화면이 만료되었거나 유효하지 않습니다. 변경 내용을 다시 확인하세요.') from None
    if selection['session'] != _binding(web, session) or selection['institution'] != current.institution_id:
        raise PlatformAccessDenied()

    def check_admin():
        fresh = reauthorize()
        if not can_manage_courses(fresh) or fresh.principal != web.principal:
            raise PlatformAccessDenied()

    web.plugins.update(google_login=selection['google_login'], classroom=selection['classroom'],
                       revision=selection['revision'], actor=web.principal.username if web.principal else 'shared_operator',
                       reauthorize=check_admin)
    return web._redirect(_PATH)


def request(web, method, form, session, *, reauthorize):
    if not can_manage_courses(web):
        raise PlatformAccessDenied()
    current = web.plugins.snapshot()
    if method == 'GET':
        return _editor(web, session, current)
    try:
        if form.get('stage') == 'preview':
            return _preview(web, session, current, form)
        if form.get('stage') == 'apply':
            return _apply(web, session, current, form, reauthorize)
        raise ValueError('설정 화면에서 변경할 기능을 선택하세요.')
    except (ValueError, PlatformConflict) as exc:
        return _editor(web, session, web.plugins.snapshot(), status=409 if isinstance(exc, PlatformConflict) else 400,
                       notice=f'<p class="notice error" role="alert">{escape(str(exc))}</p>')
