"""Exercise the Ubuntu lab handoff with synthetic files and no processes or sockets."""
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import ubuntu_lab_4919 as lab
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu lab tool requires POSIX")
METRICS = dict(students=20, same_case_failures=20, publications=1, recipients=20, acknowledgements=20,
               foreign_reads_denied=20, foreign_acknowledgements_denied=20, duplicate_denied=1,
               latest_scores_unchanged=20, pending_after=0, verified_logouts=20, followup_retries=20,
               followup_improved=20, followup_compared=20, followup_confirmed=20, followup_private_denials=20)


def feedback(edition):
    spec = lab.offline.WEB_RELEASES[f"R10.49.19-{edition}"]
    return dict(schema="autograde.batch-feedback-check.v2", release="R10.49.19", edition=edition, mode="run",
                started_utc=datetime.now(timezone.utc).isoformat(), passed=True, workers=8, synthetic=True,
                production_approved=False, metrics=METRICS.copy(), kit_sha256=spec.kit, runner_sha256=spec.checker,
                tool_sha256="065b58d1198dadcdaa5dd5adfa001e59456c270e0ba44e1a52bb15eac886e21f",
                test_sha256="0fae0f71ca29f276c65215389b9423e19547a740195f67e6ce760871fe2f48ef",
                image_sha256="4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab",
                image_platform="linux/amd64")


def setup_zip(names):
    data = BytesIO()
    with ZipFile(data, "w") as z:
        for name in names:
            z.writestr(name, f"synthetic {name}")
    return data.getvalue()


def status(ok=True):
    return dict(ok=ok, failures=int(not ok), checks=[dict(ok=ok, label="장비", action="" if ok else "확인 안내")])


@pytest.fixture
def guest(tmp_path, monkeypatch):
    """The only writable locations are under pytest's temporary directory."""
    source = tmp_path.resolve() / "수령"
    source.mkdir()
    for name in lab.ready.PINS:
        data = setup_zip(lab.FILES) if name == lab.ready.SETUP else name.encode()
        monkeypatch.setitem(lab.ready.PINS, name, (len(data), sha256(data).hexdigest()))
        file = source / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
    home = Path(tempfile.mkdtemp(prefix="홈 ' $ 한글 ", dir=source.parent))
    state = SimpleNamespace(source=source, home=home, calls=[], checks=[], status=status(), fail=None,
                            altered_env=False, report="complete", feedback=feedback)

    def check(root, edition, offline):
        state.checks.append((root, edition, offline))
        return state.status

    def tool(name, root, *, directory=False):
        assert directory and root == source
        return Path("/opt/node/bin" if name in ("node", "npm") else "/usr/bin")

    def invoke(argv, *, cwd, env, stdin, stdout):
        assert stdin == subprocess.DEVNULL
        assert argv[:2] == [sys.executable, "-ISB"]
        relative = Path(argv[2]).relative_to(cwd).as_posix()
        state.calls.append((relative, argv[3:], env.copy(), cwd))
        if state.fail == len(state.calls):
            return subprocess.CompletedProcess(argv, 103)
        if relative == "setup.py":
            (cwd / "server").mkdir()
        elif relative == "server/prepare_offline_classroom.py":
            values = lab.offline.exports(cwd / "cache")
            stdout.write("".join(f"export {k}={shlex.quote(v)}\n" for k, v in values.items()).encode())
            if state.altered_env:
                stdout.write(b"export UNTRUSTED=1\n")
        elif "--run" in argv:
            edition = argv[argv.index("--edition") + 1]
            if relative == lab.UBUNTU:
                for index in range({"absent": 0, "duplicate": 2}.get(state.report, 1)):
                    report = cwd / f"Ubuntu-{edition}-{index}/Autograde-Web-new/classroom-20.json"
                    report.parent.mkdir(parents=True)
                    if state.report == "link":
                        report.symlink_to(cwd / "setup.py")
                    else:
                        report.write_text("{}")
                    if state.report != "missing-html":
                        report.with_suffix(".html").write_text("<p>모의 수업</p>")
            else:
                assert relative == lab.FEEDBACK
                Path(argv[argv.index("--report") + 1]).write_text(json.dumps(state.feedback(edition)))
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(lab.ready, "check", check)
    monkeypatch.setattr(lab.ready, "tool", tool)
    monkeypatch.setattr(lab.ready, "docker_socket", lambda: "/run/user/1000/docker.sock")
    monkeypatch.setattr(lab, "subprocess", SimpleNamespace(run=invoke, DEVNULL=subprocess.DEVNULL,
                                                         SubprocessError=subprocess.SubprocessError))
    return state


