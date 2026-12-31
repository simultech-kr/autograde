"""Collect a tested Apple Silicon classroom trial and its offline help in a NEW folder.

Inputs are trusted internal build records, never an authorization to publish.
No credentials, grade data or test logs belong in the student handoff.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.delivery_signature.verify import _regular, _require, _unique
from scripts.ide.seat_receipts import MAC_SCOPES, SERVERS, match, validate_polling, verify_captures
from scripts.maintenance import verified_builds
from scripts.portal_update.progress_release import INSTALLERS
from scripts.qa_files import _cli_path, _read


ZIP = "Autograde IDE.app.zip"
TOOLS = ("check-macos-classroom.command", "check-macos-classroom.mjs", "check-ubuntu-classroom.mjs")
GUIDE = ROOT / "docs/guide/mac-seat-0540.html"
VERSION = "0.5.40"
POLICY_VERSION = "0.5.41"
PROGRESS_VERSION = "0.5.42"
WRONG = "Mac 좌석 시험 기록과 이 설치 ZIP이 일치해야 합니다."


def _digest(path):
    with _regular(path) as (source, size):
        _require(0 < size <= 2 << 30, WRONG)
        return hashlib.file_digest(source, "sha256").hexdigest()


def _report(path):
    record = json.loads(_read(path, 128 << 10), object_pairs_hook=_unique)
    _require(type(record) is dict, WRONG)
    return record


def _validate_progress(folder, record):
    """Require the slow and fast observations from the same installed trial."""
    expected = dict(synthetic=True, installed_wheel=True, installed_next=True, same_receipt=True,
                    current=100, previous_best=60, hidden_while_pending=True,
                    recovered_empty_seat=True, submissions=2)
    match(record, expected)
    _require(set(record) == set(expected) | {"check_intervals_ms", "captures"}, WRONG)
    observed = _report(folder / "observed.json")
    # JSON booleans, integers and floats must not be interchangeable.
    _require(json.dumps(observed, sort_keys=True) == json.dumps(record, sort_keys=True), WRONG)
    intervals = record["check_intervals_ms"]
    _require(type(intervals) is list and all(type(n) is int and n >= 0 for n in intervals)
             and sum(2800 <= n < 6000 for n in intervals[:-2]) >= 10
             and all(14000 <= n <= 24000 for n in intervals[-2:]) and sum(intervals) >= 88000, WRONG)
    captures = record["captures"]
    names = ("waiting.png", "slow.png")
    _require(type(captures) is dict and set(captures) == set(names)
             and captures[names[0]] != captures[names[1]], WRONG)
    for name in names:
        raw = _read(folder / name, 128 << 10)
        _require(raw.startswith(b"\x89PNG\r\n\x1a\n")
                 and hashlib.sha256(raw).hexdigest() == captures[name], WRONG)


def _validated_pin(summary, pin, policy=None, *, version=None):
    report = _report(summary)
    if version is None:
        version = report.get("extension")
    _require(version in ((POLICY_VERSION, PROGRESS_VERSION) if policy else (VERSION,)), WRONG)
    required = dict(passed=True, synthetic=True, production_approved=False, scratch_removed=True,
                    platform="macos", extension=version,
                    students=2, clean_exits=3, interrupted_exits=1,
                    empty_after_exit=4, terminal_checks=2, saved_dirty_editor=True, recovery_checks=2,
                    starter_checks=4, no_duplicate_save=True, replacement_restore=True,
                    deferred_restore=True, unique_receipts=5, mac_ide_sha256=pin)
    match(report, required)
    cdhash = report.get("mac_cdhash")
    _require(isinstance(cdhash, str) and re.fullmatch("[0-9a-f]{64}", cdhash), WRONG)
    scores = report.get("scores")
    _require(type(scores) is list and len(scores) == 5 and all(type(r) is dict for r in scores), WRONG)
    _require([(r.get("seat"), r.get("score"), r.get("previous_best")) for r in scores] == [
        ("A", 60, None), ("A", 100, 60), ("A", 60, 100), ("B", 100, None), ("A", 100, 100)
    ], WRONG)
    if policy:
        _validate_polling(report.get("classroom_polling"), policy)
    if version == PROGRESS_VERSION:
        archive = INSTALLERS["standard", 2] if policy == "disabled" else SERVERS["legacy"]
        match(report, dict(operator_zip="standard", archive_sha256=archive, tools_after_refresh=True))
        _require(all(type(row["score"]) is int and "previous_best" in row
                     and (row["previous_best"] is None or type(row["previous_best"]) is int)
                     and "capture" in row and "sha256" in row for row in scores), WRONG)
        verify_captures(summary.parent, report)
        if policy == "disabled":
            _validate_progress(summary.parent / "progress", report.get("grading_progress"))
        else:
            _require("grading_progress" not in report, WRONG)
    return cdhash


def _validate_polling(polling, policy):
    validate_polling(polling, policy, MAC_SCOPES, WRONG)


def _guide(version):
    template = _read(GUIDE, 128 << 10)
    if version == VERSION:
        return template
    anchor = "<h3>웹에서 발급한 코드로 연결</h3>".encode()
    _require(version in (POLICY_VERSION, PROGRESS_VERSION)
             and template.count(VERSION.encode()) == template.count(anchor) == 1, WRONG)
    if version == PROGRESS_VERSION:
        submit = "<h3>공식 제출과 점수 확인</h3>".encode()
        _require(template.count(submit) == 1, WRONG)
        waiting = ('<p class="note"><b>점수 미확정</b>은 채점 대기 중인 이번 제출에 아직 점수가 없다는 뜻입니다. '
                   '이전 제출 중 최고점은 지난 결과입니다. 같은 상태가 1분 이상 이어지면 '
                   '자동 확인 간격이 약 3초에서 15초로 바뀝니다. '
                   '다시 제출할 필요는 없습니다. 자동 확인은 최대 10분 동안 진행됩니다. '
                   '자동 확인이 멈추면 <b>결과 다시 확인</b>을 누르세요.</p>').encode()
        template = template.replace(submit, submit + b"\n        " + waiting)
    note = ("<p class=\"note\">창 공유를 사용하지 않는 수업에서도 과제 제출과 서버 저장은 가능합니다. "
            "공유를 사용하는 수업에서는 요청한 교수자와 창을 미리 확인하세요. "
            "직접 공유 시작을 눌러야 IDE 창이 전송됩니다.</p>").encode()
    return template.replace(VERSION.encode(), version.encode()).replace(anchor, anchor + b"\n        " + note)


def package(archive, summary, output, legacy_summary=None):
    """Read the compressed app in bounded memory. Publish SHA256SUMS last."""
    pin = _digest(archive)
    version = _report(summary).get("extension")
    _require(type(version) is str, WRONG)
    cdhash = _validated_pin(summary, pin, "disabled" if legacy_summary else None, version=version)
    if legacy_summary:
        _require(_validated_pin(legacy_summary, pin, "legacy", version=version) == cdhash, WRONG)
    files = {f"mac-check/{name}": _read(Path(__file__).with_name(name), 1 << 20) for name in TOOLS}
    if version != PROGRESS_VERSION:
        # Retain the pre-0.5.42 diagnostic for archived kits without requiring Node on the packer.
        name = "mac-check/check-ubuntu-classroom.mjs"
        previous = files[name].replace(b", '0.5.42'", b"").replace(
            b"These builds use the four reviewed", b"Both 0.5.40 and 0.5.41 use the four reviewed")
        _require(hashlib.sha256(previous).hexdigest() ==
                 "18e59bbe458f42ed1432db794d43d75bb1e24e622c72c5abebe04518588d7846", WRONG)
        files[name] = previous
    files["mac-check/ad-hoc-demo.cdhash"] = (cdhash + "\n").encode("ascii")
    files["START.html"] = _guide(version)
    _require(version.encode() in files["START.html"] and ZIP.encode() in files["START.html"], WRONG)
    _require(output.parent.resolve(strict=True) == output.parent and ".." not in output.parts,
             "실제 새 경로를 지정하세요.")
    output.mkdir(mode=0o700)
    (output / "mac-check").mkdir(mode=0o700)
    target = output / ZIP
    with _regular(archive) as (source, size), target.open("xb") as dest:
        _require(0 < size <= 2 << 30, WRONG)
        shutil.copyfileobj(source, dest, 1 << 20)
        dest.flush()
        os.fsync(dest.fileno())
    _require(_digest(target) == pin, WRONG)
    sums = {ZIP: pin}
    for name, body in files.items():
        with (output / name).open("xb") as dest:
            dest.write(body)
            if name.endswith(".command"):
                os.fchmod(dest.fileno(), 0o700)
        sums[name] = hashlib.sha256(body).hexdigest()
        _require(_digest(output / name) == sums[name], WRONG)
    manifest = "".join(f"{value}  {name}\n" for name, value in sorted(sums.items())).encode("ascii")
    with (output / "SHA256SUMS").open("xb") as dest:
        dest.write(manifest)
    _require(_read(output / "SHA256SUMS", 4096) == manifest, WRONG)
    return dict(extension=version, zip_sha256=pin, cdhash=cdhash,
                checksums_sha256=hashlib.sha256(manifest).hexdigest(), production_approved=False)


def verify_pair(pair, pin):
    """Reject mixed runs, including a pair interrupted during shared cleanup."""
    stage = _report(pair / "shared/summary.json")
    match(stage, dict(passed=True, synthetic=True, production_approved=False, scratch_removed=True,
                      extension=PROGRESS_VERSION, extractions=1, mac_ide_sha256=pin))
    gui = _report(pair / "qa/mac_graphical.json")
    seat = _report(pair / "qa/seat-rotation.json")
    match(gui, dict(version=PROGRESS_VERSION, archiveSha256=pin))
    verified_builds.check_receipts(gui, seat)
    for mode in ("disabled", "legacy"):
        cdhash = _validated_pin(pair / mode / "summary.json", pin, mode, version=PROGRESS_VERSION)
        match(stage, dict(mac_cdhash=cdhash))
    return gui, seat


def package_pair(archive, pair, output):
    """Reclaim the matching expanded app only after the finished copy verifies."""
    pin = _digest(archive)
    gui, seat = verify_pair(pair, pin)
    result = package(archive, pair / "disabled/summary.json", output, pair / "legacy/summary.json")
    _require(result["zip_sha256"] == pin, WRONG)
    parent = archive.parent
    if (parent.parent != ROOT / "build/ide-trials" or archive.name != ZIP
            or not verified_builds.TRIAL.fullmatch(parent.name)
            or not os.path.lexists(parent / verified_builds.APP)):
        return result
    try:
        qa = parent / "qa"
        verified_builds.folder(ROOT, parent)
        if not os.path.lexists(qa):
            qa.mkdir(mode=0o700)
            for name, body in (("mac_graphical.json", gui), ("seat-rotation.json", seat)):
                with (qa / name).open("x", encoding="utf-8") as stream:
                    json.dump(body, stream, sort_keys=True, indent=2)
                    stream.flush()
                    os.fsync(stream.fileno())
        result["retired_app_bytes"] = verified_builds.after_trial(ROOT, archive, qa, pin)
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        result["cleanup_pending"] = type(error).__name__
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=_cli_path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--summary", type=_cli_path)
    source.add_argument("--pair", type=_cli_path, help="check_mac_pair.py를 완료한 시험 폴더")
    parser.add_argument("--legacy-summary", type=_cli_path,
                        help="0.5.41 및 0.5.42의 이전 서버 시험 기록. --summary에는 새 서버 시험 기록을 지정합니다.")
    parser.add_argument("--output", required=True, type=_cli_path)
    args = parser.parse_args()
    if args.pair and args.legacy_summary:
        parser.error("--pair와 --legacy-summary는 함께 사용할 수 없습니다.")
    os.umask(0o077)
    try:
        report = (package_pair(args.archive, args.pair, args.output) if args.pair else
                  package(args.archive, args.summary, args.output, args.legacy_summary))
    except (ValueError, OSError) as error:
        parser.error(f"준비를 중단했습니다. ZIP·시험 결과와 빈 출력 경로를 확인하세요. ({type(error).__name__})")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
