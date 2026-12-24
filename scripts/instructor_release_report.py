"""Authenticated inputs for one local Mac teaching trial, without reading classroom state."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import io
import json
from pathlib import Path
import re
from zipfile import ZipFile

import instructor_release_payload as mac
from python_class_cdx import cyclonedx


CLASS_REVIEW = "71b45685b198f457d4b4cb1cfc5cde06c1867c0c0b6434d37cb398034b5c12c5"
APP_CODE = "34fe08f283517e42a062d18a2fad335199842b1e9c6eca67e7bb34721bd0932b"
TESTS = {
    "live.json": "19922ce64be353a8b07569c01bb9f81703df90a8c3ac75eb61e3776acd5f90d2",
    "library.json": "f46a076f4a26da95a1f04680c51f3e0318e10a73eb76cd791dfe873d6ab644d0",
    "offline.json": "11a1bf47fa069066acde338426760477f180f814288c3c8ff8fc179ef63dc165",
}
IDE_LABELS = {"included": "동봉", "builtin": "상위 고지 후보", "supplemental": "별도 원문 후보",
              "own": "자체 제품", "unresolved": "미연결"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def encode(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def read_checked(path: Path, digest: str, size: int):
    require(path.is_file() and path.resolve() == path.absolute() and 0 < path.stat().st_size <= size,
            "검토 원본 파일과 크기를 확인하세요.")
    with path.open("rb") as stream:
        data = stream.read(size + 1)
    require(len(data) <= size and sha256(data).hexdigest() == digest, "검토 원본 해시가 다릅니다.")
    return data


def checked_tests(directory):
    files = {"verification/" + key: read_checked(directory / key, digest, 8192) for key, digest in TESTS.items()}
    live, library, offline = (json.loads(files["verification/" + key]) for key in TESTS)
    for report in live, library:
        require(report["approved_for_production"] is False and report["synthetic"] is True
                and report["cdhash"] == APP_CODE, "다른 앱의 시연 결과입니다.")
    require(library["courses"] == 3 and all(library[key] is True for key in (
        "draft_and_starter_restored", "private_new_ids", "browser_finish", "blocked_on_storage_failure",
        "retry_persisted", "temporary_home_removed")), "보관함 복구 시험이 완료되지 않았습니다.")
    require(live["supervised_seat"] and offline["ok"] and offline["offline"] and offline["guide"]
            and offline["lessons"].keys() == mac.STUDENT.keys(), "오프라인 시연 결과를 확인하세요.")
    scores = []
    for key, expected in (("01-studio", 80), ("02-signal", 60), ("03-route", 60), ("04-votes", 40)):
        result = live["topics"][key.split("-")[1]]
        lab = offline["lessons"][key]
        require(result["started"] and result["closed"] and result["claim_hidden"]
                and result["reopened"] and result["partial"] == expected and result["revised"] == 100
                and lab["student_public_with_demo"] == "2/2" and lab["demo"] == "2/3"
                and lab["starter_restored"], "수업별 제출·재제출 결과가 일치하지 않습니다.")
        scores.append({"title": lab["title"], "first": expected, "revised": 100,
                       "filename": f"Autograde-Python-{key}.zip"})
    return scores, files


def classroom(path):
    """Recheck the approved six-input archive. The full browser ZIP is not redistributed here."""
    raw = read_checked(path, CLASS_REVIEW, 2 << 20)
    base = "Autograde-Python-Class-Review-R10.12/"
    with ZipFile(io.BytesIO(raw)) as z:
        items = {i.filename.removeprefix(base): z.read(i) for i in z.infolist() if i.filename.startswith(base)}
        require(len(items) == len(z.infolist()), "검토 자료 경로가 일치하지 않습니다.")
    sums = items.pop("SHA256SUMS")
    require(sums == "".join(f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(items.items())).encode(),
            "기존 검토 자료의 파일 목록과 해시가 다릅니다.")
    # Do not include the old HTML page or describe its historical recipient list as the new delivery.
    items.pop("REVIEW.html")
    previous = json.loads(items.pop("report.json"))
    cdx = json.loads(items.pop("SBOM.cdx.json"))
    source = {row["name"]: row["sha256"] for row in previous["artifacts"]}
    require(previous["release"] == "R10.12" and previous["browser"]["page_sha256"] == mac.LAB
            and source["Autograde-Python-Class.zip"] == mac.TEACHER and len(source) == 6
            and all(source[f"Autograde-Python-{key}.zip"] == digest for key, digest in mac.STUDENT.items())
            and cyclonedx(previous, items) == cdx, "수업 명세와 실제 앱의 입력이 다릅니다.")
    return previous, cdx, items


def _component(name, ref, digest, *, version=None):
    item = {"type": "file" if version is None else "application", "name": name, "bom-ref": ref,
            "hashes": [{"alg": "SHA-256", "content": digest}]}
    if version:
        item["version"] = version
    return item


def combined_bom(payload, teacher, ide, *, media=mac):
    """Preserve installation locations and supplier scopes. Do not infer a complete dependency graph."""
    require(teacher["specVersion"] == ide["specVersion"] == "1.6"
            and teacher["metadata"]["component"]["hashes"][0]["content"] == media.TEACHER
            and payload["members"][media.RESOURCES + "Teacher.zip"]["sha256"] == media.TEACHER
            and payload["members"][media.RESOURCES + "IDE.zip"]["sha256"] == media.IDE,
            "다른 빌드의 구성 명세입니다.")
    root = _component("Autograde Class", "mac:class", media.SHA256, version=payload["version"])
    rows = [teacher["metadata"]["component"], *teacher["components"]]
    rows.append(_component("Autograde IDE.app.zip", "mac:ide", media.IDE,
                           version=ide["metadata"]["component"]["version"]))
    for item in ide["components"]:
        fields = list(item.get("properties", []))
        if item.get("hashes"):
            target = "python.wasm" if item["bom-ref"].startswith("runtime:") else "installed package manifest"
            fields.append({"name": "autograde:hash-target", "value": target})
        rows.append({**item, "bom-ref": "mac:ide:" + item["bom-ref"], **({"properties": fields} if fields else {})})
    for path, entry in sorted(payload["members"].items()):
        if path not in (media.RESOURCES + "Teacher.zip", media.RESOURCES + "IDE.zip"):
            rows.append(_component(path.removeprefix(mac.CONTENTS), "mac:file:" + path, entry["sha256"]))
    require(len({row["bom-ref"] for row in [root, *rows]}) == 1 + len(rows), "중복 구성 식별자가 있습니다.")
    props = {"production-approved": "false", "license-review-complete": "false",
             "hash-target": "outer ZIP, nested archives, application files and individual package manifests",
             "coverage": "Partial. Components inside nested binaries and dependencies provided by the host "
                         "are not exhaustively enumerated."}
    return {"$schema": teacher["$schema"], "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
            "metadata": {"component": root, "properties": [
                {"name": "autograde:" + name, "value": text} for name, text in props.items()]},
            "components": rows, "compositions": [{"aggregate": "incomplete"}]}


def _link_files(links, evidence):
    for label, name in links:
        require(isinstance(label, str) and re.fullmatch(r"notices/[a-zA-Z0-9_+./-]+\.txt", name)
                and not set(name.split("/")) & {"", ".", ".."}
                and name in evidence and evidence[name].strip(), "고지 원문이 없거나 안전하지 않은 경로입니다.")


def combine(payload, teacher, ide, evidence, scores, *, media=mac, verified_tests=None):
    prior, teacher_cdx = teacher
    require(payload["approved_for_production"] is False and payload["sha256"] == media.SHA256
            and ide["extension"] == payload["ide_version"] and ide["license_review_complete"] is False
            and ide["deployment_ready"] is False and set(ide["platforms"]) == {"macos-native"},
            "Mac 시연판과 일치하는 승인 전 검토 자료가 필요합니다.")
    platform = ide["platforms"]["macos-native"]
    require(platform["archive_sha256"] == media.IDE, "학생 IDE의 실제 빌드가 다릅니다.")
    ide_cdx = json.loads(evidence[platform["sbom_path"]])
    catalog = json.loads(evidence[ide["catalog_path"]])
    refs = {item["bom-ref"]: item for item in ide_cdx["components"]}
    require(len(catalog["rows"]) == len(refs) == len(ide_cdx["components"])
            and {r["ref"] for r in catalog["rows"]} == refs.keys(), "학생 IDE 검토 목록이 누락되었습니다.")
    entries = [{**r, "attention": ["원문 확인"] if r["status"] == "원문 확인" else [], "note": ""}
               for r in prior["rows"]]
    for r in catalog["rows"]:
        item = refs[r["ref"]]
        require((r["name"], r["version"]) == (item["name"], item["version"])
                and all(isinstance(text, str) for text in r["declared"] + r["attention"]),
                "학생 IDE 구성요소의 이름과 버전이 일치하지 않습니다.")
        entries.append(dict(group="Mac 학생 IDE", status=IDE_LABELS[r["kind"]], name=r["name"],
                            version=r["version"], label=" · ".join(r["declared"]) or "선언 없음",
                            attention=r["attention"], note=r["note"], links=r["docs"],
                            location=r["ref"].removeprefix("package:")))
    for row in entries:
        _link_files(row["links"], evidence)
    orphans = ide.get("orphans", [])
    _link_files(orphans, evidence)
    notices = {link[1] for row in entries for link in row["links"]} | {link[1] for link in orphans}
    require(notices == {path for path in evidence if path.endswith(".txt") and path != ide["priority_path"]},
            "목록과 실제 고지 원문이 다릅니다.")
    cdx = combined_bom(payload, teacher_cdx, ide_cdx, media=media)
    reasons = Counter(x for row in entries for x in row["attention"])
    data = dict(schema="autograde.instructor-review.v1", release=payload["release"], production_approved=False,
                license_review_complete=False, publisher_signed=False, notarized=False, payload=payload,
                teacher_review_sha256=CLASS_REVIEW, ide_summary=ide,
                verified_tests=TESTS if verified_tests is None else verified_tests, scores=scores,
                rows=entries, unassigned=orphans, groups=dict(Counter(row["group"] for row in entries)),
                component_count=len(cdx["components"]), priority_count=sum(bool(r["attention"]) for r in entries),
                priorities=dict(reasons), notice_count=len(notices))
    return data, cdx
