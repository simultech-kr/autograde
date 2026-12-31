"""Summarize the verified .51 installation's anonymous service checks.

The caller pins and inspects the kit, then binds execute to the installed
deploy.py and its profile. Never forward a CLI message, path, URL or PID.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import re
import subprocess


ROUTES = {
    "api": ("채점 API", "내부 18080 포트와 채점 서비스 시작 기록을 확인하세요.",
            "API 주소의 DNS, 인증서와 18080 포트 전달을 확인하세요."),
    "web": ("웹 서버", "내부 18081 포트와 포털 서버 시작 기록을 확인하세요.",
            "포털 주소의 DNS, 인증서와 18081 포트 전달을 확인하세요."),
    "api_route": ("IDE 전용 경로", "18080 포트의 /v1/healthz 응답과 설치 버전을 확인하세요.",
                  "Nginx가 /v1/ 경로를 유지해 18080 포트로 전달하는지 확인하세요."),
    "next": ("Next.js", "내부 18082 포트, Next.js 빌드와 웹 실행 기록을 확인하세요.",
             "Nginx에서 /app과 /app/ 아래 경로를 18082 포트로 전달하세요."),
    "instructor_portal": ("교수자 화면", "Next.js에서 /app 화면과 빌드 파일을 확인하세요.",
                          "Nginx의 /app 경로와 Next.js 전달 대상을 확인하세요."),
    "student_portal": ("학생 화면", "Next.js에서 /app/student 화면과 빌드 파일을 확인하세요.",
                       "Nginx의 /app/student 경로와 Next.js 전달 대상을 확인하세요."),
    "student_bootstrap": ("학생 로그인 준비", "학생 로그인 쿠키, 초기 응답과 채점 API 주소를 대조하세요.",
                          "Nginx의 /student/api/ 전달 경로, 쿠키와 캐시 설정을 확인하세요."),
    "instructor_login": ("교수자 로그인", "로그인 양식과 교수자 세션 쿠키 설정을 확인하세요.",
                         "Nginx의 /instructor/login 전달 경로와 로그인 쿠키 설정을 확인하세요."),
}
AREAS = {"internal": "내부", "https": "HTTPS"}
MESSAGES = {
    "ready": "서버에서 내부와 HTTPS 경로를 각각 8개 확인했습니다. 실습실 PC 접속과 실제 채점은 별도로 확인하세요.",
    "stopped": "이 설치본은 중지 상태입니다. 관리자 등록과 설정을 확인한 뒤 서버를 시작하세요.",
    "control_unavailable": "이 설치본의 실행 상태를 확인할 수 없습니다. 시작·종료가 끝난 뒤 실행 계정과 관리 프로세스를 확인하세요.",
    "server_changed": "점검 도중 서비스가 중지되거나 실행 상태가 바뀌었습니다. 시작·종료가 끝난 뒤 다시 점검하세요.",
    "check_failed": "상태 점검 명령을 완료하지 못했습니다. 실행 권한과 서버 부하를 확인한 뒤 다시 점검하세요.",
    "invalid_report": "점검 응답을 확인할 수 없습니다. 설치 도구와 서버의 버전, 설정 및 설치 대조 결과를 확인하세요.",
    "internal": "내부 서비스부터 복구한 뒤 HTTPS 경로를 다시 점검하세요.",
    "https": "내부 경로는 정상입니다. HTTPS 주소와 인증서, 프록시 설정을 확인하세요.",
}
COMMAND_ERRORS = (ValueError, OSError, RuntimeError, subprocess.SubprocessError)


def _summary(code):
    return dict(ok=code == "ready", code=code, message=MESSAGES[code], checks=[])


def _supervisor(execute):
    try:
        report = execute("status")
    except COMMAND_ERRORS:
        return None
    if type(report) is not dict or report.get("ok") is not True:
        return None
    status = report.get("result")
    if (type(status) is not dict or status.get("control_unavailable", False) is not False
            or status.get("stopping", False) is not False):
        return None
    if status.get("running") is False:
        return ()
    pids = status.get("processes")
    if (status.get("running") is not True or status.get("http_server") != "uvicorn-asgi"
            or type(pids) is not dict or pids.keys() != {"portal", "web"}
            or any(type(v) is not int or v <= 0 for v in pids.values()) or pids["portal"] == pids["web"]):
        return None
    # Snapshot values, not a reference to a mutable callback result.
    return pids["portal"], pids["web"]


def _asset_message(reason, area):
    """Translate only the closed error vocabulary of deploy._portal_asset_error."""
    if type(reason) is not str:
        return None
    if reason in ("unexpected_base", "malformed_html", "too_many_assets"):
        return "포털의 HTML 형식과 정적 파일 참조가 같은 빌드에서 생성됐는지 확인하세요."
    match = re.fullmatch(r"(css|js)_(http_[1-5][0-9]{2}|size|connection|content_type|empty|html|missing|invalid_path)", reason)
    if not match:
        return None
    kind = "CSS" if match[1] == "css" else "JavaScript"
    if match[2] in {"missing", "invalid_path"}:
        return f"{kind} 참조를 확인하세요. 같은 빌드의 HTML과 정적 파일을 사용하세요."
    if area == "https":
        return f"{kind} 전달에 실패했습니다. Nginx의 /app/_next/static/ 경로와 캐시를 확인하세요."
    return f"{kind} 응답을 확인하세요. Next.js 빌드 파일과 응답 형식을 대조하세요."


def _routes(report):
    if type(report) is not dict or type(report.get("result")) is not dict:
        return _summary("invalid_report")
    result = report["result"]
    assets = result.get("portal_asset_errors", {})
    if (result.get("production_ready", False) is not False or type(assets) is not dict
            or not assets.keys() <= AREAS.keys()):
        return _summary("invalid_report")
    rows, code = [], "ready"
    for area, label in AREAS.items():
        routes, errors = result.get(area), assets.get(area, {})
        if (type(routes) is not dict or routes.keys() != ROUTES.keys()
                or any(type(v) is not bool for v in routes.values())
                or type(errors) is not dict or not errors.keys() <= {"instructor_portal", "student_portal"}):
            return _summary("invalid_report")
        for key, (title, internal_hint, proxy_hint) in ROUTES.items():
            passed = routes[key]
            hint = internal_hint if area == "internal" else proxy_hint
            if key in errors:
                hint = _asset_message(errors[key], area)
                if passed or not hint:
                    return _summary("invalid_report")
            if not passed:
                if code == "ready":
                    code = area
                if area == "https" and not result["internal"][key]:
                    hint = "먼저 같은 항목의 내부 오류를 해결한 뒤 다시 점검하세요."
            rows.append(dict(code=f"{area}_{key}", label=f"{label} · {title}",
                             status="pass" if passed else "error", message="정상 응답" if passed else hint))
    if report.get("ok") is not (code == "ready"):
        return _summary("invalid_report")
    # Copy known fields only. Do not retain references to untrusted mappings.
    return _summary(code) | {"checks": rows, **{area: {k: result[area][k] for k in ROUTES} for area in AREAS}}


def run(root: Path, profile: dict, execute: Callable[[str], dict]) -> dict:
    """Read status on both sides of the check so another installation cannot cover an outage."""
    if (profile.get("install_dir", str(root)) != str(root)
            or profile.get("http_server", "uvicorn-asgi") != "uvicorn-asgi"):
        return _summary("invalid_report")
    before = _supervisor(execute)
    if not before:
        return _summary("stopped" if before == () else "control_unavailable")
    try:
        report = _routes(execute("check"))
    except COMMAND_ERRORS:
        report = _summary("check_failed")
    if _supervisor(execute) != before:
        return _summary("server_changed")
    return report
