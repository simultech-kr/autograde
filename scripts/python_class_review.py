"""Offline checks shared by classroom assembly and the delivery review."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import runpy
from zipfile import ZipFile

from delivery_wheels import MIB, _members, _read
from python_class_browser_review import inspect_browser
from python_class_dependencies import inspect_dependencies, SERVER, TEACHER
from python_class_handoff import RELEASE
from python_class_native import inspect_native, WHEEL

ROOT = Path(__file__).resolve().parents[1]
WORKSHOP = ROOT / "examples/python-workshop"
CLASSROOM = runpy.run_path(str(WORKSHOP / "browser/build_class.py"))
TOPICS = CLASSROOM["TOPICS"]
PAGE = CLASSROOM["PAGE"]
HOME = CLASSROOM["NAME"] + "/"
LAB = HOME + "student/" + PAGE


def check_teacher(archive: ZipFile, cache: Path, *, pip_source=None, source_cache=None, fetch=False,
                  release=RELEASE):
    members = _members(archive)
    expected = {HOME + "START.html", LAB, *(TEACHER + name + ".command" for name in TOPICS)}
    observed = {name for name in members if not name.startswith(SERVER)}
    if (observed != expected or len(members) != len(archive.infolist())
            or archive.comment or any(m.comment or m.extra for m in members.values())):
        raise ValueError("교수자 ZIP 안의 파일과 경로를 확인하세요.")
    for name, info in members.items():
        expected_mode = 0o100700 if name.endswith(".command") else 0o100600
        if info.external_attr >> 16 != expected_mode:
            raise ValueError("교수자용 파일의 실행 권한이 다릅니다.")
    template = (WORKSHOP / "browser/Grade.command.in").read_text(encoding="utf-8")
    for topic in TOPICS:
        expected_entry = template.replace("@@TOPIC@@", topic.split("-")[1]).replace("@@TITLE@@", topic)
        if _read(archive, members[TEACHER + topic + ".command"], MIB) != expected_entry.encode():
            raise ValueError("교수자 실행 파일이 검토한 원본과 다릅니다.")
    # Only trusted, local release sources are imported. Distribution files remain opaque.
    from python_class_browser_review import exercises
    if _read(archive, members[HOME + "START.html"], MIB) != CLASSROOM["_guide"](exercises(), release=release):
        raise ValueError("교수자 안내 페이지가 검토한 원본과 다릅니다.")
    stock = _read(archive, members[LAB], 24 * MIB)
    browser, originals = inspect_browser(stock, cache)
    deps, evidence = inspect_dependencies(archive, pip_source)
    wheel = _read(archive, members[SERVER + "offline/" + WHEEL], 32 * MIB)
    native, extras = inspect_native(wheel, source_cache, fetch=fetch)
    if len(evidence) + len(originals) + len(extras) != len({*evidence, *originals, *extras}):
        raise ValueError("원문 파일 이름이 중복됩니다.")
    return dict(**deps, browser=browser, native=native), {**evidence, **originals, **extras}, stock


def _links(paths):
    return [[Path(path).stem, path] for path in paths]


def review_rows(inventory, evidence):
    """Search rows count notice locations, not unique software libraries."""
    rows = []

    def add(group, name, version, location, label, status, paths):
        rows.append(dict(group=group, name=name, version=version, location=location, label=label,
                         status=status, links=_links(paths)))

    browser = inventory["browser"]
    for item in browser["notices"]:
        label = browser["archive"]["declared"] if item["key"] == "pyodide" else "브라우저에 포함된 원문"
        add("학생 실습실", item["title"], "", item["source_url"], label, "동봉", [item["path"]])

    wheels = inventory["wheels"]["components"]
    for wheel in wheels:
        add("교수자 서버", wheel["name"], wheel["version"], wheel["path"], wheel["declared"],
            "자체 제품" if wheel["first_party"] else "동봉", wheel["notices"])
    parent, = (w for w in wheels if w["name"] == "cryptography")
    for row in inventory["native"]:
        code = "Rust" if row["ecosystem"] == "cargo" else "OpenSSL 소스"
        scope = {"excluded": "공급 목록 제외", "required": "공급자 필수 표시",
                 "unspecified": "공급자 범위 미지정"}[row["scope"]]
        label = f"{code} · {scope}"
        if row["declared"]:
            label += " · " + row["declared"]
        paths = row["notices"]
        status = "소스 원문" if paths else "원문 확인"
        if "workspace_path" in row:
            status, paths = "상위 원문", parent["notices"]
            label += " · 상위 패키지 원문 · 적용 범위 확인"
        add("서버 내장 명세", row["name"], row["version"], row.get("workspace_path", row["sbom"]),
            label, status, paths)

    grader = inventory["grader"]
    source = grader["inventory_path"]
    home = source.rsplit("/", 1)[0] + "/"
    image = json.loads(evidence[source])
    packages = {p["notice"]: p for p in image["debian_packages"]}
    for path, digest in sorted(image["notices"].items()):
        if sha256(evidence[home + path]).hexdigest() != digest:
            raise ValueError("채점기 원문이 명세와 다릅니다.")
        item = packages.get(path)
        name = item["name"] if item else Path(path).stem
        version = item["version"] if item else {"pip": image["pip_version"], "CPython": image["python_version"]}.get(name, "")
        label = "Debian 패키지" if item else "Debian 공통 원문" if "/common-licenses/" in path else "실행 환경"
        add("격리 채점기", name, version, path, label, "동봉", [home + path])
    supplement = inventory["pip_source"]
    lookup = {}
    if supplement:
        source = supplement["review_path"]
        home = source.rsplit("/", 1)[0] + "/"
        lookup = {(v["name"], v["version"]): [home + n["path"] for n in v["notices"]]
                  for v in json.loads(evidence[source])["vendors"]}
    for package in image["pip_vendored"]:
        name, version = package["name"], package["version"]
        paths = lookup[(name, version)] if supplement else []
        add("pip 내장", name, version, "pip/_vendor/vendor.txt", "pip " + grader["pip_version"],
            "소스 원문" if paths else "원문 확인", paths)
    indexed = {path for row in rows for _, path in row["links"]}
    if indexed != {n for n in evidence if n.endswith(".txt")}:
        raise ValueError("목록과 실제 원문 파일이 다릅니다.")
    return rows


def review(inventory, evidence, artifacts, *, release=RELEASE):
    return dict(schema="autograde.python-class-review.v1", release=release,
                production_approved=False, license_review_complete=False, artifacts=artifacts,
                rows=review_rows(inventory, evidence), **inventory,
                limits=[
                    "검토 대상은 Apple Silicon Mac 시연 ZIP과 학생용 실습 ZIP 5개입니다. 기관 서버, 별도 IDE와 사용자 PC에 설치한 프로그램은 포함하지 않습니다.",
                    "브라우저에서 실제 쓰는 실행 파일과 자료 5개를 대조했습니다. 잠금 파일의 패키지 이름은 설치 수에 합산하지 않습니다.",
                    "서버 내장 명세는 cryptography 공급자가 작성한 목록입니다. 공급 목록 제외 항목은 빌드 관련 검토용으로 표시하며 실행 환경에 포함됐다는 뜻이 아닙니다.",
                    "상위 원문은 소스 배포본의 작업 영역과 패키지 고지를 대조했습니다. 소스 원문은 별도 검토 자료이며 설치 ZIP에 추가되지 않습니다.",
                    "pip 내장 고지는 별도 소스 대조 자료에서 이번 arm64 이미지와 일치한 항목입니다. 실행 파일에 포함된 모든 구성요소의 검출을 보장하지 않습니다.",
                    "배포 전 원문별 적용 범위, 수정·재배포 조건, 소스 제공 범위와 서명을 검토하세요. 이 자료는 판매 승인을 부여하지 않습니다.",
                ])
