"""Check the deadline-edition Installed-Pack ZIP and six recorded trials, entirely offline.

Use the schema venv's Python 3.12 -IB with --media ../output --schemas build/notices52/schemas.
No extraction, imports from the distribution, service starts or environment scans.
"""
from argparse import ArgumentParser
from base64 import b64encode
from datetime import datetime
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from zipfile import ZIP_STORED, ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
import check_cyclonedx_schema as schema
import check_school_installed_ubuntu as ubuntu
from scripts import build_school_installed as kit
from scripts.delivery_signature.verify import _unique
from scripts.inspection.cli import encode
from scripts.installation_review import report
from scripts.qa_files import _cli_path, _read, _require

PROOF = ROOT / "docs/testing/assets/grade215"
RELEASE = "3d1ca87cd4ba"
ERROR = "설치 패키지 점검 도구와 기종별 시험 기록, 설치 원본을 확인하세요."
digest = kit.digest
# pip belongs to each trial's Python installation, not to the frozen supplier bundles.
PIP = {
    "macos": ("24.2", "3e1cc2c50c4886c9d9f3bd5c3d47b71dec3d3e186981f94b6dfa94dd68b366a3"),
    "ubuntu": ("24.0", "90d11f277fd5868da679ee257c97656dde511c8aac7d025231407e6ce90839e2"),
}


def parse(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=schema.reject_constant)


def same(actual, expected):
    _require(encode(actual) == encode(expected), ERROR)


def package(media, path):
    """Bind the shipped UI to its receipt, independently of ongoing edits to the UI sources."""
    receipt = parse(_read(PROOF / "package.json", 16 << 10))
    body = _read(path, 1 << 20)
    _require(path.name == kit.ZIP and digest(body) == receipt["zip_sha256"]
             and kit.VERSION == ubuntu.RELEASE == RELEASE and kit.school.INSPECTOR == ubuntu.INSPECT
             and type(receipt["payloads_recomputed"]) is bool, ERROR)
    with ZipFile(BytesIO(body)) as bundle:
        entries = bundle.infolist()
        _require(len(entries) == 3 and all(e.compress_type == ZIP_STORED and 0 < e.file_size <= len(body)
                                           for e in entries), ERROR)
        page = bundle.read(kit.FOLDER + "/START.html")
    app = kit.application(media)
    _require(digest(app) == ubuntu.CLI, ERROR)
    parts = {kit.PROGRAM: app, "START.html": page}
    parts["SHA256SUMS"] = "".join(f"{digest(data)}  {name}\n" for name, data in sorted(parts.items())).encode()
    _require(body == kit.archive({kit.FOLDER + "/" + n: raw for n, raw in parts.items()}), ERROR)
    same(receipt, dict(name=kit.ZIP, release=RELEASE, zip_sha256=digest(body), zip_bytes=len(body),
                       entries={n: digest(raw) for n, raw in parts.items()}, verified=True,
                       inventory_sha256=kit.inputs.INVENTORY, source_inspector_sha256=ubuntu.INSPECT,
                       payloads_recomputed=receipt["payloads_recomputed"], **kit.FLAGS))
    return receipt


