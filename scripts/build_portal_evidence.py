"""Prepare an offline evidence handoff for a specific portal and its classroom medium."""
from argparse import ArgumentParser
from collections import Counter
from io import BytesIO
from pathlib import Path
import shutil
import sys
import json
import tarfile
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import assemble_lab_delivery as delivery, build_portal_inventory as base
from scripts.institution_inventory import checksums, encode
from scripts.institution_packages import digest, require
from scripts.portal_inventory import browser_evidence, cases, medium, npm_missing, related, wheel_evidence

VERSION = "R10.49.49"
BASE_REPORT = "fd9ddd9965d8d23a17a70d327ff91a4c8896c8cd6ec7988164a284d13edfda1f"
ARCHIVE = f"Autograde-Portal-Evidence-{VERSION}.zip"
REPORTS = {
    VERSION: BASE_REPORT,
    "R10.49.50": "ac1903e07e7e9ba6d2808e15686e6e729f6b8e4a7e50423ced4262b5ea440dc2",
}
# Only the frozen .50 handoff had .49 headers on all 50 individual case files.
# Keep it verifiable on request without publishing any new copies with that label.
LEGACY_UX_SUMS = "0640a497f80b99ea746d9f6c5b9667be8e28e5de0511b13834bab889bb290939"
LEGACY_UX_ZIP = "f05d257f380dda78798ad876fa18cec21ec5c708636c8cdf51c65b813f1a38c3"
FLAGS = dict(**base.FLAGS, supplier_contacted=False)
LABELS = {"browser": "브라우저 실습", "server": "자체 서버", "npm": "웹 패키지",
          "npm-nested": "웹 내장 코드", "python": "Python", "qa": "시험 도구"}
LINKS = {"missing": "원문 미연결", "version": "독립 버전 미확인", "source": "적용 범위 확인",
         "extra": "추가 파일"}


def _reference(data, files):
    """Only non-executable supporting documents. No old UI, source or test code."""
    with ZipFile(BytesIO(data)) as z:
        items = json.loads(z.read("web/index.json"))["items"]
        for path in z.namelist():
            if path.startswith(("browser/", "web/", "wheels/", "requests/")) and path.endswith((".json", ".txt", ".md")):
                name = "reference/" + base.baseline.relative(path)
                files[name] = z.read(path)
                if path.endswith(".json"):
                    json.loads(files[name])
    return items


def _case(row, facts, files, *, release, extra=False):
    key = row["reference_id"]
    category = ("extra" if extra else "missing" if not row["notices"] else
                "version" if not row["version"] else "source")
    supporting = list(facts["sources"])
    if row["group"] == "browser":
        supporting.extend(["browser/index.json", "browser/source-trees.json"])
    other = ["reference/" + p for p in supporting if "reference/" + p in files]
    draft = "reference/" + facts["request_path"] if "request_path" in facts else None
    case_file = f"cases/{key}.json"
    require(case_file not in files and facts["summary"] and facts["remaining"], "항목별 검토 근거를 확인하세요.")
    for field in ("attachments", "native_notice_files", "notice_candidates"):
        for path in facts.get(field, []):
            require("reference/" + path in files, f"연결된 참고 원문이 없습니다. {path}")
    for path in facts.get("candidate_notice_paths", []):
        require(path in files, f"대조용 자료가 없습니다. {path}")
    require((not draft or draft in files) and all(p in files for p in row["notices"]),
            "연결된 고지 또는 문의 초안이 없습니다.")
    files[case_file] = encode(dict(component=row, facts=facts, release=release, **FLAGS))
    return dict(id=key, title=row["name"], version=row["version"], group=LABELS[row["group"]],
                topic=category, declared=row["declared"], targets=row["targets"], sha256=row["evidence"],
                summary=facts["summary"], remaining=facts["remaining"], path=case_file, draft=draft,
                notices=row["notices"], sources=list(dict.fromkeys(other)),
                verified_archives=facts.get("actual_archives", []), related=related.for_case(row, facts, files),
                comparison=facts.get("comparison_package", ""),
                parent=" ".join(str(facts[k]) for k in ("parent_name", "parent_version") if k in facts))


