"""Synthetic inputs only. A desktop, Docker and an installed IDE are not required."""
import hashlib
import importlib.util
import json
from pathlib import Path
import stat
import subprocess
import sys
from types import SimpleNamespace
import zipfile

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/ide/check-python-mac-trial.py"
SPEC = importlib.util.spec_from_file_location("python_mac_trial", SCRIPT)
trial = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(trial)
VERSION = json.loads((trial.ROOT / "extensions/vscode/package.json").read_bytes())["version"]
PIN = "f" * 64


def archive(tmp_path, *, member=None, link=None):
    path = tmp_path / "trial.zip"
    with zipfile.ZipFile(path, "w") as candidate:
        candidate.writestr(trial.APP + "/" + trial.META, json.dumps({
            "extensionVersion": VERSION, "arch": "arm64", "distribution": "macos-shared-lab-pilot"}))
        candidate.writestr("__MACOSX/._" + trial.APP, b"metadata")
        if link is not None:
            alias = zipfile.ZipInfo(trial.APP + "/dir/link")
            alias.external_attr = (stat.S_IFLNK | 0o777) << 16
            candidate.writestr(alias, link)
        if member is not None:
            candidate.writestr(member, b"sample")
    return path


def test_help_is_side_effect_free(tmp_path):
    result = subprocess.run([sys.executable, "-I", "-B", SCRIPT, "--help"], check=True,
                            cwd=tmp_path, text=True, capture_output=True)
    assert all(name in result.stdout for name in ("--archive", "--sha256", "--image", "--output"))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("member,link", [
    ("/tmp/example", None), ("other.app/main", None), (trial.APP + "/../outside", None),
    (trial.APP + "/dir/link/nested", "target"), (None, "../../outside"), (None, "/tmp/elsewhere"),
    (trial.APP + "/" + trial.META.upper(), None), (None, "another/../outside"),
])
def test_zip_layout_rejected_before_extraction(tmp_path, member, link):
    with pytest.raises(trial.TrialError, match="ZIP"):
        trial.checked_manifest(archive(tmp_path, member=member, link=link), VERSION)


def test_manifest_matches_release_and_relative_framework_links_are_permitted(tmp_path):
    path = archive(tmp_path, link="../mock")
    assert json.loads(trial.checked_manifest(path, VERSION))["extensionVersion"] == VERSION
    with pytest.raises(trial.TrialError, match="Mac manifest"):
        trial.checked_manifest(path, "0.0.1")


@pytest.mark.parametrize("fault", ["pin", "manifest", "codesign", "signature", "ok"])
def test_unpack_uses_verified_private_copy(tmp_path, monkeypatch, fault):
    original = archive(tmp_path)
    pin = hashlib.sha256(original.read_bytes()).hexdigest()
    calls = []

    def run(args, **options):
        calls.append(args[0])
        assert options["check"] and options["timeout"] and not options.get("shell")
        if args[0] == "/usr/bin/ditto":
            assert args[-2] != original and args[-2].read_bytes() == original.read_bytes()
            app = args[-1] / trial.APP
            manifest = app / trial.META
            manifest.parent.mkdir(parents=True)
            raw = trial.checked_manifest(original, VERSION)
            manifest.write_bytes(raw if fault != "manifest" else raw + b"\n")
        elif args[0] == "/usr/bin/codesign":
            if fault == "codesign":
                raise subprocess.CalledProcessError(1, args)
            result = b"Identifier=info.cbchoi.autograde.launcher\n"
            return SimpleNamespace(stderr=result if fault == "signature" else result + b"Signature=adhoc\n")
        else:
            pytest.fail("unexpected subprocess")

    monkeypatch.setattr(trial.subprocess, "run", run)
    if fault == "ok":
        assert trial.unpack(original, pin, tmp_path, VERSION) == tmp_path / "extracted" / trial.APP
        assert calls == ["/usr/bin/ditto", "/usr/bin/codesign", "/usr/bin/codesign"]
    else:
        with pytest.raises(subprocess.CalledProcessError if fault == "codesign" else trial.TrialError):
            trial.unpack(original, PIN if fault == "pin" else pin, tmp_path, VERSION)
        assert bool(calls) is (fault != "pin")


def test_adapter_uses_temporary_seat_and_actual_supervisor(tmp_path):
    console = trial.private_console(tmp_path)
    adapter = (console.HERE / "ide/demo-macos-seat.mjs").read_text()
    assert str(tmp_path / "seat") in adapter
    assert "/private/tmp/ag-demo-" not in adapter and "runtimeBase: base" in adapter
    assert "launcher.runMacSession" in adapter and "demoSeat(" in adapter
    assert "--remote-debugging-address=127.0.0.1" in adapter and "--remote-debugging-port=0" in adapter
    assert console.DemoSeat(None).status == "manual"


