"""Verify the R10.49.27 teaching ZIP, expanded runtimes and two server editions.

--collect FILE checks fixed upstream CPython sources and writes a new metadata
report. --verify FILE rechecks the delivered bytes and recorded comparison
offline. Neither mode runs or extracts any code from a delivery or the network.
"""
from __future__ import annotations

import argparse
from base64 import b64decode
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from scripts import faculty_pack_notices as faculty
    from scripts import readiness_browser_evidence as evidence
    from scripts.institution_packages import digest, require
finally:
    sys.path.pop(0)

origin = evidence.provenance
browser = evidence.opening.browser
RELEASE = "R10.49.27"
FACULTY_PIN = "2a873c734931930284f59960f27c7630d64f39d6f0bdf73e831f165600bc757d"
REPORT_PIN = "8046db6301bb70a625f3ad0d8885bc7dfb6f5c007320d809468e2ff1d0948cf1"
SERVERS = {
    "standard": "4812eaeec1f5195704a4d8b8b3b47476b5b155c59c0eea5418905d6a8e8a84e6",
    "google": "04182ab4a538a50b748d08c401d08a86515659a687b99d2609a8d6f5f520efe6",
}
# One-based inclusive ranges in the pinned reference, counting line endings.
# These describe supplied source files only, never code inferred from WASM.
DELTAS = {
    "hacl": dict(reference_lines=734, cpython_lines=734, removed=[], replaced=[]),
    "karamel": dict(reference_lines=384, cpython_lines=293, removed=[[85, 159], [181, 196]], replaced=[]),
    "blake2": dict(reference_lines=386, cpython_lines=379, removed=[[147, 153]], replaced=[[343, 336]]),
}


def _check_lines(key, reference, cpython):
    spec = DELTAS[key]
    before, after = reference.splitlines(keepends=True), cpython.splitlines(keepends=True)
    require((len(before), len(after)) == (spec["reference_lines"], spec["cpython_lines"]),
            f"{key} 비교 원문의 행 수가 다릅니다.")
    for source, target in spec["replaced"]:
        require(before[source - 1] != after[target - 1], f"{key} 변경 행을 확인하세요.")
        before[source - 1] = after[target - 1]
    for start, end in reversed(spec["removed"]):
        del before[start - 1:end]
    require(b"".join(before) == cpython, f"{key}의 기록 이외의 차이가 있습니다.")


def _refresh():
    # The shared reader checks Python version, vendor refresh revision, libb2 PR
    # and leading notices. Reread only mismatched pairs for exact line changes.
    origin._refresh_sources()
    for key in DELTAS:
        upstream = origin._SOURCES["ref_" + key]
        shipped = origin._SOURCES[key]
        if upstream[1] == shipped[1]:
            raw = evidence.upstream.lab._fetch(shipped[0])
            require(digest(raw) == shipped[1], f"{key} 원문이 다릅니다.")
            _check_lines(key, raw, raw)
        else:
            before, after = (evidence.upstream.lab._fetch(url) for url, _ in (upstream, shipped))
            require((digest(before), digest(after)) == (upstream[1], shipped[1]), f"{key} 원문이 다릅니다.")
            _check_lines(key, before, after)


def _faculty(folder):
    packed = origin._read(folder / faculty.POINTS_DISTRIBUTION, FACULTY_PIN, 25 << 20)
    with ZipFile(BytesIO(packed)) as archive:
        pages = {name: archive.read(name) for name in (faculty.PRACTICE, *faculty.PINS, "Browser-Notices.zip")}
    for name, raw in pages.items():
        origin._read(folder / "faculty" / name, digest(raw), 20 << 20)
    rebuilt = faculty.review(pages, review_points=True)
    require(rebuilt == pages["Browser-Notices.zip"], "실습 화면의 고지 자료를 확인하세요.")
    with ZipFile(BytesIO(rebuilt)) as notices:
        return json.loads(notices.read("inventory.json"))


def _servers(folder, inventory, report):
    for edition, pin in SERVERS.items():
        raw = origin._read(folder / "server" / f"{edition}.tar.gz", pin, 10 << 20)
        record = report["server"][edition]
        source, items, assets = evidence.opening._browser(raw, edition)
        notices, texts = browser.notice_files(items)
        require(source == record["browser"] and record["sha256"] == pin and notices == inventory["notices"]
                and assets == inventory["components"] == report["components"], f"{edition} 실습 자료가 다릅니다.")
        locks = evidence.opening._locks(raw, edition)
        require({k: digest(v) for k, v in locks.items()} == record["locks"], f"{edition} 의존성 지문이 다릅니다.")
    # Both pinned server pages have the same runtime and notices as the
    # three local screens. Read the common WASM from the actual classroom ZIP.
    student = browser.kit._read(folder / "faculty" / faculty.STUDENT, 8 << 20)
    require(digest(student) == faculty.PINS[faculty.STUDENT] == report["student"], "학생용 ZIP을 확인하세요.")
    data = browser.block(faculty._student(student), "data")
    tree = evidence.upstream.lab._embedded(data)
    require(tree == inventory["upstream"]["tree_sha256"] == report["runtime_tree"], "실행 자료 지문이 다릅니다.")
    wasm = b64decode(data["assets"]["pyodide.asm.wasm"], validate=True)
    return tree, wasm, {n["key"]: n for n in notices}, texts


