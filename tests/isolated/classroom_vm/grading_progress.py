"""Read the bounded AMD64 grading trial without starting a guest or cleaning up files."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_grading_x86 as control
import classwork_progress as baseline
from check_field_trial import _private_module
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read, _require

history = _private_module("history_progress")
guest = control.observer
ERROR = "채점 관찰 기록과 두 판의 입력을 확인하세요. 기존 시험 자료를 보존하세요."
UNAVAILABLE = {"unavailable", "error_busy", "error_changed", "error_database", "error_installation",
               "error_release", "error_not_found", "error_mismatch", "error_limit", "error_unknown"}


def _grading(lines):
    """Accept complete, ordered lines only. The final observation may still be in progress."""
    published = 0
    while published < 4 and lines and lines[0] == f"[grade-check] published {published + 1}":
        published += 1
        lines = lines[1:]
    result = dict(published=published)
    if not lines:
        return result
    _require(published < 4 and len(lines) <= 3, ERROR)
    failed = re.fullmatch(r"\[grade-check\] interrupted ([1-4]) ([a-z_]+) (0|[1-9][0-9]{0,6})", lines[0])
    _require(failed and int(failed[1]) == published + 1 and failed[2] in guest.CODES, ERROR)
    code, elapsed = failed[2], int(failed[3])
    result.update(interrupted=published + 1, code=code, elapsed_ms=elapsed)
    if len(lines) >= 2:
        receipt = re.fullmatch(r"\[grade-check\] receipt ([a-z_]+) ([a-z_]+)", lines[1])
        _require(receipt, ERROR)
        phase, log = receipt.groups()
        allowed = (phase in UNAVAILABLE and log == "unavailable")
        if code == "worker_interrupted":
            allowed |= (phase, log) == (code, "not_needed")
        else:
            allowed |= (phase in guest.PHASES and log in ("complete", "tail")
                        or (phase, log) in (("unknown", "unavailable"), ("budget_exhausted", "not_needed")))
        _require(allowed, ERROR)
        result.update(receipt=phase, log=log)
    if len(lines) == 3:
        if lines[2] == "[grade-check] engine unavailable":
            result["engine"] = None
        else:
            _require(re.fullmatch(r"\[grade-check\] engine(?: (?:[0-9]|1[0-6])){7} (?:0|[1-9][0-9]{0,6})",
                                  lines[2]), ERROR)
            keys = (*guest.ACTIONS, "nonzero", "last_die_ms")
            counts = dict(zip(keys, map(int, lines[2].split()[2:]), strict=True))
            _require(counts["nonzero"] <= counts["die"] and counts["last_die_ms"] <= elapsed
                     and (counts["die"] or not counts["last_die_ms"]), ERROR)
            result["engine"] = counts
    return result


def observations(data, edition):
    row = baseline.observations(data, edition)
    lines = [line.removesuffix(b"\r").decode("ascii", "replace") for line in data.split(b"\n")[:-1]
             if line.startswith(b"[grade-check]")]
    if lines:
        try:
            grading = _grading(lines)
        except ValueError:
            row["diagnostics"].append("grading.invalid")
        else:
            row["grading"] = grading
            if "interrupted" in grading:
                row["phase"] = "모의 제출 접수 후 채점 중단"
                row["diagnostics"].append("submission." + grading["code"])
    return row


def _current(folder):
    # The private history reader must never choose the old failure by modification time
    # or mistake its retained directory for unretired scratch after success.
    entries = baseline.previous._folder(folder)
    if folder == control.OUTPUT / "standard":
        preserved = {control.ORIGINAL, stable_run._marker(control.ORIGINAL)}
        _require(preserved <= entries, ERROR)
        entries -= preserved
        _require(sum(name.startswith("work-") for name in entries) <= 1, ERROR)
    return entries


history._folder = _current
history.observations = observations


def status(media):
    output = control.OUTPUT
    names = history._folder(output) if os.path.lexists(output) else set()
    _require(names in (set(), {"standard"}, set(history.EDITIONS)), ERROR)
    rows = {edition: {"state": "waiting"} for edition in history.EDITIONS}
    if names:
        host = control.amd64(media)
        host.first()
        first = _read(output / "standard" / control.ORIGINAL / "guest.log", 65536)
        _require(control.digest(first) == control.FIRST, ERROR)
        prior = baseline.observations(first, "standard")
        for edition in rows:
            if edition not in names:
                continue
            folder = output / edition
            _require(control.digest(host.encode(host.inputs(media, edition))) == control.OBSERVED[edition], ERROR)
            if edition == "standard" and not _current(folder):
                rows[edition] = dict(prior, state="failed", failures=1)
                continue
            row = history._edition(host, media, folder, edition, control.WORK)
            if edition == "standard":
                row.update(earlier=[prior], failures=row.get("failures", 0) + 1)
            rows[edition] = row
        host.first()
    verified = all(row["state"] == "record" for row in rows.values())
    if verified:
        control.execute(media, "verify")
    return dict(previous=control.baseline.trial.PREVIOUS, release=control.baseline.trial.RELEASE,
                editions=rows, first_failure_retained=bool(names), both_verified=verified,
                emulated=True, physical_server=False, production_approved=False)


def describe(result):
    history.describe(result)
    for edition, row in result["editions"].items():
        if "grading" in row:
            grading = row["grading"]
            print(history.EDITIONS[edition], "· 채점 공개", grading["published"], "건")
            if "interrupted" in grading:
                print("  중단 순서", grading["interrupted"], "·", grading["code"], "·", grading["elapsed_ms"], "ms")
            if "receipt" in grading:
                print("  접수 점검", grading["receipt"], "·", grading["log"])
            if "engine" in grading:
                counts = grading["engine"] or {}
                print("  격리 실행 집계", " · ".join(f"{key} {n}" for key, n in counts.items()) or "확인 불가")


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--json", action="store_true")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -ISB as an ordinary user.")
    try:
        report = status(args.media)
    except Exception:
        cli.error(ERROR)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        describe(report)
