"""Standalone, anonymous submission-path check for a lab seat."""
from __future__ import annotations

import json
import sys

from public_check_entry import origin
from autograde.operations_public import check_submission


HELP = """Autograde 실습실 PC 제출 경로 점검

사용할 PC에서 다음 예시의 주소를 학교의 채점 API 주소로 바꾸어 실행하세요.
  python3 -I -B check-submission.pyz --api https://grade.example.edu:20000

  --api   채점 API의 HTTPS 주소와 필요한 경우 포트 번호
  --json  주소나 개인 정보가 없는 점검 결과를 한 줄로 표시
  --help  서버에 연결하지 않고 사용법 표시

최초 제출과 재제출에 필요한 헤더가 채점 서버에 그대로 전달되는지 확인합니다.
로그인, 수령 코드, 설정 파일이 필요 없습니다. 빈 요청 두 건을 보내며
학생의 답안을 보내거나 제출 횟수를 사용하지 않습니다.
종료 코드 0은 정상, 1은 입력 오류, 2는 경고 또는 점검 실패입니다."""


def main(args: list[str]) -> int:
    if args in (["-h"], ["--help"]) or not args:
        print(HELP)
        return 0 if args else 1
    as_json = "--json" in args

    def fail(code: str, message: str, status: int) -> int:
        print(json.dumps(dict(ok=False, error=code, message=message), ensure_ascii=False) if as_json else message)
        return status

    # No argparse echo of rejected arguments. Neither a copied URL nor an
    # accidental credential should show up in a report sent to the operator.
    pair = [arg for arg in args if arg != "--json"]
    try:
        if args.count("--json") > 1 or len(pair) != 2 or pair[0] != "--api":
            raise ValueError
        api = origin(pair[1])
    except ValueError:
        return fail("invalid_arguments", "--api 뒤에 채점 API의 HTTPS 주소를 한 번만 지정하세요. "
                    "경로, 계정, 비밀번호, 수령 코드는 입력하지 마세요. --help로 사용법을 확인하세요.", 1)
    try:
        result = check_submission({"public_base_url": api})
    except Exception:
        return fail("check_failed", "제출 경로를 확인하지 못했습니다. 점검 도구와 네트워크 상태를 확인하세요.", 2)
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
        print("학생 답안 전송과 실제 채점은 이 점검에 포함되지 않습니다.")
    return 0 if ok else 2


if __name__ == "__main__":
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
