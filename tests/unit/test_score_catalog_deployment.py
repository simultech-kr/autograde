"""The picker must be complete in both the release tree and its installed wheel."""
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest

from test_python_institution_kit import checkout, kit  # noqa: F401 -- disposable historical checkout

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "deploy"))
try:
    import deploy
finally:
    sys.path.pop(0)


def _populate(path):
    names = (deploy.SCORE_CATALOG_FILES | deploy.TERM_FILES | set(deploy._TERM_IMPORT_MARKERS)
             | {"src/autograde/workshops/python_lessons.json"})
    for name in names:
        dst = path / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, dst)
    return {name: sha256((path / name).read_bytes()).hexdigest() for name in names}


def test_untracked_trial_includes_exact_quiz_assets_and_rejects_pruned_exports(kit, checkout):
    root, original, _ = checkout
    # A ZIP-only release can still be built. New support is detected in its
    # own files, not by the version of the machine doing the deployment.
    assert set(kit.snapshot(root, trial=False)[0]) == original
    _populate(root)
    # _populate brings in today's instructor_web (including its imports
    # and menu). Pair it with the same portal rather than a historical stub.
    # The current dashboards also import their component trees and shared CSS.
    web = {p.relative_to(ROOT).as_posix() for p in (ROOT / "web/src").rglob("*")
           if p.suffix in {".ts", ".tsx", ".css", ".js"} and p.is_file() and not p.is_symlink()}
    dependencies = (deploy.COURSE_FEATURE_MODULES | {kit.REPORT_HEALTH, *kit.REPORT_HEALTH_IMPORTS}
                    | {"src/autograde/maintenance_notice.js"}
                    | deploy._NAVIGATION_MARKERS.keys()
                    | deploy._FACULTY_SESSION_MARKERS.keys() | web)
    for name in dependencies:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, root / name)
    tracked = sorted(dependencies - kit.TRIAL_FILES - original)
    if tracked:
        subprocess.run(["git", "add", "--", *tracked], cwd=root, check=True)
    (root / "src/autograde/workshops/unlisted.json").write_text("private")
    manifest, _, dirty = kit.snapshot(root, trial=True)
    assert dirty and set(manifest) == original | deploy.SCORE_CATALOG_ASSETS | dependencies
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    assert deploy.source_files(root) == manifest
    for name in deploy.SCORE_CATALOG_ASSETS:
        deploy.write_json(root / deploy.EXPORT_MANIFEST, {k: v for k, v in manifest.items() if k != name})
        for rollback in (False, True):
            with pytest.raises(ValueError, match="score catalog") as err:
                deploy.source_files(root, installed_snapshot=rollback)
            assert name in str(err.value)
        target = root / name
        data = target.read_bytes()
        target.unlink()
        with pytest.raises(ValueError, match="score catalog"):
            kit.snapshot(root, trial=True)
        target.write_bytes(data)


@pytest.mark.parametrize("name", sorted(deploy._SCORE_CATALOG_MARKERS))
def test_catalog_marker_alone_cannot_downgrade_to_an_old_release(tmp_path, name):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / name, path)
    with pytest.raises(ValueError, match="score catalog"):
        deploy.check_score_catalog_source(tmp_path, {name})


@pytest.mark.parametrize("name", sorted(deploy._SCORE_CATALOG_MARKERS.keys() | deploy._TERM_IMPORT_MARKERS.keys()
                                        | {deploy.SCORE_CATALOG_DATA}))
def test_earlier_handlers_or_unreviewed_runtime_data_are_rejected(tmp_path, name):
    manifest = _populate(tmp_path)
    file = tmp_path / name
    if name == "pyproject.toml":
        data = file.read_bytes().replace(b'"workshops/python_score_catalog.json"', b'#"workshops/python_score_catalog.json"')
    elif name == deploy.SCORE_CATALOG_DATA:
        data = b'{}'
    else:
        data = b'earlier ZIP-only implementation'
    file.write_bytes(data)
    manifest[name] = sha256(data).hexdigest()
    with pytest.raises(ValueError, match="score catalog") as err:
        deploy.check_score_catalog_source(tmp_path, manifest)
    assert name in str(err.value)


def _wheel(root, manifest, *, omit=None, change=None, duplicate=None):
    with ZipFile(root / "test.whl", "w") as wheel:
        for key in sorted(manifest):
            if not key.startswith("src/") or key == omit:
                continue
            member = key.removeprefix("src/")
            raw = (root / key).read_bytes()
            wheel.writestr(member, b"x" * len(raw) if key == change else raw)
            if key == duplicate:
                with pytest.warns(UserWarning, match="Duplicate"):
                    wheel.writestr(member, raw)


def test_compare_all_catalog_handlers_to_actual_wheel_including_same_size_changes(tmp_path):
    manifest = _populate(tmp_path)
    deploy.check_score_catalog_source(tmp_path, manifest)
    _wheel(tmp_path, manifest)
    deploy._check_term_wheel(tmp_path, "test.whl", manifest)
    old = {name: value for name, value in manifest.items() if name not in deploy.SCORE_CATALOG_ASSETS}
    with pytest.raises(ValueError, match="unlisted score catalog"):
        deploy._check_term_wheel(tmp_path, "test.whl", old)
    for path in sorted(deploy.SCORE_CATALOG_FILES - {"pyproject.toml"}):
        for fault in ("omit", "change", "duplicate"):
            _wheel(tmp_path, manifest, **{fault: path})
            with pytest.raises(ValueError, match="semester wheel differs") as err:
                deploy._check_term_wheel(tmp_path, "test.whl", manifest)
            assert path.removeprefix("src/") in str(err.value)


def test_isolated_install_check_reads_catalog_only_on_new_releases(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(deploy, "execute", lambda args: calls.append(args))
    deploy.check_python_runtime(tmp_path, {})
    assert all(deploy.SCORE_CATALOG_CHECK not in command for command in calls)
    _populate(tmp_path / "source")
    deploy.check_python_runtime(tmp_path, {})
    assert [tmp_path / ".venv/bin/python", "-IB", "-c", deploy.SCORE_CATALOG_CHECK] in calls
    exec(deploy.SCORE_CATALOG_CHECK, {})
