"""Build a deterministic offline distribution review for one teaching handoff.

Only reads named public release artifacts and their pinned dependency archives.
Never opens a live installation, imports distributed code, or contacts a registry.
"""
from __future__ import annotations

import argparse
from collections import Counter
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from scripts import build_python_handoff as handoff
    from scripts import inspect_teaching_runtime as teaching
    from scripts import institution_browser_review as browser
    from scripts import institution_grader_review as graders
    from scripts import institution_inventory as inventory
    from scripts import institution_packages as packages
    from scripts import prepare_offline_classroom as offline
    from scripts.institution_packages import digest, require
    from scripts.mac_trial_lab_evidence import SOURCES
finally:
    sys.path.pop(0)


RELEASE = "R10.49.11"
MANIFEST = "a0e398ca79718ecc0f5cb8cfa8f26dcc1c7e3f712e842135e585355b926b553d"
SUPPORT = {"vendor": "Autograde-Pip-Vendor-Review.zip", "npm": "Autograde-Npm-Origins.zip",
           "next": "Autograde-Next-Origins.zip"}


def _browser(index, folder):
    review, texts = teaching.inspect(folder, RELEASE)
    _add_browser(index, review, texts)


def _add_browser(index, review, texts):
    records = {item["key"]: item for item in review["notices"]}
    require(len(records) == 14, "브라우저 고지 원문 수가 다릅니다.")
    rows, originals = [], {}
    for key, item in records.items():
        path = item["path"]
        data = texts[path]
        require(digest(data) == item["sha256"], "브라우저 고지 지문이 다릅니다.")
        originals[path] = data
        if key == "cpython-notices":
            continue  # Additional text, not another copy of CPython.
        title = item["title"]
        match = re.fullmatch(r"(.+) (\d+\.\d+\.\d+)", title)
        name, version = match.groups() if match else (title, "")
        paths = [path]
        if key == "cpython":
            paths.append(records["cpython-notices"]["path"])
        if key == "hacl":
            # "HACL* · CPython 3.12.7" identifies the consumer, not a HACL* release.
            name, version = "HACL*", ""
        if key == "cpython-blake2":
            name, version = "CPython _blake2", review["python"]
        note = "브라우저 실습에 포함된 고지 · " + title
        if title in SOURCES:
            _, _, description = SOURCES[title]
            note += " · " + description
        rows.append(dict(group="browser", name=name, version=version, notices=paths,
                         note=note, origin=item["source"], evidence=digest(data)))
    index.add("브라우저 실습", rows, originals)


def _supplements(folder):
    if not folder:
        return {}, {}, {}, None
    from scripts import institution_next_sources, institution_npm_origins
    sources = {key: folder / name for key, name in SUPPORT.items()}
    hashes = {path.name: digest(offline.local(path, 8 << 20)) for path in sources.values()}
    return (hashes, institution_npm_origins.collect(sources["npm"]),
            institution_next_sources.collect(sources["next"]), sources["vendor"])


def collect(folder, dependencies, supplements=None):
    require(handoff.RELEASE == RELEASE and handoff.handoff(check=folder) == MANIFEST,
            "검토 대상과 일치하는 전체 Python 전달 폴더를 선택하세요.")
    raw = teaching._read(folder, "institution", RELEASE)
    return _inventory(RELEASE, MANIFEST, raw, dependencies, supplements, browser.collect(folder),
                      lambda index: _browser(index, folder))


