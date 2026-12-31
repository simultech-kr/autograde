"""Coordinate disposable institution rehearsals that share fixed TCP listeners."""
from contextlib import ExitStack, contextmanager
import errno
import socket


_HOST = "127.0.0.1"
_TCP_PORTS = (18080, 18081, 18082)
_LEASE_PORT = 18082
_MESSAGES = {
    "rehearsal_busy": (
        "다른 설치·갱신 시험이 진행 중이거나 시험 잠금용 로컬 UDP 18082 포트를 사용 중입니다. "
        "진행 중인 시험이 끝난 뒤 다시 실행하거나 별도 시험 장비를 사용하세요."
    ),
    "ports": (
        "시험에 필요한 로컬 TCP 18080~18082 중 이미 사용 중인 포트가 있습니다. "
        "운영 서비스를 중지하지 말고 별도 시험 장비를 사용하세요."
    ),
    "guard_unavailable": (
        "설치·갱신 시험의 단독 실행 여부를 확인할 수 없습니다. "
        "시험 장비의 로컬 소켓 사용 권한과 시스템 자원을 확인하세요."
    ),
}


class GuardError(RuntimeError):
    def __init__(self, code):
        super().__init__(_MESSAGES[code])
        self.code = code


def check_ports():
    """Match the supervisor preflight, including reuse after a clean shutdown."""
    try:
        with ExitStack() as probes:
            for port in _TCP_PORTS:
                sock = probes.enter_context(socket.socket(socket.AF_INET, socket.SOCK_STREAM))
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind((_HOST, port))
    except OSError as exc:
        raise GuardError("ports" if exc.errno == errno.EADDRINUSE else "guard_unavailable") from None


@contextmanager
def exclusive_rehearsal():
    """Hold one lease across staging, server restarts, and cleanup.

    Unlike per-installation lock files, an exclusive loopback bind is shared
    across accounts and temporary directories in the same network namespace.
    UDP is distinct from the server's TCP ports. Never enable socket reuse on
    this lease, exchange packets, or pass its descriptor to child processes.
    The kernel drops the lease even if the test process exits abruptly.
    """
    with ExitStack() as stack:
        try:
            lease = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
            lease.bind((_HOST, _LEASE_PORT))
        except OSError as exc:
            raise GuardError("rehearsal_busy" if exc.errno == errno.EADDRINUSE else "guard_unavailable") from None
        check_ports()
        yield
