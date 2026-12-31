"""R10.49.19 handoff boundaries, using only temporary synthetic input files."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

from test_institution_setup import zipped

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_web_vendor_release as release, build_vendor_setup as setup
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Mac or Ubuntu institutional release host")
OLD = "Autograde-Python-Setup-R10.49.18.zip"
EDITIONS = ("standard", "google")
TARGETS = ("macos-arm64", "ubuntu-amd64")
offline = release.offline
web = release.classroom.web


def digest(raw):
    return sha256(raw).hexdigest()


def test_approved_installation_update_and_setup_editions_are_the_same():
    assert release.NAME == setup.SERVER
    assert release.PREVIOUS == setup.previous.PREVIOUS_SETUP
    assert release.EVIDENCE.keys() == release.update.WEB_VENDOR.keys() == set(EDITIONS)
    assert release.update.WEB_VENDOR == setup.KITS
    assert set(release.previous.OFFLINE) == {f"{ed}/{t}.zip" for ed in EDITIONS for t in TARGETS}
    for edition in EDITIONS:
        kit = offline.WEB_RELEASES[f"{release.RELEASE}-{edition}"]
        assert kit.kit == setup.KITS[edition]
        assert kit.google == (edition == "google")
        assert kit.checker == setup.CHECKS["Autograde-Classroom-Check.pyz"]


@pytest.mark.parametrize("args", [
    ["--operations", "ops", "--output", release.NAME],
    ["--run", "run", "--check", release.NAME],
    ["--run", "run", "--operations", "ops"],
    ["--run", "run", "--operations", "ops", "--check", release.NAME, "--output", release.NAME],
    ["--run", "run", "--operations", "ops", "--out", release.NAME],
])
def test_cli_requires_both_inputs_and_one_explicit_mode(tmp_path, args):
    for name in ("run", "ops"):
        (tmp_path / name).mkdir()
    result = subprocess.run([sys.executable, "-ISB", release.__file__, *args],
                            cwd=tmp_path, text=True, capture_output=True)
    assert result.returncode == 2 and "usage:" in result.stderr
    assert not (tmp_path / release.NAME).exists()


@pytest.mark.parametrize("option", ["--run", "--operations"])
@pytest.mark.parametrize("link", ["root", "parent"])
def test_cli_rejects_linked_inputs_before_building(tmp_path, option, link):
    root = tmp_path.resolve()
    source = root / "src"
    source.mkdir()
    (source / "ops").mkdir()
    (root / "alias").symlink_to(source, target_is_directory=True)
    args = {"--run": "src", "--operations": "src/ops"}
    args[option] = "alias" if link == "root" else "alias/ops"
    result = subprocess.run([sys.executable, "-ISB", release.__file__,
                             "--run", args["--run"], "--operations", args["--operations"],
                             "--output", release.NAME], cwd=root, text=True, capture_output=True)
    assert result.returncode == 2 and option in result.stderr and "실제 원본 폴더" in result.stderr
    assert not (root / release.NAME).exists()


def test_source_path_accepts_an_ordinary_relative_parent(tmp_path, monkeypatch):
    (tmp_path / "work").mkdir()
    (tmp_path / "output").mkdir()
    monkeypatch.chdir(tmp_path / "work")
    assert release.source_folder("../output") == tmp_path.resolve() / "output"


def previous_setup(ops, monkeypatch, *, damage=None):
    # The historical delivery also contained files that must never be inherited.
    files = {"README.md": b"old guide", "standard/private.txt": b"irrelevant"}
    for arch in ("arm64", "amd64"):
        binary = f"{arch} grader".encode()
        monkeypatch.setitem(web.host.GRADERS, arch, digest(binary))
        files[f"{arch}/Autograde-Python-Grader-linux-{arch}.pyz"] = b"changed" if damage == arch else binary
        files[f"{arch}/GRADER.md"] = f"{arch} guide".encode()
    inner = zipped(files)
    monkeypatch.setitem(release.previous.CHECKS, release.previous.SERVER, digest(inner))
    outer = zipped({release.previous.SERVER: inner + (b"changed" if damage == "inner" else b""),
                    "setup.py": b"old operator script"})
    monkeypatch.setattr(release, "PREVIOUS", digest(outer))
    (ops / OLD).write_bytes(outer + (b"changed" if damage == "outer" else b""))


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    run, ops = root / "새 설치본", root / "운영 원본"
    ops.mkdir()
    previous_setup(ops, monkeypatch)
    for edition in EDITIONS:
        folder = run / edition
        results = folder / "Autograde-Web-synthetic"
        results.mkdir(parents=True)
        kit = f"{edition} kit".encode()
        wrapper = zipped({"ubuntu_rehearsal_report.html": edition.encode()})
        label = f"{release.RELEASE}-{edition}"
        pins = offline.WebRelease(digest(kit), digest(wrapper), digest(b"checker"), edition == "google")
        monkeypatch.setitem(offline.WEB_RELEASES, label, pins)
        monkeypatch.setitem(web.EDITIONS, pins.kit, edition)
        monkeypatch.setitem(release.update.WEB_VENDOR, edition, pins.kit)
        (folder / offline.KIT).write_bytes(kit)
        (folder / offline.WEB).write_bytes(wrapper)
        evidence = f"{edition} record".encode()
        monkeypatch.setitem(release.EVIDENCE, edition, digest(evidence))
        (results / "classroom-20.json").write_bytes(evidence)
        (results / "classroom-20.html").write_text(f"{edition} passed")
        for target in TARGETS:
            key = f"{edition}/{target}.zip"
            bundle = ops / "offline" / key
            bundle.parent.mkdir(parents=True, exist_ok=True)
            bundle.write_bytes(key.encode())
            monkeypatch.setitem(release.previous.OFFLINE, key, digest(key.encode()))

    # Keep real source reads, pin validation, edition checks, result comparison,
    # archive construction and publication. Stub the three external computations.
    def identify(folder):
        pin = digest((folder / offline.KIT).read_bytes())
        return (next((key for key, row in offline.WEB_RELEASES.items() if row.kit == pin), None),)

    def render(record, profile, template, status):
        return template == profile["release"] and not status, template + " passed"

    def inventory(bundle, candidate, *, kit):
        assert candidate == release.HERE / "deploy/web_vendor"
        assert kit == run / bundle.parent.name / offline.KIT
        return kit.read_bytes() + b":" + bundle.read_bytes()

    monkeypatch.setattr(offline, "reviewed_release", identify)
    monkeypatch.setattr(web.report, "render", render)
    monkeypatch.setattr(release.inventory, "build", inventory)
    return run, ops, root / release.NAME


def test_deterministic_handoff_only_contains_reviewed_inputs(inputs):
    run, ops, out = inputs
    pin = release.build(run, ops, out)
    info = out.stat()
    assert info.st_mode & 0o777 == 0o600
    assert release.build(run, ops, out, check=True) == pin == digest(out.read_bytes())
    assert (out.stat().st_ino, out.stat().st_mtime_ns) == (info.st_ino, info.st_mtime_ns)
    with ZipFile(out) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
        assert len(files) == len(archive.namelist()) == 22
    assert files.pop("SHA256SUMS") == release.classroom.checksums(files)
    assert "private.txt" not in "".join(files) and "setup.py" not in files
    update = files["UPDATE.md"].decode()
    assert "server/INSTALL.md" in update and "web-vendor-r10.49.18-r10.49.19" in update
    assert "## 6. 검수 후" in update and "## 3." not in update
    assert files["prepare.py"] == (release.HERE / "prepare_python_feedback_update.py").read_bytes()
    for edition in EDITIONS:
        assert files[f"{edition}/{offline.KIT}"] == f"{edition} kit".encode()
        assert files[f"{edition}/classroom-20.json"] == f"{edition} record".encode()
        for target in TARGETS:
            key = f"{edition}/{target}.zip"
            assert files["inventory/" + key] == f"{edition} kit:{key}".encode()
    for arch in ("arm64", "amd64"):
        assert files[f"{arch}/GRADER.md"] == f"{arch} guide".encode()
        assert files[f"{arch}/Autograde-Python-Grader-linux-{arch}.pyz"] == f"{arch} grader".encode()


@pytest.mark.parametrize("edition", EDITIONS)
@pytest.mark.parametrize("part", ["update", offline.KIT, offline.WEB, "classroom-20.json", "classroom-20.html"])
def test_edition_or_rehearsal_mismatch_does_not_publish(inputs, monkeypatch, edition, part):
    run, ops, out = inputs
    other = "google" if edition == "standard" else "standard"
    if part == "update":
        monkeypatch.setitem(release.update.WEB_VENDOR, edition, release.update.WEB_VENDOR[other])
    else:
        name = "Autograde-Web-synthetic/" + part if part.startswith("classroom") else part
        (run / edition / name).write_bytes((run / other / name).read_bytes())
    with pytest.raises(ValueError):
        release.build(run, ops, out)
    assert not out.exists()


@pytest.mark.parametrize("edition", EDITIONS)
@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("mix", ["edition", "target", "tamper", "symlink", "hardlink"])
def test_wrong_dependency_pack_is_rejected(inputs, edition, target, mix):
    run, ops, out = inputs
    path = ops / "offline" / edition / f"{target}.zip"
    if mix == "edition":
        alt = "google" if edition == "standard" else "standard"
        path.write_bytes((path.parent.parent / alt / path.name).read_bytes())
    elif mix == "target":
        alt = "macos-arm64" if target == "ubuntu-amd64" else "ubuntu-amd64"
        path.write_bytes(path.with_name(alt + ".zip").read_bytes())
    elif mix == "tamper":
        path.write_bytes(b"damaged")
    elif mix == "symlink":
        path.symlink_to(path.rename(path.with_suffix(".bak")))
    else:
        os.link(path, path.with_suffix(".bak"))
    with pytest.raises(offline.Stop if mix in ("symlink", "hardlink") else ValueError):
        release.build(run, ops, out)
    assert not out.exists()


@pytest.mark.parametrize("damage", ["outer", "inner", "amd64", "arm64"])
def test_nested_previous_delivery_and_both_grader_pins_are_enforced(inputs, monkeypatch, damage):
    run, ops, out = inputs
    previous_setup(ops, monkeypatch, damage=damage)
    with pytest.raises(ValueError):
        release.build(run, ops, out)
    assert not out.exists()


def test_output_and_check_never_overwrite_or_follow_an_alias(inputs):
    run, ops, out = inputs
    with pytest.raises(ValueError):
        release.build(run, ops, out.with_name("old.zip"))
    out.write_bytes(b"operator data")
    with pytest.raises(FileExistsError):
        release.build(run, ops, out)
    with pytest.raises(ValueError):
        release.build(run, ops, out, check=True)
    alias = out.parent / "alias"
    alias.symlink_to(out.parent, target_is_directory=True)
    for check in (True, False):
        with pytest.raises(ValueError):
            release.build(run, ops, alias / out.name, check=check)
    assert out.read_bytes() == b"operator data"