def assemble(report, media, details, extra, files):
    version = report["release"]
    require(version in REPORTS and version in medium.MEDIA and media["release"] == version
            and media["field_sha256"] == medium.MEDIA[version][1]
            and digest(encode(report)) == REPORTS[version], "서버와 실습실 점검판의 증빙을 대조하세요.")
    rows = [_case(row, details[row["reference_id"]], files, release=version)
            for row in report["components"] if row["issues"]]
    for package in media["packages"]:
        sha = package["sha256"]
        if sha in extra:
            group = "qa" if package["role"] == "qa" else "python" if package["kind"] == "wheel" else "npm"
            record = dict(group=group, reference_id="file-" + sha, evidence=sha,
                          notices=sorted(set(package["included_notices"].values())), **package)
            rows.append(_case(record, extra[sha], files, release=version, extra=True))
    counts = Counter(row["topic"] for row in rows)
    require(counts == {"missing": 6, "version": 8, "source": 24, "extra": 12}
            and len(set(r["draft"] for r in rows if r["draft"])) == 4,
            "검토 항목, 추가 파일 또는 문의 초안이 누락되었습니다.")
    rows.sort(key=lambda row: (list(LINKS).index(row["topic"]), row["title"], row["id"]))
    return dict(schema="autograde.portal-review-board.v1", release=version, inventory_sha256=REPORTS[version],
                field_sha256=media["field_sha256"], scope="38 prior issues plus 12 additional package files",
                counts=dict(counts), labels=LINKS, rows=rows, archives=media["archives"],
                package_counts=media["count_by_kind"], unobserved_npm=len(media["unused_npm_paths"]),
                rust_drafts=related.drafts(files), inputs=report["inputs"], **FLAGS)


def collect(folder, *, target=VERSION):
    from scripts.portal_inventory import arm_evidence

    require(target in REPORTS and target in medium.MEDIA, "검토할 배포판을 확인하세요.")
    assembly = delivery
    if target == base.receiving.UX_RELEASE:
        from scripts import assemble_ux_delivery as assembly
    report, locks, files = base.collect(folder, target=target)
    require(digest(encode(report)) == REPORTS[target], "기준 구성 목록이 달라졌습니다.")
    files.update({"inventory.json": encode(report), "locks.json": encode(locks)})
    catalog = base.receiving.catalog(target)
    raw = base.kit.snapshot(folder, {**catalog, base.REFERENCE: base.INPUTS[base.REFERENCE]})
    kits, _, _ = base._servers(raw[next(iter(catalog))], assembly)
    ref = raw[base.REFERENCE]
    items = _reference(ref, files)
    data = medium.collect(folder, locks, items, files, version=target)
    rows = report["components"]
    details = cases.collect(rows, kits, items, data, browser_evidence.collect(rows, kits, ref, version=target),
                            wheel_evidence.collect(rows, folder, ref), npm_missing.collect(rows, ref))
    extra = cases.other_files(data, rows, arm_evidence.collect(data, ref, folder))
    files["packages.json"] = encode(dict(**data, reference_scope="macos-arm64 archive sample"))
    board = assemble(report, data, details, extra, files)
    return board, files


def _archive(target):
    require(target in REPORTS, "검토 자료의 버전을 확인하세요.")
    return f"Autograde-Portal-Evidence-{target}.zip"


def _check_cases(board, files, target):
    require(board["release"] == target and all(json.loads(files[name])["release"] == target
            for name in ("inventory.json", "locks.json", "packages.json")),
            "검토 목록과 구성 자료의 배포판이 다릅니다.")
    paths = {path for path in files if path.startswith("cases/")}
    require(len(paths) == len(board["rows"]) == 50 and paths == {r["path"] for r in board["rows"]},
            "검토 목록과 개별 근거 파일 구성이 다릅니다.")
    for row in board["rows"]:
        case = json.loads(files[row["path"]])
        component, facts = case["component"], case["facts"]
        require(case["release"] == target and row["path"] == f"cases/{row['id']}.json"
                and component["reference_id"] == row["id"] and component["evidence"] == row["sha256"]
                and component["name"] == row["title"] and component["version"] == row["version"]
                and component["notices"] == row["notices"] and component["targets"] == row["targets"]
                and facts["summary"] == row["summary"] and facts["remaining"] == row["remaining"]
                and all(case[k] is False for k in FLAGS), "개별 근거의 배포판 또는 내용이 검토 목록과 다릅니다.")


