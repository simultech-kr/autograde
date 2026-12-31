"""Regenerate the R10.49.32 transfer inventory and inspection kit from pinned inputs, offline."""
from __future__ import annotations

import argparse
from base64 import b64encode
from collections import Counter
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent))

from scripts import build_classroom_receiving as roles, build_coaching_classroom as launch
from scripts import build_opening_inventory as inventory, build_receipt_review as output
from scripts import coaching_browser_sources as browser, coaching_wheel_sources as wheels
from scripts import institution_inventory as supply, portal_review_reference as pins
from scripts import python_source_4930 as source, receipt_scope as scope
from scripts.build_distribution_review import pinned
from scripts.classroom_coaching_policy import COACHING
from scripts.institution_inventory import checksums, encode
from scripts.institution_packages import digest, require

RELEASE = roles.COACHING_RELEASE
NAME = "Autograde-Python-Review-" + RELEASE
SPEC = inventory.Release(RELEASE, roles.COACHING_SERVER, NAME + ".zip",
                         {roles.COACHING_SERVER: roles.COACHING_PIN}, COACHING)
GUIDE = HERE.parent / "docs/operations/python-coaching-review.md"
SOURCE_PIN = "ad3655e21d0119e08a36f8f048d7151815184af5b40a05978b77eeb1057b40c5"
FLAGS = dict(production_approved=False, license_review_complete=False, signed=False,
             live_host_inspected=False, full_sbom=False)
# Include the precise questions needed where the supplier declares MIT but does
# not supply the applicable text. Do not attach a generic MIT template.
QUESTIONS = {
    "client-only": "client-only 0.0.1의 저작권자와 해당 릴리스에 적용하는 고지 전문을 요청합니다. "
                   "Next.js 내장 사본과 별도 npm 배포본에 같은 고지를 적용할 수 있는지도 확인해 주세요.",
    "server-only": "server-only 0.0.1의 저작권자와 해당 릴리스에 적용하는 고지 전문을 요청합니다. "
                   "Next.js 16.4.6에 내장된 사본의 적용 범위도 확인해 주세요.",
    "@next/font": "Next.js 16.4.6의 @next/font에 포함된 fontkit 2.0.2와 부속 데이터의 "
                  "실제 소스 리비전, 추가 저작권 고지 및 적용할 원문을 요청합니다.",
    "unistore": "Next.js 16.4.6의 unistore 3.4.1에 적용할 저작권 고지와 라이선스 전문을 요청합니다. "
                "해당 버전의 공개 저장소 위치 또는 원본 파일도 함께 알려 주세요.",
}


def _sources(kits, index):
    """Only export a receipt, two reconstruction tools and the Git baseline, never product source."""
    with TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        for edition, raw in kits.items():
            (folder / (edition + ".tar.gz")).write_bytes(raw)
        originals, archives = source.reviewed_sources(folder, source.COACHING)
        raw = source.restored_files(originals, archives, source.COACHING)["inventory.json"]
    require(digest(raw) == SOURCE_PIN, "서버 소스의 Git 기준 비교가 달라졌습니다.")
    receipt = json.loads(raw)
    target, = [r for r in index["components"] if r["group"] == "server"]
    require(receipt["original_archives"] == COACHING and len(originals) == 413 and
            all(k[source.WHEEL] == target["evidence"] == index["server_wheel_sha256"]
                for k in receipt["release_assets"].values()), "자체 서버의 배포 파일이 다릅니다.")
    row = dict(target, finding="두 판의 입력 413개와 서버 wheel이 같습니다. 기준 커밋 2eae2a1과 비교하면 "
               "237개가 같고 138개는 내용이 다르며 38개는 커밋에 없습니다.",
               remaining="개발 담당자는 변경된 176개 파일의 기여자와 포함 자료를 검토하세요. "
               "공급자는 기관에 제공할 사용 범위, 소스 제공 및 유지보수 조건을 확정하세요.",
               attachments=["inventory.json", "python_source_base_4932.json"])
    tools = ["python_source_4930.py", "coaching_git_patch.py", source.COACHING.baseline]
    result = {name: source.read(HERE / name, 64 << 10) for name in tools}
    result["inventory.json"] = raw
    result["index.json"] = encode(dict(release=RELEASE, items=[row], **FLAGS))
    return result


def _reference(report, index, tool):
    scope.review_index(report, index)
    # This is a crosswalk against the release reference, not a fabricated live test.
    cases = {env: dict(kit=COACHING[env.split("/")[0]],
                       counts=[417, 1199 if env.startswith("google/") else 831, 12533],
                       review=[r["evidence"] for r in index["components"] if env in r["targets"]])
             for env in report["transfers"]}
    return scope.crosswalk(report, tool, cases)