@pytest.mark.parametrize("busy", [False, True])
def test_never_close_or_clean_an_existing_seat(tmp_path, busy):
    (tmp_path / "previous.txt").write_text("unchanged")
    seat = SimpleNamespace(status="running" if busy else "ready")
    with pytest.raises(trial.TrialError, match="fresh QA seat"):
        trial.launch(SimpleNamespace(seat=seat), tmp_path)
    assert (tmp_path / "previous.txt").read_text() == "unchanged"


@pytest.mark.parametrize("fault", ["ok", "origin", "trust", "finish", "duplicate", "retained"])
def test_launch_rejects_incomplete_proof_and_closes_only_its_seat(tmp_path, monkeypatch, fault):
    base = tmp_path / "seat"
    base.mkdir()
    events = []
    seat = SimpleNamespace(status="ready", started=SimpleNamespace(wait=lambda *_: True),
                           process=SimpleNamespace(returncode=0))
    web, api = "http://127.0.0.1:8081", "http://127.0.0.1:8080"

    def invoke(action):
        events.append(action)
        if seat.status == "ready":
            seat.status = "running"
            settings = base / "current/r/user-data/User/settings.json"
            settings.parent.mkdir(parents=True)
            settings.write_text(json.dumps({"autograde.serviceBaseUrl": api if fault != "origin" else web,
                                            "autograde.studentPortalBaseUrl": web}))
            return 200, {}
        if seat.status == "running":
            if (action == "/finish" and fault == "finish") or (action == "/launch" and fault == "duplicate"):
                return 200, {}
            return 409, {}
        return 200, {}

    def observe(instance, data):
        events.append("observe")
        assert instance is seat and data == base / "current/r/user-data"
        if fault == "trust":
            raise trial.TrialError("trust")

    def close():
        events.append("close")
        seat.status = "cleaned"
        if fault != "retained":
            trial.shutil.rmtree(base / "current")

    monkeypatch.setattr(trial, "observe_workspace", observe)
    seat.close = close
    instance = SimpleNamespace(seat=seat, web=SimpleNamespace(public_base_url=web),
                               api=SimpleNamespace(public_base_url=api), invoke=invoke)
    if fault == "ok":
        trial.launch(instance, base)
        assert events == ["/launch", "observe", "/finish", "/launch", "close", "/finish"]
    else:
        with pytest.raises(trial.TrialError):
            trial.launch(instance, base)
        assert events[-1] == "close"
        assert (base / "current").exists() is (fault == "retained")


def test_publish_new_records_only_after_rotation(tmp_path):
    dst = tmp_path / "proof"
    rotation = dict(extension=VERSION, platform="macOS", client="bundled-node", graphical=False,
                    synthetic=True, students=2, clean_exits=2, fresh_claims=4, saved_versions_each=2,
                    same_session_account_switch_blocked=True, duplicate_launch_blocked=True,
                    interrupted_launcher_recovered=True, killed_client_cleaned=True,
                    restored_latest_each=True, cold_material_downloads=4, export_preserved=True)
    for fault in (dict(clean_exits=1), dict(synthetic=1), dict(export_preserved=False), dict(extra="secret")):
        with pytest.raises(trial.TrialError, match="seat rotation"):
            trial.publish(dst, VERSION, PIN, dict(rotation, **fault))
    assert not dst.exists()
    trial.publish(dst, VERSION, PIN, rotation)
    suffix = VERSION.split(".")[-1]
    archive_log = dst / f"verify-mac-archive{suffix}.log"
    assert archive_log.read_text().strip() == "Extracted Mac ZIP codesign and manifest match"
    assert (dst / f"live-seat{suffix}.log").read_text().splitlines() == [
        f"{VERSION} app opened on fresh temporary classroom; matching local origins, "
        "concurrent launch and early finish blocked.",
        "Launcher exit status cleaned 0", "Temporary workspace and classroom removed"]
    assert json.loads((dst / "seat-rotation.json").read_bytes()) == rotation
    record = json.loads((dst / "mac_graphical.json").read_bytes())
    assert record["version"] == VERSION and record["archiveSha256"] == PIN
    assert record["signature"] == "ad-hoc" and record["workspace_trust_control"] is True
    with pytest.raises(FileExistsError):
        trial.publish(dst, VERSION, PIN, rotation)
