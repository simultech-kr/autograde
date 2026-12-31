"""Exercise the packaging boundary with tiny fake inputs and real files."""
import json
from hashlib import sha256
from zipfile import ZipFile

import pytest

from scripts.ide import prepare_windows_seat as run

delivery = run.delivery
seat = run.seat
IMAGE = "sha256:" + "1" * 64


@pytest.fixture
def trial(tmp_path, monkeypatch):
    output = tmp_path / "out"
    original = tmp_path / "original"
    original.mkdir()
    source = original / "source.zip"
    source.write_bytes(b"ubuntu")
    pins = {name: sha256(name.encode()).hexdigest() for name in delivery.PINS}
    monkeypatch.setattr(delivery, "PINS", pins)
    monkeypatch.setattr(seat, "ZIP_PIN", run._hash(source))

    def build(ubuntu, package, image):
        package.mkdir()
        for key in (seat.LINUX, seat.WINDOWS):
            (package / key).write_bytes(key.encode())
        (package / "summary.json").write_text(json.dumps(dict(passed=True, scratch_removed=True)))
        (package / "verified.json").write_bytes(b"{}")

    def exercise(archive, image, profile, log, interrupted):
        assert archive.name == seat.LINUX and image == IMAGE
        log.write_text("interrupted" if interrupted else "normal")

    def collect(package, normal, interrupted, kit):
        assert normal.read_text() == "normal" and interrupted.read_text() == "interrupted"
        kit.mkdir()
        with ZipFile(kit / run.BUNDLE, "x") as z:
            for name in pins:
                z.writestr(delivery.NAME + "/" + name, name.encode())
                if name not in (seat.LINUX, seat.WINDOWS):
                    (kit / name).write_bytes(name.encode())
            z.writestr(delivery.NAME + "/SHA256SUMS", delivery.sums(pins))
        hashes = {p.name: run._hash(p) for p in kit.iterdir()}
        (kit / "SHA256SUMS").write_bytes(delivery.sums(hashes))
        monkeypatch.setattr(run, "EXPECTED", hashes[run.BUNDLE])
        return hashes

    monkeypatch.setattr(seat, "build", build)
    monkeypatch.setattr(run, "_exercise", exercise)
    monkeypatch.setattr(delivery, "collect", collect)
    return source, IMAGE, tmp_path / "qa.json", output


def test_private_package_removed_while_evidence_and_original_survive(trial):
    source, _, _, out = trial
    hashes = run.prepare(*trial)
    summary = json.loads((out / "summary.json").read_bytes())
    assert summary["files"] == hashes and summary["scratch_removed"]
    assert summary["temporary_file_bytes"] > 0 and not list(out.glob("work-*"))
    assert run._hash(out / "delivery" / run.BUNDLE) == hashes[run.BUNDLE]
    assert source.read_bytes() == b"ubuntu"
    with pytest.raises(FileExistsError):
        run.prepare(*trial)


@pytest.mark.parametrize("problem", ["cancel", "new-file", "source", "archive", "checksums", "changed"])
def test_failure_retains_private_package(trial, problem, monkeypatch):
    source, _, _, out = trial
    collect = delivery.collect

    def alter(package, normal, interrupted, kit):
        if problem == "cancel":
            raise InterruptedError
        hashes = collect(package, normal, interrupted, kit)
        target = {"new-file": package / "unknown", "changed": package / seat.WINDOWS,
                  "archive": kit / run.BUNDLE, "checksums": kit / "SHA256SUMS", "source": source}
        target[problem].write_bytes(b"edited")
        return hashes

    monkeypatch.setattr(delivery, "collect", alter)
    with pytest.raises((ValueError, InterruptedError)):
        run.prepare(*trial)
    assert next(out.glob("work-*/package")).joinpath(seat.LINUX).exists()
    assert not (out / "summary.json").exists()
