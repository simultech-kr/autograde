"""Short-lived, one-to-one signalling. Media and SDP are never written to disk."""
import base64
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import ipaddress
import json
from pathlib import Path
import re
import secrets
import stat
import threading
import time

from .platform_events import emit_operator_event
from .platform_service import PlatformAPIError
from .platform_state import utc_iso

TEACHER_PATH = re.compile(r'/instructor/api/v1/courses/([a-z0-9_-]{1,96})/classroom/students/([^/]{1,128})/screen-share')
STUDENT_PATH = '/v1/classroom/screen-share'
PRIVATE = tuple(map(ipaddress.ip_network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', 'fc00::/7')))
MAX_SECONDS = 300
LEASE_SECONDS = 15


def denied():
    return PlatformAPIError(403, 'screen_share_denied', '이 수업·실습실 연결에서 화면 공유 권한을 확인할 수 없습니다.')


def invalid():
    return PlatformAPIError(400, 'invalid_screen_share', '화면 공유 요청 형식이나 영상 연결 정보를 확인하세요.')


def conflict():
    return PlatformAPIError(409, 'screen_share_unavailable', '학생 IDE 연결과 현재 공유 상태를 확인하세요.')


class SharePolicy:
    def __init__(self, data, secret, proxy_secret):
        if set(data) != {'course_keys', 'lan_cidrs', 'trusted_proxy_ips', 'turn_url', 'turn_secret_file', 'proxy_secret_file'}:
            raise ValueError('invalid classroom screen sharing policy fields')
        self.courses = frozenset(data['course_keys'])
        if not self.courses or not all(re.fullmatch(r'[a-z0-9_-]{1,96}', key) for key in self.courses):
            raise ValueError('invalid screen sharing course list')
        self.networks = tuple(ipaddress.ip_network(net) for net in data['lan_cidrs'])
        if not self.networks or not all(any(net.version == parent.version and net.subnet_of(parent) for parent in PRIVATE) for net in self.networks):
            raise ValueError('screen sharing requires explicit private LAN networks')
        self.proxies = frozenset(ipaddress.ip_address(ip) for ip in data['trusted_proxy_ips'])
        if not self.proxies or not all(ip.is_loopback for ip in self.proxies):
            raise ValueError('configure the dedicated local HTTPS proxy address')
        self.url = data['turn_url']
        match = re.fullmatch(r'turns?:(\[[0-9A-Fa-f:]+\]|[.0-9]+):([0-9]{1,5})(?:\?transport=(udp|tcp))?', self.url)
        if not match or not 0 < int(match[2]) < 65536:
            raise ValueError('use the LAN TURN relay numeric address and port')
        self.relay = ipaddress.ip_address(match[1].strip('[]'))
        if not self.allows_ip(self.relay) or not 32 <= len(secret) <= 256:
            raise ValueError('invalid LAN relay or TURN shared secret')
        if not re.fullmatch(rb'[A-Za-z0-9._~-]{32,128}', proxy_secret) or hmac.compare_digest(proxy_secret, secret):
            raise ValueError('configure a separate private proxy credential')
        self.secret = secret
        self.proxy_secret = proxy_secret

    @classmethod
    def load(cls, path):
        path = Path(path)
        data = json.loads(path.read_text('utf-8'))
        def read_secret(key):
            file = path.parent / data[key]
            mode = file.lstat().st_mode
            if not stat.S_ISREG(mode) or mode & 0o077 or file.stat().st_size > 512:
                raise ValueError('screen sharing secrets must be private regular files')
            return file.read_bytes().strip()
        return cls(data, read_secret('turn_secret_file'), read_secret('proxy_secret_file'))

    def allows_ip(self, address):
        return any(address in net for net in self.networks)

    def check_connection(self, handler):
        server = handler.platform_server
        remote = ipaddress.ip_address(handler.client_address[0])
        # Only a local TLS proxy may attest a LAN address. Missing, appended
        # or client-controlled forwarding headers must never establish access.
        forwarded = handler.headers.get_all('X-Real-IP') or []
        proof = handler.headers.get_all('X-Autograde-Lan-Proxy') or []
        if (len(proof) != 1 or not hmac.compare_digest(proof[0].encode(), self.proxy_secret)
                or not server.public_base_url.startswith('https://') or remote not in self.proxies
                or len(forwarded) != 1 or handler.headers.get_all('X-Forwarded-Proto') != ['https']):
            raise denied()
        try:
            address = ipaddress.ip_address(forwarded[0])
        except ValueError:
            raise denied() from None
        if not self.allows_ip(address):
            raise denied()

    def rtc(self, share, role):
        username = f'{int(share.deadline)}:{share.share_id}:{role}'
        password = base64.b64encode(hmac.digest(self.secret, username.encode(), 'sha1')).decode()
        return [{'urls': [self.url], 'username': username, 'credential': password}]

    def validate_sdp(self, sdp, direction):
        if not isinstance(sdp, str) or not 40 <= len(sdp) <= 24576 or '\x00' in sdp:
            raise invalid()
        lines = sdp.splitlines()
        media = [line for line in lines if line.startswith('m=')]
        if (len(media) != 1 or not re.fullmatch(r'm=video [0-9]+ UDP/TLS/RTP/SAVPF [0-9 ]+', media[0])
                or {line for line in lines if line in {'a=sendonly','a=recvonly','a=inactive','a=sendrecv'}} != {'a=' + direction}
                or not any(line.startswith('a=fingerprint:sha-256 ') for line in lines)):
            raise invalid()
        candidates = [line.split() for line in lines if line.startswith('a=candidate:')]
        if not candidates:
            raise invalid()
        for fields in candidates:
            try:
                if len(fields) < 8 or fields[6:8] != ['typ', 'relay'] or ipaddress.ip_address(fields[4]) != self.relay:
                    raise invalid()
            except ValueError:
                raise invalid() from None
        return sdp


@dataclass
class Share:
    share_id: str
    course: str
    student: str
    client: str
    teacher: str
    teacher_session: str
    name: str
    deadline: float
    teacher_seen: float
    student_seen: float = 0
    status: str = 'requested'
    offer: str = ''
    answer: str = ''


def audit(share, event):
    # A random correlation ID and state only. No account, SDP, relay or browser credentials enter logs.
    emit_operator_event('screen_share_' + event, component='classroom', level='info',
                        request_id=share.share_id.removeprefix('share_'))


class ScreenSharing:
    def __init__(self, policy, *, clock=time.time):
        self.policy = policy
        self.clock = clock
        self.sessions = {}
        self.lock = threading.Lock()

    def expire(self):
        with self.lock:
            self._expire(self.clock())

    def _expire(self, now):
        for key, row in list(self.sessions.items()):
            if now >= row.deadline or (row.status not in {'stopped','declined'} and
                    (now - row.teacher_seen > LEASE_SECONDS or row.student_seen and now - row.student_seen > LEASE_SECONDS)):
                if row.status not in {'stopped', 'declined'}:
                    audit(row, 'expired')
                del self.sessions[key]

    def transact(self, role, course, student, client, payload, *, teacher='', teacher_session='', name=''):
        if course not in self.policy.courses:
            raise denied()
        action = payload.get('action')
        choices = {'request','poll','answer','stop'} if role == 'teacher' else {'poll','approve','decline','offer','stop'}
        if not isinstance(action, str) or action not in choices or set(payload) - {'action','share_id','sdp'}:
            raise invalid()
        if ('sdp' in payload) != (action in {'offer','answer'}):
            raise invalid()
        identity = payload.get('share_id')
        if identity is not None and (not isinstance(identity,str) or not re.fullmatch(r'share_[0-9a-f]{32}', identity)):
            raise invalid()
        if (action not in {'request','poll'} and not identity) or (action == 'request' and identity):
            raise invalid()
        with self.lock:
            now = self.clock()
            self._expire(now)
            key = course, student
            share = self.sessions.get(key)
            if action == 'request':
                if share and share.status not in {'stopped','declined'}:
                    if share.teacher_session != teacher_session or share.teacher != teacher:
                        raise conflict()
                else:
                    if not client or len(self.sessions) >= 128 or any(
                            row.teacher == teacher and row.status not in {'stopped','declined'} for row in self.sessions.values()):
                        raise conflict()
                    share = Share('share_' + secrets.token_hex(16), course, student, client, teacher, teacher_session,
                                  name, now + 60, now)
                    self.sessions[key] = share
                    audit(share, 'requested')
            if (share is None or (identity and share.share_id != identity)
                    or (role == 'teacher' and (share.teacher, share.teacher_session) != (teacher, teacher_session))
                    or (role == 'student' and share.client != client)):
                if action == 'poll':
                    return {'share': None}
                raise conflict()
            if role == 'teacher' and client != share.client and share.status not in {'stopped','declined'}:
                self.sessions.pop(key, None)
                audit(share, 'ide_disconnected')
                if action == 'poll':
                    return {'share': None}
                raise conflict()
            if role == 'teacher':
                share.teacher_seen = now
            else:
                share.student_seen = now
            if action in {'approve','decline'}:
                target = 'approved' if action == 'approve' else 'declined'
                if share.status not in {'requested',target}:
                    raise conflict()
                if share.status == 'requested':
                    share.deadline = now + (MAX_SECONDS if action == 'approve' else LEASE_SECONDS)
                    share.status = target
                    audit(share, target)
            elif action in {'offer','answer'}:
                expected, target, direction = ('approved','offered','sendonly') if action == 'offer' else ('offered','answered','recvonly')
                if share.status == target and getattr(share,action) == payload['sdp']:
                    pass
                elif share.status != expected:
                    raise conflict()
                else:
                    setattr(share,action,self.policy.validate_sdp(payload['sdp'], direction))
                    share.status = target
                    audit(share, target)
            elif action == 'stop' and share.status not in {'stopped','declined'}:
                share.status, share.offer, share.answer, share.deadline = 'stopped', '', '', now + LEASE_SECONDS
                audit(share, role + '_stopped')
            view = dict(share_id=share.share_id, course_key=course, instructor_name=share.name, status=share.status,
                        expires_at=utc_iso(datetime.fromtimestamp(share.deadline, timezone.utc)))
            result = {'share': view}
            if share.status in {'approved','offered','answered'}:
                result['ice_servers'] = self.policy.rtc(share, role)
                if role == 'teacher' and share.offer:
                    view['offer'] = share.offer
                if role == 'student' and share.answer:
                    view['answer'] = share.answer
            return result


def online_client(state, course, student):
    now = datetime.now(timezone.utc)
    with state._connection() as db:
        rows = db.execute("""SELECT c.client_session_id FROM classroom_clients c
            JOIN platform_students p ON p.id=c.student_id AND p.active=1
            JOIN platform_enrollments e ON e.student_id=p.id AND e.course_key=c.course_key AND e.active=1
            JOIN platform_sessions s ON s.session_id=c.session_id AND s.student_id=p.id
            JOIN platform_token_families f ON f.token_family_id=s.token_family_id
            WHERE c.course_key=? AND p.student_key=? AND c.closed_at IS NULL AND c.last_seen_at>=?
              AND s.revoked_at IS NULL AND s.access_token_expires_at>? AND f.revoked_at IS NULL
              AND f.compromised_at IS NULL ORDER BY c.last_seen_at DESC LIMIT 2""",
            (course, student, utc_iso(now - timedelta(seconds=45)), utc_iso(now))).fetchall()
    # Picking a window implicitly may capture another workspace at a shared seat.
    return rows[0][0] if len(rows) == 1 else None


def handle(handler, course, student):
    from .classroom_commands import ClassroomCommands
    from .instructor_account_web import authorization, enabled
    from .platform_state import PlatformAccessDenied, PlatformNotFound

    server = handler.platform_server
    shares = getattr(server, 'screen_sharing', None)
    if not shares:
        raise PlatformAPIError(404, 'screen_share_disabled', '이 수업 서버에서 화면 공유가 활성화되지 않았습니다.')
    shares.policy.check_connection(handler)
    payload = handler._read_json_object(max_bytes=32768)
    try:
        if course is None:
            token = handler._bearer_token()
            service = server.facade._service('access', token)
            session, owner = service._authorize(token, touch=False)
            if session.course_key not in shares.policy.courses:
                raise denied()
            client = payload.pop('client_session_id', None)
            with service.state._connection() as db:
                assignment = ClassroomCommands(service.state)._student(db, session, service._access_verifier(token), client, utc_iso())
            if not assignment or online_client(service.state, session.course_key, owner.student_key) != client:
                raise denied()
            return shares.transact('student', session.course_key, owner.student_key, client, payload)
        web = server.facade.instructor
        if not enabled(web) or handler.headers.get_all('Origin') != [web.web_url] or course not in shares.policy.courses:
            raise denied()
        cookies = handler._cookies()
        scoped = web._scoped(authorization(web, cookies, None), touch_session=False)
        if not scoped.principal or scoped.principal.read_only or scoped.courses.get_course(course)['status'] != 'active':
            raise denied()
        session, _ = scoped._session(cookies, required=True, touch=False)
        csrf = payload.pop('csrf', None)
        if not isinstance(csrf, str) or not hmac.compare_digest(csrf.encode(), session['csrf'].encode()):
            raise denied()
        client = online_client(web.courses.state, course, student)
        return shares.transact('teacher', course, student, client, payload, teacher=scoped.principal.user_id,
                               teacher_session=hashlib.sha256(csrf.encode()).hexdigest(), name=scoped.principal.display_name)
    except (PlatformAccessDenied, PlatformNotFound):
        raise denied() from None
    except (ValueError, TypeError):
        raise invalid() from None
