"""Verify teacher exports and two students' access across a cold server move."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_server_move as move
from scripts import build_transfer_review as kit
from scripts.institution_receiving.receive import _write
from scripts.maintenance import qa_run
from scripts.qa_files import _read, _require, _cli_path

ERROR = "Check the publication and CSV transfer proof"
SUITE = b'''
def distribution(when):
    command = (*USER, ROOT / ".venv/bin/python", "-IB")
    if when == "extra":
        run(*command, "-c", "import runpy; runpy.run_path('transfer_lesson.py')['access_after_backup']()",
            report=True)
        return
    result = json.loads(run(*command, "transfer_lesson.py", when, timeout=200, report=True))
    digest = result.pop('csv_sha256')
    assert result == dict(grades=True, materials=True, withdrawn=True, cross_student_denied=True, mfa=True)
    assert len(digest) == 64 and int(digest, 16)
    print("[publication] " + when + "-" + digest, flush=True)
'''


def material(media):
    files = move.materials(media)
    files["Autograde-Transfer.pyz"] = kit.tool()
    files["transfer_lesson.py"] = _read(HERE / "transfer_lesson.py", 32768)
    return files


def controller(common, prior):
    # Reuse the sealed VM transport and the original lesson in both guests.
    payload = move.receiving(common, prior) if prior else move.controller(common, None)
    program = payload["controller.py"]
    for marker, replacement in (
        (b"def first():", SUITE + b"\ndef first():"),
        (b"    install()\n", b'    install()\n    distribution("before")\n'),
        (b'    lesson("after")', b'    distribution("after")\n    lesson("after")'),
        (b'    _, proof = check("source", archive, pin)', b'''    distribution("extra")
    check("source", archive, pin, expect="materials")
    archive, pin = backup()
    _, proof = check("source", archive, pin)'''),
        (b'        mark("blocked-" + expect)', b'''        if expect == "materials":
            print("[publication] stale-blocked", flush=True)
        else:
            mark("blocked-" + expect)'''),
        (b'    assert reply["phase"] == phase', b'''    assert reply["version"] == 2 and reply["publication_checks"] == dict.fromkeys(
        ("grades", "materials", "exams", "results", "content"), True)
    assert reply["phase"] == phase'''),
    ):
        _require(program.count(marker) == 1, ERROR)
        program = program.replace(marker, replacement)
    compile(program, "controller.py", "exec")
    payload["controller.py"] = program
    return payload


def verify(common, evidence):
    data = move.verify(common, evidence)
    digests = []
    for i, prefix in enumerate(("before-", "after-")):
        markers = [line.removeprefix("[publication] ") for line in evidence[i]["serial"].splitlines()
                   if line.startswith("[publication] ")]
        _require(markers and markers[1:] == ([] if i else ["stale-blocked"])
                 and re.fullmatch(prefix + r"[a-f0-9]{64}", markers[0]), ERROR)
        digests.append(markers[0].removeprefix(prefix))
    _require(digests[0] == digests[1] and int(digests[0], 16) != 0, ERROR)
    data.update(source=move.hashes(controller(common, None)),
                target=move.hashes(controller(common, move.decode(evidence[0], 0))),
                release_checker=2, csv_sha256=digests[0], csv_policies=["latest", "best"],
                synthetic_students=2, teacher_mfa=True, private_columns_excluded=True,
                withdrawn_material_denied=True, cross_student_denied=True,
                stale_request_history_blocked=True)
    return data


def replay(home, media):
    result = verify(material(media), json.loads(_read(home / "evidence.json", 65536)))
    saved = json.loads(_read(home / "verified.json", 65536))
    count = saved["temporary_file_bytes"]
    _require(type(count) is int and count > 28 << 30 and saved == dict(result, temporary_file_bytes=count)
             and json.loads(_read(home / "summary.json", 65536)) == dict(saved, scratch_removed=True), ERROR)
    return saved


def run(base, home, media):
    move.boot.vm.base.precheck(home.parent)
    common = material(media)
    blank, before = move.inspect_blank(base)
    with qa_run.attempt(home, media, preserve_busy=True) as (scratch, report):
        first, prior, data = move.observe(blank, scratch, controller(common, None), 0)
        payload = controller(common, prior)
        payload["transfer.tar.gz"] = data
        second, _, _ = move.observe(blank, scratch, payload, 1)
        _require(material(media) == common and move.inspect_blank(base)[1] == before, ERROR)
        _write(home / "evidence.json", move.encode([first, second]))
        report.update(verify(common, json.loads(_read(home / "evidence.json", 65536))))
        report.update(temporary_file_bytes=sum(p.stat().st_size for p in scratch.rglob("*") if p.is_file()))
    replay(home, media)
    _require(move.inspect_blank(base)[1] == before, ERROR)
    return move.boot.installer.field.release_disks(base, before)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--verify", type=_cli_path)
    group.add_argument("--node", type=_cli_path)
    parser.add_argument("--output", type=_cli_path)
    args = parser.parse_args()
    if not __debug__ or bool(args.verify) == bool(args.output):
        parser.error("Use --verify RECORD or --node NODE --output NEW_DIRECTORY")
    if args.node:
        home = args.output
        _require(not os.path.lexists(home), ERROR)
        with qa_run.attempt(home.with_name(home.name + "-prepare"), args.media, preserve_busy=True) as (temp, report):
            move.prepare(temp / "base", args.node)
            size = run(temp / "base", home, args.media)
            report.update(passed=True, production_approved=False, blank_disks_removed=True, temporary_file_bytes=size,
                          receipt_sha256=sha256(_read(home / "summary.json", 65536)).hexdigest())
    else:
        replay(args.verify, args.media)
    print("Verified matching exports, publication history and two private student views. No production approval.")


if __name__ == "__main__":
    main()
