"""Read-only receipt checks on synthetic installation directories. No server startup."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts.portal_installer import installed_check as client


fcntl = pytest.importorskip("fcntl")
WHEEL = "release/school_autograde-0.1.0-py3-none-any.whl"
SITE = Path(".venv/lib/python3.12/site-packages/autograde")
MODULE = "src/autograde/__init__.py"
PRIVATE = "private-school-17"


def _write(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(0o600)


def _install(path, originals, manifest):
    """Mirror the installer's file selection. Never extract arbitrary ZIP paths."""
    root = path.resolve() / PRIVATE
    (root / "run").mkdir(parents=True, mode=0o700)
    digest = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    for key in manifest:
        _write(root / "source" / key, originals[key])
    _write(root / "source/.autograde-source-manifest.json", json.dumps(manifest).encode())
    state = dict(status="installed", release_id=PRIVATE + "-" + digest[:16], source_manifest=manifest)
    _write(root / "installation.json", json.dumps(state).encode())
    with ZipFile(BytesIO(originals[WHEEL])) as package:
        for key in manifest:
            if key.startswith("src/autograde/"):
                _write(root / SITE / key.removeprefix("src/autograde/"), package.read(key[4:]))
    return root, digest


@pytest.fixture
def installed(tmp_path, monkeypatch):
    monkeypatch.setattr(client.platform, "machine", lambda: "x86_64")
    originals = {MODULE: b'raise RuntimeError("this code must never run")',
                 "src/autograde/lab/guide.txt": b"lab", "scripts/deploy/test.py": b"",
                 "web/package.json": b"{}"}
    wheel = BytesIO()
    with ZipFile(wheel, "w") as archive:
        for key, value in originals.items():
            if key.startswith("src/autograde/"):
                archive.writestr(key[4:], value)
    originals[WHEEL] = wheel.getvalue()
    return _install(tmp_path, originals, {k: sha256(v).hexdigest() for k, v in originals.items()})


def _check(installed, *, arch="amd64"):
    return client.check(installed[0], arch=arch, manifest_digest=installed[1])


def _denied(installed):
    with pytest.raises(ValueError) as info:
        _check(installed)
    assert PRIVATE not in str(info.value) and str(installed[0]) not in str(info.value)
    assert not info.value.__cause__


