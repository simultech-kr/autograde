"""Compare two pinned source reviews and prepare current-release replies offline.

No student data, signing, network access or transfer of previous decisions.
"""
import argparse
import csv
from dataclasses import dataclass
from hashlib import sha256
import io
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts import build_portal_provenance as provenance, build_portal_sources as sources
from scripts.portal_followup import handoff_page, responses
from scripts.portal_provenance.scope import SUPPORTED

require = responses.require
HEADER = ["release", "index_sha256", "profile", "status_sha256", "id", "case_sha256",
          "title", "team", "current_state", "state", "document"]
LIMIT = 256 << 10


@dataclass(frozen=True)
class Snapshot:
    index: Path
    release: str
    pin: str
    cases: dict
    profiles: dict
    packages: dict
    files: dict
    technical: dict


def load(media, number):
    """Check the pinned source index, each indexed attachment and the four technical reports."""
    release, expected, root, _, areas = provenance.inputs(number)
    pin = sources.index_pin(number)
    require(expected == pin, "기술 자료와 출처 검토 목록의 기준이 다릅니다.")
    index = media.absolute() / ("Autograde-Sources-" + release) / "index.json"
    version, cases, profiles = responses._index(index, pin)
    raw = responses._read(index, 4 << 20)
    require(version == release and sha256(raw).hexdigest() == pin, "검토 목록이 변경되었습니다.")
    doc = json.loads(raw)
    # Only paths from the verified index are opened. Never follow paths from the reply sheet.
    for key, digest in doc["files"].items():
        path = index.parent / key
        require(path.is_relative_to(index.parent) and ".." not in path.parts and
                sha256(responses._read(path, 2 << 20)).hexdigest() == digest,
                "출처 증빙 원문이 검토 목록과 다릅니다. " + key)
    packages = {item["member"]: item for item in doc["packages"]}
    require(len(packages) == len(doc["packages"]), "원본 패키지 경로가 중복됩니다.")
    reports = {area: responses._read(root / area / "report.json", 1 << 20) for area in areas}
    # The release-specific supplement validates the report digests, scope and coverage.
    provenance.supplement(doc, reports, number=number)
    technical = {row["id"]: row for data in reports.values() for row in json.loads(data)["cases"]}
    return Snapshot(index, release, pin, cases, profiles, packages, doc["files"], technical)


def _delta(previous, current):
    """Report changes by stable identity, never by a title or a package version alone."""
    changed = {}
    for key in sorted(previous.keys() & current.keys()):
        old, new = previous[key], current[key]
        if old == new:
            continue
        if isinstance(old, str):  # indexed attachment digests
            changed[key] = dict(before=old, after=new)
        else:
            changed[key] = sorted(f for f in old.keys() | new.keys()
                                  if f not in old or f not in new or old[f] != new[f])
    return dict(before=len(previous), after=len(current),
                added=sorted(current.keys() - previous.keys()), removed=sorted(previous.keys() - current.keys()),
                changed=changed, unchanged=len(previous.keys() & current.keys()) - len(changed))


def _scope(board, profile):
    if profile == "all":
        return set(board.cases)
    require(profile in board.profiles, "검토 목록의 배포 파일 구분을 확인하세요.")
    return set(board.profiles[profile]["cases"])


def compare(old, new, profile, status):
    previous, selected = _scope(old, profile), _scope(new, profile)
    case_delta = _delta({k: old.cases[k] for k in previous}, {k: new.cases[k] for k in selected})
    tech_delta = _delta({k: old.technical[k] for k in previous}, {k: new.technical[k] for k in selected})
    states = {r["id"]: r["state"] for r in status["cases"]}
    priority = set(case_delta["changed"]) | set(tech_delta["changed"]) | (selected - previous)
    rows = []
    for key in sorted(selected, key=lambda k: (k not in priority, k)):
        case = new.cases[key]
        before = old.technical.get(key, {}).get("evidence", {})
        after = new.technical[key].get("evidence", {})
        evidence = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
        rows.append(dict(id=key, title=case["title"], team=case["worklist"]["team"],
                         before_sha256=old.cases[key]["sha256"] if key in previous else None,
                         sha256=case["sha256"], scope=case["archive_scope"], archive_sha256=case["archive_sha256"],
                         targets=case["targets"], update=case["update"], worklist=case["worklist"]["path"],
                         question=new.technical[key]["remaining"], state=states[key], changed=key in priority,
                         evidence_changes=evidence))
    # Deliveries, package records and attachments cover the entire pair of indices.
    # A changed archive, a changed case and a regenerated worklist are different facts.
    delivery = _delta(old.profiles, new.profiles)
    delivery["files"] = [dict(**item, sha256=new.profiles[item["key"]]["sha256"],
                              previous_sha256=old.profiles.get(item["key"], {}).get("sha256"))
                         for item in status["profiles"]]
    return dict(schema="autograde.review-handoff.v1", previous=old.release, previous_index_sha256=old.pin,
                release=new.release, index_sha256=new.pin, profile=profile, cases=case_delta, technical=tech_delta,
                items=rows, pending=sorted(selected.intersection(status["pending"])),
                verified_batches=status["verified_batches"], decisions_carried_over=0,
                inventory=dict(deliveries=delivery, packages=_delta(old.packages, new.packages),
                               attachments=_delta(old.files, new.files)),
                **responses.FLAGS)


def _literal(text):
    require(text.isprintable() and text.strip(), "검토 양식의 필드가 비어 있거나 올바르지 않습니다.")
    return "'" + text if text.lstrip()[0] in "=+-@" else text


