"""Verify .50 room media, the released .49 contract and the four synthetic classroom records.

The optional AUTOGRADE_SOURCE_TEST_KITS directory holds the local operator and Ubuntu
deliveries. Never boot a VM or access an institution server from this suite.
"""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from runpy import run_path
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import build_portal_room as room, publication_field_runner as qa
from scripts.field_briefing import identity
from scripts.portal_update import lab_release, ux_release


ROOT = Path(__file__).resolve().parents[2]
KITS = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output")).resolve()
ASSETS = ROOT / "docs/testing/assets/field50"
LAB_DIGEST = "9b163b14c93fe27461584386c8e7e2c49b37438ece88fd5acc02569b1f467f4a"
FIELD = room.issued.field
EDITIONS = ("standard", "google")


def digest(blob):
    return sha256(blob).hexdigest()


def pairs(version):
    return [ROOT / f"scripts/distribution_inputs/classroom-49{version}/workers{n}" for n in (4, 8)]


def payload(page, key):
    return json.loads(page.split(f'id="{key}">'.encode())[1].split(b"</script>")[0])


def delivered(name):
    folder = KITS / name
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not folder.exists():
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to verify the issued deliveries")
    assert folder.is_dir()
    return folder


def test_preceding_field_release_still_generates_its_reviewed_bytes():
    lab = room.LAB
    assert room.UX.prior == LAB_DIGEST
    assert room.UX.prior_name == lab.name
    assert room.UX.prior_kits == lab.kits
    assert digest(room.issued.command(direct=True, release=lab)) == (
        "c79cad4b05e7b986dc9b2c43cabecbe6714ff17cec8455c4ca17755a35deb630")
    assert digest(room.issued.command(direct=False, release=lab)) == (
        "80e19e61b5a23ff36c5b3b60b1df1359586167b58dd498d641a7996d0abeeea4")
    assert digest(lab.guide("room")) == "d609142f669768d270d1a537c964615ef16ce37f60e3b3758f158c47c594ea4a"
    assert digest(room.issued.operator_page(release=lab)) == (
        "7ea6079f39b023df265a779cbc14eb2ef7afb1f548df8db2afce410fb0a80110")
    assert digest(room.issued.operator_page(release=lab, direct_hash=LAB_DIGEST)) == (
        "4cfffdc3fdf32290f7d10abfc0a58bffa07a35dd9143ddab2086b4a9c76e50d7")
    assert digest(room.measurement_page(pairs(49), target=49)) == (
        "d9a9036d2fedfccfc37d1ccf30e3d08a6fa8071776eab729b2e555dbcc8ed476")


@pytest.mark.parametrize("cpu,machine,prior", [
    ("amd64", "x86_64", "57988ab39ff1def1557fcee0f6f9c57a4b8b6acbdba556e67b9254b807043c69"),
    ("arm64", "aarch64", "89ff3b872505b549817e146f49a9d42148ad7d2878c59ea54bcee2aac186fdcc"),
])
def test_entry_points_bind_each_cpu_to_the_new_servers_and_checker(cpu, machine, prior):
    assert digest(FIELD.preparation(49, arch=cpu)) == prior
    assert room.UX.version == ux_release.VERSION == "R10.49.50"
    assert room.UX.kits == room.UX_KITS
    assert len({*room.UX_KITS.values(), *room.LAB.kits.values()}) == 4
    assert FIELD.runner_hash(50) == qa.UX_RUNNER != FIELD.runner_hash(49)
    for direct in (True, False):
        launcher = room.issued.command(direct=direct, release=room.UX)
        assert FIELD.pack._literal(launcher, "KITS") == room.UX_KITS
        assert b"autograde-test-50-" in launcher
    with ZipFile(BytesIO(FIELD.preparation(50, arch=cpu))) as tool:
        for name in ("__main__.py", "classroom.py"):
            assert FIELD.pack._literal(tool.read(name), "RUNNER") == qa.UX_RUNNER
            assert FIELD.pack._literal(tool.read(name), "SERVERS") == ux_release.ARCHIVES
        config = payload(tool.read("START.html"), "config")
    assert config["ubuntu_arch"] == machine
    assert config["transfers"] == room.issued.room.BUNDLES[cpu]
    assert config["tool"] == qa.UX_RUNNER and config["servers"] == ux_release.ARCHIVES


