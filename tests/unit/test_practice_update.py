"""R10.49.40 → .41. These checks never act on an installed server."""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import sys
import tarfile
from zipfile import ZipFile

import pytest

from scripts import build_practice_update as update
from test_bicycle_proxy_review import _install, _review, pytestmark  # noqa: F401
from test_transfer_update import _load


OUT = Path(__file__).resolve().parents[3] / "output"
PREVIOUS = Path(os.environ.get("AUTOGRADE_TEST_AUTOSAVE_PREVIOUS",
                               OUT / "Autograde-Python-Institution-R10.49.40/server"))
SERVER = Path(os.environ.get("AUTOGRADE_TEST_AUTOSAVE_SERVER",
                             OUT / "Autograde-Python-Institution-R10.49.41/server"))
ACTUAL = pytest.mark.skipif(not PREVIOUS.is_dir() or not SERVER.is_dir(), reason="Requires .40 and .41 archives")
ZIP_SHA = "50fc12179f7b2eb7ce0a53c88f9abcfb3184dcb12a8f3e80ed6617135bd7d9e2"


@pytest.fixture
def kit(tmp_path):
    dest = tmp_path.resolve() / "maintenance"
    update.install_tool(dest)
    return dest


def test_only_same_edition_new_route(kit, monkeypatch):
    cli = runpy.run_path(str(kit / "maintain.py"))
    modules = kit / "scripts/deploy"
    assert cli["TOOLS"] == {p.name: sha256(p.read_bytes()).hexdigest() for p in modules.iterdir()}
    assert cli["AUTOSAVE"] == update.TARGET
    assert set(cli["MANIFESTS"].values()) == set(update.PAYLOADS) == {
        (edition, version) for edition in ("standard", "google") for version in (40, 41)}
    switch = _load(kit, monkeypatch)
    assert update.TRANSITION in switch._SCHEMA_28_STEPS
    assert update.previous.TRANSITION not in switch._SCHEMA_28_STEPS
    policy = sys.modules["upgrade_web"]
    assert policy.RELEASES == cli["MANIFESTS"]
    assert policy.PAYLOADS == update.PAYLOADS
    assert policy.transition(40) == update.TRANSITION
    route = cli["check_route"]
    route(40, 41, "upgrade-plan", False)
    route(40, 41, "upgrade", True)
    route(41, 41, "upgrade", False)
    route(40, 41, "recover-upgrade", False)
    with pytest.raises(ValueError, match="--backup-sha256"):
        route(40, 41, "upgrade", False)
    with pytest.raises(ValueError, match="복귀"):
        route(41, 41, "rollback-plan", True)
    with pytest.raises(ValueError):
        route(41, 40, "upgrade", True)
    for invalid in (None, 39, 40.0, "40", True, 41.0, 42):
        with pytest.raises(ValueError):
            policy.transition(invalid)
        with pytest.raises(ValueError):
            route(invalid, 41, "upgrade-plan", True)
        with pytest.raises(ValueError):
            route(40, invalid, "upgrade-plan", True)


@pytest.mark.parametrize("platform", ["ubuntu", "macos"])
def test_proxy_checks_show_post_route_and_leave_custom_config_intact(kit, platform):
    root = _install(kit, platform, previous=False)
    result = _review(kit, root)
    assert result["practice_draft_route"] == result["assignment_transfer_route"] == "web-default"
    assert "POST /student/api/course/{course}/assignments/{assignment}/practice-draft" in result["message"]
    path = root / "config/nginx-next.locations.conf"
    original = path.read_bytes() + b"# local change\n"
    path.write_bytes(original)
    assert _review(kit, root)["practice_draft_route"] == "manual-review"
    assert path.read_bytes() == original


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_full_rehearsal_pins_match_the_kit_and_deny_wrong_direction(monkeypatch, edition, other):
    suite = update.ROOT / "tests/isolated"
    monkeypatch.syspath_prepend(str(suite))
    checks = runpy.run_path(str(suite / "test_python_dashboard_upgrade.py"))
    previous, current = update.previous.TARGET, update.TARGET
    transition = checks["_transition"]
    assert checks["BICYCLE_INPUTS"][40] == previous
    assert checks["BICYCLE_INPUTS"][41] == current
    assert transition(previous[edition], current[edition]) == (update.TRANSITION, edition)
    for wrong in ((previous[edition], current[other]), (current[edition], previous[edition]),
                  (current[edition], current[edition]), (checks["BICYCLE_INPUTS"][39][edition], current[edition])):
        with pytest.raises(pytest.UsageError):
            transition(*wrong)


