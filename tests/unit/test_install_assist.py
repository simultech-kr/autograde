"""Exercise the offline install assistant against private, synthetic install trees."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

pytest.importorskip("fcntl")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_installer import install_assist as tool
finally:
    sys.path.pop(0)


RENDERED = {"pilot.csv": "mode,private\n", "config/nginx.conf": "listen 443;\n",
            "ide/institution.json": '{"institution":"demo"}'}
WORK_FILES = (".venv/pyvenv.cfg", "source/web/node_modules/index.js", "source/web/.next/trace")
SOURCE = {"web/package.json": b'{"private":true}', "service.py": b"# synthetic server"}
MANIFEST = {name: sha256(data).hexdigest() for name, data in SOURCE.items()}
DIGEST = sha256(json.dumps(MANIFEST, sort_keys=True).encode()).hexdigest()


def write(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if isinstance(data, dict):
        data = json.dumps(data).encode()
    path.write_bytes(data)


class Room:
    """Only the original kit loader, subprocess and deployment renderer are replaced."""

    def __init__(self, base):
        self.root = base / "portal"
        self.setup = base / "classroom-setup"
        self.media = base / "media"
        self.media.mkdir()
        self.config = self.setup / tool.original.PROFILE
        self.marker = self.setup / tool.CHECKPOINT
        self.record = self.root / "installation.json"
        self.profile = {"install_dir": str(self.root), "installation_id": "school", "web_url": "https://class.test"}
        write(self.config, self.profile)
        self.kit = tool.Kit(b"pyz", self.media / "app.zip", self.media / "runtime.zip",
                            "standard", "amd64", "grader", DIGEST, config=self.config.read_bytes())
        self.calls = []
        self.preflight = lambda: None
        self.install = lambda: self.populate("installed")

    def run(self, action):
        args = SimpleNamespace(action=action, kit=self.media, directory=self.setup)
        return tool.perform(args, "pin", {"standard": DIGEST})

    def blocked(self, action, code):
        with pytest.raises(tool.Interrupted) as error:
            self.run(action)
        assert error.value.detail["code"] == code
        return error.value.detail

    def populate(self, status):
        if not self.root.exists():
            self.root.mkdir(mode=0o700)
            for name in ("data", "logs", "run/nginx/body", "run/nginx/proxy"):
                (self.root / name).mkdir(parents=True)
            write(self.root / "deployment.json", self.profile)
            for name, body in RENDERED.items():
                write(self.root / name, body.encode())
            for name, data in SOURCE.items():
                write(self.root / "source" / name, data)
            write(self.root / "source/.autograde-source-manifest.json", MANIFEST)
            for name in WORK_FILES:
                write(self.root / name, b"cache")
            (self.root / ".venv/bin").mkdir()
            (self.root / ".venv/bin/python").symlink_to(sys.executable)
            (self.root / ".venv/lib").mkdir()
            (self.root / ".venv/lib64").symlink_to("lib")
            (self.root / "source/web/node_modules/.bin").mkdir()
            (self.root / "source/web/node_modules/.bin/build").symlink_to("../index.js")
        write(self.record, dict(status=status, source_manifest=MANIFEST, release_id="school-" + DIGEST[:16]))

    def fail(self):
        self.populate("failed")
        raise tool.Interrupted("web_signal", "SIGSEGV", "web_build")

    def invoke(self, kit, action, setup, root, descriptors):
        assert kit is self.kit and setup == self.setup and root == self.root
        self.calls.append(action)
        assert action in ("preflight", "install")
        assert len(descriptors) == 2
        for fd, directory in zip(descriptors, (setup, root if root.exists() else root.parent), strict=True):
            assert os.path.samestat(os.fstat(fd), directory.stat())
        if action == "preflight":
            self.preflight()
        else:
            self.install()


@pytest.fixture
def room(tmp_path, monkeypatch):
    room = Room(tmp_path.resolve())
    monkeypatch.setattr(tool, "load_kit", lambda *args: (room.kit, room.profile.copy()))
    monkeypatch.setattr(tool, "invoke", room.invoke)
    monkeypatch.setattr(tool, "render_installation", lambda *args: RENDERED.copy())
    return room


@pytest.fixture
def failed(room):
    room.install = room.fail
    detail = room.blocked("install", "web_signal")
    assert detail["stage"] == "web_build" and "retry" in detail["message"]
    assert room.calls == ["preflight", "install"]
    room.calls.clear()
    room.install = lambda: room.populate("installed")
    return room


def test_inspect_and_install_never_restart_an_installed_server(room):
    assert room.run("inspect") == "new"
    room.blocked("retry", "action")
    assert not room.root.exists() and not room.calls
    assert room.run("install") == "installed"
    write(room.root / "data/grades.db", b"private")
    assert room.run("inspect") == "already_installed"
    for action in ("install", "retry"):
        room.blocked(action, "already_installed")
    assert room.calls == ["preflight", "install"]
    assert (room.root / "data/grades.db").read_bytes() == b"private"
    assert not room.marker.exists()


def test_failed_install_requires_explicit_retry_and_keeps_settings(failed):
    marker = failed.marker.read_bytes()
    assert b"class.test" not in marker and os.fsencode(failed.root) not in marker
    assert not failed.marker.stat().st_mode & 0o077
    assert failed.run("inspect") == "retry_available"
    failed.blocked("install", "action")
    assert not failed.calls and failed.marker.read_bytes() == marker
    assert failed.run("retry") == "installed"
    assert failed.calls == ["preflight", "install"] and not failed.marker.exists()
    assert failed.config.read_bytes() == failed.kit.config
    assert failed.run("inspect") == "already_installed"


def test_second_failure_updates_only_previous_checkpoint(failed):
    before = failed.marker.read_bytes()

    def fail_again():
        write(failed.root / WORK_FILES[-1], b"second")
        failed.fail()

    failed.install = fail_again
    failed.blocked("retry", "web_signal")
    assert failed.marker.read_bytes() != before and failed.run("inspect") == "retry_available"
    failed.install = lambda: failed.populate("installed")
    assert failed.run("retry") == "installed"
    assert failed.calls == ["preflight", "install"] * 2 and not failed.marker.exists()


@pytest.mark.parametrize("when", ["after_load", "during_preflight"])
@pytest.mark.parametrize("action", ["install", "retry"])
def test_config_bytes_are_bound_to_validated_kit(request, room, when, action):
    if action == "retry":
        request.getfixturevalue("failed")
    changed = room.kit.config + b"\n"  # Parsed settings still match.
    if when == "after_load":
        write(room.config, changed)
    else:
        room.preflight = lambda: write(room.config, changed)
    room.blocked(action, "profile_changed")
    assert room.calls == ([] if when == "after_load" else ["preflight"])
    assert room.config.read_bytes() == changed


@pytest.mark.parametrize("name,code", [
    *[(name, "generated_changed") for name in (*RENDERED, "config/operator.conf", "ide/note")],
    *[(name, "protected") for name in ("data/student.db", "logs/status", "run/upgrade.json", "backup")],
    ("deployment.json", "profile_changed"), ("source/.autograde-source-manifest.json", "source_changed"),
    ("source/service.py", "source_changed"), ("source/web/.env", "source_changed"),
])
def test_changed_inputs_or_operational_files_are_preserved(failed, name, code):
    file = failed.root / name
    write(file, b"{}")
    before = failed.marker.read_bytes()
    failed.blocked("retry", code)
    assert not failed.calls and file.read_bytes() == b"{}" and failed.marker.read_bytes() == before


@pytest.mark.parametrize("name", WORK_FILES)
def test_same_length_workspace_edits_with_original_mtime_block_retry(failed, name):
    file = failed.root / name
    before = file.stat()
    write(file, b"other")
    os.utime(file, ns=(before.st_atime_ns, before.st_mtime_ns))
    failed.blocked("retry", "build_changed")
    assert not failed.calls and file.read_bytes() == b"other"


@pytest.mark.parametrize("name", [".venv/bin/python", "source/web/node_modules/.bin/build", "source/web/.next/out"])
def test_redirected_build_file_is_rejected_even_on_first_failure(room, name):
    outside = room.setup / "retained"
    write(outside, b"private")

    def stop():
        room.populate("failed")
        link = room.root / name
        link.unlink(missing_ok=True)
        link.symlink_to(outside)
        room.fail()

    room.install = stop
    assert "retry" not in room.blocked("install", "web_signal")["message"]
    assert not room.marker.exists() and outside.read_bytes() == b"private"


def test_linked_configuration_is_not_reused_even_with_matching_bytes(failed):
    file = failed.root / "config/nginx.conf"
    other = file.rename(failed.setup / "retained")
    file.symlink_to(other)
    failed.blocked("retry", "generated_changed")
    assert not failed.calls and other.read_text() == RENDERED["config/nginx.conf"]


@pytest.mark.parametrize("change", ["missing", "changed", "symlink", "hardlink"])
def test_damaged_or_aliased_marker_never_authorizes_retry(failed, change):
    marker = failed.marker
    other = failed.setup / "retained"
    original = marker.read_bytes()
    marker.rename(other)
    if change == "changed":
        write(marker, b"{}")
    elif change == "symlink":
        marker.symlink_to(other)
    elif change == "hardlink":
        os.link(other, marker)
    failed.blocked("retry", "build_changed")
    assert not failed.calls and other.read_bytes() == original


@pytest.mark.parametrize("field,value,code", [
    ("status", "preparing", "busy"), ("status", "upgrading", "protected"),
    ("for_restore", True, "protected"), ("release_id", "other", "source_changed"),
    ("source_manifest", {}, "source_changed"), ("extra", "changed", "build_changed"),
])
def test_retry_never_adopts_a_different_installation(failed, field, value, code):
    state = json.loads(failed.record.read_bytes())
    state[field] = value
    write(failed.record, state)
    failed.blocked("retry", code)
    assert not failed.calls and json.loads(failed.record.read_bytes()) == state


def test_marker_from_another_destination_blocks_new_install(room):
    write(room.marker, b"retained")
    for action in ("inspect", "install"):
        room.blocked(action, "build_changed")
    assert not room.calls and not room.root.exists() and room.marker.read_bytes() == b"retained"


def test_preflight_cannot_promote_live_data_to_a_retry(failed):
    file = failed.root / "data/student.db"
    failed.preflight = lambda: write(file, b"private")
    failed.blocked("retry", "protected")
    assert failed.calls == ["preflight"] and file.read_bytes() == b"private"


def test_success_requires_matching_configuration_after_child_exit(failed):
    before = failed.marker.read_bytes()

    def edit_during_install():
        failed.populate("installed")
        write(failed.config, b"operator edit")

    failed.install = edit_during_install
    failed.blocked("retry", "receipt")
    assert failed.config.read_bytes() == b"operator edit" and failed.marker.read_bytes() == before


def test_preflight_failure_does_not_install_or_create_checkpoint(room):
    def stop():
        raise tool.Interrupted("prerequisite", "준비 필요")

    room.preflight = stop
    room.blocked("install", "prerequisite")
    assert room.calls == ["preflight"] and not room.root.exists() and not room.marker.exists()


@pytest.mark.parametrize("outcome", ["no_receipt", "data", "incomplete", "marker_exists"])
def test_failure_without_a_clean_snapshot_never_offers_retry(room, outcome):
    def stop():
        if outcome != "incomplete":
            room.populate("failed")
        if outcome == "data":
            write(room.root / "data/student.db", b"private")
        elif outcome == "marker_exists":
            write(room.marker, b"retained")
        raise tool.Interrupted("receipt" if outcome == "no_receipt" else "unknown", "중단")

    room.install = stop
    detail = room.blocked("install", "receipt" if outcome == "no_receipt" else "unknown")
    assert "retry" not in detail["message"]
    if outcome == "marker_exists":
        assert room.marker.read_bytes() == b"retained"
    else:
        assert not room.marker.exists()


@pytest.mark.parametrize("success", [True, False])
def test_replaced_marker_survives_second_failure_or_success(failed, success):
    def replace():
        write(failed.marker, b"retained")
        if success:
            failed.populate("installed")
        else:
            failed.fail()

    failed.install = replace
    if success:
        assert failed.run("retry") == "installed"
    else:
        assert "retry" not in failed.blocked("retry", "web_signal")["message"]
    assert failed.marker.read_bytes() == b"retained"


@pytest.mark.parametrize("directory", ["setup", "parent", "root"])
def test_held_lock_blocks_invocation_and_is_released(request, room, directory):
    if directory == "root":
        request.getfixturevalue("failed")
    target = {"setup": room.setup, "parent": room.root.parent, "root": room.root}[directory]
    action = "retry" if directory == "root" else "install"
    with tool.lock(target):
        room.blocked(action, "busy")
    assert not room.calls and room.run(action) == "installed"


def test_public_setup_is_refused(room):
    room.setup.chmod(0o755)
    room.blocked("install", "input")
    assert not room.calls and not room.root.exists()
