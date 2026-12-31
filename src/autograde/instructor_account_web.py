"""Browser account routes, separated from course/assignment controllers."""
import hmac
import secrets
from html import escape
from urllib.parse import quote, urlencode

from . import instructor_account_history as history
from .course_labels import course_location_label, section_label
from .instructor_identity import COURSE, _password_bytes
from .instructor_responsive import result_table
from .instructor_sessions import COOKIE, MAX_AGE
from .platform_auth import InvalidSignedValue, sign_browser_value, verify_browser_value
from .platform_service import PlatformAPIError, PlatformResponse
from .platform_state import PlatformAccessDenied, PlatformNotFound
from .web_theme import FACULTY_SEAT_CSS, THEME_CSS
from .maintenance_view import planned_check


LOGIN_PATH = '/instructor/login'
SESSION_STATUS_PATH = '/instructor/session/status'
LOGIN_COOKIE = 'autograde_instructor_entry'
LOGIN_LIFETIME = 600
PATHS = frozenset({LOGIN_PATH, SESSION_STATUS_PATH, '/instructor/logout', '/instructor/account',
                   '/instructor/account/password', '/instructor/account/mfa',
                   '/instructor/account/mfa/confirm', '/instructor/accounts'})
GRANTS_URL = '/instructor/accounts#course-grants'
ROLES = {'admin': '기관 관리자', 'instructor': '교수자', 'assistant': '조교 · 조회 전용', 'evaluator': '평가자 · 조회 전용'}


def enabled(web):
    return bool(web.identities is not None and web.identities.browser_auth)


def cookie(web, token, *, clear=False, login=False):
    secure = '; Secure' if web.web_url.startswith('https://') else ''
    name, path, age = (LOGIN_COOKIE, LOGIN_PATH, LOGIN_LIFETIME) if login else (COOKIE, '/', MAX_AGE)
    return f'{name}={token}; Path={path}; Max-Age={0 if clear else age}; HttpOnly; SameSite=Strict{secure}'


def authorization(web, cookies, supplied):
    if not enabled(web):
        return supplied
    # Do not accept proxy/client Basic credentials as a bypass of MFA/logout.
    token = cookies.get(COOKIE, '')
    return 'InstructorSession ' + token if isinstance(token, str) else ''


def _field(name, label, *, kind='text', extra=''):
    return f'<label>{escape(label)}<input name="{name}" type="{kind}" required {extra}></label>'


def _factor(label='인증 앱의 6자리 코드 또는 복구 코드 (설정한 경우)'):
    return f'<label>{escape(label)}<input name="factor" autocomplete="one-time-code" maxlength="64" spellcheck="false"></label>'


def _form(path, csrf, content):
    return f'<form method="post" action="{path}"><input type="hidden" name="csrf" value="{escape(csrf)}">{content}</form>'


_ACCESS_STYLE = """
*{box-sizing:border-box}
body{margin:0;word-break:keep-all;overflow-wrap:anywhere}
.access-bar{background:var(--surface);border-bottom:1px solid var(--border)}
.access-bar nav{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;
 max-width:1600px;min-height:71px;padding:6px 24px;margin:auto;gap:0 8px}
.access-bar strong,.access-bar a,main a{display:inline-flex;align-items:center;min-height:var(--control-target)}
.access-bar strong{gap:10px;font-size:17px;letter-spacing:-.04em}
.access-bar span{background:var(--accent);color:var(--on-accent);border-radius:4px;
 width:32px;line-height:32px;text-align:center;font-size:18px}
.access-bar a{font-size:14px;text-decoration:none}
.access-bar a:hover{text-decoration:underline}
main{max-width:512px;margin:clamp(16px,5vh,52px) auto;padding:28px 32px;background:var(--surface);
 border:1px solid var(--border);border-radius:var(--radius-md)}
h1{font-size:26px;line-height:1.35;letter-spacing:-.04em;margin:0}
h2{font-size:18px;margin:0}
p{margin:8px 0 16px}
section,.help{margin-top:20px;padding-top:16px;border-top:1px solid var(--border)}
.help,.hint{font-size:14px;color:var(--muted)}
label{display:block;font-size:14px;font-weight:600;margin:16px 0}
input,button,main .button{display:block;width:100%;min-height:max(46px,var(--control-target));
 padding:10px 12px;border:1px solid var(--control-border);border-radius:var(--radius-sm);
 font-size:1rem;font-family:inherit;line-height:1.5}
input{margin-top:4px}
button,main .button{margin-top:16px;cursor:pointer;text-decoration:none;border-color:var(--accent)}
button.secondary{background:var(--surface);color:var(--text);border-color:var(--border)}
pre,code{display:block;padding:12px;font:15px/1.6 var(--font-mono);white-space:pre-wrap;
 word-break:break-all;overflow-wrap:anywhere;background:var(--soft);border-radius:var(--radius-sm)}
[role=alert]{border-inline-start:4px solid var(--error);background:var(--error-bg);color:var(--error);padding:12px}
@media(max-width:640px){
 .access-bar nav{padding:10px 16px;min-height:64px}
 .access-bar strong{font-size:15px;gap:7px}
 .access-bar a{font-size:13px}
}
@media(max-width:544px){
 body{background:var(--surface)}
 main{margin:0 auto;border:0;padding:24px 16px}
}
"""


