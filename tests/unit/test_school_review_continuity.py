"""Small offline portal pairs. Update outer hashes deliberately to test inner consistency."""
from base64 import urlsafe_b64encode
from hashlib import sha256
from io import BytesIO
import json
import sys
import tarfile
from zipfile import ZipFile, ZipInfo

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Portal packaging targets POSIX hosts.", allow_module_level=True)

from scripts.portal_installer.prepare import ROOT
from scripts.school_review import continuity as trial

digest = trial.digest
encode = trial.candidate._json
INFO = trial.WHEEL.split("/")[-1].split("-py3-")[0] + ".dist-info/"
META = ("METADATA", "WHEEL", "top_level.txt", "entry_points.txt")
INIT = trial.CODE + "__init__.py"


def zipped(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, data in files.items():
            archive.writestr(ZipInfo(name), data)
    return stream.getvalue()


def package(code=b"old", change=None, defect=None):
    source = {path: path.encode() for path in trial.REQUIRED}
    source[INIT] = code
    source.update(change or {})
    wheel = {name.removeprefix("source/src/"): data for name, data in source.items() if name.startswith(trial.CODE)}
    wheel.update({INFO + name: name.encode() for name in META})
    if defect == "payload":
        wheel["autograde/__init__.py"] = b"other revision"
    if defect == "additional":
        wheel["additional.py"] = b"not in source"
    if defect in META:
        wheel[INFO + defect] = b"new configuration"
    record = INFO + "RECORD"
    rows = []
    for name, data in wheel.items():
        pin = urlsafe_b64encode(sha256(data).digest()).rstrip(b"=").decode()
        rows.append(f"{name},sha256={pin},{len(data)}\n")
    wheel[record] = ("".join(rows) + f"{record},,\n").encode()
    if defect == "record":
        wheel[record] = wheel[record].replace(b"sha256=", b"sha256=0", 1)
    source[trial.WHEEL] = zipped(wheel)
    return source


@pytest.mark.parametrize("defect", ("payload", "additional", "record", *META))
def test_reject_disagreement_in_installed_payload_or_entry_points(defect):
    with pytest.raises(ValueError):
        trial.compare(package(), package(defect=defect))


@pytest.mark.parametrize("name", (*trial.REQUIRED, "source/web/page.tsx", "source/scripts/deploy.sh",
                                  "source/docs/operations/guide.md", trial.CODE + "style.css",
                                  trial.CODE + "workshops/new.py"))
def test_only_first_party_module_changes_can_be_listed_without_reinventory(name):
    with pytest.raises(ValueError):
        trial.compare(package(), package(change={name: b"changed"}))


def edition_zip(folder, edition, commit, defect):
    files = package(b"new" if commit.startswith("b") else b"old")
    manifest = {name.removeprefix("source/"): digest(data) for name, data in files.items()}
    if defect == "manifest":
        manifest["src/autograde/__init__.py"] = "0" * 64
    files[trial.MANIFEST] = encode(manifest)
    metadata = dict(schema="autograde.python-installation.v1", source_commit=commit, modified=False, trial=True,
                    production_approved=False, source_files=len(manifest), wheel_sha256=digest(files[trial.WHEEL]),
                    manifest_sha256=digest(files[trial.MANIFEST]),
                    requirements_sha256=digest(files[trial.prior.ref.REQUIREMENTS]))
    if (edition == "google") != (defect == "edition"):
        metadata["google_client_available"] = True
    if defect in metadata:
        metadata[defect] = "0" * 64
    files["RELEASE.json"] = encode(metadata)
    files["START-HERE.md"] = edition.encode()
    files["SHA256SUMS"] = "".join(f"{digest(data)}  {name}\n" for name, data in sorted(files.items())).encode()
    compressed = BytesIO()
    with tarfile.open(mode="w:gz", fileobj=compressed) as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(ROOT + "/" + name)
            info.size = len(data)
            tar.addfile(info, BytesIO(data))
    server = compressed.getvalue()
    main = (trial.candidate.ROOT / trial.TEMPLATE).read_bytes().replace(b"@EDITION@", edition.encode())
    members = {edition + ".tar.gz": server, "__main__.py": main.replace(b"@DIGEST@", digest(server).encode())}
    if defect == "launcher":
        members["__main__.py"] += b"# different launcher"
    if defect == "extra":
        members["another.txt"] = b"extra"
    raw = zipped(members)
    name = f"Autograde-Portal-{edition}.zip"
    (folder / name).write_bytes(raw)
    return dict(file=name, zip_sha256=digest(raw), server_sha256=digest(server),
                wheel_sha256=digest(files[trial.WHEEL]), manifest_sha256=digest(files[trial.MANIFEST]))


def pair(folder, commit, defect=None):
    folder.mkdir(parents=True)
    editions = {ed: edition_zip(folder, ed, commit, defect if ed == "google" else None)
                for ed in ("standard", "google")}
    meta = dict(source_commit=commit, trial=True, production_approved=False, modified=False, editions=editions)
    (folder / "release.json").write_bytes(encode(meta))
    return meta


@pytest.mark.parametrize("defect", ("schema", "edition", "requirements_sha256", "source_commit", "source_files",
                                    "manifest", "modified", "launcher", "extra", "production_approved"))
def test_reject_resealed_installer_mismatches(tmp_path, defect):
    folder = tmp_path.resolve() / "portal"
    meta = pair(folder, "b" * 40, defect)
    with pytest.raises(ValueError):
        trial.read_edition(folder, meta, "google")


@pytest.mark.parametrize("key,value", [("editions", {"google": {}}), ("source_commit", None),
                                       ("modified", True), ("production_approved", True)])
def test_reject_invalid_pair_before_opening_installers(tmp_path, key, value):
    meta = dict(trial=True, production_approved=False, modified=False, source_commit="a"*40,
                editions={"google": {}, "standard": {}})
    meta[key] = value
    with pytest.raises(ValueError):
        trial.read_edition(tmp_path, meta, "google")


def supply(media, monkeypatch):
    folder = media / trial.prior.source.intake.PORTAL
    meta = pair(folder, "a" * 40)
    # Supply only the external roots of trust. Exercise all candidate and archive readers.
    monkeypatch.setattr(trial.prior, "_inputs", lambda path: None)
    monkeypatch.setattr(trial.prior, "METADATA", digest(encode(meta)))
    old = package()
    profiles = {ed + "-" + target: dict(edition=ed, target=target, source_commit=meta["source_commit"],
                installer_sha256=meta["editions"][ed]["zip_sha256"], lock_sha256=digest(old[trial.LOCK]),
                requirements_sha256=digest(old[trial.prior.ref.REQUIREMENTS]))
                for ed in meta["editions"] for target in ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")}
    inventory = dict(release=trial.prior.VERSION, profiles=profiles, wheel=dict(sha256=digest(old[trial.WHEEL])),
                     lab=dict(sha256=digest(old[trial.prior.ref.LAB])))
    monkeypatch.setattr(trial.prior, "INVENTORY", digest(trial.prior.base.encode(inventory)))
    return inventory


def candidate(folder, defect):
    commit = "b" * 40
    pair(folder / "portal", commit)
    (folder / "portal/START.html").write_bytes(b"guide")
    src = folder / "source"
    src.mkdir()
    bundle = f"# v2 git bundle\n{commit} refs/heads/main\n{commit} HEAD\n\nPACK".encode()
    if defect == "header":
        bundle = bundle.replace(commit.encode(), b"c" * 40)
    (src / "server.bundle").write_bytes(bundle)
    installed = {k.removeprefix("source/"): digest(data) for k, data in package(b"new").items()
                 if k.removeprefix("source/") not in trial.GENERATED}
    if defect == "installer":
        installed["src/autograde/__init__.py"] = "d" * 64
    inputs = dict(installation=installed, build={trial.TEMPLATE: digest((trial.candidate.ROOT / trial.TEMPLATE).read_bytes())})
    pin = digest(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode())
    counts = dict(inputs_sha256=pin, build_files=1, installation_files=len(installed))
    source = dict(counts, bundle_sha256=digest(bundle), source_commit=commit, synthetic_snapshot=True,
                  production_approved=False)
    if defect in source:
        source[defect] = "c" * 64
    (src / "source.json").write_bytes(encode(source))
    (src / "inputs.json").write_bytes(encode(dict(counts, inputs=inputs)))
    pins = {}
    for name, inventory in (("source", trial.candidate.SOURCE), ("portal", trial.candidate.MEDIA)):
        index = trial.candidate._inventory(folder / name, inventory)
        (folder / name / "SHA256SUMS").write_bytes(index)
        pins[name] = digest(index)
    return digest(encode(pins))


def test_two_synthetic_editions_match_but_never_approve(tmp_path, monkeypatch):
    media = tmp_path.resolve()
    inv = supply(media, monkeypatch)
    folder = media / "new"
    result = trial.collect(media, inv, folder, candidate(folder, None))
    assert result["offline_inputs_unchanged"] and not result["school_delivery_verified"]
    assert not result["production_approved"] and set(result["editions"]) == {"standard", "google"}
    for item in result["editions"].values():
        assert item["old_wheel"] != item["new_wheel"]
        assert item["python_changes"] == [dict(name=INIT, before=digest(b"old"), after=digest(b"new"))]


@pytest.mark.parametrize("defect", ("header", "installer", "source_commit", "bundle_sha256", "inputs_sha256",
                                    "production_approved", "installation_files", "profiles", "pin"))
def test_no_carryover_from_inconsistent_source_or_baseline(tmp_path, monkeypatch, defect):
    media = tmp_path.resolve()
    inv = supply(media, monkeypatch)
    folder = media / "new"
    pin = candidate(folder, defect)
    if defect == "profiles":
        inv["profiles"].clear()
    if defect == "pin":
        pin = "0" * 64
    with pytest.raises(ValueError):
        trial.collect(media, inv, folder, pin)
