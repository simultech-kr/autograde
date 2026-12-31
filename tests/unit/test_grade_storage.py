"""Synthetic host files only. No class, Docker connection or real build tree is required."""
import json
import os
import stat

import pytest

if os.name != "posix":
    pytest.skip("POSIX QA inventory", allow_module_level=True)

from scripts.maintenance import grade_storage as storage


WORK = "work-" + "b" * 16
PREP = "pair/prep/base/autograde-classroom.Abc123"
ARM = "pair/standard/" + WORK + "/guest"
AMD = "x86/google/" + WORK
PROOF = {"passed": True, "production_approved": False}


@pytest.fixture
def run(tmp_path):
    path = tmp_path / "build/grade731"
    path.mkdir(parents=True)
    return path


def create(base, name, content="sample"):
    file = base / name
    file.parent.mkdir(exist_ok=True, parents=True)
    file.write_text(content if isinstance(content, str) else json.dumps(content))
    return file


def test_separate_prepared_guest_and_container_inputs(tmp_path, run):
    before = storage.seat.inventory(tmp_path)
    assert not before["total"]
    seat = create(run.parent / "seat204", "guest4/root.img")
    prep = [create(run / PREP, name) for name in ("root.img", "Image", "initrd", "boot")]
    arm = [create(run / ARM, name) for name in ("root.img", "node.tgz", "input.tar", "guest.log", "report.raw")]
    amd = [create(run / AMD, name) for name in ("input.tar", "node.tgz", "report.raw", "guest.log",
                                                  "assemble", "ag-init", "ag-trial")]
    with arm[0].open("ab") as sparse:
        sparse.truncate(8 << 20)
    original = storage.seat.inventory(tmp_path)
    assert original["total"] == 1
    counts = storage.inventory(tmp_path)
    assert original == storage.seat.inventory(tmp_path)
    for key, files in (("seat", [seat]), ("arm64_prep", prep), ("arm64", arm), ("amd64", amd),
                       ("grade", prep + arm + amd), ("total", [seat] + prep + arm + amd)):
        assert counts[key] == len(files)
        assert counts[key + "_logical"] == sum(p.stat().st_size for p in files)
        assert counts[key + "_allocated"] == sum(p.stat().st_blocks * 512 for p in files)
    assert counts["other"] + counts["prepared"] == counts["total"]
    assert not counts["incomplete"]


def test_only_reviewed_filenames_and_layouts(tmp_path, run):
    for folder, name in (
        (AMD, "root.img"), (AMD + "/guest", "guest.log"), ("x86/prep/base/autograde-classroom.Abc123", "boot"),
        (ARM, "source.c"), (ARM, "credentials.json"), (ARM.removesuffix("/guest"), "input.tar"),
        (ARM + "/unknown", "node.tgz"), (ARM.replace("standard", "extra"), "root.img"),
        (ARM.replace(WORK, "work-xyz"), "root.img"), (PREP + "X", "initrd"),
        (PREP, "report.raw"), (PREP, "export.zip"), ("", "verified.json"),
    ):
        create(run / folder, name)
    create(run.parent / "grade731-copy" / ARM, "root.img")
    create(run.parent / "grade" / AMD, "node.tgz")
    assert not storage.inventory(tmp_path)["total"]


def test_reuse_current_and_pending_receipts(tmp_path, run):
    create(run / ARM, "root.img")
    create(run / ARM, "guest.log")
    create(run / AMD, "input.tar")
    marker = dict(scratch=WORK, fingerprint="0" * 64)
    current, old = run / "pair/standard", run / "x86/google"
    create(current, "verified.json", PROOF)
    create(current, "waiting.json", dict(marker, schema="busy-success-v1"))
    create(old, "verified.json", PROOF)
    create(old, "summary.json", dict(PROOF, scratch_removed=True))
    key = WORK.split("-")[1]
    create(old, f"pending-{key}.json", dict(marker, schema="busy-retry-v1"))
    create(old, f"failed-{key}.json", dict(marker, schema="web-retry-v1", retry_key="c" * 64))
    stats = storage.inventory(tmp_path)
    assert stats["total"] == 3 and stats["passed"] == 2 and stats["removed"] == 1
    assert stats["waiting"] == 2 and stats["pending"] == 1
    assert stats["waiting_tickets"] == stats["pending_tickets"] == 1
    assert not stats["incomplete"]


def test_bad_receipt_cannot_suppress_artifact_or_supply_path(tmp_path, run):
    create(run / ARM, "root.img")
    create(run / "pair/standard", "waiting.json", '{"scratch":"other", "scratch":"../../elsewhere"}')
    stats = storage.inventory(tmp_path)
    assert stats["total"] == stats["other"] == 1 and stats["incomplete"]
    assert not stats["waiting"]


def test_invalid_directories_and_non_regular_files_are_never_counted(tmp_path, run):
    target = create(tmp_path, "outside/private")
    for path in (run / ARM / "guest.log", run / PREP / "Image", run / AMD / "node.tgz"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target)
    os.link(target, run / ARM / "root.img")
    os.mkfifo(run / AMD / "input.tar")
    create(tmp_path / "outside" / WORK / "guest", "root.img")
    (run / "pair/google").symlink_to(target.parent, target_is_directory=True)
    (run.parent / "grade888").symlink_to(run, target_is_directory=True)
    create(run / AMD, "report.raw")
    stats = storage.inventory(tmp_path)
    assert stats["total"] == stats["amd64"] == 1 and stats["incomplete"] >= 7
    assert not stats["arm64"] and not stats["arm64_prep"]


def test_directory_replacement_reports_incomplete_without_reading_it(tmp_path, run, monkeypatch):
    create(run / ARM, "root.img")
    original = os.path.samestat

    def replaced(left, right):
        if left.st_ino == (run / ARM).stat().st_ino:
            return False
        return original(left, right)

    monkeypatch.setattr(os.path, "samestat", replaced)
    result = storage.inventory(tmp_path)
    assert not result["total"] and result["incomplete"]


def test_read_only_cli_never_opens_artifacts_or_discloses_values(tmp_path, run, monkeypatch, capsys):
    create(run / AMD, "guest.log", "PRIVATE_LOG")
    create(run / ARM, "root.img", "PRIVATE_DISK")
    create(run / PREP, "boot", "PRIVATE_BOOT")
    original = os.open

    def observing(name, flags, *args, **kwargs):
        assert not flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)
        fd = original(name, flags, *args, **kwargs)
        assert stat.S_ISDIR(os.fstat(fd).st_mode)
        return fd

    before = {p: storage.seat._stamp(p.stat()) for p in run.rglob("*")}
    monkeypatch.setattr(os, "open", observing)
    storage.main([], root=tmp_path)
    text = capsys.readouterr().out
    assert "합계 3개" in text and "준비 파일" in text and "AMD64 컨테이너" in text
    assert "PRIVATE" not in text and str(tmp_path) not in text
    assert {p: storage.seat._stamp(p.stat()) for p in run.rglob("*")} == before
    with pytest.raises(SystemExit):
        storage.main(["--apply"], root=tmp_path)
