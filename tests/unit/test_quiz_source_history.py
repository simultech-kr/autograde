"""Verify the .41–.44 archive builder and the offline two-file restore path."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from types import SimpleNamespace

import pytest

if sys.platform not in ("darwin", "linux") or not shutil.which("git"):
    pytest.skip("Python archive checks require macOS or Ubuntu with Git", allow_module_level=True)

from scripts import quiz_source_history as history

ROOT = Path(history.__file__).resolve().parents[1]
OUT = ROOT.parent / "output"
VAULT = OUT / "Autograde-Private-Recovery-41-42/Autograde-Python-Vendor-Source-41-42.zip"
SERVER43, SERVER44 = (OUT / f"Autograde-Python-Institution-R10.49.{v}/server" for v in (43, 44))


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    if not VAULT.is_file() or any(not (folder / f"{edition}.tar.gz").is_file()
                                  for folder in (SERVER43, SERVER44) for edition in ("standard", "google")):
        pytest.skip("Restore the original 41-42 and 43/44 archives to test the issued bytes")
    folder = tmp_path_factory.mktemp("소스 기록").resolve()
    bundle = folder / "source.bundle"
    result = history.build(VAULT, SERVER43, SERVER44, bundle)
    assert result == {"commits": history.COMMITS, "sha256": sha256(bundle.read_bytes()).hexdigest()}
    return bundle, result["sha256"]


def test_builder_uses_only_vault_and_issued_archives(source, tmp_path, monkeypatch):
    bundle, pin = source
    tmp_path = tmp_path.resolve()
    # No queries to live Git state and no workstation recipes from the developer checkout.
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "elsewhere"))
    monkeypatch.setenv("GIT_INDEX_FILE", str(tmp_path / "other.index"))
    monkeypatch.chdir(tmp_path)
    from scripts import build_workbook_institution as previous
    monkeypatch.setattr(previous, "_sources", lambda *a: pytest.fail("developer sources were requested"))
    repeated = tmp_path / "second.bundle"
    assert history.build(VAULT, SERVER43, SERVER44, repeated) == history.check(bundle, pin)
    assert repeated.read_bytes() == bundle.read_bytes()
    assert not (tmp_path / "other.index").exists()
    assert not (tmp_path / "elsewhere").exists()


@pytest.mark.parametrize("version", history.VERSIONS)
def test_exact_clean_tag_without_a_remote(source, tmp_path, version):
    bundle, pin = source
    root = tmp_path.resolve() / "새 복구"
    assert history.checkout(bundle, pin, root, version) == history.COMMITS[version]
    git = history._git
    assert not git(root, "remote")
    assert not git(root, "status", "--porcelain", "--ignored")
    assert git(root, "rev-parse", "HEAD^{tree}").decode().strip() == history.TREES[version]
    assert git(root, "rev-parse", "main").decode().strip() == history.COMMITS["R10.49.44"]
    assert git(root, "branch", "--show-current").strip() == (b"main" if version == "R10.49.44" else b"")
    assert git(root, "tag", "--list").decode().splitlines() == list(history.VERSIONS)
    assert git(root, "rev-list", "--reverse", "main").decode().splitlines() == list(history.COMMITS.values())
    assert len(git(root, "ls-files", "-z").rstrip(b"\0").split(b"\0")) == (461 if version == "R10.49.44" else 458)
    assert not list(root.rglob("*.whl")) and not list(root.rglob("*.tar.gz"))
    assert (root / "scripts/deploy/ubuntu.sh").stat().st_mode & 0o100
    assert not (root / "pyproject.toml").stat().st_mode & 0o100


def test_only_two_python_files_are_needed_to_restore(source, tmp_path):
    bundle, pin = source
    root = tmp_path.resolve()
    for script in ("quiz_source_history.py", "python_trial_history.py"):
        shutil.copyfile(ROOT / "scripts" / script, root / script)

    def cli(action, *args):
        raw = subprocess.check_output([sys.executable, "-ISB", root / "quiz_source_history.py",
                                       action, "--bundle", bundle, "--sha256", pin, *args],
                                      cwd=root, env={"PATH": os.environ["PATH"]}, timeout=30)
        return json.loads(raw)
    assert cli("check")["sha256"] == pin
    result = cli("checkout", "--destination", root / "checkout")
    assert result == {"revision": "R10.49.44", "commit": "75481c712df20cd7190760e8632219058eab9404"}


@pytest.mark.parametrize("bad", ["extra-ref", "wrong-commit", "broken-pack"])
def test_repacked_ref_and_contents_are_checked_even_under_a_new_hash(source, tmp_path, bad):
    bundle, _ = source
    raw = bundle.read_bytes()
    if bad == "extra-ref":
        raw = raw.replace(b"\n\nPACK", b"\n" + history.COMMITS[history.VERSIONS[-1]].encode() +
                          b" refs/heads/elsewhere\n\nPACK", 1)
    elif bad == "wrong-commit":
        raw = raw.replace(history.COMMITS["R10.49.43"].encode(), history.COMMITS["R10.49.42"].encode(), 1)
    else:
        raw = raw[:-50]
    assert raw != bundle.read_bytes()
    changed, root = tmp_path.resolve() / "modified.bundle", tmp_path.resolve() / "restored"
    changed.write_bytes(raw)
    with pytest.raises(ValueError):
        history.checkout(changed, sha256(raw).hexdigest(), root)
    assert not root.exists()


@pytest.mark.parametrize("bad", ["vault", "google43", "standard44"])
def test_missing_or_wrong_inputs_do_not_emit_a_partial_bundle(source, tmp_path, bad):
    folder = tmp_path.resolve()
    target = folder / "new.bundle"
    vault, third, fourth = VAULT, SERVER43, SERVER44
    if bad == "vault":
        vault = source[0]
    elif bad == "google43":
        third = folder
        shutil.copyfile(SERVER43 / "standard.tar.gz", third / "standard.tar.gz")
        shutil.copyfile(SERVER44 / "google.tar.gz", third / "google.tar.gz")
    else:
        fourth = SERVER43
    with pytest.raises(ValueError, match="검토한 원본"):
        history.build(vault, third, fourth, target)
    assert not target.exists()


@pytest.mark.parametrize("bad", ["sha256", "symlink", "hardlink", "revision", "existing"])
def test_fail_before_git_or_touching_original_data(tmp_path, bad, monkeypatch):
    folder = tmp_path.resolve()
    source, candidate, dest = folder / "bundle", folder / "input", folder / "restore"
    source.write_bytes(b"original")
    pin = sha256(b"original").hexdigest()
    version = history.VERSIONS[-1]
    if bad == "symlink":
        candidate.symlink_to(source)
    elif bad == "hardlink":
        os.link(source, candidate)
    else:
        candidate = source
    if bad == "sha256":
        pin = "a" * 64
    elif bad == "revision":
        version = "main"
    elif bad == "existing":
        dest.mkdir()
        (dest / "data").write_bytes(b"preserve")
    monkeypatch.setattr(history.history, "_init", lambda *a, **k: pytest.fail("rejected before Git"))
    with pytest.raises(ValueError):
        history.checkout(candidate, pin, dest, version)
    if bad == "existing":
        assert (dest / "data").read_bytes() == b"preserve"
    else:
        assert not dest.exists()
    assert source.read_bytes() == b"original"


def test_unsupported_recipe_refused():
    with pytest.raises(ValueError):
        history._recipe_patch(b"no reviewed asset list")


def test_edition_disagreement_and_unlisted_changes_refused(tmp_path):
    def read(server, edition):
        output = BytesIO()
        with tarfile.open(fileobj=output, mode="w:gz") as tar:
            item = "src/autograde/example.py"
            data = edition.encode()
            manifest = json.dumps({item: sha256(data).hexdigest()}).encode()
            for key, raw in ((item, data), (".autograde-source-manifest.json", manifest)):
                record = tarfile.TarInfo(history._SOURCE + key)
                record.size = len(raw)
                tar.addfile(record, BytesIO(raw))
        return output.getvalue(), b"", ""
    with pytest.raises(ValueError, match="두 판"):
        history._common_sources(SimpleNamespace(read_verified=read), tmp_path)
    same = SimpleNamespace(read_verified=lambda *args: read(tmp_path, "standard"))
    with pytest.raises(ValueError, match="변경 파일"):
        history._advance(tmp_path, same, tmp_path, {"src/autograde/allowed.py"})
