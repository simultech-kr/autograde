"""Exercise the R10.49.5 technician handoff without starting Docker or a real server."""
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_ubuntu_classroom as builder, ubuntu_classroom as check, python_web_rehearsal as web
finally:
    sys.path.pop(0)
sample = runpy.run_path(str(Path(__file__).with_name("test_python_capacity_review.py")))["sample"]
pytestmark = pytest.mark.skipif(os.name != "posix", reason="Host tools for institutional Ubuntu release")


def record(edition="standard"):
    data = sample(8, students=20)
    profile = check.profile_for(edition)
    data.update({key: profile[key] for key in (*check.report.capacity.HASHES, "arch", "image_platform")})
    data.update(os="Ubuntu 24.04.5 LTS", started_utc=datetime.now(timezone.utc).isoformat())
    data["runs"][0]["checks"].update(dict.fromkeys(check.report.REQUIRED, True))
    m = data["runs"][0]["web_capacity"]
    m["retry_stages"] = {stage: {"web_429": 0, "web_busy": 0}
                         for stage in check.report.capacity.WEB_RETRY_STAGES}
    m["retry_stages"]["first"] = dict(m["retries"])
    return data


@pytest.mark.parametrize("edition", check.LABELS)
def test_packaged_report_review_without_installer_or_host_probes(tmp_path, edition):
    tool = tmp_path / "Autograde-Ubuntu.pyz"
    tool.write_bytes(builder.archive())
    assert tool.read_bytes() == builder.archive()
    report = tmp_path / "test.json"
    report.write_text(json.dumps(record(edition)))
    args = [sys.executable, "-ISB", tool, "--edition", edition, "--review", report]
    result = subprocess.run(args, timeout=10, capture_output=True, text=True, env={"PATH": ""})
    assert result.returncode == 0 and "학생 20명" in result.stdout and "점수 조회 40건" in result.stdout
    assert "증명하지 않습니다" in result.stdout and not result.stderr
    data = record(edition)
    data.update(os="Darwin", arch="arm64", image_platform="linux/arm64", note="SECRET")
    report.write_text(json.dumps(data))
    result = subprocess.run(args, timeout=10, capture_output=True, text=True, env={"PATH": ""})
    assert result.returncode == 1 and "SECRET" not in result.stderr and not result.stdout
    assert set(tmp_path.iterdir()) == {tool, report}


@pytest.mark.parametrize("change", [
    lambda d: d.update(os="Darwin"),
    lambda d: d.update(arch="arm64"),
    lambda d: d.update(image_platform="linux/arm64"),
    lambda d: d.update(kit_sha256=check.profile_for("google")["kit_sha256"]),
    lambda d: d.update(runner_sha256="a"*64),
    lambda d: d.update(image_sha256="b"*64),
    lambda d: d.update(production_approved=True),
    lambda d: d["runs"][0]["checks"].pop("access_review"),
    lambda d: d["runs"][0]["checks"].update(unknown=True),
    lambda d: d["runs"][0]["web_capacity"].pop("retry_stages"),
    lambda d: d["runs"][0]["web_capacity"].update(portal_results=39),
    lambda d: d["runs"][0]["web_capacity"].update(previous_verified=19),
    lambda d: d["runs"][0]["web_capacity"].update(verified_logouts=19),
    lambda d: d["runs"][0]["web_capacity"].update(workers=4),
])
def test_rejects_foreign_or_partial_evidence(tmp_path, change):
    data = record()
    change(data)
    path = tmp_path / "test.json"
    path.write_text(json.dumps(data))
    with pytest.raises(check.host.Stop):
        check.review(path, "standard")


@pytest.mark.parametrize("variant", ("ok", "swapped", "bad_server", "bad_grader", "link"))
def test_unopened_carrier_never_extracts_mac_examples(tmp_path, monkeypatch, variant):
    folder = tmp_path.resolve()
    server, grader, wrapper = b"demo", b"image", b"wrapper"
    pins = SimpleNamespace(kit=sha256(server).hexdigest(), wrapper=sha256(wrapper).hexdigest())
    monkeypatch.setitem(check.offline.WEB_RELEASES, "R10.49.5-standard", pins)
    monkeypatch.setitem(check.host.GRADERS, "amd64", sha256(grader).hexdigest())
    monkeypatch.setattr(check.offline, "reviewed_release", lambda directory: ("R10.49.5-standard", {}))
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr("standard/" + check.host.KIT, server if variant != "bad_server" else wrapper)
        z.writestr("standard/" + check.offline.WEB, wrapper)
        z.writestr("amd64/Autograde-Python-Grader-linux-amd64.pyz", grader if variant != "bad_grader" else b"")
        z.writestr("standard/classroom-20.json", "never use this")
    source = folder / check.SOURCE
    source.write_bytes(buf.getvalue())
    monkeypatch.setattr(check, "PIN", "0"*64 if variant == "swapped" else sha256(buf.getvalue()).hexdigest())
    stage = folder / "stage"
    stage.mkdir()
    if variant == "link":
        link = folder / "link.zip"
        link.symlink_to(source)
        source = link
    if variant == "ok":
        check.stage(source, "standard", stage)
        assert {item.name for item in stage.iterdir()} == {"grader.pyz", check.host.KIT, check.offline.WEB}
    else:
        with pytest.raises((check.host.Stop, check.offline.Stop)):
            check.stage(source, "standard", stage)
    assert not (stage / "classroom-20.json").exists()