def run(guest, *options, edition="standard"):
    return lab.handle(guest.source, guest.home, lab.parse(["--edition", edition, *options]))


@pytest.mark.parametrize("argv", [
    [], ["--edition", "other"], ["--edition", "google", "--install-grader"],
    ["--edition", "standard", "--prepare", "--install-grader"], ["--edition", "standard", "--ru"],
    ["--edition", "standard", "--prepare", "--run"], ["--edition", "google", "--json", "--run"],
])
def test_invalid_arguments_do_not_start_a_run(argv):
    with pytest.raises(SystemExit, match="2"):
        lab.parse(argv)


@pytest.mark.parametrize(("options", "ok"), [((), True), (("--json",), True), (("--json",), False),
                                             (("--run", "--install-grader"), False)])
def test_readiness_and_failed_preflight_never_prepare(guest, options, ok, capsys):
    guest.status = status(ok)
    assert run(guest, *options) == int(not ok)
    out = capsys.readouterr().out
    if "--json" in options:
        assert json.loads(out) == guest.status
    else:
        assert ("장비 점검 통과" if ok else "확인 안내") in out
    assert guest.checks == [(guest.source, "standard", True)]
    assert not guest.calls and not list(guest.home.iterdir())


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_prepare_only_uses_verified_environment_and_always_starts_fresh(guest, edition, monkeypatch):
    for var in ("HTTP_PROXY", "DOCKER_CONTEXT", "DOCKER_HOST", "AWS_SECRET_ACCESS_KEY",
                "PIP_INDEX_URL", "npm_config_registry", "NODE_OPTIONS", "PYTHONPATH"):
        monkeypatch.setenv(var, "UNTRUSTED")
    assert run(guest, "--prepare", edition=edition) == 0
    root, = guest.home.iterdir()
    assert root.name.startswith("autograde-" + edition + "-") and root.stat().st_mode & 0o777 == 0o700
    server = root / "server"
    bundle = root / f"offline/{edition}/ubuntu-amd64.zip"
    assert list((root / "offline").glob("*/*.zip")) == [bundle]
    assert bundle.read_bytes() == (guest.source / bundle.relative_to(root)).read_bytes()
    assert [(tool, args) for tool, args, *_ in guest.calls] == [
        ("setup.py", ["--prepare", "--offline", "--target", "ubuntu-amd64", "--edition", edition]),
        (lab.UBUNTU, ["--edition", edition]),
        ("server/prepare_offline_classroom.py", ["activate", "--release", server / edition,
                                                 "--bundle", bundle, "--cache", root / "cache"]),
        (lab.UBUNTU, ["--edition", edition, "--verify-only"]),
        (lab.FEEDBACK, ["--root", server, "--edition", edition, "--verify-only"]),
    ]
    for index, (_, _, env, cwd) in enumerate(guest.calls):
        assert cwd == root and env["HOME"] == str(guest.home) and "UNTRUSTED" not in str(env)
        assert env["DOCKER_HOST"] == "unix:///run/user/1000/docker.sock"
        assert env["PATH"] == "/opt/node/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        assert env["PIP_NO_INDEX"] == "1" and env["npm_config_offline"] == "true"
        if index >= 3:
            assert lab.offline.exports(root / "cache").items() <= env.items()
        else:
            assert "PIP_FIND_LINKS" not in env
    assert not (root / "offline.env").exists() and (root / "verified-offline.env").is_file()
    marker = root / "기존 기록"
    marker.write_text("보존")
    assert run(guest, "--prepare", edition=edition) == 0
    assert guest.calls[-1][-1] != root and marker.read_text() == "보존"


@pytest.mark.parametrize(("edition", "register"), [("standard", False), ("google", True)])
def test_rehearsal_keeps_grader_registration_explicit(guest, edition, register, capsys):
    extra = ["--install-grader"] if register else []
    assert run(guest, "--run", *extra, edition=edition) == 0
    root, = guest.home.iterdir()
    assert len(guest.calls) == 7
    assert guest.calls[5][:2] == (lab.UBUNTU, ["--edition", edition, "--run", *extra])
    assert guest.calls[6][:2] == (lab.FEEDBACK, ["--root", root / "server", "--edition", edition,
                                                 "--run", "--report", root / "feedback.json"])
    assert "기관 운영 승인" in capsys.readouterr().out


