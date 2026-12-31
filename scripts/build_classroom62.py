"""Build one offline .62 classroom for a new host, with the .62 server already in place.

The packing machine reads previously issued, independently pinned inputs. An
institution receives a single installation ZIP, never the old updater or a
choice of login modes. The six-profile catalog pass writes no large files.
"""
from argparse import ArgumentParser
from io import BytesIO
import json
import os
from pathlib import Path
from subprocess import CalledProcessError
import sys
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_classroom55 as common
from scripts import build_classroom61 as base
from scripts import build_admin_verifier as verifier
from scripts.classroom_trial import GRADERS
from scripts.portal_compact import replacement
from scripts.portal_update import receipt_install as release
from scripts.institution_receiving import receive
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require

NUMBER = 62
VERSION = release.VERSION
BASENAME = "Autograde-Classroom-" + VERSION
HELPER = "Autograde-Replacement-" + VERSION
SERVER = "Autograde-Server-" + release.previous.VERSION
SEATS, SEAT_PIN = base.SEATS, base.SEAT_PIN
TARGETS, EDITIONS, image_for = base.TARGETS, base.EDITIONS, base.image_for
TOOLS = {"Autograde-Setup.pyz": release.SETUP_PIN, "Autograde-Operate.pyz": release.OPERATIONS_PIN}
DELIVERY = ROOT / "scripts/classroom62/delivery.json"
DELIVERY_PIN = "6944c73f9143d87c31e7c515bd8671e6326a7a91d4644980c95eaff2eaa78d59"
CHECKER_PIN = "d6989e4e390307d5381083f737c9e2dd549a8cc10172abbcd724724bcb58e0c8"
PROTECTED = (SEATS, SERVER, HELPER, Path(release.UPDATE).stem, "Autograde-Practice-R10.49.55")
REGRESSION = (
    "classroom62_builder", "classroom62_pages", "classroom62_evidence",
    "classroom61_builder", "classroom61_evidence", "classroom61_lesson", "classroom61_start",
    "admin_verifier", "receipt_continuity", "receipt_institution", "institution_release_check",
    "receipt_replacement", "receipt_scope", "receipt_source", "qa_run",
)


def filename(target, edition):
    _require(target in TARGETS and edition in EDITIONS, "장비와 로그인 방식을 선택하세요.")
    return f"{BASENAME}-{edition}-{target}.zip"


def server_files(media, target, edition):
    """Reconstruct the Compact in memory. No old installer or backup is executed."""
    filename(target, edition)
    name = f"Autograde-Compact-{edition}-{target}.zip"
    previous = f"{SERVER}-{edition}-{target}.zip"
    update = media / Path(release.UPDATE).stem / release.UPDATE
    kit = media / HELPER / (HELPER + ".zip")
    with replacement._original(kit, release.REPLACEMENT_ZIP_PIN, 8 << 20, "교체 ZIP") as bundle:
        tool = bundle.read("Autograde-Replacement.pyz")
    _require(common.digest(tool) == release.REPLACEMENT_PIN, "교체 도구 원본을 확인하세요.")
    with ZipFile(BytesIO(tool)) as helper:
        index = json.loads(helper.read("index.json"))
        row = index["kits"][name]
        _require(index["release"] == VERSION and index["tools"] == TOOLS
                 and index["update"] == release.UPDATE and index["update_pin"] == release.DELIVERIES[release.UPDATE]
                 and row["edition"] == edition and row["target"] == target and row["outer"] == previous
                 and row["outer_pin"] == release.previous.DELIVERIES[previous], "설치 정보가 다릅니다.")
        files = {key: helper.read(key) for key in TOOLS}
        _require(all(common.digest(files[k]) == pin for k, pin in TOOLS.items()), "설치·운영 도구를 확인하세요.")
        with replacement._previous(media / SERVER / previous, name, row) as old:
            packages = old.read("packages.zip")
        with replacement._original(update, index["update_pin"], 24 << 20, "갱신 ZIP") as current:
            server = current.read(f"server/{edition}.tar.gz")
        _require(common.digest(server) == release.ARCHIVES[edition], "이번 판의 서버와 다릅니다.")
        compact = b"".join((helper.read(name + ".0"), packages, helper.read(name + ".1"),
                            server, helper.read(name + ".2")))
    _require(common.digest(compact) == row["output"], "새 내부 ZIP과 교체용 원본의 지문이 다릅니다.")
    files[name] = compact
    with ZipFile(BytesIO(compact)) as current:
        for key in ("review.json", "NOTICES.txt"):
            files[key] = current.read(key)
        review = json.loads(files["review.json"])
        _require(review["release"] == VERSION and review["profile"] == edition + "/" + target
                 and current.read("server.tar.gz") == server, "서버와 검토 자료의 장비·판을 확인하세요.")
    return files


