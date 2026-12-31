"""Stage pinned classroom inputs for an offline, emulated Ubuntu AMD64 trial."""
from hashlib import file_digest, sha256
from io import BytesIO
import tarfile

from check_field_trial import _private_module
import connection_update_payload as seat
from scripts import build_retry_field
from scripts.delivery_signature.verify import _regular
from scripts.qa_files import _require

# Isolate the old port so the earlier update remains independently reproducible.
port = _private_module("seat_x86_inputs")
CHECKER, IMAGE, NODE, TRIAL = port.CHECKER, port.IMAGE, port.NODE, port.TRIAL
ERROR = "Ubuntu AMD64 수업 갱신 시험의 원본 파일과 판을 확인하세요."


def _failure_only(program):
    """Leave the real command, checks, data and exit status intact, including unsuccessful exits."""
    marker = b'        print("AG-ERROR", type(exc).__name__)'
    _require(program.count(marker) == 1, ERROR)
    diagnostics = '''        if isinstance(exc, RuntimeError):
            text = str(exc)
            labels = {
                "npm failed": "npm", "node failed": "node", "python failed": "python",
                "timed out": "timeout", "초과": "limit", "Next.js 시험 실패": "next_http",
                "로컬 포트": "next_start", "포털": "portal", "백업": "backup",
                "backup": "snapshot", "manifest": "manifest", "업그레이드": "upgrade",
                "설치 경로": "installation", "실행 중": "busy", "응답": "response",
                "승인": "approval", "권한": "access", "배포": "release",
                "공간": "storage", "업데이트": "update", "이전": "prior",
                "수업": "course", "바뀌": "changed", "변경": "modified",
                "전환": "transition", "유효": "validation", "설정": "config",
                "SIGSEGV": "segfault", "SIGILL": "cpu", "SIGKILL": "killed",
                "No space left": "full", "Permission denied": "permission",
                "실패": "failed", "무결성": "integrity", "파일": "file",
            }
            print("[trial] classification", *[tag for word, tag in labels.items() if word in text])
            print("[trial] free MiB", os.statvfs(HOME).f_bavail * os.statvfs(HOME).f_frsize // (1 << 20))
            try:
                kernel = subprocess.run(["dmesg"], capture_output=True, timeout=5)
                if not kernel.returncode:
                    print("[trial] oom", kernel.stdout.count(b"oom-kill:"),
                          "segfault", kernel.stdout.count(b"segfault at"))
            except (OSError, subprocess.SubprocessError):
                pass
'''
    return program.replace(marker, diagnostics.encode() + marker)


def guest():
    """Apply the reviewed CPU, disk and client timeout adaptations to this release's guest."""
    source = seat.guest()
    adapter = _private_module("seat_x86_inputs")
    adapter.BASE = "af5691107adcf197ee0154809c554bad1ba996c90ad8b1aee9ea137955f60711"

    def read(path, limit):
        _require(path == adapter.HERE / "seat_update_guest.py" and len(source) <= limit, ERROR)
        return source

    adapter._read = read
    reviewed = adapter.guest()
    _require(sha256(reviewed).hexdigest() == "a5655d690a3aab49778f49d5c0be5d62fda45ac3efc34be0cdd71a383e98bbcb", ERROR)
    return _failure_only(reviewed)


def delayed_rollback(source):
    """Keep the immediate denial strict. A slow TCG rollback can outlive device approval."""
    _require(sha256(source).hexdigest() == "6eea8d57b334f093a6680d51f25dc970d95d3234184bdf9a08f038c2291e0757",
             ERROR)
    program = source.decode()
    for old, new in (
        ("import secrets", "import secrets\nfrom time import monotonic"),
        ("    unclaimed: dict", "    unclaimed: dict\n    deadline: float"),
        ("def _denied(app, demo, state):", "def _denied(app, demo, state, *, rollback=False):"),
        ('        assert api.request(route, payload=fields, expected=(status,))["error"]["code"] == reason',
         '''        expired = rollback and route == _AUTH + "/token" and monotonic() >= state.deadline
        expected_reason = "expired_token" if expired else reason
        actual = api.request(route, payload=fields, expected=(status,))["error"]["code"]
        assert actual == expected_reason
        if rollback and route == _AUTH + "/token":
            print("[trial] denied approval after rollback", expected_reason, flush=True)'''),
        ('    def prepare(*, approve):', '    deadlines = []\n\n    def prepare(*, approve):'),
        ('        payload = dict(device_code=device["device_code"], claim_code=claim["code"])',
         '''        assert type(device["expires_in"]) is int and device["expires_in"] == 300
        deadlines.append(monotonic() + device["expires_in"])
        payload = dict(device_code=device["device_code"], claim_code=claim["code"])'''),
        ('prepare(approve=True)["device_code"], prepare(approve=False))',
         'prepare(approve=True)["device_code"], prepare(approve=False), deadlines[1])'),
        ('    assert isinstance(state, _Disconnected) and state.api is app.api\n    _denied(app, demo, state)',
         '    assert isinstance(state, _Disconnected) and state.api is app.api\n    _denied(app, demo, state, rollback=True)'),
    ):
        _require(program.count(old) == 1, ERROR)
        program = program.replace(old, new)
    return program.encode()


def inputs(media, edition, tar=None):
    _require(seat.reference(edition)["source_commit"] == seat.COMMITS[1], ERROR)
    files = {
        name: (media / ("Autograde-Portal-Review-" + seat.COMMITS[i][:12]) / "candidate/portal"
               / f"Autograde-Portal-{edition}.zip", seat.INSTALLERS[edition, i], 34 << 20)
        for i, name in enumerate(("old.zip", "new.zip"), 1)
    }
    files["update.pyz"] = (media / ("Autograde-Portal-Update-" + seat.COMMITS[2][:12]) / seat.kit.NAME,
                           seat.kit.PIN, 1 << 20)
    files["checker.pyz"] = (media / ("Autograde-Ubuntu-Check-" + build_retry_field.RELEASE)
                            / "Autograde-Check-ubuntu-amd64.pyz", CHECKER, 160 << 20)
    pins = {}

    def append(name, stream, size):
        if tar is not None:
            member = tarfile.TarInfo(name)
            member.size, member.mode = size, 0o600
            tar.addfile(member, stream)

    for name, (path, pin, limit) in files.items():
        with _regular(path) as (stream, size):
            _require(0 < size <= limit and file_digest(stream, "sha256").hexdigest() == pin,
                     f"Check original {edition} {name}")
            pins[name] = pin
            stream.seek(0)
            append(name, stream, size)
    payload = seat.helpers()
    payload["connection_update_ide.py"] = delayed_rollback(payload["connection_update_ide.py"])
    payload["seat_update_guest.py"] = guest()
    common = seat.lesson()
    _require(common.count(seat.IMAGE.encode()) == 1, ERROR)
    payload["seat_lesson.py"] = common.replace(seat.IMAGE.encode(), IMAGE.encode())
    for name, data in payload.items():
        compile(data, name, "exec")
        pins[name] = sha256(data).hexdigest()
        append(name, BytesIO(data), len(data))
    listing = seat.vm.arm.run.sums(pins)
    append("SHA256SUMS", BytesIO(listing), len(listing))
    return pins
