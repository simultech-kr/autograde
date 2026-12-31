"""Prepare the R10.49.29 operator inspection, without shipping a server or student data."""
from __future__ import annotations

from argparse import ArgumentParser
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_classroom_receiving as roles, build_cohort_intake as notes
from scripts import build_distribution_review as distribution, build_opening_inventory as opening
from scripts import build_readiness_evidence as desk, build_receipt_review as catalog
from scripts import build_school_intake as intake, institution_inventory as inventory
from scripts import portal_browser_sources_4929 as browser, portal_review_reference as pins
from scripts import receipt_registry_evidence as npm, receipt_scope as scope
from scripts.build_distribution_review import pinned
from scripts.classroom_maintenance import PORTAL
from scripts.institution_inventory import checksums, encode
from scripts.institution_packages import digest, require

RELEASE = pins.RELEASE
NAME = f"Autograde-Python-Distribution-Review-{RELEASE}"
GUIDE = ROOT / "docs/operations/python-portal-inspection-1049-29.md"
SPEC = opening.Release(RELEASE, roles.UPDATE, NAME + ".zip", {roles.UPDATE: roles.UPDATE_PIN}, PORTAL)
LIBNSGIF = {"libnsgif.json": "e73645de7743fd16e4282b97343137d388463b3fc6ea3e611f1bd0b15df94611",
            "libnsgif.md": "e41b9e2641f88ad7634f05bbaa0d9437d694ad4920a25547ab8a9f00bc0a0512"}


def references(folder, report):
    """Require actual clean comparison output for all four targets, never default to a sample."""
    tool = pinned(folder / intake.TOOL, pins.TOOL, 2 << 20)
    raw = pinned(folder / notes.INDEX, pins.INDEX, 128 << 10)
    with ZipFile(BytesIO(tool)) as z:
        require(z.read(notes.INDEX) == raw, "검사 도구에 포함된 검토 목록이 다릅니다.")
    index = json.loads(raw)
    scope.review_index(report, index)
    cases = intake.stage_reports(folder, tool, pin=pins.TOOL, release=RELEASE,
                                 portal_name="result.json", review_digest=pins.INDEX)
    scopes = scope.crosswalk(report, tool, cases)
    message = ("서버 모듈 2개와 웹 포털, 설치 도구가 변경됐습니다.",
               "기관 계약과 검토 대상 원본의 변경 파일 목록을 확인하세요.")
    rows = notes.pending_rows(index, cases, {**notes.NOTES, "school-autograde": message})
    document = dict(tool=pins.TOOL, release=RELEASE, cases=cases, report_sha256=pins.INDEX, rows=rows,
                    signed=False, production_approved=False, license_review_complete=False)
    return scopes, {intake.TOOL: tool, notes.INDEX: raw, "comparison.json": encode(document),
                    "CHECK.html": render_check(document)}


def render_check(document):
    page = {**notes.PAGE, "RELEASE": RELEASE,
            "FILES": '<a href="review-targets.json">검토 대상 원본</a><a href="browser-sources.json">실습 환경 출처</a>',
            "FOOTER": '설치 파일이 일치해도 발행자와 사용 조건을 별도로 확인하세요. '
                      '<a href="START.html">설치 구성으로</a> · <a href="../START.html">배포 점검으로</a>'}
    return intake.render(document, page=page)


def material_reuse(prior, report, dependencies):
    """Carry across only *external* rows and the source texts for byte-identical inputs."""
    old = json.loads(prior["server/report.json"])
    require(digest(encode(old)) == desk.web.OPERATIONS_REPORT_SHA256 and old["release"] == catalog.RELEASE
            and old["license_review_complete"] is False and old["production_approved"] is False,
            "이전 보충 자료의 설치 명세가 다릅니다.")

    def external(doc):
        return [r for r in doc["components"] if r["group"] != "server"]

    def transfers(doc):
        return {key: row["sha256"] for key, row in doc["transfers"].items()}

    require(external(old) == external(report) and transfers(old) == transfers(report),
            "외부 구성 또는 설치용 의존성이 변경됐습니다. 이전 고지 부록을 사용할 수 없습니다.")
    files = {}
    for group, pin in catalog.PARTS.items():
        name = f"supplements/{group}-notices.zip"
        require(digest(prior["server/" + name]) == pin, "기존 고지 부록과 지문이 다릅니다.")
        files["server/" + name] = prior["server/" + name]
    source = prior["web/registry.json"]
    require(digest(source) == npm.EVIDENCE, "npm 레지스트리 기록 원본을 확인하세요.")
    receipt = json.loads(source)
    with ZipFile(BytesIO(files["server/supplements/web-notices.zip"])) as web:
        listing = json.loads(web.read("report.json"))
    rows = [r for r in listing["components"] if r["group"] == "npm"]
    fields = ("origin", "targets", "integrity", "evidence", "version", "name")
    official = [r for r in report["components"] if r["group"] == "npm"]
    require(len(rows) == len(official) == 71 and all(a[k] == b[k] for a, b in zip(rows, official) for k in fields)
            and {k: v["transfer_sha256"] for k, v in listing["scopes"].items()} == transfers(report),
            "새 공급 목록과 npm 원본 대조 기준이 일치하지 않습니다.")
    verified = npm._document(rows, receipt["keys"], [r["signatures"] for r in receipt["packages"]])
    require(npm._encode(verified) == source, "공급 목록과 npm 서명 근거가 다릅니다.")
    summary = verified["summary"]
    summary["verified_tarball_copies"] = npm._compare_transfers(rows, listing["scopes"], dependencies, dependencies)
    require(summary["verified_tarball_copies"] == 272, "웹 패키지 파일 수를 확인하세요.")
    files["web/registry.json"] = source
    for key, pin in distribution.WEB.items():
        name = f"web/{key}.json"
        require(digest(prior[name]) == pin, "웹 내장 라이브러리 근거 원본을 확인하세요.")
        files[name] = prior[name]
    return files, summary


