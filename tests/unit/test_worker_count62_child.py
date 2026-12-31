"""The .62 worker study is isolated from field reports. No VM or Docker in these tests."""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

if os.name != "posix":
    pytest.skip("The offline Ubuntu load driver uses POSIX file handles", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
CHILD = ROOT / "tests/isolated/worker_count62_child.py"
spec = importlib.util.spec_from_file_location("worker_count62_child", CHILD)
study = importlib.util.module_from_spec(spec)
spec.loader.exec_module(study)
FLAGS = ["--station", study.TOOL, "--server", study.SERVER, "--workers", "4", "--output", "01-w4.json"]


@pytest.mark.parametrize("extra", [["--workers", "8"], ["--output", "b.json"], ["--install-grader"],
                                   ["--allow-install-grader"] * 2, ["--worker", "4"]])
def test_no_ambiguous_or_implicit_permission(extra):
    assert study.parse(FLAGS).allow_install_grader == 0
    with pytest.raises(study.Stop, match="usage"):
        study.parse(FLAGS + extra)


def test_development_script_rejects_regular_host_before_reading_files(tmp_path):
    env = dict(os.environ)
    env.pop("AUTOGRADE_OFFLINE_WORKER_STUDY", None)
    for workers, code in (("4", "guest"), ("8", "guest"), ("12", "usage")):
        args = [workers if v == "4" else v for v in FLAGS]
        process = subprocess.run([sys.executable, "-ISB", CHILD, *args, "--allow-install-grader"], env=env,
                                 cwd=tmp_path, capture_output=True, timeout=10)
        assert process.returncode == 1 and process.stderr == b""
        assert json.loads(process.stdout) == {"ok": False, "code": code}
    assert not list(tmp_path.iterdir())


def test_unapproved_files_cannot_run(tmp_path):
    work = tmp_path.resolve()
    path = work / study.TOOL
    raw = b"unreviewed"
    path.write_bytes(raw)
    with pytest.raises(study.Stop, match="tool"):
        study.tool_bytes(path)
    with pytest.raises(study.Stop, match="tool"):
        study.launcher(raw, work)
    assert path.read_bytes() == raw


@pytest.mark.parametrize("workers", [4, 8])
def test_only_disposable_profile_is_adjusted_once(tmp_path, workers):
    root = tmp_path / "server"
    source = dict(worker_count=4, install_dir=str(root), course_keys=[], google_client_enabled=True)
    adapter = study.Profile(root, workers)
    for changed in (dict(install_dir=str(tmp_path)), dict(worker_count=8), dict(google_client_enabled=False)):
        with pytest.raises(study.Stop):
            adapter.dumps(dict(source, **changed))
    assert adapter.dumps({"x": 1}) == json.dumps({"x": 1})
    assert not adapter.used
    value = source.copy()
    expected = dict(source, worker_count=workers)
    assert json.loads(adapter.dumps(value)) == expected == value and adapter.used
    with pytest.raises(study.Stop):
        adapter.dumps(source)


def test_live_limit_is_read_even_when_below_the_worker_pool(tmp_path):
    profile = dict(worker_count=8, google_client_enabled=True, web_url="local web", api_url="local api")
    (tmp_path / "classroom.json").write_text(json.dumps(profile))
    log = tmp_path / "server/logs/portal.log"
    log.parent.mkdir(parents=True)
    row = dict(workers=8, grading_limit=4, ok=True, grading="docker", web="local web", api="local api")
    raw = json.dumps(row)
    log.write_text("diagnostic\n" + raw + "\n")
    assert study.startup(tmp_path, 8) == 4
    with pytest.raises(study.Stop, match="profile"):
        study.startup(tmp_path, 4)
    for body in (raw + "\n" + raw, json.dumps(dict(row, web="other")), json.dumps(dict(row, workers=4))):
        log.write_text(body)
        with pytest.raises(study.Stop, match="startup"):
            study.startup(tmp_path, 8)
    for limit in (0, None, False, 9, 1.5):
        log.write_text(json.dumps(dict(row, grading_limit=limit)))
        with pytest.raises(study.Stop, match="grading_limit"):
            study.startup(tmp_path, 8)


@pytest.mark.parametrize("failure", ["none", "trial", "changed", "write", "existing"])
def test_preserve_failed_trial_and_only_remove_original_verified_scratch(tmp_path, monkeypatch, failure):
    from scripts import station61 as field
    root = tmp_path.resolve()
    scratch, output = root / "ag-example", root / "result.json"
    real_open = os.open

    def private_open(path, *args, **kw):
        return real_open(root if path == "/tmp" else path, *args, **kw)

    def private_temp(*, prefix, dir):
        assert prefix == "ag-" and dir == "/tmp"
        scratch.mkdir(mode=0o700)
        return str(scratch)

    def simulate(api, args, work):
        assert work == scratch and args.workers == 4
        (work / "measurement").write_bytes(b"synthetic")
        if failure == "trial":
            raise api.Stop("trial")
        if failure == "changed":
            work.rename(root / "saved")
            work.mkdir()
            (work / "keep").write_bytes(b"unrelated")
        return {"workers": 4, "production_approved": False}

    monkeypatch.setattr(study, "guest", lambda: None)
    monkeypatch.setattr(study, "tool_bytes", lambda path: b"unit")
    monkeypatch.setattr(study, "launcher", lambda raw, work: field)
    monkeypatch.setattr(study, "measure", simulate)
    monkeypatch.setattr(study, "mkdtemp", private_temp)
    monkeypatch.setattr(study.os, "open", private_open)
    if failure == "existing":
        output.write_bytes(b"original")
    if failure == "write":
        output.with_suffix(".verified").write_bytes(b"keep")
    result = study.main([*FLAGS[:-1], str(output)])
    if failure == "none":
        assert result == {"ok": True, "code": "measured"}
        assert json.loads(output.read_bytes()) == {"workers": 4, "production_approved": False, "scratch_removed": True}
        assert not scratch.exists() and not output.with_suffix(".verified").exists()
    elif failure == "existing":
        assert result == {"ok": False, "code": "output"}
        assert output.read_bytes() == b"original" and not scratch.exists()
    else:
        assert result["ok"] is False and not output.exists()
        if failure == "changed":
            assert (scratch / "keep").read_bytes() == b"unrelated" and (root / "saved/measurement").is_file()
        else:
            assert (scratch / "measurement").read_bytes() == b"synthetic"
        if failure == "write":
            assert output.with_suffix(".verified").read_bytes() == b"keep"


def test_real_issued_qa_profile_without_installing_or_starting_services(tmp_path):
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Use the original .62 build media")
    from scripts import build_station62 as build
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)
    stage = tmp_path.resolve()
    station = stage / study.TOOL
    server = stage / study.SERVER
    _, tool, _ = build.kit(media, "arm64")
    assert sha256(tool).hexdigest() == study.TOOL_PIN
    station.write_bytes(tool)
    with server.open("xb") as stream:
        build.room.common.serialize(build.room.assemble(media, "ubuntu-arm64", "google"), stream)
    # The actual checker verifies every compressed member, wheel and deployment template.
    # The second interpreter stops at the very first grader check, before setup or any requests.
    prepare = """
import runpy, sys
from pathlib import Path
study = runpy.run_path(sys.argv[1])
station, server = map(Path, sys.argv[2:])
root = Path.cwd()
api = study['launcher'](study['tool_bytes'](station), root)
for name in ('wheels', 'media'):
    (root / name).mkdir(mode=0o700)
assert api.program(root / station.name, api.PACK, root) == study['TOOL_PIN']
assert api.server(server, api.PACK, root) == 'google'
"""
    probe = """
import json, runpy, sys
from pathlib import Path
from unittest.mock import patch
study = runpy.run_path(sys.argv[1])
root = Path.cwd()
tree = root / 'tree'
sys.path[:0] = [str(tree), str(tree / 'tests/isolated')]
from scripts import station62_capacity as capacity
from scripts.portal_update import receipt_install as current
import check_capacity_release as client
class Boundary(BaseException): pass
def stop(*args):
    raise Boundary()
def profile_only(opts):
    assert opts.students == 40 and opts.edition == 'google' and opts.target == 'ubuntu-arm64'
    capacity.station.media(opts)
    opts.work.mkdir()
    client.pin_client_package(opts.media, opts.edition, opts.work, release=current, target=opts.target)
    client.set_up_modules()
    with patch.multiple(client.install, _certificate=lambda path:None, _ports=lambda count:[20010,20000],
                        local_docker=lambda:'unused', verify_grader=stop):
        try:
            client.exercise(opts.work, opts.media, opts.edition, opts.students, spec=current, target=opts.target)
        except Boundary:
            return 'passed'
        raise AssertionError('Unexpected setup')
with patch.object(capacity,'execute',profile_only):
    study['load'](int(sys.argv[2]))
"""
    for workers in (4, 8):
        work = stage / str(workers)
        work.mkdir(mode=0o700)
        subprocess.run([sys.executable, "-ISB", "-c", prepare, CHILD, station, server], cwd=work,
                       check=True, timeout=60)
        subprocess.run([sys.executable, "-IB", "-c", probe, CHILD, str(workers)], cwd=work,
                       check=True, timeout=60)
        profile = json.loads((work / "ag-setup-load/classroom.json").read_bytes())
        assert profile["worker_count"] == workers and profile["google_client_enabled"] is True
        assert not (work / "ag-setup-load/server").exists() and not (work / "result.json").exists()
        assert sha256((work / "tree/tests/isolated/check_capacity_release.py").read_bytes()).hexdigest() == study.PROBE_PIN
    assert sha256(server.read_bytes()).hexdigest() == study.SERVER_PIN and station.read_bytes() == tool