def _page(web, title, body, *, status=200, set_cookie=None, entry=False, seat=None, login=False):
    # Keep authentication independent of the course catalog, even on errors.
    # /instructor would send an unenrolled administrator back to this very page.
    parent, label = ('/', '포털 안내') if entry else ('/instructor/account', '내 계정')
    marker, script = '', ''
    if seat or login:
        from .instructor_browser import ACCESS_TAG
        script = ACCESS_TAG
        marker = (f' data-faculty-scope="{seat["scope"]}" data-faculty-ttl="{seat["remaining_seconds"]}"'
                  f' data-faculty-csrf="{seat["csrf"]}"' if seat else ' data-faculty-login')
    document = (
        '<!doctype html><html lang="ko"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{escape(title)} · Autograde</title><style>{THEME_CSS}{_ACCESS_STYLE}{FACULTY_SEAT_CSS}</style></head>'
        '<body><header class="access-bar"><nav aria-label="현재 위치">'
        '<strong><span aria-hidden="true">A</span>Autograde 교수자 포털</strong>'
        f'<a data-parent-link href="{parent}">← {label}</a></nav></header>'
        f'<main{marker}><h1>{escape(title)}</h1>{planned_check(instructor=True)}{body}</main>{script}</body></html>')
    headers = {'Content-Type': 'text/html; charset=utf-8'}
    if set_cookie is not None:
        headers['Set-Cookie'] = set_cookie
    return PlatformResponse(status, document, headers)


def status_expired(web):
    return _page(web, '로그인이 필요합니다',
                 '<p role="alert">로그인 시간이 만료되었거나 담당 권한이 변경되어 이번 요청으로 운영 상태를 변경하지 않았습니다.</p>'
                 '<p>다시 로그인한 뒤 담당 수업에서 분반과 운영 상태를 확인하세요. '
                 '수업이 보이지 않으면 기관 관리자에게 담당 권한을 문의하세요.</p>'
                 f'<a class="button" href="{LOGIN_PATH}">교수자 로그인</a>',
                 status=401, entry=True)


def _login_csrf(web, cookies):
    try:
        raw = cookies.get(LOGIN_COOKIE, '')
        if not isinstance(raw, str) or len(raw) > 2048:
            raise InvalidSignedValue('invalid login cookie')
        session = verify_browser_value(web.secret, 'instructor-login', raw)
        if not isinstance(session.get('csrf'), str) or len(session['csrf']) != 43:
            raise InvalidSignedValue('invalid login cookie')
        return session['csrf']
    except (ValueError, TypeError, InvalidSignedValue):
        raise PlatformAPIError(403, 'instructor_csrf', '로그인 화면을 다시 열고 시도하세요.') from None


def login_page(web, *, csrf=None, message='', status=200):
    entry = None
    if csrf is None:
        csrf = secrets.token_urlsafe(32)
        signed = sign_browser_value(web.secret, 'instructor-login', {'csrf': csrf}, lifetime_seconds=LOGIN_LIFETIME)
        entry = cookie(web, signed, login=True)
    body = ('<p>기관에서 발급한 교수자 계정을 입력하세요.</p>'
            + ('<p class="notice" role="alert">'+escape(message)+'</p>' if message else ''))
    body += _form(LOGIN_PATH, csrf,
        _field('username', '계정명', extra='autocomplete="username" maxlength="64"')+
        _field('password', '비밀번호', kind='password', extra='autocomplete="current-password" maxlength="128"')+
        _factor('인증 앱 코드 또는 복구 코드')+
        '<p class="hint">인증 앱을 등록하기 전이라면 비워 두세요. 처음 로그인하는 관리자는 다음 화면에서 등록합니다.</p>'
        '<button>로그인</button>')
    body += ('<div class="help">계정이나 인증 앱을 사용할 수 없으면 기관 관리자에게 복구를 요청하세요.<br>'
             '<a href="/student">학생 포털로 이동</a></div>')
    return _page(web, '교수자 로그인', body, status=status, set_cookie=entry, entry=True, login=True)


def stale_login_page(web):
    """A GET resumes an existing session or obtains a new login form without replaying the POST."""
    return _page(web, '교수자 로그인',
                 '<p role="alert">로그인 화면이 만료되었거나 다른 탭에서 이미 로그인했습니다. '
                 '입력한 정보를 다시 전송하지 않고 현재 로그인 상태를 확인할 수 있습니다.</p>'
                 f'<a class="button" href="{LOGIN_PATH}">로그인 상태 확인하기</a>', status=403, entry=True)


def _login_destination(level):
    return '/instructor/account' if level == 'enroll' else '/instructor'


def _disconnect_classroom(web, sid):
    disconnect = getattr(getattr(web, 'google', None), 'disconnect', None)
    if callable(disconnect):
        disconnect(sid)