def test_known_files_only_and_no_dynamic_data_access(installed, monkeypatch):
    root, digest = installed
    (root / "data").symlink_to(root.parent)  # Never traverse dynamic data or settings.
    (root / "pilot.csv").symlink_to(root / "installation.json")
    for generated in ("source/web/.next", "source/web/node_modules"):
        _write(root / generated / "generated.js", b"unused")
    _write(root / SITE / "__pycache__/__init__.cpython-312.pyc", b"cache")
    _write(root / "source/scripts/deploy/__pycache__/test.cpython-312.opt-2.pyc", b"cache")
    original = os.open

    def observe(name, flags, *args, **kwargs):
        assert flags & os.O_ACCMODE == os.O_RDONLY
        assert not flags & (os.O_CREAT | os.O_TRUNC)
        assert Path(name).name not in {"data", "pilot.csv", ".next", "node_modules"}
        return original(name, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", observe)
    assert _check(installed) == dict(manifest_sha256=digest, source_files=5, python_files=2,
                                     wheel_sha256=sha256((root / "source" / WHEEL).read_bytes()).hexdigest())


@pytest.mark.parametrize("change", ["unlisted", "unknown_cpu", "arch", "relative", "release", "pending",
                                    "failed", "restore", "journal", "journal_link", "changed_manifest",
                                    "duplicate_json", "different_prefix", "alias_parent", "folder_symlink",
                                    "locked", "locked_metadata", "wrong_python", "missing_run", "wheel_removed",
                                    "wheel_changed", "source_extra", "package_extra", "cache_extra",
                                    "cache_orphan", "cache_tag", "cache_link", "cache_directory", "extra_directory",
                                    "extra_script", "source_link", "package_link", "node_link", "web_link"])
def test_refuse_stale_wrong_or_unsafe_installation(installed, monkeypatch, change):
    root, digest = installed
    source, package = root / "source", root / SITE
    state = root / "installation.json"
    if change in {"pending", "failed", "restore", "different_prefix"}:
        fields = json.loads(state.read_bytes())
        fields.update({"pending": {"status": "restore-pending"}, "failed": {"status": "failed"},
                       "restore": {"for_restore": True}, "different_prefix": {"release_id": PRIVATE + "-bad"}}[change])
        _write(state, json.dumps(fields).encode())
    elif change in {"locked", "locked_metadata"}:
        fd = os.open(root if change == "locked" else state, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _denied(installed)
        finally:
            os.close(fd)
        return
    elif change in {"alias_parent", "folder_symlink"}:
        link = root.parent / "alias"
        link.symlink_to(root.parent if change == "alias_parent" else root)
        root = link / root.name if change == "alias_parent" else link
    elif change in {"arch", "unknown_cpu"}:
        monkeypatch.setattr(client.platform, "machine", lambda: "aarch64" if change == "arch" else "unknown")
    elif change == "unlisted":
        digest = digest[:16] + ("0" if digest[16] != "0" else "1") + digest[17:]
    elif change == "relative":
        root = Path("relative")
    elif change == "release":
        digest = digest[:16]
    elif change == "journal":
        (root / "run/upgrade.json").touch()
    elif change == "journal_link":
        (root / "run/upgrade.json").symlink_to("missing")
    elif change == "changed_manifest":
        (source / ".autograde-source-manifest.json").write_bytes(b"{}")
    elif change == "duplicate_json":
        _write(state, b'{"status":"installed",' + state.read_bytes()[1:])
    elif change == "wrong_python":
        package.parents[1].rename(package.parents[2] / "python3.13")
    elif change == "missing_run":
        (root / "run").rmdir()
    elif change == "wheel_removed":
        (source / WHEEL).unlink()
    elif change == "wheel_changed":
        monkeypatch.setattr(client, "ZipFile", lambda *_: pytest.fail("opened an unverified wheel"))
        _write(source / WHEEL, b"changed")
    elif change in {"source_extra", "package_extra", "cache_extra", "cache_orphan", "cache_tag", "extra_script"}:
        _write({"source_extra": source / "other.js", "package_extra": package / "lab/extra.py",
                "cache_extra": package / "__pycache__/extra.py",
                "cache_orphan": package / "__pycache__/unknown.cpython-312.pyc",
                "cache_tag": package / "__pycache__/__init__.cpython-311.pyc",
                "extra_script": source / "scripts/deploy/unknown.py"}[change], b"unlisted")
    elif change in {"cache_directory", "extra_directory"}:
        (package / ("__pycache__/nested" if change == "cache_directory" else "nested")).mkdir(parents=True)
    else:
        path = {"package_link": package, "source_link": source, "node_link": source / "web/node_modules",
                "web_link": source / "web/.next", "cache_link": package / "__pycache__"}[change]
        target = root.parent / "saved"
        if path.is_dir():
            path.rename(target)
        path.symlink_to(target)
    _denied((root, digest))


@pytest.mark.parametrize("filename", ["installation.json", "source/.autograde-source-manifest.json",
                                      "source/" + MODULE, "source/" + WHEEL, SITE / "__init__.py",
                                      SITE / "lab/guide.txt"])
@pytest.mark.parametrize("change", ["remove", "modify", "symlink", "hardlink", "writable", "fifo"])
def test_each_file_is_regular_private_and_verified(installed, change, filename):
    root, _ = installed
    original = root / filename
    saved = root.parent / "backup"
    if change == "modify":
        original.write_bytes(b"changed")
    elif change == "writable":
        original.chmod(0o666)
    elif change == "hardlink":
        os.link(original, saved)
    else:
        original.rename(saved)
        if change == "symlink":
            original.symlink_to(saved)
        elif change == "fifo":
            os.mkfifo(original)
    _denied(installed)


@pytest.mark.parametrize("change", ["source", "package", "metadata", "journal", "directory"])
def test_mid_scan_changes_never_report_a_match(installed, monkeypatch, change):
    root, _ = installed
    original = client._inventory

    def race(*args, **kwargs):
        result = original(*args, **kwargs)
        if kwargs.get("verify", True) and not kwargs.get("source"):
            if change == "journal":
                (root / "run/upgrade.json").touch()
            elif change == "directory":
                (root / SITE).rename(root.parent / "moved")
                (root / SITE).mkdir()
            else:
                target = {"source": root / "source" / MODULE, "package": root / SITE / "__init__.py",
                          "metadata": root / "installation.json"}[change]
                swap = root.parent / "replacement"
                _write(swap, target.read_bytes())
                swap.replace(target)
        return result

    monkeypatch.setattr(client, "_inventory", race)
    _denied(installed)


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_reviewed_classroom_archives_have_matching_installed_files(tmp_path, monkeypatch, edition):
    from scripts import build_publication_operations as kits

    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Provide the reviewed portal kits in AUTOGRADE_SOURCE_TEST_KITS.")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)
    profile = kits.PROFILES["ac34029ae9c2"]
    server = kits.reviewed(media, release=profile.release)[edition]
    files = kits.verified_server(BytesIO(server), edition, profile.servers[edition])
    manifest = json.loads(files["source/.autograde-source-manifest.json"])
    installation = _install(tmp_path, {k: files["source/" + k] for k in manifest}, manifest)
    assert installation[1] == profile.manifests[edition]
    for cpu, arch in [("aarch64", "arm64"), ("x86_64", "amd64")]:
        monkeypatch.setattr(client.platform, "machine", lambda: cpu)
        assert _check(installation, arch=arch) == dict(manifest_sha256=profile.manifests[edition],
                                                      wheel_sha256=manifest[WHEEL], source_files=464,
                                                      python_files=297)
    _denied((installation[0], profile.manifests["google" if edition == "standard" else "standard"]))
