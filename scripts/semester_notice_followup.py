"""Recheck 36 Mac IDE observations using pinned R10.20 and R10.23 artifacts.

Only offline, previously cached reference data is read. No IDE is launched and
no nested code, raw registry dumps, or new approval decisions are distributed.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory, TemporaryFile
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import build_semester_component_review as current
import build_semester_notice_board as board
from export_semester_materials import _publish
from instructor_release_payload import _verified_source
from instructor_release_report import encode, require


NAME = "Autograde-Mac-IDE-Evidence-R10.23"
# Independently recorded after the offline run. --check accepts the exact review
# ZIP only, never an altered payload accompanied by a matching SHA256SUMS.
DELIVERY_PIN = "2b7f57b99449f52e45b1b374d433fdd89c98daa489dbe31f5b088ceb2b963293"
DELIVERY_SIZE = 307674
NOTICES_PIN = "43ace579e92c88b5eb60e3927c1243d8705ab6c23fbbee29d4d489ac3296f73b"
IDE_PIN = "3d64528ba9e554093b299aa1f8bc0ce93071e28767bae046ab530206d7aaff07"
IDE_PATH = "Autograde Class.app/Contents/Resources/IDE.zip"
CACHE_PIN = "d935134e7ad036bf44a432e903f6de9d84a67d0756926a44d2236c17a47d240a"
FLAGS = dict(production_approved=False, license_review_complete=False, publisher_signed=False, notarized=False)
SOURCES = {"review": "기관 검토본", "ide": "내장 IDE", "supplement": "공개 원본 대조"}


def _match(report, continuity):
    current._validate(continuity)
    anchor = continuity["anchors"]["Mac 학생 IDE"]
    require(report["release"] == "R10.20" and report["schema"] == "autograde.semester-review.v1"
            and report["license_review_complete"] is False and report["production_approved"] is False
            and anchor == dict(path=IDE_PATH, identical=True, sha256=IDE_PIN, baseline_sha256=IDE_PIN)
            and continuity["application"]["ide_version"] == report["payload"]["ide_version"]
            == report["ide_summary"]["extension"] == "0.5.38"
            and report["ide_summary"]["artifacts"] == [dict(path="Autograde IDE.app.zip", sha256=IDE_PIN)],
            "기관 검토본과 R10.23에 들어 있는 IDE 버전 및 해시를 확인하세요.")
    require(report["unassigned"] == continuity["unassigned"]
            and len(report["rows"]) == len(continuity["components"])
            and all(dict(old, evidence=old["location"] if old["group"] == "교수자 서버" else old["group"]) == new
                    for old, new in zip(report["rows"], continuity["components"], strict=True))
            and all(r["group"] == "Mac 학생 IDE" for r in report["rows"] if r["attention"]),
            "두 검토본의 항목 또는 파일 위치가 다릅니다.")


def _inputs(review, notices):
    with (_verified_source(review, current.REVIEW_SIZE, current.REVIEW_PIN, "R10.20 기관 검토본") as old,
          _verified_source(notices, 3771188, NOTICES_PIN, "R10.23 고지 ZIP") as new,
          ZipFile(old) as baseline, ZipFile(new) as archive):
        raw = archive.read(current.NAME + "/" + current.REPORT_NAME)
        require(sha256(raw).hexdigest() == current.REPORT_PIN, "구성요소 대조 보고서가 다릅니다.")
        continuity = json.loads(raw)
        original = baseline.read(current.REVIEW + "report.json")
        require(sha256(original).hexdigest() == continuity["baseline"]["report_sha256"], "기관 검토 보고서가 다릅니다.")
        report = json.loads(original)
        _match(report, continuity)
        # Retain the current notice text and only the two missing baseline indexes.
        evidence = {}
        for path, pin in continuity["notices"].items():
            body = archive.read(current.NAME + "/" + path)
            require(sha256(body).hexdigest() == pin and body == baseline.read(current.REVIEW + path),
                    "고지 원문이 검토본과 다릅니다.")
            evidence[path] = body
        for path in (board.variants.ORIGINS, "notices/ides/macos-native.cdx.json"):
            evidence[path] = baseline.read(current.REVIEW + path)
        return report, evidence


def _cache(folder):
    cached = {key: board._input(folder / key, 2200000) for key in board.SOURCES}
    manifest = {key: sha256(data).hexdigest() for key, data in cached.items()}
    require(len(manifest) == 20 and sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest() == CACHE_PIN,
            "공개 원본 20개의 검증값이 다릅니다. 검토한 오프라인 사본을 지정하세요.")
    return cached


def _classify(report, ide, review, public):
    extra = {}
    priority = board.declarations.assess(report, ide, review)
    priority += board.registry.assess(report, ide, review, public, extra)
    for row in board.variants.assess(report, ide, review, baseline_1020=True):
        if row["location"] == board.variants.NODE + "package.json":
            row = board.orogene.enrich(row, ide, public, extra)
        priority.append(row)
    nested = board.paths.assess(report, ide, review, baseline_1020=True)
    require((len(priority), len(extra)) == (26, 11)
            and Counter(r["category"] for r in nested) == {"하위 고지": 9, "아이콘": 1},
            "우선 검토 항목이나 하위 경로에 대한 대조 결과가 다릅니다.")
    rows = board._order(priority, [r["location"] for r in report["rows"] if r["attention"]], "우선 검토", "P")
    rows += board._order(nested, [path for path, _ in report["unassigned"]], "추가 경로", "N")
    readers = dict(ide=ide, review=review, supplement=extra.__getitem__)
    require(board._references(rows, readers) == extra.keys(), "추가 근거가 누락됐습니다.")
    for row in rows:
        for item in row["evidence"]:
            if item["source"] == "review":
                extra["review/" + item["path"]] = review(item["path"])
    return rows, extra


def _collect(mac, baseline_review, notices, cache):
    report, evidence = _inputs(baseline_review, notices)
    cached = _cache(cache)
    # A private temporary stream avoids loading the 600 MiB nested IDE into memory.
    with (_verified_source(mac, 688446636, current.APP_PIN, "R10.23 Mac 앱") as raw,
          ZipFile(raw) as app, app.open(IDE_PATH) as nested, TemporaryFile() as inner):
        shutil.copyfileobj(nested, inner, length=1 << 20)
        require(inner.tell() == 615952680, "내장 IDE 크기가 다릅니다.")
        inner.seek(0)
        digest = sha256()
        for block in iter(lambda: inner.read(1 << 20), b""):
            digest.update(block)
        require(digest.hexdigest() == IDE_PIN, "내장 IDE 검증값이 다릅니다.")
        inner.seek(0)
        with ZipFile(inner) as ide:
            @lru_cache(maxsize=128)
            def read(path):
                member = ide.getinfo("Autograde IDE.app/" + path)
                require(not member.is_dir() and member.file_size <= 16 << 20, "IDE의 근거 파일이 다릅니다.")
                return ide.read(member)

            rows, files = _classify(report, read, evidence.__getitem__, cached.__getitem__)
    proofs = Counter(i["source"] for r in rows for i in r["evidence"])
    require(proofs == {"ide": 117, "review": 56, "supplement": 14}, "근거 대조 횟수가 다릅니다.")
    result = dict(schema="autograde.mac.notice-followup.v1", release="R10.23", ide_version="0.5.38",
                  mac_sha256=current.APP_PIN, ide_sha256=IDE_PIN, notices_sha256=NOTICES_PIN,
                  baseline_release="R10.20", baseline_review_sha256=current.REVIEW_PIN,
                  public_inputs_sha256=CACHE_PIN, references=dict(proofs),
                  priority=26, nested_notices=9, icons=1, pending_reviews=len(rows), rows=rows, **FLAGS)
    return result, files


def _link(item):
    source = item["source"]
    label = escape(SOURCES[source])
    path = escape(item["path"])
    target = ("review/" if source == "review" else "") + path
    if source != "ide":
        path = f'<a href="{target}" target="_blank" rel="noopener noreferrer">{path} ↗</a>'
    return f'<li><strong>{label}</strong> · {path}<code>{escape(item["sha256"])}</code></li>'


def _card(row):
    evidence = "".join(map(_link, row["evidence"]))
    safe = {k: escape(v) for k, v in row.items() if isinstance(v, str)}
    return (f'<article id="{safe["id"]}" tabindex="-1"><header><h3>{safe["id"]} · {safe["name"]}</h3>'
            f'<span>{safe["category"]}</span></header><code>{safe["location"]}</code>'
            f'<p>{safe["finding"]}</p><p class="action"><b>추가 확인</b> {safe["action"]}</p>'
            f'<details><summary>대조 근거 {len(row["evidence"])}건</summary><ul>{evidence}</ul></details>'
            '<a class="back" href="#index">검토 목록으로 ↑</a></article>')


def _index(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["category"]].append(row)
    output = []
    for category, items in grouped.items():
        links = "".join(f'<a href="#{escape(item["id"])}">{escape(item["id"])} · {escape(item["name"])}</a>'
                        for item in items)
        output.append(f'<details><summary>{escape(category)} · {len(items)}건</summary>{links}</details>')
    return "".join(output)


def render(result):
    require(all(result[key] is False for key in FLAGS), "검토 상태를 확인하세요.")
    page = (HERE / "semester_notice_followup.html").read_text(encoding="utf-8")
    style, = re.findall(r"<style>(.*?)</style>", page, re.S)
    ids = "".join(f'<p><strong>{label}</strong><code>{escape(result[key])}</code></p>' for label, key in (
        ("R10.23 Mac 앱", "mac_sha256"), ("내장 IDE 0.5.38", "ide_sha256"),
        ("R10.23 고지 ZIP", "notices_sha256"), ("R10.20 기관 검토 ZIP", "baseline_review_sha256"),
        ("공개 원본 20개 목록", "public_inputs_sha256")))
    rows = result["rows"]
    return (page.replace("@STYLE@", b64encode(sha256(style.encode()).digest()).decode())
            .replace("@HASHES@", ids)
            .replace("@INDEX@", _index(rows))
            .replace("@NESTED@", "".join(_card(r) for r in rows if r["group"] == "추가 경로"))
            .replace("@PRIORITY@", "".join(_card(r) for r in rows if r["group"] == "우선 검토")).encode())


def _bundle(files, output):
    with TemporaryDirectory(dir=output.parent) as workspace:
        staged = Path(workspace) / "result"
        directory = staged / NAME
        directory.mkdir(mode=0o700, parents=True)
        package = staged / (NAME + ".zip")
        sums = "".join(f"{sha256(v).hexdigest()}  {k}\n" for k, v in sorted(files.items()))
        with ZipFile(package, "x") as archive:
            for key, data in sorted({**files, "SHA256SUMS": sums.encode()}.items()):
                require(re.fullmatch(r"(?:START\.html|report\.json|SHA256SUMS|"
                                     r"(?:review/notices|evidence)/[a-zA-Z0-9_+./-]+\.(?:json|txt))", key)
                        and not {"", ".", ".."}.intersection(key.split("/")), "내보낼 경로가 올바르지 않습니다.")
                board._save(directory / key, data)
                info = ZipInfo(NAME + "/" + key, date_time=(2000, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100600 << 16
                archive.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)
        package.chmod(0o600)
        digest = sha256(package.read_bytes()).hexdigest()
        _publish(staged, output)
    return digest


def build(*, mac, baseline_review, notices, cache, output):
    output = Path(output).absolute()
    board._fresh(output)
    require(not output.is_relative_to(cache.absolute()), "검토 결과를 원본 보관 폴더 밖에 만드세요.")
    result, files = _collect(mac, baseline_review, notices, cache)
    files["report.json"] = encode(result)
    files["START.html"] = render(result)
    return dict(archive=NAME + ".zip", sha256=_bundle(files, output), references=result["references"],
                pending_reviews=result["pending_reviews"], **FLAGS)


def check(path):
    """Verify one distributed archive without requiring the Mac app or build inputs."""
    with (_verified_source(path, DELIVERY_SIZE, DELIVERY_PIN, "R10.23 IDE 대조 기록 ZIP") as stream,
          ZipFile(stream) as archive):
        folder = NAME + "/"
        payload = json.loads(archive.read(folder + "report.json"))
        require(payload["release"] == "R10.23" and payload["ide_sha256"] == IDE_PIN
                and payload["pending_reviews"] == len(payload["rows"]) == 36
                and all(payload[k] is False for k in FLAGS), "배포 검토 상태가 다릅니다.")
        manifest = archive.read(folder + "SHA256SUMS").decode().splitlines()
        files = {}
        for line in manifest:
            pin, key = line.split("  ")
            require(key not in files and sha256(archive.read(folder + key)).hexdigest() == pin,
                    "동봉된 파일과 검증 목록이 다릅니다.")
            files[key] = pin
        require(Counter(archive.namelist()) == Counter(folder + k for k in [*files, "SHA256SUMS"]),
                "중복되거나 목록에 없는 파일이 있습니다.")
        for row in payload["rows"]:
            for item in row["evidence"]:
                if item["source"] != "ide":
                    name = ("review/" if item["source"] == "review" else "") + item["path"]
                    require(files[name] == item["sha256"], "첨부 근거가 보고서와 다릅니다.")
    return dict(archive=NAME + ".zip", sha256=DELIVERY_PIN, references=payload["references"],
                pending_reviews=payload["pending_reviews"], **FLAGS)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", type=Path, help="Verify just the distributed evidence ZIP")
    for option in ("mac", "baseline-review", "notices", "cache", "output"):
        parser.add_argument("--" + option, type=Path)
    options = vars(parser.parse_args())
    target = options.pop("check")
    if (target and any(options.values())) or (not target and not all(options.values())):
        parser.error("Use --check ZIP alone, or --mac --baseline-review --notices --cache --output")
    try:
        print(json.dumps(check(target) if target else build(**options)))
    except (BadZipFile, OSError, ValueError, KeyError, TypeError) as issue:
        parser.error(str(issue))