def _login_request(web, method, form, cookies, origin):
    csrf = None
    if method == 'POST':
        csrf = preflight(web, LOGIN_PATH, cookies, origin)
        _check_csrf(csrf, form.get('csrf'))
    if cookies.get(COOKIE):
        try:
            session = web.identities.prepare_browser_auth().session(cookies[COOKIE], allow_enrollment=True, touch=False)
        except PlatformAPIError as exc:
            if exc.status != 401:
                raise
        else:
            target = _login_destination(session['level'])
            if method == 'GET':
                return PlatformResponse(303, None, {'Location': target})
            return _page(web, '교수자 로그인',
                         '<p role="alert">이미 로그인되어 있어 계정을 변경하지 않았습니다. '
                         '다른 계정으로 전환하려면 먼저 로그아웃하세요.</p>'
                         f'<a class="button" href="{target}">현재 계정으로 계속하기</a>', status=409, entry=True)
    if method == 'GET':
        # Reopening login in another tab must not invalidate a form in use or
        # extend the signed entry's original expiry.
        if LOGIN_COOKIE in cookies:
            try:
                csrf = _login_csrf(web, cookies)
            except PlatformAPIError as exc:
                if exc.code != 'instructor_csrf':
                    raise
        return login_page(web, csrf=csrf)
    try:
        token, level = web.identities.prepare_browser_auth().login(
            form.get('username'), form.get('password'), form.get('factor', ''),
            replace_token=cookies.get(COOKIE), on_replaced=lambda sid: _disconnect_classroom(web, sid))
    except PlatformAPIError as exc:
        if exc.status not in {401, 429}:
            raise
        return login_page(web, csrf=csrf, message=exc.safe_message, status=exc.status)
    return PlatformResponse(303, None, {'Location': _login_destination(level), 'Set-Cookie': (
        cookie(web, '', clear=True, login=True), cookie(web, token))})


def preflight(web, path, cookies, origin):
    if origin != web.web_url:
        raise PlatformAPIError(403, 'instructor_origin', '교수자 웹 주소에서 다시 시도하세요.')
    if path == LOGIN_PATH:
        return _login_csrf(web, cookies)
    # Preflight runs before the HTTP layer reads or verifies the form. A
    # rejected request must never keep a shared computer signed in.
    web.identities.prepare_browser_auth().session(cookies.get(COOKIE, ''), allow_enrollment=True, touch=False)


def _check_csrf(expected, supplied):
    if not isinstance(supplied, str) or len(supplied) != 43 or not hmac.compare_digest(expected.encode('ascii'), supplied.encode('utf-8')):
        raise PlatformAPIError(403, 'instructor_csrf', '화면을 다시 열고 시도하세요.')


def _session_status(web, method, form, cookies, origin):
    # No redirect, cookie rotation or user details. In particular, an expired
    # tab's response must not clear a different login's cookie. Enrollment
    # pages get this same check but retain their shorter absolute lifetime.
    auth = web.identities.prepare_browser_auth()
    token = cookies.get(COOKIE, '')
    context = auth.session(token, allow_enrollment=True, touch=False)
    if method == 'POST':
        if origin != web.web_url:
            raise PlatformAPIError(403, 'instructor_origin', '교수자 웹 주소에서 다시 시도하세요.')
        _check_csrf(context['csrf'], form.get('csrf'))
        if set(form) != {'csrf'}:
            raise PlatformAPIError(400, 'invalid_request', '세션 확인 요청을 확인하세요.')
        # Reauthorize the same token after checking the current login's CSRF.
        context = auth.session(token, allow_enrollment=True, touch=True)
    elif form:
        raise PlatformAPIError(400, 'invalid_query', '조회 조건 없이 다시 시도하세요.')
    return PlatformResponse(200, {key: context[key] for key in ('scope', 'remaining_seconds')},
                            {'Content-Type': 'application/json; charset=utf-8'})


