"""Rebuild an unsigned R10.49.28 review workspace from pinned offline inputs."""
from __future__ import annotations

import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_institution_handoff as handoff, build_opening_inventory as opening
from scripts import build_readiness_evidence as desk, classroom_operations as ops
from scripts import institution_inventory as inventory, prepare_offline_classroom as offline
from scripts import receipt_scope as scope
from scripts.build_receipt_comparison import RELEASE, SERVERS, TOOL
from scripts.institution_inventory import checksums, encode
from scripts.institution_packages import digest, require

NAME = f"Autograde-Python-Release-Review-{RELEASE}"
SPEC = opening.Release(RELEASE, handoff.OPERATIONS_KIT, NAME + ".zip", handoff.OPERATIONS_PINS, SERVERS)
GUIDE = ROOT / "docs/operations/python-release-review-1049-28.md"
PARTS = {
    "python": "9217a9e94af3a24835f0590985fe30d5818383b1c95faaf1785792aa0727754c",
    "web": "9908234c88901059223770b62be7b26fcc6997101c464a97ce6b123489722158",
}
COMPARISON = "7317cc4e5669f05492d6fc1c440dcf3c8ece07fb5fbd05e2893ed7f11b6dd04a"


def render(report, scopes):
    """Share the inventory styles, safe DOM renderer and CSP with prior kits."""
    base = opening.TEMPLATE.read_text(encoding="utf-8")
    head, _, tail = base.partition("<main>")
    common = tail.partition("<script>")[2].partition("const entries = rows.map(entry);")[0]
    require("function entry(item)" in common and "byId('counts')" in common,
            "설치 구성 화면에서 항목을 표시할 수 없습니다.")
    head = head.replace("</style>", """
section:first-of-type { background:var(--soft); border-radius:10px; padding:18px 20px 8px }
section:first-of-type .row { gap:12px }
@media(max-width:540px) { nav { display:grid; width:100%; grid-template-columns:1fr 1fr } }
.primary { padding:8px 16px; background:var(--blue); color:var(--paper); border-radius:7px; text-decoration:none }
@media(min-width:881px) {
  .filters { grid-template-columns:1.45fr 1.18fr 1.2fr 1fr 1.05fr auto; gap:9px }
}
</style>""").replace('<a href="software.cdx.json" download>구성 목록 JSON</a>',
                   '<a href="scope.csv" download>용도별 CSV</a><a href="software.cdx.json" target="_blank" rel="noopener noreferrer">공급 목록 JSON 열기</a>')
    body = Path(__file__).with_name("receipt_inventory.html").read_text(encoding="utf-8")
    require(body.count("@COMMON@") == 1, "검색 화면을 확인하세요.")
    if report["release"] != RELEASE:
        from scripts import portal_review_reference as portal
        require(report["release"] == portal.RELEASE, "검토 화면과 설치판을 확인하세요.")
        body = body.replace("운영 ZIP의 설치 대조 도구", "이 폴더의 설치 대조 도구")
        body = body.replace("운영 ZIP SHA-256", "서버 설치·갱신 ZIP SHA-256")
        body = body.replace('<div class="links">', '<div class="links">\n'
                            '      <a href="CHECK.html">설치 결과 대조</a>\n'
                            '      <a href="../START.html">배포 파일 확인으로</a>', 1)
        body = body.replace('Python 고지와 출처 ZIP', 'Python 고지 부록 · .28 원본')
        body = body.replace('웹 고지와 출처 ZIP', '웹 고지 부록 · .28 원본')
    data = dict(release=report["release"], opening_sha256=report["opening_sha256"],
                updated=scopes["replacement"]["version"],
                components=[dict(row, use=scopes["usage"][f"component-{i:04d}"])
                            for i, row in enumerate(report["components"], 1)])
    return opening.render(data, template=head + body.replace("@COMMON@", common))


def read_kit(operations):
    size, pin = SPEC.pins[SPEC.archive]
    data = offline.local(operations, size)
    require(operations.name == SPEC.archive and len(data) == size and digest(data) == pin,
            "R10.49.28 운영 ZIP 원본을 확인하세요.")
    with ZipFile(BytesIO(data)) as z:
        kits = {edition: z.read(f"server/{edition}.tar.gz") for edition in SERVERS}
        refs = {k: z.read(k) for k in ("comparison.json", "review-targets.json", "browser-sources.json")}
        tool = z.read(TOOL)
    require(digest(tool) == ops.RECEIPT_TOOL and digest(refs["comparison.json"]) == COMPARISON
            and digest(refs["review-targets.json"]) == ops.RECEIPT_INDEX
            and digest(refs["browser-sources.json"]) == ops.RECEIPT_SOURCES,
            "운영판 설치 대조 자료와 근거가 일치하지 않습니다.")
    return pin, kits, refs, tool


