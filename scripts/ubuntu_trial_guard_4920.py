"""Contain a single Ubuntu trial, including detached services in older checkers."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


# The original checker allows 1800 s for pytest, plus a separate preflight,
# grader preparation and four dependency steps. This is an outer failsafe.
_LIMIT = 3600
_UNWIND = 115
_SETTLE = 1
_STOP = 100  # the installed ASGI supervisor has a 95 s shutdown window
_KILL = 10
_POLL = 0.1
_UPDATE = 60
_CHILDREN = Path("/proc/thread-self/children")
_FAILED = 125


def _notice(text):
    try:
        os.write(2, ("Ubuntu 수업 점검 · " + text + "\n").encode())
    except OSError:
        pass


def _enable(parent):
    import ctypes

    # Only the new, dedicated child gets these properties. An unrelated
    # process started by the CLI can never be adopted by this subreaper.
    prctl = ctypes.CDLL(None).prctl
    if prctl(36, 1, 0, 0, 0) or prctl(1, signal.SIGTERM, 0, 0, 0):
        raise OSError("subreaper unavailable")
    if os.getppid() != parent or _CHILDREN.read_bytes().strip():
        raise OSError("unexpected process tree")
    fd = os.pidfd_open(os.getpid())
    try:
        signal.pidfd_send_signal(fd, 0)
    finally:
        os.close(fd)


def _notify_child(pid, sig):
    # A /proc snapshot can be stale. Pin the process and confirm it is still
    # *our* direct, live child. Never signal a host PID read from a file.
    try:
        fd = os.pidfd_open(pid)
        try:
            status = os.waitid(os.P_PIDFD, fd, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            if status is None:
                signal.pidfd_send_signal(fd, sig)
        finally:
            os.close(fd)
    except (ChildProcessError, ProcessLookupError):
        pass


def _drain(seconds, sig=None):
    """Reap through successive generations, even across setsid() boundaries."""
    until = time.monotonic() + seconds
    sent = set()
    while True:
        try:
            pid, _ = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            return True
        if pid:
            sent.discard(pid)
            continue
        if sig is not None:
            for raw in _CHILDREN.read_bytes().split():
                pid = int(raw)
                if pid not in sent:
                    _notify_child(pid, sig)
                    sent.add(pid)
        if time.monotonic() >= until:
            return False
        time.sleep(_POLL)


def _guard(argv, cwd, env, parent, cancelled):
    signal.signal(signal.SIGCHLD, signal.SIG_DFL)
    _enable(parent)
    if cancelled():
        return 130
    child = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, start_new_session=True)
    deadline = time.monotonic() + _LIMIT
    while child.poll() is None and not cancelled() and time.monotonic() < deadline:
        time.sleep(_POLL)
    status = child.poll()
    if status is None:
        _notice("중단 요청 또는 전체 시간 초과로 이번 모의 수업을 종료합니다.")
        child.send_signal(signal.SIGINT)
        try:
            child.wait(timeout=_UNWIND)
        except subprocess.TimeoutExpired:
            pass  # the direct child is included in the cleanup below
        status = 130 if cancelled() else 124
    if _drain(_SETTLE):
        return status if status >= 0 else 128 - status
    # A checker can have reported success before its server was left behind.
    # Report failure even if we manage to stop every remaining process.
    _notice("실행 중인 임시 프로세스가 남아 이번 시험을 실패로 처리합니다.")
    if _drain(_STOP, signal.SIGTERM) or _drain(_KILL, signal.SIGKILL):
        _notice("이번 시험에 속한 프로세스를 정리했습니다. 결과를 다시 검증하세요.")
    else:
        _notice("정리 미완료입니다. 재실행 전에 전산 담당자에게 임시 서비스 종료를 요청하세요.")
    return _FAILED


def run(argv, *, cwd, env):
    """Run a packaged checker from the single-threaded Ubuntu lab CLI."""
    if sys.platform != "linux":
        _notice("Ubuntu 시험 장비에서 실행하세요.")
        return _FAILED
    cancelled = False

    def cancel(*_):
        nonlocal cancelled
        cancelled = True

    parent = os.getpid()
    saved = {s: signal.signal(s, cancel) for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
    try:
        pid = os.fork()
        if pid == 0:
            result = _FAILED
            try:
                result = _guard(argv, cwd, env, parent, lambda: cancelled)
            except Exception:
                _notice("실행 또는 정리를 확인하지 못했습니다. Ubuntu 프로세스 권한과 임시 서비스를 확인하세요.")
            finally:
                os._exit(result)
        sent = False
        start = time.monotonic()
        next_update = start + _UPDATE
        while True:
            done, status = os.waitpid(pid, os.WNOHANG)
            if done:
                rc = os.waitstatus_to_exitcode(status)
                if rc < 0:
                    _notice("점검 도구가 비정상 종료되었습니다. 임시 서비스의 종료 상태를 확인하세요.")
                    return _FAILED
                return 130 if cancelled and rc == 0 else rc
            if cancelled and not sent:
                # This child has not been reaped. No PID reuse is possible.
                os.kill(pid, signal.SIGTERM)
                sent = True
            now = time.monotonic()
            if now >= next_update:
                state = "종료 대기 중" if sent else "점검기 실행 중"
                _notice(f"{state} · 경과 {int(now - start)}초 · 종료 결과를 기다려 주세요.")
                next_update = now + _UPDATE
            time.sleep(_POLL)
    except OSError:
        _notice("점검 프로세스를 확인할 수 없습니다. 권한과 시험 장비 상태를 확인하세요.")
        return _FAILED
    finally:
        for sig, handler in saved.items():
            signal.signal(sig, handler)
