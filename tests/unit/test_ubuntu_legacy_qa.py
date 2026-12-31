"""Pin historical Ubuntu guest inputs without running a VM or writing the checkout."""
from hashlib import sha256
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu institutional testing uses POSIX", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
paths = sys.path[:]
sys.path[:0] = [str(ROOT / "tests/isolated/classroom_vm"), str(ROOT / "tests/isolated")]
try:
    import accounts
finally:
    sys.path[:] = paths


DEPLOY = "scripts/deploy/deploy.py"
HISTORICAL = {
    DEPLOY: "ffc60746a93df633649e6bdc105605b9c75021292faffee98bdd368bc3429e31",
    "scripts/deploy/supervisor.py": "2eaab84756be71b80408d3c8863c78a5b387df6e839d32e0d7891dc452f6fa7c",
    "scripts/demo_python_class.py": "f585ba44a053d19ca21987cdde8619b681ad38a741569b54e9d1eeadd044aaf3",
    "tests/isolated/classroom_https.py": "112ae27ed430c3974070c4432a139648c911a6d5012a28abeeab6fcfc82ba6f3",
    "tests/isolated/test_python_https_classroom.py": "66009d961adf8532ada7adb07ab2acc170f0bfb67580902cdbc96f42316f5cb4",
}


@pytest.mark.parametrize("path,target", HISTORICAL.items())
def test_rebuilt_and_already_historical_inputs_are_identical(path, target, monkeypatch):
    source = (ROOT / path).read_bytes()
    historical = accounts.legacy_qa_source(path, 61)
    assert sha256(historical).hexdigest() == target
    assert (ROOT / path).read_bytes() == source
    monkeypatch.setattr(accounts, "_read", lambda *args: historical)
    assert accounts.legacy_qa_source(path, 61) == historical


@pytest.mark.parametrize("path", HISTORICAL)
def test_unknown_bytes_in_an_omitted_span_are_rejected(path, monkeypatch):
    delta = accounts._IDE_QA_DELTA if path == DEPLOY else accounts._SHARED_FIXTURES[path][2]
    start = next(start for start, end, _ in delta if start < end)
    lines = (ROOT / path).read_bytes().splitlines(keepends=True)
    lines[start] = b"# unexpected change\n"
    monkeypatch.setattr(accounts, "_read", lambda *args: b"".join(lines))
    with pytest.raises(ValueError, match="Unrecognized input"):
        accounts.legacy_qa_source(path, 58)


def test_ide_connection_rules_are_omitted_only_for_exact_historical_fixtures(monkeypatch):
    current = (ROOT / DEPLOY).read_bytes()
    assert b"STUDENT_IDE_FILES" in current
    assert sha256(current).hexdigest() == accounts.DEADLINES_DEPLOY
    dated = accounts._restore_fixture(current, accounts._DEADLINES_QA_DELTA, accounts.ACCOUNTS_DEPLOY, DEPLOY)
    assert b"_STUDENT_DEADLINE_MODULES" in current and b"_STUDENT_DEADLINE_MODULES" not in dated
    previous = accounts._restore_fixture(dated, accounts._ACCOUNTS_QA_DELTA, accounts.FIRST_DEPLOY, DEPLOY)
    assert b"STUDENT_IDE_FILES" not in previous
    expected = accounts.legacy_qa_source(DEPLOY, 61)
    monkeypatch.setattr(accounts, "_read", lambda *_: previous)
    assert accounts.legacy_qa_source(DEPLOY, 61) == expected
    monkeypatch.setattr(accounts, "_read", lambda *_: dated)
    assert accounts.legacy_qa_source(DEPLOY, 61) == expected
    for source, spans in ((current, accounts._DEADLINES_QA_DELTA), (dated, accounts._ACCOUNTS_QA_DELTA)):
        for offset, _, _ in spans:
            lines = source.splitlines(keepends=True)
            lines[offset] += b" "
            monkeypatch.setattr(accounts, "_read", lambda *_: b"".join(lines))
            with pytest.raises(ValueError, match="Unrecognized"):
                accounts.legacy_qa_source(DEPLOY, 61)
    assert (ROOT / DEPLOY).read_bytes() == current


def test_incorrect_reconstruction_rejected_even_for_reviewed_source(monkeypatch):
    monkeypatch.setattr(accounts, "_IDE_QA_DELTA", accounts._IDE_QA_DELTA[1:])
    with pytest.raises(ValueError, match="Review archived QA helper"):
        accounts.legacy_qa_source(DEPLOY, 61)


@pytest.mark.parametrize("release", range(55, 62))
def test_all_previous_qa_installers_still_match_their_issued_digests(release):
    pin = {
        55: accounts.DEPLOY["R10.49.55"], 56: accounts.DEPLOY["R10.49.55"],
        57: accounts.SESSION_DEPLOY, 58: accounts.BOARD_DEPLOY, 59: accounts.BOARD_DEPLOY,
        60: accounts.FIELD_DEPLOY, 61: HISTORICAL[DEPLOY],
    }
    assert sha256(accounts.legacy_qa_source(DEPLOY, release)).hexdigest() == pin[release]
