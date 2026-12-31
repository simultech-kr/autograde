"""Keep the Ubuntu .45 runtime, report and two-seat workflow bound to the same server."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import runpy
from zipfile import ZipFile

import pytest

from scripts import build_quiz_recovery_institution as installers
from scripts import build_quiz_room as old, build_recovery_room as current
from scripts import build_publication_room as delivery, field_briefing
from scripts.classroom_recovery_policy import RECOVERY

helpers = runpy.run_path(str(Path(__file__).with_name("test_transfer_field_briefing.py")))
sample, policy, payload = helpers["sample"], helpers["check_policy"], helpers["payload"]
HERE = Path(current.__file__).parent


@pytest.mark.parametrize("pin,prior", [
    (None, "8b0a2850c9f5566820cfb86bcca6815c836353bc11b33f573469a3ebd3596cce"),
    (current.PRIOR, "3dbd4bed8e58c94db62c37c15c686e34663952548f908786e614a464ad2b1d78"),
])
def test_same_build_for_measurement_and_backup_checklist(pin, prior):
    assert sha256(delivery.operator_page(release=old.RELEASE, direct_hash=pin)).hexdigest() == prior
    assert current.RELEASE.prior_name == old.NAME and current.RELEASE.prior_kits == old.KITS
    page = delivery.operator_page(release=current.RELEASE, direct_hash="d" * 64 if pin else None)
    policy(page)
    assert current.VERSION == "R10.49.45" and old.VERSION.encode() not in page
    for word in ["표준판", "최신 100점, 이전 최고 60점", "로그아웃", "미제출",
                 "임시 서버와 모의 계정이 삭제", "BACKUP.html", "CHECK.html", "파기 이력만", "빈 시험 서버",
                 *RECOVERY.values(), "production_approved: false"]:
        assert word.encode() in page
    assert b"localStorage" not in page and b"sessionStorage" not in page
    assert not any(value.encode() in page for value in field_briefing.servers(44).values())
    guide = current.RELEASE.guide("room")
    assert b"R10.49.45" in guide and b"R10.49.44" not in guide
    assert b"BACKUP.html" in guide and b"CHECK.html" in guide


@pytest.mark.parametrize("arch", ["arm64", "amd64"])
def test_correct_archive_for_both_invocations_and_each_cpu(arch):
    field = delivery.field
    assert field.RELEASES[45] == field_briefing.servers(45) == RECOVERY == installers.ARCHIVES
    for direct in [True, False]:
        script = delivery.command(direct=direct, release=current.RELEASE)
        assert current.KITS[arch].encode() in script and old.KITS[arch].encode() not in script
        assert b"autograde-test-45-" in script
    with ZipFile(BytesIO(field.preparation(45, arch=arch))) as pyz:
        for entry in ["classroom.py", "__main__.py"]:
            raw = pyz.read(entry)
            assert field.pack._literal(raw, "SERVERS") == RECOVERY
            assert field.pack._literal(raw, "RUNNER") == delivery.RUNNER
        page = pyz.read("START.html")
    policy(page)
    config = payload(page, "config")
    assert config["servers"] == RECOVERY
    assert config["transfers"] == delivery.room.BUNDLES[arch]
    assert config["ubuntu_bundle"] == f"ubuntu-{arch}.zip"
    assert payload(page, "examples") == [] and b'id="field-open"' not in page


def test_separate_measured_local_and_bootstrap_screens(tmp_path):
    start = current.measurement_page([])
    assert payload(start, "examples") == [] and payload(start, "config")["servers"] == RECOVERY
    assert old.VERSION.encode() not in start
    with pytest.raises(ValueError, match="승인"):
        current.measurement_page([HERE / "distribution_inputs/classroom-4944/workers4"])
    for options in ({}, {"bootstrap": True, "records": [tmp_path]}):
        with pytest.raises(ValueError, match="--bootstrap"):
            current.handoff(tmp_path, tmp_path, tmp_path / "invalid", **options)
    assert not (tmp_path / "invalid").exists()


@pytest.mark.parametrize("failure", ["prior", "wrong_pool", "wrong_cpu", "mixed", "duplicate", "truncated", "missing", None])
def test_pair_cannot_silently_use_another_release(tmp_path, monkeypatch, failure):
    folders = [tmp_path.resolve() / n for n in ("four", "eight")]
    for folder, pool in zip(folders, (4, 8), strict=True):
        signatures = []
        for edition in ("standard", "google"):
            problem = failure if pool == 8 and edition == "google" else None
            row = sample("standard" if problem == "mixed" else edition, 4 if problem == "wrong_pool" else pool,
                         target=44 if problem == "prior" else 45, arch="amd64" if problem == "wrong_cpu" else "arm64")
            raw = json.dumps(row).encode()
            signatures.append(sha256(raw).hexdigest())
            file = folder / edition / "report.json"
            file.parent.mkdir(parents=True)
            file.write_bytes(raw[:-1] if problem == "truncated" else raw)
        monkeypatch.setitem(current.MEASUREMENTS, tuple(signatures), pool)
    if failure:
        with pytest.raises(ValueError):
            current.measurement_page({"duplicate": folders * 2, "missing": folders[:1]}.get(failure, folders))
        return
    page = current.measurement_page(folders)
    policy(page)
    assert len(payload(page, "examples")) == 4
    assert b'href="START.html#field"' in page and b'id="observations"' not in page
    assert all(value.encode() in page for value in RECOVERY.values())


def test_published_samples_are_four_complete_20_seat_runs():
    folders = [HERE / f"distribution_inputs/classroom-4945/workers{pool}" for pool in (4, 8)]
    assert len(current.MEASUREMENTS) == 2
    for folder, pool in zip(folders, (4, 8), strict=True):
        signatures = []
        for edition in ("standard", "google"):
            raw = (folder / edition / "report.json").read_bytes()
            signatures.append(sha256(raw).hexdigest())
            report = json.loads(raw)
            assert field_briefing.identity(report, target=45) == (edition, "aarch64", pool)
            assert report["kit_sha256"] == RECOVERY[edition]
            assert report["passed"] and report["synthetic"] and not report["production_approved"]
            run = report["runs"][0]
            assert all(run["checks"].values())
            capacity = run["web_capacity"]
            assert capacity["students"] == capacity["previous_verified"] == 20
            assert capacity["web_submissions"] == capacity["portal_results"] == 40
            assert capacity["improved"] == capacity["regressed"] == 10
        assert current.MEASUREMENTS[tuple(signatures)] == pool
    assert len(payload(current.measurement_page(folders), "examples")) == 4
