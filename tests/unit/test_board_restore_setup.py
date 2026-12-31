"""Reject incompatible classroom replacements before touching any live deployment."""
from hashlib import sha256
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("fcntl", reason="POSIX Ubuntu restore helper")
from scripts.portal_installer import restore_setup as tool, transfer_check, transfer_review
from scripts.ubuntu_release import BOARD, COURSE, resolve


SOURCE = "1" * 32
REPLACEMENT = "2" * 32
ARCHIVE = "3" * 64
ORIGIN = transfer_check.digest(["autograde-transfer-v1", ARCHIVE, SOURCE])


def fixture(edition="standard", cpu="arm64", rubrics=False):
    # Build the report independently, using the existing source-server utility's
    # canonical encoding rather than the replacement helper under test.
    inputs = SimpleNamespace(edition=edition, arch=cpu, image="classroom@sha256:" + "a" * 64)
    profile = dict(installation_id="lab", install_dir="/srv/lab", instructor_rubric_web_enabled=rubrics,
                   google_client_enabled=edition == "google", runner_image=inputs.image)
    manifest = resolve(BOARD).manifests[edition]
    key = transfer_check.digest(["/srv/lab", "lab-" + manifest[:16], manifest, inputs.image, rubrics])
    transfer = dict(schema=1, phase="source", machine=ORIGIN, origin=ORIGIN, archive=ARCHIVE, source_check="4" * 64,
                    content="5" * 64, production_approved=False, counts=dict(receipts=3, results=2, published=1),
                    installation=dict(release=BOARD, edition=edition, cpu=cpu, rubrics=rubrics, configuration=key))
    return dict(version=2, transfer=transfer, publications=dict.fromkeys(transfer_review.GROUPS, "6" * 64)), \
        inputs, profile, manifest


def write_report(folder, data):
    raw = data if isinstance(data, bytes) else transfer_check.base.canonical(data)
    file = folder.resolve() / "source.json"
    file.write_bytes(raw)
    file.chmod(0o600)
    return file, sha256(raw).hexdigest()


@pytest.fixture(autouse=True)
def bundled_release(monkeypatch):
    # The zipapp specializes the vendored installer's historical default at build time.
    monkeypatch.setattr(tool.setup.media, "RELEASE", BOARD)


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("cpu", ["arm64", "amd64"])
@pytest.mark.parametrize("rubrics", [False, True])
def test_compatible_source_and_new_machine(tmp_path, edition, cpu, rubrics):
    doc, inputs, profile, manifest = fixture(edition, cpu, rubrics)
    file, pin = write_report(tmp_path, doc)
    data = tool.source_report(file, pin)
    assert data == doc["transfer"]
    tool.match(data, inputs, profile, manifest, REPLACEMENT)
    assert sha256(file.read_bytes()).hexdigest() == pin


@pytest.mark.parametrize("field,value", [
    ("version", 2.0), ("version", 1), ("unexpected", 1), ("publications.grades", "a" * 63),
    ("publications.new", "b" * 64), ("publications.results", 4), ("publications", {}),
    ("transfer.schema", True), ("transfer.phase", "target"), ("transfer.phase", "restored"),
    ("transfer.production_approved", 0), ("transfer.production_approved", True),
    ("transfer.machine", "b" * 64), ("transfer.origin", "b" * 64), ("transfer.archive", "c" * 65),
    ("transfer.source_check", "G" * 64), ("transfer.content", None), ("transfer.counts.receipts", True),
    ("transfer.counts.published", -1), ("transfer.counts.results", 1.0), ("transfer.counts", {}),
    ("transfer.counts.extra", 0), ("transfer.unknown", False),
])
def test_altered_report_rejected_even_with_corresponding_pin(tmp_path, field, value):
    doc, *_ = fixture()
    names = field.split(".")
    row = doc
    for k in names[:-1]:
        row = row[k]
    row[names[-1]] = value
    path, pin = write_report(tmp_path, doc)
    with pytest.raises(tool.Stop, match="^source$"):
        tool.source_report(path, pin)