def _inventory(release, manifest, raw, dependencies, supplements, locations, add_browser):
    hashes, origins, nested, pip = _supplements(supplements)
    index = inventory.Index(npm=origins, nested=nested)
    add_browser(index)
    with ZipFile(BytesIO(raw)) as server:
        transfer = packages.collect(server, release, dependencies, index.add)
        for arch in ("amd64", "arm64"):
            payload = server.read(f"{arch}/Autograde-Python-Grader-linux-{arch}.pyz")
            rows, texts = graders.collect(payload, arch, vendor_archive=pip)
            index.add(f"Linux 채점기 · {arch}", rows, texts)
    components = index.components()
    report = dict(schema="autograde.institution-review.v1", release=release, sha256sums=manifest,
                  institution_sha256=digest(raw), dependency_archives=transfer, supplements=hashes,
                  components=components, browser=locations,
                  originals={k: digest(v) for k, v in sorted(index.texts.items())},
                  production_approved=False, license_review_complete=False, publisher_verified=False,
                  summary=dict(groups=dict(Counter(c["group"] for c in components)),
                               rows=len(components), originals=len(index.texts),
                               missing_text=sum(not c["notices"] for c in components),
                               missing_version=sum(not c["version"] for c in components),
                               issues=sum(bool(c["issues"]) for c in components)),
                  exclusions=["Host OS and system tools", "IDEs", "Customer additions", "Installed tree",
                              "Full native and transitive dependency graph", "Legal review"])
    return report, index.texts


def feedback_files(folder, dependencies, supplements, babel, provenance, *, release="R10.49.15"):
    from scripts import institution_babel_addendum as addendum, institution_feedback_release as current
    from scripts import institution_browser_provenance
    require(supplements is not None and babel is not None and provenance is not None,
            "이 판의 보충 자료, Babel 입력 근거와 브라우저 소스 대조 기록을 지정하세요.")
    entries, zips = current.verify(folder, release=release)
    locations, teaching_report, notices = current.browser.collect(folder, release=release)
    installer = current.browser.INSTALLER.replace(current.RELEASE, release)
    instructor = current.browser.DEMO.replace(current.RELEASE, release)
    raw = current.source(folder, entries, installer)
    demo = current.source(folder, entries, instructor)
    student = current.source(folder, entries, current.browser.STUDENT)
    zips[instructor]["offset"] = current.student_range(demo, student)
    report, texts = _inventory(release, current.manifest_pin(release), raw, dependencies, supplements,
                               locations, lambda index: _add_browser(index, teaching_report, notices))
    summary, extra = addendum.collect(babel, dependencies)
    require(summary["dependency_archives"] == report["dependency_archives"], "Babel 근거와 설치판이 다릅니다.")
    row, = (c for c in report["components"] if c["group"] == "npm-nested" and c["name"] == "babel-packages")
    row["note"] = ("Next.js 내장 · 직접 입력 17개와 전이 입력 112개를 별첨에서 대조했습니다. "
                   "번들 자체의 독립 버전과 외부 참조는 추가 확인이 필요합니다.")
    comparison, browser_files = institution_browser_provenance.collect(folder, provenance, release=release)
    require(comparison["student_sha256"] == entries[current.browser.STUDENT]
            and comparison["release"] == release, "실습 원본 대조 기록이 다릅니다.")
    report.update(babel=summary, delivery=zips, browser_provenance=comparison)
    files = inventory.files(report, texts)
    return report, current.finalize(report, files, zips, extra, browser_files)


def publish(files, *, output=None, check=None):
    require((output is None) != (check is None), "새 출력 경로 또는 검증할 폴더를 하나만 지정하세요.")
    delivery = teaching.portal.delivery
    if check is not None:
        delivery._check_tree(check.absolute(), files)
    else:
        dest = output.absolute()
        require(not os.path.lexists(dest) and dest.parent.resolve(strict=True) == dest.parent,
                "이미 있는 경로와 심볼릭 링크를 피하고 새 출력 폴더를 지정하세요.")
        with TemporaryDirectory(dir=dest.parent) as tmp:
            stage = Path(tmp) / "package"
            delivery._publish_tree(stage, files)
            delivery._check_tree(stage, files)
            require(not os.path.lexists(dest), "새 폴더 이름을 지정하세요.")
            stage.rename(dest)
    return digest(files["SHA256SUMS"])


