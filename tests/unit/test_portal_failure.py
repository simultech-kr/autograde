"""Synthetic installer output only. No installation, child process or network."""
from io import BytesIO
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_installer import portal_failure as failure
finally:
    sys.path.pop(0)


_CATEGORY = b"[deploy] category SIGSEGV"
_NPM = b"[deploy] category npm failed"
_LABELS = b"[deploy] install exit 1\r\n" + _CATEGORY + b"\r\n" + _NPM + b"\r\n[deploy] category RuntimeError"
_WORKER = b"Next.js build worker exited with code: null and signal: SIGSEGV"
_ERROR = b"npm failed (exit 1); check its output."
_JSON = json.dumps(dict(ok=False, error="RuntimeError", message=_ERROR.decode())).encode()
_PRIVATE = "TOKEN=hidden_x9 /srv/secret-5821/.npmrc student@example.invalid 학번-88889999"


def _check(stream, stage, code, signal=None):
    result = failure.diagnose(stream)
    assert set(result) == {"stage", "code", "signal", "message"}
    assert (result["stage"], result["code"], result["signal"]) == (stage, code, signal)
    assert result["message"] and not result["message"].isascii()
    if signal:
        assert signal in result["message"]
        assert "원인은 확인되지 않았습니다" in result["message"]
        assert all(word in result["message"] for word in ("node --version", "npm --version", "preflight", "프로필"))
        assert "메모리 부족" not in result["message"]
    return result


class _ShortRead(BytesIO):
    def __init__(self, raw, step):
        super().__init__(raw)
        self.step = step

    def read(self, size=-1):
        assert 0 < size <= 8192
        return super().read(min(self.step, size))


@pytest.mark.parametrize("raw", [
    _LABELS, _NPM + b"\r" + _CATEGORY, _CATEGORY + b"\n" + _JSON,
    b"\x1b[33m" + _CATEGORY + b"\x1b[0m\r" + _NPM,
    b"npm error signal SIGSEGV", b"npm ERR! signal SIGSEGV\n" + _JSON,
])
def test_category_is_not_worker_evidence(raw):
    for width in (1, 3, 16, 8192):
        stream = _ShortRead(raw, width)
        result = _check(stream, "npm", "npm_signal", "SIGSEGV")
        assert not stream.closed
        assert "작업자 종료 여부와 원인은 확인되지" in result["message"]


@pytest.mark.parametrize("signal", ["SIGSEGV", "SIGILL", "SIGBUS", "SIGTERM", "SIGABRT", "SIGTRAP", "SIGKILL"])
def test_worker_requires_a_direct_line_and_beats_npm_summary(signal):
    worker = _WORKER.replace(b"SIGSEGV", signal.encode())
    raw = (b"Processing package\r\nadded 12 packages\r> next build --webpack\r"
           b"\x1b[31m" + worker + b"\x1b[0m\r\n" + _JSON)
    expected = _check(BytesIO(worker), "web_build", "web_signal", signal)
    assert "빌드 작업자가" in expected["message"]
    assert failure.diagnose(_ShortRead(raw, 1)) == expected
    assert failure.diagnose(BytesIO(_LABELS + b"\n" + worker)) == expected


@pytest.mark.parametrize("raw,stage,code", [
    (b"", "unknown", "unknown"),
    (b"SIGSEGV", "unknown", "unknown"),
    (_CATEGORY, "unknown", "unknown"),
    (_NPM, "npm", "npm_failed"),
    (_ERROR, "npm", "npm_failed"),
    (_JSON, "npm", "npm_failed"),
    (b"\xffSIGSEGV\x00\n" + _JSON, "npm", "npm_failed"),
    (_CATEGORY + b"_PRIVATE\n" + _NPM, "npm", "npm_failed"),
    (_LABELS + b"\n[deploy] category SIGBUS", "npm", "npm_failed"),
    (_WORKER + b"_PRIVATE", "web_build", "web_build_failed"),
    (b"> next build --webpack\n" + _JSON, "web_build", "web_build_failed"),
    (b"npm error code ENOSPC\n" + _LABELS, "dependencies", "no_space"),
    (b"npm error EACCES\n" + _JSON, "dependencies", "permission_denied"),
    (b"node: libatomic.so.1 not found", "dependencies", "node_runtime"),
    (b"Python ensurepip failed\n" + _JSON, "python", "python"),
    (b"Install prerequisites first: docker", "input", "prerequisite"),
    (b"npm error ENOTCACHED", "dependencies", "dependencies"),
])
def test_unknown_or_specific_error_never_invents_a_signal(raw, stage, code):
    _check(BytesIO(raw), stage, code)


@pytest.mark.parametrize("raw", [_WORKER, _LABELS, _JSON, b"\xff\x00", b"npm error ENOSPC"])
def test_private_data_does_not_leave_reader(raw, capsys):
    secret = _PRIVATE.encode()
    result = failure.diagnose(BytesIO(secret + b"\r\n" + raw + b"\n" + secret))
    assert result == failure.diagnose(BytesIO(raw))
    assert all(word not in json.dumps(result, ensure_ascii=False) for word in _PRIVATE.split())
    assert capsys.readouterr() == ("", "")


def test_oversize_line_is_skipped_in_full_then_recovers():
    raw = _WORKER.ljust(8192, b" ")
    _check(_ShortRead(raw, 21), "web_build", "web_signal", "SIGSEGV")
    _check(_ShortRead(raw + b" " + _LABELS, 21), "npm", "npm_signal", "SIGSEGV")
    _check(BytesIO(b"x" * 8192 + _CATEGORY + b"\n" + _NPM), "npm", "npm_failed")
    _check(BytesIO(_CATEGORY.ljust(8193, b" ") + b"\r\n" + _WORKER), "web_build", "web_signal", "SIGSEGV")


def test_output_limit_takes_priority_even_after_specific_failure(monkeypatch):
    assert failure._BUDGET == 32 << 20
    monkeypatch.setattr(failure, "_BUDGET", len(_WORKER))
    _check(_ShortRead(_WORKER, 1), "web_build", "web_signal", "SIGSEGV")
    stream = _ShortRead(_WORKER + b"\n" + _PRIVATE.encode(), 5)
    _check(stream, "unknown", "output_limit")
    assert stream.tell() == len(_WORKER) + 1


def test_read_error_suppresses_exception_and_incomplete_result(capsys):
    class Interrupted:
        calls = 0

        def read(self, size):
            self.calls += 1
            if self.calls == 1:
                return _WORKER + b"\n"
            raise OSError(_PRIVATE)

    stream = BytesIO()
    stream.close()
    result = _check(Interrupted(), "unknown", "read_error")
    assert failure.diagnose(stream) == result
    assert _PRIVATE not in result["message"]
    assert capsys.readouterr() == ("", "")
