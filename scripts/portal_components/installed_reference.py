"""Build the expected Installed-Pack metadata from immutable inputs, without installing packages."""
from hashlib import sha256
from io import BytesIO
import tarfile
from zipfile import ZipFile

from scripts import build_portal_offline as offline, history_components as history
from scripts.installation_review import python_env, web
from scripts.installed_pack import cli
from scripts.qa_files import _read, _require

ERROR = "설치 원본과 패키지별 명세 지문을 확인하세요."
FALLBACK = ("@emnapi/runtime", "@img/sharp-wasm32")


def _python(body, application=False):
    with ZipFile(BytesIO(body)) as wheel:
        entry, = (f for f in wheel.infolist() if f.filename.endswith(".dist-info/METADATA"))
        _require(0 < entry.file_size <= 1 << 20 and entry.filename.count("/") == 1, ERROR)
        raw = wheel.read(entry)
    name, version, license_name = python_env._metadata(raw)
    _require(application == (name == "school-autograde"), ERROR)
    return dict(ecosystem="python", dev=False, optional=False, first_party=application, status="present",
                path="lib/python3.12/site-packages/" + entry.filename.split("/")[0], name=name, version=version,
                license=license_name, manifest_sha256=sha256(raw).hexdigest())


def _npm_manifest(body, expected):
    # The archive has already been checked against the platform and its pinned tarball SHA.
    with tarfile.open(fileobj=BytesIO(body), mode="r:gz") as bundle:
        member, = (f for f in bundle if f.name.partition("/")[2] == "package.json")
        _require(member.isfile() and 0 < member.size <= 1 << 20, ERROR)
        with bundle.extractfile(member) as part:
            raw = part.read()
    info = web._json(raw)
    _require((info["name"], info["version"]) == (expected["name"], expected["version"]), ERROR)
    return sha256(raw).hexdigest()


def reference(media, inv, key):
    profile = inv["profiles"][key]
    edition, target = profile["edition"], profile["target"]
    _require(key == edition + "-" + target and inv["release"] == history.VERSION, ERROR)
    portal = history.source.intake
    raw = _read(media / portal.PORTAL / portal.server(edition), 16 << 20)
    _require(sha256(raw).hexdigest() == profile["installer_sha256"] == history.release.INSTALLERS[edition, 2], ERROR)
    files = history.ref.verified_server(BytesIO(raw), edition, history.release.ARCHIVES[edition])
    python = [_python(files[history.ref.WHEEL], True)]
    npm = web._expected(files[history.ref.LOCK], files["source/web/package.json"])
    raw, pin = offline._bundle(media, edition, target)
    _require(profile["bundle_sha256"] == pin, ERROR)
    with ZipFile(BytesIO(raw)) as bundle:
        for digest, item in offline._packages(bundle, inv, profile).items():
            body = bundle.read(item["member"])
            _require(sha256(body).hexdigest() == digest, ERROR)
            package = inv["packages"][digest]
            if package["ecosystem"] == "npm":
                row = npm[package["path"]]
                _require(row["integrity"] == package["integrity"] and not row["manifest_sha256"], ERROR)
                row.update(status="present", manifest_sha256=_npm_manifest(body, row))
            else:
                row = _python(body)
                _require(row["name"] == package["name"] and row["version"] == package["version"], ERROR)
                python.append(row)
    _require(len(python) == profile["python"] + 1 and sum(bool(r["manifest_sha256"]) for r in npm.values()) == 68
             and all(r["manifest_sha256"] or r["optional"] for r in npm.values()), ERROR)
    # Pip is an installation tool. Reserve its position for stable component references
    # but do not fix or claim a pip version from a different machine.
    python.append(dict(ecosystem="python", first_party=False, name="pip", version="0", role="installer",
                       status="tool", dev=False, optional=False, path="", license="", manifest_sha256="0" * 64))
    rows = sorted(python, key=lambda r: r["name"]) + [
        dict(r, ecosystem="npm", first_party=False) for r in npm.values()]
    spec = dict(edition=edition, target=target, installer=profile["installer_sha256"], reference=profile["bom_sha256"])
    bom = cli.inventory(rows, spec, history.VERSION)
    bom["components"] = [c for c in bom["components"] if c["purl"] != "pkg:pypi/pip@0"]
    _require(len(bom["components"]) == profile["python"] + 68, ERROR)
    return bom
