"""Exercise only the .39 → .40 adapter against both reviewed institutional payloads."""
from contextlib import closing
from hashlib import sha256
import importlib
import json
from pathlib import Path
import runpy
import sqlite3
import sys
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts import build_transfer_update as update
from scripts.classroom_performance_policy import PERFORMANCE
from test_bicycle_proxy_review import _install, _review, pytestmark  # noqa: F401


OUT = Path(__file__).resolve().parents[3] / "output"
SERVER = {v: OUT / f"Autograde-Python-Institution-R10.49.{v}/server" for v in (39, 40)}
ACTUAL = pytest.mark.skipif(not all(s.is_dir() for s in SERVER.values()), reason="Requires .39 and .40 archives")
CHANGED = {"assignment_case_review", "assignment_transfer", "instructor_assignment_transfer",
           "instructor_web", "platform_http"}


@pytest.fixture
def kit(tmp_path):
    directory = tmp_path.resolve() / "kit"
    update.install_tool(directory)
    return directory


def _load(kit, monkeypatch):
    monkeypatch.syspath_prepend(str(update.ROOT / "scripts/deploy"))
    monkeypatch.syspath_prepend(str(kit / "scripts/deploy"))
    for name in ("upgrade_tree", "upgrade_web", "upgrade_compatibility", "upgrade_release"):
        # Prevent one updater's module cache from affecting a different one.
        monkeypatch.setitem(sys.modules, name, None)
        del sys.modules[name]
    return importlib.import_module("upgrade_release")


def test_catalog_and_exact_same_edition_route(kit, monkeypatch):
    program = runpy.run_path(str(kit / "maintain.py"))
    modules = kit / "scripts/deploy"
    assert program["TOOLS"] == {p.name: sha256(p.read_bytes()).hexdigest() for p in modules.iterdir()}
    assert program["TRANSFER"] == update.TARGET
    assert set(program["MANIFESTS"].values()) == set(update.PAYLOADS) == {
        (ed, version) for ed in ("standard", "google") for version in (39, 40)}
    switcher = _load(kit, monkeypatch)
    assert update.TRANSITION in switcher._SCHEMA_28_STEPS
    assert "performance-r10.49.38-r10.49.39" not in switcher._SCHEMA_28_STEPS
    policy = sys.modules["upgrade_web"]
    assert policy.RELEASES == program["MANIFESTS"]
    assert policy.PAYLOADS == update.PAYLOADS
    route = program["check_route"]
    route(39, 40, "upgrade-plan", False)
    route(39, 40, "upgrade", True)
    route(40, 40, "upgrade", False)
    with pytest.raises(ValueError, match="--backup-sha256"):
        route(39, 40, "upgrade", False)
    with pytest.raises(ValueError, match="복귀"):
        route(40, 40, "rollback-plan", True)
    with pytest.raises(ValueError):
        route(40, 39, "upgrade", True)
    for wrong in (None, 38, 38.0, "39", True, 39.0, 41):
        with pytest.raises(ValueError):
            policy.transition(wrong)
        with pytest.raises(ValueError):
            route(wrong, 40, "upgrade-plan", True)


@pytest.mark.parametrize("platform", ["ubuntu", "macos"])
def test_proxy_review_preserves_previous_configuration(kit, platform):
    previous = kit.parent / "previous"
    update.previous.install_tool(previous, target=39)
    root = _install(previous, platform, previous=False)
    assert _review(kit, root)["assignment_transfer_route"] == "web-default"
    path = root / "config/nginx.conf"
    original = path.read_bytes() + b"# campus-owned override\n"
    path.write_bytes(original)
    assert _review(kit, root)["assignment_transfer_route"] == "manual-review"
    assert path.read_bytes() == original


@ACTUAL
def test_reproducible_kit_checks_all_payloads_and_rejects_untrusted_files(kit):
    output = kit.parent / update.ARCHIVE
    digest = update.build(SERVER[40], output)
    assert digest == "93273a40a7adb26d662462bc8682c7822cc4baccc914fb7f3a0947be7ef915a2"
    assert digest == sha256(output.read_bytes()).hexdigest()
    assert update.build(SERVER[40], kit.parent / "duplicate.zip") == digest
    with pytest.raises(ValueError, match="새 ZIP"):
        update.build(SERVER[40], output)
    wrong = kit.parent / "wrong.zip"
    with pytest.raises(ValueError, match="대조"):
        update.build(SERVER[39], wrong)
    assert not wrong.exists()
    with ZipFile(output) as archive:
        assert archive.read("SHA256SUMS").decode().splitlines() == [
            f"{sha256(archive.read(key)).hexdigest()}  {key}" for key in archive.namelist() if key != "SHA256SUMS"]
        assert update.TRANSITION in archive.read("README.md").decode()
    (kit / "server").mkdir()
    server = kit / "server/standard.tar.gz"
    cli = runpy.run_path(str(kit / "maintain.py"))
    server.write_bytes((SERVER[40] / "google.tar.gz").read_bytes())
    with pytest.raises(ValueError, match="동일한 판"):
        cli["stage"](kit, "standard", kit.parent / "stage")
    server.write_bytes((SERVER[40] / "standard.tar.gz").read_bytes())
    (kit / "scripts/deploy/upgrade_web.py").write_text("raise AssertionError()")
    with pytest.raises(ValueError, match="대조"):
        cli["stage"](kit, "standard", kit.parent / "stage")