@pytest.mark.parametrize("issue", [
    "duplicate", "oversize", "wrong-pin", "uppercase-pin", "relative", "parent-link", "symlink", "hardlink",
    "public", "foreign", "malformed",
])
def test_untrusted_source_is_preserved(tmp_path, issue, monkeypatch):
    folder = tmp_path.resolve()
    doc, *_ = fixture()
    raw = transfer_check.base.canonical(doc)
    if issue == "duplicate":
        raw = b'{"version":2,' + raw[1:]
    elif issue == "oversize":
        raw += b" " * 8192
    elif issue == "malformed":
        raw = raw[:-1]
    original, pin = write_report(folder, raw)
    path = original
    if issue == "wrong-pin":
        pin = "f" * 64
    elif issue == "uppercase-pin":
        pin = pin.upper()
    elif issue == "relative":
        monkeypatch.chdir(folder)
        path = Path("source.json")
    elif issue == "parent-link":
        (folder / "link").symlink_to(folder, target_is_directory=True)
        path = folder / "link/source.json"
    elif issue == "symlink":
        path = folder / "link"
        path.symlink_to(original)
    elif issue == "hardlink":
        path = folder / "hard"
        path.hardlink_to(original)
    elif issue == "public":
        original.chmod(0o640)
    elif issue == "foreign":
        uid = original.stat().st_uid
        monkeypatch.setattr(tool.os, "getuid", lambda: uid + 1)
    with pytest.raises(ValueError):
        tool.source_report(path, pin)
    assert original.read_bytes() == raw


@pytest.mark.parametrize("machine", [SOURCE, "0" * 32, "", "1" * 31, "A" * 32, "1" * 33, "2" * 32 + "\n"])
def test_source_machine_or_bad_id_rejected(machine):
    doc, inputs, profile, manifest = fixture()
    with pytest.raises(tool.Stop, match="^machine$"):
        tool.match(doc["transfer"], inputs, profile, manifest, machine)


@pytest.mark.parametrize("field", [
    "edition", "cpu", "release", "rubrics", "typed-rubrics", "typed-source", "installation_id", "install_dir",
    "image", "manifest", "more", "configuration",
])
def test_all_settings_must_match_source(field):
    doc, inputs, profile, manifest = fixture()
    source = doc["transfer"]
    if field == "edition":
        inputs.edition = "google"
    elif field == "cpu":
        inputs.arch = "amd64"
    elif field == "release":
        source["installation"]["release"] = COURSE
    elif field in ("rubrics", "typed-rubrics"):
        profile["instructor_rubric_web_enabled"] = True if field == "rubrics" else 0
    elif field == "typed-source":
        source["installation"]["rubrics"] = 0
    elif field in ("installation_id", "install_dir"):
        profile[field] += "-other"
    elif field == "image":
        inputs.image += "1"
    elif field == "manifest":
        manifest = manifest[:16] + "0" * 48
    else:
        source["installation"][field] = "8" * 64
    with pytest.raises(tool.Stop, match="^configuration$"):
        tool.match(source, inputs, profile, manifest, REPLACEMENT)


def test_setup_lock_is_exclusive_and_released_on_error(tmp_path):
    folder = tmp_path.resolve()
    with pytest.raises(RuntimeError, match="interrupted"):
        with tool.lock(folder):
            with pytest.raises(tool.Stop, match="^busy$"):
                with tool.lock(folder):
                    pytest.fail("second caller acquired the same lock")
            raise RuntimeError("interrupted")
    with tool.lock(folder):
        assert not list(folder.iterdir())


def test_setup_lock_cannot_traverse_aliases(tmp_path):
    parent = tmp_path.resolve()
    (parent / "setup").mkdir()
    link = parent / "alias"
    link.symlink_to(parent, target_is_directory=True)
    for path in (link, link / "setup"):
        with pytest.raises((tool.Stop, OSError)):
            with tool.lock(path):
                pytest.fail("accepted an alias")


@pytest.mark.parametrize("target,mode", [
    ("file", 0o400), ("file", 0o700), ("file", 0o1600), ("parent", 0o500), ("parent", 0o750), ("parent", 0o1700),
])
def test_parent_and_report_have_exact_private_modes(tmp_path, target, mode):
    parent = tmp_path.resolve() / "private"
    parent.mkdir(mode=0o700)
    path, pin = write_report(parent, fixture()[0])
    item = path if target == "file" else parent
    item.chmod(mode)
    try:
        with pytest.raises(tool.Stop, match="^source$"):
            tool.source_report(path, pin)
        assert sha256(path.read_bytes()).hexdigest() == pin
    finally:
        item.chmod(0o600 if target == "file" else 0o700)


@pytest.fixture
def pending(tmp_path):
    folder = tmp_path.resolve() / "replacement"
    folder.mkdir(mode=0o700)
    for name in ("data", "run"):
        (folder / name).mkdir(mode=0o700)
    src = tmp_path.resolve() / "source"
    src.mkdir(mode=0o700)
    doc = dict(status="restore-pending", for_restore=True, source_manifest={"main.py": "1" * 64})
    deploy = Mock(spec=["installed", "source_files", "_check_installed_copy"])
    deploy.installed.return_value = (folder, doc)
    deploy.source_files.return_value = doc["source_manifest"].copy()
    return folder, deploy, {"install_dir": str(folder)}, src