# Load the two real pytest fixtures from the shipped checker. Supply a small
# in-memory class at the network boundary so the fixture must wrap and count
# the teacher review exactly once, without actually contacting a server.
PROBE = """
import sys
sys.path.insert(0, {module_path!r})
import institution_web_capacity as web

def original(*args):
    return 'feedback'

web._retained_guidance = original

def test_python_institution_from_clean_archive(request, monkeypatch):
    active = {active!r}
    for plugin in ('portal_active_results', 'portal_review_returns'):
        assert request.config.pluginmanager.hasplugin(plugin) == active
    if not active:
        assert web._visible.__module__ == web.__name__
        assert web._retained_guidance is original
        return
    import portal_active_results as timer
    import portal_review_returns as review
    assert web._visible.__module__ == timer.__name__
    assert web._retained_guidance.__module__ == review.__name__
    assert [timer.interval(state, age) for state, age in
            [('queued', 0), ('running', 59), ('running', 60)]] == [3, 1, 15]
    calls = []
    def count(teacher, trial, roster):
        calls.append((teacher, trial, len(roster)))
        return len(roster) * 2
    monkeypatch.setattr(review, 'verify_navigation', count)
    assert web._retained_guidance('teacher', None, 'trial', range(20), None) == 'feedback'
    assert calls == [('teacher', 'trial', 20)]
"""


@pytest.mark.parametrize("edition,flow", [("standard", "fresh"), ("google", "fresh"),
                                         ("standard", "ide"), ("google", "upgrade"), ("standard", "older")])