def request(web, method, path, form, cookies, origin):
    if not enabled(web) or path not in PATHS:
        return None
    if method not in {'GET', 'POST'}:
        raise PlatformAPIError(405, 'method_not_allowed', '지원하지 않는 요청입니다.')
    if path == LOGIN_PATH:
        return _login_request(web, method, form, cookies, origin)
    if path == SESSION_STATUS_PATH:
        return _session_status(web, method, form, cookies, origin)
    auth = web.identities.prepare_browser_auth()
    token = cookies.get(COOKIE, '')
    try:
        context = auth.session(token, allow_enrollment=True, touch=method == 'GET')
    except PlatformAPIError as exc:
        if exc.status == 401 and method == 'GET':
            return PlatformResponse(303, None, {'Location': '/instructor/login', 'Set-Cookie': cookie(web, '', clear=True)})
        raise
    principal, csrf = context['principal'], context['csrf']
    if method == 'POST':
        preflight(web, path, cookies, origin)
        _check_csrf(csrf, form.get('csrf'))
        context = auth.session(token, allow_enrollment=True)
    if path == '/instructor/logout' and method == 'POST':
        auth.logout(token)
        _disconnect_classroom(web, context['sid'])
        return PlatformResponse(303, None, {'Location': '/instructor/login', 'Set-Cookie': cookie(web, '', clear=True)})
    if context['level'] == 'enroll' and path not in {'/instructor/account', '/instructor/account/mfa', '/instructor/account/mfa/confirm'}:
        raise PlatformAPIError(403, 'instructor_mfa_enrollment_required', '관리자 2단계 인증을 먼저 등록하세요.')
    managing_grants = path == '/instructor/accounts' and method == 'POST' and form.get('action') in {'grant', 'revoke'}
    retry = '<a href="/instructor/account">계정 화면에서 다시 시도</a>'
    try:
        if path == '/instructor/account' and method == 'GET':
            return _personal_account(web, auth, token, context)
        if path == '/instructor/account/mfa' and method == 'POST':
            if context['level'] == 'full':
                auth.reauthenticate(token, form.get('current_password'), form.get('factor', ''))
            seed = auth.begin_enrollment(token)
            uri = 'otpauth://totp/'+quote('Autograde:'+principal.username, safe='')+'?'+urlencode({'secret': seed, 'issuer': 'Autograde', 'algorithm': 'SHA1', 'digits': 6, 'period': 30})
            body = '<p>인증 앱에서 계정을 추가하고 아래 설정 키를 입력하세요. 시간 기반 / 6자리 / 30초를 사용합니다. 키는 10분 동안 유효합니다.</p><p><strong>설정 키</strong></p><code>'+escape(seed)+'</code><p><a href="'+escape(uri, quote=True)+'">이 기기의 인증 앱으로 열기</a></p>'
            body += _confirm_form(csrf)
            return _page(web, '인증 앱 등록', body, seat=context)
        if path == '/instructor/account/mfa/confirm' and method == 'POST':
            replacement, codes = auth.finish_enrollment(token, form.get('factor', ''))
            _disconnect_classroom(web, context['sid'])
            body = '<p>2단계 인증을 등록했습니다. 아래 복구 코드는 이 화면에서만 표시됩니다. 각 코드는 한 번만 사용할 수 있습니다. 다른 사람과 공유하지 말고 별도로 안전하게 보관하세요.</p><pre>'+escape('\n'.join(codes))+'</pre><a class="button" href="/instructor">수업 관리로 이동</a>'
            return _page(web, '복구 코드 보관', body, set_cookie=cookie(web, replacement),
                         seat=auth.session(replacement, touch=False))
        if path == '/instructor/account/password' and method == 'POST':
            # Validate the pair before consuming a one-use factor. The update
            # still requires reauthentication and checks the actor's revision.
            if form.get('new_password') != form.get('confirm_password'):
                raise ValueError('새 비밀번호가 서로 다릅니다.')
            _password_bytes(form.get('new_password'))
            actor = auth.reauthenticate(token, form.get('current_password'), form.get('factor', ''))
            web.identities.set_password(principal.username, form.get('new_password'), actor=actor)
            _disconnect_classroom(web, context['sid'])
            return PlatformResponse(303, None, {'Location': '/instructor/login', 'Set-Cookie': cookie(web, '', clear=True)})
        if path == '/instructor/accounts':
            if principal.role != 'admin':
                raise PlatformAccessDenied()
            if method == 'POST':
                section = _section_from_post(web, form)
                actor = auth.reauthenticate(token, form.get('current_password'), form.get('factor', ''))
                account = _admin_action(web, auth, actor, form)
                if section:
                    target = _grant_url(section, account)
                    return PlatformResponse(303, None, {'Location': target})
                return PlatformResponse(303, None, {'Location': GRANTS_URL if managing_grants else '/instructor/accounts'})
            scoped = web._scoped('InstructorSession ' + token, touch_session=False)
            if 'course_key' in form:
                section = _grant_section(scoped, form['course_key'])
                if not section or set(form) - {'course_key', 'account'} or ('account' in form and not form['account']):
                    return _invalid_section(scoped)
                return scoped._page('교수자 계정 관리',
                                    _accounts(scoped, csrf, section=section, account=form.get('account')),
                                    current_path=path, styles=ACCOUNT_STYLE + history.STYLE)
            if form:
                status, body = history.render(scoped, auth, form)
                return scoped._page('계정 관리 이력', body, status=status, current_path=path,
                                    current_query={'view': 'history'}, styles=ACCOUNT_STYLE + history.STYLE)
            return scoped._page('교수자 계정 관리', _accounts(scoped, csrf),
                                current_path=path, styles=ACCOUNT_STYLE + history.STYLE)
    except PlatformAccessDenied:
        return _page(web, '접근할 수 없습니다', '<p>관리자 계정이 필요하거나 권한이 변경되었습니다.</p>', status=403)
    except ValueError as exc:
        if path == history.PATH and method == 'POST':
            return _admin_retry(web, token, csrf, form, str(exc), 400)
        if method == 'POST' and path in {'/instructor/account/password', '/instructor/account/mfa'}:
            return _personal_retry(web, auth, token, path, str(exc), 400)
        return _page(web, '입력 확인', '<p role="alert">'+escape(str(exc))+'</p>'+retry, status=400)
    except PlatformAPIError as exc:
        if exc.status not in {401, 429}:
            raise
        if path == history.PATH and method == 'POST':
            message = '관리자 본인의 비밀번호와 새 인증 코드를 확인하세요.' if exc.status == 401 else exc.safe_message
            return _admin_retry(web, token, csrf, form, message, exc.status)
        if method == 'POST' and path.startswith('/instructor/account/'):
            response = _personal_retry(web, auth, token, path, exc.safe_message, exc.status)
            if exc.status == 429 and 'Retry-After' in exc.headers:
                return PlatformResponse(429, response.body, {**response.headers, 'Retry-After': exc.headers['Retry-After']})
            return response
        return _page(web, '인증 확인', '<p role="alert">'+escape(exc.safe_message)+'</p>'+retry, status=exc.status)
    raise PlatformAPIError(405, 'method_not_allowed', '이 화면에서는 해당 요청을 사용할 수 없습니다.')


