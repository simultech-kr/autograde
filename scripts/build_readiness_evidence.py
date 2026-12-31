"""Build a separate, unsigned review workbook from a pinned .22 or .23 pair.

Only evidence for the 36 open issues is carried over. No earlier decision,
installation kit, credentials or participant information is an input to the UI.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import BadZipFile, ZipFile

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_institution_handoff as handoff, build_opening_inventory as opening
from scripts import institution_crypto_notices as supplier, prepare_offline_classroom as transfer
from scripts import readiness_fetch_evidence as fetch, readiness_native_evidence as native
from scripts import portal_review_reference as portal
from scripts import readiness_web_evidence as web
from scripts.institution_inventory import checksums, encode
from scripts.institution_packages import digest, require
from scripts.python_class_native import RUST, SSL

RELEASE = handoff.READINESS_RELEASE
TEMPLATE = Path(__file__).with_name("readiness_review.html")
KINDS = {"npm": 7, "npm-nested": 18, "browser": 6, "server": 1, "python": 4}
FIELDS = ("group", "name", "version", "evidence")
GUIDE = """# 기관 설치판 검토 기록 · R10.49.22

이 폴더를 통째로 보관하고 START.html을 데스크톱 브라우저에서 여세요. 인터넷이 없어도 됩니다.

1. 설치할 판과 운영체제에 맞추어 항목을 확인합니다. 두 판, 두 기종 전체는 36건이고 한 설치 대상은 32건입니다. 같은 이름도 설치 위치와 기종에 따라 다른 기록입니다.
2. 개발 담당자는 각 항목에서 대조 결과와 원문을 확인합니다. 자료가 부족하면 필요한 파일이나 담당 부서를 메모합니다. 기관 자체 서버는 제품 담당자가 대상 기관의 계약과 사용 범위를 확인합니다.
3. 작업한 기록은 JSON으로 내보내 별도 업무 폴더에 저장하세요. 다음 작업 때 같은 버전의 화면에 다시 불러옵니다. 메모에는 개인정보, 비밀번호와 키를 쓰지 마세요. CSV는 표로 검토할 때 사용합니다.
4. 담당 검토자는 원문 적용 범위, 제공할 고지와 소스, 배포 계약 조건을 결정하고 별도로 기록합니다. ‘사실 확인’은 기술 자료 확인만 뜻합니다. 이 화면에서는 발행자 서명이나 배포 승인을 할 수 없습니다.

## 근거 범위

