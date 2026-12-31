"""Verify .62 update and replacement media plus optional installation, backup and station tools."""
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import mkdtemp
from zipfile import ZipFile

from scripts import build_receipt_replacement as replacement
from scripts import build_receipt_source as source
from scripts import check_receipt_scope as scope
from scripts import check_receipt_update as change
from scripts.build_compact_portal import sums
from scripts.institution_receiving import receive
from scripts.maintenance import qa_run
from scripts.portal_update import receipt_install as spec
from scripts.qa_files import _read, _require
from scripts.receipt_source import repository as repo, replay

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs/testing/assets/scope77"
PIN = "df8276567f93b31884fd369f967dd296377bf6ade9b2073dcecda8325af89cd1"
PRIVATE = "4b00d2fa26143d30d11759a1533e426f66b3521dc5770f0a0576e03414a3f585"
HANDOFF = "c286178e384964aff06e7001440106651cdb3f7a53a1bf57007e3ecc59533f82"
ISSUED = {**spec.DELIVERIES, replacement.NAME: spec.REPLACEMENT_ZIP_PIN}
VERIFIER = "30b2813f4ac3f668ee7112a1ee88c6c07d26321813f85233f6a2d197e089a1fb"
FINAL_BACKUP = "5aff34b1ea5181988ad0de22770a956bde4b23604434e532f26913633e0fc8f5"
CLASSROOM_PAGE = "0a41ffb2493566da9ce119f3a8d0aef0c9379abe4ee4ebe1662091de50000e0c"
STATION_SUMS = "dc28b08f2f0a93df0df23628d357a4d10accfd17a2131c495849e6acc29ae652"
REVIEW_PIN = "b2d4f22638913358b2c79b6d79b18d539be7f54ab0b3af15df5442dcc52039c0"
READINESS_PIN = "55a0c17beeafbf2a0c6504bb47a0a7f712fc2b77eb309fb929591a6d126ac292"
WINDOWS_SUMS = "ec55d9a398e28ccef53bf0a204a819f95d7e67e7f7dc28b73da4f596d25fe114"
STATION_TOOLS = {
    "amd64": "3b344d2870bc543524e60a3ffd1373eb76391fa86dfd49c09703819b5c5cbb75",
    "arm64": "820656c07a72f8ccf15beee07c43fa3c6361298a81d1a20867899439f73efea2",
}


def check_station(media, folder):
    """Check the issued pair and guide without executing tools or certifying a classroom ZIP."""
    from scripts import build_station62 as kit
    result = kit.build(media, folder, "both", check=True)
    tools = result["kits"]
    _require(result["checksums_sha256"] == STATION_SUMS and isinstance(tools, dict)
             and tools.keys() == STATION_TOOLS.keys(), "Ubuntu 점검 도구 2종과 시작 화면을 확인하세요.")
    scope = dict(internal_only=True, student_distribution_allowed=False, publisher_verified=False)
    for row in (result, *tools.values()):
        _require(row["release"] == spec.VERSION and row["checked"] is True and row["trial"] is True
                 and all(row.get(key, value) is value for key, value in scope.items())
                 and all(row[key] is False for key in ("signed", "production_approved", "redistribution_approved",
                                                       "license_review_complete", "full_sbom",
                                                       "external_google_account_tested")),
                 "기관 내부 시험용 도구의 판과 검토 범위를 확인하세요.")
    for cpu, tool in tools.items():
        _require(tool["cpu"] == cpu and tool["sha256"] == STATION_TOOLS[cpu]
                 and tool["file"] == f"Autograde-Station-{spec.VERSION}-ubuntu-{cpu}.pyz"
                 and tool["grader_source"] == "classroom", "장비별 도구와 채점기 출처를 확인하세요.")
    return dict(result, **scope)


def check_lab_tools(media):
    """Recheck the server, seat and timing tools without executing received files."""
    from scripts import build_readiness62
    from scripts import build_station62_review as review

    folder = media / ("Autograde-Windows-Field-" + spec.VERSION)
    name = "Autograde-Windows-Check-0.5.38.zip"
    limits = {name: 512 << 10, "RESULTS.html": 64 << 10, "README.md": 16 << 10}
    files = {key: repo.digest(_read(folder / key, limit)) for key, limit in limits.items()}
    listing = _read(folder / "SHA256SUMS", 4096)
    _require({p.name for p in folder.iterdir() if p.name != ".DS_Store"} == {*limits, "SHA256SUMS"}
             and repo.digest(listing) == WINDOWS_SUMS
             and listing == "".join(f"{pin}  {key}\n" for key, pin in files.items()).encode(),
             "Windows·WSL2 ZIP과 결과 화면 및 안내의 버전을 확인하세요.")
    comparison = review.build(media / ("Autograde-Station-" + spec.VERSION), media / review.NAME, check=True)
    _require(comparison["sha256"] == REVIEW_PIN and comparison["stations"] == STATION_TOOLS
             and comparison["checked"] is True and comparison["production_approved"] is False,
             "모의 수업 결과 비교 도구를 확인하세요.")
    ready = build_readiness62.build(media, media / build_readiness62.NAME, check=True)
    _require(ready["sha256"] == READINESS_PIN and ready["release"] == spec.VERSION
             and ready["checked"] is True and ready["signed"] is False
             and ready["redistribution_approved"] is False and ready["production_approved"] is False,
             "수업 전 서버 점검 도구를 확인하세요.")
    return dict(release=spec.VERSION, checked=True, internal_only=True, student_distribution_allowed=False,
                production_approved=False, physical_seats_verified=False, signed=False, publisher_verified=False,
                windows_files=files, windows_checksums_sha256=WINDOWS_SUMS, timing_review=comparison,
                readiness=ready)


