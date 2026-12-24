"""Student workstation diagnostic for the R10.34 portal. No login or submission."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

from autograde.operations_public import check_public
from public_check_entry import settings
import portal_station_browser as browser
import portal_station_http as http

USAGE = """Autograde 학생 PC 연결 및 Python 실행 점검 · R10.34

python3.12 -IB Autograde-Station.pyz --portal-url https://포털주소 --api-url https://채점주소
  [--lab Autograde-Python-Lab.zip] [--report 새파일.json] [--json]

--lab을 지정하면 Chrome의 새 임시 프로필에서 공개 Python 예제 3개를 실행합니다.
이 모드에는 해당 Python 환경에 설치한 Playwright와 Chrome이 필요합니다.
생략하면 표준 라이브러리로 로그인 전 연결 및 포털 구성만 확인합니다.
포털과 API는 기관이 제공한 HTTPS 주소만 사용하세요. 경로, 계정, 수령 코드가 필요 없습니다.
0은 요청 범위 통과, 1은 입력·저장 오류, 2는 경고 또는 점검 실패입니다."""

LABELS = {"public_next": "포털 서비스", "public_web": "웹 서버", "public_api": "채점 API",
          "ide_api": "IDE 연결 경로", "student_shell": "학생 포털 첫 화면",
          "student_js": "학생 화면 스크립트", "student_css": "학생 화면 스타일",
          "student_bootstrap": "로그인 준비와 API 주소", "python_frame": "Python 실행 프레임",
          "python_browser": "Chrome에서 Python 예제 3개 실행"}
PUBLIC = ("public_next", "public_web", "public_api", "ide_api")
TIPS = {
    "ok": "정상",
    "not_checked": "선행 항목을 먼저 확인하세요.",
    "certificate_warning": "인증서 유효기간이 14일 이하입니다. 갱신 일정을 확인하세요.",
    "tls_error": "기관 도메인, PC 시간과 HTTPS 인증서 신뢰 체인을 확인하세요.",
    "dns_error": "실습실 DNS에서 기관 도메인을 확인하세요.",
    "timeout": "실습실 네트워크, 허용 포트와 서버 응답 시간을 확인하세요.",
    "connection_refused": "공개 포트와 해당 서비스의 실행 상태를 확인하세요.",
    "redirect": "리다이렉트가 없는 최종 HTTPS 주소와 프록시 경로를 확인하세요.",
    "rate_limited": "요청 제한을 확인하고 잠시 후 한 자리에서 다시 점검하세요.",
    "service_unavailable": "서버 시작 로그, Nginx 연결과 서비스 준비 상태를 확인하세요.",
    "api_mismatch": "학생 포털이 안내하는 API 주소와 입력한 채점 주소를 대조하세요.",
    "cookie_policy": "학생 초기 연결 응답의 쿠키와 캐시 정책을 확인하세요.",
    "missing_asset": "다시 빌드한 포털과 같은 버전의 정적 파일을 배포하세요.",
    "unsafe_asset": "정적 파일을 같은 HTTPS 도메인의 /app/_next/static/에서 제공하세요.",
    "stale_bundle": "포털 버전과 정적 파일의 일치 여부를 확인하고 다시 빌드하세요.",
    "frame_policy": "실행 프레임의 전용 보안 정책이 프록시에서 바뀌지 않았는지 확인하세요.",
    "frame_digest": "실행 프레임이 이 점검 도구와 같은 버전인지 확인하세요.",
    "wrong_lab": "배포 자료실의 학생용 Autograde-Python-Lab.zip 원본을 선택하세요.",
    "missing_playwright": "점검 도구를 실행한 Python 환경에 Playwright를 준비하세요.",
    "chrome_start": "Chrome과 Playwright 설치 및 브라우저 실행 권한을 확인하세요.",
    "chrome_portal": "이 PC의 Chrome에서 학생 포털이 열리는지, 인증서가 유효한지 확인하세요.",
    "chrome_login": "학생 포털 로그인 화면과 스크립트 실행 정책을 확인하세요.",
    "unexpected_network": "예상하지 않은 요청을 차단했습니다. 프록시 경로와 포털 버전을 확인하세요.",
    "python_start": "Chrome의 WebAssembly·Worker 실행 정책과 /app/python-lab/frame 연결을 확인하세요.",
    "python_timeout": "실행 제한 시간을 초과했습니다. 다른 프로그램을 닫고 다시 실행하세요.",
    "python_result": "예제 실행 결과가 다릅니다. 실습 파일과 포털 버전을 확인하세요.",
    "python_cleanup": "실행 창 정리를 확인하지 못했습니다. 브라우저를 종료하고 다시 점검하세요.",
}
for code in ("tls_not_yet_valid", "tls_expired", "tls_name_mismatch"):
    TIPS[code] = TIPS["tls_error"]
for code in ("invalid_response", "invalid_target", "unauthorized", "not_found", "http_error",
             "connection_error", "not_configured"):
    TIPS[code] = "주소, 포트와 프록시 경로를 확인하세요. R10.34 공개 경로가 필요합니다."


def options(args):
    args = list(args)
    if args.count("--json") > 1:
        raise ValueError
    if "--json" in args:
        args.remove("--json")
    flags = args[::2]
    if (len(args) % 2 or len(set(flags)) != len(flags) or
            not {"--portal-url", "--api-url"} <= set(flags) <= {"--portal-url", "--api-url", "--lab", "--report"}
            or any(not s or s.startswith("--") for s in args[1::2])):
        raise ValueError
    values = dict(zip(flags, args[1::2], strict=True))
    origins = settings(["--portal-url", values["--portal-url"], "--api-url", values["--api-url"]])
    lab = Path(values["--lab"]) if "--lab" in values else None
    output = Path(values["--report"]).absolute() if "--report" in values else None
    if output and (output.suffix != ".json" or output.parent.resolve(strict=True) != output.parent
                   or os.path.lexists(output)):
        raise ValueError
    return origins, lab, output


def run(values, lab):
    common = check_public(values)
    checks = {}
    for name in PUBLIC:
        value = common["checks"][name]
        code = value["code"]
        checks[name] = code if code in TIPS and (code != "ok" or value["state"] == "ok") else "invalid_response"
    portal, api = values["web_public_base_url"], values["public_base_url"]
    paths = http.inspect(portal, api)
    for key in http.CHECKS:
        code = paths.get(key)
        checks[key] = code if code in http.CODES else "invalid_response"
    if common["state"] == "warning":
        checks["certificate"] = "certificate_warning"
    if common["state"] not in {"warning", "ok"} and all(checks[k] == "ok" for k in PUBLIC):
        checks["certificate"] = "tls_error"
    if lab:
        # API failure and a soon-to-expire certificate must not hide useful
        # browser evidence. An unverified portal or altered frame stops it.
        permitted = all(checks[k] == "ok" for k in ("public_next", "public_web", *http.CHECKS))
        value = browser.check(portal, lab) if permitted else "not_checked"
        checks["python_browser"] = value if value in browser.CODES else "invalid_response"
    ok = all(code == "ok" for code in checks.values())
    return dict(schema="autograde.station.v1", portal_release="R10.34", checked_at=common["checked_at"],
                scope="browser" if lab else "routes", ok=ok, checks=checks, production_approved=False)


def summary(report):
    title = "학생 포털 연결과 예제 실행" if report["scope"] == "browser" else "학생 포털 연결"
    print(title, "· 통과" if report["ok"] else "· 확인 필요")
    for key, code in report["checks"].items():
        print("  " + LABELS.get(key, "공개 HTTPS 인증서") + " · " + TIPS[code])
    if report["scope"] == "routes":
        print("Python 실행은 확인하지 않았습니다. --lab에 학생용 ZIP을 지정하면 실행까지 점검합니다.")
    print("로그인, 과제 권한, 공식 제출과 서버 채점은 별도 모의 수업에서 확인하세요.")


def main(args):
    if args in (["--help"], ["-h"]) or not args:
        print(USAGE)
        return 0 if args else 1

    def fail(code, text, status):
        print(json.dumps({"ok": False, "error": code}) if "--json" in args else text)
        return status

    try:
        values, lab, output = options(args)
    except (OSError, ValueError, RuntimeError):
        return fail("invalid_arguments", "입력한 HTTPS 주소와 새 보고서 파일명을 확인하세요. --help로 사용법을 확인하세요.", 1)
    try:
        report = run(values, lab)
        text = json.dumps(report, ensure_ascii=True, allow_nan=False)
    except Exception:
        return fail("check_failed", "점검을 마치지 못했습니다. 점검 파일과 네트워크를 확인하세요.", 2)
    if output:
        try:
            with os.fdopen(os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf-8") as f:
                f.write(text + "\n")
        except OSError:
            return fail("report_write_failed", "새 JSON 파일을 저장할 폴더와 권한을 확인하세요.", 1)
    print(text) if "--json" in args else summary(report)
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
