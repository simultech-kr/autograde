"""Cross-check an internal classroom release, its web and Python sources and offline entry page."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_evaluation_start as home
from scripts import build_portal_provenance as evidence
from scripts import build_portal_trial as trial
from scripts import build_portal_walkthrough as tour
from scripts import build_python_institution as builder
from scripts.delivery_signature.verify import _require, _unique
from scripts.institution_receiving import receive
from scripts.portal_followup import first_party
from scripts.portal_followup.releases import for_number
from scripts.portal_intake import catalog
from scripts.qa_files import _cli_path, _read


class ReleaseError(ValueError):
    """Do not copy paths, untrusted file contents or machine details to the report."""


class SourceDrift(ReleaseError):
    """Only expose safe relative module names common to the checkout and the pinned manifest."""

    def __init__(self, names):
        self.count = len(names)
        self.modules = tuple(sorted(n for n in names if re.fullmatch(
            r"(?:src/autograde|web/src|web/tests)/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+(?:\.test)?\.(?:py|tsx?|css)", n)))[:20]
        super().__init__("서버와 웹 소스 대조")


@contextmanager
def stage(name):
    try:
        yield
    except SourceDrift:
        raise
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, BadZipFile, subprocess.SubprocessError) as error:
        raise ReleaseError(name) from error


def compare_sources(source, published):
    """Compare only selected inputs. The two installed README files are generated at packaging time."""
    expected = dict(source)
    for path, content in builder.installation_guides().items():
        _require(path in source, "Missing original guide")
        expected[path] = sha256(content.encode()).hexdigest()
    # These three generated payloads have already been verified against the pinned release.
    generated = {first_party.WHEEL.removeprefix("source/"), builder.deploy.SERVER_REQUIREMENTS,
                 builder.deploy.PYTHON_LAB}
    _require(expected.keys().isdisjoint(generated) and published.keys() == expected.keys() | generated,
             "Source selection changed")
    changed = [name for name, pin in expected.items() if published[name] != pin]
    if changed:
        raise SourceDrift(changed)
    return len(expected)


def inspect_source(media, board, compare):
    number, spec = board.number, board.release
    original = first_party._release(media, board)
    result = dict(wheel_sha256=spec.WHEEL, wheel_payload=original["wheel"]["matched_source_files"],
                  server_installers=len(original["installers"]), checkout_compared=compare)
    _require(result["server_installers"] == 6, "Missing server platform")
    if compare:
        selected, commit, dirty = builder.snapshot(ROOT, trial=True)
        result.update(checkout_commit=commit, checkout_modified=dirty)
    update = catalog.source(media, spec.UPDATE, number)
    raw = trial.verified(update, spec.DELIVERIES[spec.UPDATE], 24 << 20)
    with ZipFile(BytesIO(raw)) as archive:
        for edition in ("standard", "google"):
            files, meta = first_party._server(archive.read(f"server/{edition}.tar.gz"), board, edition)
            if edition == "standard":
                # _release verified that both editions contain exactly the same wheel.
                result.update(python_modules=builder.check_wheel_imports(BytesIO(files[first_party.WHEEL])),
                              build_base=meta["declared_source_commit"], build_modified=meta["modified"])
            if compare:
                manifest = json.loads(files[first_party.MANIFEST], object_pairs_hook=_unique)
                result["checkout_inputs"] = compare_sources(selected, manifest)
    if compare:
        _require(builder.snapshot(ROOT, trial=True) == (selected, commit, dirty), "Concurrent source edit")
    return result


def reproduce(media, board, issued):
    """Recreate the five core folders in private scratch using the original update and build media."""
    number, spec = board.number, board.release
    update = trial.folder(media, "Portal-Update", number) / spec.UPDATE
    with TemporaryDirectory(prefix="autograde-recheck-") as folder:
        root = Path(folder).resolve(strict=True) / "recreated"
        _require(not root.is_relative_to(media), "Choose a temporary directory outside the media")
        rebuilt = trial.assemble(media, root, update=update, number=number)
        _require(rebuilt == issued, "Reassembled inventory differs")
        for kind in ("Server", "Portal-Update", "Review", "Intake", "Guide"):
            _require(home.kit_hash(trial.folder(root, kind, number)) ==
                     home.kit_hash(trial.folder(media, kind, number)), "Reassembled files differ")


def copy_evaluation(media, number, output):
    """Stage only one verified internal evaluation. Publish the folder after a full re-read."""
    if number == 62:
        from scripts.receipt_source import institution
        return institution.copy(media, output)
    original = home.build(media, check=True, number=number)
    _, kits, _ = home.inventory(number)
    count = total = 0
    with receive.destination(output, media) as root:
        for name in kits:
            (root / name).mkdir(mode=0o700)
            for relative, source, size in home.kit_entries(media / name):
                path = root / name / relative
                if source is None:
                    path.mkdir(mode=0o700)
                    continue
                with receive._file(path) as destination:
                    remaining = size
                    while remaining:
                        part = source.read(min(remaining, 1 << 20))
                        _require(part, "Source truncated during copy")
                        destination.write(part)
                        remaining -= len(part)
                    _require(not source.read(1), "Source grew during copy")
                total += size
                count += 1
        # The entry page is re-rendered from the trusted template. No other top-level files follow.
        _require(home.build(root, check=False, number=number) == original, "Staged media differs")
        total += (root / original["start"]).stat().st_size
    return dict(files=count + 1, bytes=total, kits=len(kits), start=original["start"], internal_only=True)


def check_field_review(media, board):
    """Bind the review to the shipped kits without materializing six Classroom ZIPs."""
    from scripts.classroom55 import distribution_review as review

    number = board.number
    guide = f"docs/guide/first-class-{number}.html"
    _require(_read(ROOT / guide, 64 << 10) == _read(trial.folder(media, "Guide", number) / "START.html", 64 << 10),
             "Unexpected field guide")
    data = json.loads(_read(trial.folder(media, "Classroom-Review", number) / "review.json", 2 << 20),
                      object_pairs_hook=_unique)
    profiles = data["profiles"]
    _require(data["release"] == board.version and data["internal_only"] is True
             and all(data[key] is False for key in review.APPROVALS)
             and data["components_sha256"] == review.CATALOGS[number]
             and data["sums_sha256"] == review.review_media.receipt.INDEXES[number]
             and len(profiles) == 6, "Wrong classroom release")
    matched = review.review_media.server_evidence(media, number, profiles, data["server_review"])
    _require(matched == data["server_evidence"], "Wrong classroom evidence")


def verify_classroom(media, board, start, *, compare, rebuild):
    """Check the .61 field selection without requiring five more full-size classroom archives."""
    from scripts import build_classroom61 as room
    from scripts import build_classroom55_receipt as receipt

    with stage("통합 설치 ZIP과 수령 목록"):
        name = room.filename("ubuntu-amd64", "standard")
        recipient = media / f"Autograde-Receipt-{board.version}"
        manifests = receipt.manifests(board.number)
        for key, data in manifests.items():
            _require(_read(recipient / "manifests" / key / "delivery.json", 64 << 10) == data,
                     "Unexpected verifier catalog")
        selected = room.delivery._select(manifests["classroom"], name, "institution")
        catalog.intake._artifact(media / room.BASENAME / name, selected)
        room.guides(media, check=True)
    with stage("서버와 웹 소스 대조" if compare else "서버 모듈과 원본 대조"):
        runtime = inspect_source(media, board, compare)
    with stage("서버 구성품 검토 범위"):
        raw = _read(media / board.review / "index.json", 2 << 20)
        index = json.loads(raw, object_pairs_hook=_unique)
        _require(index["release"] == board.version and len(index["profiles"]) == 6
                 and len(index["rows"]) == sum(index["counts"].values()) == 43
                 and all(index[k] is False for k in ("signed", "full_sbom", "license_review_complete",
                                                      "production_approved", "redistribution_approved")),
                 "Review scope changed")
    if rebuild:
        with stage("통합 설치본 6종과 수령 도구 재조립 · 제작용 원본 필요"):
            check = receipt.prepare(media, recipient, release=board.number, check=True)
            _require(check["checked"] and check["artifacts"] == 13, "Unexpected package count")
            room.build(media, media / room.BASENAME, "ubuntu-amd64", "standard", check=True)
    with stage("최종 자료 재확인"):
        _require(home.build(media, check=True, number=board.number) == start, "Media changed")
    return dict(release=board.version, internal_media_verified=True, start_sha256=start["sha256"],
                kits=start["kits"], targets=start["targets"], runtime=runtime,
                classroom_archive=name, classroom_sha256=selected["sha256"], classroom_archives_present=1,
                classroom_variants_reproduced=6 if rebuild else 0, server_review_pending=len(index["rows"]),
                review_index_sha256=sha256(raw).hexdigest(), signed=False,
                production_approved=False, redistribution_approved=False)


def verify(media, number, *, compare=False, rebuild=False):
    if number == 62:
        from scripts.receipt_source import institution
        return institution.verify(media, sys.modules[__name__], compare=compare, rebuild=rebuild)
    with stage("시작 화면과 원본 폴더"):
        start = home.build(media, check=True, number=number)
        board = for_number(number)
    if number == 61:
        return verify_classroom(media, board, start, compare=compare, rebuild=rebuild)
    if number < 60:
        with stage("수업 시연과 안내문"):
            tour.check(trial.folder(media, "Walkthrough", number), tour.files(number))
    else:
        with stage("첫 수업 안내문과 통합판 검토 자료"):
            check_field_review(media, board)
    with stage("운영체제별 설치본과 갱신본"):
        issued = trial.check(media, number=number)
    with stage("서버와 웹 소스 대조" if compare else "서버 모듈과 원본 대조"):
        runtime = inspect_source(media, board, compare)
    with stage("배포 검토 자료"):
        proof = evidence.build(media, trial.folder(media, "Provenance", number), verify=True, number=number)
        _require(proof["pending"] == issued["review_pending"] == proof["technical_cases"], "Review scope changed")
    if rebuild:
        with stage("원본 자료로 서버 묶음 재조립"):
            reproduce(media, board, issued)
    return dict(release=board.version, internal_media_verified=True, start_sha256=start["sha256"],
                kits=start["kits"], targets=start["targets"], artifacts=issued["verified_artifacts"],
                runtime=runtime, core_folders_reproduced=5 if rebuild else 0,
                archive_review_pending=proof["pending"], review_index_sha256=proof["index_sha256"],
                signed=False, production_approved=False, redistribution_approved=False)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--release", type=int, required=True, choices=(*home.SUPPORTED, 62))
    cli.add_argument("--compare-source", action="store_true", help="Compare this checkout with the packaged files")
    cli.add_argument("--rebuild", action="store_true",
                     help="Rebuild both .62 servers from the private Git bundle and reassemble the issued files, "
                          "or reassemble .61 and earlier evaluation kits from original media")
    cli.add_argument("--internal-copy", type=_cli_path, metavar="NEW_FOLDER",
                     help="Stage only this internal trial in a new local folder, outside the original media")
    cli.add_argument("--check-admin", type=_cli_path, nargs=2, metavar=("HANDOUT", "VERIFIER"),
                     help="Recheck both prepared .62 folders, including the independent verification ZIP")
    cli.add_argument("--check-final-backup", type=_cli_path, metavar="TOOL_FOLDER",
                     help="Compare the optional .62 final-backup tools with the replacement kit, without opening data")
    cli.add_argument("--check-classroom", nargs=4, metavar=("TARGET", "EDITION", "FOLDER", "HTML"),
                     help="Re-read a new .62 classroom ZIP and its separate offline verification page")
    lab = cli.add_mutually_exclusive_group()
    lab.add_argument("--check-station", type=_cli_path, metavar="FOLDER",
                     help="Recheck both .62 Ubuntu station tools and the offline guide without running them")
    lab.add_argument("--check-lab", action="store_true",
                     help="Verify the .62 Ubuntu tools, timing reviewer, Windows/WSL2 and server readiness tools")
    cli.add_argument("--lab-regression", type=_cli_path, metavar="NEW_FOLDER",
                     help="With --check-lab, run the developer Python and Node tests in private scratch. "
                          "Retire it only after rechecking the complete lab toolset.")
    args = cli.parse_args()
    if args.lab_regression and not args.check_lab:
        cli.error("--lab-regression은 --release 62 --check-lab과 함께 사용하세요.")
    if (args.check_admin or args.check_final_backup or args.check_classroom or args.check_station or args.check_lab) and (
            args.release != 62 or args.internal_copy is not None):
        cli.error("--check-admin, --check-final-backup, --check-classroom, --check-station, --check-lab은 "
                  "기존 .62 자료의 읽기 전용 검사에 사용하세요.")
    if args.check_classroom:
        target, edition, folder, html = args.check_classroom
        if target not in catalog.intake.TARGETS or edition not in catalog.intake.EDITIONS:
            cli.error("설치 장비와 로그인 방식을 확인하세요.")
    try:
        report = verify(args.media, args.release, compare=args.compare_source, rebuild=args.rebuild)
        if args.check_admin:
            from scripts.receipt_source import institution
            with stage("전산 담당자용 사본과 별도 검증기"):
                report["admin_check"] = institution.check_pair(*args.check_admin)
        if args.check_final_backup:
            from scripts.receipt_source import institution
            with stage("장비 반납 전 최종 백업 도구와 교체 원본"):
                report["final_backup_check"] = institution.check_final(args.media, args.check_final_backup)
        if args.check_classroom:
            from scripts.receipt_source import institution
            with stage("신규 설치 ZIP과 별도 검증 화면"):
                report["classroom_check"] = institution.check_classroom(
                    args.media, target, edition, _cli_path(folder), _cli_path(html))
                report["update_only"] = False
        if args.check_station or args.check_lab:
            from scripts.receipt_source import institution
            with stage("Ubuntu 점검 도구 2종과 시작 화면"):
                directory = args.check_station or args.media / "Autograde-Station-R10.49.62"
                report["station_check"] = institution.check_station(args.media, directory)
            if args.check_lab:
                with stage("모의 수업 시간 비교 도구와 Windows·WSL2 및 서버 점검판"):
                    report["lab_check"] = institution.check_lab_tools(args.media)
                if args.lab_regression:
                    from scripts.maintenance import lab_regression62
                    with stage("실습실 회귀시험 · 새 폴더와 work-* 안의 검사 로그 확인"):
                        report["lab_regression"] = lab_regression62.run(
                            args.media, args.lab_regression, report["station_check"], report["lab_check"])
        if args.internal_copy is not None:
            with stage("내부 평가 사본 생성 · 원본 밖의 새 폴더와 여유 공간 확인"):
                report["internal_copy"] = copy_evaluation(args.media, args.release, args.internal_copy)
    except SourceDrift as error:
        summary = dict(source_match=False, changed_files=error.count, modules=error.modules,
                       production_approved=False, redistribution_approved=False)
        print(json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2))
        cli.exit(1, "검사 중단 · 제작 당시 소스와 현재 파일이 다릅니다. 변경분은 새 판으로 제작해 검증하세요.\n")
    except ReleaseError as error:
        cli.exit(1, f"검사 중단 · {error} 단계에서 같은 판의 원본과 제작 환경을 확인하세요.\n")
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    os.umask(0o077)
    main()
