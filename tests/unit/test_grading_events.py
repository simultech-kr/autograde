"""Exercise receipt-scoped hints using private temporary installation trees only."""
import json
import os

import pytest

if os.name != "posix":
    pytest.skip("The installed supervisor uses POSIX files.", allow_module_level=True)

from autograde.platform_events import emit_operator_event
from scripts.grading_check import events


PHASES = (
    "sandbox_create_failed", "sandbox_cleanup_failed", "fixed_stdio_execution_failed",
    "fixed_stdio_protocol_error", "fixed_stdio_toolchain_unavailable",
    "fixed_stdio_input_permissions", "fixed_stdio_invalid_recipe", "sandbox_execution_failed",
)
SID = "bsub_PRIVATE-1"


def line(sid=SID, phase="sandbox_create_failed", **fields):
    record = dict(component="worker", level="error", event="bundle_" + phase, submission_id=sid)
    return json.dumps({**record, **fields}).encode() + b"\n"


@pytest.fixture
def log(tmp_path):
    root = tmp_path.resolve() / "server"
    root.mkdir(mode=0o700)
    (root / "logs").mkdir(mode=0o700)
    path = root / "logs/portal.log"
    path.touch(mode=0o600)
    return path


def check(root, ids, status, **expected):
    before = ids.copy()
    label, counts = events.hints(root, ids)
    assert label == status and before == ids
    assert counts == {key: expected.get(key, 0) for key in (*PHASES, "unknown", "ambiguous")}
    assert all(type(n) is int and n >= 0 for n in counts.values())
    assert sum(counts.values()) == len(ids)


def test_empty_does_not_inspect_filesystem(tmp_path, monkeypatch):
    monkeypatch.setattr(events, "_snapshot", lambda root: pytest.fail("unexpected log access"))
    check(tmp_path, set(), "not_needed")


def test_empty_file_has_no_matching_observations(log):
    check(log.parents[1], {SID}, "complete", unknown=1)


def test_actual_operator_events_only_count_selected_receipts(log, capsys):
    ids = set()
    for index, phase in enumerate(PHASES):
        sid = "bsub_" + f"{index}:._-".ljust(122, "a")
        ids.add(sid)
        emit_operator_event("bundle_" + phase, component="worker", submission_id=sid)
    data = capsys.readouterr().err.encode() + line() + line("bsub_OTHER")
    log.write_bytes(data)
    root = log.parents[1]
    check(root, ids, "complete", **dict.fromkeys(PHASES, 1))
    assert log.read_bytes() == data
    assert sorted(root.rglob("*")) == [log.parent, log]
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("extra", [
    line(), line(phase="sandbox_cleanup_failed"), line(phase="unexpected_private_code"),
    line(phase="fixed_stdio_budget_exhausted"),
])
def test_two_observations_are_ambiguous_even_when_identical(log, extra):
    log.write_bytes(line() + extra)
    check(log.parents[1], {SID}, "complete", ambiguous=1)


def test_conflicting_budget_unknown_and_absent(log, capsys):
    log.write_bytes(line(phase="fixed_stdio_budget_exhausted") +
                    line("bsub_OTHER", phase="unexpected_private_code"))
    check(log.parents[1], {SID, "bsub_OTHER", "bsub_ABSENT"}, "complete", unknown=2, ambiguous=1)
    assert capsys.readouterr() == ("", "")


def test_invalid_lines_do_not_lend_evidence_or_make_a_valid_match_ambiguous(log, capsys):
    invalid = [
        b"\xff\n", b"\x00\n", b"[[]]\n", b'{"event":NaN}\n', b"[" * 1010 + b"\n",
        line(component="portal"), line(level="info"), line(level=["error"]), line(event={}),
        line(event="sandbox_create_failed"), line(event="bundle_" + "a" * 58),
        line(submission_id={}), line(token="PRIVATE"), line().replace(b'"level": "error", ', b""),
        line().replace(b"{", b'{"level":"info",'), line().replace(b"{", b'{"level":"error",'),
        line().replace(b"{", b"{" + b" " * 1024), b"PRIVATE " + line(), line().strip() + line(),
        line("sub_PRIVATE"), line("bsub_PRIVATE/other"), line("bsub_" + "a" * 123),
    ]
    log.write_bytes(b"".join(invalid) + line() + line().rstrip())
    check(log.parents[1], {SID, "sub_PRIVATE", "bsub_PRIVATE/other", "bsub_" + "a" * 123},
          "complete", unknown=3, sandbox_create_failed=1)
    assert capsys.readouterr() == ("", "")


