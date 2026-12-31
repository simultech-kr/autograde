"""Common completeness checks for installed IDE command and screen-share observations."""
from hashlib import sha256

from scripts.delivery_signature.verify import _require
from scripts.qa_files import _read

# The final session restores the editor into a new folder. On Mac an
# additional session covers deferring the same restore until later.
LINUX_SCOPES = ((1, "starter"), (2, "starter"), (3, "starter"), (3, "restored"))
MAC_SCOPES = LINUX_SCOPES + ((4, "starter"), (4, "restored"))


def validate_polling(polling, policy, expected, message, *, share_supported=True):
    _require(policy in ("disabled", "legacy") and type(polling) is dict and polling.get("mode") == policy, message)
    rows = polling.get("scopes")
    _require(type(rows) is list and len(rows) == len(expected), message)
    for row, (number, workspace) in zip(rows, expected, strict=True):
        _require(type(row) is dict and all(type(row.get(k)) is int for k in
                                          ("session", "disabled_404", "command_ok", "continued_ms"))
                 and (row["session"], row.get("workspace")) == (number, workspace)
                 and row["disabled_404"] == int(policy == "legacy" and share_supported)
                 and row["command_ok"] >= (2 if number == 1 else 1)
                 and row["continued_ms"] >= (17000 if number == 1 else 0), message)
    return sum(row["command_ok"] for row in rows)


INCORRECT = "설치 시험과 서버 복원 시험의 설치본 및 결과를 대조하세요."
SERVERS = {
    "disabled": "081778b0ff230fe40bc63cee947bb6fdc1bd84d4f6a083efb1188d2f18c09e3f",
    "legacy": "c9c68abed79739f68b3ab9efd8af051b71f63133534402e4dff8f8bfccd6c2af",
}


def match(report, expected):
    _require(type(report) is dict and all(k in report and type(report[k]) is type(value) and report[k] == value
                                          for k, value in expected.items()), INCORRECT)


def verify_desktop(gui, policy, *, version, archive, pin, ubuntu_image, image, client):
    """Check the same receipt and account-switching rules for Ubuntu and WSL2."""
    _require(policy in SERVERS, INCORRECT)
    match(gui, dict(extension=version, passed=True, synthetic=True, production_approved=False, scratch_removed=True,
                    linux_ide_sha256=archive, linux_sums_sha256=pin, ubuntu_image=ubuntu_image,
                    image=image, client=client, students=2, empty_after_exit=3,
                    clean_exits=2, interrupted_exits=1, saved_dirty_editor=True, replacement_restore=True,
                    unique_receipts=5, operator_zip="standard", archive_sha256=SERVERS[policy]))
    supported = client != "wsl2-x64-x11"
    commands = validate_polling(gui.get("classroom_polling"), policy, LINUX_SCOPES, INCORRECT,
                                share_supported=supported)
    expected_counts = {"classroom-poll 200": commands}
    if policy == "legacy" and supported:
        expected_counts["screen-share disabled 404"] = len(LINUX_SCOPES)
    outcomes = gui.get("api_outcomes")
    _require(type(outcomes) is dict and all(type(n) is int and n > 0 for n in outcomes.values())
             and {k: n for k, n in outcomes.items() if k.startswith(("classroom-poll ", "screen-share "))}
             == expected_counts, INCORRECT)
    expected = [("A", 60, None), ("A", 100, 60), ("A", 60, 100), ("B", 100, None), ("A", 100, 100)]
    _require(type(gui.get("scores")) is list and len(gui["scores"]) == len(expected), INCORRECT)
    for i, (row, (seat, score, best)) in enumerate(zip(gui["scores"], expected, strict=True), 1):
        match(row, dict(seat=seat, score=score, previous_best=best, capture=f"score-{i}.png"))
        _require("previous_best" in row, INCORRECT)


def verify_captures(folder, result):
    # Always use a local, expected name, even if the report has been edited.
    for index, row in enumerate(result["scores"], 1):
        name = f"score-{index}.png"
        _require(row["capture"] == name, INCORRECT)
        raw = _read(folder / name, 128 << 10)
        _require(raw.startswith(b"\x89PNG\r\n\x1a\n") and sha256(raw).hexdigest() == row["sha256"], INCORRECT)
