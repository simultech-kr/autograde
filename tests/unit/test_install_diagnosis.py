"""A failed subprocess must never leak raw stderr into support diagnostics."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_installer.install_diagnosis import Diagnosis
finally:
    sys.path.pop(0)


SIGNAL = b"Next.js build worker exited with code: null and signal: SIGSEGV"
WRAPPER = ("install 중단 · RuntimeError · 기관 설정, 설치 권한과 여유 공간을 확인한 뒤 같은 설정으로 다시 실행하세요.\r\n"
           "npm failed (exit 1); check its output.").encode()
GOOGLE = (
    b"Processing ./server-google/source/release/school_autograde.whl\r\n"
    b"No broken requirements found.\r\nadded 66 packages in 2m\r\n"
    b"> autograde-instructor-web@0.1.0 build\r\n> next build --webpack\r\n"
    b"Creating an optimized production build ...\r\n" + SIGNAL + b"\r\n" + WRAPPER
)
PRIVATE = "TOKEN=private-key /home/test-private/secret.key 학번 990001 user@private.invalid"


def diagnose(*chunks):
    reader = Diagnosis()
    for chunk in chunks:
        reader.feed(chunk)
    report = reader.finish()
    assert report == reader.finish()
    assert set(report) == {"stage", "code", "message"}
    assert report["message"] and not report["message"].isascii()
    assert not reader._pending
    return report


def test_replayed_next_worker_error_at_every_chunk_boundary():
    expected = diagnose(GOOGLE)
    assert expected["stage"] == "web_build" and expected["code"] == "web_signal"
    assert "SIGSEGV" in expected["message"] and "원인은 확인되지" in expected["message"]
    for index in range(len(GOOGLE) + 1):
        assert diagnose(GOOGLE[:index], GOOGLE[index:]) == expected
    assert diagnose(*(bytes([byte]) for byte in GOOGLE)) == expected
    assert diagnose(SIGNAL) == expected
    assert diagnose(b"\x1b[31m" + SIGNAL + b"\x1b[0m") == expected


@pytest.mark.parametrize("data,stage,code", [
    ("", "unknown", "unknown"),
    ("install 중단 · RuntimeError · 기관 설정, 설치 권한과 여유 공간을 확인하세요.", "install", "unknown"),
    ("preflight 중단 · RuntimeError · 로컬 채점 이미지, Node.js를 확인하세요.", "input", "unknown"),
    ("Looking in links: /tmp/cache\rERROR: No matching distribution found", "python", "python"),
    ("Python venv와 ensurepip를 확인하세요.", "python", "python"),
    ("Processing /tmp/cache/x\nOSError: [Errno 28] No space left on device", "python", "no_space"),
    ("npm error code ENOSPC", "dependencies", "no_space"),
    ("npm error code EACCES", "dependencies", "permission_denied"),
    ("npm error code ENOTCACHED", "dependencies", "dependencies"),
    ("install 중단 · PermissionError · 폴더 권한을 확인하세요.", "install", "permission_denied"),
    ("npm failed (exit 1); check its output.", "unknown", "unknown"),
    ("install 중단 · RuntimeError · 원본을 확인하세요.\nnpm failed (exit 1)", "install", "unknown"),
    ("node: error while loading shared libraries: libatomic.so.1", "dependencies", "node_runtime"),
    ("Node.js >=24.15.0 <25 or >=26.0.0 <27 (stable) is required", "dependencies", "node_runtime"),
    ("Install prerequisites first: git, nginx", "input", "prerequisite"),
    ("Docker 엔진에 연결할 수 없습니다.", "input", "prerequisite"),
    ("기본 로컬 Docker 소켓을 확인하세요.", "input", "prerequisite"),
    ("승인한 채점 이미지를 찾지 못했습니다.", "input", "prerequisite"),
    ("기존 설치와 버전 또는 설정이 다릅니다.", "input", "input"),
    ("ac34029ae9c2 설치판과 CPU별 런타임의 지문을 확인하세요.", "input", "input"),
    ("classroom.local의 web_url에 기관에서 사용할 값을 지정하세요.", "input", "input"),
    ("Next.js build worker exited with code: 1 and signal: null", "web_build", "web_build_failed"),
    ("> next build --webpack\nnpm failed (exit 1)", "web_build", "web_build_failed"),
    ("▲ Next.js 16.4.6 (webpack)\nError: EPERM: denied", "web_build", "permission_denied"),
    ("Failed to compile.\nNo space left on device", "web_build", "no_space"),
])
def test_fixed_failure_hints(data, stage, code):
    raw = data.encode()
    report = diagnose(*(bytes([b]) for b in raw))
    assert (report["stage"], report["code"]) == (stage, code)


def test_detailed_cause_beats_wrapper_message():
    assert diagnose(GOOGLE, b"\nENOSPC") == diagnose(SIGNAL)
    assert diagnose(b"npm error ENOSPC\n", GOOGLE) == diagnose(b"npm error ENOSPC")
    assert diagnose(b"npm error EPERM\n", WRAPPER)["code"] == "permission_denied"
    assert diagnose(WRAPPER, b"\nlibatomic.so.1")["code"] == "node_runtime"


@pytest.mark.parametrize("data", [
    b"", GOOGLE, SIGNAL+b"_PRIVATE", b"Error: EPERM", b"npm error ENOSPC", b"\x00\xffSIGSEGV",
    b"\x1b[33mSIGSEGV\x1b[0m", SIGNAL.replace(b"SIGSEGV", b"SIGINVALID"), b"x" * 32768,
])
def test_diagnosis_never_returns_unknown_values_or_private_fields(data, capsys):
    secret = PRIVATE.encode()
    report = diagnose(secret, b"\n", data, b"\n", secret)
    serial = json.dumps(report, ensure_ascii=False)
    for text in PRIVATE.split()+["SIGINVALID", "SIGSEGV_PRIVATE"]:
        assert text not in serial
    assert capsys.readouterr() == ("", "")


def test_oversized_line_does_not_invent_error_or_hide_next_line():
    assert diagnose(b"x" * 8192, SIGNAL, b"\r\n", SIGNAL) == diagnose(SIGNAL)
    reader = Diagnosis()
    reader.feed(b"ENOSPC".ljust(8192, b" "))
    assert len(reader._pending) <= 8192
    reader.feed(b"X" * (2**20))
    assert not reader._pending
    reader.feed(SIGNAL)
    assert reader.finish()["code"] == "unknown"
    assert diagnose(b"ENOSPC".ljust(8192, b" "))["code"] == "no_space"


def test_generic_or_unknown_signal_is_not_a_worker_crash():
    assert diagnose(b"SIGSEGV")["code"] == "unknown"
    assert diagnose(SIGNAL+b"-PRIVATE")["code"] == "web_build_failed"
    assert diagnose(SIGNAL.replace(b"SIGSEGV", b"SIGPRIVATE"))["code"] == "web_build_failed"
    report = diagnose(SIGNAL.replace(b"SIGSEGV", b"SIGKILL"))
    assert report["code"] == "web_signal" and "SIGKILL" in report["message"]
    assert "메모리 부족" not in report["message"]
