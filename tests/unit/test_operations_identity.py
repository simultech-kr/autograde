"""Read-only support identity from disposable metadata, with no running service."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import pytest

from autograde import operations_identity as identity

if os.name != "posix":
    pytest.skip("Institution installer metadata requires POSIX", allow_module_level=True)

from scripts.ubuntu_release import BOARD, FIRST_CLASS, PROFILES, SEAT
from scripts.build_guided_delivery import identity as kit_identity


UNTRACKED = dict(state="untracked", fingerprint=None, release=None, edition=None)
UNAVAILABLE = dict(UNTRACKED, state="unavailable")
RECORD = "installation.json"
EXPORT = "source/.autograde-source-manifest.json"
MANIFEST = {"web/package.json": "4" * 64, "src/private-student.py": "f" * 64}


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    path.chmod(0o600)


def install(root, manifest=MANIFEST):
    digest = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    write(root / EXPORT, manifest)
    write(root / RECORD, dict(status="installed", source_manifest=manifest,
                              release_id="private-school-" + digest[:16], binaries={"node": "/secret"}))
    return digest


@pytest.fixture
def root(tmp_path):
    folder = tmp_path.resolve() / "private-host"
    for name in ("data", "source", "run"):
        (folder / name).mkdir(mode=0o700, parents=True)
    install(folder)
    return folder


def test_only_cataloged_full_digests_are_labeled():
    expected = [(digest, (key, edition)) for key, profile in PROFILES.items()
                for edition, digest in profile.manifests.items()]
    assert len(expected) == len(dict(expected))
    # A frozen release cannot include a digest of its own source inventory.
    # Its independently delivered checker is bound to those exact two manifests.
    recognized = dict(identity._REVIEWED)
    for version in (BOARD, SEAT, FIRST_CLASS):
        namespace = {"__name__": "installed_" + version}
        exec(compile(kit_identity(release=version), "<installation-identity>", "exec"), namespace)
        external = namespace["_REVIEWED"]
        assert external == {digest: (version, ed) for ed, digest in PROFILES[version].manifests.items()}
        assert not recognized.keys() & external.keys()
        recognized.update(external)
    assert recognized == dict(expected)


def test_no_personal_details_or_source_paths_and_no_guessing_from_suffix(root, monkeypatch):
    digest = install(root)
    write(root / EXPORT, dict(reversed(list(MANIFEST.items()))))
    near = digest[:16] + ("0" if digest[16] != "0" else "1") + digest[17:]
    monkeypatch.setitem(identity._REVIEWED, near, ("ac34029ae9c2", "google"))
    result = identity.installation_identity(root / "data")
    assert result == dict(state="matched", fingerprint=digest[:16], release=None, edition=None)
    assert "private" not in json.dumps(result)
    monkeypatch.setitem(identity._REVIEWED, digest, ("ac34029ae9c2", "standard"))
    assert identity.installation_identity(root / "data") == dict(result, release="ac34029ae9c2", edition="standard")


def test_only_two_fixed_files_are_read(root, monkeypatch):
    original = os.open
    opened = []

    def check(name, flags, **kwargs):
        if not flags & os.O_DIRECTORY:
            opened.append(str(name))
        return original(name, flags, **kwargs)

    monkeypatch.setattr(os, "open", check)
    assert identity.installation_identity(root / "data")["state"] == "matched"
    assert opened == [RECORD, Path(EXPORT).name]
    opened.clear()
    assert identity.installation_identity(root / "other") == UNTRACKED
    assert not opened


def test_missing_metadata_is_distinct_from_damaged_installation(root):
    (root / RECORD).unlink()
    assert identity.installation_identity(root / "data") == UNAVAILABLE
    (root / EXPORT).unlink()
    assert identity.installation_identity(root / "data") == UNTRACKED
    write(root / "deployment.json", {})
    assert identity.installation_identity(root / "data") == UNAVAILABLE


@pytest.mark.parametrize("manifest", [
    {}, [], {"": "a"*64}, {"../file": "a"*64}, {"x/../z": "a"*64}, {"./file": "a"*64},
    {"/home": "a"*64}, {"file\\name": "a"*64}, {"a//b": "a"*64}, {"file": None},
    {"file": "A"*64}, {"file": "a"*63}, {"file": {}}, {"file": "z"*64},
])
def test_malformed_manifest_even_when_both_records_agree(root, manifest):
    install(root, manifest)
    assert identity.installation_identity(root / "data") == UNAVAILABLE


@pytest.mark.parametrize("field,value", [
    ("status", "preparing"), ("status", "failed"), ("status", "restore-pending"), ("for_restore", True),
    ("for_restore", "false"), ("release_id", None), ("release_id", "private-school-" + "0"*16),
    ("source_manifest", {"different": "a"*64}),
])
def test_incomplete_or_contradictory_identity(root, field, value):
    path = root / RECORD
    write(path, {**json.loads(path.read_text()), field: value})
    assert identity.installation_identity(root / "data") == UNAVAILABLE


@pytest.mark.parametrize("prefix", ["", "Bad", "a"*49, "name-", "-name", "private:host"])
def test_invalid_installation_prefix(root, prefix):
    digest = install(root)
    path = root / RECORD
    write(path, dict(json.loads(path.read_text()), release_id=prefix + "-" + digest[:16]))
    assert identity.installation_identity(root / "data") == UNAVAILABLE


@pytest.mark.parametrize("name", [RECORD, EXPORT])
@pytest.mark.parametrize("kind", ["missing", "oversize", "fifo", "link", "hardlink", "directory",
                                  "shared-write", "invalid-json", "duplicate", "nested", "nonfinite"])
def test_unsafe_record_cannot_identify_a_server(root, name, kind):
    path = root / name
    original = path.read_text()
    path.rename(root / "alias")
    if kind == "oversize":
        path.write_text(original + " " * (1 << 20))
    elif kind == "fifo":
        os.mkfifo(path)
    elif kind == "link":
        path.symlink_to(root / "alias")
    elif kind == "hardlink":
        os.link(root / "alias", path)
    elif kind == "directory":
        path.mkdir()
    elif kind == "shared-write":
        path.write_text(original)
        path.chmod(0o666)
    elif kind == "invalid-json":
        path.write_bytes(b"\xff")
    elif kind == "duplicate":
        path.write_text(original[:-1] + "," + original[1:])
    elif kind == "nested":
        path.write_text("[" * 5000 + "]" * 5000)
    elif kind == "nonfinite":
        path.write_text(original[:-1] + ',"bad":NaN}')
    assert identity.installation_identity(root / "data") == UNAVAILABLE
    assert (root / "alias").read_text() == original


@pytest.mark.parametrize("name", ["data", "source", "run"])
def test_no_alias_directories(root, name):
    path = root / name
    path.rename(root / "alias")
    path.symlink_to(root / "alias")
    assert identity.installation_identity(root / "data") == UNAVAILABLE


def test_no_alias_ancestors_or_relative_paths(root):
    link = root.parent / "alias"
    link.symlink_to(root.parent)
    assert identity.installation_identity(link / root.name / "data") == UNAVAILABLE
    assert identity.installation_identity(root / "run/../data") == UNAVAILABLE
    assert identity.installation_identity(Path("test/data")) == UNAVAILABLE


def test_single_component_walk_rejects_linked_ancestor(monkeypatch):
    # On macOS the workspace may be in a protected Documents folder. Exercise
    # Linux's component-by-component fallback in a physical temporary directory.
    with TemporaryDirectory(dir=Path("/tmp").resolve()) as folder:
        root = Path(folder) / "server"
        (root / "data").mkdir(mode=0o700, parents=True)
        (root / "source").mkdir(mode=0o700)
        install(root)
        link = root.parent / "alias"
        link.symlink_to(root)
        monkeypatch.delattr(os, "O_NOFOLLOW_ANY", raising=False)
        assert identity.installation_identity(root / "data")["state"] == "matched"
        assert identity.installation_identity(link / "data") == UNAVAILABLE


def test_unfinished_switch_has_no_active_label(root):
    write(root / "run/upgrade.json", {})
    assert identity.installation_identity(root / "data") == UNAVAILABLE


@pytest.mark.parametrize("name", [RECORD, EXPORT])
def test_atomic_replacement_during_comparison_is_detected(root, monkeypatch, name):
    digest = identity._digest

    def replace(record, manifest):
        write(root / "new", record if name == RECORD else manifest)
        (root / "new").replace(root / name)
        return digest(record, manifest)

    monkeypatch.setattr(identity, "_digest", replace)
    assert identity.installation_identity(root / "data") == UNAVAILABLE


def test_file_replaced_between_stat_and_open(root, monkeypatch):
    original = os.open

    def redirect(name, flags, **kwargs):
        if name == RECORD:
            (root / RECORD).rename(root / "preserved")
            (root / RECORD).symlink_to(root / "preserved")
        return original(name, flags, **kwargs)

    monkeypatch.setattr(os, "open", redirect)
    assert identity.installation_identity(root / "data") == UNAVAILABLE


@pytest.fixture
def cli(root):
    path = root.parent / "Autograde-Installation-Info.py"
    path.write_bytes(Path(identity.__file__).read_bytes())

    def invoke(*args):
        proc = subprocess.run([sys.executable, "-ISB", path, *args], cwd=root, capture_output=True,
                              timeout=10, encoding="utf-8")
        for private in (str(root), "private-", "/secret", "Traceback"):
            assert private not in proc.stdout + proc.stderr
        return proc

    return invoke


@pytest.mark.parametrize("state", ["matched", "untracked", "unavailable"])
def test_cli_is_standalone_read_only_and_reports_same_identity(root, cli, state):
    if state == "untracked":
        (root / RECORD).unlink()
        (root / EXPORT).unlink()
    if state == "unavailable":
        write(root / RECORD, {"status": "failed"})

    def inventory():
        return {name: (name.stat().st_mtime_ns, name.stat().st_size) for name in root.rglob("*")}

    initial = inventory()
    expected = identity.installation_identity(root / "data")
    assert expected["state"] == state
    result = cli("--directory", root, "--json")
    assert not result.stderr and result.returncode == int(state != "matched")
    assert json.loads(result.stdout) == expected
    result = cli("--directory", root)
    assert not result.stderr and result.returncode == int(state != "matched")
    assert {"matched": "설치 기록 일치", "untracked": "설치 기록 없음",
            "unavailable": "설치 기록 미확인"}[state] in result.stdout
    if state == "matched":
        assert expected["fingerprint"] in result.stdout and "목록 외" in result.stdout
    assert inventory() == initial


@pytest.mark.parametrize("args", [
    ["--directory", "/private-name", "--secret", "private-token"],
    ["--directory", "/private-name", "--directory", "/private-other"],
    ["--dir", "/private-name"],
])
def test_cli_rejects_ambiguous_commands_and_never_echoes_arguments(cli, args):
    result = cli(*args)
    assert result.returncode == 2 and not result.stdout and "사용법" in result.stderr


def test_cli_requires_absolute_path(cli):
    result = cli("--directory", ".", "--json")
    assert not result.stderr and result.returncode == 1 and json.loads(result.stdout) == UNAVAILABLE
