"""Offline tests for the standalone rehearsal. All process and Docker calls are fakes."""
from argparse import Namespace
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import ubuntu_classroom_4927 as lab, build_ubuntu_field_4927 as field
    from scripts import python_capacity_review as review
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu tool")


def now():
    return datetime.now(timezone.utc)


@pytest.fixture(autouse=True)
def host(monkeypatch):
    monkeypatch.setattr(lab.platform, "freedesktop_os_release", lambda: {
        "PRETTY_NAME": "Ubuntu 24.04 LTS", "ID": "ubuntu", "VERSION_ID": "24.04"})
    monkeypatch.setattr(lab.platform, "machine", lambda: "aarch64")
    monkeypatch.setattr(lab.platform, "python_version", lambda: "3.12.6")


def evidence(edition="standard", arch="arm64", workers=4):
    timing = {"p95": 1, "max": 2}
    zero = {"web_429": 0, "web_busy": 0}
    metrics = dict(students=20, workers=workers, submissions=40, replays=8, improved=10, regressed=10,
                   verified_exports=2, portal_results=40, previous_verified=20, verified_logouts=20,
                   practice_downloads=20, web_submissions=40, ide_claims=0, cross_student_denials=1,
                   setup_seconds=timing, practice_seconds=timing, retries=zero,
                   retry_stages={k: zero for k in review.WEB_RETRY_STAGES},
                   guidance={**lab.GUIDANCE}, restore={**lab.RESTORE, "restore_seconds": timing})
    phases = {}
    for wave in ("first", "final"):
        for item in ("receipt", "result", "visible"):
            metrics[f"{wave}_{item}_seconds"] = timing
        phases[wave] = dict(submissions=20, **dict.fromkeys((*review.STAGES, review.TOTAL), timing))
    run = dict(scenario="fresh", passed=True, seconds=100, phases=phases, web_capacity=metrics,
               checks=dict.fromkeys(review.CORE_CHECKS | {"web_capacity"}, True))
    return dict(schema="autograde.institution-rehearsal.v1", synthetic=True, production_approved=False,
                passed=True, kit_sha256=lab.SERVERS[edition], image_sha256=lab.IMAGES[arch],
                runner_sha256=lab.RUNNER, image_platform="linux/" + arch, arch=lab.platform.machine(),
                python="3.12.6", os="Ubuntu 24.04 LTS", started_utc=now().isoformat(), runs=[run])


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_receipt_release_never_credits_a_points_release_report(tmp_path, edition):
    path = tmp_path / "classroom.py"
    path.write_bytes(field.classroom_source(28))
    scope = runpy.run_path(str(path))
    assert scope["SERVERS"] == field.classroom_maintenance.RECEIPT
    start = now()
    proof = evidence(edition)
    with pytest.raises(scope["Stop"]):
        scope["verify"](proof, edition, "arm64", 4, start, now())
    proof["kit_sha256"] = scope["SERVERS"][edition]
    assert scope["verify"](proof, edition, "arm64", 4, start, now())["web_submissions"] == 40
    with pytest.raises(lab.Stop):
        lab.verify(proof, edition, "arm64", 4, start, now())
    cli = subprocess.run([sys.executable, "-ISB", path, "--help"], capture_output=True, timeout=10)
    assert not cli.returncode and b"R10.49.28" in cli.stdout and b"R10.49.27" not in cli.stdout


def test_epoch_fails_before_docker_access(monkeypatch):
    class UnsetClock:
        @staticmethod
        def now(tz):
            return datetime.fromtimestamp(0, tz)

    monkeypatch.setattr(lab, "datetime", UnsetClock)
    with pytest.raises(lab.Stop, match="date -u"):
        lab.preflight()


@pytest.mark.parametrize("edition,workers,arch,machine", [
    ("standard", 4, "arm64", "aarch64"), ("google", 8, "amd64", "x86_64")])
def test_fresh_same_edition_closure(tmp_path, monkeypatch, edition, workers, arch, machine):
    root = tmp_path.resolve()
    monkeypatch.setattr(lab.platform, "machine", lambda: machine)
    monkeypatch.setattr(lab, "RUNNER", sha256(b"tool").hexdigest())
    monkeypatch.setitem(lab.SERVERS, edition, sha256(b"kit").hexdigest())
    (root / "server").mkdir()
    (root / "server" / (edition + ".tar.gz")).write_bytes(b"kit")
    (root / "QA3.pyz").write_bytes(b"tool")
    env = {"PIP_NO_INDEX": "1", "npm_config_offline": "true"}
    monkeypatch.setattr(lab, "preflight", lambda: (arch, env))
    calls = []

    def trial(cmd, **kwargs):
        calls.append(cmd)
        assert kwargs["cwd"] != root and kwargs["env"] == env
        assert cmd[2].parent == kwargs["cwd"] and cmd[2].read_bytes() == b"tool"
        assert cmd[4].read_bytes() == b"kit" and cmd[6] == lab.SERVERS[edition]
        assert cmd[8] == lab.image(arch)
        assert cmd[11:] == ["--web-class-size", "20", "--workers", str(workers), "--phases"]
        proof = evidence(edition, arch, workers)
        review._validate(proof)
        cmd[10].write_text(json.dumps(proof))
        return subprocess.CompletedProcess(cmd, 0 if len(calls) == 1 else 1)

    monkeypatch.setattr(subprocess, "run", trial)
    args = Namespace(run=False, edition=edition, workers=workers, output=root / "result")
    lab.rehearse(args, root)
    assert not calls and not args.output.exists()
    args.run = True
    lab.rehearse(args, root)
    assert not calls[0][2].exists() and (args.output / "report.json").exists()
    with pytest.raises(lab.Stop, match="새 경로"):
        lab.rehearse(args, root)
    args.output = root / "retry"
    with pytest.raises(lab.Stop, match="시험이 끝나지"):
        lab.rehearse(args, root)
    args.output = root / "cancelled"
    with pytest.raises(KeyboardInterrupt):
        lab.rehearse(args, root, supervise=lambda *a, **k: 130)
    args.output = root / "cleanup-failed"
    with pytest.raises(lab.Stop, match="시험이 끝나지"):
        lab.rehearse(args, root, supervise=lambda *a, **k: 125)
    (root / "QA3.pyz").write_bytes(b"changed")
    with pytest.raises(lab.Stop, match="QA3.pyz"):
        lab.rehearse(args, root)
    assert len(calls) == 2


