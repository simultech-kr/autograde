"""A second virtual server is only allowed after a verified first trial and cleanup."""
import os
from pathlib import Path
import sys
import pytest

fcntl = pytest.importorskip("fcntl")
previous = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import check_board_pair as board
finally:
    sys.path[:] = previous


@pytest.fixture
def request_pair(tmp_path, monkeypatch):
    calls = []
    output = tmp_path / "runs"
    for name in ("media", "builder"):
        (tmp_path / name).mkdir()
    (tmp_path / "node").touch()

    def fake(media, edition, folder, work=None, node=None, *, verify=False):
        calls.append((edition, verify))
        if verify:
            if set(p.name for p in folder.iterdir()) != {"ok"} or (folder / "ok").read_text() != edition:
                raise ValueError("unclean")
            return
        folder.mkdir(mode=0o700)
        (folder / "ok").write_text(edition)

    def run(verify=False):
        options = {} if verify else dict(work=tmp_path / "builder", node=tmp_path / "node")
        board.pair(tmp_path / "media", output, verify=verify, **options)

    monkeypatch.setattr(board, "execute", fake)
    return output, calls, run


def test_repeated_run_is_read_only(request_pair):
    output, calls, run = request_pair
    run()
    assert calls == [("standard", False), ("standard", True), ("google", False), ("google", True)]
    for verify in (True, False):
        calls.clear()
        run(verify=verify)
        assert calls == [("standard", True), ("google", True)]


def test_resume_only_unstarted_edition(request_pair):
    output, calls, run = request_pair
    first = output / "standard"
    output.mkdir(mode=0o700)
    first.mkdir()
    (first / "ok").write_text("standard")
    with pytest.raises(ValueError):
        run(verify=True)
    assert not calls
    run()
    assert calls == [("standard", True), ("google", False), ("google", True)]


@pytest.mark.parametrize("problem", ["tamper", "busy", "partial", "extra", "orphan", "link", "alias", "access", "lock"])
def test_unusable_or_occupied_previous_run_never_starts_another_guest(request_pair, problem):
    output, calls, run = request_pair
    output.mkdir(mode=0o700)
    first = output / ("google" if problem == "orphan" else "standard")
    first.mkdir()
    marker = first / "ok"
    marker.write_text("standard")
    if problem == "tamper":
        marker.write_text("google")
    elif problem == "busy":
        (first / "work").touch()
    elif problem == "partial":
        marker.unlink()
    elif problem == "extra":
        (output / "notes").touch()
    elif problem in ("link", "alias"):
        path = first if problem == "link" else output
        path.rename(output.parent / "external")
        path.symlink_to(output.parent / "external")
    elif problem == "access":
        output.chmod(0o755)
    fd = os.open(output, os.O_RDONLY)
    try:
        if problem == "lock":
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        files = {p.name for p in output.iterdir()}
        with pytest.raises((ValueError, BlockingIOError)):
            run()
        assert all(verify for _, verify in calls)
        assert {p.name for p in output.iterdir()} == files
    finally:
        os.close(fd)


def test_failed_trial_kept(request_pair, monkeypatch):
    output, calls, run = request_pair

    def fail(media, edition, folder, work, node):
        folder.mkdir()
        (folder / "diagnostic").write_text(edition)
        raise RuntimeError("guest")

    monkeypatch.setattr(board, "execute", fail)
    with pytest.raises(RuntimeError, match="guest"):
        run()
    assert [p.name for p in output.iterdir()] == ["standard"]
    assert (output / "standard/diagnostic").read_text() == "standard"
