"""Produce a separate Nginx configuration for a class sharing one public IP."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import stat

ZONE = "limit_req_zone $binary_remote_addr zone=portal_enroll:2m rate=10r/s;\n"
ENROLL = """    location = /student/api/enroll {
        limit_except POST { deny all; }
        limit_req zone=portal_enroll burst=64 nodelay;
        client_max_body_size 64k;
        client_body_buffer_size 64k;
        proxy_pass http://127.0.0.1:18081;
        proxy_set_header Host $http_host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_intercept_errors off;
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 30s;
        access_log off;
        error_log /dev/null crit;
    }
"""
ACTIONS = ("register", "activate")
LOGIN = """    location = /student/api/login {
        limit_req zone=portal_web burst=100 nodelay;
        limit_req zone=portal_signin burst=64 delay=4;
        client_max_body_size 64k;
        proxy_pass http://127.0.0.1:18081;
"""
NOTE = "# First class on shared Wi-Fi. Separate signup and activation from login.\n"


def render(text: str) -> str:
    """Only duplicate the known student POST policy, never an arbitrary location."""
    if len(text.encode()) > 512 * 1024 or "\x00" in text or "\r" in text:
        raise ValueError("원본 설정의 크기나 인코딩을 확인하세요.")
    parts = text.split("\nserver {\n")
    if len(parts) != 3:
        raise ValueError("Autograde 전용 Nginx 설정을 선택하세요.")
    head, web, api = parts
    perm = ("limit_req_zone $binary_remote_addr zone=portal_web:10m rate=10r/s;\n",
            "limit_req_zone $server_name zone=portal_signin:1m rate=8r/s;\n", ZONE)
    if not all(head.count(rule) == text.count(rule) == 1 for rule in perm):
        raise ValueError("기존 학생 요청 제한을 확인할 수 없습니다.")
    match = re.search(r"(?m)^    location = /student/api/enroll \{\n(?:[^\n]*\n){4}"
                      r"        proxy_pass http://127\.0\.0\.1:(\d{1,5});\n", web)
    if not match or not 1 <= int(match[1]) <= 65535:
        raise ValueError("학생 포털의 로컬 서버 주소를 확인하세요.")
    post, login = (policy.replace(":18081;", ":" + match[1] + ";") for policy in (ENROLL, LOGIN))
    if any(web.count(rule) != 1 or text.count(rule) != 1 for rule in (post, login)) or any(
            f"portal_{action}" in text or f"/student/api/{action}" in text for action in ACTIONS):
        raise ValueError("이미 적용했거나 지원하지 않는 설정입니다. 기존 파일을 유지하세요.")
    additions = NOTE + "".join(ZONE.replace("portal_enroll", "portal_" + action) for action in ACTIONS)
    posts = "".join(post.replace("/enroll ", "/" + action + " ").replace("portal_enroll ", "portal_" + action + " ")
                    for action in ACTIONS)
    head = head.replace(ZONE, ZONE + additions)
    web = web.replace(post, post + posts).replace("Login, registration and password changes stay on portal_web.",
                                                  "Login and password changes stay on portal_web.")
    return "\nserver {\n".join((head, web, api))


def generate(source: Path, output: Path) -> str:
    if source.is_symlink() or not stat.S_ISREG(source.stat().st_mode) or source.stat().st_size > 512 * 1024:
        raise ValueError("일반 설정 파일만 읽을 수 있습니다.")
    data = render(source.read_bytes().decode("utf-8")).encode("utf-8")
    fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description="공용 IP 실습실용 Nginx 설정 사본 생성")
    parser.add_argument("--source", type=Path, required=True, help="기존 Autograde nginx.conf")
    parser.add_argument("--output", type=Path, required=True, help="새 검토용 파일 경로")
    args = parser.parse_args()
    try:
        digest = generate(args.source, args.output)
    except FileExistsError:
        parser.error("출력 파일이 있습니다. 새 경로를 지정하세요.")
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print("검토용 사본을 만들었습니다. 운영 설정과 실행 상태는 그대로입니다.")
    print(f"SHA-256 {digest}")


if __name__ == "__main__":
    main()
