"""Exercise the actual pyz engine on disposable releases and a populated SQLite class."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import runpy
import subprocess
import sys
from zipfile import ZipFile

import pytest

if sys.platform == "win32":
    pytest.skip("Institutional server maintenance uses POSIX locks", allow_module_level=True)

import test_fast_update_recovery as recovery
import test_ops_transaction_recovery as transactions
from test_portal_ux_update import populated as populated, verify_class
from scripts import build_progress_update as update
from scripts.portal_update import connection_release, login_release, progress_release, seat_release


@pytest.fixture(params=[progress_release, login_release, seat_release, connection_release],
                ids=["progress", "login", "seat", "connection"])
def pair(request):
    return request.param


class Distribution:
    """Map the packaged modules to the older fault harness's test paths."""
    start, end = 1, 2

    def __init__(self, pair):
        self.pair = pair

    def install_tool(self, kit):
        pair = self.pair
        dest = kit / "scripts/deploy"
        dest.mkdir(parents=True)
        with ZipFile(BytesIO(update.package(pair))) as bundle:
            code = bundle.read("operator_checks.py").decode()
            code = code.replace("from progress_release import RELEASES as MANIFESTS, COMMITS",
                                f"MANIFESTS = {pair.RELEASES!r}\nCOMMITS = {pair.COMMITS!r}")
            pins = {}
            for path in bundle.namelist():
                if path.startswith("engine/"):
                    raw = bundle.read(path)
                    (dest / Path(path).name).write_bytes(raw)
                    pins[Path(path).name] = sha256(raw).hexdigest()
            assert f"TOOLS = {dict(sorted(pins.items()))!r}" in bundle.read("__main__.py").decode()
            (kit / "maintain.py").write_text(code + f"\nTOOLS = {pins!r}\n")


def _pin_fixtures(trial):
    for path, version in ((trial.root / "source", 1), (trial.root.parent / "new-release", 2)):
        trial.policy.PAYLOADS["standard", version] = trial.ops._manifest_digest(trial.ops._wheel_payload(path))
    return trial


@pytest.fixture
def school(tmp_path, monkeypatch, populated, pair):
    trial = _pin_fixtures(recovery._campus(tmp_path, monkeypatch, Distribution(pair)))
    (trial.root / "data/state.sqlite3").write_bytes(populated)
    trial.original = recovery._private(trial.root)
    return trial


def _stop_at(action, step):
    # Only the subprocess exits abruptly. The parent checks the persisted
    # journal and recovers with a freshly loaded engine.
    configure = recovery._configure
    recovery._configure = lambda base, patch: _pin_fixtures(configure(base, patch))
    stop = recovery._exit_after if action == "upgrade" else transactions._exit_during_rollback
    stop(Path.cwd(), step)


@pytest.mark.parametrize("action,step", [(a, s) for a in ("upgrade", "rollback") for s in transactions._STEPS]
                         + [("rollback", "place-.venv")])
def test_durable_recovery(school, action, step):
    here = Path(__file__).resolve().parent
    run = subprocess.run([sys.executable, "-IB", "-c",
                          "import sys; sys.path[:0]=sys.argv[1:4]; import test_progress_update as u; u._stop_at(*sys.argv[4:])",
                          here, update.ROOT, update.ROOT / "src", action, step], cwd=school.root.parent, timeout=45)
    assert run.returncode == 93
    before = 1 if action == "upgrade" else 2
    assert school.installed(school.root, "recover-upgrade") == ("standard", before)
    with pytest.raises(ValueError, match="recover-upgrade"):
        school.installed(school.root, "upgrade-plan")
    committed = step == "installed"
    result = school.run("recover-upgrade")
    assert result["status"] == ("switch-completed" if committed else "previous-restored")
    assert school.installed(school.root, "upgrade-plan") == ("standard", 3 - before if committed else before)
    assert school.run("recover-upgrade")["status"] == "no-pending-upgrade"
    verify_class(school)
    if not committed:
        assert school.run(action)["backup_checks"] == 2
        verify_class(school)


