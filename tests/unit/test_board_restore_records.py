"""The original and replacement guest must agree on the same immutable classroom."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu receipt verification", allow_module_level=True)
ROOT = Path(__file__).resolve().parents[2]
previous = sys.path[:]
try:
    sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
    import check_board_restore as board
finally:
    sys.path[:] = previous


@pytest.fixture(scope="module", params=("standard", "google"))
def trial(request):
    media = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not media:
        pytest.skip("The reviewed offline kit is required.")
    edition = request.param
    path = ROOT / "docs/testing/assets/seat139/servers" / edition
    data = json.loads((path / "evidence.json").read_bytes())
    files = board.material(Path(media).resolve(), edition)
    return edition, files, data


def remove_event(evidence, event):
    # Apple Virtualization emits CRLF on the serial console and LF on host messages.
    lines = evidence["serial"].splitlines(keepends=True)
    entry, = [line for line in lines if line.rstrip("\r\n") == event]
    lines.remove(entry)
    evidence["serial"] = "".join(lines)


def test_two_machine_restore(trial):
    edition, files, data = trial
    outcome = board.verify(files, data, edition)
    assert outcome["board_resubmitted"] == [0, 0, 1] and outcome["best"] == [60, 60, 100]
    assert outcome["board_enrolled"] == outcome["board_accepted"] == 2 and outcome["board_submitted"] == 1
    assert outcome["synthetic_google_config"] == (edition == "google")
    assert not outcome["actual_google_signin"] and outcome["guests"] == 2
    assert outcome["replacement_backup_receipts"] == 2
    assert set(outcome["reports"]) == {"source", "target", "restored"}
    assert len(set(outcome["reports"].values())) == 3


@pytest.mark.parametrize("change", [
    "source_missing", "bad_pin", "repeat", "failed", "no_guard", "stale", "hostname", "no_backup",
    "same_machine", "first_score", "extra_field", "program", "private", "target_before_source",
])
def test_refuse_incomplete_trial(trial, change):
    edition, files, data = trial
    before, after = deepcopy(data)
    if change == "source_missing":
        before["serial"] = before["serial"].replace("[report] source ", "[report] missing ")
    elif change == "bad_pin":
        after["serial"] = after["serial"].replace("[report] target ", "[report] target f")
    elif change == "repeat":
        after["serial"] = after["serial"].replace("[boot] ready", "[boot] ready\n[boot] ready")
    elif change == "failed":
        after["serial"] = after["serial"].replace("VZ OK", "VZ FAIL")
    elif change == "no_guard":
        remove_event(before, "[boot] guarded")
    elif change == "stale":
        remove_event(before, "[publication] stale-blocked")
    elif change == "hostname":
        after["serial"] = after["serial"].replace("[field] after", "[field] extra-host")
    elif change == "no_backup":
        remove_event(after, "[field] replacement")
    elif change in ("same_machine", "first_score", "extra_field"):
        item = json.loads(after["raw"])
        if change == "same_machine":
            item["machine"] = json.loads(before["raw"])["machine"]
        elif change == "first_score":
            item["score"] = 60
        else:
            item["extra"] = True
        old = after["raw"]
        after["raw"] = json.dumps(item, sort_keys=True, separators=(",", ":"))
        after["serial"] = after["serial"].replace(sha256(old.encode()).hexdigest(),
                                                  sha256(after["raw"].encode()).hexdigest())
    elif change == "program":
        after["serial"] = after["serial"].replace("[field] program-", "[field] program-3")
    elif change == "private":
        after["serial"] = after["serial"].replace("[field] after", "unexpected\n[field] after")
    else:
        before, after = after, before
    assert [before, after] != data
    with pytest.raises((ValueError, IndexError)):
        board.verify(files, [before, after], edition)


@pytest.mark.parametrize("group", ["content", "grades", "materials", "exams", "results"])
def test_even_correctly_hashed_report_must_match_prior_publication(trial, group):
    edition, files, data = trial
    before, after = deepcopy(data)
    original, = [s for s in after["serial"].splitlines() if s.startswith("[report] restored ")]
    value = json.loads(original.split(" ", 3)[3])
    value["publications"][group] = "b" * 64
    encoded = board.reboot_check.encode(value)
    edited = f"[report] restored {sha256(encoded).hexdigest()} {encoded[:-1].decode()}"
    after["serial"] = after["serial"].replace(original, edited)
    with pytest.raises(ValueError):
        board.verify(files, [before, after], edition)