def check_native_evidence(report, evidence):
    """Bind each source comparison to its actual package, offline bundle and server."""
    targets = evidence["targets"]
    require(evidence["release"] == report["release"] == RELEASE and evidence["binary_version_confirmed"] is False
            and evidence["production_approved"] is False and evidence["license_review_complete"] is False
            and len(targets) == 4 and targets.keys() == report["transfers"].keys(),
            "네 가지 설치 환경의 소스 대조 근거를 확인하세요.")
    seen = set()
    for row in report["components"]:
        if row["group"] != "npm" or not row["name"].startswith("@img/sharp-libvips-"):
            continue
        for env in row["targets"]:
            require(env in targets and env not in seen, "libvips 설치 환경이 잘못되었거나 중복됩니다.")
            item = targets[env]
            edition = env.split("/")[0]
            require(item["package"] == row["name"] and item["version"] == row["version"]
                    and item["integrity"] == row["integrity"] and item["sha256"] == row["evidence"]
                    and item["server_sha256"] == report["kits"][edition]["archive_sha256"]
                    and item["dependency_sha256"] == report["transfers"][env]["sha256"],
                    f"libvips 소스 대조에 사용한 서버와 패키지를 확인하세요. {env}")
            seen.add(env)
    require(seen == targets.keys(), "libvips 소스 대조에서 누락된 설치 환경이 있습니다.")


def server_files(folder, inspection, dependencies, previous, earlier, evidence):
    proof = browser.inspect(folder)
    raw = browser.encode(proof)
    require(digest(raw) == pins.BROWSER and proof["server_sha256"] == PORTAL, "브라우저 실습 구성과 서버를 확인하세요.")
    with ZipFile(BytesIO(pinned(folder / roles.UPDATE, roles.UPDATE_PIN[1], roles.UPDATE_PIN[0]))) as z:
        kits = {edition: z.read(f"server/{edition}.tar.gz") for edition in PORTAL}
    report, texts, more = opening.collect_kits(SPEC, roles.UPDATE_PIN[1], kits, dependencies, previous)
    require(digest(encode(report)) == pins.REPORT
            and all(inventory._text(value) == key for key, value in texts.items())
            and {n for row in report["components"] for n in row["notices"]} == texts.keys(),
            "신규 서버 설치 명세와 고지 원문을 대조하세요.")
    prior = distribution._original(pinned(earlier, pins.PRIOR_DISTRIBUTION, 3 << 20))
    top, registry = material_reuse(prior, report, dependencies)
    scopes, files = references(inspection, report)
    files["browser-sources.json"] = raw
    for env, transfer in report["transfers"].items():
        item = more.pop(f"inventory/{env}.zip")
        require(digest(item) == transfer["inventory_sha256"], "웹 패치 자료가 다릅니다.")
        more["inventory/" + env.replace("/", "-") + ".zip"] = item
    entries, extra, labels = desk._supplements(previous, dependencies, report, kits)
    for part in (texts, more, extra):
        require(not files.keys() & part.keys(), "검토 근거 자료가 겹칩니다.")
        files.update(part)
    for name, pin in LIBNSGIF.items():
        files["native/" + name] = pinned(evidence / name, pin, 256 << 10)
    check_native_evidence(report, json.loads(files["native/libnsgif.json"]))
    rows = desk._rows(report, entries, files, labels)
    linked = 0
    for row in rows:
        if row["group"] in ("python", "npm", "npm-nested"):
            key = "python" if row["group"] == "python" else "web"
            row["links"].append(dict(path=f"supplements/{key}-notices.zip", label="동일 외부 구성의 고지 부록 · .28 원본"))
        if row["group"] == "browser":
            row["links"].append(dict(path="browser-sources.json", label="브라우저 실행 환경 대조"))
        if row["name"].startswith("@img/sharp-libvips-"):
            row["links"].append(dict(path="native/libnsgif.md", label="libnsgif 공개 소스와 파일 9개 대조"))
            row["links"].append(dict(path="native/libnsgif.json", label="libnsgif 파일별 지문"))
            row["summary"] += " 내장 libnsgif 소스 등 9개 파일이 1.0.0 공개 소스와 일치합니다. 바이너리 버전은 미확인입니다."
            linked += 1
    require(linked == 2, "두 장비의 libvips를 확인하세요.")
    data = dict(schema="autograde.readiness-evidence.v1", release=RELEASE, report_sha256=pins.REPORT,
                pair_sha256={roles.UPDATE: roles.UPDATE_PIN[1]}, production_approved=False,
                license_review_complete=False, rows=rows)
    files.update({"rows.json": encode(data), "review.html": desk._render(data),
                  "START.html": catalog.render(report, scopes), "report.json": encode(report),
                  "software.cdx.json": encode(inventory.sbom(report)), "scope.json": encode(scopes),
                  "scope.csv": scope.scope_csv(report, scopes), "issues.csv": inventory.issues_csv(report["components"])})
    for name in catalog.PARTS:
        key = f"supplements/{name}-notices.zip"
        files[key] = top.pop("server/" + key)
    files["README.md"] = GUIDE.read_bytes()
    files["SHA256SUMS"] = checksums(files)
    top.update({"server/" + k: v for k, v in files.items()})
    top.update({"browser-sources.json": raw, "web/libnsgif.json": files["native/libnsgif.json"]})
    return proof["packages"], scopes["environments"], registry, top


