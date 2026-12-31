"""Create an unsigned, self-contained R10.49.23 site comparison companion.

No user-provided installation reports enter the handoff. We regenerate the four
expected comparison results from the verified checker and only ship fingerprints.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_readiness_evidence as evidence
from scripts import build_school_comparison as builder
from scripts import institution_browser_provenance as browser
from scripts import institution_web_provenance as web
from scripts import school_comparison as inspector
from scripts.institution_inventory import checksums, encode
from scripts.institution_packages import digest, require
from scripts.prepare_offline_classroom import local

TOOL = "Autograde-Compare.pyz"
PIN = "6021de5a13a82042e383239eea12c81587c9b0bf258e39783701b33e2e0631ea"
TEMPLATE = Path(__file__).with_name("school_intake.html")
SYSTEMS = {"mac": "macos-arm64", "ubuntu": "ubuntu-amd64"}
DELIVERY_PAGE = {
    "RELEASE": "R10.49.23",
    "REVIEW": ("선택한 설치 대상에 32건이 해당합니다. 제품 전체로는 36건입니다. 이 중 4건에 출처 자료를 보완했습니다. "
               "사용 조건과 제공할 고지는 담당자가 검토합니다."),
    "FILES": ('<a href="browser-source.json">브라우저 실습 근거</a><a href="fontkit/provenance.json">글꼴 구성 근거</a>'
              '<a href="fontkit/LICENSE-later.txt">후속 고지 원문</a>'),
    "FOOTER": ("신규 설치와 같은 판의 갱신에 사용합니다. 승인이 필요한 항목은 기관 인수 자료의 근거 검토 화면에서 "
               "기록하세요. 이 도구는 수업 자료나 운영 상태를 바꾸지 않습니다."),
}


def sample(ref):
    groups = {}
    for section, table in ref["roots"].items():
        optional = sorted({item[0] for item in table.values()} & set(inspector.OPTIONAL)) if section == inspector.WEB else []
        absent = sum(item[0] in optional for item in table.values())
        counts = {"matched": len(table) - absent}
        if section == inspector.WEB:
            counts.update(optional_files_absent=absent, bin_links=len(ref["bins"]))
        groups[section] = dict(passed=True, counts=counts, expected=len(table), affected=[],
                               examples=[], optional_absent=optional)
    report = dict(schema="autograde.institution-files.v1", scope=ref["scope"], release=ref["release"],
                  kit_sha256=ref["kit"], transfer_sha256=ref["transfer"], report_sha256=ref["report_sha256"],
                  passed=True, production_approved=False, license_review_complete=False, groups=groups,
                  review=[dict(r, container_verified=True, review_required=True) for r in ref["review"]])
    return (json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()


def stage_reports(home, pyz, *, pin=PIN, release="R10.49.23", portal_name="portal.json", review_digest=None):
    cases = {}
    for edition in ("standard", "google"):
        for host, target in SYSTEMS.items():
            ref = inspector.reference(BytesIO(pyz), edition, target)
            require(ref["release"] == release and ref["scope"] == edition + "/" + target,
                    "설치판과 검사 도구의 버전을 확인하세요.")
            if review_digest is not None:
                require(ref["report_sha256"] == review_digest, "검토 목록의 지문을 확인하세요.")
            result = sample(ref)
            path = home / (host + "-" + edition)
            require(local(path / "report.json", 65536) == result, f"설치 시험 결과를 확인하세요. {ref['scope']}")
            if host == "ubuntu":
                portal = json.loads(local(path / portal_name, 256 << 10))
                require(portal["os"].startswith("Ubuntu 24.04") and portal["architecture"] == "x86_64"
                        and portal["release"] == ref["release"] and portal["edition"] == edition
                        and portal["kit_sha256"] == ref["kit"] and portal["transfer"]["sha256"] == ref["transfer"]
                        and portal["comparison_tool_sha256"] == pin and portal["comparison_report_sha256"] == digest(result)
                        and all(portal[k] is False for k in ("physical_host", "external_network", "docker_grading",
                                                            "google_external_auth_tested", "production_approved"))
                        and set(portal["pages"]) == {"/app", "/app/student"}
                        and portal["health"]["ok"] is True and portal["assets"] > 0
                        and portal["backend"]["builtin_pilot"] == {"teacher": True, "student": True, "separate_sessions": True},
                        "Ubuntu 포털 시험을 확인하세요.")
                if release != "R10.49.23":
                    require(encode(portal["comparison"]) == result and portal["transfer"]["target"] == target
                            and portal["backend"]["isolated_authoring_without_grader"] == "rejected"
                            and portal["setup_zip_tested"] is False,
                            "Ubuntu 설치 대조 기록과 포털 실행 결과가 일치하지 않습니다.")
            rows = json.loads(result)
            cases[ref["scope"]] = dict(sha256=digest(result), kit=ref["kit"], transfer=ref["transfer"],
                                       counts=[rows["groups"][key]["counts"]["matched"] for key in inspector.LABELS],
                                       review=[r["evidence"] for r in ref["review"]])
    return cases


def render(info, *, page=DELIVERY_PAGE, maintenance=False):
    template = TEMPLATE.read_text(encoding="utf-8")
    if page.get("RELEASE") == "R10.49.29":
        # The distribution page passes only one of the four known edition/platform pairs.
        initial = "switchScope();\n</script>"
        require(template.count(initial) == 1, "설치 환경 선택 위치를 확인하세요.")
        mismatch = "else if(same) state('다른 설치판 또는 장비의 결과입니다. 위에서 실제 검사한 서버를 선택하고 파일을 다시 여세요.','alert');"
        require(template.count(mismatch) == 1, "설치 환경 불일치 안내를 확인하세요.")
        template = template.replace(mismatch, """else if(same) {
      const [edition,platform]=same.split('/');
      const label=(id,value)=>Array.from(byId(id).options).find(opt=>opt.value===value).textContent;
      state('다른 설치판 또는 장비의 결과입니다. 이 보고서는 '+label('edition',edition)+' · '+label('machine',platform)+
        '용입니다. 실제 서버를 확인한 후 위에서 환경을 선택하고 보고서를 다시 여세요.','alert');
    }""")
        template = template.replace(initial, """const fromDesk=location.hash.slice(1);