def _confirm_form(csrf):
    return _form('/instructor/account/mfa/confirm', csrf,
                 _field('factor', '인증 앱에서 표시한 6자리 코드',
                        extra='inputmode="numeric" pattern="[0-9]{6}" autocomplete="one-time-code" maxlength="6"')
                 + '<button>코드 확인하고 등록 완료</button>')


def _personal_account(web, auth, token, context, *, status=200, notice=''):
    principal, csrf = context['principal'], context['csrf']
    full = context['level'] == 'full'
    mfa = auth.mfa_status(principal)
    current = _field('current_password', '현재 비밀번호', kind='password',
                     extra='autocomplete="current-password" maxlength="128"')
    body = notice + f'<p>{escape(principal.display_name)} · {escape(principal.username)}</p>'
    body += '<section id="account-mfa"><h2>2단계 인증</h2>'
    if mfa['enabled']:
        body += (f'<p>사용 중 · 남은 일회용 복구 코드 {mfa["recovery_remaining"]}개</p>'
                 '<p>인증 앱 분실 시 로그인 화면에서 복구 코드 하나를 사용하세요. 재등록은 관리자에게 요청하세요.</p>')
    else:
        body += ('<p>인증 앱에서 시간 기반 코드를 만듭니다. 관리자는 등록을 완료해야 수업에 접근할 수 있습니다.</p>'
                 + _form('/instructor/account/mfa', csrf, (current if full else '') + '<button>인증 앱 등록 시작</button>'))
    body += '</section>'
    if full:
        body += ('<section id="account-password"><h2>비밀번호 변경</h2><p>변경하면 모든 브라우저에서 로그아웃됩니다.</p>'
                 + _form('/instructor/account/password', csrf, current + (_factor() if mfa['enabled'] else '')
                         + _field('new_password', '새 비밀번호 (12~128자)', kind='password',
                                  extra='autocomplete="new-password" minlength="12" maxlength="128"')
                         + _field('confirm_password', '새 비밀번호 확인', kind='password',
                                  extra='autocomplete="new-password" maxlength="128"')
                         + '<button>비밀번호 변경하고 로그아웃</button>') + '</section>')
    body += _form('/instructor/logout', csrf, '<button class="secondary">로그아웃</button>')
    if full:
        scoped = web._scoped('InstructorSession ' + token, touch_session=False)
        return scoped._page('내 교수자 계정', body, status=status, current_path='/instructor/account', styles=ACCOUNT_STYLE)
    return _page(web, '내 교수자 계정', body, status=status, entry=True, seat=context)


def _personal_retry(web, auth, token, path, message, status):
    # A revoked session must not render a fresh form or read the course list.
    context = auth.session(token, allow_enrollment=True, touch=False)
    if path == '/instructor/account/mfa/confirm':
        if status == 401:
            message = '등록을 확인할 수 없습니다. 인증 앱에 표시된 새 코드를 입력하세요.'
        # Never fetch, rotate or repeat the setup key on a failed confirmation.
        body = (f'<p role="alert">{escape(message)}</p>' + _confirm_form(context['csrf'])
                + '<p class="help">설정 키가 없거나 10분이 지났다면 내 계정에서 등록을 다시 시작하세요.<br>'
                '<a href="/instructor/account">등록 화면으로 돌아가기</a></p>')
        return _page(web, '인증 앱 등록', body, status=status, seat=context)
    password = path.endswith('/password')
    anchor, label = ('account-password', '비밀번호 변경') if password else ('account-mfa', '인증 앱 등록')
    if status == 401:
        message = '현재 비밀번호를 확인하세요.'
        if password and auth.mfa_status(context['principal'])['enabled']:
            message += ' 인증 앱의 새 코드 또는 사용하지 않은 복구 코드를 입력하세요.'
    notice = (f'<div class="notice error" role="alert"><strong>{escape(message)}</strong>'
              f'<p>보안을 위해 입력값을 비웠습니다.</p><a class="ui-action quiet" href="#{anchor}">{label} 다시 시도</a></div>')
    return _personal_account(web, auth, token, context, status=status, notice=notice)


def _grant_section(web, key):
    if not isinstance(key, str) or not COURSE.fullmatch(key):
        return None
    try:
        course = web.courses.get_course(key)
    except PlatformNotFound:
        return None
    return course if course['status'] != 'archived' else None


def _grant_url(section, account=None):
    query = {'course_key': section['course_key']}
    if account:
        # Use the same opaque identifier as account history. Never put a
        # username, display name or credential in the redirect.
        query['account'] = account
    return history.PATH + '?' + urlencode(query) + '#course-grants'


def _invalid_section(web):
    return web._page('담당 분반 확인',
                     '<p role="alert">선택한 분반을 확인할 수 없습니다. 담당 수업에서 다시 선택하세요.</p>'
                     '<a class="ui-action primary" href="/instructor">담당 수업 확인</a>',
                     status=400, current_path=history.PATH)


