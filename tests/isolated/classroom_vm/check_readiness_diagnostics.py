"""Verify the diagnostic AMD64 trial without launching a machine or retrying failed work.

Only an isolated copy of the guest lesson adds fixed labels on an existing
failure path. The normal serial trial and its receipts remain independent.
"""
from argparse import ArgumentParser
from functools import partial
from hashlib import sha256
from inspect import getsource
import json
import os
from pathlib import Path
import sys
from textwrap import indent

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
import check_readiness_serial as serial
from check_field_trial import _private_module
from scripts.qa_files import _cli_path, _require

ERROR = "AMD64 수업 준비 점검의 입력 파일 또는 진단용 기록을 확인하세요."
LESSON = "seat_lesson.py"
ORIGINAL = "b8fd754ba9152e48b096569c6e4d07940992e8ef9aa430310a827670f654438f"
DIAGNOSTIC = "1187bebc815e9fb747dcd7ae8508ef057ce8336db80e5785983af3d43997c85a"
# SHA-256 of the original serial runner's full input map, sorted by name.
MANIFESTS = {
    "standard": "12209c944df1922d7e229629e753402e0c2f241d08428e3ce939083a28c7fff8",
    "google": "ab32ea25173391b0129a6106ee7512ce50284b941e5381d0870a64ac336cef40",
}


def _failed_cards(checks):
    """Copied into seat_lesson.py. Never print server-supplied text or identifiers."""
    reasons = {
        "workers": {
            "채점 엔진 응답 시간이 초과되었습니다.": "engine_timeout",
            "채점 엔진과 통신할 수 없습니다.": "engine_unavailable",
            "제출 기록 DB를 조회할 수 없습니다.": "records",
            "제출물 저장 공간이 부족합니다.": "storage_low",
            "남은 저장 공간을 확인할 수 없습니다.": "storage_unknown",
            "5분 넘게 채점을 기다리는 제출물이 있습니다.": "queue_delay",
            "5분 넘게 채점 중인 제출물이 있습니다.": "grading_delay",
        },
        "validation": {
            "교수자 과제 검증 작업자가 응답하지 않습니다.": "worker_unavailable",
            "채점이나 과제 검증이 진행 중이어서 Python 예제 점검을 시작하지 못했습니다.": "python_busy",
            "교수자 검증 이미지 조회 시간이 초과되었습니다.": "image_timeout",
            "엔진에 연결하지 못해 검증 이미지를 조회하지 못했습니다.": "engine_unavailable",
            "격리 환경에서 Python 3.12 실행을 확인하지 못했습니다.": "python_runtime_unavailable",
            "Python 예제 준비 또는 채점 점검이 중단됐습니다.": "python_check_failed",
            "예제의 점수 또는 테스트별 실행 결과가 예상과 다릅니다.": "python_score_mismatch",
        },
        "exports": {
            "임시 저장 경로나 잠금 파일을 사용할 수 없습니다.": "cache_path",
            "서버에 임시 파일을 관리할 권한이 없습니다.": "cache_permissions",
            "임시 저장 공간이 부족합니다.": "cache_space",
            "내보내기 또는 정리가 진행 중이거나 임시 보관 한도에 도달했습니다.": "cache_busy",
        },
    }
    states = ("error", "warning", "checking", "unknown", "ok")
    for key in ("workers", "next", "portal", "validation", "exports"):
        card = checks.get(key)
        if type(card) is not dict or "state" not in card:
            print("[trial] readiness", key, "missing no_state", flush=True)
            continue
        state = next((s for s in states if card["state"] == s), "invalid")
        summary = card.get("summary")
        summary = summary if type(summary) is str else ""
        reason = reasons.get(key, {}).get(summary, "unclassified")
        if state == "ok":
            if key != "validation" or "정답 100점, 오답 0점" in summary:
                continue
            reason = "unexpected_result"
        elif key in ("next", "portal") and type(card.get("details")) is list:
            for line in card["details"]:
                if type(line) is not str:
                    continue
                if key == "next" and line == "내부 화면 서버: 응답 시간 초과":
                    reason = "next_timeout"
                if key == "portal" and line.endswith(" · 점검 시간 초과"):
                    reason = "portal_timeout"
        print("[trial] readiness", key, state, reason, flush=True)


def instrument(raw):
    _require(sha256(raw).hexdigest() == ORIGINAL, ERROR)
    source = raw.decode()
    check = ('    assert all(checks[k]["state"] == "ok" for k in ("workers", "next", "portal", "validation", "exports"))\n'
             '    assert "정답 100점, 오답 0점" in checks["validation"]["summary"]\n')
    _require(source.count(check) == 1, ERROR)
    wrapped = ("    try:\n" + indent(check, "    ") +
               "    except (AssertionError, KeyError, TypeError):\n"
               "        _failed_cards(checks)\n"
               "        raise\n")
    body = (source.replace(check, wrapped) + "\n\n" + getsource(_failed_cards)).encode()
    _require(sha256(body).hexdigest() == DIAGNOSTIC, ERROR)
    compile(body, LESSON, "exec")
    return body


def original_pins(edition, pins):
    # Only the retry association uses the earlier digest. A changed checker,
    # installer, guest or other input must not inherit a failed trial's key.
    _require(edition in MANIFESTS and pins.get(LESSON) == DIAGNOSTIC, ERROR)
    previous = {**pins, LESSON: ORIGINAL}
    _require(sha256(json.dumps(previous, sort_keys=True).encode()).hexdigest() == MANIFESTS[edition], ERROR)
    return previous


def amd64():
    runner = serial.amd64()
    private = _private_module("readiness_ubuntu")
    baseline = private.payload
    key, receipt = runner.retry_key, runner.receipt

    def payload(cpu, edition):
        _require(cpu == "amd64" and edition in MANIFESTS, ERROR)
        files = baseline(cpu, edition)
        return {**files, LESSON: instrument(files[LESSON])}

    def association(edition, work, pins, files):
        return key(edition, work, original_pins(edition, pins), files)

    def record(edition, pins, files, result, transcript, size):
        original_pins(edition, pins)
        return dict(receipt(edition, pins, files, result, transcript, size), readiness_diagnostics=True)

    # manifest() hashes and writes the same bytes in the private input builder.
    # Keep run_one untouched, including the guard against a third failed copy.
    private.inputs.payload = payload
    runner.inputs = partial(private.manifest, cpu="amd64")
    runner.retry_key = association
    runner.receipt = record
    return runner


def check(media, output, *, verify):
    _require(verify is True, ERROR)
    amd64().pair(media, output, verify=True)
    return dict(passed=True, architecture="x86_64", emulated=True, vcpus=2, tcg_thread="single",
                readiness_diagnostics=True, release=serial.baseline.inputs.COMMITS[2][:12],
                physical_server=False, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--verify", action="store_true", required=True)
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -ISB as an ordinary user.")
    print(json.dumps(check(**vars(cli.parse_args())), sort_keys=True))