def test_pending_is_read_only_and_checks_installed_copy(pending):
    folder, deploy, profile, src = pending
    state = deploy.installed.return_value[1]
    assert tool.pending(*pending) == "restore-pending"
    deploy.installed.assert_called_once_with(profile, allow_pending=True)
    deploy.source_files.assert_called_once_with(src)
    deploy._check_installed_copy.assert_called_once_with(folder, profile, state, state["source_manifest"])
    assert not list((folder / "data").iterdir()) and not list((folder / "run").iterdir())


@pytest.mark.parametrize("name", ["", "data", "run"])
@pytest.mark.parametrize("fault", ["symlink", "public", "foreign"])
def test_pending_requires_real_private_owned_directories(pending, name, fault, monkeypatch):
    target = pending[0] / name
    if fault == "symlink":
        alias = target.with_name("real")
        target.rename(alias)
        target.symlink_to(alias, target_is_directory=True)
    elif fault == "public":
        target.chmod(0o750)
    else:
        stat = Path.stat

        def foreign(self, *args, **kwargs):
            original = stat(self, *args, **kwargs)
            if self == target:
                return SimpleNamespace(st_uid=original.st_uid + 1, st_mode=original.st_mode)
            return original
        monkeypatch.setattr(Path, "stat", foreign)
    with pytest.raises(tool.Stop, match="^existing$"):
        tool.pending(*pending)
    pending[1].installed.assert_not_called()


@pytest.mark.parametrize("marker", ["run/supervisor.lock", "run/control.sock", "run/upgrade.json", "data/score.csv"])
@pytest.mark.parametrize("dangling", [True, False])
def test_pending_refuses_data_or_active_markers_without_removing_them(pending, marker, dangling):
    path = pending[0] / marker
    if dangling:
        path.symlink_to(path.parent / "nonexistent")
    else:
        path.write_bytes(b"preserve")
    with pytest.raises(tool.Stop, match="^existing$"):
        tool.pending(*pending)
    assert path.is_symlink() if dangling else path.read_bytes() == b"preserve"
    pending[1]._check_installed_copy.assert_not_called()


@pytest.mark.parametrize("fault", ["status", "flag", "manifest", "path", "installed-copy"])
def test_pending_never_treats_modified_or_live_installation_as_fresh(pending, fault):
    folder, deploy, _, src = pending
    state = deploy.installed.return_value[1]
    if fault == "status":
        state["status"] = "installed"
    elif fault == "flag":
        state["for_restore"] = 1
    elif fault == "manifest":
        state["source_manifest"]["main.py"] = "0" * 64
    elif fault == "path":
        deploy.installed.return_value = src, state
    else:
        deploy._check_installed_copy.side_effect = ValueError("changed")
    with pytest.raises(ValueError):
        tool.pending(*pending)
    assert folder.is_dir() and not list((folder / "data").iterdir())


def test_report_must_also_be_owned_when_its_parent_is_private(tmp_path, monkeypatch):
    file, pin = write_report(tmp_path, fixture()[0])
    previous = os.fstat

    def changed_owner(fd):
        info = previous(fd)
        return SimpleNamespace(st_uid=info.st_uid + 1, st_mode=info.st_mode)

    # Leave the lower-level descriptor and path identity checks intact.
    monkeypatch.setattr(tool, "os", SimpleNamespace(getuid=os.getuid, fstat=changed_owner))
    with pytest.raises(tool.Stop, match="^source$"):
        tool.source_report(file, pin)


@pytest.mark.parametrize("edition", ["google", "standard"])
def test_login_switch_must_match_media_before_installation(tmp_path, edition):
    folder = tmp_path.resolve()
    _, inputs, profile, _ = fixture(edition)
    root = folder / "replacement"
    profile.update(deployment="institution", platform="ubuntu", http_server="uvicorn-asgi",
                   instructor_assignment_languages="python", web_url="https://lab.invalid",
                   api_url="https://api.lab.invalid", tls_certificate="server.pem",
                   tls_key="server.key", install_dir=str(root))
    assert tool.setup._check_config(profile, inputs, folder / "setup") == root
    profile["google_client_enabled"] = not profile["google_client_enabled"]
    with pytest.raises(ValueError):
        tool.setup._check_config(profile, inputs, folder / "setup")
    assert not root.exists()


def test_setup_directory_replaced_during_lock_is_not_used(tmp_path, monkeypatch):
    import fcntl

    directory = tmp_path.resolve() / "setup"
    directory.mkdir(mode=0o700)
    previous = fcntl.flock

    def replace(fd, operation):
        previous(fd, operation)
        directory.rename(directory.with_name("original"))
        directory.mkdir(mode=0o700)

    monkeypatch.setattr(fcntl, "flock", replace)
    with pytest.raises(tool.Stop, match="^changed$"):
        with tool.lock(directory):
            pytest.fail("lock belongs to a different directory")
    assert directory.is_dir() and directory.with_name("original").is_dir()
