"""Keep the internal Mac rehearsal separate from the stapled installer check."""
from pathlib import Path
import runpy
from types import SimpleNamespace
from unittest.mock import Mock, call
from zipfile import ZipFile

import pytest


check = runpy.run_path(str(Path(__file__).resolve().parents[1] / "isolated/check_mac_static_setup.py"))
signing = check["signing"]
TEAM = "ABCD012345"


@pytest.fixture
def arguments():
    return SimpleNamespace(release="10.49.7", team_id=TEAM, sha256="1" * 64, installer_sha256="2" * 64)


@pytest.fixture
def fixture_app(tmp_path, arguments, monkeypatch):
    app = tmp_path / "Setup.app"
    resources = app / "Contents/Resources"
    resources.mkdir(parents=True)
    (resources / "Class.icns").write_bytes(b"icon")
    prefix = "Autograde Python.app/Contents/"
    with ZipFile(resources / "Trial.pyz", "w") as payload:
        payload.writestr(prefix + "Resources/Class.icns", b"icon")
    setup = SimpleNamespace(CLASS=prefix, verify=Mock(), reviewed_icon=Mock(return_value=b"icon"))
    metadata = dict(version="10.49.7", native_files=75, architecture_signatures=78,
                    wheels=14, installer_sha256=arguments.installer_sha256, profile="static-classroom",
                    preserved_sha256=check["REVIEWED_CONTENTS"], professor_zip_sha256=check["REVIEWED_DEMO"])
    monkeypatch.setattr(signing, "verify_setup", Mock(return_value=metadata))
    return setup, app, Mock()


@pytest.mark.parametrize("field,value", [("team_id", ""), ("team_id", "apple"), ("team_id", "ABCD012345\n"),
                                         ("release", "10.49.4"), ("sha256", "123"), ("installer_sha256", "")])
def test_reject_invalid_release_parameters(arguments, field, value):
    setattr(arguments, field, value)
    with pytest.raises(ValueError):
        check["validate_options"](arguments)


@pytest.mark.parametrize("release", ["10.49.4", "10.49.7", "10.49.8", "10.49.14"])
def test_unsigned_check_retains_original_byte_gate(arguments, fixture_app, release):
    arguments.release, arguments.team_id = release, None
    setup, app, run = fixture_app
    check["validate_options"](arguments)
    assert check["inspect_setup"](arguments, setup, app, run) is None
    setup.reviewed_icon.assert_called_once_with(app / "Contents/Resources/Trial.pyz", arguments.installer_sha256)
    signing.verify_setup.assert_not_called()
    run.assert_not_called()


def test_verified_installer_needs_ticket_and_gatekeeper_before_install(arguments, fixture_app):
    setup, app, run = fixture_app
    signature = check["inspect_setup"](arguments, setup, app, run)
    assert signature["version"] == arguments.release
    setup.verify.assert_called_once_with(app, arguments.installer_sha256)
    setup.reviewed_icon.assert_not_called()
    signing.verify_setup.assert_called_once_with(app, TEAM)
    assert run.call_args_list == [call("/usr/bin/xcrun", "stapler", "validate", app, timeout=120),
                                  call(*check["GATEKEEPER"], app, timeout=120)]


@pytest.mark.parametrize("key", ["profile", "version", "native_files", "architecture_signatures",
                                 "wheels", "installer_sha256", "preserved_sha256", "professor_zip_sha256"])
def test_wrong_signed_payload_never_reaches_gatekeeper(arguments, fixture_app, key):
    setup, app, run = fixture_app
    signing.verify_setup.return_value[key] = "different"
    with pytest.raises(ValueError, match="Unexpected signed"):
        check["inspect_setup"](arguments, setup, app, run)
    run.assert_not_called()
    setup.reviewed_icon.assert_not_called()


@pytest.mark.parametrize("stage", ["signature", "ticket", "gatekeeper"])
def test_failed_release_checks_never_fall_back(arguments, fixture_app, stage):
    setup, app, run = fixture_app
    if stage == "signature":
        signing.verify_setup.side_effect = ValueError(stage)
    else:
        run.side_effect = ([None] if stage == "gatekeeper" else []) + [ValueError(stage)]
    with pytest.raises(ValueError, match=stage):
        check["inspect_setup"](arguments, setup, app, run)
    setup.reviewed_icon.assert_not_called()


def test_installed_app_requires_its_own_team_and_assessment(monkeypatch, tmp_path):
    verify, run = Mock(), Mock()
    monkeypatch.setattr(signing, "_verify_code", verify)
    check["inspect_installed"](tmp_path, TEAM, run)
    verify.assert_called_once_with(tmp_path, signing.LAUNCHER, TEAM)
    run.assert_called_once_with(*check["GATEKEEPER"], tmp_path, timeout=120)
    verify.side_effect = ValueError("different team")
    with pytest.raises(ValueError, match="different team"):
        check["inspect_installed"](tmp_path, TEAM, run)
    assert run.call_count == 1


@pytest.mark.parametrize("release", ["10.49.8", "10.49.14"])
def test_signed_trial_cannot_be_swapped_with_preceding_kit(arguments, fixture_app, release):
    setup, app, run = fixture_app
    arguments.release = release
    check["validate_options"](arguments)
    signature = signing.verify_setup.return_value
    signature.update(version=arguments.release)
    content, professor = check["SIGNED_INPUTS"][arguments.release]
    with pytest.raises(ValueError, match="Unexpected signed"):
        check["inspect_setup"](arguments, setup, app, run)
    signature.update(preserved_sha256=content)
    with pytest.raises(ValueError, match="Unexpected signed"):
        check["inspect_setup"](arguments, setup, app, run)
    run.assert_not_called()
    signature.update(professor_zip_sha256=professor)
    assert check["inspect_setup"](arguments, setup, app, run) == signature
    assert run.call_count == 2


def test_live_faculty_uses_its_own_server_and_reviewed_chain(arguments):
    previous = check["RELEASES"]["10.49.8"]
    live = check["RELEASES"]["10.49.14"]
    assert (live.build, live.previous) == ("1049.14", previous.build)
    for name in ("server", "portal", "manifest"):
        assert len(getattr(live, name)) == 64
        assert getattr(live, name) != getattr(previous, name)
    arguments.release = "10.49.14"
    check["validate_options"](arguments)
    entry = signing.reviewed_lessons()[arguments.release]
    assert check["SIGNED_INPUTS"][arguments.release] == (entry.preserved, entry.professor)
    assert set(check["SIGNED_INPUTS"][arguments.release]).isdisjoint(check["SIGNED_INPUTS"]["10.49.8"])
