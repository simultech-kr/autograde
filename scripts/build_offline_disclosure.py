"""Prepare one institution-readable disclosure outside a verified evaluation order."""
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tarfile import TarError
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_offline_order as order, history_match as history, history_components
from scripts.installed_pack.sources import inventory
from scripts.portal_components import installed_reference, supplemental_sources, vips_inventory
from scripts.qa_files import _cli_path, _read, _require

ASSETS = ROOT / "scripts/portal_components"
VERSION = history.VERSION
ERROR = "운영 이력판의 설치 원본, 고지와 장비별 명세를 다시 대조하세요."
PATH_ERROR = "도구와 주문 및 원본 폴더 밖에 새 HTML 파일의 절대 경로를 지정하세요."
LIMIT = 4 << 20
digest = order.digest


def _bytes(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def _base64(raw):
    return b64encode(raw).decode("ascii")


def inputs(media):
    """Re-read the pinned source records. Never derive customer text from an unverified order."""
    _require(media.is_absolute() and media.resolve(strict=True) == media and media.is_dir(), PATH_ERROR)
    inv = inventory(media)
    proof = history.match._reference(history.match.RECEIPT, history.REVIEW)
    _require(proof["release"] == inv["release"] == VERSION == order.intake.RELEASE
             and proof["sha256"] == history.NOTICE and proof["reviewed_inputs_sha256"] == history_components.SUMS
             and all(data[k] is False for data in (inv, proof) for k in history.base.FLAGS), ERROR)
    refs, texts = supplemental_sources.collect(media, inv)
    folder = media / history.base.FOLDER
    originals = list((folder / "notices").glob("*.txt"))
    _require(len(originals) == inv["original_texts"], ERROR)
    for path in originals:
        body = _read(path, 1 << 20)
        _require(digest(body) == path.stem and texts.setdefault(path.stem, body) == body, ERROR)
    markers = history.markers.collect(media, inv)["markers"]
    return dict(inv=inv, proof=proof, refs=refs, texts=texts, markers=markers,
                vips=vips_inventory.collect(media, inv), kits=order.profiles())


def files(media, data, edition, target):
    """Scope every downloadable byte to the same plate as the server and its offline kit."""
    inv = data["inv"]
    key = edition + "-" + target
    kit_file, guide_file = order.offline.names(edition, target)
    row, kit = inv["profiles"][key], data["kits"][key]
    prior, body, pins = history.notices._profile(key, inv, data["refs"], data["texts"])
    bom = _read(media / history.base.FOLDER / row["bom"], 512 << 10)
    receipt = data["proof"]["profiles"][key]
    _require(kit["edition"] == row["edition"] == edition and kit["target"] == row["target"] == target
             and kit["release"] == VERSION == row["source_commit"][:12]
             and row["installer_sha256"] == kit["installer_sha256"] == order.original.INSTALLERS[edition, 2]
             and digest(bom) == row["bom_sha256"] == receipt["bom_sha256"]
             and digest(body) == receipt["report_sha256"] and len(pins) == receipt["text_count"], ERROR)

    # Replace only the supplier-facing preamble. Byte-preserve the body and every original text.
    header, rest = body.split(b"\n", 1)
    _require(header.endswith("공급사 내부용 · 배포 승인 전".encode()), ERROR)
    notices = (f"Autograde {VERSION}   |   기관 평가용 구성 요소와 고지 검토본\n"
               f"{kit_file} SHA-256  {kit['sha256']}\n"
               "client-only 및 server-only의 Next.js 내장 사본에 적용할 고지 원문은 확인 중입니다.\n"
               "아래 의존성 묶음은 공급사의 조립 원본입니다. 실제 전달 파일의 지문은 위에 있습니다.\n").encode() + rest
    vips = data["vips"][target]
    _require(vips["sha256"] in row["missing_direct_notice"] and vips["notice_sha256"] in pins
             and vips["versions_sha256"] in pins and vips["readme_sha256"] in pins
             and data["markers"]["client-only"]["sha256"] in row["dependencies"]
             and data["markers"]["server-only"]["sha256"] not in row["dependencies"], ERROR)
    details = dict(schema="autograde.offline-disclosure.v1", release=VERSION, edition=edition, target=target,
                   source_commit=row["source_commit"], python=row["python"], npm=row["npm"],
                   installer_sha256=row["installer_sha256"], source_bundle_sha256=row["bundle_sha256"],
                   kit=kit_file, kit_sha256=kit["sha256"], guide=guide_file, guide_sha256=digest(order.guide(edition, target)),
                   bom_sha256=digest(bom), notices_sha256=digest(notices), original_text_count=len(pins),
                   input_catalog_sha256=order.original.CATALOG, offline_catalog_sha256=order.CATALOG,
                   missing_direct_notice=prior["review"], embedded_markers=data["markers"], vips=vips,
                   document_signed=False, **history.base.FLAGS)
    return {"bom": bom, "notices": notices, "details": _bytes(details)}


def render(downloads, expected):
    """Produce one deterministic static page with no remote resources or per-customer identifiers."""
    info = json.loads(downloads["details"])
    position = {p["name"]: p["value"] for p in expected["metadata"]["properties"]}
    _require(set(downloads) == {"notices", "bom", "details"}
             and all(position["autograde:" + field] == info[attr] for field, attr in (
                 ("release", "release"), ("edition", "edition"), ("target", "target"),
                 ("kit-sha256", "installer_sha256"), ("input-bom-sha256", "bom_sha256")))
             and digest(downloads["bom"]) == info["bom_sha256"] and digest(downloads["notices"]) == info["notices_sha256"]
             and all(info[key] is False for key in (*history.base.FLAGS, "document_signed")), ERROR)
    prefix = "Autograde-" + VERSION + "-" + info["edition"] + "-" + info["target"]
    suffix = {"bom": ".cdx.json", "notices": "-notices.txt", "details": "-details.json"}
    packet = dict(reference=expected, label=order.offline.LABELS[info["edition"]] + " · " + order.offline.TARGETS[info["target"]],
                  files={k: dict(name=prefix + suffix[k], sha256=digest(v), data=_base64(v)) for k, v in downloads.items()})
    page = _read(ASSETS / "institution.html", 32 << 10).decode()
    for name in ("css", "js"):
        text = _read(ASSETS / ("institution." + name), 64 << 10).decode().replace("\r\n", "\n").strip()
        _require(page.count("{{" + name + "}}") == page.count("{{" + name + "_hash}}") == 1, ERROR)
        page = page.replace("{{" + name + "}}", text).replace("{{" + name + "_hash}}", _base64(sha256(text.encode()).digest()))
    _require(page.count("{{packet}}") == 1, ERROR)
    raw = page.replace("{{packet}}", _base64(_bytes(packet))).encode()
    _require(len(raw) <= LIMIT, ERROR)
    return raw


def _signed(media, delivery, expect, target, fingerprint):
    tools = order.handout(media)
    order.original.compare(media / order.FOLDER, tools)
    server = _read(media / order.original.FOLDER / "delivery.json", 1 << 20)
    return order.offline.receive(server, tools["offline.json"], delivery=delivery, expect=expect, target=target,
                                 fingerprint=fingerprint)


def publish(media, *, delivery, expect, target, fingerprint, output, check=False):
    _require(all(p.is_absolute() and p.resolve() == p for p in (media, delivery, output))
             and not output.is_relative_to(media) and not output.is_relative_to(delivery)
             and output.suffix == ".html" and output.parent.is_dir()
             and (check or not os.path.lexists(output)), PATH_ERROR)
    parent = output.parent.lstat()
    snapshot = order.offline._snapshot(delivery, expect, target)
    signed = _signed(media, delivery, expect, target, fingerprint)
    _require(signed["signature_verified"] is True and signed["offline_signature_verified"] is True, ERROR)
    data = inputs(media)
    picked = files(media, data, expect, target)
    details = json.loads(picked["details"])
    _require(signed["release"] == details["release"] == VERSION
             and signed["edition"] == details["edition"] == expect and signed["target"] == details["target"] == target
             and signed["artifacts"][details["kit"]] == details["kit_sha256"]
             and signed["artifacts"][details["guide"]] == details["guide_sha256"]
             and signed["artifacts"][order.intake.server(expect)] == details["installer_sha256"], ERROR)
    expected = installed_reference.reference(media, data["inv"], expect + "-" + target)
    page = render(picked, expected)

    def validate(path):
        _require(_read(path, LIMIT) == page and output.parent.resolve(strict=True) == output.parent
                 and os.path.samestat(parent, output.parent.lstat())
                 and snapshot == order.offline._snapshot(delivery, expect, target), ERROR)

    if not check:
        with TemporaryDirectory(dir=output.parent, prefix=".disclosure-") as tmp:
            stage = Path(tmp) / "components.html"
            order.io._write(stage, page)
            validate(stage)
            order.io._publish(stage, output)
    validate(output)
    return dict(ok=True, action="check" if check else "prepare", release=VERSION, edition=expect, target=target,
                html_sha256=digest(page), html_bytes=len(page), downloads={k: digest(v) for k, v in picked.items()},
                order_signatures_verified=True, document_signed=False, orders_created=0, **history.base.FLAGS)


def main():
    os.umask(0o077)
    parser = order.trust._Parser(description="오프라인 설치 주문에 해당하는 기관 검토 화면 준비", allow_abbrev=False)
    subs = parser.add_subparsers(required=True, dest="action")
    for action in ("prepare", "check"):
        cmd = subs.add_parser(action, allow_abbrev=False)
        for key in ("media", "delivery", "output"):
            cmd.add_argument("--" + key, type=_cli_path, required=True, action="append")
        cmd.add_argument("--expect", choices=order.offline.LABELS, required=True, action="append")
        cmd.add_argument("--target", choices=order.offline.TARGETS, required=True, action="append")
        cmd.add_argument("--fingerprint", required=True, action="append")
    argv = vars(parser.parse_args())
    action = argv.pop("action")
    if any(len(group) != 1 for group in argv.values()):
        parser.error("repeated option")
    try:
        order.intake.environment()
        result = publish(**{k: v[0] for k, v in argv.items()}, check=action == "check")
    except (ValueError, KeyError, TypeError, IndexError, OSError, RuntimeError, EOFError, TarError, BadZipFile) as error:
        msg = str(error) if str(error) in (PATH_ERROR, *order.offline.ADVICE.values()) else ERROR
        result = dict(ok=False, action=action, message=msg, production_approved=False)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
