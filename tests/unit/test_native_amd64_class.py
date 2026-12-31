"""Check the classroom rehearsal selection without a VM, school server or Docker daemon."""
from importlib import import_module
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest


@pytest.fixture
def qa(monkeypatch):
    if sys.platform not in ("darwin", "linux"):
        pytest.skip("Requires the POSIX classroom rehearsal helpers")
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "isolated"))
    monkeypatch.delenv("AG_QA_X86_TCG", raising=False)
    return SimpleNamespace(
        upgrade=import_module("check_fast_classroom_upgrade"),
        first=import_module("check_setup_first_class"),
        switch=import_module("check_operations_switch"),
        pins=import_module("scripts.classroom_trial").IMAGES,
    )


def hardware(monkeypatch, qa, system="linux", cpu="x86_64", distro="ubuntu", version="24.04"):
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(qa.upgrade.platform, "machine", lambda: cpu)
    monkeypatch.setattr(qa.upgrade.platform, "freedesktop_os_release",
                        lambda: {"ID": distro, "VERSION_ID": version})


@pytest.mark.parametrize("system,cpu,target", [
    ("linux", "x86_64", "ubuntu-amd64"),
    ("linux", "aarch64", "ubuntu-arm64"),
    ("darwin", "arm64", "macos-arm64"),
])
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_installer_updater_and_grader_share_the_target(qa, monkeypatch, system, cpu, target, edition):
    hardware(monkeypatch, qa, system, cpu)
    assert qa.first.host() == qa.upgrade.host() == target
    assert qa.switch.compact_name(SimpleNamespace(release=54, edition=edition)) == (
        f"Autograde-Compact-{edition}-{target}.zip")
    pin = qa.pins[target.split("-")[1]]
    image = f"docker.io/library/autograde-kit-python-312-{pin[:16]}@sha256:{pin}"
    assert qa.first.grader_for(target) == qa.upgrade.grader_for(target) == image
    assert qa.upgrade.qa_timeout(750) == 750
    extra = {"target": target, "grader": image} if target == "ubuntu-amd64" else {}
    assert qa.upgrade.x86_receipt(target) == extra


@pytest.mark.parametrize("options", [
    {"distro": "debian"}, {"version": "22.04"}, {"cpu": "riscv64"}, {"system": "darwin"},
])
def test_other_machines_cannot_default_to_the_arm_kit(qa, monkeypatch, options):
    hardware(monkeypatch, qa, **options)
    with pytest.raises(ValueError):
        qa.first.host()
    with pytest.raises(ValueError):
        qa.upgrade.grader_for("ubuntu-riscv64")


def test_only_x86_linux_can_mark_the_trial_as_emulated(qa, monkeypatch):
    monkeypatch.setenv("AG_QA_X86_TCG", "1")
    hardware(monkeypatch, qa)
    assert qa.first.qa_timeout(750) == 3750
    assert qa.upgrade.x86_receipt("ubuntu-amd64")["tcg"] is True
    for system, cpu in (("darwin", "arm64"), ("linux", "aarch64")):
        hardware(monkeypatch, qa, system, cpu)
        with pytest.raises(ValueError):
            qa.first.qa_timeout(750)
    hardware(monkeypatch, qa)
    monkeypatch.setenv("AG_QA_X86_TCG", "yes")
    with pytest.raises(ValueError):
        qa.upgrade.x86_receipt("ubuntu-amd64")


def test_legacy_switch_does_not_use_a_mac_kit_on_linux(qa, monkeypatch):
    hardware(monkeypatch, qa)
    for release in (51, 52, 53):
        with pytest.raises(ValueError):
            qa.switch.compact_name(SimpleNamespace(release=release, edition="standard"))


@pytest.mark.parametrize("details", ["linux/amd64", "linux/arm64", "windows/amd64", ""])
def test_verified_image_must_be_the_linux_guest_platform(qa, monkeypatch, tmp_path, details):
    hardware(monkeypatch, qa)
    target = qa.first.host()
    env = {"DOCKER_HOST": "unix:///var/run/docker.sock"}

    def inspect(command, **kwargs):
        assert command == ["docker", "image", "inspect", "--format", "{{.Os}}/{{.Architecture}}",
                           qa.upgrade.grader_for(target)]
        assert kwargs["env"] is env and kwargs["cwd"] == tmp_path and kwargs["timeout"] == 30
        return details + "\n"

    monkeypatch.setattr(qa.upgrade.subprocess, "check_output", inspect)
    if details == "linux/amd64":
        qa.first.verify_grader(target, env, tmp_path)
    else:
        with pytest.raises(ValueError, match="CPU"):
            qa.first.verify_grader(target, env, tmp_path)


def test_remote_docker_is_rejected_before_installation(qa, monkeypatch):
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setenv("DOCKER_HOST", "ssh://remote.invalid")
    with pytest.raises(ValueError, match="local Unix socket"):
        qa.first.local_docker()


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_first_class_writes_real_x86_profile_before_invoking_setup(qa, monkeypatch, tmp_path, edition):
    hardware(monkeypatch, qa)
    release = qa.upgrade.compact_release(54)
    settings = tmp_path / "config/deployment/institution-ubuntu.example.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps(dict(worker_count=4, course_keys=[], http_server="uvicorn-asgi",
                                        instructor_assignment_languages="python")))
    args = SimpleNamespace(edition=edition, release=54, operations=True, page=None, kits=tmp_path,
                           tool=True, sha256=release.SETUP_PIN, operations_sha256=release.OPERATIONS_PIN)
    monkeypatch.setattr(qa.first, "read", lambda *args: b"fixture")
    monkeypatch.setattr(qa.first, "source_fixture", lambda *args: (tmp_path, {}, "fixture"))
    monkeypatch.setattr(qa.first, "_certificate", lambda _: None)
    monkeypatch.setattr(qa.first, "_ports", lambda _: (41000, 41001))
    monkeypatch.setattr(qa.first, "local_docker", lambda: "unix:///var/run/docker.sock")

    class StopBeforeInstall(Exception):
        pass

    def check(target, env, stage):
        assert target == "ubuntu-amd64"
        profile = json.loads((stage / "classroom.json").read_bytes())
        assert profile["runner_image"] == qa.upgrade.grader_for(target)
        assert profile["google_client_enabled"] is (edition == "google")
        assert profile["allowed_cidrs"] == ["127.0.0.1/32"]
        assert "AG_QA_X86_TCG" not in env
        raise StopBeforeInstall

    monkeypatch.setenv("AG_QA_X86_TCG", "1")
    monkeypatch.setattr(qa.first, "verify_grader", check)
    with pytest.raises(StopBeforeInstall):
        qa.first.run_trial(tmp_path, args)
