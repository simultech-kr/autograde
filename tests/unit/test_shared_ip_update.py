"""R10.49.41 → .42. These checks never act on an installed server."""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import sys
import tarfile
from zipfile import ZipFile

import pytest

from scripts import build_shared_ip_update as update
from test_bicycle_proxy_review import _install, _review, pytestmark  # noqa: F401
from test_transfer_update import _load
from scripts.deploy import deployment_config


OUT = Path(__file__).resolve().parents[3] / "output"
PREVIOUS = Path(os.environ.get("AUTOGRADE_TEST_SHARED_IP_PREVIOUS",
                               OUT / "Autograde-Python-Institution-R10.49.41/server"))
SERVER = Path(os.environ.get("AUTOGRADE_TEST_SHARED_IP_SERVER",
                             OUT / "Autograde-Python-Institution-R10.49.42/server"))
ACTUAL = pytest.mark.skipif(not PREVIOUS.is_dir() or not SERVER.is_dir(), reason="Requires .41 and .42 archives")
ZIP_SHA = "5dd5ea9055705a8c2ae110ff0a83a52e5b612427ddb44ba4c38d1322efc78a17"


@pytest.fixture
def kit(tmp_path):
    dest = tmp_path.resolve() / "maintenance"
    update.install_tool(dest)
    return dest


def test_only_same_edition_new_route(kit, monkeypatch):
    cli = runpy.run_path(str(kit / "maintain.py"))
    modules = kit / "scripts/deploy"
    assert cli["TOOLS"] == {p.name: sha256(p.read_bytes()).hexdigest() for p in modules.iterdir()}
    assert cli["SHARED_IP"] == update.TARGET
    assert set(cli["MANIFESTS"].values()) == set(update.PAYLOADS) == {
        (edition, version) for edition in ("standard", "google") for version in (41, 42)}
    switch = _load(kit, monkeypatch)
    assert update.TRANSITION in switch._SCHEMA_28_STEPS
    assert update.previous.TRANSITION not in switch._SCHEMA_28_STEPS
    policy = sys.modules["upgrade_web"]
    assert policy.RELEASES == cli["MANIFESTS"]
    assert policy.PAYLOADS == update.PAYLOADS
    assert policy.transition(41) == update.TRANSITION
    route = cli["check_route"]
    route(41, 42, "upgrade-plan", False)
    route(41, 42, "upgrade", True)
    route(42, 42, "upgrade", False)
    route(41, 42, "recover-upgrade", False)
    with pytest.raises(ValueError, match="--backup-sha256"):
        route(41, 42, "upgrade", False)
    with pytest.raises(ValueError, match="복귀"):
        route(42, 42, "rollback-plan", True)
    with pytest.raises(ValueError):
        route(42, 41, "upgrade", True)
    for invalid in (None, 40, 41.0, "41", True, 42.0, 43):
        with pytest.raises(ValueError):
            policy.transition(invalid)
        with pytest.raises(ValueError):
            route(invalid, 42, "upgrade-plan", True)
        with pytest.raises(ValueError):
            route(41, invalid, "upgrade-plan", True)


@pytest.mark.parametrize("platform", ["ubuntu", "macos"])
def test_review_only_suggests_separate_limits_for_exact_defaults(kit, platform):
    # Fixtures render an actual pair of institution files for one profile.
    old = kit.parent / "issued"
    update.previous.install_tool(old)
    root = _install(old, platform, previous=False)
    result = _review(kit, root)
    assert result["status"] == "review-needed"
    assert result["practice_draft_route"] == "shared-course"
    assert result["changes"] == ["practice-draft-rate-limit"]
    candidate = kit.parent / "plan.conf"
    with_candidate = _review(kit, root, candidate=candidate)
    expected, _ = deployment_config._render_nginx(
        deployment_config.load_profile(root / "deployment.json"), kit / "proxy", root)
    assert candidate.read_bytes() == expected.encode()
    assert with_candidate["candidate_sha256"] == sha256(candidate.read_bytes()).hexdigest()
    assert candidate.stat().st_mode & 0o777 == 0o600
    assert "portal_drafts:2m rate=32r/s" in expected
    assert "limit_req zone=portal_drafts burst=160 delay=40" in expected
    assert 'add_header Retry-After "2" always' in expected
    assert "limit_req zone=portal_course burst=160 nodelay" in expected
    _review(kit, root, candidate=candidate, error=True)
    assert candidate.read_bytes() == expected.encode()