def assemble(media, target, edition):
    from scripts.classroom62 import pages

    filename(target, edition)
    source = _cli_path(media)
    server = server_files(source, target, edition)
    seats = common.members(source / SEATS / (SEATS + ".zip"), SEAT_PIN,
                           {SEATS + ".pyz", "START.html", "PAIR.html", "SHA256SUMS"}, 256 << 10)
    image = image_for(target)
    cpu = target.split("-")[1]
    grader = f"grader/Autograde-Python-Grader-linux-{cpu}.pyz"
    files = pages.render(target, edition, image)
    _require(set(files) == {"START.html", "classroom/START.html", "server/START.html", "server/README.md",
                            "server/OPERATE.html", "server/OPERATE.md"}, "수업 안내 파일을 확인하세요.")
    server.update({k[7:]: data for k, data in files.items() if k.startswith("server/")})
    server["SHA256SUMS"] = common.sums(server)
    files.update({"server/" + k: v for k, v in server.items()})
    files.update({"seats/" + k: v for k, v in seats.items()})
    files[grader] = common.grader(source, cpu)
    config = dict(target=target, edition=edition, release=VERSION, grader=grader, runner_image=image,
                  files={name: [len(data), common.digest(data)] for name, data in sorted(files.items())})
    template = common.checked(common.HERE / "check.py", CHECKER_PIN, 64 << 10).decode()
    template = template.replace(common.VERSION, VERSION).replace("ag55-", f"ag{NUMBER}-")
    files["check.py"] = common.pages.once(template, "SPEC = None", "SPEC = " + repr(config)).encode()
    compile(files["check.py"], "check.py", "exec", dont_inherit=True)
    files["SHA256SUMS"] = common.sums(files)
    return files


def describe(target, edition, files):
    name = filename(target, edition)
    cpu = target.split("-")[1]
    chunks = base.ChunkDigests()
    pin, size = common.serialize(files, chunks)
    _require(0 < size <= 200 << 20, "설치 ZIP 크기를 확인하세요.")
    members = {key: common.digest(data) for key, data in sorted(files.items())}
    compact = f"server/Autograde-Compact-{edition}-{target}.zip"
    return dict(name=name, target=target, edition=edition, sha256=pin, bytes=size,
                server=compact, server_sha256=members[compact], payload_sha256=release.ARCHIVES[edition],
                grader_sha256=GRADERS[cpu], runner_image=image_for(target),
                seats_sha256=SEAT_PIN, seats_release=base.VERSION, members=members, chunks=chunks.chunks())


def inventory(media):
    rows = [describe(t, e, assemble(media, t, e)) for t in TARGETS for e in EDITIONS]
    return dict(release=VERSION, internal_only=True, production_approved=False, signed=False, archives=rows)


def _delivery(row):
    return dict(name=row["name"], release=VERSION, audience="institution", size=row["bytes"],
                sha256=row["sha256"], chunks=row["chunks"])


def delivery_bytes(report):
    rows = [_delivery(r) for r in sorted(report["archives"], key=lambda r: r["name"])]
    _require([r["name"] for r in rows] == sorted(filename(t, e) for t in TARGETS for e in EDITIONS),
             "총 여섯 조합의 설치본을 확인하세요.")
    raw = base.encode(dict(schema="autograde.delivery.v1", production_approved=False, artifacts=rows))
    base.delivery._select(raw, rows[0]["name"], "institution")
    return raw


def approved_bytes(row):
    raw = common.checked(DELIVERY, DELIVERY_PIN, 16 << 10)
    _require(base.delivery._select(raw, row["name"], "institution") == _delivery(row),
             "제작 기준과 다른 설치본입니다. 지문과 원본을 확인하세요.")


def receiver():
    """The installer selection page contains only a pinned catalog, no staff or student data."""
    raw = common.checked(DELIVERY, DELIVERY_PIN, 16 << 10)
    rows = [base.delivery._select(raw, filename(t, e), "institution") for t in TARGETS for e in EDITIONS]
    _require(len(json.loads(raw)["artifacts"]) == len(rows) and all(
        item["release"] == VERSION and len(item["chunks"]) > 1 for item in rows
    ), "수령 목록과 선택한 설치판이 다릅니다.")
    html = _read(DELIVERY.with_name("verify.html"), 32 << 10).decode()
    css = _read(verifier.SRC / "verify.css", 48 << 10).decode()
    script = _read(DELIVERY.with_name("verify.js"), 32 << 10).decode()
    js = _read(verifier.SIGNATURE / "sshsig.js", 32 << 10).decode()
    script = common.pages.once(script, "__PIN__", DELIVERY_PIN)
    script = common.pages.once(script, "__NAMESPACE__", receive.NAMESPACE)
    return verifier.offline_page(html, css, js + "\n" + script, raw, VERSION)


