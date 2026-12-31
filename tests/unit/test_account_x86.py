"""Negative controls for the .55 through .59 emulated x86 QA media and receipts. No VM or Docker required."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

import pytest

from test_x86_fixtures import report_disk

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("POSIX VM host", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
saved = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    import account_x86 as trial
finally:
    sys.path[:] = saved

MODES = ("install", "update")


@pytest.fixture(params=(55, 56, 57, 58, 59))
def release(request):
    return request.param


def sample(mode, ed, release):
    folder = {58: f"ops-linux58/{mode}", 59: f"refresh-linux59/{mode}"}.get(release, f"portal{release}/ubuntu-{mode}")
    src = ROOT / f"docs/testing/assets/{folder}/{ed}.json"
    return json.loads(src.read_bytes())


@pytest.mark.parametrize("mode", MODES)
def test_guest_uses_amd64_and_only_scopes_tcg_waits_to_check_process(mode, release):
    source = trial.guest(mode, release)
    assert f"base=Autograde-Server-R10.49.{release}".encode() in source
    assert {55: b"check_account_release.py", 56: b"check_start_release.py", 57: b"check_seat_release.py",
            58: b"check_operations_release.py", 59: b"check_mac_refresh_release.py"}[release] in source
    subprocess.run(["bash", "-n"], input=source, check=True)
    lines = source.decode().splitlines()
    assert not any(x in source for x in (b"arm64", b"aarch64", b"@MODE@"))
    assert b"linux/amd64" in source and b"== x86_64" in source and b"ubuntu-amd64.zip" in source
    assert b'ls /sys/class/net)" == lo' in source and b"docker ps -aq" in source
    commands = [line.strip() for line in lines if "AG_QA_X86_TCG" in line]
    assert len(commands) == 1
    assert commands[0].startswith(f'AG_QA_X86_TCG=1 checks/bin/python -IB "$exercise" {mode} --media')
    assert lines.index("echo '" + trial.ARCH_CHECK + "'") < lines.index("for edition in standard google; do")


def test_guest_mode_fails_closed():
    with pytest.raises(ValueError):
        trial.guest("unexpected")


def test_staging_binds_every_byte_and_argument_order(monkeypatch):
    entries = [("amd64.zip", b"field"), ("fast_update_trial", b"fixture")]
    pins = {name: sha256(raw).hexdigest() for name, raw in entries}
    listing = trial.run.sums(pins)
    monkeypatch.setitem(trial.INPUTS, "install", sha256(listing).hexdigest())
    monkeypatch.setattr(trial, "inventory", lambda media, mode, release: iter(entries))
    out = BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        assert trial.manifest(None, "install", tar) == listing
    with tarfile.open(fileobj=BytesIO(out.getvalue())) as tar:
        assert tar.getnames() == [*pins, "SHA256SUMS"]
        for name, data in [*entries, ("SHA256SUMS", listing)]:
            assert tar.getmember(name).mode == 0o600 and tar.extractfile(name).read() == data
    entries.reverse()
    with pytest.raises(ValueError):
        trial.manifest(None, "install")
    entries.reverse()
    entries[1] = "fast_update_trial", b"changed"
    with pytest.raises(ValueError):
        trial.manifest(None, "install")


@pytest.mark.parametrize("invalid", ["amd64.zip", "../other", "/private", "SHA256SUMS"])
def test_duplicate_and_unsafe_entries_cannot_be_staged(monkeypatch, invalid):
    monkeypatch.setattr(trial, "inventory", lambda *_: [("amd64.zip", b"field"), (invalid, b"bad")])
    with pytest.raises(ValueError, match="input name"):
        trial.manifest(None, "install")


@pytest.mark.parametrize("mode", MODES)
def test_reviewed_x86_media_when_available(mode, release):
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Supply offline release media for the complete manifest test")
    directory = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    case, hashes = trial.suite(release)
    listing = trial.manifest(directory, mode, release=release)
    pins = trial.base._sums(listing)
    assert sha256(listing).hexdigest() == hashes[mode]
    assert len(pins) == (53 if mode == "install" else 57) + 2 * (release - 55)
    assert pins["amd64.zip"] == trial.x86.FIELD_ARCHIVE and pins["deps.zip"] == trial.x86.FIELD_DEPS
    assert pins["fast_update_trial"] == sha256(trial.guest(mode, release)).hexdigest()
    media = {}
    for spec in ((case.current,) if mode == "install" else (case.prior, case.current)):
        folder = "Autograde-Server-" + spec.VERSION
        for edition in ("standard", "google"):
            name = f"{folder}-{edition}-ubuntu-amd64.zip"
            media[f"media/{folder}/{name}"] = spec.DELIVERIES[name]
    if mode == "update":
        spec = case.current
        media[f"media/Autograde-Portal-Update-{spec.VERSION}/{spec.UPDATE}"] = spec.DELIVERIES[spec.UPDATE]
    assert {k: v for k, v in pins.items() if k.startswith("media/")} == media


def fixture_record(mode, ed, release):
    # Synthetic negative controls only. Start from the published ARM report so
    # an accidental change to the x86 verifier cannot weaken both sides.
    case, _ = trial.suite(release)
    report = sample(mode, ed, release)
    name = f"Autograde-Compact-{ed}-ubuntu-amd64.zip"
    old = trial.base._compact(case.prior)[name]
    new = trial.base._compact(case.current)[name]
    pin = trial.x86.GRADER
    report.update(target="ubuntu-amd64", tcg=True,
                  grader=f"docker.io/library/autograde-kit-python-312-{pin[:16]}@sha256:{pin}")
    if mode == "install":
        report["kit_sha256"] = new
    else:
        report["offline_sha256"] = old
        status = report["operator_status"]
        status["upgraded"].update(kit_sha256=new, rejected_kit_sha256=old)
        status["rolled_back"]["kit_sha256"] = old
    return report


@contextmanager
def fixture_home(tmp_path, monkeypatch, mode, release, change=None):
    home = tmp_path.resolve() / "mock"
    home.mkdir(mode=0o700)
    listing = trial.run.sums({"amd64.zip": trial.x86.FIELD_ARCHIVE})
    monkeypatch.setitem(trial.suite(release)[1], mode, sha256(listing).hexdigest())
    (home / "staged.sha256").write_bytes(listing)
    log = ["QEMU emulator version 8.2.2", 'PRETTY_NAME="Ubuntu 24.04.5 LTS"', "Linux 6.8.0-163-generic x86_64",
           "amd64.zip: OK", "v26.15.1", "Python 3.12.3", "Docker version 29.1.3", trial.ARCH_CHECK]
    payloads = []
    for ed in ("standard", "google"):
        report = fixture_record(mode, ed, release)
        if change and ed == "google":
            change(report)
        payload = json.dumps(report).encode()
        payloads.append(payload)
        log.extend(["START " + ed, sha256(payload).hexdigest() + "  " + ed + ".json", "CLEAN " + ed])
    log.extend(["FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine",
                "[ 2450.00] reboot: Power down"])
    (home / "guest.log").write_bytes(("\r\n".join(log) + "\r\n").encode())
    with report_disk(home, payloads):
        yield home, listing


@pytest.mark.parametrize("mode", MODES)
def test_pair_reports_only_emulation(tmp_path, monkeypatch, mode, release):
    with fixture_home(tmp_path, monkeypatch, mode, release) as (home, listing):
        result = trial.collect(home, mode, listing, release=release)
        summary = json.loads(result["verified.json"])
        assert summary["release"] == f"R10.49.{release}"
        with pytest.raises(ValueError, match="VM inputs changed"):
            trial.collect(home, mode, listing, release=56 if release == 55 else 55)
        assert summary["tcg"] is summary["virtual_machine"] is True
        assert not any(summary[k] for k in ("native_hardware", "production_approved", "external_google_account_tested",
                                           "browser_tested"))
        assert summary["grader_sha256"] == trial.x86.GRADER
        assert summary["target"] == "ubuntu-amd64"
        assert summary["receipts"] == {name: sha256(result[name]).hexdigest()
                                       for name in ("standard.json", "google.json")}
        with pytest.raises(ValueError):
            trial.suite(release)[0].collect(home, mode, listing)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize(("path", "value"), [
    (["target"], "ubuntu-arm64"),
    (["grader"], "wrong"),
    (["tcg"], 1),
    (["previous_best"], 60),
    (["production_approved"], True),
    (["external_google_account_tested"], True),
    (["account_checks", "admin", "grant_from_backup"], False),
    (["account_checks", "faculty_history_denied"], 200),
    (["account_checks", "starts", 0, "cookie", "strict"], False),
    (["account_checks", "starts", 1, "installed_sources_matched"], False),
    (["routes", 1, "https", "instructor_login"], False),
    (["unexpected"], "private"),
])
def test_changed_report_rejected_even_with_new_log_digest(tmp_path, monkeypatch, mode, path, value, release):
    def mutate(report):
        obj = report
        for key in path[:-1]:
            obj = obj[key]
        obj[path[-1]] = value

    with fixture_home(tmp_path, monkeypatch, mode, release, mutate) as (home, listing):
        with pytest.raises(ValueError, match="google.json"):
            trial.collect(home, mode, listing, release=release)


@pytest.mark.parametrize(("mode", "path"), [
    ("install", ["kit_sha256"]), ("update", ["offline_sha256"]),
    ("update", ["operator_status", "upgraded", "kit_sha256"]),
    ("update", ["operator_status", "upgraded", "rejected_kit_sha256"]),
    ("update", ["operator_status", "rolled_back", "kit_sha256"]),
])
def test_arm_kit_never_accepted_as_amd64(tmp_path, monkeypatch, mode, path, release):
    def mutate(report):
        src = sample(mode, "google", release)
        for key in path[:-1]:
            src, report = src[key], report[key]
        report[path[-1]] = src[path[-1]]

    with fixture_home(tmp_path, monkeypatch, mode, release, mutate) as (home, listing):
        with pytest.raises(ValueError, match="google.json"):
            trial.collect(home, mode, listing, release=release)


@pytest.mark.parametrize(("name", "before", "after"), [
    ("guest.log", b"QEMU emulator", b"wrong"),
    ("guest.log", b"x86_64", b"aarch64"),
    ("guest.log", b"local engine", b"remote"),
    ("guest.log", b"START google", b"START standard"),
    ("guest.log", b"CLEAN google", b"DIRTY google"),
    ("guest.log", b"amd64.zip: OK", b"amd64.zip: FAILED"),
    ("guest.log", b"trial result 0", b"trial result 1"),
    ("guest.log", b"\r\n0\r\n", b"\r\n1\r\n"),
    ("guest.log", b"Power down", b"hang"),
    ("staged.sha256", b"amd64.zip", b"other.zip"),
    ("report.raw", b"1798312299\n", b"1798312299\x00"),
    ("report.raw", b"\x00" * 32, b"A" * 32),
])
def test_reject_incomplete_or_mixed_evidence(tmp_path, monkeypatch, name, before, after, release):
    with fixture_home(tmp_path, monkeypatch, "install", release) as (home, listing):
        path = home / name
        raw = path.read_bytes()
        assert before in raw
        path.write_bytes(raw.replace(before, after, 1))
        with pytest.raises(ValueError):
            trial.collect(home, "install", listing, release=release)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("value", [True, 0, 2])
def test_56_counts_subscribers_once_after_restore(tmp_path, monkeypatch, mode, value):
    def count(report):
        report["course_start"]["after_restore_or_upgrade"] = value

    with fixture_home(tmp_path, monkeypatch, mode, 56, count) as (home, listing):
        with pytest.raises(ValueError, match="google.json"):
            trial.collect(home, mode, listing, release=56)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize(("field", "value"), [
    ("stale_session", 200), ("nonrenewing_reads", 1), ("installed_guard_matched", False),
    ("anonymous_status", 200), ("browser", True), ("renewal_csrf_required", False),
])
def test_57_changed_fallback_protection_rejected(tmp_path, monkeypatch, mode, field, value):
    def wrong_protection(report):
        report["faculty_seat"][field] = value

    with fixture_home(tmp_path, monkeypatch, mode, 57, wrong_protection) as (home, listing):
        with pytest.raises(ValueError, match="google.json"):
            trial.collect(home, mode, listing, release=57)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize(("field", "value"), [
    ("logged_out", 200), ("teacher", 200), ("administrator", 404), ("anonymous", 200),
    ("nonrenewing", False), ("session_scope", False), ("student_navigation", False), ("student_scores", [60, 60]),
])
@pytest.mark.parametrize("number", [58, 59])
def test_changed_board_or_student_view_rejected(tmp_path, monkeypatch, mode, field, value, number):
    def mutate(report):
        report["operations_board"][field] = value

    with fixture_home(tmp_path, monkeypatch, mode, number, mutate) as (home, listing):
        with pytest.raises(ValueError, match="google.json"):
            trial.collect(home, mode, listing, release=number)


def test_refresh_fixture_requires_correct_architecture_and_rejects_modified_source(monkeypatch):
    path = "tests/isolated/check_mac_refresh_release.py"
    arm = dict(trial.accounts.qa_sources(59, arm64=True))
    x86 = dict(trial.accounts.qa_sources(59))
    assert arm.keys() == x86.keys() and {key for key in arm if x86[key] != arm[key]} == {path}
    assert b"assert target == 'ubuntu-amd64' and upgrade.tcg_guest()" in x86[path]
    assert b"assert mac or target == 'ubuntu-arm64'" in arm[path]
    read = trial.accounts._read
    for filename in ("deploy.py", "build_python_acceptance.py", "check_mac_refresh_release.py"):
        def changed(source, limit):
            return read(source, limit) + (b"\n" if source.name == filename else b"")
        monkeypatch.setattr(trial.accounts, "_read", changed)
        with pytest.raises(ValueError):
            dict(trial.accounts.qa_sources(59))


def test_59_rollback_requires_original_score_controls(tmp_path, monkeypatch):
    def mutate(report):
        report["course_start"]["old_score_controls_restored"] = False
    with fixture_home(tmp_path, monkeypatch, "update", 59, mutate) as (home, listing):
        with pytest.raises(ValueError, match="google.json"):
            trial.collect(home, "update", listing, release=59)


@pytest.mark.parametrize("value", [None, "56", 54, 56.0, 60, True])
def test_unsupported_x86_version_fails_closed(value):
    with pytest.raises(ValueError):
        trial.guest("install", value)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("number", [56, 57, 58, 59])
def test_check_inputs_returns_no_vm_verdict(mode, tmp_path, number):
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Requires original release media")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    command = [sys.executable, "-ISB", str(Path(trial.__file__).resolve()), mode,
               "--release", str(number), "--media", str(media), "--check-inputs"]
    output = subprocess.check_output(command, cwd=tmp_path, timeout=40)
    assert json.loads(output) == dict(mode=mode, release=f"R10.49.{number}", stage="inputs",
                                     count=(55 if mode == "install" else 59) + 2 * (number - 56),
                                     target="ubuntu-amd64", inputs_sha256=trial.suite(number)[1][mode],
                                     guest_started=False, production_approved=False)
    assert list(tmp_path.iterdir()) == []
