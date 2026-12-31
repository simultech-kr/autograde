"""Read the installed R10.49.24 service checks without administrator credentials.

Only run on a trusted installation as its owner. The manifest pins identify
the supported commands, not the integrity of the entire machine or venv.
Use the separate installation comparison tool first. No server, account,
course or network configuration is changed. An explicit --python-check
runs the installed synthetic exercise, never a student submission.
"""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import selectors
import signal
import stat
import subprocess
import sys
import time

SCHEMA = "autograde.classroom-readiness.v1"
MANIFESTS = {
    "bafe0edc8b52dcd07aa240cbb880bdafbd5aaee19a843a094ba62617808b5ffc",
    "3f50acb9160c82a68f0b1b6137b38471a96992c25733564af6e4e014ffd29961",
}
ROUTES = {
    "api": "채점 API 준비", "web": "웹 서버 준비", "api_route": "IDE 전용 경로",
    "next": "Next.js 실행", "instructor_portal": "교수자 화면과 정적 파일",
    "student_portal": "학생 화면과 정적 파일", "student_bootstrap": "학생 로그인 준비",
    "instructor_login": "교수자 로그인 양식",
}
PUBLIC = {"public_next": "포털 서비스", "public_web": "웹 서버", "public_api": "채점 API",
          "ide_api": "IDE 전용 경로", "certificate": "인증서 유효기간"}
AREAS = {"internal": "내부", "https": "공개 HTTPS", "public": "외부 연결", "python": "선택 점검"}
LABELS = {"internal": ROUTES, "https": ROUTES, "public": PUBLIC, "python": {"grading": "Python 3.12 실채점"}}