@pytest.mark.parametrize("step", range(1, 8))
def test_failed_child_stops_the_pipeline_without_false_success(guest, step, capsys):
    guest.fail = step
    with pytest.raises(lab.Stop, match="중단"):
        run(guest, "--run")
    assert len(guest.calls) == step
    out = capsys.readouterr().out
    assert "모의 수업과 공통 피드백 시험 통과" not in out
    root, = guest.home.iterdir()
    assert (root / "verified-offline.env").exists() == (step > 5)
    assert ("서버 준비 완료" in out) == (step > 5)


def test_unexpected_cache_exports_are_not_accepted(guest):
    guest.altered_env = True
    with pytest.raises(lab.Stop, match="오프라인 설정"):
        run(guest, "--run")
    root, = guest.home.iterdir()
    assert len(guest.calls) == 3 and not (root / "verified-offline.env").exists()


@pytest.mark.parametrize("bad", ["tool", "remote", "link", "owner", "control"])
def test_invalid_paths_and_environment_cannot_create_a_work_directory(guest, monkeypatch, bad):
    original = guest.home
    if bad == "tool":
        monkeypatch.setattr(lab.ready, "tool", lambda *a, **k: None)
    elif bad == "remote":
        monkeypatch.setattr(lab.ready, "docker_socket", lambda: "tcp://invalid")
    elif bad == "owner":
        monkeypatch.setattr(lab.os, "geteuid", lambda: original.stat().st_uid + 1)
    elif bad == "link":
        guest.home = original.parent / "alias"
        guest.home.symlink_to(original, target_is_directory=True)
    else:
        guest.home = original / "line\nbreak"
        guest.home.mkdir()
    before = list(original.iterdir())
    with pytest.raises(lab.Stop):
        run(guest, "--prepare")
    assert list(original.iterdir()) == before and not guest.calls


@pytest.mark.parametrize("bad", ["symlink", "hardlink", "size", "digest"])
def test_input_is_rechecked_after_preflight(guest, bad):
    source = guest.source / lab.ready.SETUP
    if bad == "symlink":
        source.symlink_to(source.rename(source.with_suffix(".original")))
    elif bad == "hardlink":
        (guest.source / "alias").hardlink_to(source)
    elif bad == "size":
        source.write_bytes(b"short")
    else:
        source.write_bytes(b"x" * source.stat().st_size)
    with pytest.raises(lab.Stop):
        run(guest, "--prepare")
    assert not guest.calls


def test_unpack_rejects_changed_zip_members_and_existing_output(guest, monkeypatch):
    monkeypatch.setattr(lab, "read_original", lambda *a: setup_zip([*lab.FILES, "../escape"]))
    with pytest.raises(lab.Stop, match="목록"):
        lab.unpack(guest.source, "google", guest.home)
    assert not (guest.home.parent / "escape").exists() and not list(guest.home.iterdir())
    existing = guest.home / "existing"
    existing.write_bytes(b"original")
    with pytest.raises(FileExistsError):
        lab.save(existing, b"replacement")
    assert existing.read_bytes() == b"original"


@pytest.mark.parametrize("issue", ["absent", "duplicate", "link", "missing-html"])
def test_feedback_does_not_run_without_one_current_report_pair(guest, issue):
    guest.report = issue
    with pytest.raises(lab.Stop):
        run(guest, "--run")
    assert len(guest.calls) == 6


@pytest.mark.parametrize(("key", "wrong"), [
    ("schema", "autograde.batch-feedback-check.v1"), ("release", "R10.49.18"), ("edition", "google"),
    ("mode", "verify-only"), ("passed", False), ("synthetic", False), ("production_approved", True),
    ("workers", 4), ("image_platform", "linux/arm64"), ("image_sha256", "a" * 64),
    ("kit_sha256", "b" * 64), ("runner_sha256", "c" * 64), ("tool_sha256", "d" * 64),
    ("publications", True), ("students", 20.0), ("pending_after", False),
    *[(k, v + 1) for k, v in METRICS.items()],
])
def test_feedback_success_requires_matching_release_proof_and_all_counts(guest, key, wrong, capsys):
    def changed(edition):
        result = feedback(edition)
        (result["metrics"] if key in METRICS else result)[key] = wrong
        return result

    guest.feedback = changed
    with pytest.raises(lab.Stop):
        run(guest, "--run")
    assert "모의 수업과 공통 피드백 시험 통과" not in capsys.readouterr().out