def _fixed(board, profile, status):
    states = {r["id"]: r["state"] for r in status["cases"]}
    context = sha256(responses._encode(status)).hexdigest()
    return {k: [_literal(field) for field in (board.release, board.pin, profile, context, k,
                board.cases[k]["sha256"], board.cases[k]["title"], board.cases[k]["worklist"]["team"], states[k])]
            for k in sorted(_scope(board, profile))}


def template(board, profile, status):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(HEADER)
    for columns in _fixed(board, profile, status).values():
        writer.writerow([*columns, "", ""])
    raw = stream.getvalue().encode("utf-8-sig")
    require(len(raw) <= LIMIT, "검토 CSV 크기를 확인하세요.")
    return raw


def items(board, profile, status, sheet):
    """The two final columns are the only editable data, and both require an explicit value."""
    expected = _fixed(board, profile, status)
    raw = responses._read(sheet, LIMIT)
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    require(next(reader, None) == HEADER, "현재 판에서 생성한 UTF-8 접수표의 머리글을 확인하세요.")
    selected = []
    for i, row in enumerate(reader, 2):
        require(len(row) == len(HEADER), f"{i}행의 열 수를 확인하세요.")
        key, state, filename = row[4], row[-2], row[-1]
        require(expected.pop(key, None) == row[:-2],
                f"{i}행의 판·배포 범위·검토 상태·고정 열 또는 중복 ID를 확인하세요.")
        if not state and not filename:
            continue
        require(row[-3] == "missing", f"{i}행에 검증된 회신이 있습니다. 정정할 묶음은 별도 절차를 따르세요.")
        require(state in ("received", "needs-info", "reviewed") and filename,
                f"{i}행의 상태와 회신 파일 이름을 모두 입력하세요.")
        selected.append((key, state, filename))
    require(not expected, "검토 대상 행이 누락됐습니다. 미접수 행은 상태와 파일 이름만 비워 두세요.")
    require(selected, "회신이 있는 행에만 상태와 파일 이름을 입력하세요.")
    return sorted(selected)


def main(argv=None):
    cli = argparse.ArgumentParser(allow_abbrev=False, description="출처 검토 비교 및 미서명 접수. 이전 판의 판단을 승계하거나 배포를 승인하지 않습니다.")
    commands = cli.add_subparsers(dest="action", required=True)
    for name, help_text in (("compare", "판별 근거 비교와 현재 판의 빈 회신 접수표 생성"),
                            ("prepare", "접수표에서 명시한 회신만 검증해 미서명 responses.json 생성")):
        parser = commands.add_parser(name, allow_abbrev=False, help=help_text, description=help_text)
        parser.add_argument("--media", type=Path, required=True, help="Autograde-Sources-판번호 폴더의 상위 경로")
        parser.add_argument("--release", type=int, required=True, choices=SUPPORTED, help="현재 판")
        parser.add_argument("--profile", default="all", help="all, update 또는 standard/ubuntu-amd64 등 설치판 한 개")
        parser.add_argument("--batch", nargs=3, action="append", default=[], metavar=("DIR", "PUBLIC_KEY", "FINGERPRINT"),
                            help="현재 판의 서명된 기존 회신 묶음. 두 명령에 동일하게 반복 지정")
        if name == "compare":
            parser.add_argument("--previous", type=int, required=True, choices=SUPPORTED, help="비교 기준인 이전 판")
            parser.add_argument("--output", type=Path, required=True, help="원본 밖의 새 폴더. review.html, comparison.json, intake.csv 생성")
        else:
            parser.add_argument("--csv", type=Path, required=True, help="모든 행 유지. state(received, needs-info, reviewed)와 document만 입력")
            parser.add_argument("--directory", type=Path, required=True, help="원본과 접수표 밖의 회신 문서 폴더")
            parser.add_argument("--fingerprint", required=True, help="별도 확인한 담당자의 SHA256 공개키 지문")
    args = cli.parse_args(argv)
    try:
        current = load(args.media, args.release)
        status = responses.status(current.index, current.pin, args.batch)
        if args.action == "compare":
            require(args.previous < args.release, "이전 판은 현재 판보다 앞선 버전이어야 합니다.")
            previous = load(args.media, args.previous)
            report = compare(previous, current, args.profile, status)
            require(not any(args.output.absolute().is_relative_to(Path(path).absolute()) for path, _, _ in args.batch),
                    "회신 원본 폴더 밖에 비교표를 저장하세요.")
            sources.publish(args.output, args.media.absolute(), {
                "comparison.json": responses._encode(report), "intake.csv": template(current, args.profile, status),
                "review.html": handoff_page.render(report)}, False)
            result = dict(release=current.release, profile=args.profile, cases=len(report["items"]),
                          case_changes=len(report["cases"]["changed"]), technical_changes=len(report["technical"]["changed"]),
                          pending=len(report["pending"]), verified_batches=status["verified_batches"], **responses.FLAGS)
        else:
            folder = args.directory.absolute()
            require(not folder.is_relative_to(args.media.resolve(strict=True)) and not args.csv.absolute().is_relative_to(folder),
                    "원본과 접수표 밖에 회신 문서를 보관하세요.")
            chosen = items(current, args.profile, status, args.csv)
            result = responses.prepare(current.index, current.pin, folder, args.fingerprint, chosen)
        print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    except (ValueError, OSError, csv.Error, RecursionError, TypeError, LookupError) as exc:
        cli.error(str(exc) if type(exc) is ValueError else "판별 출처 폴더, UTF-8 파일, 증빙 원문과 쓰기 경로를 확인하세요.")


if __name__ == "__main__":
    main()