def test_only_current_web_classrooms_activate_both_packaged_plugins(tmp_path, edition, flow):
    data = qa.ux_program()
    assert digest(data) == qa.UX_RUNNER
    with ZipFile(BytesIO(data)) as archive:
        archive.extractall(tmp_path)
    source = tmp_path / "tests/isolated/test_probe.py"
    source.write_text(PROBE.format(module_path=str(ROOT / "src"), active=flow == "fresh"), encoding="utf-8")
    pin = (lab_release if flow == "older" else ux_release).ARCHIVES[edition]
    cmd = [sys.executable, "-IB", "-m", "pytest", "-q", "-p", "no:cacheprovider",
           str(source), "--candidate-sha256", pin, "--institution-workers", "4",
           "--institution-class-size" if flow == "ide" else "--institution-web-class-size", "20"]
    if flow == "upgrade":
        cmd += ["--upgrade-from-archive", str(tmp_path / "other.tar.gz")]
    proc = subprocess.run(cmd, cwd=tmp_path, timeout=30, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_bootstrap_stages_both_new_servers_and_no_example_results(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    portal = delivered("Autograde-Portal-R10.49.50")
    old, output = root / "prior.zip", root / "out"
    captures = []

    def inspect(source, server, dest, *, release, report):
        assert (source, release, dest) == (old, room.UX, output)
        assert payload(report, "examples") == []
        assert payload(report, "config")["servers"] == ux_release.ARCHIVES
        assert payload(report, "config")["tool"] == qa.UX_RUNNER
        assert {file.name: digest(file.read_bytes()) for file in server.iterdir()} == {
            name + ".tar.gz": pin for name, pin in ux_release.ARCHIVES.items()}
        captures.append(server)

    monkeypatch.setattr(room.issued, "handoff", inspect)
    room.handoff(old, portal, output, bootstrap=True, target=50)
    assert len(captures) == 1 and not captures[0].exists()


@pytest.mark.parametrize("fault", ["old", "old-google", "swap"])
def test_wrong_server_never_reaches_media_creation(tmp_path, monkeypatch, fault):
    root = tmp_path.resolve()
    output = root / "out"
    for edition in EDITIONS:
        version = "49" if fault == "old" or (fault == "old-google" and edition == "google") else "50"
        source = delivered("Autograde-Portal-R10.49." + version)
        name = "standard" if fault == "swap" else edition
        (root / f"Autograde-Portal-{edition}.zip").write_bytes((source / f"Autograde-Portal-{name}.zip").read_bytes())
    monkeypatch.setattr(room.issued, "handoff", lambda *a, **kw: pytest.fail("mixed operators reached publication"))
    with pytest.raises(ValueError):
        room.handoff(root / "prior.zip", root, output, bootstrap=True, target=50)
    assert not output.exists()


@pytest.mark.parametrize("fault", ["runner", "server", "cpu"])
def test_identity_rejects_old_checker_or_server_and_inconsistent_cpu(fault):
    data = json.loads((pairs(49)[0] / "standard/report.json").read_bytes())
    assert identity(data, target=49) == ("standard", "aarch64", 4)
    if fault != "runner":
        data["runner_sha256"] = qa.UX_RUNNER
    if fault != "server":
        data["kit_sha256"] = ux_release.ARCHIVES["standard"]
    if fault == "cpu":
        data["arch"] = "x86_64"
    with pytest.raises(ValueError):
        identity(data, target=50)


def test_operator_desk_distinguishes_the_current_visit_from_older_checklists(monkeypatch):
    # These temporary stamps exercise the build logic independently of the
    # four eventual measurements. They are never written to distribution files.
    stamps = tuple(f"2026-01-01T0{n}:00:00+00:00" for n in range(4))
    monkeypatch.setattr(room, "UX_SAMPLE_TIMES", stamps)
    for pin in (None, "7" * 64):
        page = room.issued.operator_page(release=room.UX, direct_hash=pin).decode()
        assert all(page.count(f'id="{key}"') == 1 for key in (
            "visit-nav", "visit-measurement", "visit-checklist", "visit-version", "readiness"))
        assert all(page.count(stamp) == 1 for stamp in stamps)
        assert not any(stamp in page for stamp in room.LAB_SAMPLE_TIMES)
        assert "doc.version !== 'R10.49.50'" in page and lab_release.VERSION not in page
        assert "'courseMenu'" in page and "'studentReturn'" in page
        assert "production_approved: false" in page
    for invalid in (stamps[:3], stamps[:3] + (stamps[0],), stamps[:3] + ("not-a-date",)):
        monkeypatch.setattr(room, "UX_SAMPLE_TIMES", invalid)
        with pytest.raises(ValueError):
            room.issued.operator_page(release=room.UX)


def test_wrongly_labelled_measurement_pair_fails_even_under_approved_byte_hashes(tmp_path):
    # This emulates an erroneous input manifest. Neither edition order nor
    # the worker pool can be inferred from filenames or SHA-256 alone.
    raw = [(pairs(49)[0] / ed / "report.json").read_bytes() for ed in EDITIONS]
    for folder, source in zip(EDITIONS, reversed(raw), strict=True):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "report.json").write_bytes(source)
    swapped = tuple(digest(blob) for blob in reversed(raw))
    with pytest.raises(ValueError, match="작업자"):
        room.trials._validated_pairs([tmp_path], target=49, approved={swapped: 4})
    approved = {tuple(digest(blob) for blob in raw): 8}
    with pytest.raises(ValueError, match="작업자"):
        room.trials._validated_pairs([pairs(49)[0]], target=49, approved=approved)
    with pytest.raises(ValueError):
        room.load_measurements(pairs(49), target=50)


class TestRecordedClassroom:
    """Tie the four VM result files to the operator pages and the issued ZIP."""

    def test_both_student_waves_and_feedback_are_present_in_the_comparison(self):
        page = room.measurement_page(pairs(50), target=50)
        assert page == room.measurement_page(pairs(50)[::-1], target=50)
        assert b"R10.49.50" in page and b"R10.49.49" not in page
        assert "Ubuntu 24.04 ARM64 가상 머신".encode() in page
        rows = room.load_measurements(pairs(50), target=50)
        examples = payload(page, "examples")
        assert len(examples) == len(rows) == len(set(room.UX_SAMPLE_TIMES)) == 4
        assert {r["started_utc"] for r in rows} == set(room.UX_SAMPLE_TIMES)
        assert {identity(r, target=50) for r in rows} == {
            (ed, "aarch64", workers) for ed in EDITIONS for workers in (4, 8)}
        by_start = {r["started_utc"]: r for r in examples}
        for row in rows:
            assert by_start[row["started_utc"]] == row
            assert row["passed"] and row["synthetic"] and row["production_approved"] is False
            assert row["runner_sha256"] == qa.UX_RUNNER
            trial, = row["runs"]
            assert all(trial["checks"].values()) and trial["scenario"] == "fresh"
            metrics = trial["web_capacity"]
            assert metrics["students"] == metrics["previous_verified"] == metrics["verified_logouts"] == 20
            assert metrics["web_submissions"] == metrics["portal_results"] == metrics["submissions"] == 40
            assert metrics["improved"] == metrics["regressed"] == 10
            assert metrics["guidance"]["retained"] == metrics["restore"]["verified_latest"] == 20
            assert metrics["practice_downloads"] == 20 and metrics["replays"] == 8
            assert metrics["cross_student_denials"] == 1
            assert metrics["restore"]["other_student_denied"] == metrics["restore"]["stale_denied"] == 1
            for wave in ("first", "final"):
                assert trial["phases"][wave]["submissions"] == 20
                assert trial["phases"][wave]["receipt_to_publication_seconds"] == metrics[f"{wave}_result_seconds"]
                for q in ("p95", "max"):
                    assert 0 < metrics[f"{wave}_receipt_seconds"][q] <= metrics[f"{wave}_visible_seconds"][q]

    def test_room_visit_excludes_every_published_example(self, monkeypatch):
        page = room.issued.operator_page(release=room.UX)
        assert all(page.count(stamp.encode()) == 1 for stamp in room.UX_SAMPLE_TIMES)
        for wrong in ([pairs(50)[0]] * 2, pairs(50)[:1], [pairs(49)[0], pairs(50)[1]]):
            with pytest.raises(ValueError):
                room.measurement_page(wrong, target=50)
        with pytest.raises(ValueError):
            room.measurement_page(pairs(50), target=49)
        monkeypatch.setattr(room, "UX_SAMPLE_TIMES", room.LAB_SAMPLE_TIMES)
        with pytest.raises(ValueError, match="예시 시각"):
            room.measurement_page(pairs(50), target=50)

    @pytest.mark.parametrize("workers", [4, 8])
    def test_raw_result_hashes_are_in_the_guest_exit_report(self, workers):
        lines = (ASSETS / f"ubuntu-{workers}.txt").read_text().splitlines()
        assert lines[-3:] == ["FINISHED", "[VM] trial result 0", "STOP"]
        root = ROOT / f"scripts/distribution_inputs/classroom-4950/workers{workers}"
        for ed in EDITIONS:
            data = (root / ed / "report.json").read_bytes()
            assert f"START {ed} workers={workers}" in lines
            assert f"{digest(data)}  {ed}/report.json" in lines
            assert identity(json.loads(data), target=50) == (ed, "aarch64", workers)

    def test_released_media_reproduces_the_verified_classroom_payload(self):
        evidence = json.loads((ASSETS / "matching.json").read_bytes())
        assert evidence["production_approved"] is False and evidence["version"] == room.UX.version
        assert evidence["trial_sha256"] != evidence["final_sha256"]
        changed = {Path(p).name for p in evidence["changed"]}
        assert {"RESULTS.html", "START.html", "SHA256SUMS"} <= changed
        assert changed <= {"README.md", "RESULTS.html", "START.html", "SHA256SUMS"}
        assert evidence["identical"] + len(changed) == len(evidence["members"]) == 16
        name = room.UX.name
        files = evidence["members"]
        assert files[f"{name}/START.html"] == digest(room.issued.operator_page(release=room.UX))
        assert files[f"{name}/RESULTS.html"] == digest(room.measurement_page(pairs(50), target=50))
        assert files[f"{name}/README.md"] == digest(room.UX.guide("room"))
        for cpu, expected in room.UX_KITS.items():
            assert files[f"{name}/{cpu}/{name}-{cpu}.zip"] == expected
            payloads = evidence["components"][cpu]
            assert payloads["QA3.pyz"] == qa.UX_RUNNER
            for ed in EDITIONS:
                assert payloads[f"server/{ed}.tar.gz"] == ux_release.ARCHIVES[ed]
                assert files[f"{name}/offline/{ed}/ubuntu-{cpu}.zip"] == room.issued.room.BUNDLES[cpu][ed]

    def test_final_delivery_including_the_external_operator_page(self, monkeypatch):
        # Optional local media. Validate its actual bytes, rather than using
        # a hard-coded result in place of the reviewed release evidence.
        name = room.UX.name
        folder = delivered(name)
        evidence = json.loads((ASSETS / "matching.json").read_bytes())
        monkeypatch.setattr(sys, "path", sys.path.copy())
        checker = run_path(str(ROOT / "tests/isolated/check_transfer_media.py"))
        components = {}
        addr = folder / f"{name}.zip"
        files = checker["check"](addr, evidence["final_sha256"], release=room.UX, components=components)
        assert files == evidence["members"] and components == evidence["components"]
        expected = room.issued.operator_page(release=room.UX, direct_hash=evidence["final_sha256"])
        assert (folder / "START.html").read_bytes() == expected
        assert (folder / "RESULTS.html").read_bytes() == room.measurement_page(pairs(50), target=50)
        for cpu in room.UX.kits:
            swap = {**files, f"{name}/{cpu}/{name}-{cpu}.zip": room.LAB_KITS[cpu]}
            with pytest.raises(ValueError):
                checker["compare"](swap, files, release=room.UX)
