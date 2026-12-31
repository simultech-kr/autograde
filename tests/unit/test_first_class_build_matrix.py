"""Receipts, bounded disk use, and one-time publication, without external services."""
import os
from pathlib import Path
import sys

import pytest

fcntl = pytest.importorskip("fcntl", reason="POSIX offline build trials")
from scripts import build_first_class_doctor as release

old = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import first_class_build_matrix as matrix
finally:
    sys.path[:] = old


@pytest.fixture()
def job(tmp_path, monkeypatch):
    reports = tmp_path / "proofs"
    reports.mkdir(mode=0o700)
    runs = []

    def exercise(*, edition, kind, doctor, verify=None, output=None, node=None, **kw):
        assert (kind == "http") == (doctor is None)
        raw = (edition + ":" + kind).encode()
        if verify:
            if verify.is_symlink() or verify.read_bytes() != raw:
                raise ValueError("mismatched proof")
            return
        assert node.name == ("node24" if kind == "24" else "node26")
        assert output.parent == reports and not output.exists()
        runs.append(output.name)
        output.write_bytes(raw)

    monkeypatch.setattr(matrix, "trial", exercise)
    options = dict(reports=reports, doctor=tmp_path / "check.pyz", media=tmp_path / "media")
    build = {k: tmp_path / k for k in ("work", "node24", "node26")}
    return reports, runs, options, build


def test_only_missing_cases_run_then_no_builder_needed(job):
    proofs, runs, options, build = job
    assert matrix.matrix(**options, **build) == 6
    assert len(runs) == len(set(runs)) == 6
    assert matrix.matrix(**options) == matrix.matrix(**options, **build) == 0
    absent = proofs / "google-26.json"
    absent.unlink()
    with pytest.raises(ValueError):
        matrix.matrix(**options)
    assert matrix.matrix(**options, **build) == 1
    assert len(runs) == 7 and runs[-1] == absent.name


@pytest.mark.parametrize("kind", ["link", "inconsistent", "busy", "shared", "alias", "partial", "media"])
def test_refuse_invalid_before_any_work(job, kind):
    proofs, runs, options, build = job
    with matrix.directory(proofs) as fd:
        if kind == "link":
            (proofs / "google-http.json").symlink_to("gone")
        elif kind == "inconsistent":
            (proofs / "google-http.json").write_bytes(b"stale")
        elif kind == "busy":
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        elif kind == "shared":
            proofs.chmod(0o755)
        elif kind == "alias":
            options["reports"] = proofs.parent / "alias"
            options["reports"].symlink_to(proofs)
        elif kind == "partial":
            del build["node24"]
        elif kind == "media":
            options["media"] = proofs.parent
        with pytest.raises((ValueError, BlockingIOError)):
            matrix.matrix(**options, **build)
        assert not runs


@pytest.mark.parametrize("issue", ["overwrite", "edit", "extra", "missing", "linked"])
def test_published_guide_rejects_stale_or_mixed_tools(tmp_path, monkeypatch, issue):
    media = tmp_path / "media"
    (media / ("Autograde-Portal-Review-" + release.FIRST_CLASS)).mkdir(parents=True)
    target = tmp_path / release.FOLDER
    monkeypatch.setattr(release, "build", lambda _: b"test program")
    pin = release.bundle(media, target, verify=False)
    assert release.bundle(media, target, verify=True) == pin
    tool = target / release.NAME
    if issue == "edit":
        tool.write_bytes(b"test prograM")
    elif issue == "extra":
        (target / "unreviewed").touch()
    elif issue == "missing":
        tool.unlink()
    elif issue == "linked":
        os.link(tool, tmp_path / "alias")
    with pytest.raises((OSError, ValueError)):
        release.bundle(media, target, verify=issue != "overwrite")
    if issue == "overwrite":
        assert release.bundle(media, target, verify=True) == pin
