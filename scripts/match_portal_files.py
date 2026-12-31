"""Verify a portal installer with its profile-specific downloads, offline, before issue."""
from argparse import ArgumentParser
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

from scripts import check_portal_supplier as supplier, export_portal_notices as notices
from scripts.build_readiness_delivery import intake
from scripts.export_portal_components import ASSETS, EDITION, FLAGS, FOLDER, VERSION, encode
from scripts.institution_receiving.receive import _publish, _write
from scripts.portal_components import embedded_markers, supplemental_sources
from scripts.portal_components.disclosure import TARGETS
from scripts.qa_files import _cli_path, _read, _require

NAME = "Autograde-File-Match-" + VERSION + ".html"
INVENTORY = embedded_markers.INVENTORY
REVIEW = "4066c868db615763b2adbaceaba84a3ca34e0ac62e5f9b0a6daa936bcbeeb702"
RECEIPT = ROOT / "docs/testing/assets/grade185/notices.json"
ERROR = "공급사 전달 목록과 기종별 원본, 내장 패키지 및 검토 기록을 다시 대조하세요."
PAGE_ERROR = "설치 파일 대조 화면이 검토한 원본과 다릅니다."
RECORD_ERROR = "대조 기록이 선택한 판·기종의 원본과 다릅니다. 세 파일을 다시 확인하세요."
LABELS = {"installer": "설치 ZIP", "report": "고지 검토본 TXT", "bom": "CycloneDX JSON"}
LIMIT = 192 << 10


def _reference(path, pin):
    raw = _read(path, 1 << 20)
    _require(notices.digest(raw) == pin, ERROR)
    return json.loads(raw)


def _file(name, body, pin):
    _require(notices.digest(body) == pin, ERROR)
    return dict(name=name, bytes=len(body), sha256=pin)


def request_text(evidence):
    lines = [
        "Subject: Notices for client-only and server-only, including the copies in Next.js",
        "", "Hello,", "",
        "We are reviewing an offline educational software distribution. Could you provide "
        "the applicable copyright and license notices for each of the two marker packages below?",
        "Please clarify whether each notice also covers the matching files embedded in Next.js "
        "16.4.6, or direct us to the appropriate maintainer and version-specific source.",
        "", "Next.js npm archive SHA-256  " + evidence["next_sha256"],
        "The standalone client-only archive is also an input via styled-jsx 5.1.6.",
        "The server-only archive was used for comparison only.",
    ]
    for name, marker in sorted(evidence["markers"].items()):
        lines += ["", name + " " + marker["version"], "npm archive SHA-256  " + marker["sha256"],
                  "In Next.js  " + marker["embedded_path"]]
        lines.extend(pin + "  " + path for path, pin in sorted(marker["files"].items()))
    return "\n".join([*lines, "", "Thank you.", ""])


def _profile(key, inv, review, catalog, evidence, files):
    row = inv["profiles"][key]
    names = {pin: inv["packages"][pin]["name"] for pin in row["missing_direct_notice"]}
    _require(key == row["edition"] + "-" + row["target"] and row["source_commit"][:12] == VERSION
             and files["installer"]["sha256"] == row["installer_sha256"]
             == catalog["packages"][files["installer"]["name"]]
             and files["report"]["sha256"] == review["profiles"][key]["report_sha256"]
             and files["bom"]["sha256"] == row["bom_sha256"] == review["profiles"][key]["bom_sha256"]
             and names.get(evidence["markers"]["client-only"]["sha256"]) == "client-only"
             and evidence["markers"]["server-only"]["sha256"] not in row["dependencies"]
             and {evidence["next_sha256"], evidence["styled_jsx_sha256"]} <= set(row["dependencies"]), ERROR)
    # This deterministic comparison is reproducible. It conveys no identity or signature.
    record = dict(schema="autograde.portal-file-match.v1", release=VERSION, source_commit=row["source_commit"],
                  edition=row["edition"], target=row["target"], files=files, files_match=True,
                  catalog_sha256=catalog["catalog_sha256"], bundle_sha256=row["bundle_sha256"],
                  inventory_sha256=INVENTORY, notice_review_sha256=review["sha256"],
                  missing_direct_notice=names, marker_evidence=evidence,
                  notice_sources_unconfirmed=sorted(evidence["markers"]), request_sent=False,
                  delivery_signature_checked=False, **FLAGS)
    return dict(files=files, record=encode(record).decode())


