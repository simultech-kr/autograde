"""R10.46 classroom station. Use synthetic inputs; never connect to a school."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import build_portal_station as builder
    import portal_station_room as cli
finally:
    sys.path.pop(0)

ROOM = "ab0123456789cdef"
URLS = ["--portal-url", "https://web.private.test:20010", "--api-url", "https://api.private.test:20000"]
ARGS = ["--room", ROOM, *URLS]
CHECKED = "2026-12-17T12:13:14Z"


@pytest.fixture
def probes(monkeypatch):
    station = cli.station
    state = dict(state="ok", checked_at=CHECKED, summary="private",
                 checks={k: dict(state="ok", code="ok") for k in station.PUBLIC})
    public = Mock(return_value=state)
    network = Mock(return_value=dict.fromkeys(station.http.CHECKS, "ok"))
    monkeypatch.setattr(station, "check_public", public)
    monkeypatch.setattr(station.http, "inspect", network)
    return SimpleNamespace(public=public, network=network, state=state)


def invoke(capsys, args, code):
    assert cli.main(["--json", *args]) == code
    out, err = capsys.readouterr()
    assert not err and "private" not in out.lower() and len(out.splitlines()) == 1
    return json.loads(out)


def test_routes_report_binds_room_and_preserves_only_minimal_clues(probes, tmp_path, capsys):
    target = tmp_path.resolve() / "private.json"
    report = invoke(capsys, [*URLS, "--room", ROOM, "--report", str(target)], 0)
    assert report == dict(schema="autograde.station.v2", portal_release="R10.46", room=ROOM,
                          checked_at=CHECKED, scope="routes", ok=True, production_approved=False,
                          checks=dict.fromkeys((*cli.station.PUBLIC, *cli.station.http.CHECKS), "ok"))
    assert json.loads(target.read_text()) == report
    if os.name == "posix":
        assert stat.S_IMODE(target.stat().st_mode) == 0o600
    probes.public.assert_called_once_with(dict(web_public_base_url=URLS[1], public_base_url=URLS[3]))
    probes.network.assert_called_once_with(URLS[1], URLS[3])
    assert invoke(capsys, [*ARGS, "--report", str(target)], 1)["error"] == "invalid_arguments"
    assert json.loads(target.read_text()) == report
    assert probes.public.call_count == 1


@pytest.mark.parametrize("args", [
    URLS, [*URLS, "--room"], [*ARGS, "--room", ROOM], [*ARGS, "--json"],
    [*URLS, "--lab", "--room", ROOM, "private"], [*ARGS, "--cookie", "private"],
    [*ARGS[:-1], "https://user@private.test"], [*ARGS[:-1], "https://private.test/path"],
    [*ARGS[:-1], "http://private.test"], [*ARGS, "--report", "private.csv"],
    *([*URLS, "--room", bad] for bad in ["", ROOM[:-1], ROOM.upper(), ROOM + "a", ROOM + "\n",
                                         "g" + ROOM[1:], "０" + ROOM[1:]]),
])
def test_invalid_intake_never_contacts_either_endpoint(probes, capsys, args):
    assert invoke(capsys, args, 1) == {"ok": False, "error": "invalid_arguments"}
    probes.public.assert_not_called()
    probes.network.assert_not_called()


def fake_lab(marker):
    payload = dict(version="test", pyodide="test", worker=marker, assets={}, lessons=["private"])
    data = BytesIO()
    with ZipFile(data, "w") as file:
        file.writestr("Autograde-Python-Lab.html",
                      '<script type="application/json" id="data">' + json.dumps(payload) + "</script>")
    return data.getvalue()


def test_rejects_unknown_and_legacy_labs_before_connection(monkeypatch, probes, capsys, tmp_path):
    root = tmp_path.resolve()
    sample = root / "private.zip"
    output = root / "report.json"
    old = fake_lab("legacy")
    legacy = frozenset({sha256(old).hexdigest()})
    monkeypatch.setattr(cli.station.browser, "LAB_PINS", legacy)
    assert cli.LAB_SHA256 == "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6"
    for data in (None, old, b"wrong file"):
        if data is not None:
            sample.write_bytes(data)
        report = invoke(capsys, [*ARGS, "--lab", str(sample), "--report", str(output)], 1)
        assert report == {"ok": False, "error": "wrong_lab"}
        assert not output.exists()
        assert cli.station.browser.LAB_PINS is legacy
    probes.public.assert_not_called()
    probes.network.assert_not_called()


def test_recheck_lab_before_browser_even_if_replaced_with_legacy_archive(monkeypatch, probes, tmp_path, capsys):
    sample = tmp_path.resolve() / "private.zip"
    old, current = fake_lab("legacy"), fake_lab("current")
    legacy = frozenset({sha256(old).hexdigest()})
    monkeypatch.setattr(cli.station.browser, "LAB_PINS", legacy)
    monkeypatch.setattr(cli, "LAB_SHA256", sha256(current).hexdigest())
    sample.write_bytes(current)

    def replace_during_probe(*_):
        sample.write_bytes(old)
        return probes.state

    probes.public.side_effect = replace_during_probe
    report = invoke(capsys, [*ARGS, "--lab", str(sample)], 2)
    assert not report["ok"] and report["room"] == ROOM and report["scope"] == "browser"
    assert report["checks"]["python_browser"] == "wrong_lab"
    assert cli.station.browser.LAB_PINS is legacy


def test_browser_result_and_warning_have_same_room_and_status(monkeypatch, probes, tmp_path, capsys):
    sample = tmp_path.resolve() / "private.zip"
    sample.write_bytes(fake_lab("current"))
    original = cli.station.browser.LAB_PINS
    monkeypatch.setattr(cli, "LAB_SHA256", sha256(sample.read_bytes()).hexdigest())

    def check(portal, lab):
        assert portal == URLS[1]
        assert cli.station.browser.LAB_PINS == frozenset({cli.LAB_SHA256})
        assert cli.station.browser.load_runtime(lab)["worker"] == "current"
        return "ok"

    monkeypatch.setattr(cli.station.browser, "check", check)
    for expected, code in (("ok", 0), ("warning", 2)):
        probes.state["state"] = expected
        report = invoke(capsys, [*ARGS, "--lab", str(sample)], code)
        assert report["ok"] is (code == 0)
        assert report["scope"] == "browser" and report["checks"]["python_browser"] == "ok"
        assert report["room"] == ROOM and report["production_approved"] is False
        assert ("certificate" in report["checks"]) is bool(code)
        assert cli.station.browser.LAB_PINS is original


def test_probe_error_and_output_race_do_not_leak_details_or_replace_files(probes, tmp_path, capsys):
    target = tmp_path.resolve() / "private.json"
    args = [*ARGS, "--report", str(target)]
    probes.public.side_effect = RuntimeError("private credentials")
    assert invoke(capsys, args, 2)["error"] == "check_failed"
    assert not target.exists()

    def plant(*_):
        target.write_bytes(b"previous")
        return probes.state

    probes.public.side_effect = plant
    assert invoke(capsys, args, 1)["error"] == "report_write_failed"
    assert target.read_bytes() == b"previous"


def test_help_and_human_output_show_next_action(probes, capsys):
    assert cli.main(["--help"]) == 0
    help_text = capsys.readouterr().out
    assert "R10.46" in help_text and all(flag in help_text for flag in ("--room", "--lab", "--json", "--report"))
    probes.public.assert_not_called()
    probes.network.return_value["student_shell"] = "not_found"
    assert cli.main(ARGS) == 2
    out = capsys.readouterr().out
    assert ROOM in out and "R10.34" not in out and "private" not in out and "--lab" in out and "--report" in out


@pytest.mark.skipif(not shutil.which("node") or not (ROOT / "web/node_modules/typescript").is_dir(),
                    reason="Requires Node and the portal build dependencies")
def test_standalone_station_is_reproducible_and_preserves_legacy_bytes(tmp_path):
    root = tmp_path.resolve()
    first = root / "Autograde-Station.pyz"
    second = root / "duplicate.pyz"
    metadata = builder.build(first, room=True)
    command = [sys.executable, "-ISB", str(ROOT / "scripts/build_portal_station.py"),
               "--room", "--output", str(second)]
    built = subprocess.run(command, cwd=root, capture_output=True, check=True, timeout=45)
    assert json.loads(built.stdout) == metadata and first.read_bytes() == second.read_bytes()
    with ZipFile(first) as bundle:
        assert bundle.read("portal_station.py") == builder.source(ROOT / "scripts/portal_station.py")
        assert bundle.read("__main__.py") == builder.source(ROOT / "scripts/portal_station_room.py")
    legacy = builder.build(root / "legacy.pyz")
    assert legacy["sha256"] == "b3698596b25b93ecb77ea3e9e49da70f2ed1f9b423d23229296a0dec47a4198d"
    for args, code in ((["--help"], 0), (["--json", *URLS], 1), (["--json", *ARGS, "--lab", "missing.zip"], 1)):
        result = subprocess.run([sys.executable, "-ISB", str(first), *args], cwd=root,
                                capture_output=True, timeout=10)
        assert result.returncode == code and not result.stderr
        if code:
            assert json.loads(result.stdout)["error"] == ("wrong_lab" if "--lab" in args else "invalid_arguments")
        else:
            assert b"--room" in result.stdout and b"R10.46" in result.stdout
