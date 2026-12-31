"""R10.49.47 source inspection works away from the working tree and never patches it."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from scripts import python_source_4947 as source

if sys.platform not in ("darwin", "linux"):
    pytest.skip("The internal review utility targets macOS and Ubuntu.", allow_module_level=True)

SCRIPT = Path(source.__file__).resolve()
SNAPSHOT = "951e2c418105f46cc21547e96daa3d8dbc72efefc3c92e13fbef74c019a568f1"


def test_release_identities_bound_to_issued_records():
    evidence = SCRIPT.parents[1] / "docs/testing/assets"
    trial = json.loads((evidence / "portal-delivery/release.json").read_bytes())
    patch = json.loads((evidence / "portal-update/release.json").read_bytes())
    engine, release = source.load_engine()
    assert patch["target"] == release.version == "R10.49.47"
    assert source.UPDATE == (patch["size_bytes"], patch["sha256"])
    assert engine.BASE == trial["source_commit"] and trial["modified"]
    assert set(source.OPERATORS) == set(release.archives) == {"standard", "google"}
    for name, item in trial["editions"].items():
        assert source.OPERATORS[name][1] == item["zip_sha256"]
        assert release.archives[name][1] == item["server_sha256"] == patch["editions"][name]["after_sha256"]
    data = SCRIPT.with_name(release.baseline).read_bytes()
    assert sha256(data).hexdigest() == release.baseline_sha256
    older = json.loads(data)["different_git_blobs"]
    assert not older.keys() & source.EXTRA_BASE_BLOBS.keys()
    changes = older | source.EXTRA_BASE_BLOBS
    assert len(changes) == 217 and list(changes.values()).count(None) == 51
    assert changes["web/src/components/SkipToContent.tsx"] is None


@pytest.mark.parametrize("option", [
    ["--require-head"], ["--output", "copy", "--check", "copy"], ["--rebuild"],
    ["--npm-cache", "cache"], ["--setuptools", "setup"], ["--target", "46"],
])
def test_invalid_combinations_do_not_run_the_reader(option):
    with pytest.raises(SystemExit) as exc:
        source.main(["--portal", ".", "--update", "update.zip", *option])
    assert exc.value.code == 2


def test_engine_verified_before_import(tmp_path):
    shutil.copyfile(SCRIPT, tmp_path / SCRIPT.name)
    (tmp_path / "python_source_4930.py").write_text('open("unsafe", "w").close()')
    proc = subprocess.run([sys.executable, "-ISB", SCRIPT.name, "--portal", ".", "--update", "unread.zip"],
                          cwd=tmp_path, capture_output=True, timeout=10)
    assert proc.returncode == 1 and not (tmp_path / "unsafe").exists()
    assert "python_source_4930.py" in json.loads(proc.stderr)["error"]


@pytest.fixture
def archives():
    out = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", SCRIPT.parents[2] / "output")).resolve()
    portal = out / "Autograde-Portal-Trial"
    patch = out / "Autograde-Portal-Update/Autograde-Portal-Update-R10.49.47.zip"
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not (portal.exists() and patch.exists()):
        pytest.skip("Requires both released .47 portal installer ZIPs and the .47 update ZIP")
    return portal, patch


def test_standalone_restore_is_exact_and_never_overwrites(tmp_path, archives):
    portal, patch = archives
    base = tmp_path.resolve()
    for item in (SCRIPT.name, "python_source_4930.py", "python_source_base_4940.json"):
        shutil.copyfile(SCRIPT.with_name(item), base / item)
    copy = base / "복원한 개발 원본"
    cmd = [sys.executable, "-ISB", SCRIPT.name, "--portal", portal, "--update", patch]
    for option in ("--output", "--check"):
        result = json.loads(subprocess.check_output([*cmd, option, copy], cwd=base, timeout=30))
        assert result["ok"] and result["restored_files_checked"] and result["same_update_targets"]
        assert result["build"] is None and result["trial"] and result["production_approved"] is False
        assert result["inventory_sha256"] == SNAPSHOT == sha256((copy / "inventory.json").read_bytes()).hexdigest()
        assert result["source_files"] == 426
        assert result["base_comparison"] == dict(matched=209, modified=166, missing=51)
    assert len([f for f in (copy / "source").rglob("*") if f.is_file()]) == 426
    assert not (copy / "source/release").exists() and not (copy / ".git").exists()
    changed = copy / "source/web/src/components/SkipToContent.tsx"
    changed.write_text("// local edit")
    for option in ("--output", "--check"):
        rejected = subprocess.run([*cmd, option, copy], cwd=base, capture_output=True, timeout=30)
        assert rejected.returncode == 1 and not json.loads(rejected.stderr)["ok"]
        assert changed.read_text() == "// local edit"


@pytest.mark.parametrize("wrong", ["operator", "update", "link"])
def test_rejects_swapped_edited_or_aliased_archives_before_restore(tmp_path, archives, wrong, capsys):
    portal, update = archives
    root = tmp_path.resolve()
    if wrong == "update":
        altered = root / update.name
        data = update.read_bytes()
        altered.write_bytes(data[:100] + bytes([data[100] ^ 1]) + data[101:])
        update = altered
    else:
        for edition in source.OPERATORS:
            name = f"Autograde-Portal-{edition}.zip"
            if wrong == "link":
                (root / name).symlink_to(portal / name)
            else:
                other = "google" if edition == "standard" else "standard"
                shutil.copyfile(portal / f"Autograde-Portal-{other}.zip", root / name)
        portal = root
    dest = root / "unused"
    assert source.main(["--portal", str(portal), "--update", str(update), "--output", str(dest)]) == 1
    assert not json.loads(capsys.readouterr().err)["ok"] and not dest.exists()


def test_stale_checkout_prevents_rebuild_and_any_write(tmp_path, archives, monkeypatch, capsys):
    portal, update = archives
    engine, release = source.load_engine()
    monkeypatch.setattr(source, "load_engine", lambda: (engine, release))
    monkeypatch.setattr(engine, "git_tree", lambda *_: ("f" * 40, {}))
    monkeypatch.setattr(engine, "rebuild", lambda *_: pytest.fail("unexpected rebuild"))
    dest = tmp_path.resolve() / "unused"
    result = source.main(["--portal", str(portal), "--update", str(update), "--output", str(dest),
                          "--repository", ".", "--require-head", "--rebuild", "--setuptools", "a", "--npm-cache", "b"])
    assert result == 1 and not dest.exists()
    report = json.loads(capsys.readouterr().err)
    assert report["head_comparison"]["counts"]["missing"] == 426 and report["build"] is None


def test_reconstruct_both_archive_hashes_without_local_project_files(archives):
    engine, release = source.load_engine()
    files, kits = source.review(engine, release, *archives)
    for edition, kit in kits.items():
        digest = engine.rebuilt_hash(kit, files, kit["source/" + engine.WHEEL], kit["source/" + engine.LOCK])
        assert digest == source.SERVERS[edition][1]


def test_offline_rebuild_of_server_and_next_when_supplied(archives, capsys):
    setup, cache = os.environ.get("AUTOGRADE_SOURCE_TEST_SETUPTOOLS"), os.environ.get("AUTOGRADE_SOURCE_TEST_NPM")
    if not setup and not cache:
        pytest.skip("Set both reviewed offline inputs to run the full Python and Next.js rebuild")
    assert setup and cache
    portal, patch = archives
    assert source.main(["--portal", str(portal), "--update", str(patch), "--rebuild",
                        "--setuptools", setup, "--npm-cache", cache]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["build"]["python"]["rebuilt_archives"] == result["server_sha256"]
    assert result["build"]["python"]["wheel_sha256"] == "d61ff7a7a47c1663e0aa7ad5d4d93143e072b23860e7acbf3daa790cdb981861"
    web = result["build"]["web"]
    assert web["next_built"] and web["semver_verified"] and web["app_paths"] == 9
    assert web["generated_assets_byte_compared"] is False