def screen(output, *, check=False):
    """Create a separate trusted file, not a self-attestation inside the ZIP."""
    output = _cli_path(output)
    _require(output.suffix == ".html" and output.parent.resolve(strict=True) == output.parent,
             "링크가 없는 경로에 HTML 파일을 지정하세요.")
    page = receiver()
    if not check:
        receive._write(output, page)
    _require(_read(output, len(page)) == page, "검증 화면이 전달 원본과 다릅니다.")
    return dict(release=VERSION, sha256=common.digest(page), checked=check, production_approved=False)


def build(media, output, target, edition, *, check=False):
    filename(target, edition)
    source, dest = base.locations(media, output, PROTECTED, check)
    files = assemble(source, target, edition)
    row = describe(target, edition, files)
    approved_bytes(row)
    return base.publish(dest, files, row, VERSION, check)


def check_catalog(media):
    result = inventory(media)
    _require(common.checked(DELIVERY, DELIVERY_PIN, 16 << 10) == delivery_bytes(result),
             "설치본 6종과 전달 목록이 다릅니다.")
    return result


def regression(media, output):
    """Recheck inputs on both sides of pytest, preserving scratch on any mismatch."""
    with qa_run.attempt(output, media) as (work, report):
        before = check_catalog(media)
        screen_pin = common.digest(receiver())
        count = qa_run.run_tests(ROOT, media, work, REGRESSION)
        _require(check_catalog(media) == before and common.digest(receiver()) == screen_pin,
                 "검사 중 설치 원본 또는 검증 화면이 변경되어 시험 파일을 보존합니다.")
        report.update(release=VERSION, tests=count, modules=REGRESSION, manifest_sha256=DELIVERY_PIN,
                      screen_sha256=screen_pin, archives={r["name"]: r["sha256"] for r in before["archives"]},
                      temporary_file_bytes=sum(p.lstat().st_size for p in work.rglob("*")
                                               if not p.is_symlink() and p.is_file()),
                      production_approved=False, passed=True)
    return json.loads(_read(output / "summary.json", 32 << 10))


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path)
    parser.add_argument("--receiver", type=_cli_path, metavar="HTML", help="독립된 신규 설치 ZIP 확인 화면")
    parser.add_argument("--catalog", action="store_true", help="전체 설치 조합 검사, ZIP 저장 안 함")
    parser.add_argument("--regression", type=_cli_path, metavar="NEW_FOLDER",
                        help="--catalog와 함께 사용. 회귀시험과 원본 재검사 통과 시 전용 임시 파일 정리")
    parser.add_argument("--target", choices=TARGETS)
    parser.add_argument("--edition", choices=EDITIONS)
    parser.add_argument("--output", type=_cli_path)
    parser.add_argument("--check", action="store_true", help="기존 출력 전용, 조립이나 덮어쓰기 없음")
    args = parser.parse_args(argv)
    selected = (args.target, args.edition, args.output)
    if args.regression and not args.catalog:
        parser.error("--regression은 --media와 --catalog 검사에만 사용합니다.")
    if args.receiver and (any(selected) or args.media or args.catalog):
        parser.error("--receiver는 별도 경로의 HTML 생성 또는 --check 검사에만 사용합니다.")
    if not args.receiver and (not args.media or (args.catalog and (any(selected) or args.check))
                              or (not args.catalog and not all(selected))):
        parser.error("--catalog 단독 또는 --target, --edition, --output을 함께 지정하세요.")
    try:
        if args.receiver:
            result = screen(args.receiver, check=args.check)
        elif args.catalog:
            result = regression(args.media, args.regression) if args.regression else check_catalog(args.media)
        else:
            result = build(args.media, args.output, args.target, args.edition, check=args.check)
    except (OSError, KeyError, RuntimeError, BadZipFile, ValueError, SyntaxError, CalledProcessError) as exc:
        hint = "검사 폴더의 work-* 아래 tests.log와 results.xml이 있으면 확인하세요." if args.regression else ""
        parser.exit(1, f"신규 설치본 확인 중단 · 대상 장비, 판, 원본 지문과 출력 경로를 확인하세요. "
                       f"{hint} ({type(exc).__name__})\n")
    print(base.encode(result).decode(), end="")


if __name__ == "__main__":
    os.umask(0o077)
    main()