def expected(key, reference, profile, lock):
    """Recover every report row, including absent packages, and the exact observed CycloneDX."""
    catalog = reference["catalogue"]["profiles"][key]
    bom = reference["expected"][key]
    pip, manifest = PIP[profile["target"].split("-")[0]]
    rows = []
    for name, (version, notice) in sorted(dict(catalog["python"], pip=[pip, None]).items()):
        rows.append(dict(ecosystem="python", name=name, version=version, direct_notice=notice,
                         status="tool" if name == "pip" else "present"))
    fallback = kit.deadlines_match.installed_reference.FALLBACK
    for path in sorted(lock.keys() - {""}):
        name = path.rsplit("node_modules/", 1)[-1]
        version = lock[path]["version"]
        notice = catalog["npm"].get(name + "@" + version, (version, None))[1]
        absent = path in profile["optional_not_in_bundle"] or name in fallback
        _require(not absent or lock[path]["optional"] is True, ERROR)
        rows.append(dict(ecosystem="npm", name=name, version=version, direct_notice=notice,
                         status="optional_absent" if absent else "present"))

    # Preserve the stable row numbers, including gaps for the app and absent packages.
    components = {c["bom-ref"]: c for c in bom["components"]}
    actual = []
    for number, row in enumerate(rows, 1):
        name = row["name"]
        if name == "pip":
            actual.append(report._component(dict(row, first_party=False, manifest_sha256=manifest,
                                                path=f"lib/python3.12/site-packages/pip-{pip}.dist-info",
                                                license="MIT"), number))
        elif name != "school-autograde" and row["status"] == "present":
            actual.append(components.pop(f"component-{number}"))
    _require(sorted(c["group"] + "/" + c["name"] for c in components.values()) == sorted(fallback)
             and len(rows) == profile["python"] + 100 and len(actual) == profile["python"] + 67, ERROR)
    return rows, dict(bom, components=actual)


def samples(files, key, profile, reference, lock, validator):
    rows, bom = expected(key, reference, profile, lock)
    document = parse(files["installed.cdx.json"])
    _require(files["installed.cdx.json"] == report.encode(bom) and validator.is_valid(document), ERROR)
    clean, changed = (parse(files[name]) for name in ("review.json", "difference.json"))
    for obj in (clean, changed):
        fmt = "%Y-%m-%dT%H:%M:%SZ"
        _require(datetime.strptime(obj["checked_at"], fmt).strftime(fmt) == obj["checked_at"], ERROR)
    _require(clean["checked_at"] <= changed["checked_at"], ERROR)
    expected_clean = dict(components=rows, code="ok", release=RELEASE, schema="autograde.installed-pack.v1",
                          production_approved=False, checked_at=clean["checked_at"],
                          edition=profile["edition"], target=profile["target"])
    delta = ({"client-only": "missing"} if profile["target"] == "macos-arm64"
             else {"h11": "mismatch", "client-only": "mismatch"})
    differences = [dict(row, status=delta[row["name"]]) if row["name"] in delta else row for row in rows]
    _require(files["review.json"] == encode(expected_clean)
             and files["difference.json"] == encode(dict(expected_clean, components=differences, code="difference",
                                                          checked_at=changed["checked_at"])), ERROR)
    return dict(review_rows=len(rows), installed_components=len(document["components"]) + 1,
                differences=len(delta), files={n: digest(raw) for n, raw in files.items()})


def mac_summary(folder, checked, offline, profile, prior):
    saved = parse(_read(folder / "summary.json", 16 << 10))
    state = saved["installation"]
    _require(prior["cdx_sha256"] == checked["files"]["installed.cdx.json"]
             and prior["input_bom"] == profile["bom_sha256"]
             and prior["installed_components"] == checked["installed_components"]
             and re.fullmatch(r"classroom-[0-9a-f]{16}", state["release_id"])
             and state["seconds"].keys() == {"install", "package", "preflight", "repeat"}
             and all(type(s) in (int, float) and s > 0 for s in state["seconds"].values())
             and type(state["intact_installation_entries"]) is int and state["intact_installation_entries"] > 1000, ERROR)
    same(state, dict(installation_state="installed", inventory_code="ok", inventory_rows=checked["review_rows"],
                     python_dependencies=profile["python"], npm_packed=68, npm_installed=66, kit_bytes=offline["bytes"],
                     kit_sha256=offline["sha256"], installer_sha256=profile["installer_sha256"],
                     repeated_install_unchanged=True, temporary_cache_removed=True, preflight_created_root=False,
                     conversion_to_restore_refused=True, invalid_profile_refused=True, seconds=state["seconds"],
                     release_id=state["release_id"], intact_installation_entries=state["intact_installation_entries"],
                     guide_commands=["verify", "preflight", "install", "install"]))
    same(saved, dict(passed=True, synthetic=True, edition=profile["edition"], release=RELEASE, target="macos-arm64",
                     files=checked["files"], installed_components=checked["installed_components"], installation=state,
                     input_bom_sha256=profile["bom_sha256"], inspector_sha256=ubuntu.INSPECT, tool_sha256=ubuntu.CLI,
                     matched_inspector=True, schema_checked=True, package_removed="client-only", temporary_removed=True,
                     restored_same_cdx=True, installation_unchanged=True, difference_review_only=True, prompt_checked=True,
                     unsafe_save_refused=True, real_google_checked=False, grader_executed=False, service_started=False,
                     production_approved=False))