@pytest.mark.parametrize("failure", ["build", "second-check", "portal"])
def test_failed_upgrade_restores_previous_class(school, monkeypatch, failure):
    def fail(*_):
        raise RuntimeError("synthetic failure")

    if failure == "build":
        monkeypatch.setattr(recovery.fixtures.deploy, "build_runtime", fail)
    elif failure == "portal":
        monkeypatch.setattr(school.ops, "_runtime_check", fail)
    else:
        evidence = iter([("same", {"submission_receipts": n}) for n in (1, 2)])
        monkeypatch.setattr(school.ops, "_verify_backup", lambda *_: next(evidence))
    with pytest.raises(RuntimeError, match="기존 버전을 복구"):
        school.run("upgrade")
    assert school.run("upgrade-plan")["status"] == "upgrade-available"
    assert not (school.root / school.ops.JOURNAL).exists()
    verify_class(school)


@pytest.mark.parametrize("fault", ["slot", "transition", "rollback", "payload", "edition"])
def test_rollback_requires_exact_provenance(school, fault):
    assert school.run("upgrade")["status"] == "upgraded"
    transactions._save_new_work(school)
    path = school.root / school.ops.RECORD
    if fault == "payload":
        school.policy.PAYLOADS["standard", 1] = "a" * 64
    elif fault == "edition":
        pin = school.ops._manifest_digest(school.ops._read(path)["source_manifest"])
        school.policy.RELEASES[pin] = ("google", 2)
    else:
        state = school.ops._read(path)
        key = dict(slot="last_switch", transition="reviewed_transition", rollback="rollback_supported")[fault]
        state[key] = False if fault == "rollback" else "b" * 32
        recovery.fixtures.deploy.write_json(path, state)
    before = transactions._snapshot(school)
    with pytest.raises(ValueError):
        school.run("rollback-plan")
    assert transactions._snapshot(school) == before
    transactions._verify_new_work(school)


def test_packaging_and_cli_errors(tmp_path):
    out = tmp_path.resolve() / "update.pyz"
    raw = update.package()
    out.write_bytes(raw)
    assert update.package() == raw and len(raw) < 256 * 1024
    with ZipFile(out) as bundle:
        assert all(n.endswith(".py") for n in bundle.namelist())
    cmd = [sys.executable, "-ISB", update.ROOT / "scripts/build_progress_update.py", "--output", out]
    assert subprocess.run(cmd, capture_output=True).returncode != 0 and out.read_bytes() == raw
    cmd = [sys.executable, "-ISB", out, "--root", "relative", "--installer", "absent"]
    result = subprocess.run(cmd, capture_output=True)
    assert result.returncode != 0 and json.loads(result.stderr)["ok"] is False


def test_launcher_guards(tmp_path, pair):
    Distribution(pair).install_tool(tmp_path / "kit")
    helpers = runpy.run_path(str(tmp_path / "kit/maintain.py"))
    for version, verb in ((1, "upgrade"), (2, "rollback")):
        with pytest.raises(ValueError, match="backup"):
            helpers["check_route"](version, 2, verb, False)
        helpers["check_route"](version, 2, verb, True)
        with pytest.raises(ValueError):
            helpers["verify_result"](verb, dict(status="rolled-back" if version == 1 else "upgraded"), version, 3-version)
    with pytest.raises(ValueError):
        helpers["check_route"](1, 2, "rollback", True)
    with pytest.raises(ValueError):
        helpers["identify"]({"untrusted": "schema 28"})


@pytest.mark.parametrize("action", ["upgrade-plan", "upgrade", "rollback-plan", "rollback"])
def test_exact_pair_in_both_directions(tmp_path, action, monkeypatch, pair):
    kit = tmp_path.resolve() / "kit"
    Distribution(pair).install_tool(kit)
    _, _, policy = recovery._load(kit, monkeypatch)
    def review(key, *, installed):
        return key, next(pin for pin, value in pair.RELEASES.items() if value == key), pair.PAYLOADS[key]
    monkeypatch.setattr(policy, "_review", review)
    undo = action.startswith("rollback")
    start, end = (2, 1) if undo else (1, 2)
    for edition, other in (("standard", "google"), ("google", "standard")):
        info = policy.check_compatibility((edition, start), (edition, end), action)
        assert info["reviewed_transition"] == (pair.REVERSE if undo else pair.TRANSITION)
        with pytest.raises(ValueError):
            policy.check_compatibility((edition, start), (other, end), action)
        with pytest.raises(ValueError):
            policy.check_compatibility((edition, end), (edition, start), action)