def test_tail_excludes_partial_prefix_suffix_and_older_records(log, monkeypatch):
    window = line() + line("bsub_NEXT") + line("bsub_NEXT").rstrip()
    monkeypatch.setattr(events, "_WINDOW", len(window))
    prefix = line("bsub_OLD") + b"broken record "
    log.write_bytes(prefix + window)
    calls = []
    pread = os.pread

    def bounded(fd, size, offset):
        calls.append((size, offset))
        return pread(fd, size, offset)

    monkeypatch.setattr(os, "pread", bounded)
    check(log.parents[1], {SID, "bsub_NEXT", "bsub_OLD"}, "tail", unknown=2, sandbox_create_failed=1)
    assert calls == [(len(window), len(prefix))]


@pytest.mark.parametrize("part", ["root", "logs", "file"])
@pytest.mark.parametrize("problem", ["symlink", "public"])
def test_rejects_untrusted_paths(log, part, problem):
    log.write_bytes(line())
    root = log.parents[1]
    item = {"root": root, "logs": log.parent, "file": log}[part]
    if problem == "symlink":
        original = item.rename(item.with_suffix(".original"))
        item.symlink_to(original)
    else:
        item.chmod(0o644 if item == log else 0o755)
    check(root, {SID}, "unavailable", unknown=1)


def test_replacement_between_inspection_and_open_is_never_read(log, monkeypatch):
    log.write_bytes(line())
    other = log.with_suffix(".new")
    other.touch(mode=0o600)
    original = os.open

    def replace(name, flags, **kwargs):
        if name == "portal.log":
            other.replace(log)
        return original(name, flags, **kwargs)

    with monkeypatch.context() as context:
        context.setattr(os, "open", replace)
        context.setattr(os, "pread", lambda *args: pytest.fail("read a replacement"))
        check(log.parents[1], {SID}, "unavailable", unknown=1)


@pytest.mark.parametrize("problem", ["missing", "fifo", "hardlink", "owner", "directory"])
def test_unreadable_sources_are_optional(log, problem, monkeypatch):
    log.write_bytes(line())
    if problem == "owner":
        other = os.getuid() + 1
        monkeypatch.setattr(os, "getuid", lambda: other)
    elif problem == "hardlink":
        os.link(log, log.with_suffix(".second"))
    else:
        log.unlink()
        if problem == "fifo":
            os.mkfifo(log, 0o600)
        elif problem == "directory":
            log.mkdir(mode=0o700)
    check(log.parents[1], {SID}, "unavailable", unknown=1)


@pytest.mark.parametrize("change", [
    "append", "rotate", "rotate_directory", "shrink", "rewrite_grow", "permissions", "short", "error",
])
def test_changes_while_reading(log, change, monkeypatch, capsys):
    log.write_bytes(line())
    pread = os.pread

    def changed(fd, size, offset):
        original = pread(fd, size, offset)
        monkeypatch.setattr(os, "pread", pread)
        if change == "append":
            with log.open("ab") as stream:
                stream.write(line())
        elif change == "rotate":
            log.rename(log.with_suffix(".old"))
            log.touch(mode=0o600)
        elif change == "rotate_directory":
            old = log.parent.rename(log.parent.with_suffix(".old"))
            log.parent.mkdir(mode=0o700)
            (old / log.name).rename(log)
        elif change == "shrink":
            log.write_bytes(b"")
        elif change == "rewrite_grow":
            log.write_bytes(b"OTHER" + original)
        elif change == "permissions":
            log.chmod(0o644)
        elif change == "short":
            return original[:-1]
        elif change == "error":
            raise OSError("PRIVATE")
        return original

    monkeypatch.setattr(os, "pread", changed)
    if change == "append":
        check(log.parents[1], {SID}, "complete", sandbox_create_failed=1)
    else:
        check(log.parents[1], {SID}, "unavailable", unknown=1)
    assert capsys.readouterr() == ("", "")
