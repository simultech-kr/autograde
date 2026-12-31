"""Read-only field checks for the 81c570880dc0 server, tied to six new input BOMs.

Keep the old signed school receiver and its package baseline immutable. Compare
each current installer's dependencies to that baseline before using the hashes
of installed library files. The first-party wheel and the BOM are new.
"""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from scripts import build_deadlines_lab as previous, build_school_installed as reader
from scripts import deadlines_components as school
from scripts.build_gradebook_delivery import _private
from scripts.build_publication_install import _bundle
from scripts.delivery_signature.verify import _unique
from scripts.field_review.desk_site import _once
from scripts.portal_components import disclosure, readiness_inventory
from scripts.portal_update import attachment_release as release, rehearsal_inputs
from scripts.qa_files import _read, _require

RELEASE = "81c570880dc0"
MANIFESTS = {
    "standard": "5086fdcfd69b1efb000c8d748ae6a09aeea37a40794b81ade7d55f6d055e7289",
    "google": "b647343cccb41c05043c25c4afead370d2ccdc911f680362495bc00a8f3893e4",
}
# Files inside the verified server payload. These are not counts from
# receipt.json of the earlier school delivery or from a running server.
SOURCE_COUNTS = {"standard": 505, "google": 506}
PREPARED_COUNTS = {edition: count + 2 for edition, count in SOURCE_COUNTS.items()}
BOM_PINS = {
    "standard-macos-arm64": "5e4d77160228f5643d875b6651dbc133b050833240fe492543d4fb3eb93e2cbe",
    "standard-ubuntu-arm64": "a99d414a27e37aa2128cdf263621b55991a67f68220dead9459ac79edecaa3d6",
    "standard-ubuntu-amd64": "2a14b6295eaf034cf7112bdbc5b6f3fc97dba67d3d1533501a8ed4fedf83bb7d",
    "google-macos-arm64": "d4e9b40ce6688c7c4b11f2a9c9c442030b782b52336ba45c0615a73ba870f171",
    "google-ubuntu-arm64": "572e9e269b07b2d0a72b46e8ff5aade20c77897220dfdfb60bfcdfc2a13dd670",
    "google-ubuntu-amd64": "5cd2fedbb989068d80e6635c604d06cc5ca42035bd5ec2b76adc2b94f63057c4",
}
OLD_LAB = "3beab9df9b9d497b8651e6a367af1078dc6d60581e7abbc08a6f343b4dcffbc8"
OLD_SEAT = "8d15c50350d1df737169526d1fc1d9dd9ed7b53dc1d62b6c75be40d29f655b7b"
LAB_PIN = "ad1dc8429ff53a4abc21ac06e8ae1533dd44f70c857de411a5178baacc024acb"
SEAT_PIN = "5e6b8d15e8832b30674b167d5692fd7cfa790d96776177e38181084fb9fa622e"
ERROR = "갱신판의 두 설치 ZIP과 학교판 점검 원본, 여섯 기종별 구성 명세를 대조하세요."
_REFERENCE = _private(readiness_inventory, "adf4a906c76e47618bdf5678c23c249a7ba6d255c4d20eeeb467c6d73e440ed4")
_REFERENCE.release = release


def _sha(raw):
    return sha256(raw).hexdigest()


def _sealed(edition, revision):
    pin, = [p for p, item in release.RELEASES.items() if item == (edition, revision)]
    return pin


def _source(media, edition):
    folder = media / ("Autograde-Portal-Review-" + RELEASE) / "candidate/portal"
    archive = _read(folder / f"Autograde-Portal-{edition}.zip", 34 << 20)
    inventory = _REFERENCE.inventory(archive, edition)
    files = _REFERENCE.verified_server(BytesIO(archive), edition, release.ARCHIVES[edition])
    manifest = json.loads(files["source/.autograde-source-manifest.json"], object_pairs_hook=_unique)
    _require(inventory["release"] == RELEASE and inventory["zip_sha256"] == release.INSTALLERS[edition, 2]
             and len(files) == SOURCE_COUNTS[edition] and len(manifest) == 491
             and _sha(json.dumps(manifest, sort_keys=True).encode()) == MANIFESTS[edition]
             and _sha(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()) == _sealed(edition, 2)
             and all(_sha(files["source/" + path]) == pin for path, pin in manifest.items()), ERROR)
    return inventory, files


