"""Check the dedicated-engine class driver without a daemon or an installation."""
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import stat
import sys
from types import SimpleNamespace

import pytest


ISOLATED = Path(__file__).resolve().parents[1] / "isolated"
ENGINE = {"DOCKER_HOST": "unix:///run/autograde-grader/docker.sock",
          "DOCKER_CONFIG": "/run/autograde-grader/client"}


def _load(name):
    spec = spec_from_file_location("_engine_test_" + name, ISOLATED / (name + ".py"))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def driver(monkeypatch):
    class Installer:
        def __init__(self, stage, args, log):
            self.env = {"PATH": "/usr/bin", "PIP_NO_INDEX": "1"}

        def invoke(self, verb, *items, **kwargs):
            return {"running": True, "portal_shutdown": "clean", "verb": verb}

    # No top-level installation imports, environment changes or search-path
    # additions may escape the driver under test.
    kit = SimpleNamespace(Installation=Installer)
    with monkeypatch.context() as imports:
        imports.setattr(sys, "path", sys.path.copy())
        imports.setitem(sys.modules, "check_installed_class", SimpleNamespace(kit=kit, _read=None))
        imports.setitem(sys.modules, "mixed_class", SimpleNamespace(exercise=None))
        module = _load("check_engine_class")
    assert str(module._SOCKET) == "/run/autograde-grader/docker.sock"
    assert str(module._CLIENT) == ENGINE["DOCKER_CONFIG"]
    module.os = SimpleNamespace(environ=dict(ENGINE, UNRELATED="local"),
                                path=SimpleNamespace(lexists=lambda name: False))
    module._SOCKET = SimpleNamespace(lstat=lambda: SimpleNamespace(st_mode=stat.S_IFSOCK))
    module._CLIENT = SimpleNamespace(lstat=lambda: SimpleNamespace(st_mode=stat.S_IFDIR))
    return module


def test_controlled_restart_inherits_only_the_dedicated_engine(driver, tmp_path):
    app = driver.Installation(None, None, {})
    assert app.env == dict(ENGINE, PATH="/usr/bin", PIP_NO_INDEX="1")
    outage = _load("test_institution_outage")
    (tmp_path / "logs").mkdir()

    class Captured(Exception):
        pass

    def intercept(argv, *, env, cwd, **options):
        assert env is app.env and cwd == tmp_path
        assert driver._engine(env) == ENGINE
        assert argv[1] == tmp_path / "source/scripts/deploy/supervisor.py"
        raise Captured

    outage.subprocess = SimpleNamespace(Popen=intercept, DEVNULL=-3)
    with pytest.raises(Captured), outage._owned_supervisor(tmp_path, app.env, app.invoke):
        pytest.fail("The direct launch should have been intercepted")


@pytest.mark.parametrize("change", [
    {"DOCKER_HOST": "unix:///run/docker.sock"}, {"DOCKER_HOST": "tcp://invalid.invalid"},
    {"DOCKER_CONFIG": "/tmp"}, {"DOCKER_CONTEXT": "default"}, {"DOCKER_TLS_VERIFY": ""},
])
def test_ambient_docker_settings_rejected_before_staging(driver, change):
    driver.os.environ.update(change)
    with pytest.raises(RuntimeError, match="Dedicated"):
        driver.Installation(None, None, {})


@pytest.mark.parametrize("default", ["/run/docker.sock", "/var/run/docker.sock"])
@pytest.mark.parametrize("verb", ["install", "preflight", "start", "check"])
def test_new_default_socket_blocks_use_but_does_not_prevent_shutdown(driver, default, verb):
    app = driver.Installation(None, None, {})
    driver.os.path.lexists = lambda name: name == default
    with pytest.raises(RuntimeError, match="Dedicated"):
        app.invoke(verb)
    assert app.invoke("stop")["verb"] == "stop"


@pytest.mark.parametrize("attr,mode", [("_SOCKET", stat.S_IFREG), ("_SOCKET", stat.S_IFLNK),
                                        ("_CLIENT", stat.S_IFLNK), ("_CLIENT", stat.S_IFREG)])
def test_wrong_engine_file_type_rejected(driver, attr, mode):
    getattr(driver, attr).lstat = lambda: SimpleNamespace(st_mode=mode)
    with pytest.raises(RuntimeError, match="Dedicated"):
        driver.Installation(None, None, {})


@pytest.fixture
def startup(tmp_path):
    app = SimpleNamespace(web=SimpleNamespace(public_base_url="https://127.0.0.1:10001"),
                          api=SimpleNamespace(public_base_url="https://127.0.0.1:10002"))
    (tmp_path / "pilot.csv").write_text("key,value\nbundle_worker_count,2\n", encoding="utf-8-sig")
    (tmp_path / "logs").mkdir()
    return app, tmp_path / "logs/portal.log", dict(ok=True, grading="docker", workers=2, grading_limit=2,
                                                   web=app.web.public_base_url, api=app.api.public_base_url)


@pytest.mark.parametrize("starts", [3, 1])
def test_original_and_replacement_require_all_expected_starts(driver, startup, tmp_path, starts):
    app, log, row = startup
    log.write_text("starting\n{}\n" + (json.dumps(row) + "\n") * starts)
    driver._workers(app, tmp_path, starts)
    for expected in (starts - 1, starts + 1):
        with pytest.raises(AssertionError):
            driver._workers(app, tmp_path, expected)


@pytest.mark.parametrize("change", [
    {"workers": 4}, {"workers": 2.0}, {"workers": "2"}, {"grading_limit": 1},
    {"grading_limit": 2.0}, {"grading_limit": None}, {"grading": "native"}, {"ok": False},
    {"api": "https://127.0.0.1:10001"}, {"web": "https://127.0.0.1:10002"},
])
def test_bad_controlled_start_cannot_hide_between_two_valid_starts(driver, startup, tmp_path, change):
    app, log, row = startup
    log.write_text("\n".join(map(json.dumps, (row, dict(row, **change), row))))
    with pytest.raises(AssertionError):
        driver._workers(app, tmp_path, 3)


@pytest.mark.parametrize("rows", ["", "bundle_worker_count,4\n", "bundle_worker_count,2\n" * 2])
def test_missing_wrong_or_ambiguous_csv_count_fails_even_with_good_start(driver, startup, tmp_path, rows):
    app, log, row = startup
    log.write_text(json.dumps(row))
    (tmp_path / "pilot.csv").write_text("key,value\n" + rows)
    with pytest.raises(AssertionError):
        driver._workers(app, tmp_path, 1)
