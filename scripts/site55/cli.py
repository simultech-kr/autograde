"""Self-contained seat checker. No command-line data or exception text in diagnostics."""
import argparse
import json
import os
import secrets
import sys
import time

from scripts.site55 import receipt
from scripts.site55.catalog import APPLICATION, GUIDANCE, LABELS, VERSION

ERRORS = {
    "runtime": "Python 3.12 일반 계정에서 -ISB로 실행하세요.",
    "arguments": "명령의 옵션과 값을 확인하세요. --help로 사용법을 볼 수 있습니다.",
    "address": "기관 HTTPS 주소를 확인하세요. 경로, 예시 도메인과 내부 포트 18080~18082는 사용할 수 없습니다.",
    "separate": "포털과 API는 서로 다른 호스트 또는 포트를 사용하세요. 443만 쓰는 경우 호스트 두 개가 필요합니다.",
    "visit": "같은 회차에서 발급한 32자리 점검 코드를 사용하세요.",
    "seat": "두 파일을 좌석 A, B 순서로 선택하세요.",
    "duplicate": "서로 다른 두 좌석에서 각각 실행하고 새 파일을 선택하세요.",
    "time": "좌석 시계와 점검 시각을 확인하고 두 좌석을 2시간 이내에 다시 검사하세요.",
    "target": "같은 대상의 포털 주소와 채점 API 주소를 사용하세요.",
    "release": "두 좌석 모두 현재 판의 도구로 점검하세요.",
    "format": "좌석에서 저장한 원본 JSON인지 확인하세요. 내용을 편집하지 마세요.",
    "path": "비공개 로컬 폴더의 일반 JSON 파일을 지정하세요. 링크는 사용할 수 없습니다.",
    "exists": "결과 파일이 이미 있습니다. 새 파일명을 지정하세요.",
    "write": "결과를 저장하지 못했습니다. 쓰기 권한과 빈 공간을 확인하고 새 파일로 재시도하세요.",
    "interrupted": "사용자가 점검을 중단했습니다.",
    "internal": "점검을 마치지 못했습니다. 현재 판의 도구와 실행 환경을 확인하세요.",
}

HELP = f"""Autograde {VERSION} · 수업 전 두 좌석 연결 점검

START.html에서 포털과 API 주소를 입력하고, 같은 회차의 A, B 명령을 각각 다른 PC에서 실행하세요.
공개 HTTPS 경로만 확인합니다. 비밀번호나 학생 정보가 필요하지 않습니다.

python3.12 -ISB {APPLICATION} --new-visit
python3.12 -ISB {APPLICATION} --portal-url 주소 --api-url 주소 --visit 회차코드 --seat A --report seat-A.json
python3.12 -ISB {APPLICATION} --portal-url 주소 --api-url 주소 --visit 회차코드 --compare seat-A.json seat-B.json

Windows에서는 python3.12 대신 py -3.12를 사용하세요. --compare는 네트워크를 사용하지 않습니다.
--json으로 결과만 출력합니다. 종료값 0은 연결 항목 통과, 1은 실행 오류, 2는 확인할 항목이 있음을 뜻합니다.
좌석의 실제 위치, 로그인과 제출은 담당자가 별도로 확인합니다. 이 결과로 서비스 운영을 승인할 수 없습니다."""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise receipt.Invalid("arguments")


def parse(args):
    flags = {"--portal-url", "--api-url", "--visit", "--seat", "--report", "--compare", "--json"}
    receipt.require(all(sum(a.split("=", 1)[0] == f for a in args) <= 1 for f in flags), "arguments")
    parser = Parser(add_help=False, allow_abbrev=False)
    parser.add_argument("--portal-url", required=True)
    parser.add_argument("--api-url", required=True)
    parser.add_argument("--visit", required=True)
    parser.add_argument("--seat", choices=("A", "B"))
    parser.add_argument("--report")
    parser.add_argument("--compare", nargs=2)
    parser.add_argument("--json", action="store_true")
    options = parser.parse_args(args)
    if options.compare:
        receipt.require(options.seat is None and options.report is None, "arguments")
    else:
        receipt.require(options.seat and options.report, "arguments")
    options.portal_url = receipt.canonical(options.portal_url)
    options.api_url = receipt.canonical(options.api_url)
    receipt.fingerprint(options.visit, options.portal_url, options.api_url)
    return options


def execute(args):
    if args in (["--new-visit"], ["--new-visit", "--json"], ["--json", "--new-visit"]):
        return dict(action="visit", visit=secrets.token_hex(16), production_approved=False)
    opts = parse(args)
    if opts.compare:
        try:
            a, b = map(receipt.read, opts.compare)
        except (OSError, RuntimeError):
            raise receipt.Invalid("path") from None
        rows = receipt.compare(a, b, visit=opts.visit, portal=opts.portal_url, api=opts.api_url, now=int(time.time()))
        return dict(action="compare", release=VERSION, checks=rows,
                    passed=all(value == "ok" for pair in rows.values() for value in pair.values()),
                    production_approved=False)

    from scripts.site55.probe import observe
    try:
        dest = receipt.local_file(opts.report, new=True)
    except (OSError, RuntimeError):
        raise receipt.Invalid("path") from None
    checks = observe(opts.portal_url, opts.api_url)
    data = receipt.create(opts.visit, opts.seat, opts.portal_url, opts.api_url, checks, int(time.time()))
    try:
        receipt.write(dest, data)
    except (OSError, RuntimeError):
        raise receipt.Invalid("write") from None
    return data


def describe(result):
    if "error" in result:
        return "[" + result["error"] + "] " + ERRORS[result["error"]]
    if result.get("action") == "visit":
        return result["visit"]
    pair = result.get("action") == "compare"
    lines = ["좌석 A·B 비교" if pair else "좌석 " + result["seat"] + " · 점검 기록 저장 완료"]
    for key, observed in result["checks"].items():
        codes = observed if pair else {result["seat"]: observed}
        failed = [f"{seat} [{code}] {GUIDANCE[code]}" for seat, code in codes.items() if code != "ok"]
        lines.append(LABELS[key] + " · " + (" / ".join(failed) if failed else "정상"))
    lines.append("연결 항목 통과" if result["passed"] else "확인 필요 · 조치 후 다시 검사하세요.")
    lines.append("실제 로그인과 제출, 권한 회수, 좌석 교대는 현장에서 확인하세요.")
    return "\n".join(lines)


def main(args):
    if not args or args in (["-h"], ["--help"]):
        print(HELP)
        return 0 if args else 1
    try:
        receipt.require(sys.version_info[:2] == (3, 12) and __debug__ and sys.flags.isolated
                        and sys.flags.no_site and sys.dont_write_bytecode
                        and (os.name == "nt" or os.getuid() == os.geteuid() != 0), "runtime")
        result = execute(args)
    except receipt.Invalid as exc:
        code = exc.args[0] if exc.args and exc.args[0] in ERRORS else "internal"
        result = dict(error=code, production_approved=False)
    except (KeyboardInterrupt, Exception) as error:
        result = dict(error="interrupted" if isinstance(error, KeyboardInterrupt) else "internal",
                      production_approved=False)
    if "--json" in args:
        # ASCII-only JSON also works when PowerShell redirects stdout on older seats.
        sys.stdout.buffer.write(receipt.encode(result))
    else:
        print(describe(result))
    return 1 if "error" in result else 2 if result.get("passed") is False else 0