if(Object.prototype.hasOwnProperty.call(data.cases,fromDesk)){
  const [edition,platform]=fromDesk.split('/');
  byId('edition').value=edition;
  byId('machine').value=platform;
}
switchScope();
</script>""")
    require(page.keys() == DELIVERY_PAGE.keys(), "검토 화면 문구를 확인하세요.")
    labels = {"RETURN": '<a href="START.html">← 갱신 안내</a>' if maintenance else "",
              "STANDARD": "일반형" if maintenance else "표준판",
              "GOOGLE": "Google 선택형" if maintenance else "Google 선택판"}
    if page.get("RELEASE") == "R10.49.29":
        labels["RETURN"] = '<a href="START.html">← 설치 구성</a><a href="../START.html">배포 점검</a>'
    for marker, text in (page | labels).items():
        slot = "@@" + marker + "@@"
        require(template.count(slot) == 1, "검토 화면 구성을 확인하세요.")
        template = template.replace(slot, text)
    raw = encode(info).decode().replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    for tag in ("style", "script"):
        body, = re.findall("<"+tag+">(.*?)</"+tag+">", template, re.S)
        pin = b64encode(bytes.fromhex(digest(body.encode()))).decode()
        template = template.replace("@@" + tag.upper() + "@@", "sha256-" + pin)
    require(template.count("@@JSON@@") == 1, "검토 화면 구성을 확인하세요.")
    return template.replace("@@JSON@@", raw).encode()


def collect(release, offline, tested, inputs, fontkit):
    report, kits, _ = evidence._read_pair(release, delivery=True)
    tool = tested / TOOL
    require(builder.build(release, offline, tool, check=True) == PIN, "검증기 버전을 확인하세요.")
    pyz = local(tool, 2 << 20)
    require(digest(pyz) == PIN, "검증기가 변경됐습니다.")
    cases = stage_reports(tested, pyz)
    extra = browser.python_source_evidence(kits, report)
    font, files = web.collect(release / "인수점검", inputs, fontkit)
    notes = {r["evidence"]: dict(summary=r["summary"], remaining=r["remaining"]) for r in [font, *extra["rows"]]}
    rows = {r["evidence"]: dict(name=r["name"], group=r["group"], version=r["version"],
                                 issues=r["issues"], targets=r["targets"], **notes.get(r["evidence"], {}))
            for r in report["components"] if r["issues"]}
    require(len(notes) == 4 and notes.keys() <= rows.keys() and len(rows) == 36 and len(cases) == 4,
            "근거와 검토 항목의 연결을 확인하세요.")
    for case, result in cases.items():
        require(len(result["review"]) == 32 and set(result["review"]) ==
                {k for k, v in rows.items() if case in v["targets"]}, "설치 대상별 검토 항목을 확인하세요.")
    context = dict(tool=PIN, cases=cases, release=report["release"], rows=rows, production_approved=False,
                   license_review_complete=False, signed=False, report_sha256=font["report_sha256"])
    files.update({TOOL: pyz, "START.html": render(context), "comparison.json": encode(context),
                  "browser-source.json": encode(extra)})
    files["SHA256SUMS"] = checksums(files)
    return files


def bundle(files, output, check=False):
    data = BytesIO()
    with ZipFile(data, "w") as z:
        for name, contents in sorted(files.items()):
            item = ZipInfo(name)
            item.create_system = 3
            item.external_attr = 0o100600 << 16
            z.writestr(item, contents, compress_type=ZIP_DEFLATED)
    result = data.getvalue()
    require(output.parent.resolve(strict=True) == output.parent, "실제 출력 폴더를 사용하세요.")
    if check:
        require(local(output, 4 << 20) == result, "대조 자료 묶음을 다시 확인하세요.")
    else:
        with output.open("xb") as stream:
            stream.write(result)
    return digest(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("release", "offline", "tested", "inputs", "fontkit", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    files = collect(*(getattr(args, k).absolute() for k in ("release", "offline", "tested", "inputs", "fontkit")))
    print(bundle(files, args.output.absolute(), args.check))
