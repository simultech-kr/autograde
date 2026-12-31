"""Each classroom source receipt is bound to both installers of its edition."""
import base64
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("The school server recovery kit targets macOS and Ubuntu.", allow_module_level=True)

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/python_source_4930.py"
spec = importlib.util.spec_from_file_location("source30", SCRIPT)
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


def base():
    data = app.read(SCRIPT.with_name("python_source_base_4930.json"), 32 << 10)
    assert app.sha(data) == app.BASE_HASH
    return json.loads(data)["different_git_blobs"]


def test_recorded_history_contains_only_the_changed_inputs():
    changes = base()
    assert len(changes) == 174 and list(changes.values()).count(None) == 36
    assert changes["src/autograde/assignment_case_review.py"] is None
    assert changes["src/autograde/assignment_admin_grader.py"] is not None
    assert all(not key.startswith("release/") for key in changes)


def test_transfer_history_is_bound_to_both_server_archives():
    policy = runpy.run_path(str(SCRIPT.with_name("classroom_transfer_policy.py")))["TRANSFER"]
    assert {k: v[1] for k, v in app.TRANSFER.archives.items()} == policy
    data = app.read(SCRIPT.with_name(app.TRANSFER.baseline), 32 << 10)
    assert app.sha(data) == app.TRANSFER.baseline_sha256
    parsed = json.loads(data)
    assert parsed["source_commit"] == app.BASE
    changes = parsed["different_git_blobs"]
    assert len(changes) == 198 and list(changes.values()).count(None) == 47
    assert changes["src/autograde/assignment_transfer.py"] is None
    assert all(not name.startswith("release/") for name in changes)


def _tar(staging, edition, files, *, swap=False, extra=None):
    payload = dict(files)
    payload[app.LAB] = b"lab"
    payload[app.LOCK] = edition.encode()
    payload[app.WHEEL] = b"wheel"
    index = app.encoded({k: app.sha(v) for k, v in payload.items()})
    members = {("source/" + k): v for k, v in payload.items()}
    if swap:
        members["source/" + app.WHEEL] = b"replaced"
    members["source/.autograde-source-manifest.json"] = index
    members["source/docs/operators.md"] = b"not a source"
    members["RELEASE.json"] = app.encoded(dict(trial=True, production_approved=False, modified=True,
                                              source_commit=app.BASE, source_files=len(payload),
                                              google_client_available=edition == "google",
                                              manifest_sha256=app.sha(index)))
    members["SHA256SUMS"] = "".join(
        app.sha(v) + "  " + k + "\n" for k, v in sorted(members.items())).encode()
    path = staging / (edition + ".tar.gz")
    with tarfile.open(path, "w:gz") as tar:
        for key, raw in sorted(members.items()):
            info = tarfile.TarInfo(app.PREFIX + key)
            info.size = len(raw)
            tar.addfile(info, io.BytesIO(raw))
        if extra is not None:
            tar.addfile(extra)
    return path.stat().st_size, app.sha(path.read_bytes())


@pytest.fixture
def kits(tmp_path, monkeypatch):
    staging = tmp_path.resolve() / "servers"
    staging.mkdir()
    blobs = {k: b"new content" for k in base()}
    blobs.update({f"src/sample{i}.py": str(i).encode() for i in range(237)})
    for edition in app.APPROVED:
        monkeypatch.setitem(app.APPROVED, edition, _tar(staging, edition, blobs))
    return staging, staging.parent / "회복 시험", blobs


def options(folder, *args):
    return ["--server", str(folder), *map(str, args)]


@pytest.mark.parametrize("target", [*app.RELEASES, 42])
def test_coaching_cannot_override_an_explicit_version(tmp_path, target):
    with pytest.raises(SystemExit) as exc:
        app.main(options(tmp_path, "--coaching", "--target", target))
    assert exc.value.code == 2


