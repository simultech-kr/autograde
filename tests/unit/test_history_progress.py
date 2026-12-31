"""Operator status is read-only, and never treats a stale job folder as a running VM."""
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("POSIX isolated Ubuntu trials", allow_module_level=True)

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import history_progress as view
finally:
    sys.path[:] = saved

RUN = "work-" + "a" * 16
PARENT = b"p123\nR99\ncPython\nf5\naw\n"
CHILD = b"p124\nR123\ncdocker\nf1\naw\n"


def _no(*args, **kwargs):
    pytest.fail("the observer tried to start a VM or inspect unverified results")


@pytest.fixture
def root(tmp_path, monkeypatch):
    tmp_path = tmp_path.resolve()
    for name in ("media", "cache", "x86"):
        (tmp_path / name).mkdir(mode=0o700)
    engine = view.trial.amd64()
    engine.run_one = engine.pair = engine.read = _no
    monkeypatch.setattr(view.trial, "amd64", lambda: engine)
    monkeypatch.setattr(view.trial, "check", _no)
    monkeypatch.setattr(view, "writing", lambda path: False)
    return tmp_path


def observe(root):
    return view.status(root / "media", root / "x86", work=root / "cache")


def log(root, data=b"AG-START standard\r\n"):
    path = root / "x86/standard" / RUN / "guest.log"
    path.parent.mkdir(parents=True)
    path.write_bytes(data)
    return path


def test_unstarted_does_not_create_anything(root):
    (root / "x86").rmdir()
    state = observe(root)
    assert not state["production_approved"] and not state["physical_server"] and not state["both_verified"]
    assert all(r["state"] == "waiting" for r in state["editions"].values())
    assert not (root / "x86").exists()


@pytest.mark.parametrize("rows,live", [
    (PARENT + CHILD, True), (CHILD + PARENT, True), (PARENT, False), (CHILD, False),
    (PARENT + CHILD.replace(b"aw", b"ar"), False), (PARENT + CHILD.replace(b"R123", b"R33"), False),
    (PARENT + CHILD.replace(b"docker", b"other"), False), (b"", False),
])
def test_writer_chain(rows, live):
    assert view._writers(rows) == live


@pytest.mark.parametrize("fault", ["stderr", "status", "timeout", "missing"])
def test_unavailable_process_information_is_never_positive(monkeypatch, fault):
    def probe(*args, **kwargs):
        if fault == "timeout":
            raise subprocess.TimeoutExpired("lsof", 4)
        if fault == "missing":
            raise FileNotFoundError()
        return SimpleNamespace(stdout=PARENT + CHILD, stderr=b"error" if fault == "stderr" else b"",
                               returncode=int(fault == "status"))

    monkeypatch.setattr(subprocess, "run", probe)
    assert not view.writing(Path("/tmp/log"))


@pytest.mark.parametrize("live", [True, False])
def test_complete_text_has_no_authority(root, monkeypatch, live):
    target = log(root, b"FINISHED\r\n[VM] trial result 0\r\n[VM] complete\r\n")
    original = target.read_bytes()
    monkeypatch.setattr(view, "writing", lambda path: live)
    report = observe(root)
    assert report["editions"]["standard"]["state"] == ("writing" if live else "unconfirmed")
    assert not report["both_verified"] and target.read_bytes() == original


def test_classification_does_not_include_log_content(root, capsys):
    log(root, b"""AG-START standard
[trial] stage_ms python next=12 engine=0 python=123456
[trial] stage_ms python private=2 local=12
[trial] stage_ms basic image=3600001
[trial] readiness workers warning engine.timeout,private
[trial] readiness next error private
[trial] readiness portal error javascript.missing_asset
[trial] validation scope mismatch python
[trial] poll expired basic
AG-ERROR private
AG-TRACE private 27 abc
FINISH""")
    result = observe(root)
    row = result["editions"]["standard"]
    assert row["phase"] == "설치 입력 대조"
    assert row["timings_ms"] == [dict(scope="python", next=12, engine=0, python=123456)]
    assert row["diagnostics"] == ["workers.engine.timeout", "next.error", "portal.javascript.missing_asset",
                                  "validation scope mismatch python", "poll expired basic", "guest_error"]
    view.describe(result)
    output = capsys.readouterr().out + json.dumps(result)
    assert all(key not in output for key in ("private", "TRACE", "guest.log", "abc", str(root)))


@pytest.mark.parametrize("fault", ["link", "hardlink", "long", "wrong-edition", "failed"])
def test_ambiguous_evidence_is_rejected(root, fault, monkeypatch):
    path = log(root)
    if fault == "link":
        path.rename(root / "original")
        path.symlink_to(root / "original")
    elif fault == "hardlink":
        os.link(path, root / "original")
    elif fault == "long":
        with path.open("wb") as stream:
            stream.truncate((2 << 20) + 1)
    elif fault == "wrong-edition":
        (root / "x86/standard").rename(root / "x86/google")
    elif fault == "failed":
        runner = view.trial.amd64()
        monkeypatch.setattr(runner, "inputs", lambda *a: {})
        (path.parent.parent / runner.stable_run._marker(RUN)).write_bytes(b"{}")
    with pytest.raises(ValueError):
        observe(root)
    assert (root / "x86").is_dir()