def check_classroom(media, target, edition, folder, html):
    """The fresh product is issued separately. No classroom ZIP is added to a six-file admin copy."""
    from scripts import build_classroom62 as kit
    page = kit.screen(html, check=True)
    result = kit.build(media, folder, target, edition, check=True)
    _require(page["sha256"] == CLASSROOM_PAGE and page == kit.screen(html, check=True)
             and result["release"] == spec.VERSION and result["checked"] and result["verified"]
             and result["signed"] is False and result["production_approved"] is False,
             "신규 설치본과 검증 화면의 판을 확인하세요.")
    return dict(result, target=target, edition=edition, manifest_sha256=kit.DELIVERY_PIN,
                screen_sha256=CLASSROOM_PAGE, includes_private_grading_material=True, publisher_verified=False)


def check_final(media, folder):
    """Rebuild the optional tools in memory. Never open an institution's backup or ledger."""
    from scripts import build_receipt_continuity as kit
    result = kit.build(media, folder, check=True)
    _require(result["sha256"][kit.NAME] == FINAL_BACKUP and result["checked"] is True
             and result["release"] == spec.VERSION and result["signed"] is False
             and result["production_approved"] is False, "최종 백업 도구와 교체 원본의 판을 확인하세요.")
    return result


def check_pair(folder, verifier):
    """Validate the operator's copy and independent verifier without any signing or writes."""
    from scripts import build_admin_verifier as kit
    result = kit.build(folder, verifier, check=True)
    files = {row["name"]: row["sha256"] for row in kit.recipient.catalog(kit.manifest())}
    _require(result["sha256"][kit.TOOL] == VERIFIER and files["SHA256SUMS"] == HANDOFF
             and all(files[k] == pin for k, pin in ISSUED.items())
             and result["publisher_verified"] is False and result["production_approved"] is False,
             "검증기와 전달 원본의 판을 확인하세요.")
    return result


def delivery(media):
    # Never glob the distribution root. It contains private source and test data.
    files = {n: repo.pinned(media / Path(n).stem / n, 24 << 20, pin) for n, pin in ISSUED.items()}
    with ZipFile(BytesIO(files[replacement.NAME])) as kit:
        files["REPLACEMENT.md"] = kit.read("README.md")
    guide = _read(ROOT / "docs/operations/receipt-update-62.md", 48 << 10).decode()
    links = {"receipt-replacement-62.md": "REPLACEMENT.md"}
    external = {"classroom-61.md", "../testing/receipt-update-62.md", "../testing/receipt-pressure.md"}

    def local(match):
        text, href = match.groups()
        if href in external:
            return text + " (개발팀 별도 자료)"
        return f"[{text}]({links[href]})"

    guide = re.sub(r"\[([^\]\n]+)\]\(([^)\n]+)\)", local, guide)
    files["UPDATE.md"] = guide.encode()
    files["START.html"] = _read(ROOT / "scripts/receipt_source/start.html", 64 << 10)
    files["SHA256SUMS"] = sums({name: repo.digest(raw) for name, raw in files.items()})
    _require(repo.digest(files["SHA256SUMS"]) == HANDOFF, "내부 전달용 원본과 화면을 다시 확인하세요.")
    return files


def copy(media, output):
    files = delivery(media)
    with receive.destination(output, media) as root:
        for name, data in files.items():
            receive._write(root / name, data)
        _require({p.name for p in root.iterdir()} == set(files), "추가 파일이 있습니다.")
        for name, data in files.items():
            _require(_read(root / name, len(data)) == data, "사본이 원본과 다릅니다.")
        _require(delivery(media) == files, "복사 도중 원본이 달라졌습니다.")
    return dict(files=len(files), kits=2, start="START.html", bytes=sum(map(len, files.values())),
                sha256={k: repo.digest(v) for k, v in files.items()}, internal_only=True,
                includes_source_bundle=False, includes_server_source=True, includes_private_grading_material=True)