def prepare(media):
    catalog = supplier.verify(media, index="check")
    review = _reference(RECEIPT, REVIEW)
    _require(encode(notices.export(media, media / notices.NAME, check=True)) == encode(review), ERROR)
    folder = media / FOLDER
    inv = _reference(folder / "inventory.json", INVENTORY)
    keys = {f"{e}-{t}" for e in EDITION for t in TARGETS}
    _require(inv["release"] == catalog["release"] == review["release"] == VERSION
             and inv["profiles"].keys() == review["profiles"].keys() == keys
             and all(source[k] is False for k in FLAGS for source in (inv, review)), ERROR)
    evidence = embedded_markers.collect(media, inv)
    # Recreate the exact browser downloads from checked originals, not from hand-edited sizes.
    refs, texts = supplemental_sources.collect(media, inv)
    for path in (folder / "notices").glob("*.txt"):
        raw = _read(path, 1 << 20)
        _require(notices.digest(raw) == path.stem and texts.setdefault(path.stem, raw) == raw, ERROR)
    profiles = {}
    for edition in EDITION:
        name = intake.server(edition)
        installer = _file(name, _read(media / intake.PORTAL / name, 16 << 20), catalog["packages"][name])
        for target in TARGETS:
            key = edition + "-" + target
            row = inv["profiles"][key]
            _, report, _ = notices._profile(key, inv, refs, texts)
            files = dict(installer=installer,
                         report=_file(key + ".txt", report, review["profiles"][key]["report_sha256"]),
                         bom=_file(key + ".cdx.json", _read(folder / row["bom"], 1 << 20), row["bom_sha256"]))
            profiles[key] = _profile(key, inv, review, catalog, evidence, files)
    for kind in ("report", "bom"):
        _require(len({p["files"][kind]["sha256"] for p in profiles.values()}) == len(keys), ERROR)
    return dict(release=VERSION, editions=EDITION, targets=TARGETS, handout=notices.NAME,
                supplier=supplier.INDEX, profiles=profiles, request=request_text(evidence))


def compare(data, edition, target, paths, record=None):
    _require(edition in EDITION and target in TARGETS and paths.keys() == LABELS.keys(), ERROR)
    chosen = data["profiles"][edition + "-" + target]
    for kind, label in LABELS.items():
        spec = chosen["files"][kind]
        error = label + " 파일이 선택한 판·기종과 일치하지 않습니다."
        try:
            raw = _read(paths[kind], spec["bytes"])
        except (OSError, ValueError) as exc:
            raise ValueError(label + "의 위치와 크기, 판·기종을 확인하세요.") from exc
        _require(len(raw) == spec["bytes"] and notices.digest(raw) == spec["sha256"], error)
    if record is not None:
        _require(_read(record, LIMIT) == chosen["record"].encode(), RECORD_ERROR)
    return json.loads(chosen["record"])


def render(data):
    html = _read(ASSETS / "match.html", 16 << 10).decode().replace("\r\n", "\n")
    for tag in ("CSS", "JS"):
        body = _read(ASSETS / ("match." + tag.lower()), 24 << 10).decode().replace("\r\n", "\n")
        if tag == "JS":
            _require(body.count("@DATA@") == 1, ERROR)
            payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
            body = body.replace("@DATA@", payload.replace("<", r"\u003c"))
        pin = b64encode(sha256(body.encode()).digest()).decode()
        a, b = f"@{tag}_HASH@", f"@{tag}@"
        _require(html.count(a) == html.count(b) == 1, ERROR)
        html = html.replace(a, pin).replace(b, body)
    raw = html.encode()
    _require(len(raw) <= LIMIT, ERROR)
    return raw


def verify_page(media, data, *, create=False):
    page, dest = render(data), media / NAME
    if create:
        _require(not os.path.lexists(dest), "기존 대조 화면은 --check로 검증하세요.")
        with TemporaryDirectory(dir=media, prefix=".ag-match-") as temp:
            stage = Path(temp) / NAME
            _write(stage, page)
            _require(_read(stage, LIMIT) == page, PAGE_ERROR)
            _publish(stage, dest)
    _require(_read(dest, LIMIT) == page, PAGE_ERROR)
    return dict(release=VERSION, verified=True, sha256=notices.digest(page), bytes=len(page),
                inventory_sha256=INVENTORY, notice_receipt_sha256=REVIEW,
                request_sha256=notices.digest(data["request"].encode()),
                records={k: notices.digest(v["record"].encode()) for k, v in data["profiles"].items()},
                delivery_signature_checked=False, **FLAGS)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    modes = parser.add_mutually_exclusive_group(required=True)
    for option in ("create", "check", "match"):
        modes.add_argument("--" + option, action="store_true")
    parser.add_argument("--edition", choices=EDITION)
    parser.add_argument("--target", choices=TARGETS)
    for kind in (*LABELS, "record"):
        parser.add_argument("--" + kind, type=_cli_path)
    args = parser.parse_args()
    paths = {k: getattr(args, k) for k in LABELS}
    inputs = [args.edition, args.target, *paths.values()]
    if (args.match and not all(inputs)) or (not args.match and (any(inputs) or args.record)):
        parser.error("--match에서만 --edition --target --installer --report --bom을 함께 지정하세요.")
    os.umask(0o077)
    try:
        data = prepare(args.media)
        summary = verify_page(args.media, data, create=args.create)
        if args.match:
            summary = compare(data, args.edition, args.target, paths, args.record)
        sys.stdout.buffer.write(encode(summary))
    except (OSError, ValueError, RuntimeError, KeyError, IndexError, BadZipFile, TarError) as exc:
        parser.error(str(exc) if type(exc) is ValueError else ERROR)


if __name__ == "__main__":
    main()