def check(media, schemas, archive=None):
    _require(media.resolve(strict=True) == media and schemas.resolve(strict=True) == schemas, ERROR)
    proof = package(media, archive or media / kit.ZIP)
    validator = schema.validator(schemas, fetch=False)
    offline = ubuntu.order.profiles()  # grade212 offline-profiles.json, pinned by the order builder
    previous = _read(PROOF.parent / "grade212/opening-mac.json", 8192)
    _require(digest(previous) == "7f2a07705d743eb113069e12c5bd35aa90ef3d0f73ac11336169aee1852a8578", ERROR)
    mac = parse(previous)
    profiles = kit.inputs.inventory(media)["profiles"]
    lock = _read(ROOT / "web/package-lock.json", 2 << 20)
    _require(mac["tool_sha256"] == ubuntu.INSPECT and mac["release"] == RELEASE and profiles.keys() == offline.keys()
             and {p["lock_sha256"] for p in profiles.values()} == {digest(lock)}, ERROR)
    dependencies = parse(lock)["packages"]
    reference = kit.reference(media)
    guest = _read(HERE / "school_installed_guest.py", 16 << 10)
    driver = (b"TOOL_PIN = " + repr(ubuntu.CLI).encode() + b"\nINSPECT_BYTES = "
              + repr(b64encode(kit._inspector(media))).encode() + b"\n" + guest)
    results = {}
    for target in ("macos-arm64", *ubuntu.TARGETS):
        observations = {}
        for edition in ubuntu.EDITIONS:
            key = edition + "-" + target
            profile = profiles[key]
            folder = PROOF / ("mac/" + edition if target == "macos-arm64" else "ubuntu/" + key)
            files = {n: _read(folder / n, 256 << 10) for n in ubuntu.FILES}
            _require({p.name for p in folder.glob("*.cdx.json")} == {"installed.cdx.json"}, ERROR)
            checked = samples(files, key, profile, reference, dependencies, validator)
            if target == "macos-arm64":
                mac_summary(folder, checked, offline[key], profile, mac["editions"][edition])
            else:
                observations[edition] = ubuntu.validate(files, offline[key])
            results[key] = checked
        if observations:
            same(parse(_read(PROOF / "ubuntu" / (target + ".json"), 16 << 10)),
                 ubuntu.summary(ubuntu.fixture(target), driver, observations))
    _require(results.keys() == profiles.keys() and len(results) == 6, ERROR)
    return dict(records_verified=True, release=RELEASE, zip_sha256=proof["zip_sha256"], cli_sha256=ubuntu.CLI,
                inspector_sha256=ubuntu.INSPECT, inventory_sha256=kit.inputs.INVENTORY, profiles=len(results),
                samples=results,
                cyclonedx=dict(specVersion="1.6", document_count=len(results), schema_sha256=schema.HASHES),
                live_test=False, synthetic=True, physical_ubuntu_verified=False, **kit.FLAGS)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--schemas", type=_cli_path, required=True)
    cli.add_argument("--zip", type=_cli_path)
    args = cli.parse_args()
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.dont_write_bytecode):
        cli.error("Use the schema venv's Python 3.12 -IB.")
    print(json.dumps(check(args.media, args.schemas, args.zip), sort_keys=True, indent=2))