ACTIONS = {
    "ok": "",
    "not_requested": "실제 채점까지 확인하려면 수업 전에 --python-check를 추가하세요.",
    "server_stopped": "이 설치본이 중지돼 있습니다. 담당자에게 이 설치본의 정상 기동을 확인한 뒤 다시 점검하세요.",
    "control_unavailable": "이 설치본의 실행 상태를 확인할 수 없습니다. 기동·종료가 끝난 뒤 관리 프로세스의 상태와 로그를 확인하세요.",
    "server_changed": "점검 도중 이 설치본이 재시작 또는 중지됐습니다. 기동 완료 후 처음부터 다시 점검하세요.",
    "command_error": "설치 계정과 실행 권한, 배포 설정, 설치 파일 대조 결과를 확인하세요.",
    "command_timeout": "점검이 제한 시간을 넘었습니다. 서비스와 장비 부하를 확인하고 다시 실행하세요.",
    "invalid_report": "설치판과 점검 도구가 모두 R10.49.24인지, 설치 파일이 변경됐는지 확인하세요.",
    "internal_api": "채점 API가 내부 18080 포트에서 시작됐는지 확인하세요.",
    "internal_web": "웹 서버가 내부 18081 포트에서 시작됐는지 확인하세요.",
    "internal_api_route": "내부 18080 포트에서 IDE 전용 서비스의 응답을 확인하세요.",
    "internal_next": "Next.js 빌드와 내부 18082 포트, 웹 실행 로그를 확인하세요.",
    "internal_instructor_portal": "교수자 화면 제목과 Next.js 빌드 파일을 확인하세요.",
    "internal_student_portal": "학생 화면 제목과 Next.js 빌드 파일을 확인하세요.",
    "internal_student_bootstrap": "운영 설정의 채점 주소, 학생 로그인 쿠키와 초기 응답을 확인하세요.",
    "internal_instructor_login": "교수자 인증 설정과 로그인 양식, 세션 쿠키를 확인하세요.",
    "internal_first": "먼저 같은 항목의 내부 오류를 해결한 뒤 HTTPS를 다시 확인하세요.",
    "proxy_api": "채점 도메인의 인증서와 내부 18080 포트 전달을 확인하세요.",
    "proxy_web": "포털 도메인의 인증서와 내부 18081 포트 전달을 확인하세요.",
    "proxy_api_route": "Nginx가 IDE 전용 경로를 유지해 내부 18080 포트로 전달하는지 확인하세요.",
    "proxy_next": "Nginx의 포털 경로가 내부 18082 포트로 전달되는지 확인하세요.",
    "proxy_instructor_portal": "교수자 화면의 프록시 경로와 Next.js 전달 대상을 확인하세요.",
    "proxy_student_portal": "학생 화면의 프록시 경로와 Next.js 전달 대상을 확인하세요.",
    "proxy_student_bootstrap": "학생 초기 응답의 프록시 경로와 쿠키 정책, 채점 주소를 확인하세요.",
    "proxy_instructor_login": "교수자 로그인 전달 경로와 세션 쿠키, 외부 인증 설정을 확인하세요.",
    "missing_asset": "같은 판의 Next.js 화면과 정적 파일을 함께 배포했는지 확인하세요.",
    "unsafe_asset": "같은 포털의 정적 파일 경로와 빌드 결과를 확인하세요.",
    "asset_response": "정적 파일의 응답 형식과 크기, HTML 대체 응답 여부를 확인하세요.",
    "proxy_asset": "내부 파일은 확인됐습니다. Nginx 정적 파일 전달 경로와 캐시를 확인하세요.",
    "tls_error": "인증서 체인과 신뢰 저장소를 확인하세요. 검증을 끄지 마세요.",
    "tls_expired": "만료된 인증서를 교체하고 포털과 채점 API를 다시 확인하세요.",
    "tls_not_yet_valid": "서버 시각과 새 인증서의 유효기간 시작일을 확인하세요.",
    "tls_name_mismatch": "접속 도메인과 인증서에 등록한 이름을 대조하세요.",
    "certificate_warning": "14일 이내에 만료되는 인증서가 있습니다. 갱신 후 두 서비스에 적용했는지 확인하세요.",
    "certificate_unknown": "외부 연결을 복구한 뒤 두 서비스의 인증서 유효기간을 다시 확인하세요.",
    "dns_error": "기관 DNS에서 포털과 채점 도메인의 이름 해석을 확인하세요.",
    "connection_refused": "해당 서비스의 실행 상태와 공개 포트를 확인하세요.",
    "timeout": "서비스 응답 시간과 방화벽, 장비 부하를 확인하세요.",
    "connection_error": "기관망 연결과 공개 포트 접근을 확인하세요.",
    "rate_limited": "요청 제한을 확인하고 잠시 뒤 한 자리에서만 다시 점검하세요.",
    "redirect": "다른 주소로 이동하지 않는 최종 HTTPS 주소를 확인하세요.",
    "unauthorized": "상태 확인 경로에 적용된 인증 정책을 확인하세요. 사용자 인증은 유지하세요.",
    "not_found": "공개 상태 확인 경로와 Nginx 전달 대상을 확인하세요.",
    "invalid_response": "상태 확인 경로에 다른 서비스가 응답하는지 확인하세요.",
    "service_unavailable": "서버 기동 완료 여부와 Nginx 연결을 확인하세요.",
    "http_error": "공개 경로의 프록시 응답과 서버 로그를 확인하세요.",
    "invalid_target": "운영 설정의 공개 HTTPS 주소를 확인하세요.",
    "not_configured": "포털과 채점 API의 공개 HTTPS 주소를 모두 설정하세요.",
    "cli_missing": "설치 계정에서 채점 엔진 명령을 실행할 수 있는지 확인하세요.",
    "permission_denied": "채점 엔진 실행 권한과 소켓 접근 권한을 확인하세요.",
    "unavailable": "채점 엔진 실행 상태와 설치 계정의 연결 대상을 확인하세요.",
    "unexpected_platform": "Linux 컨테이너를 실행하는 채점 엔진에 연결하세요.",
    "runner_image_invalid_reference": "승인한 이미지 이름과 고정한 SHA-256을 대조하세요.",
    "runner_image_missing": "채점 엔진에 승인한 이미지가 설치되어 있는지 확인하세요.",
    "runner_image_digest_mismatch": "채점 이미지의 SHA-256과 설치 설정을 대조하세요.",
    "runner_image_platform_mismatch": "Linux용 Python 채점 이미지를 준비하세요.",
    "runner_image_inspect_timeout": "채점 엔진 부하와 이미지 조회 시간을 확인하세요.",
    "runner_image_inspect_failed": "채점 이미지 정보 조회 권한을 확인하세요.",
    "python_runtime_unavailable": "격리 채점 이미지의 Python 3.12와 실행 권한을 확인하세요.",
    "python_check_disabled": "교수자 과제 등록, Python 허용 언어와 격리 채점 설정을 확인하세요.",
    "python_check_failed": "설치된 예제 파일과 임시 폴더 권한, 여유 공간을 확인하세요.",
    "python_score_mismatch": "공개를 보류하고 정답 100점과 오답 0점, 각 5개 테스트 결과를 다시 검증하세요.",
}
PUBLIC_CODES = frozenset((
    "ok", "connection_refused", "dns_error", "timeout", "tls_error", "tls_expired", "tls_not_yet_valid",
    "tls_name_mismatch", "redirect", "not_found", "unauthorized", "rate_limited", "service_unavailable",
    "invalid_response", "http_error", "connection_error", "invalid_target", "not_configured",
))
PYTHON_CODES = {k for k in ACTIONS if k.startswith(("python_", "runner_image_"))} | {
    "ok", "cli_missing", "permission_denied", "unavailable", "timeout", "unexpected_platform",
}