@pytest.mark.parametrize("issue", ["flags", "link", "partial", "missing", "invalid"])
def test_entry_point_rejects_invalid_launch_and_reports_incomplete_results_safely(guest, monkeypatch, capsys, issue):
    launcher = guest.source / "Ubuntu-Lab.pyz"
    launcher.write_bytes(b"synthetic launcher")
    flags = SimpleNamespace(isolated=issue != "flags", no_site=True)
    argv = [str(launcher), "--edition", "standard", "--run"]
    monkeypatch.setattr(lab, "sys", SimpleNamespace(argv=argv, executable=sys.executable,
                                                    dont_write_bytecode=True, flags=flags, stderr=sys.stderr))
    # Record the requested mask without changing the test runner's permissions.
    masks = []
    monkeypatch.setattr(lab.os, "umask", masks.append)
    monkeypatch.setattr(Path, "home", lambda: guest.home)
    if issue == "flags":
        with pytest.raises(SystemExit, match="-ISB"):
            lab.main()
        assert not masks and not guest.checks
        return
    if issue == "link":
        launcher.symlink_to(launcher.rename(guest.source / "original.pyz"))
    elif issue == "partial":
        guest.fail = 4
    else:
        guest.feedback = lambda _: {"private": "SYNTHETIC_SECRET"} if issue == "missing" else None
    assert lab.main() == 1
    out, error = capsys.readouterr()
    assert masks == [0o077]
    assert len(guest.calls) == {"link": 0, "partial": 4, "missing": 7, "invalid": 7}[issue]
    assert ("확인 필요" if issue in ("link", "partial") else "실행 중단") in error
    assert "모의 수업과 공통 피드백 시험 통과" not in out
    assert "SYNTHETIC_SECRET" not in out + error and "Traceback" not in error


def install_failure(edition):
    spec = lab.offline.WEB_RELEASES[f"{lab.RELEASE}-{edition}"]
    return dict(schema="autograde.institution-rehearsal.v1", passed=False, synthetic=True,
                production_approved=False, failed_stage="install", guidance="UNTRUSTED",
                kit_sha256=spec.kit, runner_sha256=spec.checker, image_sha256=lab.GRADER,
                image_platform="linux/amd64", runs=[dict(scenario="fresh", passed=False, seconds=472)])


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_real_install_stop_explains_diagnostic_without_assuming_timeout(guest, monkeypatch, edition):
    def stopped(folder, env, name, *args):
        assert name == lab.UBUNTU
        report = folder / f"Ubuntu-{edition}-output/Autograde-Web-test/classroom-20.json"
        report.parent.mkdir(parents=True)
        report.write_text(json.dumps(install_failure(edition)))
        raise lab.Stop("original error")

    monkeypatch.setattr(lab, "run_tool", stopped)
    with pytest.raises(lab.Stop, match="전체 경과 472.0초") as err:
        lab.rehearse(guest.home, {}, edition, False)
    assert "20명 제출은 검증되지 않았고" in str(err.value) and "GUIDE.md" in str(err.value)
    assert "UNTRUSTED" not in str(err.value) and "시간 초과" not in str(err.value)


@pytest.mark.parametrize("problem", [
    "absent", "edition", "duplicate", "link", "damaged", "oversize", "deep", "negative",
    "nan", "wrong-type", "wrong-run", "schema", "passed", "synthetic", "production_approved",
    "failed_stage", "kit_sha256", "runner_sha256", "image_sha256", "image_platform",
])
def test_wrong_report_never_relabels_an_error(guest, problem):
    path = guest.home / "Ubuntu-standard-one/Autograde-Web-output/classroom-20.json"
    path.parent.mkdir(parents=True)
    data = install_failure("google" if problem == "edition" else "standard")
    if problem in data:
        data[problem] = "unexpected"
    if problem in ("nan", "negative", "wrong-type"):
        data["runs"][0]["seconds"] = {"nan": float("nan"), "negative": -1, "wrong-type": True}[problem]
    if problem == "wrong-run":
        data["runs"] *= 2
    text = json.dumps(data)
    if problem == "duplicate":
        other = guest.home / "Ubuntu-standard-two/Autograde-Web-other/classroom-20.json"
        other.parent.mkdir(parents=True)
        other.write_text(text)
    if problem == "link":
        other = guest.source / "elsewhere.json"
        other.write_text(text)
        path.symlink_to(other)
    elif problem != "absent":
        path.write_text({"oversize": text + " " * 65536, "damaged": "{", "deep": "[" * 2000}.get(problem, text))
    assert lab.install_hint(guest.home, "standard") == ""