def _section_from_post(web, form):
    if 'grant_context' not in form:
        return None
    if not isinstance(form['grant_context'], str) or len(form['grant_context']) > 1024:
        raise ValueError('수업 개요에서 분반을 다시 선택하세요.')
    try:
        key = verify_browser_value(web.secret, 'grant-section', form['grant_context'])['course_key']
    except (KeyError, TypeError, InvalidSignedValue):
        raise ValueError('분반 선택 시간이 지났습니다. 수업 개요에서 다시 선택하세요.') from None
    section = _grant_section(web, key)
    if not section:
        raise ValueError('선택한 분반을 다시 확인하세요.')
    if form.get('action') in {'grant', 'revoke'}:
        target = form.get('course_key') if form['action'] == 'grant' else form.get('grant', '').partition(':')[2]
        if target != key:
            raise ValueError('배정할 분반이 달라졌습니다. 분반을 다시 확인하세요.')
    elif form.get('action') != 'create' or form.get('role') == 'admin':
        raise ValueError('이 화면에서는 분반을 담당할 계정만 만들 수 있습니다.')
    return section


def _admin_retry(web, token, csrf, form, message, status):
    # The session may have been revoked while re-authenticating. Recheck before
    # loading account information. Only echo explicitly allowed, non-secret fields.
    scoped = web._scoped('InstructorSession ' + token, touch_session=False)
    if not scoped.principal or scoped.principal.role != 'admin':
        raise PlatformAccessDenied()
    action = form.get('action')
    try:
        section = _section_from_post(scoped, form)
    except ValueError:
        return _invalid_section(scoped)
    if action == 'create':
        anchor, label = 'create-account', '계정 생성'
        fields = {'username': 64, 'display_name': 100, 'role': 16}
    elif action in ('grant', 'revoke'):
        anchor, label = 'course-grants', '담당 분반 관리'
        fields = {'username': 64, 'course_key': 96} if action == 'grant' else {}
    else:
        anchor, label, fields = 'edit-account', '계정 변경', {}
    saved = {k: form[k] for k, limit in fields.items() if isinstance(form.get(k), str) and len(form[k]) <= limit}
    reset = _grant_url(section).split('#')[0] if section else history.PATH
    retry = (f'<div class="notice error" role="alert"><strong>{escape(message)}</strong>'
             '<p>비밀번호와 인증 코드는 다시 입력하세요. 이미 사용한 코드는 다시 쓸 수 없습니다.</p>'
             f'<a class="ui-action" href="#{anchor}">{label} 다시 시도</a> '
             f'<a class="ui-action quiet" href="{escape(reset)}#{anchor}">입력 초기화</a></div>')
    body = _accounts(scoped, csrf, notice=retry, create=saved if action == 'create' else {},
                     grant=saved if action == 'grant' else {}, section=section)
    return scoped._page('교수자 계정 관리', body, status=status, current_path=history.PATH,
                        styles=ACCOUNT_STYLE + history.STYLE)


def _admin_action(web, auth, actor, form):
    username, action = form.get('username'), form.get('action')
    if action == 'create':
        return web.identities.create(username, form.get('display_name'), form.get('role'), form.get('new_password'), actor=actor)
    elif action in {'enable', 'disable'}:
        web.identities.set_active(username, action == 'enable', actor=actor)
    elif action in {'grant', 'revoke'}:
        course = form.get('course_key', '')
        if 'grant' in form:
            # The picker carries a single existing pair. Neither identifier allows ':'.
            if action != 'revoke' or 'username' in form or 'course_key' in form or not isinstance(form['grant'], str):
                raise ValueError('회수할 담당 분반을 다시 선택하세요.')
            username, _, course = form['grant'].partition(':')
        if not username or not course:
            raise ValueError('대상 계정과 분반을 선택하세요.')
        if action == 'grant':
            try:
                web.courses.get_course(course)
            except PlatformNotFound:
                raise ValueError('선택한 분반이 더 이상 없습니다. 수업 목록에서 다시 선택하세요.') from None
        changed = web.identities.set_grant(username, course, allowed=action == 'grant', actor=actor)
        if not changed:
            raise ValueError('이미 배정된 계정입니다.' if action == 'grant' else '이미 회수된 권한입니다.')
        return changed
    elif action in {'revoke_sessions', 'reset_mfa'}:
        auth.revoke(username, actor=actor, reset_mfa=action == 'reset_mfa')
    elif action == 'password':
        web.identities.set_password(username, form.get('new_password'), actor=actor)
    else:
        raise ValueError('계정 작업을 다시 선택하세요.')


def _picker(name, label, placeholder, items, *, selected=None):
    items = list(items)
    match = any(value == selected for value, _ in items)
    options = ''.join(f'<option value="{escape(value)}"{" selected" if value == selected else ""}>{escape(text)}</option>'
                      for value, text in items)
    return (f'<label>{label}<select name="{name}" required>'
            f'<option value="" disabled{"" if match else " selected"}>{placeholder}</option>{options}</select></label>')


def _account_label(account):
    status = '' if account['active'] else ' · 중지'
    return f"{account['display_name']} ({account['username']}) · {ROLES[account['role']]}{status}"


