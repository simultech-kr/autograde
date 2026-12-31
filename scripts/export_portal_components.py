"""Publish or recheck a supplier-only, offline review of portal installation inputs."""
import argparse
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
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

from scripts import build_readiness_delivery as source
from scripts.institution_receiving.receive import _publish, _write
from scripts.portal_components import disclosure, dependency_sources, readiness_inventory as ref
from scripts.qa_files import _cli_path, _read, _require

EDITION = {"standard": "표준판", "google": "Google 연동판"}
VERSION = ref.release.COMMITS[2][:12]
FOLDER = "Autograde-Components-" + VERSION
ASSETS = ROOT / "scripts/portal_components"
ERROR = "설치 ZIP과 환경별 의존성 원본, 검토 자료의 지문을 확인하세요."
LOCATION = "배포 폴더를 변경하지 말고 새 검토 경로를 지정하거나 --check로 기존 자료를 확인하세요."
FLAGS = dict(full_sbom=False, license_review_complete=False, production_approved=False,
             redistribution_approved=False, installed_environment_checked=False)


def encode(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def _downloads(payload):
    # file:// browsers may display JSON in place of the review. Preserve
    # each original JSON line and share repeated ones between profiles.
    pool, documents = {}, {}
    for path, body in sorted(payload.items()):
        if path.startswith("sbom/"):
            documents[path] = [pool.setdefault(line, len(pool)) for line in body.decode().split("\n")]
    return {"lines": list(pool), "documents": documents}


def _screen(inventory, payload=None):
    html = _read(ASSETS / "disclosure.html", 12 << 10).decode().replace("@VERSION@", VERSION)
    for suffix in ("css", "js"):
        body = _read(ASSETS / ("disclosure." + suffix), 20 << 10).decode().replace("\r\n", "\n")
        if suffix == "js":
            # All visible strings are inserted with textContent, never as markup.
            data = json.dumps(inventory, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
            _require(body.count("@INVENTORY@") == body.count("@DOWNLOADS@") == 1, ERROR)
            downloads = json.dumps(_downloads(payload or {}), ensure_ascii=True, separators=(",", ":"))
            body = body.replace("@DOWNLOADS@", downloads.replace("<", r"\u003c"))
            body = body.replace("@INVENTORY@", data.replace("<", r"\u003c"))
        pin = b64encode(sha256(body.encode()).digest()).decode()
        for marker, value in ((suffix, body), (suffix + "_hash", pin)):
            token = "@" + marker.upper() + "@"
            _require(html.count(token) == 1, ERROR)
            html = html.replace(token, value)
    return html.encode()


def review(media):
    _require(media.is_absolute() and media.resolve(strict=True) == media and media.is_dir(), LOCATION)
    payload, profiles, packages, texts, common = {}, {}, {}, {}, {}
    for edition in EDITION:
        installer = media / source.intake.PORTAL / source.intake.server(edition)
        raw = _read(installer, 16 << 20)
        inv = ref.inventory(raw, edition)
        files = ref.verified_server(BytesIO(raw), edition, inv["server_sha256"])
        shared = {key: inv[key] for key in ("vendor", "wheel", "lab")}
        shared["lab"]["notices"] = disclosure.embedded(files, inv, texts)
        _require(not common or common == shared, ERROR)
        common = shared
        for target in disclosure.TARGETS:
            rows, originals, pack = dependency_sources.collect(media, edition, target, files, inv)
            for item in rows:
                _require(packages.setdefault(item["sha256"], item) == item, ERROR)
            texts.update(originals)
            item, bom = disclosure.profile(inv, target, rows, pack, shared["lab"]["notices"])
            payload[item["bom"]] = encode(bom)
            item["bom_sha256"] = disclosure.digest(payload[item["bom"]])
            profiles[edition + "-" + target] = item
    required = {n["sha256"] for row in packages.values() for n in row["notices"]}
    required.update(n["text_sha256"] for n in common["lab"]["notices"])
    required.add(common["vendor"]["files_sha256"]["LICENSE"])
    _require(required == texts.keys(), ERROR)
    for pin, body in texts.items():
        _require(disclosure.digest(body) == pin and body.decode("utf-8").strip(), ERROR)
        payload["notices/" + pin + ".txt"] = body
    inventory = dict(schema="autograde.portal-dependency-review.v1", release=VERSION,
                     scope="Installation inputs only. Excludes OS, installed runtimes, grading images and QA wheels.",
                     targets=disclosure.TARGETS, editions=EDITION, profiles=profiles, packages=packages,
                     original_texts=len(texts), **common, **FLAGS)
    payload["inventory.json"] = encode(inventory)
    payload["index.html"] = _screen(inventory, payload)
    payload["SHA256SUMS"] = "".join(
        f"{disclosure.digest(body)}  {path}\n" for path, body in sorted(payload.items())).encode()
    return payload, inventory


def verify(folder, payload):
    _require(folder.resolve(strict=True) == folder and folder.is_dir(), LOCATION)
    directories = {"notices", "sbom"}
    _require(set(os.listdir(folder)) == {p.partition("/")[0] for p in payload}, ERROR)
    for child in directories:
        sub = folder / child
        _require(sub.resolve(strict=True) == sub and sub.is_dir()
                 and set(os.listdir(sub)) == {p.split("/")[1] for p in payload if p.startswith(child + "/")}, ERROR)
    for path, body in payload.items():
        _require(_read(folder / path, len(body)) == body, ERROR)


def export(media, folder, check=False):
    _require(folder.is_absolute() and folder.name == FOLDER and folder.parent.resolve(strict=True) == folder.parent
             and not media.is_relative_to(folder) and (folder.parent == media or not folder.is_relative_to(media)),
             LOCATION)
    if not check:
        _require(not os.path.lexists(folder), LOCATION)
    payload, inventory = review(media)
    if not check:
        with TemporaryDirectory(dir=folder.parent, prefix=".ag-review-") as tmp:
            stage = Path(tmp) / FOLDER
            stage.mkdir(mode=0o700)
            for sub in ("notices", "sbom"):
                (stage / sub).mkdir(mode=0o700)
            for name, body in payload.items():
                _write(stage / name, body)
            verify(stage, payload)
            _publish(stage, folder)
    verify(folder, payload)
    return dict(verified=True, release=VERSION, sums_sha256=disclosure.digest(payload["SHA256SUMS"]),
                packages=len(inventory["packages"]), unique_texts=inventory["original_texts"],
                files=len(payload), bytes=sum(map(len, payload.values())),
                profiles={key: {k: row[k] for k in ("python", "npm", "bom_sha256", "bundle_sha256")}
                          | {"missing_direct": len(row["missing_direct_notice"])}
                          for key, row in inventory["profiles"].items()}, **FLAGS)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--output", type=_cli_path, help="New " + FOLDER + " folder. Defaults to --media/" + FOLDER)
    cli.add_argument("--check", action="store_true", help="Reconstruct in memory and compare without writing")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        sys.stdout.buffer.write(encode(export(args.media, args.output or args.media / FOLDER, args.check)))
    except (OSError, ValueError, RuntimeError, KeyError, BadZipFile, TarError) as exc:
        cli.error(str(exc) if type(exc) is ValueError else ERROR)
