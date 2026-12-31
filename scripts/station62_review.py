"""Compare an agreed class size and time budget with one matched pair of .62 station reports."""
from argparse import ArgumentParser
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from zipimport import zipimporter

from scripts.delivery_signature.verify import _unique, _require
from scripts.station_one_entry import real_directory, Stop

if isinstance(__loader__, zipimporter):
    from scripts import station62_reader as field
else:
    from scripts import station62
    field = station62._reader()


RELEASE = "R10.49.62"
BAD_PLAN = "시험 전에 정한 기준 파일과 별도로 보관한 SHA-256을 확인하세요."
BAD_PATH = "실제 폴더에 새 파일명을 지정하세요. 원본 결과 폴더, 링크 또는 기존 파일에는 쓸 수 없습니다."
BAD_RECORD = "검사할 도구의 CPU와 설치판, 시험 종류, 인원과 원본 파일 4개를 확인하세요."
FLAGS = dict(synthetic=True, production_approved=False, external_google_account_tested=False,
             physical_hardware_verified=False, publisher_verified=False, signed=False)


def digest(raw):
    return sha256(raw).hexdigest()


def plan(cpu, edition, enrollment, p95, maximum):
    _require(cpu in ("amd64", "arm64") and edition in ("standard", "google"), BAD_PLAN)
    _require(type(enrollment) is int and 1 <= enrollment <= 40, "예정 인원이 1~40명인 수업을 지원합니다.")
    _require(type(p95) is type(maximum) is int and 1 <= p95 <= maximum <= 86400000,
             "P95 허용 시간은 0초보다 커야 합니다. 최대 허용 시간은 P95 이상, 24시간 이내로 정하세요.")
    return dict(schema="autograde.station-plan.v1", release=RELEASE, cpu=cpu, edition=edition,
                enrollment=enrollment, students=20 if enrollment <= 20 else 40,
                metric="web_request_to_visible", limits_ms=dict(p95=p95, max=maximum))


def read_plan(raw, pin):
    _require(type(pin) is str and digest(raw) == pin, BAD_PLAN)
    row = json.loads(raw, object_pairs_hook=_unique)
    limits = row["limits_ms"]
    expected = plan(row["cpu"], row["edition"], row["enrollment"], limits["p95"], limits["max"])
    _require(field.encode(expected) == raw, BAD_PLAN)
    return expected


def inspect(folder, spec, pin, baseline, capacity):
    """Reconstruct the four files from the exact bytes used for the comparison."""
    _require(real_directory(folder), BAD_RECORD)
    raw = field.read(folder / "receipt.json", field.REPORT_LIMIT)
    students = baseline["students"] if capacity else None
    row = field.receipt(raw, spec, baseline["edition"], students=students)
    _require(row["target"] == "ubuntu-" + baseline["cpu"] and row["edition"] == baseline["edition"]
             and row.get("students") == students, BAD_RECORD)
    files = field.outputs(row, spec, pin)
    _require({p.name for p in folder.iterdir()} == set(files), BAD_RECORD)
    for name, blob in files.items():
        _require(field.read(folder / name, field.REPORT_LIMIT) == blob, BAD_RECORD)
    return row, digest(raw)


def measured(value):
    # Require exact ms, never round down an over-budget observation.
    _require(type(value) in (float, int) and 0 < value < 86400, BAD_RECORD)
    ms = Decimal(str(value)) * 1000
    _require(ms == int(ms), BAD_RECORD)
    return int(ms)


def compare(catalog, baseline, pin, rehearsal, capacity):
    _require(digest(field.encode(baseline)) == pin, BAD_PLAN)
    station = catalog[baseline["cpu"]]
    spec, tool = station["spec"], station["sha256"]
    records = []
    for path, load, title in ((rehearsal, False, "복원"), (capacity, True, "동시 제출")):
        try:
            records.append(inspect(path, spec, tool, baseline, load))
        except (OSError, Stop, ValueError, KeyError, TypeError, ArithmeticError, RecursionError, RuntimeError):
            raise ValueError(title + " 결과를 확인할 수 없습니다. " + BAD_RECORD) from None
    (restored, first_pin), (load, second_pin) = records
    _require(restored["classroom"]["sha256"] == load["server_sha256"], BAD_RECORD)
    waves = {w: {k: measured(v) for k, v in load["metrics"][w + "_visible_seconds"].items()}
             for w in ("first", "final")}
    limits = baseline["limits_ms"]
    met = all(row[key] <= limits[key] for row in waves.values() for key in ("p95", "max"))
    pins = dict(plan=pin, rehearsal=first_pin, capacity=second_pin, station=tool, classroom=load["server_sha256"])
    return dict(baseline, schema="autograde.station-review.v1", waves=waves, sha256=pins, **FLAGS, within_limits=met)


