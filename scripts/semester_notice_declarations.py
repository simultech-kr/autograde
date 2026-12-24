"""Factual declaration evidence for the pinned IDE. Do not edit or reclassify the original SBOM."""
from __future__ import annotations

from hashlib import sha256
import json
import plistlib

from instructor_release_report import require
from semester_notice_registry import reference


RES = "Contents/Resources/"
APP = RES + "editor/app/"
META = RES + "autograde/"
PROFILE = APP + "extensions/autograde-ide-profile/package.json"
EXTENSION = APP + "extensions/autograde/package.json"
PRODUCT = {"autograde-extension", "autograde-ide", PROFILE, EXTENSION}
LEGACY = {"buildcheck", "cpu-features", "ssh2"}
UPSTREAM = "2d0b7506a36c1d6db9a466440131a8e01eab2289"


def _product(row, read):
    ref = row["location"]
    info = json.loads(read("ide", META + "bundle.json"))
    cdx = read("ide", META + "sbom.cdx.json")
    require(read("review", "notices/ides/macos-native.cdx.json") == cdx
            and info["upstreamCommit"] == UPSTREAM and info["distribution"] == "macos-shared-lab-pilot",
            "IDE 구성과 검토 명세를 대조하세요.")
    bom = json.loads(cdx)
    key = "package:" + ref if ref.startswith(APP) else ref
    item, = [r for r in bom["components"] if r.get("bom-ref") == key]
    require((item["name"], item["version"]) == (row["name"], row["version"]), "구성요소 이름이 다릅니다.")
    if ref == "code-oss":
        package = json.loads(read("ide", APP + "package.json"))
        require((package["name"], package["version"], package["license"]) == ("code-oss-dev", row["version"], "MIT")
                and {"name": "autograde:upstream-commit", "value": UPSTREAM} in item["properties"]
                and [p for p, _ in row["links"]] == [APP + "LICENSE.txt", APP + "ThirdPartyNotices.txt"],
                "Code-OSS 원본과 설치 정보가 다릅니다.")
        for path, notice in row["links"]:
            require(read("ide", path) == read("review", notice), "Code-OSS 고지 파일이 다릅니다.")
        return ("루트 선언", "구성 명세의 요약 항목에는 선언이 없지만 설치본의 package.json에 MIT가 있습니다. "
                "LICENSE.txt와 ThirdPartyNotices.txt가 검토본과 각각 일치합니다.",
                "원본 고지와 제품 변경분의 표시를 별도로 확인하세요. 제3자 구성요소는 각 항목에서 검토하세요.")
    if ref == "autograde-ide":
        plist = plistlib.loads(read("ide", "Contents/Info.plist"))
        require(info["version"] == item["version"] and not item.get("licenses")
                and plist["LSMinimumSystemVersion"] == info["minimumMacOS"] == "13.5",
                "제품과 실행 환경을 확인하세요.")
        return ("제품 조건", "자체 Mac IDE의 구성 명세에 제품 라이선스가 없습니다. "
                "이 시험판의 IDE는 macOS 13.5 이상이 필요합니다.",
                "제품 이용 조건과 제3자 고지 제공 위치를 확정하세요. 교수자 앱의 최소 버전 13.0과 구분하세요.")
    profile = ref == PROFILE
    location = PROFILE if profile else EXTENSION
    manifest = read("ide", location)
    package = json.loads(manifest)
    require(package["name"] == ("autograde-ide-profile" if profile else "autograde-vscode")
            and package["publisher"] == "autograde" and package["license"] == "UNLICENSED"
            and package["private"] is True and package["version"] == row["version"]
            and location.split("/")[-2] in info["approvedBuiltins"]
            and (profile or package["version"] == info["extensionVersion"]),
            "내장 확장 선언과 IDE 버전이 다릅니다.")
    if ref == location:
        require({"alg": "SHA-256", "content": sha256(manifest).hexdigest()} in item["hashes"],
                "내장 확장 매니페스트 해시가 다릅니다.")
    detail = ("교수자 관리 정책을 담은 내장 프로필입니다." if profile else
              "Autograde extension 요약과 autograde-vscode 설치 행은 같은 확장을 가리킵니다.")
    return ("제품 조건", detail + " 매니페스트에는 private과 UNLICENSED가 표시됩니다.",
            "소유 권한과 기관 배포 조건을 확인하고 제품 계약의 허용 범위에 반영하세요.")