def compare_checkout(audit):
    listing = repo.pinned(source.SOURCE / repo.LIST, 64 << 10, repo.LIST_PIN)
    expected = repo.entries(listing)
    selected, head, dirty = audit.builder.snapshot(ROOT, trial=True)
    _require(set(selected) == {name for name in expected if audit.builder.deploy._source_name(name)},
             "서버 빌드 경로 목록이 다릅니다.")
    changed = [n for n, pin in expected.items() if (selected[n] if n in selected else
               repo.digest(repo.history._read(repo.history._physical(ROOT / n), 5 << 20)[0])) != pin]
    if changed:
        raise audit.SourceDrift(changed)
    return dict(checkout_compared=True, checkout_modified=dirty, checkout_commit=head,
                checkout_inputs=len(selected), supplemental_inputs=len(expected) - len(selected))


def reproduce(media):
    """Check original update bytes separately from the new Git build's different provenance."""
    package = source.check_zip(repo.pinned(media / Path(source.NAME).stem / source.NAME, 8 << 20, PRIVATE))
    root = Path(mkdtemp(prefix="autograde-r62-")).resolve(strict=True)
    identity = qa_run._identity(root.lstat())
    try:
        with qa_run.attempt(root / "check", media) as (work, record):
            kit = work / "private"
            kit.mkdir(mode=0o700)
            bundle = kit / repo.BUNDLE
            receive._write(bundle, package[repo.BUNDLE])
            report = replay.run(bundle, package[repo.LIST], media / Path(spec.UPDATE).stem / spec.UPDATE,
                                change.builder.DEFAULT_BUILD_TOOLS, work / "server")
            result = json.loads(_read(report, 64 << 10))
            _require(result["passed"] is True and result["scratch_removed"] is True
                     and result["production_approved"] is False and result["source"] == repo.REFERENCE,
                     "오프라인 빌드 재검증이 필요합니다.")
            update = change.base.reproduce(media, work, from_source=False, updater=change.PORTAL_62)
            check = replacement.build(media, media / Path(replacement.NAME).stem, check=True)
            _require(update["update_sha256"] == replay.UPDATE and check["checked"] is True
                     and check["sha256"][replacement.NAME] == ISSUED[replacement.NAME], "재조립 검증에 실패했습니다.")
            size = sum(f.stat().st_size for f in work.rglob("*") if f.is_file() and not f.is_symlink())
            record.update(passed=True, production_approved=False, source=repo.REFERENCE,
                          temporary_file_bytes=size + result["temporary_file_bytes"],
                          byte_identical_packages=ISSUED, clean_build=result["editions"])
        summary = json.loads(_read(root / "check/summary.json", 64 << 10))
        _require(summary == dict(record, scratch_removed=True), "임시 작업 정리 결과를 확인하세요.")
        parent = os.open(root.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            qa_run._discard(parent, root.name, identity)
        finally:
            os.close(parent)
        return summary
    except BaseException:
        print(f"실패한 시험 자료를 보존했습니다. 시스템 임시 폴더의 {root.name}", file=sys.stderr)
        raise


def verify(media, audit, *, compare, rebuild):
    with audit.stage("갱신·교체용 내부 자료"):
        files = delivery(media)
        runtime = compare_checkout(audit) if compare else dict(checkout_compared=False)
    with audit.stage("교체용 6개 조합과 구성품 검토표"):
        state = scope.collect(media)
        _require(state["issued"] == ISSUED and state["production_approved"] is False
                 and state["review_decisions_inherited"] == 0, "검토 범위가 다릅니다.")
        original = scope.files(state)
        _require(repo.digest(original["summary.json"]) == PIN, "기준 검토 자료가 다릅니다.")
        for name, blob in original.items():
            _require(_read(EVIDENCE / name, 128 << 10) == blob, "검토 자료를 확인하세요.")
    if rebuild:
        with audit.stage("원본 ZIP 재조립과 Git 보관본의 두 서버 빌드"):
            runtime["rebuild"] = reproduce(media)
    with audit.stage("최종 발급본 대조"):
        if compare:
            before = {k: v for k, v in runtime.items() if k != "rebuild"}
            _require(compare_checkout(audit) == before, "대조 중 소스 상태가 바뀌었습니다.")
        _require(delivery(media) == files, "검사 도중 원본이 달라졌습니다.")
    return dict(release=spec.VERSION, previous=spec.previous.VERSION, internal_media_verified=True,
                update_only=True, kits=len(ISSUED), artifacts=len(ISSUED), issued=ISSUED,
                reconstructed_profiles=len(state["reconstructed"]), start_sha256=repo.digest(files["START.html"]),
                runtime=runtime, review_index_sha256=PIN, matched_cases=len(state["cases"]),
                update_cases=len(state["update"]["cases"]), tools_require_separate_review=True,
                signed=False, license_review_complete=False, production_approved=False, redistribution_approved=False)