설치 ZIP과 검토 ZIP의 지문은 rows.json에 있습니다. records에는 기존 261개 구성 목록 중 검토 대상 행을 그대로 담았습니다.
browser, web, node, native는 해당 구성의 대조 기록입니다. notices의 파일명은 원문 SHA-256입니다.
babel/babel-inputs.json은 129개 입력 목록이고 native/sources/native-sources.json은 41개 공급자 항목과 원문 경로를 연결합니다. 같은 원문은 하나의 파일로 공유합니다.
고지가 같아도 실행 코드나 버전이 같다고 단정할 수 없습니다. 과거 대조 기록은 이번 파일과 일치한 근거에 한해 연결했습니다.
이 부록은 원래의 두 ZIP에 포함되지 않았고 별도 서명도 없습니다. 자체 SHA256SUMS는 파일 누락이나 변경을 찾는 용도입니다.
"""


def _read_pair(root, *, delivery=False):
    # Verify both identities before using paths inside the compressed files.
    spec = opening._release(readiness=not delivery, delivery=delivery)
    name = spec.review
    size, pin = spec.pins[name]
    data = transfer.local(root / name, size)
    require(len(data) == size and digest(data) == pin, f"{spec.version} 검토 ZIP을 확인하세요.")
    bundle_pin, kits = opening._opening(root / spec.archive, readiness=not delivery, delivery=delivery)
    with ZipFile(BytesIO(data)) as z:
        raw = z.read("report.json")
        require(digest(raw) == web.report_pin(spec.version, web.REPORT_SHA256), "검토 명세 지문이 다릅니다.")
        report = json.loads(raw)
        require(report["release"] == spec.version and report["opening_sha256"] == bundle_pin
                and report["production_approved"] is False and report["license_review_complete"] is False
                and len(report["components"]) == 261, "기준 설치판과 검토 상태를 확인하세요.")
        paths = {n for item in report["components"] if item["issues"] for n in item["notices"]}
        files = {path: z.read(path) for path in paths}
        require(all(n == f"notices/{digest(v)}.txt" for n, v in files.items()), "고지 원문이 다릅니다.")
        for n in z.namelist():
            if n.startswith("babel/"):
                files[n] = z.read(n)
    entry = files["babel/babel-inputs.json"]
    require(digest(entry) == report["babel"]["review_sha256"] and
            json.loads(entry)["counts"] == report["babel"]["counts"], "Babel 근거가 다릅니다.")
    return report, kits, files


def _source_notices(previous, entries):
    """Match the two actual wheel hashes AND both internal supplier records."""
    source = previous / "evidence" / "crypto"
    receipt = supplier._read(source / supplier.RECEIPT, supplier.PIN)
    verified = json.loads(receipt)
    bindings = {
        entry["platform"]: dict(wheel_sha256=entry["evidence"],
                                sboms={RUST: entry["rust"]["sbom_sha256"],
                                       SSL: entry["openssl"]["sbom_sha256"]})
        for entry in entries if entry["name"] == "cryptography"
    }
    require(verified["wheel_bindings"] == bindings and verified["redistribution_approved"] is False
            and verified["scope"] == supplier.SCOPE, "기종별 공급자 명세가 고지 근거와 다릅니다.")
    base = "native/sources/"
    result = {base + supplier.RECEIPT: receipt}
    labels = {}
    for path, pin in sorted(verified["documents"].items()):
        name = base + pin + ".txt"
        if name not in result:
            result[name] = supplier._read(source / (pin + ".txt"), pin)
            labels[name] = path.removeprefix("notices/")
    return result, labels


def _supplements(previous, offline, report, kits):
    from scripts import readiness_browser_evidence as browser, readiness_node_evidence as node

    wheels, attached = native.collect(offline, report)
    sources, labels = _source_notices(previous, wheels)
    for row in wheels:
        if row["name"] == "cryptography":
            row["summary"] += " 두 기종에서 패키지와 공급자 명세가 기존 소스 고지 65건의 대조 기록과 일치합니다."
            row["remaining"] = "실제 바이너리의 정적 링크 및 재배포 대상, OpenSSL 원본과 고지의 적용 범위를 확인하세요."
            row["files"].extend(sources)
    attached.update(sources)
    parts = [
        (wheels, attached),
        web.collect(previous, report),
        node.collect(previous, offline, report),
        browser.collect(previous, kits, report),
    ]
    compared = fetch.collect(offline, report)
    detail = dict(group="npm-nested", name="undici/lib/web/fetch", version="",
                  evidence=compared["notice_sha256"], summary=compared["summary"],
                  remaining=compared["remaining"], files=["web/fetch.json"])
    parts.append(([detail], {"web/fetch.json": encode(compared)}))
    files, items = {}, []
    for (rows, extra), count in zip(parts, (4, 5, 4, 6, 1), strict=True):
        require(len(rows) == count and not files.keys() & extra.keys()
                and {key for row in rows for key in row["files"]} == extra.keys(),
                "구성별 보충 자료의 수량과 연결을 확인하세요.")
        items.extend(rows)
        files.update(extra)
    return items, files, labels


def _detail(row, extra, report):
    name, group = row["name"], row["group"]
    if extra is not None:
        if group == "browser":
            task = "브라우저 실행 원본"
        elif group == "python" or (group == "npm" and name.startswith("@")):
            task = "기종별 내장 라이브러리"
        elif name == "undici/lib/web/fetch":
            task = "내장 코드의 변경 이력"
        else:
            task = "원문 추가 확인"
        return task, extra["summary"], extra["remaining"]
    if group == "server":
        require(all(kit["wheel_sha256"] == row["evidence"] for kit in report["kits"].values()),
                "두 판의 자체 서버 파일이 다릅니다.")
        return ("자체 제품 사용 조건", "두 판의 기관 서버 설치 파일이 같습니다. 외부 패키지의 고지와 별도로 검토합니다.",
                "기관 계약에서 설치 대상, 허용된 사용자, 복제·유지보수와 지원 범위를 명시했는지 확인하세요.")
    if name == "babel-packages":
        counts = report["babel"]["counts"]
        require(row["evidence"] == report["babel"]["outputs"]["package.json"], "Babel 파일이 다릅니다.")
        return ("빌드 입력과 고지", f'빌드 입력 {counts["packages"]}개 중 직접 참조 {counts["direct"]}개와 '
                f'간접 참조 {counts["transitive"]}개를 구분했습니다.',
                "빌드 입력 목록에서 실제 내장 코드에 해당하는 항목과 제공할 고지 범위를 확인하세요.")
    if name == "undici/lib/milo":
        return "별도 고지 유지", row["note"], "상위 undici 고지 외에 Milo 자체 고지도 전달되는지 확인하세요."
    require(group in {"npm", "npm-nested"} and row["notices"], "추가 근거 없이 누락된 구성입니다.")
    origin = ", ".join(s["origin"] for s in row["notice_sources"])
    return ("외부 원문 적용 범위", row["note"] + f" 대조 자료는 {origin}입니다.", " ".join(row["issues"]))


def _babel_links(files):
    manifest = json.loads(files["babel/babel-inputs.json"])
    groups = {}
    for item in manifest["packages"]:
        key = f'babel/{item["notice"]["sha256"]}.txt'
        groups.setdefault(key, []).append(item["name"])
    require(len(groups) == manifest["counts"]["unique_texts"], "Babel 원문 수를 확인하세요.")
    links = {}
    for key, names in groups.items():
        require(key in files and key == f"babel/{digest(files[key])}.txt", "Babel 고지 원문이 다릅니다.")
        suffix = f" 외 {len(names) - 1}개" if len(names) > 1 else ""
        links[key] = "입력 원문 · " + names[0] + suffix
    return links


def _rows(report, entries, files, labels):
    flagged = [r for r in report["components"] if r["issues"]]
    ids = {r["evidence"] for r in flagged}
    require(len(flagged) == len(ids) == 36 and Counter(r["group"] for r in flagged) == KINDS
            and all(re.fullmatch("[0-9a-f]{64}", key) for key in ids), "검토 항목의 식별자와 수량을 확인하세요.")
    metadata = {row["evidence"]: row for row in entries}
    require(len(entries) == len(metadata) == 20 and metadata.keys() <= ids,
            "보충 근거에 누락, 중복 또는 다른 버전의 항목이 있습니다.")
    rows = []
    for row in flagged:
        key = row["evidence"]
        extra = metadata.get(key)
        if extra:
            require(all(row[field] == extra[field] for field in FIELDS)
                    and extra.get("targets", row["targets"]) == row["targets"],
                    "설치 위치, 버전 또는 대상이 다릅니다.")
        task, summary, remaining = _detail(row, extra, report)
        record = f"records/{key}.json"
        files[record] = encode(row)
        links = {record: "설치 명세와 확인 항목"}
        for item in row["notice_sources"]:
            links[item["file"]] = "고지 · " + item["origin"]
        if extra:
            for path in extra["files"]:
                links[path] = labels.get(path, path.split("/", 1)[-1])
        if row["name"] == "babel-packages":
            links["babel/babel-inputs.json"] = "Babel 빌드 입력과 원문 목록"
            links["babel/README.md"] = "빌드 입력 검토 안내"
            links.update(_babel_links(files))
        require(links.keys() <= files.keys(), "상세 근거 파일을 찾을 수 없습니다.")
        rows.append(dict(id=key, task=task, summary=summary, remaining=remaining,
                         links=[dict(path=p, label=label) for p, label in links.items()],
                         **{k: row[k] for k in ("group", "name", "version", "declared", "targets")}))
    totals = Counter(target for row in rows for target in row["targets"])
    require(totals == {k: 32 for k in report["transfers"]} and len(totals) == 4, "기종별 대상 수를 확인하세요.")
    return rows


def _render(document):
    html = TEMPLATE.read_text(encoding="utf-8")
    version = document.get("release", RELEASE)
    require(version in (RELEASE, handoff.DELIVERY_RELEASE, handoff.OPERATIONS_RELEASE, portal.RELEASE)
            and html.count(RELEASE) == 1,
            "검토 화면과 설치판의 버전을 확인하세요.")
    if version in (handoff.OPERATIONS_RELEASE, portal.RELEASE):
        # Keep previously shipped workbooks reproducible. The operations kit also
        # has an inventory page that can open one specific review question.
        require(html.count("  rows=report.rows;") == html.count("</span></div></header>") == 1,
                "목록과 기록 화면의 연결 위치를 확인하세요.")
        html = html.replace("  rows=report.rows;",
                            "  rows=report.rows;\n  current=rows.find(row=>row.id===location.hash.slice(1));")
        html = html.replace("</span></div></header>",
                            '</span><a href="START.html">구성 목록으로</a></div></header>')
        html = html.replace("원본 폴더의 START.html", "원본 폴더의 review.html")
    html = html.replace(RELEASE, version)
    for tag in ("style", "script"):
        body, = re.findall(f"<{tag}>(.*?)</{tag}>", html, flags=re.S)
        key = f"@@{tag.upper()}@@"
        require(html.count(key) == 1, "검토 화면의 정책 항목을 확인하세요.")
        html = html.replace(key, "sha256-" + b64encode(sha256(body.encode()).digest()).decode())
    require(html.count("@@JSON@@") == 1, "검토 자료의 위치를 확인하세요.")
    safe = encode(document).decode().replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    return html.replace("@@JSON@@", safe).encode()


def collect(root, previous, offline, *, delivery=False):
    report, kits, files = _read_pair(root, delivery=delivery)
    entries, other, labels = _supplements(previous, offline, report, kits)
    require(not files.keys() & other.keys(), "원문과 보충 자료의 경로가 겹칩니다.")
    files.update(other)
    rows = _rows(report, entries, files, labels)
    paths = {link["path"] for row in rows for link in row["links"]}
    require(paths == files.keys(), "검토 화면에서 찾을 수 없는 근거 파일이 있습니다.")
    release = report["release"]
    data = dict(schema="autograde.readiness-evidence.v1", release=release,
                report_sha256=web.report_pin(release, web.REPORT_SHA256),
                pair_sha256={k: v[1] for k, v in handoff.PYTHON_PAIRS[release].items()},
                production_approved=False, license_review_complete=False, rows=rows)
    files.update({"START.html": _render(data), "rows.json": encode(data),
                  "README.md": GUIDE.replace(RELEASE, release).encode()})
    files["SHA256SUMS"] = checksums(files)
    return files


def publish(output, files, *, check=False):
    # Do not follow links in either direction or overwrite a reviewer's files.
    require(len({k.lower() for k in files}) == len(files) and all(
        re.fullmatch(r"[A-Za-z0-9_@][A-Za-z0-9_@.+-]*", part)
        for key in files for part in key.split("/")), "검토 파일 경로를 확인하세요.")
    names = set(files)
    folders = {str(p) for key in files for p in Path(key).parents if p != Path(".")}
    require(not names & folders, "검토 자료 경로가 충돌합니다.")
    if check:
        base = transfer._location(output)
        found = set()
        require(base.is_dir() and not base.is_symlink(), "검토 폴더를 확인하세요.")
        for folder in [".", *sorted(folders)]:
            parent = base / folder
            require(not parent.is_symlink() and parent.is_dir(), "검토 폴더에 링크나 누락된 경로가 있습니다.")
            found.update(str(item.relative_to(base)) for item in parent.iterdir())
        require(found == names | folders, "검토 폴더에 누락 또는 추가된 파일이 있습니다.")
        for key, data in files.items():
            require(transfer.local(base / key, len(data)) == data, f"원본과 다른 파일을 확인하세요. {key}")
        return
    base = transfer._new(output)
    base.mkdir(mode=0o700)
    for folder in sorted(folders):
        (base / folder).mkdir(mode=0o700)
    for key in [*sorted(names - {"START.html"}), "START.html"]:
        with os.fdopen(os.open(base / key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as out:
            out.write(files[key])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("release-dir", "previous", "offline", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="기존 폴더의 모든 파일을 다시 대조합니다.")
    parser.add_argument("--delivery", action="store_true", help="R10.49.23의 검토 명세와 두 설치판을 확인합니다.")
    args = parser.parse_args()
    try:
        files = collect(args.release_dir, args.previous, args.offline, delivery=args.delivery)
        publish(args.output, files, check=args.check)
    except (OSError, ValueError, KeyError, BadZipFile, transfer.Stop) as exc:
        parser.exit(1, f"근거 확인 중단 · {exc}\n")
    action = "재검증" if args.check else "생성"
    release = handoff.DELIVERY_RELEASE if args.delivery else RELEASE
    print(f"{release} · 검토할 항목 36건 · {len(files)}개 파일 {action} · 서명 및 배포 승인 전")


if __name__ == "__main__":
    main()