def test_complete_proofs_require_ordered_pair_validation(root, monkeypatch):
    host = view.trial.amd64()
    verified = []
    monkeypatch.setattr(host, "inputs", lambda *a: {})
    monkeypatch.setattr(host, "read", lambda path, ed, *a: verified.append(ed))
    for ed in ("standard", "google"):
        folder = root / "x86" / ed
        folder.mkdir()
        for name in host.COMPLETE:
            (folder / name).touch()
    def verify(media, output, *, verify):
        assert verify and (media, output) == (root / "media", root / "x86")
        assert verified == ["standard", "google"]
        raise ValueError("duplicate boot")

    monkeypatch.setattr(view.trial, "check", verify)
    with pytest.raises(ValueError, match="duplicate boot"):
        observe(root)


def test_preflight_or_verification_cannot_use_the_other_releases_path(tmp_path, monkeypatch):
    fake = SimpleNamespace(pair=_no)
    monkeypatch.setattr(view.trial, "amd64", lambda: fake)
    monkeypatch.setattr(view.trial, "preflight", _no)
    for kwargs in (dict(), dict(prepare=True), dict(work=tmp_path, node=tmp_path),
                   dict(verify=True, node=tmp_path), dict(prepare=True, verify=True)):
        with pytest.raises(ValueError):
            view.trial.check(tmp_path, tmp_path / "older", **kwargs)


@pytest.mark.parametrize("step", [b"", b"installed and matched wheel\n"])
def test_failed_install_keeps_the_actual_phase_and_omits_kernel_and_build_text(root, step, capsys):
    log(root, step + b"""[deploy] install exit 1
[deploy] category npm failed
[deploy] category SIGSEGV
[deploy] category private
[deploy] observed next_compile
[deploy] observed next_compile private
AG-ERROR detail
[VM] complete
QA kernel summary {"web_signal_11":1,"oom_kill":0,"private":22,"kernel_web_fault":true}
QA kernel summary ["private"]
QA kernel summary broken
""")
    result = observe(root)
    row = result["editions"]["standard"]
    assert row["phase"] == ("신규 판 설치 중단" if step else "이전 판 설치 중단")
    assert row["diagnostics"] == ["deploy.install.exit_1", "deploy.npm_failed", "deploy.SIGSEGV",
                                  "observed.next_compile", "guest_error", "kernel.web_signal_11"]
    assert row["state"] == "unconfirmed"
    view.describe(result)
    output = capsys.readouterr().out + json.dumps(result)
    assert "Next.js 빌드 출력" in output and "private" not in output and "detail" not in output


def test_previous_signal_alone_cannot_attribute_failure_to_next(root, capsys):
    log(root, b"[deploy] category npm failed\n[deploy] category SIGSEGV\n[VM] complete\n")
    view.describe(observe(root))
    assert "구분할 수 없습니다" in capsys.readouterr().out


def test_both_failures_must_match_before_the_operator_sees_a_summary(root, monkeypatch, capsys):
    first = log(root, b"[deploy] install exit 1\n[deploy] category npm failed\n")
    second = first.parent.parent / ("work-" + "b" * 16)
    second.mkdir()
    (second / "guest.log").write_bytes(b"""installed and matched wheel
[deploy] check exit 2
[deploy] https instructor_portal failed
[deploy] https student_portal failed
[deploy] https private failed
[deploy] private web failed
[VM] complete
QA kernel summary {"oom_kill":0,"web_signal_11":2,"private":23}
""")
    runner = view.trial.amd64()
    seen = []
    for index, path in enumerate((first.parent, second), 1):
        file = path.parent / runner.stable_run._marker(path.name)
        file.touch()
        os.utime(file, (index, index))
    monkeypatch.setattr(runner, "inputs", lambda *a: {})
    monkeypatch.setattr(runner, "retry_key", lambda *a: "key")
    monkeypatch.setattr(runner.stable_run, "_review", lambda *a: seen.append(a[-1]))
    result = observe(root)
    assert seen == [first.parent.name, second.name]
    row = result["editions"]["standard"]
    assert row["failures"] == 2 and row["state"] == "failed" and not result["both_verified"]
    assert row["earlier"][0]["diagnostics"] == ["deploy.install.exit_1", "deploy.npm_failed"]
    assert row["diagnostics"] == ["deploy.check.exit_2", "https.instructor_portal", "https.student_portal",
                                  "kernel.web_signal_11"]
    assert row["kernel_counts"] == {"oom_kill": 0, "web_signal_11": 2}
    view.describe(result)
    text = capsys.readouterr().out
    assert "추가 실행이 차단" in text and "/app/student" in text
    assert "private" not in text + json.dumps(result) and first.parent.name not in text