def _grant_context(section, selected, account):
    heading = escape(course_location_label(section))
    key = section['course_key']
    body = f'<div data-testid="grant-context"><strong>{heading}</strong>'
    if selected:
        label = escape(_account_label(selected))
        if not selected['active']:
            state, badge = 'disabled', '계정 중지'
            status = f'{label} 계정은 중지 상태입니다. 계정 관리에서 상태를 확인하세요.'
        elif key in selected['courses']:
            state, badge = 'assigned', '배정 완료'
            status = f'{label} 계정은 이 분반에 배정되어 있습니다. 다시 로그인하면 담당 수업에서 확인할 수 있습니다.'
        else:
            state, badge = 'pending', '미배정'
            status = f'{label} 계정은 이 분반에 미배정 상태입니다. 계정과 분반을 확인하고 담당 분반 추가를 누르세요.'
        body += (f'<p data-testid="grant-status" role="status"><strong class="grant-badge" '
                 f'data-state="{state}">{badge}</strong> {status}</p>')
    elif account is not None:
        body += '<p role="alert">계정을 확인할 수 없습니다. 담당할 계정을 다시 선택하세요.</p>'
    return body + f'<a class="ui-action" data-testid="grant-return" href="/courses/{key}/instructor">수업 개요로 돌아가기</a></div>'


def _course_grants(accounts, courses, csrf, reauth, grant, section, account, scope):
    statuses = {'preparation': '준비 중', 'active': '운영 중', 'archived': '보관'}
    # Put the section before the title so a narrow select never hides it behind a long course name.
    labels = {course['course_key']: ' · '.join(filter(None, (
        section_label(course.get('section')), course_location_label({**course, 'section': ''}),
        statuses[course['status']]))) for course in courses}
    # Old permissions may outlive course deletion. Keep them visible only for revocation.
    missing = sorted({key for a in accounts for key in a['courses']} - labels.keys())
    stale = {key: f'삭제된 분반 {i}' for i, key in enumerate(missing, 1)}
    all_labels = {**labels, **stale}
    targets = [a for a in accounts if a['role'] != 'admin']
    key = section['course_key'] if section else None
    selected = next((a for a in targets if a['user_id'] == account), None)
    choices = [a for a in targets if a['active'] and key not in a['courses']]
    available = {key: labels[key]} if section else labels
    if selected in choices:
        grant = {'username': selected['username']}
    body = '<section id="course-grants"><h2>담당 분반 관리</h2>'
    if section:
        body += _grant_context(section, selected, account)
    body += ('<p>기관 관리자는 모든 분반에 접근할 수 있습니다. 조교와 평가자는 담당 분반을 조회할 수 있습니다. '
            '담당 분반을 변경하면 대상 계정은 다시 로그인해야 합니다.</p>'
            '<div id="grant-course"><h3>담당 분반 추가</h3>')
    if section:
        help_text = ('활성 계정 중 이 분반에 아직 배정되지 않은 계정만 선택할 수 있습니다.' if choices
                     else '이 분반에 추가로 배정할 수 있는 활성 계정이 없습니다.')
        body += f'<p>{help_text}</p><a class="ui-action" href="#create-account">새 계정 만들기</a>'
    elif not choices:
        body += '<p><a href="#create-account">교수자·조교·평가자 계정을 먼저 만드세요.</a></p>'
    if not labels:
        body += '<p><a href="/instructor/admin#course-registration">교과목과 첫 분반을 등록하세요.</a></p>'
    if choices and available:
        body += _form('/instructor/accounts', csrf,
                      scope + '<input type="hidden" name="action" value="grant">'
                      + _picker('username', '대상 계정', '계정 선택', ((a['username'], _account_label(a)) for a in choices),
                                selected=grant.get('username'))
                      + _picker('course_key', '담당할 분반', '교과목·분반 선택', available.items(), selected=key or grant.get('course_key'))
                      + reauth + '<button>담당 분반 추가</button>')
    body += '</div><div id="revoke-course"><h3>담당 분반 회수</h3>'
    pairs = [(a['username']+':'+course, _account_label(a)+' · '+all_labels[course])
             for a in targets for course in a['courses'] if not section or course == key]
    if pairs:
        body += _form('/instructor/accounts', csrf,
                      scope + '<input type="hidden" name="action" value="revoke">'
                      + _picker('grant', '회수할 권한', '계정과 담당 분반 선택', pairs)
                      + reauth + '<button>담당 분반 회수</button>')
    else:
        body += '<p>회수할 담당 분반이 없습니다.</p>'
    body += '</div></section><section id="account-list"><h2>계정별 담당 분반</h2>'
    rows = []
    for account in accounts:
        grants = '모든 분반' if account['role'] == 'admin' else ', '.join(all_labels[key] for key in account['courses']) or '미배정'
        username = escape(account['username'])
        name = f'{escape(account["display_name"])}<small>{username}</small>'
        target = escape(history.HISTORY + '&' + urlencode({'account': account['user_id']}))
        review = (f'<a class="ui-action" href="{target}#history-results" '
                  f'aria-label="{username} 계정 이력 보기">이력 보기</a>')
        rows.append((name, ROLES[account['role']], '활성' if account['active'] else '중지', escape(grants), review))
    return body + result_table(('계정', '역할', '상태', '담당 분반', '관리 이력'), rows,
                               f'총 {len(rows)}개 계정 · 이력에서 계정별 권한 변경과 로그인을 확인하세요.') + '</section>'