@ACTUAL
def test_update_archive_is_reproducible_and_rejects_foreign_or_modified_inputs(kit):
    output = kit.parent / update.ARCHIVE
    assert update.build(SERVER, output) == ZIP_SHA == sha256(output.read_bytes()).hexdigest()
    assert update.build(SERVER, kit.parent / "repeat.zip") == ZIP_SHA
    with pytest.raises(ValueError, match="새 ZIP"):
        update.build(SERVER, output)
    other = kit.parent / "wrong.zip"
    with pytest.raises(ValueError, match="대조"):
        update.build(PREVIOUS, other)
    assert not other.exists()
    with ZipFile(output) as package:
        assert package.read("SHA256SUMS").decode().splitlines() == [
            f"{sha256(package.read(key)).hexdigest()}  {key}" for key in package.namelist() if key != "SHA256SUMS"]
        assert update.TRANSITION in package.read("README.md").decode()
    (kit / "server").mkdir()
    src = kit / "server/standard.tar.gz"
    cli = runpy.run_path(str(kit / "maintain.py"))
    src.write_bytes((SERVER / "google.tar.gz").read_bytes())
    with pytest.raises(ValueError, match="동일한 판"):
        cli["stage"](kit, "standard", kit.parent / "stage")
    src.write_bytes((SERVER / "standard.tar.gz").read_bytes())
    (kit / "scripts/deploy/upgrade_web.py").write_text("raise AssertionError()")
    with pytest.raises(ValueError, match="대조"):
        cli["stage"](kit, "standard", kit.parent / "stage")


def _source(destination, version, edition):
    folder, pins = (PREVIOUS, update.previous.TARGET) if version == 40 else (SERVER, update.TARGET)
    archive = folder / (edition + ".tar.gz")
    assert sha256(archive.read_bytes()).hexdigest() == pins[edition]
    with tarfile.open(archive, "r:gz") as stream:
        stream.extractall(destination, filter="data")
    return destination / "Autograde-Institution-Python/source"


@ACTUAL
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_installed_source_and_wheel_must_both_match(kit, monkeypatch, edition):
    switch = _load(kit, monkeypatch)
    core = sys.modules["upgrade_compatibility"]
    old = _source(kit.parent / "old", 40, edition)
    new = _source(kit.parent / "new", 41, edition)
    wrong = _source(kit.parent / "other", 41, "google" if edition == "standard" else "standard")
    a, b = core._inspect(old), core._inspect(new)
    assert {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)} == {"autograde/instructor_course_start.py"}
    plan = switch.check_compatibility(old, new, "upgrade-plan")
    assert plan == switch.check_compatibility(old, new, "upgrade")
    assert plan["reviewed_transition"] == update.TRANSITION and plan["edition"] == edition
    assert not plan["migration_required"] and not plan["rollback_supported"]
    assert plan["source_platform_schema"] == plan["platform_schema"] == 28
    assert "reviewed_transition" not in switch.check_compatibility(new, new)
    for before, after in ((old, wrong), (new, old), (old, old)):
        with pytest.raises(ValueError, match="같은 판"):
            switch.check_compatibility(before, after)
    with pytest.raises(ValueError, match="되돌릴"):
        switch.check_compatibility(new, old, "rollback-plan")
    name = "web/src/features/student/PracticeDraftPanel.tsx"
    file = new / name
    file.write_bytes(file.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="실제 파일"):
        switch.check_compatibility(old, new)
    index = new / ".autograde-source-manifest.json"
    manifest = json.loads(index.read_bytes())
    manifest[name] = sha256(file.read_bytes()).hexdigest()
    index.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="설치 목록"):
        switch.check_compatibility(old, new)