def render(report, components):
    """Use the same pre-install checks and hand the selected edition to the local inspector."""
    data = dict(report, entries=[{k: row[k] for k in ("name", "version", "group", "targets", "notices")}
                                 for row in components])
    template = distribution.TEMPLATE.read_text(encoding="utf-8")
    logic = distribution.TEMPLATE.with_suffix(".js").read_text(encoding="utf-8")
    anchor = "environment = el('edition').value + '/' + el('platform').value;"
    require(logic.count(anchor) == template.count("@LOGIC@") == template.count('<section id="inputs">') == 1,
            "설치 결과와 배포 파일 점검 화면의 연결을 확인하세요.")
    logic = logic.replace(anchor, anchor + "\n  el('inspection').href = 'server/CHECK.html#' + environment;")
    template = template.replace("교수자 시연 R10.49.28.2 · 서버 R10.49.28", f"교수자 시연과 서버 {RELEASE}")
    template = template.replace("일반형", "표준판").replace("Google 선택형", "Google 선택판")
    template = template.replace("운영 ZIP 안에서", "설치·갱신 ZIP 안에서")
    template = template.replace('<section id="inputs">', '''<section aria-labelledby="installed">
<h2 id="installed">이미 설치한 서버라면</h2>
<p>선택한 판과 장비에 맞는 검사 명령을 확인하고 실행 결과를 대조하세요. 학생 기록과 설정은 검사하지 않습니다.</p>
<div class="linkbar"><a id="inspection" href="server/CHECK.html" target="_blank" rel="noopener noreferrer">설치 결과 확인 →</a></div>
</section>
<section id="inputs">''')
    template = template.replace('<a href="web/registry.json"',
                                '<a href="web/libnsgif.json" target="_blank" rel="noopener noreferrer">'
                                'libnsgif 소스 대조</a><a href="web/registry.json"')
    return opening.render(data, template=template.replace("@LOGIC@", logic))


def collect(folder, inspection, dependencies, previous, earlier, evidence, graders):
    packages, environments, registry, files = server_files(folder, inspection, dependencies, previous, earlier, evidence)
    paths = {a: graders / a / distribution.grader_name(a) for a in distribution.ARCHES}
    images, components, details = distribution.grade_inventory(
        paths, previous / "sources" / distribution.images.pip.NAME, release=RELEASE)
    files.update(details)
    files["dual-cpu.json"] = distribution.exercise_record(images)
    report = dict(schema="autograde.classroom-distribution.v1", release=RELEASE, server=RELEASE,
                  packages=packages, graders=images, registry=registry,
                  environments=distribution.selected(environments, images, servers=PORTAL),
                  example_results_sha256=distribution.EXERCISE_PROOF,
                  server_review_sha256=digest(files["server/SHA256SUMS"]),
                  browser_proof_sha256=pins.BROWSER, comparison_tool_sha256=pins.TOOL,
                  index_sha256=pins.INDEX, source_evidence=LIBNSGIF,
                  production_approved=False, license_review_complete=False, signed=False, live_host_inspected=False)
    files["distribution.json"] = encode(report)
    files["README.md"] = GUIDE.read_bytes()
    files["START.html"] = render(report, components)
    files["SHA256SUMS"] = checksums(files)
    return files


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("folder", "inspection", "dependencies", "previous", "earlier", "evidence", "graders", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--check", action="store_true")
    args = vars(parser.parse_args())
    try:
        output, check = args.pop("output").absolute(), args.pop("check")
        files = collect(**{key: path.absolute() for key, path in args.items()})
        result = catalog.publish(output, files, check=check)
        print(json.dumps(dict(result, release=RELEASE, server=RELEASE), sort_keys=True))
    except (OSError, KeyError, TypeError, ValueError, BadZipFile, distribution.offline.Stop) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    os.umask(0o077)
    main()
