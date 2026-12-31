"""Exercise the installed Google edition without an OAuth client or an external request."""
from http.cookies import SimpleCookie
from pathlib import Path
import secrets
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace


def exercise(app):
    """Run only after Installation.install() has checked the wheel against the kit."""
    if app.log.get("google_available") is not True or app.python != app.root / ".venv/bin/python":
        raise ValueError("Google 설치판과 전용 실행 환경을 확인하세요.")
    # Send this fixture over stdin. No checkout path is on the child's import path.
    with TemporaryDirectory(dir=app.root.parent, prefix="google-connection-") as scratch:
        result = subprocess.run([app.python, "-IB", "-", scratch], input=Path(__file__).read_bytes(),
                                cwd=app.root, env=app.env, capture_output=True, timeout=60)
    if result.returncode or result.stdout != b"OK\n" or Path(scratch).exists():
        # Do not propagate raw callback URLs, cookies or account details from the subprocess.
        raise RuntimeError("Google 설치판의 학생 로그인·Classroom 연결 시험에 실패했습니다.")
    return dict(installed_wheel=True, synthetic_provider=True, both_callback_orders=True,
                scoped_cookies=True, session_bound_courses=True, disconnect=True,
                stale_callback_rejected=True, stale_disconnect_rejected=True,
                student_remains_active=True, scratch_removed=True)


_FLOW = {"teacher": "autograde_google_classroom_flow", "student": "autograde_google_flow"}
_EMAIL = "student@example.test"


class _Consent:
    def __init__(self):
        self.pending = {}
        self.token = secrets.token_urlsafe(24)

    def authorization_url(self, *, state, role, verifier, nonce):
        self.pending[role] = state, secrets.token_urlsafe(24), verifier, nonce
        return "https://127.0.0.1/readyz"

    def exchange(self, *, code, role, verifier, nonce):
        from autograde.google_provider import GoogleIdentity
        assert self.pending.pop(role)[1:] == (code, verifier, nonce)
        if role == "teacher":
            return GoogleIdentity("faculty", "faculty@example.test", self.token)
        assert role == "student"
        return GoogleIdentity("student", _EMAIL, hd="example.test")

    def courses(self, token):
        assert token == self.token
        return [{"id": "102", "name": "모의 수업"}]


def _receive(cookies, response, role, *, clearing=False):
    from autograde.google_auth_web import CALLBACK
    raw = response.headers["Set-Cookie"]
    bindings = []
    for line in (raw,) if isinstance(raw, str) else raw:
        (item,) = SimpleCookie(line).values()
        assert item["secure"] and item["httponly"] and item["samesite"] == "Lax"
        if item.key in _FLOW.values():
            bindings.append(item.key)
            assert item["path"] == CALLBACK and not item["domain"]
            assert item["max-age"] == ("0" if clearing else "300")
            assert bool(item.value) != clearing
        if item["max-age"] == "0":
            cookies.pop(item.key, None)
        else:
            cookies[item.key] = item.value
    assert bindings == [_FLOW[role]]


def _scenario(state, first):
    from autograde.platform_portal import CoursePortal
    sid = secrets.token_hex(16)
    active = {sid}
    sessions = SimpleNamespace(active_session_id=active.__contains__)
    identities = SimpleNamespace(browser_auth=True, prepare_browser_auth=lambda: sessions)
    provider = _Consent()
    portal = CoursePortal({"come3105": SimpleNamespace(state=state)}, secrets.token_bytes(32),
                          "https://127.0.0.1", "https://127.0.0.1:20000",
                          instructor=SimpleNamespace(identities=identities), google_provider=provider)
    auth = portal.google
    teacher, cookies = {"sid": sid}, {}

    def begin(role):
        reply = auth.connect(teacher) if role == "teacher" else auth.login({}, cookies)
        assert reply.status == 303
        _receive(cookies, reply, role)
        state_id, code, *_ = provider.pending[role]
        return dict(state=state_id, code=code)

    def finish(role, form):
        reply = auth.callback(form, cookies)
        assert reply.status == (200 if role == "teacher" else 303)
        _receive(cookies, reply, role, clearing=True)

    forms = {role: begin(role) for role in ("student", "teacher")}
    other = "student" if first == "teacher" else "teacher"
    started = time.time()
    finish(first, forms[first])
    assert set(cookies).intersection(_FLOW.values()) == {_FLOW[other]}
    finish(other, forms[other])
    assert not provider.pending and not set(cookies).intersection(_FLOW.values())
    member, _, account = portal.members.session(cookies)
    assert account["student_key"] == "990004" and account["login_provider"] == "google"
    assert auth.courses(teacher) == [{"id": "102", "name": "모의 수업"}]
    assert auth.courses({"sid": "other"}) is None
    grant = auth.classroom_connection(teacher)
    assert set(grant) == {"reference", "expires"} and started + 599 <= grant["expires"] <= time.time() + 601
    assert auth.disconnect(sid, reference=grant["reference"])
    assert auth.courses(teacher) is None and auth.classroom_connection(teacher) is None
    finish("teacher", begin("teacher"))
    assert not auth.disconnect(sid, reference=grant["reference"])
    assert auth.courses(teacher)[0]["id"] == "102"
    pending = begin("teacher")
    active.clear()  # The instructor session ended before the provider returned.
    assert auth.callback(pending, cookies).status == 403 and "teacher" in provider.pending
    assert auth.courses(teacher) is None and portal.members.session(cookies)[0] == member


def _offline(event, args):
    if event.startswith("socket."):
        raise RuntimeError("External requests are disabled")


def _main(scratch):
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode:
        raise RuntimeError("Run with an isolated installation interpreter")
    sys.addaudithook(_offline)
    site = Path(sysconfig.get_path("purelib")).resolve(strict=True)
    assert Path(sys.prefix).resolve() == Path.cwd() / ".venv" and site.is_relative_to(Path(sys.prefix))
    import google.auth.transport.requests  # noqa: F401
    import google.oauth2.id_token  # noqa: F401
    from autograde.google_membership import GoogleMembership
    from autograde.platform_state import PlatformStateStore

    state = PlatformStateStore(scratch / "synthetic.sqlite")
    roster = GoogleMembership(state)
    csv = f"student_key,email\n990004,{_EMAIL}\n".encode()
    pending = roster.preview_csv("come3105", csv, actor="faculty")
    roster.apply_csv("come3105", pending["change_id"], actor="faculty")
    for first in ("student", "teacher"):
        _scenario(state, first)
    for name, module in tuple(sys.modules.items()):
        if name.split(".")[0] in {"autograde", "google"} and getattr(module, "__file__", None):
            assert Path(module.__file__).resolve(strict=True).is_relative_to(site)
    print("OK")


if __name__ == "__main__":
    _main(Path(sys.argv[1]))