def _row(area, key, code, *, detail=""):
    state = {"ok": "ok", "not_requested": "skipped", "certificate_warning": "warning"}.get(code, "error")
    if code == "ok" and area == "python":
        detail = " · 정답 100점, 오답 0점, 각 5개 테스트"
    return dict(area=area, key=key, state=state, code=code,
                label=LABELS[area][key] + detail, action=ACTIONS[code])


def _require(condition):
    if not condition:
        raise ValueError()


def _object(pairs):
    result = dict(pairs)
    _require(len(pairs) == len(result))
    return result


def _reject(_):
    raise ValueError()


def _parse(raw):
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_reject)
    _require(type(value) is dict)
    return value


def _read(path, limit):
    info = path.lstat()
    _require(path.resolve(strict=True) == path and stat.S_ISREG(info.st_mode)
             and info.st_nlink == 1 and info.st_uid == os.geteuid() and not info.st_mode & 0o022
             and 0 < info.st_size <= limit)
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    _require(len(data) == info.st_size)
    return data


def _installation(root):
    _require(sys.version_info[:2] == (3, 12) and sys.platform in {"darwin", "linux"})
    _require(root.is_absolute() and root.resolve(strict=True) == root and root.is_dir()
             and os.geteuid() != 0 and root.stat().st_uid == os.geteuid() and not root.stat().st_mode & 0o077)
    run = root / "run"
    _require(run.is_dir() and not run.is_symlink() and run.stat().st_uid == os.geteuid()
             and not run.stat().st_mode & 0o077 and not os.path.lexists(run / "upgrade.json")
             and not (run / "control.sock").is_symlink())
    profile = _parse(_read(root / "deployment.json", 65536))
    installed = _parse(_read(root / "installation.json", 1 << 20))
    _require(profile["schema"] == "autograde.deployment.v1" and profile["install_dir"] == str(root)
             and profile["deployment"] == "institution" and installed["status"] == "installed"
             and profile["platform"] == ("macos" if sys.platform == "darwin" else "ubuntu"))
    manifest = installed["source_manifest"]
    digest = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    _require(digest in MANIFESTS)
    for name in ("deploy", "deployment_config", "supervisor"):
        relative = f"scripts/deploy/{name}.py"
        _require(sha256(_read(root / "source" / relative, 1 << 20)).hexdigest() == manifest[relative])
    python = root / ".venv/bin/python"
    # venv normally links its interpreter to the system Python.
    _require(python.parent.resolve(strict=True) == python.parent and python.is_file() and os.access(python, os.X_OK))
    _read(root / "pilot.csv", 1 << 20)


def _invoke(root, command, timeout):
    """Bound the whole child run, including DNS, output and nested engine calls."""
    environment = {k: os.environ[k] for k in (
        "HOME", "PATH", "LANG", "LC_CTYPE", "SSL_CERT_FILE", "SSL_CERT_DIR",
        "DOCKER_HOST", "DOCKER_CONFIG", "DOCKER_CONTEXT", "DOCKER_TLS_VERIFY",
        "DOCKER_CERT_PATH", "XDG_RUNTIME_DIR", "TMPDIR",
    ) if k in os.environ}
    environment["PATH"] = os.pathsep.join(p for p in environment.get("PATH", os.defpath).split(os.pathsep)
                                          if os.path.isabs(p)) or os.defpath
    if command in {"status", "check"}:
        # -S and -E exclude user-installed packages and Python environment
        # overrides. This entry point imports two verified adjacent modules.
        args = [sys.executable, "-ESB", root / "source/scripts/deploy/deploy.py", command,
                "--profile", root / "deployment.json"]
    else:
        _require(command in {"public-check", "python-check"})
        args = [root / ".venv/bin/python", "-IB", "-m", "autograde.operations_cli",
                command, "--config", root / "pilot.csv"]
    deadline = time.monotonic() + timeout
    with subprocess.Popen(args, cwd=root, env=environment, start_new_session=True, shell=False,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
        output = bytearray()
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout, selectors.EVENT_READ)
                while True:
                    if not selector.select(max(0, deadline - time.monotonic())):
                        raise TimeoutError()
                    buf = os.read(child.stdout.fileno(), 8192)
                    if not buf:
                        break
                    output.extend(buf)
                    _require(len(output) <= 65536)
            return child.wait(timeout=max(0, deadline - time.monotonic())), output
        finally:
            if child.poll() is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass


def _asset(reason, external):
    if reason in {"malformed_html", "too_many_assets"}:
        return "asset_response", ""
    match = re.fullmatch(r"(css|js)_(http_([1-5][0-9]{2})|size|connection|content_type|empty|html|missing|invalid_path)",
                         reason)
    _require(match)
    code = {"missing": "missing_asset", "invalid_path": "unsafe_asset"}.get(match[2])
    detail = " · " + match[1].upper()
    if match[3]:
        detail += " HTTP " + match[3]
    return code or ("proxy_asset" if external else "asset_response"), detail


def _routes(result, ok):
    _require(result["production_ready"] is False)
    assets = result.get("portal_asset_errors", {})
    _require(type(assets) is dict and assets.keys() <= {"internal", "https"})
    rows = []
    for area in ("internal", "https"):
        checks, errors = result[area], assets.get(area, {})
        _require(type(checks) is dict and checks.keys() == ROUTES.keys()
                 and all(type(x) is bool for x in checks.values()))
        _require(type(errors) is dict and errors.keys() <= {"instructor_portal", "student_portal"})
        for key in ROUTES:
            code, detail = "ok", ""
            if key in errors:
                _require(not checks[key])
                code, detail = _asset(errors[key], area == "https")
            elif not checks[key]:
                code = ("internal_" if area == "internal" else "proxy_") + key
            if area == "https" and not checks[key] and not result["internal"][key]:
                code = "internal_first"
            rows.append(_row(area, key, code, detail=detail))
    _require(ok == all(row["state"] == "ok" for row in rows))
    return rows


def _public(result, ok):
    paths = result["checks"]
    _require(result["schema"] == "autograde-public-check-v1" and result["renewal_window_days"] == 14
             and type(paths) is dict and paths.keys() == PUBLIC.keys() - {"certificate"})
    rows, expiries = [], []
    for key in PUBLIC:
        if key == "certificate":
            continue
        entry = paths[key]
        code, status = entry["code"], entry["http_status"]
        _require(code in PUBLIC_CODES and (status is None or type(status) is int and 100 <= status <= 599))
        _require(entry["state"] == ("ok" if code == "ok" else "error"))
        if code == "ok":
            _require(status == 200 and "tls_not_after" in entry)
        if "tls_not_after" in entry:
            expiry = entry["tls_not_after"]
            _require(type(expiry) is int and 0 < expiry < 253402268400)
            expiries.append(expiry)
        rows.append(_row("public", key, code, detail=f" · HTTP {status}" if status and code != "ok" else ""))
    state = result["state"]
    _require(state in {"ok", "error", "warning", "unknown"} and ok == (state == "ok"))
    now = time.time()
    if any(row["state"] != "ok" for row in rows):
        _require(state in {"unknown", "error"})
        code = "certificate_unknown"
    elif min(expiries) <= now:
        code = "tls_expired"
    elif state == "warning" or min(expiries) - now <= 14 * 86400:
        _require(state in {"ok", "warning"})
        code = "certificate_warning"
    else:
        _require(state == "ok")
        code = "ok"
    rows.append(_row("public", "certificate", code))
    return rows


def _python(result, ok):
    code = result["code"]
    _require(code in PYTHON_CODES and ok == (code == "ok"))
    if ok:
        for name, expected in (("solution_score", 100), ("negative_score", 0), ("tests_per_answer", 5)):
            _require(type(result[name]) is int and result[name] == expected)
    return [_row("python", "grading", code)]


def _execute(root, command, timeout, parse, areas):
    try:
        status, raw = _invoke(root, command, timeout)
        if status in {0, 2}:
            value = _parse(raw)
            _require(value["ok"] is (status == 0))
            return parse(value["result"], value["ok"])
        code = "command_error"
    except (TimeoutError, subprocess.TimeoutExpired):
        code = "command_timeout"
    except (OSError, subprocess.SubprocessError):
        code = "command_error"
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
        code = "invalid_report"
    return [_row(area, key, code) for area in areas for key in LABELS[area]]