def seconds(text):
    if not re.fullmatch(r"[0-9]{1,5}(\.[0-9]{1,3})?", text):
        raise ValueError("Use positive seconds with up to three decimals.")
    return int(Decimal(text) * 1000)


def output(path, raw, check):
    _require(real_directory(path.parent), BAD_PATH)
    if not check:
        parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            _require(os.path.samestat(os.fstat(parent), path.parent.stat()), BAD_PATH)
            field.write(path.name, raw, directory=parent)
            os.fsync(parent)
        finally:
            os.close(parent)
    _require(field.read(path, 128 << 10) == raw, "저장한 파일과 다시 계산한 기록이 다릅니다.")


def parse(argv):
    cli = ArgumentParser(description="수업 전에 허용 시간을 정하고, 오프라인 모의 수업의 두 회차를 확인합니다.",
                         allow_abbrev=False)
    actions = cli.add_subparsers(required=True, dest="action")
    p = actions.add_parser("plan", allow_abbrev=False, help="시험 전에 수업 기준 JSON 만들기")
    c = actions.add_parser("compare", allow_abbrev=False, help="복원과 동시 제출을 다시 확인하고 HTML 생성")
    for parser in (p, c):
        parser.add_argument("--output", type=Path, required=True, action="append", help="새 파일 경로")
        parser.add_argument("--json", action="store_true")
    p.add_argument("--cpu", choices=("amd64", "arm64"), required=True, action="append")
    p.add_argument("--edition", choices=("standard", "google"), required=True, action="append")
    p.add_argument("--enrollment", type=int, required=True, action="append", help="실제 수강 예정 인원 1~40")
    p.add_argument("--p95-seconds", type=seconds, required=True, action="append", help="95%% 응답 허용 시간(초)")
    p.add_argument("--max-seconds", type=seconds, required=True, action="append", help="최대 응답 허용 시간(초)")
    for name in ("plan", "rehearsal", "capacity"):
        c.add_argument("--" + name, type=Path, required=True, action="append")
    c.add_argument("--plan-sha256", required=True, action="append", help="시험 전에 별도로 보관한 기준 파일의 지문")
    c.add_argument("--check", action="store_true", help="기존 HTML을 수정 없이 재검사")
    args = cli.parse_args(argv)
    for key, value in vars(args).items():
        if isinstance(value, list):
            if len(value) != 1:
                cli.error("각 항목은 한 번만 입력하세요.")
            item = value[0]
            setattr(args, key, item.absolute() if isinstance(item, Path) else item)
    return args


def run(catalog, args):
    if args.action == "plan":
        _require(args.output.suffix == ".json", "기준 파일은 .json으로 저장하세요.")
        entry = plan(args.cpu, args.edition, args.enrollment, args.p95_seconds, args.max_seconds)
        raw = field.encode(entry)
        output(args.output, raw, False)
        msg = f"모의 학생 {entry['students']}명으로 시험하세요. 시험 전에 이 지문을 별도로 보관하세요."
        return 0, msg, dict(plan_sha256=digest(raw), plan=entry)
    _require(args.output.suffix == ".html" and args.output != args.plan
             and not any(args.output.is_relative_to(p) for p in (args.rehearsal, args.capacity)), BAD_PATH)
    try:
        baseline = read_plan(field.read(args.plan, 4096), args.plan_sha256)
    except (OSError, ValueError, KeyError, TypeError, Stop, RecursionError):
        raise ValueError(BAD_PLAN) from None
    from scripts.station62_review_page import render
    row = compare(catalog, baseline, args.plan_sha256, args.rehearsal, args.capacity)
    raw = render(row)
    output(args.output, raw, args.check)
    info = dict(review=row, report_sha256=digest(raw), evidence_verified=True, read_only=args.check)
    if row["within_limits"]:
        return 0, "두 회차 모두 기준 이내입니다. 실제 장비와 교내망은 별도로 확인하세요.", info
    return 3, "응답 시간이 기준을 초과했습니다. HTML에서 해당 회차와 초과 시간을 확인하세요.", info


def main(catalog):
    args = parse(sys.argv[1:])
    os.umask(0o077)
    try:
        _require(__debug__ and sys.platform in ("darwin", "linux") and sys.version_info[:2] == (3, 12)
                 and os.getuid() == os.geteuid() != 0 and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,
                 "일반 계정에서 Python 3.12와 -ISB 옵션으로 실행하세요.")
        code, message, details = run(catalog, args)
    except (OSError, ValueError, Stop, RuntimeError) as exc:
        message = str(exc) if type(exc) is ValueError else BAD_PATH
        code, details = 1, {}
    if args.json:
        print(json.dumps(dict(ok=code == 0, code=code, message=message, **details), ensure_ascii=False))
    else:
        print(message, file=sys.stderr if code == 1 else sys.stdout)
        if details:
            print("SHA-256", details.get("report_sha256") or details["plan_sha256"])
    return code