@pytest.mark.parametrize("target", [32, 40, 41])
def test_version_selection_requires_the_matching_pair(tmp_path, target, monkeypatch, capsys):
    folder = tmp_path.resolve()
    release = app.RELEASES[target]
    data = json.loads(SCRIPT.with_name(release.baseline).read_bytes())
    inputs = {k: b"fixture" for k in data["different_git_blobs"]}
    inputs.update({f"src/unchanged{i}.py": b"ok" for i in range(release.counts["matched"])})
    for edition in release.archives:
        monkeypatch.setitem(release.archives, edition, _tar(folder, edition, inputs))
    assert app.main(options(folder)) == 1
    capsys.readouterr()
    assert app.main(options(folder, "--target", target, "--output", folder / "copy")) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["base_comparison"] == release.counts
    assert result["version"] == release.version and result["source_files"] == len(inputs)
    assert result["production_approved"] is False
    if target == 32:
        assert app.main(options(folder, "--coaching", "--check", folder / "copy")) == 0
    (folder / "google.tar.gz").write_bytes((folder / "standard.tar.gz").read_bytes())
    assert app.main(options(folder, "--target", target, "--output", folder / "wrong")) == 1
    assert not (folder / "wrong").exists()


def test_practice_release_uses_fresh_archives_but_same_historical_git_baseline():
    from scripts.build_practice_update import TARGET

    assert set(app.RELEASES) == {30, 32, 40, 41}
    assert app.PRACTICE.version == "R10.49.41"
    assert {k: v[1] for k, v in app.PRACTICE.archives.items()} == TARGET
    assert app.PRACTICE.baseline == app.TRANSFER.baseline
    assert app.PRACTICE.baseline_sha256 == app.TRANSFER.baseline_sha256
    assert app.PRACTICE.counts == dict(matched=224, missing=47, modified=151)
    hashes = [pin for release in app.RELEASES.values() for _, pin in release.archives.values()]
    assert len(hashes) == len(set(hashes)) == len(app.RELEASES) * 2


def test_mixed_patch_releases_cannot_recover_or_rebuild(tmp_path, monkeypatch, capsys):
    folder = tmp_path.resolve()
    data = json.loads(SCRIPT.with_name(app.TRANSFER.baseline).read_bytes())
    inputs = {k: b"fixture" for k in data["different_git_blobs"]}
    inputs.update({f"src/unchanged{i}.py": b"ok" for i in range(app.TRANSFER.counts["matched"])})
    for patch in (40, 41):
        release = app.RELEASES[patch]
        pair = folder / str(patch)
        pair.mkdir()
        inputs["src/autograde/instructor_course_start.py"] = str(patch).encode()
        for edition in release.archives:
            monkeypatch.setitem(release.archives, edition, _tar(pair, edition, inputs))
    assert app.main(options(folder / "40", "--target", 40, "--output", folder / "copy")) == 0
    assert app.main(options(folder / "41", "--target", 41, "--check", folder / "copy")) == 1
    capsys.readouterr()
    monkeypatch.setattr(app, "rebuild", lambda *a: pytest.fail("must reject mixed archives before rebuilding"))
    (folder / "41/google.tar.gz").write_bytes((folder / "40/google.tar.gz").read_bytes())
    assert app.main(options(folder / "41", "--target", 41, "--output", folder / "other",
                            "--rebuild", "--setuptools", folder, "--npm-cache", folder)) == 1
    assert not json.loads(capsys.readouterr().err)["ok"] and not (folder / "other").exists()


