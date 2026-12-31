"""A recovery release may carry only the reviewed .44 history-check delta."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tarfile

import pytest

from scripts import build_quiz_recovery_institution as release


def test_old_or_unknown_vault_cannot_reach_git(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    vault = root / "vendor.zip"
    vault.write_bytes(b"something else")
    monkeypatch.setattr(release.history, "checkout", lambda *args: pytest.fail("unverified input reached git"))
    with pytest.raises(ValueError, match="검토한 원본"):
        release._checkout(vault, root)
    assert list(root.iterdir()) == [vault]


def test_never_replace_existing_directories_or_follow_links(tmp_path):
    root = tmp_path.resolve()
    existing = root / "keep"
    existing.mkdir()
    marker = existing / "marker"
    marker.write_bytes(b"protected")
    alias = root / "alias"
    alias.symlink_to(existing)
    for target in (existing, alias, alias / "release"):
        with pytest.raises(ValueError):
            release.build(root, root, root, target)
        assert marker.read_bytes() == b"protected"
        assert not (existing / "release").exists()


def test_only_known_recovery_and_erasure_files_enter_the_delta(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    assert release.CHANGES == {
        "src/autograde/backup_integrity.py", "src/autograde/restore_students.py",
        "src/autograde/course_privacy_archive.py", "src/autograde/course_privacy_files.py",
    }
    approved = release.legacy._sources(sorted(release.CHANGES))
    monkeypatch.setattr(release.legacy, "_sources", lambda _: approved)
    monkeypatch.setattr(release.legacy, "_commit", lambda *args: args)
    assert release._patch(root) == (root, approved, release.VERSION, release.PARENT, release.INPUTS)
    for name in sorted(approved):
        approved[name] += b"\n"
        with pytest.raises(ValueError, match="지문"):
            release._patch(root)
        approved[name] = approved[name][:-1]
    approved["extra"] = b"not allowed"
    with pytest.raises(ValueError, match="지문"):
        release._patch(root)
    assert list(root.iterdir()) == []


def _archive(manifest, lab):
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as out:
        for key, data in ((".autograde-source-manifest.json", json.dumps(manifest).encode()),
                          ("release/Autograde-Python-Lab.zip", lab)):
            item = tarfile.TarInfo("Autograde-Institution-Python/source/" + key)
            item.size = len(data)
            out.addfile(item, BytesIO(data))
    return buffer.getvalue()


def test_both_issued_archives_and_the_lab_are_bound_to_their_version(tmp_path, monkeypatch):
    parent = tmp_path.resolve()
    baseline = {f"src/{i}": str(i) for i in range(425)}
    lab = b"lab"
    monkeypatch.setattr(release, "LAB", sha256(lab).hexdigest())

    def prepare(edition, metadata, package):
        archive = _archive(metadata, package)
        (parent / (edition + ".tar.gz")).write_bytes(archive)
        monkeypatch.setitem(release.previous.ARCHIVES, edition, sha256(archive).hexdigest())

    prepare("standard", baseline, lab)
    with pytest.raises(FileNotFoundError):
        release._issued(parent)
    prepare("google", dict(baseline, **{"release/server-requirements.txt": "other"}), lab)
    assert release._issued(parent) == (baseline, lab)
    with pytest.raises(ValueError):
        release.read_verified(parent, "standard")
    with pytest.raises(ValueError):
        release.read_verified(parent, "../standard")
    prepare("google", {**baseline, "src/1": "changed"}, lab)
    with pytest.raises(ValueError, match="소스 구성"):
        release._issued(parent)
    prepare("google", baseline, lab + b"x")
    with pytest.raises(ValueError, match="실습 ZIP"):
        release._issued(parent)
    (parent / "standard.tar.gz").write_bytes(b"damaged")
    with pytest.raises(ValueError, match="검토한 원본"):
        release._issued(parent)


def test_real_vault_and_server_pair_are_the_same_parent(tmp_path):
    output = Path(__file__).resolve().parents[3] / "output"
    vault = output / "Autograde-Private-Recovery-R10.49.44" / (release.PREFIX.rstrip("/") + ".zip")
    parent = output / "Autograde-Python-Institution-R10.49.44/server"
    if not vault.is_file() or not parent.is_dir():
        pytest.skip("Private R10.49.44 vault and issued editions are required")
    tree = release._checkout(vault, tmp_path.resolve())
    files, lab = release._issued(parent)
    assert len(files) == 425 and sha256(lab).hexdigest() == release.LAB
    for name, pin in files.items():
        assert sha256((tree / name).read_bytes()).hexdigest() == pin
    commit = release._patch(tree)
    git = release.history._git
    assert git(tree, "rev-parse", "HEAD^").decode().strip() == release.PARENT
    assert git(tree, "rev-parse", "HEAD").decode().strip() == commit
    assert not git(tree, "remote")
    assert not git(tree, "status", "--porcelain")
    assert set(git(tree, "diff", "--name-only", release.PARENT, commit).decode().splitlines()) == release.CHANGES
