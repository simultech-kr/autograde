"""Read a new pair without installing it or carrying over the old school's approvals."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile

from scripts import build_portal_candidate as candidate, deadlines_components as prior
from scripts.delivery_signature.verify import _digest, _unique
from scripts.mac_trial_wheel import _records
from scripts.portal_installer.prepare import verified_server
from scripts.qa_files import _read, _require

ERROR = "후보판의 두 ZIP, 배포 정보, 소스 및 서버 패키지를 다시 확인하세요."
LOCK = prior.ref.LOCK
REQUIRED = (LOCK, "source/web/package.json", "source/uv.lock", "source/pyproject.toml",
            prior.ref.REQUIREMENTS, prior.ref.LAB)
WHEEL = prior.ref.WHEEL
CODE = "source/src/autograde/"
MANIFEST = "source/.autograde-source-manifest.json"
TEMPLATE = "scripts/portal_installer/prepare.py"
GENERATED = {k.removeprefix("source/") for k in (WHEEL, prior.ref.REQUIREMENTS, prior.ref.LAB)}


def digest(data):
    return sha256(data).hexdigest()


def _object(raw):
    result = json.loads(raw, object_pairs_hook=_unique)
    _require(isinstance(result, dict), ERROR)
    return result


def _source(folder, commit):
    """Tie both installers to the approved candidate inputs. Never run Git or the bundle."""
    root = folder / "source"
    source = _object(_read(root / "source.json", 8192))
    index = _object(_read(root / "inputs.json", 2 << 20))
    inputs = index.get("inputs")
    _require(isinstance(inputs, dict) and set(inputs) == {"installation", "build"}
             and all(isinstance(group, dict) and group and all(map(_digest, group.values()))
                     for group in inputs.values()), ERROR)
    installed, build = inputs["installation"], inputs["build"]
    pin = digest(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode())
    bundle = _read(root / "server.bundle", 80 << 20)
    header = f"# v2 git bundle\n{commit} refs/heads/main\n{commit} HEAD\n\nPACK".encode()
    _require(source.get("production_approved") is False and source.get("synthetic_snapshot") is True
             and source.get("source_commit") == commit and bundle.startswith(header)
             and source.get("bundle_sha256") == digest(bundle)
             and source.get("inputs_sha256") == index.get("inputs_sha256") == pin
             and source.get("installation_files") == index.get("installation_files") == len(installed)
             and source.get("build_files") == index.get("build_files") == len(build)
             and build.get(TEMPLATE) == digest(_read(candidate.ROOT / TEMPLATE, 64 << 10))
             and installed.keys().isdisjoint(build.keys() | GENERATED), ERROR)
    return installed


def _check_pair(metadata):
    _require(metadata.get("trial") is True
             and metadata.get("modified") is metadata.get("production_approved") is False
             and isinstance(metadata.get("source_commit"), str)
             and re.fullmatch(r"[0-9a-f]{40}", metadata.get("source_commit", ""))
             and isinstance(metadata.get("editions"), dict)
             and set(metadata["editions"]) == set(candidate.EDITIONS)
             and all(isinstance(entry, dict) for entry in metadata["editions"].values()), ERROR)


def read_edition(root, metadata, edition):
    _check_pair(metadata)
    _require(edition in candidate.EDITIONS, ERROR)
    item = metadata["editions"][edition]
    name = f"Autograde-Portal-{edition}.zip"
    raw = _read(root / name, 24 << 20)
    _require(item.get("file") == name and digest(raw) == item.get("zip_sha256")
             and _digest(item.get("server_sha256")), ERROR)
    entry = _read(candidate.ROOT / TEMPLATE, 64 << 10).replace(b"@EDITION@", edition.encode())
    entry = entry.replace(b"@DIGEST@", item["server_sha256"].encode())
    with ZipFile(BytesIO(raw)) as archive:
        _require(sorted(archive.namelist()) == ["__main__.py", edition + ".tar.gz"]
                 and archive.getinfo("__main__.py").file_size == len(entry)
                 and archive.read("__main__.py") == entry, ERROR)
    files = verified_server(BytesIO(raw), edition, item["server_sha256"])
    _require({*REQUIRED, MANIFEST, WHEEL} <= files.keys(), ERROR)
    release = _object(files["RELEASE.json"])
    manifest = _object(files[MANIFEST])
    # instructions() adds per-edition guides and sample configurations after
    # taking the source inventory. Compare those separately, byte for byte.
    extra = {n for n in files if n.startswith("source/") and n != MANIFEST} - {
        "source/" + name for name in manifest}
    _require(release.get("schema") == "autograde.python-installation.v1"
             and release.get("source_commit") == metadata["source_commit"] and release.get("modified") is False
             and release["trial"] is True and release["production_approved"] is False
             and digest(files[WHEEL]) == release.get("wheel_sha256") == item.get("wheel_sha256")
             and digest(files[MANIFEST]) == release.get("manifest_sha256") == item.get("manifest_sha256")
             and digest(files[prior.ref.REQUIREMENTS]) == release.get("requirements_sha256")
             and len(manifest) == release.get("source_files")
             and all(n.startswith(("source/docs/operations/", "source/config/deployment/")) for n in extra)
             and all("source/" + name in files and digest(files["source/" + name]) == pin
                     for name, pin in manifest.items()), ERROR)
    return files


def installed_metadata(files):
    """First-party Python changes are disclosed. A new vendored payload needs its own review."""
    expected = {k.removeprefix("source/src/"): v for k, v in files.items() if k.startswith(CODE)}
    info = WHEEL.rsplit("/", 1)[1].split("-py3-")[0] + ".dist-info/"
    meta = {info + k for k in ("WHEEL", "METADATA", "entry_points.txt", "top_level.txt")}
    records = meta | {info + "RECORD"}
    with ZipFile(BytesIO(files[WHEEL])) as wheel:
        names = wheel.namelist()
        _require("autograde/__init__.py" in expected and len(names) == len(set(names))
                 and set(names) == records | expected.keys()
                 and all(wheel.getinfo(name).file_size == len(data) and wheel.read(name) == data
                         for name, data in expected.items())
                 and all(wheel.getinfo(n).file_size <= (1 << 20) for n in records), ERROR)
        details = {name: wheel.read(name) for name in records}
        _records(expected | details, False)
        return {name: digest(details[name]) for name in sorted(meta)}


def compare(old, new):
    """Restrict continuity to a stable deployment, front-end and dependency boundary."""
    _require(all(k in old and k in new for k in REQUIRED), ERROR)
    delta = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
    generated = {"RELEASE.json", "SHA256SUMS", MANIFEST, WHEEL}
    review = [k for k in delta if k not in generated and not (
        k.startswith(CODE) and re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*\.py", k[len(CODE):]))]
    _require(not review, "기준판과 설치 입력이 다릅니다. 새 명세·고지 검토가 필요합니다. " +
             ", ".join(repr(s)[:150] for s in review[:5]))
    _require(installed_metadata(old) == installed_metadata(new),
             "서버 패키지의 메타데이터 또는 실행 항목이 달라졌습니다. 새 명세를 작성하세요.")
    return dict(inputs={k: digest(new[k]) for k in REQUIRED},
                shared_files=sum(new.get(k) == data for k, data in old.items()),
                old_wheel=digest(old[WHEEL]), new_wheel=digest(new[WHEEL]),
                python_changes=[dict(name=k, before=digest(old[k]) if k in old else None,
                                     after=digest(new[k]) if k in new else None)
                                for k in delta if k.startswith(CODE)])


def collect(media: Path, inventory: dict, folder: Path, pin: str):
    candidate.verify(folder, pin)
    _require(digest(prior.base.encode(inventory)) == prior.INVENTORY
             and inventory.get("release") == prior.VERSION and len(inventory["profiles"]) == 6, ERROR)
    prior._inputs(media)
    baseline = media / prior.source.intake.PORTAL
    legacy = prior._pinned(baseline / "release.json", prior.METADATA)
    portal = folder / "portal"
    meta = _object(_read(portal / "release.json", 8192))
    _check_pair(meta)
    _require(meta["source_commit"] != legacy["source_commit"] or legacy == meta, ERROR)
    inputs = _source(folder, meta["source_commit"])
    pairs = {}
    for ed in sorted(candidate.EDITIONS):
        old = read_edition(baseline, legacy, ed)
        new = read_edition(portal, meta, ed)
        manifest = _object(new[MANIFEST])
        # Two generated guides are compared to their installed baseline in compare().
        _require(manifest.keys() == inputs.keys() | GENERATED
                 and all(manifest[k] == v for k, v in inputs.items() if k not in {"README.md", "web/README.md"})
                 and digest(old[WHEEL]) == inventory["wheel"]["sha256"]
                 and digest(old[prior.ref.LAB]) == inventory["lab"]["sha256"], ERROR)
        data = compare(old, new)
        for row in inventory["profiles"].values():
            if row["edition"] == ed:
                _require(row["installer_sha256"] == legacy["editions"][ed]["zip_sha256"]
                         and data["inputs"][LOCK] == row["lock_sha256"]
                         and data["inputs"][prior.ref.REQUIREMENTS] == row["requirements_sha256"], ERROR)
        pairs[ed] = dict(data, installer=meta["editions"][ed]["zip_sha256"])
    candidate.verify(folder, pin)
    first, second = pairs.values()
    _require(first["python_changes"] == second["python_changes"] and first["new_wheel"] == second["new_wheel"], ERROR)
    return dict(source_commit=meta["source_commit"], candidate_sha256=pin, editions=pairs,
                offline_inputs_unchanged=True, school_delivery_verified=False, production_approved=False)