@pytest.mark.parametrize("outcome", ["ok", "missing", "failure", "stale", "wrong_view", "wrong_arch"])
def test_new_run_uses_private_fresh_records_and_requires_matching_view(tmp_path, monkeypatch, outcome):
    base = tmp_path.resolve()
    monkeypatch.chdir(base)
    old = base / "Autograde-Web-old"
    old.mkdir()
    (old / "classroom-20.json").write_text(json.dumps(record()))
    original = (old / "classroom-20.json").read_bytes()
    html = (ROOT / "scripts/ubuntu_rehearsal_report.html").read_text()
    with ZipFile(base / check.offline.WEB, "w") as archive:
        archive.writestr("ubuntu_rehearsal_report.html", html)
    env = {"TEST": "1"}
    prepare_calls = []
    monkeypatch.setattr(check.host, "prepare", lambda *a: prepare_calls.append(a))

    def fake_run(args, *, cwd, env):
        assert args == [sys.executable, "-ISB", base / check.offline.WEB, "--run"]
        assert env == {"TEST": "1"} and cwd.parent == base and not list(cwd.iterdir())
        if outcome == "missing":
            return SimpleNamespace(returncode=0)
        data = record()
        if outcome == "stale":
            data["started_utc"] = "2020-01-01T01:00:00+00:00"
        if outcome == "wrong_arch":
            data["arch"] = "arm64"
        target = cwd / "Autograde-Web-test"
        target.mkdir()
        path = target / "classroom-20.json"
        path.write_text(json.dumps(data))
        passed, view = check.report.render(path, check.profile_for("standard"), html, 0)
        path.with_suffix(".html").write_text("different" if outcome == "wrong_view" else view)
        return SimpleNamespace(returncode=int(outcome == "failure"))

    monkeypatch.setattr(subprocess, "run", fake_run)
    if outcome == "ok":
        check.run(base, "standard", env, False)
    else:
        with pytest.raises(check.host.Stop):
            check.run(base, "standard", env, False)
    assert prepare_calls == [(base, "amd64", False, env)]
    assert (old / "classroom-20.json").read_bytes() == original


def test_unsupported_os_stops_before_docker(tmp_path, monkeypatch):
    monkeypatch.setattr(check.machine, "_ubuntu", lambda: False)
    monkeypatch.setattr(check.machine, "check", lambda: pytest.fail("Unexpected system probe"))
    with pytest.raises(check.host.Stop, match="Ubuntu"):
        check.preflight(tmp_path / "tool")


def test_explicit_run_required_for_install(tmp_path):
    tool = tmp_path / "tool.pyz"
    tool.write_bytes(builder.archive())
    child = subprocess.run([sys.executable, "-ISB", tool, "--install-grader"], env={"PATH": ""},
                           timeout=10, capture_output=True, text=True)
    assert child.returncode == 2 and "--run" in child.stderr and not child.stdout