def input_boms(media: Path) -> dict[str, bytes]:
    """Rebuild each input inventory directly from the current portal and verified dependency records."""
    _require(media.is_absolute() and media.resolve(strict=True) == media and media.is_dir()
             and school.VERSION == previous.RELEASE == release.COMMITS[1][:12]
             and school.INVENTORY == rehearsal_inputs.INVENTORY, ERROR)
    baseline = school.sources.inventory(media)
    result = {}
    for edition in MANIFESTS:
        inv, files = _source(media, edition)
        _require(inv["vendor"] == baseline["vendor"] and inv["lab"] == baseline["lab"], ERROR)
        notices = disclosure.embedded(files, inv, {})
        for target in rehearsal_inputs.TARGETS:
            key = f"{edition}-{target}"
            original = baseline["profiles"][key]
            # Recheck each package's SRI, path, requirements hash and target applicability.
            rehearsal_inputs._profile(baseline["packages"], original, edition, target,
                                      inv["web"], inv["python"], files[_REFERENCE.REQUIREMENTS])
            dependencies = [baseline["packages"][pin] for pin in original["dependencies"]]
            record, bom = disclosure.profile(inv, target, dependencies, original["bundle_sha256"], notices)
            _require(dict(record, bom_sha256=original["bom_sha256"]) ==
                     dict(original, source_commit=inv["source_commit"], installer_sha256=inv["zip_sha256"]), ERROR)
            result[key] = school.base.encode(bom)
            _require(_sha(result[key]) == BOM_PINS[key] != original["bom_sha256"], ERROR)
    _require(result.keys() == BOM_PINS.keys() == baseline["profiles"].keys(), ERROR)
    return result


def _selections(values):
    data = json.dumps(values, sort_keys=True, separators=(",", ":"))
    return ("import json\nPROFILES = json.loads(" + repr(data) + ")\n").encode()


def _parts(raw, pin):
    _require(_sha(raw) == pin, ERROR)
    with ZipFile(BytesIO(raw)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _finish(parts, pin):
    for name, raw in parts.items():
        _require(previous.RELEASE.encode() not in raw, ERROR)
        compile(raw, name, "exec", dont_inherit=True)
    payload = _bundle(parts)
    _require(_sha(payload) == pin, ERROR)
    return payload


def tools(media: Path) -> tuple[bytes, bytes]:
    boms = input_boms(media)
    original, client = previous.tools(reader._inspector(media))
    lab, seat = _parts(original, OLD_LAB), _parts(client, OLD_SEAT)
    baseline = _read(reader.ASSETS / "baseline.json", 32 << 10)
    _require(_sha(baseline) == reader.BASELINE, ERROR)
    profiles = school.sources.select(media, json.loads(baseline, object_pairs_hook=_unique))
    _require(lab["selections.py"] == _selections(profiles) and profiles.keys() == boms.keys(), ERROR)
    for key, spec in profiles.items():
        edition = spec["edition"]
        _require(spec["installer"] == release.INSTALLERS[edition, 1] and key == edition + "-" + spec["target"], ERROR)
        spec.update(installer=release.INSTALLERS[edition, 2], reference=_sha(boms[key]))
    lab["selections.py"] = _selections(profiles)

    site = lab["current_site.py"].decode()
    for edition, digest in MANIFESTS.items():
        site = _once(site, previous.MANIFESTS[edition], digest)
        site = _once(site, _sealed(edition, 1), _sealed(edition, 2))
    _require(site.count(previous.RELEASE) == 2, ERROR)
    lab["current_site.py"] = site.replace(previous.RELEASE, RELEASE).encode()
    cli = "scripts/installed_pack/cli.py"
    lab[cli] = _once(lab[cli].decode(), previous.RELEASE, RELEASE).replace("학생별 마감판", "연습 ZIP 전송 개선판").encode()
    for parts, role in ((lab, "server"), (seat, "seat")):
        key = "scripts/classroom_accept/" + role + ".py"
        parts[key] = _once(parts[key].decode(), previous.RELEASE, RELEASE).encode()
    return _finish(lab, LAB_PIN), _finish(seat, SEAT_PIN)