def _package(row, read):
    path = row["location"]
    name = row["name"]
    raw = read("ide", path)
    package = json.loads(raw)
    require((package["name"], package["version"]) == (name, row["version"]) and not package.get("license")
            and row["label"] == "NOASSERTION", "패키지 선언을 다시 확인하세요.")
    root = path.removesuffix("package.json")
    (notice, target), = row["links"]
    doc = read("review", target)
    if name == "keytar":
        checks = json.loads(read("review", "notices/ide-sources/origins.json"))
        previous = checks["supplemental"]["package:" + path]
        code = read("ide", root + "index.js")
        require(root == APP + "extensions/microsoft-authentication/packageMocks/keytar/"
                and previous["kind"] == "mock" and previous["matched"] == previous["installed"] == 2
                and checks["upstream_commit"] == UPSTREAM and package["main"] == "index.js"
                and b"Licensed under the MIT License" in code
                and read("ide", APP + "LICENSE.txt").replace(b"\r\n", b"\n") == doc,
                "대체 모듈 또는 Code-OSS의 고지문을 확인하세요.")
        for filename, data in (("index.js", code), ("package.json", raw)):
            require(sha256(data).hexdigest() == previous["files"][filename]["source_sha256"],
                    "대체 모듈의 소스가 다릅니다.")
        return ("대체 모듈", "Microsoft 인증 확장의 packageMocks에 있는 대체 모듈입니다. "
                "두 파일은 Code-OSS 원본 대조 기록과 일치하고 index.js가 프로젝트 루트 MIT 고지문을 지정합니다.",
                "이 설치 경로의 고지를 Code-OSS에 연결하세요. 다른 경로의 keytar 패키지에 일괄 적용하지 마세요.")
    require(name in LEGACY | {"khroma"} and notice in (root + "LICENSE", root + "license")
            and read("ide", notice) == doc and b"Permission is hereby granted" in doc
            and b"THE SOFTWARE IS PROVIDED" in doc.upper(), "설치 위치의 고지문을 다시 확인하세요.")
    if name == "khroma":
        require(doc.startswith(b"The MIT License (MIT)") and b"Fabio Spampinato" in doc, "khroma 고지문이 다릅니다.")
        return ("동봉 원문", "매니페스트의 license 필드는 비어 있습니다. 설치 경로의 소문자 license 파일이 "
                "MIT를 명시하며 검토 원문과 일치합니다.", "각 설치 경로에 원 저작자와 동봉 원문을 연결해 표시하세요.")
    require([v["type"] for v in package["licenses"]] == ["MIT"] and b"Brian White" in doc,
            "이전 형식의 선언과 저작자 표시를 확인하세요.")
    return ("이전 형식 선언", "단일 license 필드는 없고 licenses 배열에 MIT가 있습니다. "
            "패키지의 LICENSE 파일과 검토 원문이 일치합니다.",
            "다음 명세 생성 시 이전 형식의 선언도 기록하세요. 하위 구성요소는 별도로 확인하세요.")


def assess(report, read_ide, read_review):
    rows = []
    for row in report["rows"]:
        if row["attention"] != ["선언 확인"]:
            continue
        evidence = []

        def read(source, path):
            data = (read_ide if source == "ide" else read_review)(path)
            evidence.append(reference(source, path, data))
            return data

        path = row["location"]
        check = _product if path in PRODUCT | {"code-oss"} else _package
        category, finding, action = check(row, read)
        rows.append(dict(name=row["name"] + " " + row["version"], location=path, category=category,
                         finding=finding, action=action, evidence=evidence))
    require(len(rows) == 11, "선언 검토 대상이 다릅니다.")
    return rows
