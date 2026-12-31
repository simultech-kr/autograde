"""Native loopback transport for the prepared Mac classroom only.

The QA adapter in the deployment kit is immutable. Reuse its deployment
renderer and short-lived certificates without creating files next to the
verified installation. The owning session removes both data and TLS state.
"""
from contextlib import ExitStack, contextmanager
from http.client import HTTPException
from pathlib import Path
import os
import socket
import ssl
import subprocess
from tempfile import TemporaryDirectory
import time


LABELS = {
    "web": "수업 서버 /readyz",
    "api": "채점 API /readyz",
    "api_route": "IDE 연결 /v1/healthz",
    "next": "Next.js /app/healthz",
    "instructor_portal": "교수자 포털 /app",
    "student_portal": "학생 포털 /app/student",
    "student_bootstrap": "학생 로그인 /student/api/bootstrap",
    "instructor_login": "교수자 로그인 /instructor/login",
}


def _stage(label):
    print("준비 중 · " + label, flush=True)


def _wait_tls(context, process, port, failure):
    for _ in range(60):
        if process.poll() is not None:
            raise failure("로컬 HTTPS · Nginx가 종료되었습니다. 실행 권한과 남은 디스크 공간을 확인하세요.")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1) as stream:
                with context.wrap_socket(stream, server_hostname="127.0.0.1"):
                    return
        except ssl.SSLCertVerificationError:
            raise failure("로컬 HTTPS · 임시 인증서 검증 실패. Mac의 날짜와 시간을 확인하세요.") from None
        except OSError:
            time.sleep(.1)
    raise failure("로컬 HTTPS · Nginx 연결이 지연됩니다. 이 창을 닫고 ‘실행 환경 점검.command’를 다시 실행하세요.")


class MacRoom:
    http_server = "builtin-pilot"
    nginx = "native"

    def __init__(self, adapter, workspace, image, failure):
        self.adapter = adapter
        self.workspace = workspace
        self.image = image
        self.failure = failure

    @contextmanager
    def __call__(self, web, api):
        tls, fail = self.adapter, self.failure
        if os.geteuid() == 0 or tls.LOOPBACK != "127.0.0.1":
            raise fail("Mac 일반 사용자 계정에서 로컬 전용 수업으로 실행하세요.")
        with ExitStack() as stack:
            _stage("임시 HTTPS 인증서")
            try:
                work = self.workspace.resolve(strict=True)
                if work.is_relative_to(Path(__file__).resolve().parent) or work.stat().st_mode & 0o077:
                    raise fail("개인 임시 폴더가 필요합니다. Mac의 임시 폴더 설정을 확인하세요.")
                # Register cleanup before the first key is generated. ExitStack
                # stops Nginx and Next before removing this private directory,
                # including when the parent receives SIGINT, HUP or TERM.
                folder = Path(stack.enter_context(TemporaryDirectory(dir=work, prefix="https-")))
                context = tls._certificate(folder)
                self.ca_path = folder / "ca.pem"
                next_port, *ports = tls._ports(3)
            except (OSError, ValueError):
                raise fail("임시 HTTPS 준비 실패 · Mac의 임시 폴더 권한과 남은 공간을 확인하세요.") from None
            _stage("Next.js 수업 포털")
            try:
                tls._launch_next(stack, tls.ROOT / "web", next_port)
            except (OSError, ValueError, RuntimeError, HTTPException, subprocess.SubprocessError):
                raise fail("Next.js · 수업 포털이 시작되지 않았습니다. 다른 시연을 종료하고 "
                           "‘실행 환경 점검.command’를 다시 실행하세요.") from None
            _stage("로컬 HTTPS 연결")
            try:
                self.configured_factory, self.configured_workers = tls._deploy(
                    folder, self.image, (web.server_port, api.server_port, next_port), ports,
                    native=True, http_server=self.http_server, worker_count=4)
                proc = subprocess.Popen(
                    ["nginx", "-p", str(folder) + "/", "-c", str(folder / "config/nginx.conf"),
                     "-g", "daemon off;"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, AssertionError):
                raise fail("로컬 HTTPS · Nginx 설정과 실행 권한을 확인하세요. 반복되면 전산 담당자에게 "
                           "Mac 시연 폴더를 다시 준비해 달라고 요청하세요.") from None
            stack.callback(tls._stop, proc)
            for port in ports:
                _wait_tls(context, proc, port, fail)
            yield tuple(f"https://127.0.0.1:{p}" for p in ports), context


def verify(web, api, failure):
    # The caller validates both loopback origins. The QA adapter imports
    # deploy from this installation before opening the temporary listeners.
    from deploy import readiness
    _stage("교수자·학생 포털, 로그인, 채점 API")
    assets = {}
    checks = readiness({"web_url": web.public_base_url, "api_url": api.public_base_url},
                       external=True, tls_context=web.demo_tls_context, asset_errors=assets)
    failed = [key for key in LABELS if checks.get(key) is not True]
    if failed or set(checks) != set(LABELS):
        # Report known components only, never response bodies or cookies.
        labels = []
        for key in failed:
            label = LABELS[key]
            if key in assets:
                kind = assets[key].partition("_")[0]
                label += " · " + {"css": "CSS", "js": "JavaScript"}.get(kind, "화면 파일")
            labels.append(label)
        component = ", ".join(labels) or "점검 항목"
        raise failure(f"연결 확인 실패 · {component}. ‘실행 환경 점검.command’를 다시 실행하세요. "
                      "반복되면 실패한 항목만 전산 담당자에게 알려 주세요.")
    print("준비 완료 · 포털·로그인·채점 API 8개 경로 확인", flush=True)
