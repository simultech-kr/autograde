"""Anonymous, single-invocation workstation check for one R10.46 field session."""
from __future__ import annotations

import json
import os
import re
import sys
from zipfile import BadZipFile

import portal_station as station


RELEASE = "R10.46"
LAB_SHA256 = "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6"
USAGE = """Autograde 실습실 연결과 Python 실행 점검 · R10.46

python3.12 -IB Autograde-Station.pyz --room 회차번호 --portal-url https://포털주소 --api-url https://채점주소
  [--lab Autograde-Python-Lab.zip] [--report 새파일.json] [--json]

실습실 점검 화면에서 이번 회차의 16자리 번호를 복사하세요. 학번이나 로그인 정보는 입력하지 않습니다.
기관이 제공한 HTTPS 주소 두 개를 사용하세요. 경로와 인증 정보는 제외합니다.
--lab에 이번 묶음의 학생용 ZIP을 지정하면 Chrome에서 Python 예제 3개도 실행합니다.
이때는 Playwright가 설치된 Python과 Chrome이 필요합니다. 생략하면 연결만 점검합니다.
--report로 저장한 새 JSON 파일을 이번 회차에서 가져오세요. 결과는 자동 전송되지 않습니다.
종료 코드 0은 요청 범위 통과, 1은 입력·저장 오류, 2는 경고 또는 점검 실패입니다."""


def options(args):
    args = list(args)
    if args.count("--room") != 1:
        raise ValueError
    index = args.index("--room")
    if (index + 1 >= len(args) or (index - args[:index].count("--json")) % 2
            or not re.fullmatch(r"[0-9a-f]{16}", args[index + 1])):
        raise ValueError
    return args[index + 1], *station.options(args[:index] + args[index + 2:])


def run(room, values, lab):
    # The legacy checker has its own reviewed handouts. Scope its allowlist
    # to this command, including the second read after the network checks.
    # A changed file must never reach Chrome on the strength of the first read.
    previous = station.browser.LAB_PINS
    station.browser.LAB_PINS = frozenset({LAB_SHA256})
    try:
        if lab is not None:
            try:
                station.browser.load_runtime(lab)
            except (OSError, KeyError, BadZipFile, ValueError):
                return None
        report = station.run(values, lab)
    finally:
        station.browser.LAB_PINS = previous
    # Release identifies the probe contract, not the server behind the URLs.
    return dict(report, schema="autograde.station.v2", portal_release=RELEASE, room=room)


def summary(report, saved):
    print("실습실 점검", report["room"], "· 통과" if report["ok"] else "· 확인 필요")
    for key, code in report["checks"].items():
        hint = station.TIPS[code].replace("R10.34", RELEASE)
        if code == "wrong_lab":
            hint = "이번 점검 묶음의 Autograde-Python-Lab.zip 원본으로 다시 실행하세요."
        print("  " + station.LABELS.get(key, "공개 HTTPS 인증서") + " · " + hint)
    if report["scope"] == "routes":
        print("연결만 점검했습니다. Python 실행은 --lab에 학생용 ZIP을 지정해 확인하세요.")
    print("로그인, 과제 수령과 공식 제출은 모의 수업에서 확인하세요.")
    if saved:
        print("저장한 JSON 파일을 같은 회차의 학교망 연결 화면에서 가져오세요.")
    else:
        print("결과를 저장하려면 --report에 새 JSON 파일 이름을 지정해 다시 실행하세요.")


def main(args):
    if args in (["--help"], ["-h"]) or not args:
        print(USAGE)
        return 0 if args else 1

    def fail(code, message, status=1):
        print(json.dumps({"ok": False, "error": code}) if "--json" in args else message)
        return status

    try:
        room, values, lab, output = options(args)
    except (OSError, ValueError, RuntimeError):
        return fail("invalid_arguments", "회차번호 16자리, 기관의 HTTPS 주소 두 개와 새 JSON 파일 이름을 확인하세요.")
    try:
        report = run(room, values, lab)
        if report is None:
            return fail("wrong_lab", "연결 전에 중단했습니다. 이번 점검 묶음의 Autograde-Python-Lab.zip 원본을 선택하세요.")
        text = json.dumps(report, allow_nan=False)
    except Exception:
        return fail("check_failed", "점검을 마치지 못했습니다. 네트워크와 점검 파일을 확인하세요.", 2)
    if output:
        try:
            with os.fdopen(os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf-8") as f:
                f.write(text + "\n")
        except OSError:
            return fail("report_write_failed", "저장 폴더의 권한을 확인하고 새 JSON 파일 이름으로 다시 실행하세요.")
    if "--json" in args:
        print(text)
    else:
        summary(report, output is not None)
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