@pytest.mark.parametrize("target,inventory", [
    (40, "f520888bf11177aa27d0f3e7fc99e7d2808db36e60ba34fbfb2fbc9f44fa12d3"),
    (41, "eb66693aea6d15b4855ff977a8bd039604c6719ef1a40a003f30bf2c917437d3"),
])
def test_standalone_recovery_and_byte_reassembly_from_local_installers(tmp_path, target, inventory):
    release = app.RELEASES[target]
    root = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", SCRIPT.parents[2] / "output"))
    server = root / f"Autograde-Python-Institution-{release.version}/server"
    if not server.exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip(f"Needs the local pair of {release.version} installers")
    temp = tmp_path.resolve()
    for item in (SCRIPT, SCRIPT.with_name(release.baseline)):
        (temp / item.name).write_bytes(item.read_bytes())
    dest = temp / "복원 검사"
    cmd = [sys.executable, "-ISB", SCRIPT.name, "--server", server.absolute(), "--target", str(target)]
    for mode in ("--output", "--check"):
        result = json.loads(subprocess.check_output([*cmd, mode, dest], cwd=temp))
        assert result["source_files"] == 422 and result["restored_files_checked"]
        assert result["version"] == release.version and result["inventory_sha256"] == inventory
    source, kits = app.reviewed_sources(server, release)
    if target == 41:
        hashes = {name: app.sha(data) for name, data in source.items()}
        snapshot = json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode("utf-8")
        assert app.sha(snapshot) == "254011fec52a02b3e7c4a40d37358e934ab7e60de878518886887d85871a45fb"
    for edition, kit in kits.items():
        digest = app.rebuilt_hash(kit, source, kit["source/" + app.WHEEL], kit["source/" + app.LOCK])
        assert digest == release.archives[edition][1]
    (temp / release.baseline).write_bytes(b"{}")
    failed = subprocess.run([*cmd, "--output", temp / "other"], cwd=temp, capture_output=True)
    assert failed.returncode == 1 and not (temp / "other").exists()
    assert not json.loads(failed.stderr)["ok"]


def test_recovery_uses_only_the_common_inputs_and_rechecks_every_file(kits, capsys):
    folder, dest, blobs = kits
    assert app.main(options(folder, "--output", dest)) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["restored_files_checked"] is True
    assert result["source_files"] == 411 and not result["production_approved"] and result["build"] is None
    assert result["base_comparison"] == dict(modified=138, missing=36, matched=237)
    assert not (dest / "source/release").exists() and not (dest / "source/docs/operators.md").exists()
    assert all((dest / "source" / k).read_bytes() == v for k, v in blobs.items())
    assert len((dest / "SHA256SUMS").read_text().splitlines()) == 412
    report = (dest / "inventory.json").read_bytes()
    assert app.sha(report) == result["inventory_sha256"]
    assert str(folder).encode() not in report and b"new content" not in report
    assert app.main(options(folder, "--check", dest)) == 0
    assert app.main(options(folder, "--output", dest)) == 1


@pytest.mark.parametrize("mode", ["changed", "missing", "extra", "dir", "symlink", "hardlink", "inventory", "sums"])
def test_changed_restoration_never_builds_or_discloses_unrelated_names(kits, mode, capsys, monkeypatch):
    folder, dest, _ = kits
    secret = folder.parent / "unrelated-identity.data"
    secret.write_bytes(b"do not expose")
    assert app.main(options(folder, "--output", dest)) == 0
    capsys.readouterr()
    victim = dest / "source/src/sample0.py"
    if mode in ("missing", "symlink", "hardlink"):
        victim.unlink()
    if mode == "changed":
        victim.write_bytes(b"1")
    elif mode == "extra":
        (dest / secret.name).write_bytes(secret.read_bytes())
    elif mode == "dir":
        (dest / secret.name).mkdir()
    elif mode == "symlink":
        victim.symlink_to(secret)
    elif mode == "hardlink":
        victim.hardlink_to(secret)
    elif mode in ("inventory", "sums"):
        (dest / ("inventory.json" if mode == "inventory" else "SHA256SUMS")).write_bytes(b"x")
    monkeypatch.setattr(app, "rebuild", lambda *a: pytest.fail("must stop before execution"))
    assert app.main(options(folder, "--check", dest, "--rebuild", "--setuptools", secret, "--npm-cache", dest)) == 1
    message = capsys.readouterr().err
    assert not json.loads(message)["ok"]
    assert secret.name not in message and str(folder.parent) not in message and "do not expose" not in message
    assert secret.read_bytes() == b"do not expose"