ACCOUNT_STYLE = """
.shell main section form{max-width:720px}
.shell main section label{display:grid;gap:4px;margin-block:12px}
.shell main section :is(input,select){min-width:0;max-width:100%;text-overflow:ellipsis}
#course-grants>div{padding:16px;border:1px solid var(--border);margin:16px 0}
#course-grants,#create-account{word-break:keep-all;overflow-wrap:anywhere}
#course-grants h3{margin:0}
#course-grants [data-testid=grant-context]{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px;
 background:var(--soft);border-inline-start:4px solid var(--link);overflow-wrap:anywhere}
#course-grants [data-testid=grant-context] p{flex-basis:100%;margin:0}
#course-grants .grant-badge{display:inline-block;padding:2px 8px;font-size:.875rem;line-height:1.6;
 background:var(--warning-bg);color:var(--warning);border:1px solid currentColor;border-radius:4px}
#course-grants .grant-badge[data-state=assigned]{background:var(--success-bg);color:var(--success)}
.account-tabs~section{container-type:inline-size;scroll-margin-top:16px}
.shell .account-tabs~section form{max-width:none}
#account-list small{display:block;color:var(--muted);font-size:13px}
#account-list .cell-value{word-break:keep-all;overflow-wrap:anywhere}
@media(min-width:1101px){
 #account-list thead th:nth-child(3){width:9%}
 #account-list thead th:nth-child(4){width:36%}
 #account-list thead th:last-child{width:15%}
}
@container (min-width:680px){
 :is(#create-account,#course-grants,#edit-account) form{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px 20px;align-items:end}
 :is(#create-account,#course-grants,#edit-account) form label{min-width:0;margin:0}
 :is(#create-account,#course-grants,#edit-account) form :is(input,select){height:48px}
 :is(#create-account,#course-grants,#edit-account) form button{grid-column:1/-1;justify-self:start;margin:0}
 #revoke-course label:first-of-type,#edit-account label:has([name=new_password]){grid-column:1/-1}
 #course-grants form{margin-top:12px}
}
"""


def _accounts(web, csrf, *, notice='', create=None, grant=None, section=None, account=None):
    accounts = web.identities.list_accounts()
    courses = web.courses.list_courses()
    scope = ''
    if section:
        # Use one snapshot for the label and the picker, even if a second
        # administrator removed or renamed this section during the request.
        section = next((c for c in courses if c['course_key'] == section['course_key']), None)
        if not section or section['status'] == 'archived':
            return ('<p role="alert">분반 정보가 변경되었습니다. 담당 수업에서 다시 선택하세요.</p>'
                    '<a class="ui-action primary" href="/instructor">담당 수업 확인</a>')
        signature = sign_browser_value(web.secret, 'grant-section', {'course_key': section['course_key']},
                                       lifetime_seconds=MAX_AGE)
        scope = f'<input type="hidden" name="grant_context" value="{escape(signature)}">'
    body = (history.navigation() + notice +
            '<p>계정 비활성화·권한 변경·비밀번호 변경은 기존 세션을 즉시 회수합니다. '
            '같은 인증 앱 코드는 한 번만 사용할 수 있습니다. 다음 작업은 새 코드로 진행하세요.</p>')
    reauth = _field('current_password', '작업하는 관리자 본인의 비밀번호', kind='password', extra='autocomplete="current-password" maxlength="128"')+_factor('관리자 본인의 새 인증 앱 코드 또는 복구 코드')
    create = create or {}
    roles = ((k, ROLES[k]) for k in ('instructor', 'assistant', 'evaluator', 'admin') if not section or k != 'admin')
    fields = (scope + '<input type="hidden" name="action" value="create">'
              + _field('username', '새 계정명', extra='maxlength="64" autocomplete="off" value="' + escape(create.get('username', '')) + '"')
              + _field('display_name', '표시 이름', extra='maxlength="100" value="' + escape(create.get('display_name', '')) + '"')
              + _picker('role', '역할', '역할 선택', roles, selected=create.get('role', 'instructor'))
              + _field('new_password', '초기 비밀번호 (12~128자)', kind='password',
                       extra='autocomplete="new-password" minlength="12" maxlength="128"')
              + reauth + '<button>계정 생성</button>')
    body += '<section id="create-account"><h2>계정 생성</h2>'
    if section:
        body += (f'<p><strong>{escape(course_location_label(section))}</strong> 담당 계정을 만듭니다. '
                 '계정 생성 후 담당 분반 추가를 완료해야 수업에 접근할 수 있습니다. '
                 f'<a href="{history.PATH}#create-account">전체 계정 관리</a></p>')
    body += _form(history.PATH, csrf, fields) + '</section>'
    body += _course_grants(accounts, courses, csrf, reauth, grant or {}, section, account, scope)
    actions = [('revoke_sessions', '모든 접속 회수'), ('disable', '계정 중지'), ('enable', '계정 활성화'), ('password', '비밀번호 재설정'), ('reset_mfa', '인증 앱 초기화')]
    body += '<section id="edit-account"><h2>계정 변경·긴급 회수</h2><p>인증 앱 초기화 후 해당 관리자는 앱을 다시 등록해야 수업에 접근할 수 있습니다.</p>'
    body += _form('/instructor/accounts', csrf,
                  _picker('username', '대상 계정', '계정 선택', ((a['username'], _account_label(a)) for a in accounts))
                  + _picker('action', '작업', '작업 선택', actions)
                  + '<label>새 비밀번호 (재설정만)<input name="new_password" type="password" autocomplete="new-password" maxlength="128"></label>'
                  + reauth + '<button>계정 변경 적용</button>')+'</section>'
    return body