def supplement(path, group, report):
    data = offline.local(path, 4 << 20)
    require(digest(data) == PARTS[group], "이번 판과 대조한 고지 부록 ZIP 원본을 확인하세요.")
    with ZipFile(BytesIO(data)) as z:
        meta = json.loads(z.read("report.json"))
        require("START.html" in z.namelist() and meta["release"] == RELEASE
                and meta["review_targets"] == ops.RECEIPT_INDEX and meta["license_review_complete"] is False
                and meta.get("tool", meta.get("comparison_tool")) == ops.RECEIPT_TOOL,
                "부록의 설치 기준과 검토 상태를 확인하세요.")
        if group == "python":
            require(meta["comparison"] == COMPARISON and set(meta["wheels"]) == {
                r["evidence"] for r in report["components"] if r["group"] == "python"},
                "Python 부록과 wheel 목록이 다릅니다.")
        else:
            require(len(meta["components"]) == 220 and meta["production_approved"] is False,
                    "웹 부록의 대상 수와 승인 상태를 확인하세요.")
    return data


def collect(operations, dependencies, previous, python_notices, web_notices):
    pin, kits, files, tool = read_kit(operations)
    report, texts, additional = opening.collect_kits(SPEC, pin, kits, dependencies, previous)
    require(digest(encode(report)) == desk.web.OPERATIONS_REPORT_SHA256,
            "검토할 운영판의 원본 명세와 다릅니다.")
    require({n for r in report["components"] for n in r["notices"]} == texts.keys()
            and all(inventory._text(raw) == name for name, raw in texts.items()), "원문 구성을 확인하세요.")
    scope.review_index(report, json.loads(files["review-targets.json"]))
    scopes = scope.crosswalk(report, tool, json.loads(files["comparison.json"])["cases"])
    entries, supplements, labels = desk._supplements(previous, dependencies, report, kits)
    # Chrome may ignore the suggested download name on file:// URLs.
    # Distinguish both editions even when saved into the same Downloads folder.
    for env, transfer in report["transfers"].items():
        attachment = additional.pop(f"inventory/{env}.zip")
        require(digest(attachment) == transfer["inventory_sha256"], "환경별 교체 근거가 다릅니다.")
        additional["inventory/" + env.replace("/", "-") + ".zip"] = attachment
    for sources in (texts, additional, supplements):
        require(not files.keys() & sources.keys(), "원문과 근거 자료의 경로가 겹칩니다.")
        files.update(sources)
    for key, path in (("python", python_notices), ("web", web_notices)):
        files[f"supplements/{key}-notices.zip"] = supplement(path, key, report)
    rows = desk._rows(report, entries, files, labels)
    for row in rows:
        group = row["group"]
        if group in {"python", "npm", "npm-nested"}:
            key = "python" if group == "python" else "web"
            row["links"].append(dict(path=f"supplements/{key}-notices.zip", label="관련 고지와 출처 부록 ZIP"))
        elif group == "browser":
            row["links"].append(dict(path="browser-sources.json", label="이번 판 브라우저 실습 원본 대조"))
    data = dict(schema="autograde.readiness-evidence.v1", release=RELEASE,
                report_sha256=scopes["report_sha256"], pair_sha256={SPEC.archive: pin},
                production_approved=False, license_review_complete=False, rows=rows)
    files.update({"rows.json": encode(data), "review.html": desk._render(data),
                  "START.html": render(report, scopes), "report.json": encode(report),
                  "software.cdx.json": encode(inventory.sbom(report)), "scope.json": encode(scopes),
                  "scope.csv": scope.scope_csv(report, scopes), "issues.csv": inventory.issues_csv(report["components"]),
                  "README.md": GUIDE.read_bytes()})
    files["SHA256SUMS"] = checksums(files)
    return files


def publish(folder, files, *, check=False):
    archive = folder.with_name(folder.name + ".zip")
    payload = inventory._pack_preview(files)
    if not check:
        archive = offline._new(archive)
    desk.publish(folder, files, check=check)
    if check:
        require(offline.local(archive, len(payload)) == payload, "검토 ZIP과 재생성한 내용이 다릅니다.")
    else:
        with os.fdopen(os.open(archive, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as out:
            out.write(payload)
    return dict(release=RELEASE, sha256=digest(payload), size=len(payload), files=len(files),
                production_approved=False, signed=False, license_review_complete=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("operations", "offline", "previous", "python-notices", "web-notices", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        files = collect(args.operations, args.offline, args.previous, args.python_notices, args.web_notices)
        print(json.dumps(publish(args.output, files, check=args.check), sort_keys=True))
    except (ValueError, OSError, KeyError, BadZipFile, offline.Stop) as exc:
        parser.exit(1, f"기관용 검토 자료를 만들 수 없습니다. {exc}\n")


if __name__ == "__main__":
    main()