@pytest.mark.parametrize("mode", ["wrong-archive", "swap", "versions", "manifest", "tar-link", "path", "duplicate"])
def test_reject_before_writing_either_edition(kits, mode, monkeypatch):
    folder, dest, source = kits
    if mode == "wrong-archive":
        (folder / "google.tar.gz").write_bytes(b"old")
    elif mode == "swap":
        (folder / "google.tar.gz").write_bytes((folder / "standard.tar.gz").read_bytes())
    else:
        extra = None
        if mode == "versions":
            source["src/sample1.py"] = b"unexpected"
        elif mode == "tar-link":
            extra = tarfile.TarInfo(app.PREFIX + "private")
            extra.type = tarfile.SYMTYPE
            extra.linkname = "/elsewhere"
        elif mode == "path":
            extra = tarfile.TarInfo(app.PREFIX + "../../elsewhere")
        elif mode == "duplicate":
            extra = tarfile.TarInfo(app.PREFIX + "RELEASE.json")
        monkeypatch.setitem(app.APPROVED, "google", _tar(folder, "google", source, swap=mode == "manifest", extra=extra))
    assert app.main(options(folder, "--output", dest)) == 1 and not dest.exists()


def test_current_commit_is_separate_from_the_dirty_worktree(kits, capsys):
    folder, dest, files = kits
    repo = folder.parent / "repository"
    repo.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-c", "user.name=Example", "-c", "user.email=test@example.test",
                                        "-c", "commit.gpgSign=false", "-c", "core.hooksPath=/dev/null",
                                        *args], cwd=repo)

    git("init", "-q", "--object-format=sha1")
    target = repo / "src/sample1.py"
    target.parent.mkdir()
    target.write_bytes(files["src/sample1.py"])
    git("add", "--", "src/sample1.py")
    git("commit", "-qm", "original")
    target.write_bytes(b"local edits")
    (repo / "lecturer.private").write_bytes(b"unrelated")
    before = git("status", "--porcelain")
    assert app.main(options(folder, "--repository", repo, "--require-head", "--output", dest)) == 1
    result = capsys.readouterr().err
    assert json.loads(result)["head_comparison"]["counts"] == dict(matched=1, modified=0, missing=410)
    assert "lecturer" not in result and not dest.exists()
    assert before == git("status", "--porcelain") and target.read_bytes() == b"local edits"
    assert app.main(options(folder, "--repository", repo)) == 0
    assert not json.loads(capsys.readouterr().out)["head_comparison"]["all_release_inputs_match"]


def test_rebuild_copies_only_tarballs_named_by_the_lock(tmp_path):
    tmp_path = tmp_path.resolve()
    cache, new = tmp_path / "cache", tmp_path / "new"
    tar = b"reviewed dependency"
    pin = hashlib.sha512(tar).digest()
    lock = app.encoded({"packages": {"package": {"integrity": "sha512-" + base64.b64encode(pin).decode()}}})
    location = Path("_cacache/content-v2/sha512") / pin.hex()[:2] / pin.hex()[2:4] / pin.hex()[4:]
    original = cache / location
    original.parent.mkdir(parents=True)
    original.write_bytes(tar)
    (cache / ".npmrc").write_bytes(b"do not copy")
    dest = app.prepare_npm(cache, new, lock)
    assert (dest / location).read_bytes() == tar and not (dest / ".npmrc").exists()
    original.write_bytes(b"bad dependency")
    with pytest.raises(app.Stop, match="지문"):
        app.prepare_npm(cache, tmp_path / "other", lock)


def test_refuses_symlinked_destinations(tmp_path):
    root = tmp_path.resolve()
    (root / "unrelated").mkdir()
    (root / "alias").symlink_to(root / "unrelated", target_is_directory=True)
    with pytest.raises(app.Stop):
        app.write_new(root / "alias/output", dict(example=b"example"))
    assert not (root / "unrelated/output").exists()


def test_existing_tree_does_not_allow_special_files(tmp_path):
    path = tmp_path.resolve()
    os.mkfifo(path / "pipe")
    with pytest.raises(app.Stop):
        app.check_directory(path, {"pipe": b""})