def bundle_files(report, files, sources):
    """Allowlist verified originals, never the contents of an input directory."""
    pins = report["supplements"]
    require(sources is not None and set(pins) == set(SUPPORT.values()),
            "검토 묶음에는 보충 자료 세 가지가 모두 필요합니다.")
    result = dict(files)
    for name in SUPPORT.values():
        raw = offline.local(sources / name, 8 << 20)
        require(digest(raw) == pins[name], "검토 중 보충 자료가 변경됐습니다.")
        result["sources/" + name] = raw
    guide_name = {"R10.49.15": "python-institution-review-15.md",
                  "R10.49.16": "python-institution-review-16.md",
                  "R10.49.17": "python-institution-review-17.md"}.get(report.get("release"), "python-institution-review.md")
    guide = Path(__file__).resolve().parents[1] / "docs/operations" / guide_name
    result["README.md"] = guide.read_bytes()
    del result["SHA256SUMS"]
    result["SHA256SUMS"] = handoff.checksums(result)
    return result


def bundle_archive(files, *, output=None, check=None):
    """Produce a single transferable ZIP or compare it with an independent rebuild."""
    require((output is None) != (check is None), "ZIP 파일 하나를 지정하세요.")
    raw = teaching.portal.delivery._pack_preview(files)
    if check is not None:
        require(offline.local(check.absolute(), len(raw)) == raw, "검토 ZIP이 재생성한 결과와 다릅니다.")
    else:
        dest = output.absolute()
        require(not os.path.lexists(dest) and dest.parent.resolve(strict=True) == dest.parent,
                "새 ZIP 파일 경로를 지정하세요.")
        with TemporaryDirectory(dir=dest.parent) as tmp:
            stage = Path(tmp) / "review.zip"
            stage.write_bytes(raw)
            stage.chmod(0o600)
            os.link(stage, dest)
    return digest(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--handoff", type=Path, required=True)
    parser.add_argument("--offline", type=Path, required=True, help="Four standard/google × macos-arm64/ubuntu-amd64 ZIPs")
    parser.add_argument("--supplements", type=Path, help="Pinned pip, npm and Next.js supplementary archives")
    parser.add_argument("--release", choices=(RELEASE, "R10.49.15", "R10.49.16", "R10.49.17"), default=RELEASE)
    parser.add_argument("--babel", type=Path, help="Verified Next.js Babel inputs for the selected feedback handoff")
    parser.add_argument("--browser-sources", type=Path, help="Archived browser source trees and their reference report")
    parser.add_argument("--bundle", action="store_true",
                        help="Include guide and sources. Use a .zip path for an archive, otherwise a directory.")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path)
    action.add_argument("--check", type=Path)
    args = parser.parse_args()
    try:
        if args.output:
            for name in ("handoff", "offline", "supplements", "babel", "browser_sources"):
                path = getattr(args, name)
                if path:
                    require(not args.output.resolve().is_relative_to(path.resolve()),
                            "출력 폴더는 전달본과 근거 자료의 바깥에 지정하세요.")
        sources = args.supplements.absolute() if args.supplements else None
        if args.release == RELEASE:
            require(args.babel is None and args.browser_sources is None,
                    "기존 판에는 별도 Babel·브라우저 자료를 적용할 수 없습니다.")
            report, texts = collect(args.handoff.absolute(), args.offline.absolute(), sources)
            files = inventory.files(report, texts)
        else:
            require(args.bundle and args.babel is not None and sources is not None and args.browser_sources is not None,
                    f"{args.release}에는 --bundle, --supplements, --babel, --browser-sources가 필요합니다.")
            report, files = feedback_files(args.handoff.absolute(), args.offline.absolute(), sources,
                                           args.babel.absolute(), args.browser_sources.absolute(), release=args.release)
        if args.bundle:
            files = bundle_files(report, files, args.supplements)
        zipped = (args.check or args.output).suffix.lower() == ".zip"
        require(not zipped or args.bundle, "ZIP 파일을 만들거나 검증하려면 --bundle을 지정하세요.")
        result = (bundle_archive if zipped else publish)(files, output=args.output, check=args.check)
        print(json.dumps(dict(report["summary"], release=report["release"], sha256sums=digest(files["SHA256SUMS"]),
                              archive_sha256=result if zipped else None,
                              supplements=bool(args.supplements), production_approved=False)))
    except (ValueError, BadZipFile, offline.Stop, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