def _validate(paths, target=VERSION):
    require(len({path.casefold() for path in paths}) == len(paths), "겹치는 파일명이 있습니다.")
    for path in paths:
        base.baseline.relative(path)
        require(path in ("START.html", "README.md", "SHA256SUMS", _archive(target),
                         "reference/wheels/notices/native/openssl-4.0.3/AUTHORS.md") or
                path.endswith((".json", ".txt")), "검토 자료에 실행 파일을 포함할 수 없습니다.")


def write(output, files, *, check=False, target=VERSION):
    output = output.absolute()
    _validate(files, target)
    archive = _archive(target)
    pin = digest(files[archive])
    require(output.parent.resolve(strict=True) == output.parent, "링크가 없는 실제 상위 폴더를 지정하세요.")
    if check:
        base.baseline.verify_folder(output, digest(files["SHA256SUMS"]), extra={archive: pin})
        return
    output.mkdir(mode=0o700)
    try:
        for path, data in files.items():
            dest = output / path
            dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with dest.open("xb") as f:
                f.write(data)
    except BaseException:
        shutil.rmtree(output)
        raise


def build(folder, output, *, check=False, target=VERSION):
    from scripts.portal_inventory import board_page
    board, files = collect(folder, target=target)
    _check_cases(board, files, target)
    files["review.json"] = encode(board)
    files["START.html"] = board_page.render(board, digest(files["review.json"]))
    guide = base.kit._read(ROOT / "docs/operations/portal-evidence.md", 32 << 10)
    files["README.md"] = guide.replace(VERSION.encode(), target.encode())
    legacy = False
    if check and target == base.receiving.UX_RELEASE:
        require(output.absolute() == output.resolve(strict=True), "실제 검토 폴더를 지정하세요.")
        legacy = base.baseline.fingerprint(output / "SHA256SUMS") == LEGACY_UX_SUMS
        if legacy:
            # Reconstruct only the known discrepancy in memory. Every member,
            # the checksum index and the original ZIP must still match.
            for row in board["rows"]:
                path = row["path"]
                files[path] = encode({**json.loads(files[path]), "release": VERSION})
    files["SHA256SUMS"] = checksums(files)
    _validate(files, target)
    archive = _archive(target)
    files[archive] = base.packages._archive(files)
    if legacy:
        require(digest(files["SHA256SUMS"]) == LEGACY_UX_SUMS and digest(files[archive]) == LEGACY_UX_ZIP,
                "기존 검토 자료의 고정 지문과 다릅니다.")
    write(output, files, check=check, target=target)
    return dict(release=target, counts=board["counts"], packages=board["package_counts"],
                case_release=VERSION if legacy else target, legacy_case_release_mismatch=legacy,
                warnings=[f"기존 {target} 자료의 개별 근거 50건에 {VERSION}로 잘못 표기되어 있습니다. "
                          "올바른 표기를 사용하려면 새 폴더에 다시 생성하세요."] if legacy else [],
                files=len(files) - 1, zip_sha256=digest(files[archive]), checked=check, **FLAGS)


def main():
    p = ArgumentParser(allow_abbrev=False, description=__doc__)
    p.add_argument("--target", action="append", choices=tuple(REPORTS))
    p.add_argument("--folder", action="append", type=Path, required=True, help="배포 원본과 비교 자료의 상위 폴더")
    p.add_argument("--output", action="append", type=Path, required=True)
    p.add_argument("--check", action="store_true", help="기존 결과 전체를 원본과 대조")
    options = base.review_options(p, VERSION)
    try:
        print(encode(build(**options)).decode(), end="")
    except FileExistsError:
        p.exit(1, "출력 경로가 이미 있습니다. 대조는 --check, 새 생성은 빈 경로를 사용하세요.\n")
    except (ValueError, KeyError, RuntimeError, OSError, BadZipFile, tarfile.TarError) as err:
        p.exit(1, f"검토 자료를 대조하지 못했습니다. {err}\n")


if __name__ == "__main__":
    main()