@pytest.mark.parametrize("damage", [
    lambda d, m: d.update(production_approved=True),
    lambda d, m: d.update(kit_sha256=lab.SERVERS["google"]),
    lambda d, m: d.update(image_sha256=lab.IMAGES["amd64"]),
    lambda d, m: d.update(started_utc="2022-01-01T00:00:00Z"),
    lambda d, m: d["runs"][0]["checks"].pop("mfa"),
    lambda d, m: d["runs"][0]["phases"]["first"].update(submissions=19),
    lambda d, m: m["restore"].update(verified_latest=19),
    lambda d, m: m["guidance"].update(retained=19),
    lambda d, m: m["guidance"].update(other_student_denied=True),
    lambda d, m: m.update(previous_verified=19),
    lambda d, m: m.update(workers=8),
    lambda d, m: m.update(web_submissions=39),
    lambda d, m: m.update(student_id="private"),
    lambda d, m: m.update(first_visible_seconds=dict(p95=0, max=2)),
])
def test_reject_partial_or_foreign(damage):
    start = now()
    report = evidence()
    damage(report, report["runs"][0]["web_capacity"])
    with pytest.raises(lab.Stop):
        lab.verify(report, "standard", "arm64", 4, start, now())


def test_docker_local_preexisting_only(monkeypatch):
    calls = []

    def probe(cmd, env, hint):
        calls.append(cmd)
        return {"context": "unix:///var/run/docker.sock", "info": "linux/aarch64", "image": "linux/arm64"}[cmd[1]]

    monkeypatch.setattr(lab, "probe", probe)
    with pytest.raises(lab.Stop, match="로컬"):
        lab.check_docker("arm64", {"DOCKER_HOST": "tcp://other"})
    assert not calls
    env = {}
    lab.check_docker("arm64", env)
    assert env["DOCKER_HOST"] == "unix:///var/run/docker.sock"
    assert calls[-1][1:3] == ["image", "inspect"] and calls[-1][-1].endswith("@sha256:" + lab.IMAGES["arm64"])
    with pytest.raises(lab.Stop, match="CPU"):
        lab.check_docker("amd64", env)


@pytest.mark.parametrize("args", [["--run"], ["--output", "folder"], ["--workers", "16"], ["--r"]])
def test_explicit_start_and_output_required(args):
    with pytest.raises(SystemExit) as error:
        lab.main(["--edition", "standard", *args])
    assert error.value.code == 2


@pytest.mark.parametrize("version,occupied,error", [
    ("v24.15.0", False, None), ("v26.13.1", False, None), ("v24.14.0", False, "Node.js"),
    ("v26.13.1", True, "18082"),
])
def test_preflight_uses_local_tools_and_keeps_offline_cache(monkeypatch, version, occupied, error):
    class LocalSocket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def setsockopt(self, *args):
            pass

        def bind(self, address):
            assert address[0] == "127.0.0.1"
            if occupied and address[1] == 18082:
                raise OSError

    monkeypatch.setattr(lab.sys, "platform", "linux")
    monkeypatch.setattr(lab.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(lab, "find_spec", lambda name: True)
    monkeypatch.setattr(lab.shutil, "which", lambda name: name)
    monkeypatch.setattr(lab.socket, "socket", LocalSocket)
    monkeypatch.setattr(lab, "probe", lambda cmd, env, hint: version)
    monkeypatch.setattr(lab, "check_docker", lambda arch, env: None)
    monkeypatch.setenv("PIP_FIND_LINKS", "/opt/wheels")
    monkeypatch.setenv("npm_config_offline", "true")
    monkeypatch.setenv("NODE_OPTIONS", "unused")
    if error:
        with pytest.raises(lab.Stop, match=error):
            lab.preflight()
    else:
        arch, env = lab.preflight()
        assert arch == "arm64" and env["PIP_FIND_LINKS"] == "/opt/wheels"
        assert env["npm_config_offline"] == "true" and "NODE_OPTIONS" not in env


def test_duplicate_json_fails_even_for_equivalent_keys():
    with pytest.raises(lab.Stop, match="중복"):
        json.loads('{"passed":true,"passed":true}', object_pairs_hook=lab.distinct)
