"""A portable, anonymous HTTPS check for a classroom computer."""
import json
import sys

from public_check_entry import settings
from autograde.operations_portal import inspect_portal
from autograde.operations_portal_view import sanitized, summarize_portal
from autograde.operations_public import check_public


HELP = """Autograde 실습실 접속 점검

실습실에서 사용할 PC의 터미널에서 실행하세요. 로그인하지 않습니다.
  python3.12 -ISB Autograde-Portal-Check.pyz --portal-url https://portal.example.edu --api-url https://api.example.edu

  --portal-url  웹 서버 HTTPS 주소 (포트 지정 가능)
  --api-url     채점 API HTTPS 주소 (포트 지정 가능)
  --json        주소나 개인 정보가 없는 점검 결과를 한 줄로 표시
  --help        서버에 접속하지 않고 이 도움말 표시

두 주소에 경로, 계정, 비밀번호나 수령 코드를 넣지 마세요.
상태 경로 4개와 두 포털의 첫 화면, 로그인 준비, JavaScript와 CSS를 확인합니다.
브라우저에서의 실제 로그인, 과제 제출과 채점은 별도로 확인하세요.
종료 코드 0은 정상, 1은 잘못된 입력, 2는 경고 또는 오류입니다."""


def check(values):
    health = check_public(values)
    results = sanitized(inspect_portal(values['web_public_base_url'], values['public_base_url']))
    portal = summarize_portal(results)
    state = health['state'] if portal['state'] == 'ok' else 'error'
    return dict(schema='autograde-portal-access-v1', state=state, checked_at=health['checked_at'],
                scope='anonymous_https', checks=health['checks'], portal=results,
                health_summary=health['summary'], portal_summary=portal['summary'],
                details=[*health['details'], *portal['details']],
                actions=list(dict.fromkeys([*portal['actions'], *health['actions']])),
                production_approved=False)


def main(args):
    if not args or args in (['--help'], ['-h']):
        print(HELP)
        return 0 if args else 1
    as_json = '--json' in args

    def fail(code, message, status):
        print(json.dumps(dict(ok=False, error=code, message=message), ensure_ascii=False) if as_json else message)
        return status

    try:
        values = settings(args)
    except ValueError:
        return fail('invalid_arguments', '교수자가 안내한 웹과 API의 HTTPS 주소만 입력하세요. --help로 예시를 확인하세요.', 1)
    try:
        result = check(values)
    except Exception:
        return fail('check_failed', '점검을 마치지 못했습니다. 네트워크와 실행 환경을 확인하세요.', 2)
    ok = result['state'] == 'ok'
    if as_json:
        print(json.dumps(dict(ok=ok, result=result), ensure_ascii=False))
    else:
        label = {'ok': '정상', 'warning': '주의'}.get(result['state'], '확인 필요')
        print(f"[{label}] {result['health_summary']} {result['portal_summary']}")
        for detail in result['details']:
            print('  ' + detail)
        for action in result['actions']:
            print('  조치 · ' + action)
        print('점검한 PC의 연결 결과입니다. 실제 로그인과 모의 제출은 별도로 확인하세요.')
    return 0 if ok else 2


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main(sys.argv[1:]))