def _evidence(files, pending, packages):
    expected = {(r["group"], r["name"], r["evidence"]): r for r in pending}
    seen = {}
    for prefix, payload in packages.items():
        doc = json.loads(payload["index.json"])
        require(doc["release"] == RELEASE and doc["production_approved"] is False and
                doc["license_review_complete"] is False, "근거 자료의 버전과 검토 상태를 확인하세요.")
        for name, data in payload.items():
            path = prefix + "/" + name
            require(path not in files, "근거 파일이 중복됩니다.")
            files[path] = data
        for item in doc["items"]:
            key = item["group"], item["name"], item["evidence"]
            require(key in expected and key not in seen and item.get("targets", expected[key]["targets"]) ==
                    expected[key]["targets"] and item["finding"] and item["remaining"],
                    "근거 행의 구성, 대상 또는 설명이 일치하지 않습니다.")
            links = []
            def add(name, label):
                require(name.partition("#")[0] in payload, "근거 경로가 누락됐습니다.")
                path = prefix + "/" + name
                if not any(link["path"] == path for link in links):
                    links.append(dict(path=path, label=label))
            if item.get("page"):
                add(item["page"], "파일별 근거")
            if item.get("notice"):
                add(item["notice"], "실습 고지")
            for i, name in enumerate(item.get("attachments", []), 1):
                add(name, "보충 자료 " + str(i))
            for i, name in enumerate(item.get("notices", []) if not item.get("page") else [], 1):
                add(name, "추가 원문 " + str(i))
            add("index.json", "근거 목록")
            seen[key] = dict(finding=item["finding"], remaining=item["remaining"], links=links)
    require(len(seen) == len(pending) == 36 and seen.keys() == expected.keys(),
            "미검토 36건의 근거를 빠짐없이 연결해야 합니다.")
    return seen


def _requests(rows):
    external = [r for r in rows if r["group"] != "server" and not r["notices"]]
    require(Counter(r["name"] for r in external) == Counter({"client-only": 2, "server-only": 1,
            "@next/font": 1, "unistore": 1}), "누락 원문을 새로 검토하세요.")
    files = {}
    for i, (name, question) in enumerate(QUESTIONS.items(), 1):
        path = f"requests/request-{i}.txt"
        parts = ["배포 고지 원문 확인 요청", "", question, "", "확인 대상"]
        for row in external:
            if row["name"] == name:
                # Only public component identifiers and evidence. No local paths or contact details.
                parts += [f"- {name} {row['version']} · {row['origin']}", f"  근거 파일 SHA-256  {row['evidence']}"]
                row["request"] = path
        parts += ["", "자료를 제공하실 때 적용 버전과 공개적으로 인용할 수 있는 원본 위치를 기재해 주세요.", ""]
        files[path] = "\n".join(parts).encode()
    return files


def _board(files, report, scopes, evidence):
    rows = []
    for i, row in enumerate(report["components"], 1):
        code = f"component-{i:04d}"
        use = scopes["usage"][code]
        values = {k: row[k] for k in ("name", "group", "version", "declared", "evidence", "origin",
                                       "targets", "notices", "note", "issues")}
        values.update(code=code, use=use, label=scope.LABELS[use], family=supply.LABELS[row["group"]])
        if row["issues"]:
            values.update(evidence[row["group"], row["name"], row["evidence"]])
        rows.append(values)
    requests = _requests(rows)
    files.update(requests)
    files["requests.zip"] = supply._pack_preview({Path(path).name: data for path, data in requests.items()})
    board = dict(release=RELEASE, rows=rows, environments=scopes["environments"],
                 requests={path: raw.decode("utf8") for path, raw in requests.items()},
                 request_archive=b64encode(files["requests.zip"]).decode("ascii"),
                 schema="autograde.coaching-review.v1", report_sha256=pins.COACHING_REPORT, **FLAGS)
    files["review.json"] = encode(board)
    files["START.html"] = inventory.render(board, template=(HERE / "coaching_review.html").read_text(encoding="utf8"))


def collect(classroom: Path, previous: Path, deps: Path, baseline: Path):
    from scripts import coaching_web_sources as web
    update = pinned(classroom / SPEC.archive, roles.COACHING_PIN[1], roles.COACHING_PIN[0])
    with ZipFile(BytesIO(update)) as z:
        kits = {e: z.read("server/" + e + ".tar.gz") for e in COACHING}
    report, texts, extra = inventory.collect_kits(SPEC, digest(update), kits, deps, baseline)
    require(digest(encode(report)) == pins.COACHING_REPORT and
            {path for row in report["components"] for path in row["notices"]} == texts.keys() and
            all(supply._text(data) == path for path, data in texts.items()), "공급 구성 목록이나 고지 지문이 다릅니다.")
    files = {key: pinned(classroom / key, pin, 2 << 20) for key, pin in launch.COMPARISON.items()}
    tool = files["Autograde-Compare.pyz"]
    with ZipFile(BytesIO(tool)) as z:
        require(z.read("review-targets.json") == files["review-targets.json"], "기준 파일과 검토 목록이 다릅니다.")
    index = json.loads(files["review-targets.json"])
    scopes = _reference(report, index, tool)
    files.update(texts)
    files.update(extra)
    files.update({"report.json": encode(report), "scope.json": encode(scopes), "scope.csv": scope.scope_csv(report, scopes),
                  "software.cdx.json": encode(supply.sbom(report)), "README.md": GUIDE.read_bytes()})
    packages = {"source": _sources(kits, index), "browser": browser.collect(classroom, previous),
                "wheels": wheels.collect(classroom, previous, deps), "web": web.collect(classroom, previous, deps)}
    _board(files, report, scopes, _evidence(files, index["components"], packages))
    files["SHA256SUMS"] = checksums(files)
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("classroom", "previous", "deps", "baseline", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        files = collect(args.classroom, args.previous, args.deps, args.baseline)
        result = output.publish(args.output, files, check=args.check)
        print(json.dumps(dict(result, release=RELEASE, checked=args.check, **FLAGS), sort_keys=True))
    except (OSError, KeyError, ValueError, TypeError, BadZipFile, inventory.offline.Stop) as exc:
        parser.exit(1, f"검토 자료를 만들 수 없습니다. {exc}\n")


if __name__ == "__main__":
    os.umask(0o077)
    main()