def test_preflight_selects_outside_programs_and_checks_busy_ports_before_grading(tmp_path, monkeypatch):
    # Emulate the host responses. No port or Docker call is performed here.
    monkeypatch.setattr(check.machine, "_ubuntu", lambda: True)
    monkeypatch.setattr(check.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(os, "geteuid", lambda: 1001)
    exists = Path.exists
    monkeypatch.setattr(Path, "exists", lambda p: False if str(p) in {"/.dockerenv", "/run/.containerenv"} else exists(p))
    home = tmp_path.resolve()
    delivery = home / "transfer"
    delivery.mkdir()
    external = home / "tools"
    external.mkdir()
    monkeypatch.chdir(delivery)
    monkeypatch.setenv("PATH", f".:{delivery}:{external}")
    monkeypatch.setenv("NODE_OPTIONS", "test")
    monkeypatch.setattr(check.machine, "check", lambda: {"ok": True, "checks": []})

    def busy():
        assert os.getenv("PATH") == str(external) and "NODE_OPTIONS" not in os.environ
        raise check.host.Stop("18080")

    monkeypatch.setattr(check.host, "local_environment", busy)
    with pytest.raises(check.host.Stop, match="18080"):
        check.preflight(delivery / "test.pyz")
    monkeypatch.setattr(check.host, "local_environment", lambda: {"MOCK": "1"})
    calls = []
    monkeypatch.setattr(check.host, "check_tools", lambda *a: calls.append(a))
    assert check.preflight(delivery / "test.pyz") == {"MOCK": "1"}
    assert calls == [(None, {"MOCK": "1"})]


def test_release_selection_at_build_only(tmp_path):
    tool = tmp_path / "autograde.pyz"
    command = [sys.executable, "-ISB", builder.__file__, "--output", tool]
    failed = subprocess.run([*command, "--release", "R10.1.0"], capture_output=True, timeout=10)
    assert failed.returncode == 2 and not tool.exists()
    subprocess.run(command, check=True, capture_output=True, timeout=10)
    assert tool.read_bytes() == builder.archive("R10.49.5")
    command = [sys.executable, "-ISB", tool, "--release", "R10.49.6", "--verify-only"]
    result = subprocess.run(command, capture_output=True, timeout=10)
    assert result.returncode == 2


@pytest.mark.parametrize("digest", [None, "", "X" * 64, "b" * 63, "../file"])
def test_no_unreviewed_handoff(monkeypatch, digest):
    monkeypatch.setitem(builder.RELEASES, "R10.49.6", digest)
    with pytest.raises(ValueError, match="SHA-256"):
        builder.archive("R10.49.6")


@pytest.mark.parametrize("edition", check.LABELS)
def test_new_release_uses_its_own_original_and_review_profile(tmp_path, monkeypatch, edition):
    target = "R10.49.6"
    monkeypatch.setitem(builder.RELEASES, target, "f"*64)
    tool = tmp_path / "Autograde-Ubuntu.pyz"
    tool.write_bytes(builder.archive(target))
    assert tool.read_bytes() != builder.archive()
    args = [sys.executable, "-ISB", tool, "--edition", edition]
    child = subprocess.run([*args, "--verify-only"], capture_output=True, text=True, timeout=10)
    assert child.returncode == 1 and f"Autograde-Python-Institution-{target}.zip" in child.stderr
    data = record(edition)
    result = tmp_path / "classroom-20.json"
    result.write_text(json.dumps(data))
    prev = subprocess.run([*args, "--review", result], capture_output=True, text=True, timeout=10)
    assert prev.returncode == 1 and not prev.stdout
    data["kit_sha256"] = check.offline.WEB_RELEASES[f"{target}-{edition}"].kit
    result.write_text(json.dumps(data))
    current = subprocess.run([*args, "--review", result], capture_output=True, text=True, timeout=10)
    assert current.returncode == 0 and f"{target} {check.LABELS[edition]}" in current.stdout


@pytest.mark.parametrize("edition", check.LABELS)
@pytest.mark.parametrize("release", ("R10.49.9", "R10.49.10", "R10.49.11"))
def test_restore_release_rejects_old_rehearsal_and_requires_private_restore_proof(tmp_path, monkeypatch, edition, release):
    monkeypatch.setattr(check, "RELEASE", release)
    profile = check.profile_for(edition)
    assert profile["require_restore"] and profile["require_stages"]
    server = check.offline.WEB_RELEASES[f"{release}-{edition}"]
    assert web.EDITIONS[server.kit] == profile["release"]
    assert server.checker == check.offline.QA_499 == "6ef85ac1ccbafc61e4ce50f48a73b86157f6c1982a486edb929809f5dcc35094"
    tool = tmp_path / "Autograde-Ubuntu.pyz"
    tool.write_bytes(builder.archive(release))
    data = record(edition)
    path = tmp_path / "classroom-20.json"
    command = [sys.executable, "-ISB", tool, "--edition", edition, "--review", path]

    def review():
        path.write_text(json.dumps(data))
        return subprocess.run(command, capture_output=True, text=True, timeout=10)

    assert review().returncode == 1
    recovered = dict(verified_latest=20, stale_denied=1, other_student_denied=1,
                     restore_seconds={"p95": .5, "max": .75})
    data["runs"][0]["web_capacity"]["restore"] = recovered
    passed = review()
    assert passed.returncode == 0 and "최신 제출본 20건 복원" in passed.stdout
    recovered["other_student_denied"] = 0
    assert review().returncode == 1
    recovered["other_student_denied"] = 1
    data["runner_sha256"] = check.offline.WEB_RELEASES[f"R10.49.7-{edition}"].checker
    assert review().returncode == 1


@pytest.mark.parametrize("edition", check.LABELS)
@pytest.mark.parametrize("target", [f"R10.49.{n}" for n in range(13, 21)])
def test_feedback_release_requires_the_matching_runner_and_all_students(tmp_path, monkeypatch, edition,
                                                                     target, capsys):
    monkeypatch.setattr(check, "RELEASE", target)
    pins = check.offline.WEB_RELEASES[f"{target}-{edition}"]
    assert web.EDITIONS[pins.kit] == check.profile_for(edition)["release"]
    if target != "R10.49.20":
        # Historical distributions retain their original runner, including
        # its list of eligible installers. Only the newest one is rebuilt.
        assert pins.checker == "c97066f81ae0094448a50e3f83422975672d6b8bd0222d0af0de73f52e5e8ed2"
        assert pins.wrapper == {
            "R10.49.13": "e0ae9dd54084e07885b72f14ecd5c81048ca1d49463f97e26923885ca39bccbc",
            "R10.49.14": "4e71cea8b3bbe666a2ba4578fe8c8b48055a3381ae06efd14fdb5ecc3531d9a9",
            "R10.49.15": "70df58cd73cf180875be0f1497e0fd8f19ab25e3fcfb5022e8d75cf6f32fb759",
            "R10.49.16": "2e922ca1484b18f9a2fbcf17dcc7765638e33343d529965ddde1f9f423c9c091",
            "R10.49.17": "c085738337c567e24ae089c9977c2482dfb5de9935cf1b5b56c9ab25807adfdc",
            "R10.49.18": "24ae86d0d17f0ce7052402fa064ae1cd55b775ab008df920de06978d741aa839",
            "R10.49.19": "d2d6b9310e310789876cdef3d56e57a2766275b9bb5ecdb5aa611d2acd1e55ac",
        }[target]
    else:
        issued = builder.build.build(tmp_path / 'classroom.pyz', web_rehearsal=True, issued_4920=True)
        assert pins.checker == issued['runner_sha256'] == check.offline.QA_4920
        assert pins.wrapper == issued['sha256'] == check.offline.WEB_4920
        assert all(pins.wrapper != check.offline.WEB_RELEASES[f"{version}-{edition}"].wrapper
                   for version in (f"R10.49.{n}" for n in range(13, 20)))
    data = record(edition)
    m = data["runs"][0]["web_capacity"]
    m["restore"] = dict(verified_latest=20, stale_denied=1, other_student_denied=1,
                        restore_seconds={"p95": .5, "max": .75})
    path = tmp_path / "classroom-20.json"

    def review():
        path.write_text(json.dumps(data))
        return check.review(path, edition)

    with pytest.raises(check.host.Stop):
        review()
    notes = dict(messages=20, acknowledged=20, retained=20, other_student_denied=1, stale_denied=1, replay_verified=1)
    m["guidance"] = notes
    review()
    assert "피드백 20명 확인" in capsys.readouterr().out
    tool = tmp_path / "Autograde-Ubuntu.pyz"
    tool.write_bytes(builder.archive(target))
    command = [sys.executable, "-ISB", tool, "--edition", edition, "--review", path]
    result = subprocess.run(command, capture_output=True, text=True, timeout=10)
    assert result.returncode == 0 and f"{target} {check.LABELS[edition]}" in result.stdout
    assert "피드백 20명 확인" in result.stdout and not result.stderr
    other = {"R10.49.14": "R10.49.13", "R10.49.16": "R10.49.15", "R10.49.18": "R10.49.17"}.get(target, "R10.49.14")
    data["kit_sha256"] = check.offline.WEB_RELEASES[f"{other}-{edition}"].kit
    with pytest.raises(check.host.Stop):
        review()
    mismatch = subprocess.run(command, capture_output=True, text=True, timeout=10)
    assert mismatch.returncode == 1 and not mismatch.stdout
    data["kit_sha256"] = pins.kit
    for invalid in ({"retained": 19}, {"messages": 20.0}, {"acknowledged": 0}, {"other_student_denied": 0},
                    {"stale_denied": False}, {"replay_verified": True}, {"message": "private"}):
        m["guidance"] = {**notes, **invalid}
        with pytest.raises(check.host.Stop):
            review()
    m["guidance"] = notes
    data["runner_sha256"] = check.offline.QA_499
    with pytest.raises(check.host.Stop):
        review()
    assert "private" not in capsys.readouterr().out