def _source(folder, version, edition):
    path = SERVER[version] / (edition + ".tar.gz")
    assert sha256(path.read_bytes()).hexdigest() == (PERFORMANCE if version == 39 else update.TARGET)[edition]
    with tarfile.open(path, "r:gz") as archive:
        archive.extractall(folder, filter="data")
    return folder / "Autograde-Institution-Python/source"


@ACTUAL
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_real_source_and_wheel_coverage(kit, monkeypatch, edition):
    switch = _load(kit, monkeypatch)
    core = sys.modules["upgrade_compatibility"]
    old = _source(kit.parent / "old", 39, edition)
    new = _source(kit.parent / "new", 40, edition)
    wrong = _source(kit.parent / "other", 40, "google" if edition == "standard" else "standard")
    a, b = core._inspect(old), core._inspect(new)
    assert {k for k in set(a) | set(b) if a.get(k) != b.get(k)} == {f"autograde/{name}.py" for name in CHANGED}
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
    file = new / "src/autograde/assignment_transfer.py"
    file.write_bytes(file.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="실제 파일"):
        switch.check_compatibility(old, new)
    index = new / ".autograde-source-manifest.json"
    manifest = json.loads(index.read_bytes())
    manifest["src/autograde/assignment_transfer.py"] = sha256(file.read_bytes()).hexdigest()
    index.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="설치 목록"):
        switch.check_compatibility(old, new)


