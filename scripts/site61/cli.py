"""Room preflight. Keep A/B commands and numbered classroom visits separate."""
import os
import re
import secrets
import sys
import time

from scripts.site55 import cli as pair
from scripts.site55.catalog import GUIDANCE, LABELS
from scripts.site61 import receipt
from scripts.site61.receipt import Invalid, require

ERRORS = pair.ERRORS | {
    "room_size": "점검할 전체 좌석 수를 2~60 사이로 지정하세요. 같은 좌석 수로 만든 결과만 비교할 수 있습니다.",
    "seat": "1부터 전체 좌석 수까지의 숫자로 좌석 번호를 입력하세요.",
    "duplicate": "같은 좌석 또는 같은 실행 결과가 중복됐습니다. 좌석마다 원본 파일 하나만 선택하세요.",
    "time": "좌석과 담당자 PC의 시계를 확인하고 2시간 안에 모든 좌석을 다시 점검하세요.",
    "release": "같은 버전의 실습실 전체 점검 결과를 선택하세요. 좌석 A·B 결과는 별도로 비교하세요.",
}
TOOL = f"Autograde-Seats-{receipt.VERSION}.pyz"
BASE = f"python3.12 -ISB {TOOL} --portal-url 주소 --api-url 주소 --visit 회차코드 --room-size 40"
HELP = f"""Autograde {receipt.VERSION} · 실습실 전체 연결 점검

START.html에서 회차 코드를 만들고 2~60석 중 전체 좌석 수를 지정하세요.
모든 PC에서 같은 명령을 실행하고 각 PC의 좌석 번호만 입력합니다.
{BASE} --ask-seat

번호를 미리 지정하려면 --ask-seat 대신 --seat 1을 사용하세요.
현재 폴더에 좌석 번호와 실행 코드가 포함된 JSON 한 개를 저장합니다.
--seat에만 --report 파일명.json을 추가할 수 있습니다.

담당자 PC에서 같은 회차의 결과를 좌석마다 한 개씩 선택합니다.
{BASE} --compare 파일1.json 파일2.json …

종료값 0은 전 항목 통과, 1은 명령이나 파일 오류, 2는 연결 문제 또는 누락 좌석이 있음을 뜻합니다.
연결 점검만 진행합니다. 로그인, 제출, 좌석 교대는 모의 계정으로 직접 확인하세요.

""" + pair.HELP.replace("START.html", "PAIR.html")


def _decimal(value, code):
    require(re.fullmatch(r"[0-9]{1,2}", value), code)
    return int(value)


def parse(args):
    flags = [arg.split("=", 1)[0] for arg in args if arg.startswith("--")]
    require(len(flags) == len(set(flags)), "arguments")
    parser = pair.Parser(add_help=False, allow_abbrev=False)
    parser.add_argument("--portal-url", required=True)
    parser.add_argument("--api-url", required=True)
    parser.add_argument("--visit", required=True)
    parser.add_argument("--room-size", required=True)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--ask-seat", action="store_true")
    modes.add_argument("--seat")
    modes.add_argument("--compare", nargs="+")
    parser.add_argument("--report")
    parser.add_argument("--json", action="store_true")
    opts = parser.parse_args(args)
    require(opts.report is None or opts.seat is not None, "arguments")
    opts.portal_url = receipt.canonical(opts.portal_url)
    opts.api_url = receipt.canonical(opts.api_url)
    receipt.fingerprint(opts.visit, opts.portal_url, opts.api_url)
    opts.room_size = receipt.room(_decimal(opts.room_size, "room_size"))
    if opts.compare:
        require(len(opts.compare) <= opts.room_size, "duplicate")
    elif opts.seat is not None:
        opts.seat = receipt.number(_decimal(opts.seat, "seat"), opts.room_size)
    return opts


def ask_seat(room_size):
    while True:
        print(f"이 PC의 좌석 번호를 입력하세요 (1~{room_size}) ", end="", file=sys.stderr, flush=True)
        line = sys.stdin.readline(128)
        require(line and len(line) < 128, "seat")
        try:
            return receipt.number(_decimal(line.strip(), "seat"), room_size)
        except Invalid:
            if not sys.stdin.isatty():
                raise
            print(ERRORS["seat"], file=sys.stderr)


def execute(args):
    opts = parse(args)
    if opts.compare:
        try:
            return receipt.compare((receipt.read(path) for path in opts.compare), visit=opts.visit,
                                   room_size=opts.room_size, portal=opts.portal_url,
                                   api=opts.api_url, now=int(time.time()))
        except (OSError, RuntimeError):
            raise Invalid("path") from None

    seat = ask_seat(opts.room_size) if opts.ask_seat else opts.seat
    run = secrets.token_hex(16)
    name = opts.report if opts.report is not None else f"seat-{seat:02d}-{run}.json"
    try:
        dest = receipt.local_file(name, new=True)
    except (OSError, RuntimeError):
        raise Invalid("path") from None
    from scripts.site55.probe import observe
    checks = observe(opts.portal_url, opts.api_url)
    row = receipt.create(opts.visit, opts.room_size, seat, opts.portal_url, opts.api_url,
                         checks, int(time.time()), run=run)
    try:
        receipt.write(dest, row)
    except (OSError, RuntimeError):
        raise Invalid("write") from None
    return row


def _numbers(seats):
    return ", ".join(map(str, seats))


def describe(result):
    if "error" in result:
        return "[" + result["error"] + "] " + ERRORS[result["error"]]
    comparison = result.get("action") == "compare"
    if comparison:
        lines = [f'좌석 점검 완료 {len(result["checked"])} / {result["room_size"]}석']
        if result["missing"]:
            lines.append("결과 없음 · " + _numbers(result["missing"]))
        if result["affected"]:
            lines.append("확인 필요 · " + _numbers(result["affected"]))
    else:
        lines = [f'좌석 {result["seat"]} · 점검 기록 저장 완료']
    for key, value in result["checks"].items():
        if not comparison:
            lines.append(f"{LABELS[key]} · {GUIDANCE[value]}")
            continue
        issues = {}
        for seat, code in value.items():
            if code != "ok":
                issues.setdefault(code, []).append(seat)
        for code, seats in issues.items():
            lines.append(f"{LABELS[key]} · 좌석 {_numbers(seats)} [{code}] {GUIDANCE[code]}")
    lines.append("연결 항목 통과" if result["passed"] else "확인 필요 · 조치 후 해당 좌석을 다시 점검하세요.")
    lines.append("실제 로그인, 제출과 좌석 교대는 모의 계정으로 확인하세요.")
    return "\n".join(lines)


def main(args):
    if not args or args in (["-h"], ["--help"]):
        print(HELP)
        return 0 if args else 1
    if not any(arg.split("=", 1)[0] in ("--room-size", "--ask-seat") for arg in args):
        return pair.main(args)
    try:
        require(sys.version_info[:2] == (3, 12) and __debug__ and sys.flags.isolated
                and sys.flags.no_site and sys.dont_write_bytecode
                and (os.name == "nt" or os.getuid() == os.geteuid() != 0), "runtime")
        result = execute(args)
    except Invalid as exc:
        code = exc.args[0] if exc.args and exc.args[0] in ERRORS else "internal"
        result = dict(error=code, production_approved=False)
    except (KeyboardInterrupt, Exception) as exc:
        result = dict(error="interrupted" if isinstance(exc, KeyboardInterrupt) else "internal",
                      production_approved=False)
    if "--json" in args:
        sys.stdout.buffer.write(receipt.encode(result))
    else:
        print(describe(result))
    return 1 if "error" in result else 2 if not result["passed"] else 0