def _supervisor(root):
    """The three internal ports are shared between successive installations."""
    try:
        rc, raw = _invoke(root, "status", 10)
        doc = _parse(raw)
        _require(rc == 0 and doc["ok"] is True)
        result = doc["result"]
        if result.get("control_unavailable", False) is not False or result.get("stopping", False) is not False:
            return "control_unavailable", None
        if result["running"] is False:
            return "server_stopped", None
        processes = result["processes"]
        _require(result["running"] is True and result["http_server"] == "uvicorn-asgi"
                 and type(processes) is dict and processes.keys() == {"portal", "web"}
                 and all(type(pid) is int and pid > 0 for pid in processes.values())
                 and processes["web"] != processes["portal"])
        return "ok", processes
    except (AttributeError, OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError,
            OverflowError, RecursionError):
        return "control_unavailable", None


def inspect(root, *, python_check=False):
    _installation(root)
    status, running = _supervisor(root)
    if running:
        rows = _execute(root, "check", 90, _routes, ("internal", "https"))
        rows += _execute(root, "public-check", 25, _public, ("public",))
        if python_check:
            rows += _execute(root, "python-check", 180, _python, ("python",))
        if _supervisor(root)[1] != running:
            status = "server_changed"
    if status != "ok":
        rows = [_row(area, key, status) for area in LABELS if area != "python" or python_check
                for key in LABELS[area]]
    if not python_check:
        rows.append(_row("python", "grading", "not_requested"))
    return dict(schema=SCHEMA, checked_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                production_approved=False, python_requested=python_check,
                ok=all(row["state"] in {"ok", "skipped"} for row in rows), checks=rows)


def _report_path(root, path):
    _require(path.is_absolute() and path.suffix == ".json" and path.parent.resolve(strict=True) == path.parent
             and not path.is_relative_to(root) and not os.path.lexists(path))


def _save(path, report):
    data = json.dumps(report, ensure_ascii=False, separators=(",", ":")) + "\n"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(data)


def _display(report):
    print("Autograde · R10.49.24 수업 준비 점검")
    if report["checks"][0]["code"] in {"server_stopped", "control_unavailable", "server_changed"}:
        print("점검 보류 · " + report["checks"][0]["action"])
        return
    for area, label in AREAS.items():
        rows = [row for row in report["checks"] if row["area"] == area]
        failures = [row for row in rows if row["state"] not in {"ok", "skipped"}]
        if area == "python" and not failures:
            print("Python 예제 채점 · " + (rows[0]["label"] if report["python_requested"] else "실행하지 않음"))
        else:
            print(f"{label} · {len(rows) - len(failures)}/{len(rows)} 통과")
        for row in failures:
            print(f"  {row['label']} [{row['code']}] {row['action']}")
    print(("요청 범위 통과" if report["ok"] else "확인 필요") +
          " · 학생 좌석 접속과 실제 계정 로그인은 별도로 확인하세요. 운영 승인은 포함되지 않습니다.")


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError()  # Never echo an unknown option or argument.


def main(argv=None):
    parser = _Parser(prog="check_classroom_readiness.py", allow_abbrev=False,
                     description="설치 소유자 계정으로 신뢰하는 R10.49.24 기관 시험 서버의 현재 상태를 확인합니다.")
    parser.add_argument("--root", required=True, type=Path, help="설치된 서버 폴더의 실제 절대 경로")
    parser.add_argument("--python-check", action="store_true", help="추가로 격리 채점기에서 정답과 오답 각 5개 테스트 실행")
    parser.add_argument("--report", type=Path, help="설치 폴더 외부의 새 JSON 파일 절대 경로")
    try:
        args = parser.parse_args(argv)
    except ValueError:
        print("실행 방법을 확인하세요. --help로 사용법을 볼 수 있습니다.", file=sys.stderr)
        return 1
    if args.report:
        try:
            _report_path(args.root, args.report)
        except (OSError, RuntimeError, ValueError):
            print("설치 폴더 밖의 새 .json 파일 절대 경로를 지정하세요.", file=sys.stderr)
            return 1
    try:
        report = inspect(args.root, python_check=args.python_check)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, OverflowError):
        print("신뢰한 R10.49.24 기관 설치 폴더와 소유자 계정, 설치 완료 여부를 확인하세요. "
              "실제 절대 경로를 사용하고 설치 파일 대조를 진행하세요.", file=sys.stderr)
        return 1
    _display(report)
    if args.report:
        try:
            _save(args.report, report)
        except OSError:
            print("점검 보고서를 저장하지 못했습니다. 새 경로와 쓰기 권한을 확인하세요.", file=sys.stderr)
            return 1
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