@ACTUAL
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_staged_switch_rechecks_real_backup_and_preserves_history(kit, monkeypatch, edition):
    """Real stored archives, wheel files, stopped SQLite and backup checks.

    No network, npm, subprocess installer or web service. Build only the
    Python environment needed to verify backups in each version. Stub the
    platform and web process checks, leaving the switcher itself unmodified.
    """
    import shutil
    import sysconfig
    import venv
    from autograde.course_admin import CourseAdminService
    from autograde.deployment_backup import create_snapshot
    from autograde.platform_auth import create_or_load_auth_secret
    from autograde.platform_bundle import BundleStore
    from autograde.platform_state import PlatformStateStore
    from autograde.settings import AppPaths

    root = kit.parent / "school"
    (root / "run").mkdir(parents=True, mode=0o700)
    root.chmod(0o700)
    stage = kit.parent / "workspace"
    stage.mkdir()
    (kit / "server").mkdir()
    shutil.copyfile(SERVER[40] / (edition + ".tar.gz"), kit / "server" / (edition + ".tar.gz"))
    cli = runpy.run_path(str(kit / "maintain.py"))
    program, candidate, target = cli["stage"](kit, edition, stage)
    assert target == 40
    monkeypatch.syspath_prepend(str(program.parent))
    for name in ("upgrade_tree", "upgrade_web", "upgrade_compatibility", "upgrade_release",
                 "deployment_config", "deploy", "supervisor"):
        monkeypatch.setitem(sys.modules, name, None)
        del sys.modules[name]
    change = importlib.import_module("upgrade_release")
    deploy = importlib.import_module("deploy")
    assert Path(change.__file__).parent == Path(deploy.__file__).parent == program.parent
    old = _source(kit.parent / "old", 39, edition)
    old_manifest = deploy.source_files(old)
    deploy._copy_snapshot(old, root / "source", old_manifest)

    def install_python(base, *_):
        venv.EnvBuilder(with_pip=False, symlinks=True).create(base / ".venv")
        site = base / ".venv/lib/python3.12/site-packages"
        # Current dependencies only, after the installed wheel. Neither
        # package root may come from the checkout in -IB mode.
        (site / "deps.pth").write_text(sysconfig.get_path("purelib") + "\n")
        wheel, = (base / "source/release").glob("*.whl")
        with ZipFile(wheel) as data:
            data.extractall(site)

    install_python(root)
    monkeypatch.setattr(deploy, "prerequisites", lambda _: {"node": "synthetic"})
    monkeypatch.setattr(deploy, "build_runtime", install_python)
    monkeypatch.setattr(deploy, "_check_listener_ports", lambda _: None)
    monkeypatch.setattr(deploy, "check_platform", lambda _: None)
    monkeypatch.setattr(deploy, "web_runtime_digest", lambda _: "synthetic")
    monkeypatch.setattr(change, "_runtime_check", lambda *_: None)

    profile = dict(deployment="institution", installation_id="math", install_dir=str(root),
                   http_server="uvicorn-asgi", instructor_assignment_languages="python")
    release = deploy.release_id(profile, old_manifest)
    deploy.write_json(root / "deployment.json", profile)
    deploy.write_json(root / change.RECORD, dict(status="installed", source_manifest=old_manifest,
                      web_runtime_sha256="synthetic", binaries={"node": "synthetic"}, release_id=release))
    source = kit.parent / "lesson"
    source.mkdir()
    (source / "main.py").write_text("print(60)\n")
    paths = AppPaths(root / "data").ensure()
    paths.root.chmod(0o700)
    create_or_load_auth_secret(paths.platform_auth_secret)
    CourseAdminService(PlatformStateStore(paths.database))
    BundleStore(paths.bundles).create_from_directory(source, kind="submission")
    (root / "pilot.csv").write_text("key,value\ndata_root,data\ninstructor_next_course_keys,come2201\n")
    history = paths.root / "history.db"
    with closing(sqlite3.connect(history)) as db, db:
        db.executescript("CREATE TABLE result(attempt INTEGER, points INTEGER); "
                         "INSERT INTO result VALUES(1,60),(2,100);")
    backups = kit.parent / "backups"
    backups.mkdir()
    snapshot = create_snapshot(paths, backups, config=root / "pilot.csv", release_id=release)
    assert cli["installed"](root, "upgrade-plan") == (edition, 39)

    def command(operation, digest=None):
        return change.switch(profile, SimpleNamespace(command=operation, source_root=candidate,
                             backup=Path(snapshot["archive"]), backup_sha256=digest or snapshot["sha256"]), deploy)

    def inventory():
        return {p.relative_to(root): sha256(p.read_bytes()).hexdigest() for p in paths.root.rglob("*")
                if p.is_file()} | {"config": (root / "pilot.csv").read_bytes()}

    before = inventory()
    assert command("upgrade-plan")["compatibility"]["reviewed_transition"] == update.TRANSITION
    with pytest.raises(RuntimeError, match="backup_digest_mismatch"):
        command("upgrade", "0" * 64)
    assert inventory() == before

    # Simulate an interruption between moving source/ away and moving
    # .venv/. Only the outgoing record is available to the external CLI.
    move = change._move

    def interrupt(*args):
        move(*args)
        raise InterruptedError("simulated interruption")

    def no_live_recovery(*_):
        raise InterruptedError("process not running")

    with monkeypatch.context() as interrupted:
        interrupted.setattr(change, "_move", interrupt)
        interrupted.setattr(change, "_recover", no_live_recovery)
        with pytest.raises(RuntimeError, match="recover-upgrade"):
            command("upgrade")
    assert not (root / "source").exists() and (root / change.JOURNAL).exists()
    with pytest.raises(ValueError, match="recover-upgrade"):
        cli["installed"](root, "upgrade-plan")
    assert cli["installed"](root, "recover-upgrade") == (edition, 39)
    assert command("recover-upgrade")["status"] == "previous-restored"
    assert command("recover-upgrade")["status"] == "no-pending-upgrade"
    assert cli["installed"](root, "upgrade-plan") == (edition, 39)
    assert inventory() == before

    def introduce_race(*_):
        with closing(sqlite3.connect(history)) as connection, connection:
            connection.execute("INSERT INTO result VALUES(3,80)")

    with monkeypatch.context() as race:
        race.setattr(change, "_runtime_check", introduce_race)
        with pytest.raises(RuntimeError, match="기존 버전을 복구.*backup_not_current"):
            command("upgrade")
    assert cli["installed"](root, "upgrade-plan") == (edition, 39)
    assert not (root / change.JOURNAL).exists()
    with closing(sqlite3.connect(history)) as connection:
        assert connection.execute("SELECT * FROM result").fetchall() == [(1, 60), (2, 100), (3, 80)]
    snapshot = create_snapshot(paths, backups, config=root / "pilot.csv", release_id=release)
    before = inventory()
    switched = command("upgrade", snapshot["sha256"])
    assert switched["status"] == "upgraded" and not switched["started"]
    assert switched["schema_verification"] == dict(verified=True, from_schema=28, to_schema=28, data_changed=False)
    assert switched["snapshot_id"] == snapshot["snapshot_id"]
    assert cli["installed"](root, "upgrade-plan") == (edition, 40)
    assert command("upgrade-plan")["status"] == command("upgrade")["status"] == "up-to-date"
    assert inventory() == before