@pytest.mark.parametrize("platform", ["ubuntu", "macos"])
def test_proxy_checks_show_post_route_and_leave_custom_config_intact(kit, platform):
    root = _install(kit, platform, previous=False)
    result = _review(kit, root)
    assert result["practice_draft_route"] == "dedicated"
    assert result["status"] == "separate-ready" and not result["changes"]
    assert result["assignment_transfer_route"] == "web-default"
    destination = kit.parent / "proposal.conf"
    _review(kit, root, candidate=destination, error=True)
    assert not destination.exists()
    assert "POST /student/api/course/{course}/assignments/{assignment}/practice-draft" in result["message"]
    path = root / "config/nginx-next.locations.conf"
    original = path.read_bytes() + b"# local change\n"
    path.write_bytes(original)
    custom = _review(kit, root)
    assert custom["practice_draft_route"] == "manual-review" and custom["status"] == "custom-config"
    _review(kit, root, candidate=destination, error=True)
    assert not destination.exists()
    assert path.read_bytes() == original


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_full_rehearsal_pins_match_the_kit_and_deny_wrong_direction(monkeypatch, edition, other):
    suite = update.ROOT / "tests/isolated"
    monkeypatch.syspath_prepend(str(suite))
    checks = runpy.run_path(str(suite / "test_python_dashboard_upgrade.py"))
    previous, current = update.previous.TARGET, update.TARGET
    transition = checks["_transition"]
    assert checks["BICYCLE_INPUTS"][41] == previous
    assert checks["BICYCLE_INPUTS"][42] == current
    assert transition(previous[edition], current[edition]) == (update.TRANSITION, edition)
    for wrong in ((previous[edition], current[other]), (current[edition], previous[edition]),
                  (current[edition], current[edition]), (checks["BICYCLE_INPUTS"][40][edition], current[edition])):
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
        guide = package.read("README.md").decode()
        assert update.TRANSITION in guide and "--candidate" in guide and "manual-review" in guide
        assert sha256(package.read(update.PORTAL)).hexdigest() == update.PORTAL_42
        assert sha256(package.read("proxy/previous-portal.conf.example")).hexdigest() == update.ORIGINAL[update.PORTAL]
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
    folder, pins = (PREVIOUS, update.previous.TARGET) if version == 41 else (SERVER, update.TARGET)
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
    old = _source(kit.parent / "old", 41, edition)
    new = _source(kit.parent / "new", 42, edition)
    wrong = _source(kit.parent / "other", 42, "google" if edition == "standard" else "standard")
    a, b = core._inspect(old), core._inspect(new)
    portal = update.PORTAL.removeprefix("proxy/")
    assert {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)} == {portal}
    originals = json.loads((old / ".autograde-source-manifest.json").read_text())
    candidates = json.loads((new / ".autograde-source-manifest.json").read_text())
    assert a[portal] == originals[portal] == update.ORIGINAL[update.PORTAL]
    assert b[portal] == candidates[portal] == update.PORTAL_42
    assert {k for k in originals.keys() | candidates.keys() if originals.get(k) != candidates.get(k)} == {
        portal, "web/src/features/student/PracticeDraftPanel.tsx", "web/src/features/student/client.ts",
        "web/tests/practice-editor.test.ts", "web/tests/student-client-retry.test.ts",
    }
    plan = switch.check_compatibility(old, new, "upgrade-plan")
    assert plan == switch.check_compatibility(old, new, "upgrade")
    assert plan["reviewed_transition"] == update.TRANSITION and plan["edition"] == edition
    assert plan["proxy_policy"] == "manual-review-required"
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


@pytest.mark.parametrize("path", ["proxy/deployment_config.py", "scripts/deploy/upgrade_tree.py", "extra.py"])
def test_refuse_tampered_updater_input(monkeypatch, tmp_path, path):
    original = update.previous.install_tool

    def changed(folder):
        original(folder)
        (folder / path).write_text("raise AssertionError()")

    monkeypatch.setattr(update.previous, "install_tool", changed)
    with pytest.raises(ValueError, match="대조|목록"):
        update.install_tool(tmp_path.resolve() / "modified")
