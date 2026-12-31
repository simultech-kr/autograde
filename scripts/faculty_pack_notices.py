"""Recheck the three browser runtimes in the faculty evaluation pack, offline.

The pack builder verifies the generated rehearsal shell. This check reads the
runtime embedded in the actual shell. It never executes a page or lesson.
"""
from io import BytesIO
import json
import re
from zipfile import BadZipFile, ZipFile

from . import build_faculty_start as hub
from . import faculty_browser_evidence as browser

RELEASE = "R10.49.25"
DISTRIBUTION = f"Autograde-Python-Faculty-{RELEASE}.zip"
POINTS_RELEASE = "R10.49.27"
POINTS_DISTRIBUTION = f"Autograde-Python-Faculty-{POINTS_RELEASE}.zip"
GUIDED_RELEASE = "R10.49.28.1"
GUIDED_DISTRIBUTION = f"Autograde-Python-Professor-{GUIDED_RELEASE}.zip"
WORKSHOP_RELEASE = "R10.49.28.2"
WORKSHOP_EDITOR = "d036be1b990129e586e924874b9a2ba1d9588847e3e2f0378268c280393be497"
DELIVERY_EDITOR = "d2edb1000c80d7c9e7b0f5ca109f7dbee7e1eb7ac99b550efcc8590aefa4b43c"
POINTS_EDITOR = "705e8b818d8541c2a4399636d81049d145a91584a41c62839cece5e60eb5691d"
PRACTICE = "practice.html"
EDITOR = "MAKE-LESSON.html"
STUDENT = "bicycle-120/student/Autograde-Python-Lab.zip"
INSTRUCTOR = "bicycle-120/instructor-only/Autograde-Instructor-Python.zip"
LAB = browser.review.PAGE
PINS = {EDITOR: hub.LESSON["python-tests/" + EDITOR], STUDENT: hub.LESSON[STUDENT], INSTRUCTOR: hub.LESSON[INSTRUCTOR]}
portal = browser.portal


def _student(raw):
    with ZipFile(BytesIO(raw)) as archive:
        portal.require(archive.namelist() == [LAB] and 0 < archive.getinfo(LAB).file_size <= 20 << 20,
                       "학생 연습 ZIP에는 검토한 실습 화면 한 개만 있어야 합니다.")
        return archive.read(LAB)


def _rehearsal(raw):
    # The toolbar and JS also refer to an element named "notices". Count
    # data tags instead. The underlying block reader rejects duplicate keys.
    portal.require(type(raw) is bytes and 0 < len(raw) <= 20 << 20, "교수자 실습 화면을 확인하세요.")
    tags = re.findall(rb"<script(?=\s)[^>]*>", raw, re.I)
    portal.require(tags == [b'<script type="application/json" id="runtime">'],
                   "실습 화면에는 실행 자료 블록 한 개만 있어야 합니다.")
    return browser.review._page(raw, "runtime")


def review(pages: dict[str, bytes], *, review_points=False, guided=False, workshop=False, delivery=False) -> bytes:
    """Produce Browser-Notices.zip from current bytes, independent of prior inventories."""
    portal.require(not guided or review_points, "단계별 시연에는 배점 검사를 지원하는 편집기가 필요합니다.")
    release, distribution = (POINTS_RELEASE, POINTS_DISTRIBUTION) if review_points else (RELEASE, DISTRIBUTION)
    portal.require(not workshop or guided, "내 과제 리허설은 단계별 시연 자료와 함께 제공합니다.")
    portal.require(not delivery or workshop, "저장한 ZIP 대조에는 내 과제 리허설이 필요합니다.")
    if delivery:
        release = "R10.49.29.1"
        distribution = f"Autograde-Python-Visit-{release}.zip"
    elif workshop:
        release, distribution = WORKSHOP_RELEASE, f"Autograde-Python-Professor-{WORKSHOP_RELEASE}.zip"
    elif guided:
        release, distribution = GUIDED_RELEASE, GUIDED_DISTRIBUTION
    prefix = "professor/lab/" if delivery else "lab/" if guided else ""
    pins = {**PINS, EDITOR: POINTS_EDITOR} if review_points else PINS
    if workshop:
        pins = {**pins, EDITOR: DELIVERY_EDITOR if delivery else WORKSHOP_EDITOR}
    for name, pin in pins.items():
        raw = pages.get(name)
        portal.require(type(raw) is bytes and 0 < len(raw) <= 20 << 20 and portal.digest(raw) == pin,
                       f"검토한 파일과 일치하지 않습니다. {name}")
    try:
        student = _student(pages[STUDENT])
    except BadZipFile as exc:
        raise ValueError("학생 연습 ZIP을 읽을 수 없습니다.") from exc

    checked = _rehearsal(pages.get(PRACTICE))
    portal.require(checked == browser._inspect(pages[EDITOR], "runtime") == browser._inspect(student, "data"),
                   "실습 화면, 교수자 편집기, 학생 연습 화면의 실행 자료와 고지가 일치하지 않습니다.")
    items, components, tree = checked
    notices, files = portal.notice_files(items)
    portal.require(len(files) == len(notices) == 14 and len(components) == 5, "실행 자료 5개와 고지 14건을 확인하세요.")
    source, pin = browser.lineage.lab.REFS["npm"]
    portal.require(source == portal.BROWSER["PACKAGE_URL"], "Pyodide 원본 경로를 확인하세요.")
    screens = ((PRACTICE, pages[PRACTICE]), (EDITOR, pages[EDITOR]), (f"{STUDENT}!/{LAB}", student))
    report = dict(
        schema="autograde.faculty-browser-evidence.v1", release=release, distribution=distribution,
        scope="교수자 실습과 편집기, 학생 연습 화면의 브라우저 Python 실행 자료와 고지만 대조했습니다. "
              "과제 코드, 서버, IDE, 채점기 및 새로 생성한 자료는 제외합니다.",
        pages=[dict(location=prefix + path, bytes=len(data), page_sha256=portal.digest(data),
                    notices=len(notices), notices_sha256=portal.FULL_DIGEST) for path, data in screens],
        archives=[dict(location=prefix + name, role=role, bytes=len(pages[name]), sha256=PINS[name], runtime=runtime)
                  for name, role, runtime in ((STUDENT, "student", True), (INSTRUCTOR, "instructor", False))],
        python=portal.BROWSER["PYTHON"], pyodide=portal.BROWSER["VERSION"],
        components=components, notices=notices, notices_sha256=portal.FULL_DIGEST,
        upstream=dict(url=source, sha256=pin, sha512=portal.BROWSER["SHA512"],
                      files=browser.lineage.lab.FILES, tree_sha256=tree, fetched=False),
        comparison="세 화면에서 실행 자료 5개와 고지 14건이 일치합니다. 교수자용 과제 ZIP은 파일 지문만 확인했습니다.",
        source_references=browser._references(notices),
        version_scope="비교용 원본의 버전입니다. 포함된 이식본과 수정본의 독립 버전은 미확인입니다.",
        runtime_match=True, independent_binary_versions_confirmed=False, full_sbom=False,
        status="pending", publisher_verified=False, license_review_complete=False, production_approved=False,
    )
    files["inventory.json"] = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    return portal.notice_bundle(files)
