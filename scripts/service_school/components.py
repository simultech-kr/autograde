"""Bind each school's disclosures to its actual server, offline kit and installed inventory.

Only original dependency texts and upstream references are shared with the previous
release. No former portal ZIP, customer receipts or installed host are inputs.
"""
import json
from types import SimpleNamespace

from scripts import build_offline_disclosure as template, build_service_lab_tools as lab
from scripts import build_service_order as order
from scripts.build_gradebook_delivery import _private
from scripts.deadlines_school import distribution as previous
from scripts.field_review.desk_site import _hash, _once
from scripts.portal_components import installed_reference as original
from scripts.qa_files import _require

VERSION = order.intake.RELEASE
ERROR = "학교별 배포 목록과 서버·오프라인 파일, 설치 전 명세와 고지 원문을 대조하세요."
digest = order.digest
# Keep the frozen supplier and all its globals intact.
installed_reference = _private(original, "6d31894738c538d94ee35609ea146566c837a710f73f662e100af2ab2913c67b")
installed_reference.history = SimpleNamespace(VERSION=VERSION, source=order.original,
                                              release=lab.release, ref=lab._REFERENCE)
_engine = _private(template, "2b23bf1d17e9feb16b21c88ff4035c5f82d37578f63844c8c3951483fde1c94f")
_engine.VERSION, _engine.order = VERSION, order
_engine.ERROR, _engine.installed_reference = ERROR, installed_reference
_render = _engine.render


def inputs(media):
    boms = lab.input_boms(media)
    kits = order.profiles()
    archive = previous.disclosure.inputs(media)
    old = archive["inv"]
    _require(old["release"] == previous.VERSION == lab.release.COMMITS[1][:12]
             and VERSION == lab.RELEASE == lab.release.COMMITS[2][:12]
             and kits.keys() == old["profiles"].keys() == boms.keys(), ERROR)
    profiles, wheel = {}, None
    for edition in order.intake.EDITIONS:
        current, _ = lab._source(media, edition)
        if wheel is None:
            wheel = current["wheel"]
        _require(current["wheel"] == wheel and current["source_commit"] == lab.release.COMMITS[2], ERROR)
        for target in order.offline.TARGETS:
            key = f"{edition}-{target}"
            # input_boms verifies that all remaining fields, including the
            # dependencies and missing text lists, match the original inventory.
            profiles[key] = dict(old["profiles"][key], source_commit=current["source_commit"],
                                 installer_sha256=current["zip_sha256"], bom_sha256=digest(boms[key]))
    inv = dict(old, profiles=profiles, wheel=wheel, release=VERSION)
    return dict(inv=inv, archive=archive, kits=kits, boms=boms)


def files(media, data, edition, target):
    kit_name, guide = order.offline.names(edition, target)
    key = f"{edition}-{target}"
    profile = data["inv"]["profiles"][key]
    kit, bom = data["kits"][key], data["boms"][key]
    _require(kit["release"] == profile["source_commit"][:12] == VERSION
             and kit["edition"] == profile["edition"] == edition
             and kit["target"] == profile["target"] == target
             and kit["installer_sha256"] == profile["installer_sha256"] == order.original.INSTALLERS[edition, 2]
             and kit["bom_sha256"] == profile["bom_sha256"] == digest(bom) == lab.BOM_PINS[key], ERROR)
    # Verify the archived supplier text and libvips evidence before using it.
    archive = data["archive"]
    prior = previous.disclosure.files(media, archive, edition, target)
    historical = json.loads(prior["details"])
    report, text, pins = lab.school.notices._profile(key, data["inv"], archive["refs"], archive["texts"])
    header, rest = text.split(b"\n", 1)
    _require(header.endswith("공급사 내부용 · 배포 승인 전".encode())
             and report["review"] == historical["missing_direct_notice"]
             and len(pins) == historical["original_text_count"]
             and rest.split(b"\n", 5)[5] == prior["notices"].split(b"\n", 9)[9], ERROR)
    notices = (f"Autograde {VERSION}   |   기관 평가용 구성 요소와 고지 검토본\n"
               f"{kit_name} SHA-256  {kit['sha256']}\n"
               "client-only 및 server-only의 Next.js 내장 사본에 적용할 고지 원문은 확인 중입니다.\n"
               "아래 의존성 묶음은 공급사의 조립 원본입니다. 실제 전달 파일의 지문은 위에 있습니다.\n").encode() + rest
    details = dict(historical, release=VERSION, source_commit=profile["source_commit"],
                   installer_sha256=profile["installer_sha256"], kit=kit_name, kit_sha256=kit["sha256"],
                   guide=guide, guide_sha256=digest(order.guide(edition, target)),
                   bom_sha256=digest(bom), notices_sha256=digest(notices),
                   input_catalog_sha256=order.original.CATALOG, offline_catalog_sha256=order.CATALOG)
    return dict(bom=bom, notices=notices, details=_engine._bytes(details))


def render(downloads, expected):
    page = _render(downloads, expected).decode()
    start, end = page.index("<p>설치 후 공급사에서"), page.index("</details>", page.index('id="help"'))
    help_text = """<p>설치한 시험 서버를 시작하고 <code>school/START.html</code>의 실습실 점검을 따르세요.
          지문을 확인한 <code>Lab.pyz</code>를 실행할 때 <code>--save</code>를 사용합니다.</p>
          <p>설치 경로와 결과를 저장할 새 폴더를 입력하세요. 점검이 통과하면 그 폴더의
          <code>installed.cdx.json</code>을 선택하세요. 점검 전의 구성 명세는 비교에 사용할 수 없습니다.</p>
        """
    adapted = _once(page, page[start:end], help_text).replace("Installed-Pack", "Lab.pyz")
    raw = _once(adapted, _hash(page, "script"), _hash(adapted, "script")).encode()
    _require(0 < len(raw) <= template.LIMIT and previous.VERSION.encode() not in raw, ERROR)
    return raw


def pages(media):
    data = inputs(media)
    result = {}
    for key, row in data["inv"]["profiles"].items():
        parts = files(media, data, row["edition"], row["target"])
        reference = installed_reference.reference(media, data["inv"], key)
        result[key] = previous.receipt.item(render(parts, reference))
    _require(len(result) == len({r["sha256"] for r in result.values()}) == 6, ERROR)
    return result


# Reuse both signature checks, before/after snapshot and no-clobber publication.
_engine.inputs, _engine.files, _engine.render = inputs, files, render
publish = _engine.publish