def inspect(folder, reference):
    report = json.loads(origin._read(folder / "runtime-comparison.json", REPORT_PIN, 16 << 10))
    inventory = _faculty(folder)
    require(inventory["release"] == report["release"] == RELEASE and report["faculty"] == FACULTY_PIN
            and report["editor"] == faculty.POINTS_EDITOR and report["notice_count"] == len(inventory["notices"])
            and report["unconfirmed"] == sorted(evidence.SELECTED.values()), "배포판과 검토 대상이 다릅니다.")
    tree, wasm, notices, texts = _servers(folder, inventory, report)
    prior, _ = evidence._compare(reference, tree, wasm, notices)
    rows = {}
    for key in report["unconfirmed"]:
        notice = notices[key]
        summary, remaining, _ = evidence._describe(key, prior)
        row = dict(notice_sha256=notice["sha256"], name=notice["title"], summary=summary,
                   remaining=remaining, independent_version=None)
        if key in DELTAS:
            leading = origin._copyright(texts[notice["path"]])
            require(notice["supplemental"] and digest(leading) == origin._COPYRIGHT[key],
                    f"{key} 배포 고지의 머리말을 확인하세요.")
            row.update(copyright_sha256=digest(leading), wasm_marker=evidence.MARKERS[key],
                       source_diff=DELTAS[key])
        rows[key] = row
    return dict(schema="autograde.classroom-runtime-sources.v1", release=RELEASE,
                scope="실습 화면 3개와 서버 설치본 2개의 브라우저 Python 자료 및 고지에 한정합니다.",
                faculty_sha256=FACULTY_PIN, server_sha256=SERVERS, runtime_comparison_sha256=REPORT_PIN,
                pages=inventory["pages"], notices_sha256=inventory["notices_sha256"],
                runtime_tree_sha256=tree, pyodide_files=prior["files"], sources_review_sha256=evidence.SOURCE_SHA256,
                source_trees_sha256=origin.TREES, sdk=prior["sdk"], pyodide=prior["pyodide"],
                verified_compiler_paths=prior["compiler_rt"]["matching_wasm_paths"],
                cpython_sources={k: dict(url=url, sha256=pin) for k, (url, pin) in origin._SOURCES.items()},
                libb2_pull=origin._PR, libb2_merge=origin._MERGE,
                diff_format="원본 행은 1부터 세며 삭제는 양 끝 포함, 변경은 원본 행과 CPython 행 순입니다.",
                pending=rows, independent_binary_versions_confirmed=False,
                publisher_verified=False, license_review_complete=False, production_approved=False)


def run(folder: Path, reference: Path, path: Path, *, collect=False):
    path = browser.kit.regular_path(path)
    require(not any(path.is_relative_to(browser.kit.regular_path(d)) for d in (folder, reference)),
            "결과 파일은 배포 및 원본 검토 폴더 밖에 두세요.")
    if collect:
        require(not path.exists() and path.parent.is_dir(), "새 결과 파일의 경로를 지정하세요.")
    result = inspect(folder, reference)
    payload = (json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    if collect:
        _refresh()
        with path.open("xb") as target:
            target.write(payload)
    else:
        require(browser.kit._read(path, 64 << 10) == payload, "기존 대조 기록과 결과가 다릅니다.")
    return digest(payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release-dir", required=True, type=Path)
    parser.add_argument("--reference", type=Path, required=True, help="R10.49.17 components root")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--collect", type=Path, help="check public sources online, create new JSON")
    mode.add_argument("--verify", type=Path, help="compare existing JSON and package bytes offline")
    args = parser.parse_args()
    try:
        pin = run(args.release_dir, args.reference, args.collect or args.verify, collect=args.collect is not None)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(("공개 원문 대조" if args.collect else "기존 기록 오프라인 대조") + f" 완료 · SHA-256 {pin}")
    print("독립 빌드 출처 6건과 재배포 검토는 별도 확인이 필요합니다.")
