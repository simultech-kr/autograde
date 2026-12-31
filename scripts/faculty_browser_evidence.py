"""Build a reproducible notice ZIP from the finished offline teaching pages.

Only the reviewed browser runtime is in scope. No scripts from the input are run,
and no lesson, solution, student shell, or other page is copied into the report.
"""
from __future__ import annotations

import json
import re

from . import inspect_teaching_runtime as review

portal = review.portal
lineage = review.lineage
PAGES = (("practice.html", "data"), ("MAKE-LESSON.html", "runtime"))
RELEASE = "R10.49.21-r2"


def _inspect(page: bytes, marker: str):
    portal.require(type(page) is bytes and 0 < len(page) <= 20 << 20, "실습과 출제 화면을 모두 확인하세요.")
    # The editor also contains a string that *builds* a new student's script
    # tag from fragments. Count only complete data tags in the supplied page.
    tags = re.findall(rb"<script(?=\s)[^>]*>", page, re.I)
    expected = f'<script type="application/json" id="{marker}">'.encode()
    portal.require(tags == [expected] and page.count(b'"notices"') == 1,
                   "화면마다 실행 자료와 고지 목록이 각각 하나씩 필요합니다.")
    # Checks both versions, hashes of all five components, all 14 notices
    # and the two original npm JS byte ranges inside the combined worker.
    return review._page(page, marker)


def _references(notices):
    # Keep source comparisons separate from versions of binaries on the device.
    sources = {}
    for name, (version, _, _) in lineage.lab.SOURCES.items():
        extra = ("before", "after", "added", "stack") if name == "Stackframe" else ("tags", "deps")
        sources[name] = dict(reference_version=version or "1.3.4", version_confirmed=False,
                             references=lineage._references(name, *extra))
    for record in notices:
        if record["key"] in {"hacl", "karamel", "blake2"}:
            sources[record["title"]] = dict(reference_version=None, version_confirmed=False,
                                            parent="CPython " + portal.BROWSER["PYTHON"],
                                            source=record["source"])
    return sources


def evidence(pages: dict[str, bytes], *, release: str = RELEASE) -> bytes:
    """Inspect both designated pages and export only verified notice texts and metadata."""
    portal.require(release in (RELEASE, "R10.49.22", "R10.49.22-r2"), "시연본 버전을 확인하세요.")
    return _bundle(pages, PAGES, release, f"Autograde-Python-Portable-{release}.zip", "두 HTML")


def studio_evidence(page: bytes) -> bytes:
    """The companion ZIP contains the instructor editor alone. Never claim the historic practice page."""
    return _bundle({"MAKE-LESSON.html": page}, (("MAKE-LESSON.html", "runtime"),),
                   "studio-batch-1", "Autograde-Python-Studio.zip", "교수자 편집기")


def _bundle(pages, entries, release, distribution, subject):
    records = []
    common = None
    for name, marker in entries:
        page = pages.get(name)
        checked = _inspect(page, marker)
        if common is None:
            common = checked
        portal.require(common == checked, "실습과 출제 화면의 실행 자료 또는 고지가 서로 다릅니다.")
        records.append(dict(location=name, page_sha256=portal.digest(page), bytes=len(page),
                            notices=len(checked[0]), notices_sha256=portal.FULL_DIGEST))

    items, components, tree = common
    notices, files = portal.notice_files(items)
    portal.require(len(files) == len(notices) == 14, "원문 14개의 파일명을 확인하세요.")
    source, archive_pin = lineage.lab.REFS["npm"]
    portal.require(source == portal.BROWSER["PACKAGE_URL"], "Pyodide 원본 경로를 확인하세요.")
    report = dict(
        schema="autograde.faculty-browser-evidence.v1", release=release,
        distribution=distribution,
        scope=f"{subject}의 브라우저 Python 실행 자료와 고지에 한정합니다. 서버, IDE, 채점기와 사용자 자료는 제외합니다.",
        python=portal.BROWSER["PYTHON"], pyodide=portal.BROWSER["VERSION"],
        pages=records, components=components, notices=notices, notices_sha256=portal.FULL_DIGEST,
        upstream=dict(url=source, sha256=archive_pin, sha512=portal.BROWSER["SHA512"],
                      files=lineage.lab.FILES, tree_sha256=tree, fetched=False),
        comparison="원본 JS 2개는 결합된 worker에서 대조합니다. 나머지 자료 3개는 두 목록에 공통입니다.",
        source_references=_references(notices),
        version_scope="비교용 원본과 상위 프로젝트의 버전입니다. 포함된 이식본과 수정본의 독립 버전은 미확인입니다.",
        runtime_match=True, independent_binary_versions_confirmed=False, full_sbom=False,
        publisher_verified=False, license_review_complete=False, production_approved=False,
    )
    files["inventory.json"] = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    return portal.notice_bundle(files)
