"""Portable checks for the opt-in Ubuntu harnesses. No container engine is used."""
from hashlib import sha256
import os
from pathlib import Path
import runpy
import subprocess
import sys
from zipfile import ZipFile

import pytest


TOOLS = Path(__file__).resolve().parents[1] / "isolated/classroom_vm"
QA = runpy.run_path(str(TOOLS / "x86-room.py"))
RELEASES = [38, 39, 40, 41, 44, 45, 46, 48, 49, 50]


@pytest.mark.parametrize("target", RELEASES)
def test_x86_room_accepts_only_complete_approved_layouts(target):
    top = f"Autograde-Ubuntu-Field-R10.49.{target}"
    names = ["__main__.py"] + [f"{top}/{file}" for file in (
        "README.md", "START.html", "RESULTS.html", "check-lab.py", "SHA256SUMS",
        f"amd64/{top}-amd64.zip", "amd64/README.md", "amd64/START.html",
        f"arm64/{top}-arm64.zip", "arm64/README.md", "arm64/START.html",
        "offline/standard/ubuntu-arm64.zip", "offline/standard/ubuntu-amd64.zip",
        "offline/google/ubuntu-arm64.zip", "offline/google/ubuntu-amd64.zip",
    )]
    assert QA["room_name"](names) == top
    for invalid in (names[1:], [*names[:-1], names[-2]], [*names[:-1], f"{top}/../extra"],
                    [name.replace(top, "Autograde-Ubuntu-Field-R10.49.43") for name in names],
                    [name.replace(top, "Autograde-Ubuntu-Field-R10.49.47") for name in names],
                    [name.replace(top, "Autograde-Ubuntu-Field-R10.49.51") for name in names]):
        with pytest.raises(AssertionError):
            QA["room_name"](invalid)


@pytest.mark.parametrize("targets", [[t] for t in RELEASES] + [[], [43], [47], [51], [41, 44], [46, 48], [48, 49], [49, 50]])
def test_arm_guest_selects_report_directory_for_exact_release(tmp_path, targets):
    script = (TOOLS / "ag-trial").read_text(encoding="utf-8")
    code = script.partition("release=$(python3.12 -ISB - <<'PY'\n")[2].partition("\nPY\n)")[0]
    assert code and 'autograde-test-"$release"-"$edition"-*' in script
    with ZipFile(tmp_path / "room.zip", mode="w") as archive:
        archive.writestr("__main__.py", "raise RuntimeError('unexpected execution')")
        for target in targets:
            archive.writestr(f"Autograde-Ubuntu-Field-R10.49.{target}/README.md", "")
    result = subprocess.run([sys.executable, "-ISB", "-c", code], cwd=tmp_path,
                            capture_output=True, text=True, timeout=10)
    if len(targets) == 1 and targets[0] in RELEASES:
        assert result.returncode == 0 and result.stdout.strip() == str(targets[0])
    else:
        assert result.returncode and "ValueError" in result.stderr


@pytest.mark.parametrize("name", ["room.zip", "check-lab.py"])
@pytest.mark.parametrize("target", [40, 44, 45, 46, 48, 49, 50])
@pytest.mark.parametrize("edition,wheels,label", [("standard", 17, "표준판"), ("google", 25, "Google 연동판")])
def test_x86_harness_requires_verification_before_refusal(tmp_path, monkeypatch, name, target, edition, wheels, label):
    exercise = QA["exercise"]
    entry = tmp_path / name
    events = []
    version = f"R10.49.{target}"
    checked = f"Ubuntu 24.04 · amd64 · {version} · {label}\n파일 확인 완료 · Python {wheels}개 · npm 68개\n"
    denied = (f"모의 학생 20명 · 채점 작업자 4개 · 결과 폴더 {tmp_path}/autograde-test-{target}-{edition}-test\n"
              "컨테이너 밖의 Ubuntu 시험 장비에서 실행하세요.")

    def invoke(path, *args, rejected=False):
        assert path == entry
        events.append((args, rejected))
        if rejected:
            return refused
        return checked + "아직 서버와 채점기를 실행하지 않았습니다."

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setitem(exercise.__globals__, "invoke", invoke)
    monkeypatch.setitem(exercise.__globals__, "clean", lambda: events.append("cleanup"))
    refused = checked + denied
    exercise(entry, edition, wheels, version)
    assert events == [
        (("--edition", edition), False), "cleanup",
        (("--edition", edition, "--rehearse", "--workers", "4"), True), "cleanup",
    ]
    for refused in (denied, checked + denied.replace(f"test-{target}-", "test-39-"), checked + "other failure"):
        with pytest.raises(AssertionError):
            exercise(entry, edition, wheels, version)


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="regular POSIX account required")
def test_host_rejects_untrusted_media_and_remote_engine(tmp_path):
    archive = tmp_path / "trial.zip"
    archive.write_bytes(b"test")
    env = {"PATH": "/usr/bin:/bin", "DOCKER_HOST": "tcp://invalid.invalid:2375"}
    for pin, error in (("0" * 64, "SHA-256 mismatch"), (sha256(b"test").hexdigest(), "local Docker Unix socket")):
        result = subprocess.run(["bash", TOOLS / "check-x86.sh", archive, pin], env=env,
                                capture_output=True, text=True, timeout=10)
        assert result.returncode == 1 and error in result.stderr


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="regular POSIX account required")
def test_explicit_offline_runtime_cannot_fall_back_to_package_install(tmp_path):
    archive, runtime, alias = [tmp_path / name for name in ("room.zip", "runtime.tar", "alias")]
    archive.write_bytes(b"classroom")
    runtime.write_bytes(b"substitute")
    alias.symlink_to(runtime)
    pin = sha256(archive.read_bytes()).hexdigest()
    env = {"PATH": "/usr/bin:/bin", "DOCKER_HOST": "tcp://invalid.invalid:2375"}
    for path, error in ((runtime, "CPython tar SHA-256 mismatch"), (alias, "regular CPython tar"),
                        (tmp_path / "missing", "regular CPython tar")):
        result = subprocess.run(["bash", TOOLS / "check-x86.sh", archive, pin, path],
                                env=env, capture_output=True, text=True, timeout=10)
        assert result.returncode == 1 and error in result.stderr


def test_offline_runtime_digest_matches_the_amd64_backup_checker():
    checker = runpy.run_path(str(TOOLS.parent / "check_quiz_vendor_ubuntu.py"))
    text = (TOOLS / "check-x86.sh").read_text(encoding="utf-8")
    assert "runtime_sha=" + checker["PINS"]["runtime.tar"] + "\n" in text
