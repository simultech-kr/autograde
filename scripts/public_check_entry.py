"""Operator-facing entry point for the self-contained public HTTPS check."""
from __future__ import annotations

import ipaddress
import json
import re
import sys

from autograde.operations_public import check_public


USAGE = "python3.12 -IB Autograde-Public-Check.pyz --portal-url https://웹주소 --api-url https://채점주소 [--json]"
HELP = f"""Autograde 공개 연결 점검

사용법
  {USAGE}

  --portal-url  학생 포털 HTTPS 주소
  --api-url     채점 API HTTPS 주소
  --json        한 줄의 JSON으로 결과 표시
  --help        연결하지 않고 도움말 표시

주소에는 도메인 또는 IP와 선택적인 포트만 지정하세요.
로그인 정보, 수령 코드, 경로, 설정 파일은 사용하지 않습니다.
포털과 API의 공개 경로 4개 및 실제 연결의 인증서 만료 시각을 확인합니다.
종료 코드 0은 정상, 1은 입력 오류, 2는 경고 또는 점검 실패입니다."""

# Use a complete authority match before parsing, including for bracketed IPv6.
# URL parsers can silently discard control characters or text after the ']'.
_ORIGIN = re.compile(r"(?i:https)://(\[[0-9a-fA-F:.]+\]|[^/\\@%:?#\[\]\s]+)(?::([0-9]{1,5}))?/?")
_LABEL = re.compile(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?")


def origin(value: str) -> str:
    if not isinstance(value, str) or len(value) > 2048 or any(ord(c) < 33 or ord(c) == 127 for c in value):
        raise ValueError
    match = _ORIGIN.fullmatch(value)
    if not match:
        raise ValueError
    host, port = match.groups()
    if port and not 1 <= int(port) <= 65535:
        raise ValueError
    if host.startswith("["):
        address = ipaddress.IPv6Address(host[1:-1])
        address = address.ipv4_mapped or address
    else:
        host = host.encode("idna").decode("ascii").lower()
        labels = host.removesuffix(".").split(".")
        if len(host) > 253 or not all(_LABEL.fullmatch(label) for label in labels):
            raise ValueError
        # Reject abbreviated, octal and hex IPv4 spellings accepted by some resolvers.
        address = None
        if all(re.fullmatch(r"[0-9]+|0x[a-f0-9]+", label) for label in labels):
            address = ipaddress.IPv4Address(host)
    if address and (address.is_link_local or address.is_multicast or address.is_unspecified):
        raise ValueError
    return "https://" + host + (f":{int(port)}" if port else "")


def settings(args: list[str]) -> dict[str, str]:
    flags = {"--portal-url": "web_public_base_url", "--api-url": "public_base_url"}
    if args.count("--json") > 1:
        raise ValueError
    pairs = [arg for arg in args if arg != "--json"]
    if len(pairs) != 4 or set(pairs[::2]) != set(flags):
        raise ValueError
    return {flags[key]: origin(value) for key, value in zip(pairs[::2], pairs[1::2], strict=True)}


def main(args: list[str]) -> int:
    if args in (["-h"], ["--help"]) or not args:
        print(HELP)
        return 0 if args else 1
    as_json = "--json" in args

    def fail(code: str, message: str, status: int) -> int:
        print(json.dumps(dict(ok=False, error=code, message=message), ensure_ascii=False) if as_json else message)
        return status

    try:
        values = settings(args)
    except ValueError:
        return fail("invalid_arguments", "포털과 채점 API의 HTTPS 주소를 각각 한 번 지정하세요. "
                    "주소에는 경로·계정·검색어를 넣지 마세요. --help로 사용법을 확인하세요.", 1)

    # The shared operator probe only reports fixed categories and verified expiry.
    # Do not print parser errors, raw HTTP responses, URLs or local exception text.
    try:
        result = check_public(values)
    except Exception:
        return fail("check_failed", "공개 연결을 확인하지 못했습니다. 점검 도구와 네트워크 상태를 확인하세요.", 2)
    ok = result["state"] == "ok"
    if as_json:
        print(json.dumps(dict(ok=ok, result=result), ensure_ascii=False))
    else:
        label = {"ok": "정상", "warning": "주의", "error": "확인 필요"}.get(result["state"], "미확인")
        print(f"[{label}] {result['summary']}")
        for detail in result["details"]:
            print("  " + detail)
        for action in result["actions"]:
            print("  조치 · " + action)
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
