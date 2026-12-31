"""Full field exercise for the publication-aware server; never run a host classroom."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_transfer_review as previous
from scripts import build_publication_operations as kit
from scripts.institution_receiving.receive import _write
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require

move = previous.move
ERROR = "Review the publication-aware installation and both classroom records"
OLD = "6e6e9655ee88"
PREFIX = "5e80ad682b83de91"
NEW = kit.MANIFESTS["standard"][:16]
FIELDS = (["before", "baseline", "download", "change", "saved"], ["after", "replacement"])


def change(raw, original, substitute, count=1):
    before, after = original.encode(), substitute.encode()
    _require(raw.count(before) == count, "Guest source changed: " + original[:35])
    return raw.replace(before, after)


def activity(inputs):
    # Each extra exercise is carried by the read-only input disk and checked by
    # the guest controller before execution. Never search an editable path.
    raw = _read(HERE / "transfer_lesson.py", 32768)
    old_lesson = sha256(_read(HERE / "boot_lesson.py", 32768)).hexdigest()
    raw = change(raw, old_lesson, sha256(inputs["boot_lesson.py"]).hexdigest())
    raw = change(raw, '        item, = listing["items"]', '''        assert listing["total"] == len(listing["items"]) == (1 if before else 2)
        selected_files = [it for it in listing["items"] if it["kind"] == "material"]
        listing = dict(listing, items=selected_files, total=len(selected_files))
        item, = listing["items"]''')
    raw = change(raw, '        result = semester(teacher, base)', '''        import runpy
        for feature in ("field_exam.py", "field_content.py"):
            assert runpy.run_path(feature)["exercise"](lesson, teacher, course, portals, saved, before) is True
        result = semester(teacher, base)''')
    raw = change(raw, 'in (__file__, "boot_lesson.py"):', 'in (__file__, "boot_lesson.py", "field_exam.py", "field_content.py"):')
    raw = change(raw, 'lines.append(str(frame.tb_lineno))',
                 'lines.append(Path(frame.tb_frame.f_code.co_filename).name + "@" + str(frame.tb_lineno))')
    raw = change(raw, 'print("Transfer lesson", type(error).__name__,',
                 'print("Transfer lesson", type(error).__name__, str(error) if re.fullmatch(r"HTTP [0-9]{3}", str(error)) else "",')
    return raw


def material(media):
    archives = kit.reviewed(media)
    # The dependency cache and the classroom grading image are unchanged.
    files = move.boot.inputs(media, True)
    del files["controller.py"]
    files.update(kit.tools())
    files["Autograde-Portal-standard.zip"] = archives["standard"]
    setup = change(files["boot_candidate.py"], "5e80ad682b83de91a615f6f68ea526eb2effa1d695567076ffb1d25b4780d27c",
                   kit.MANIFESTS["standard"])
    files["boot_candidate.py"] = change(setup, "e6067c238f056b41557281ce98d9522ec616fe530d36e9e420c36c5f4bdafcf4",
                                       kit.ARCHIVES["standard"])
    files["boot_lesson.py"] = change(files["boot_lesson.py"], PREFIX, NEW)
    for name in ("field_backup.py", "field_exam.py", "field_content.py"):
        files[name] = _read(HERE / name, 32768)
    files["transfer_lesson.py"] = activity(files)
    for name, raw in files.items():
        if name.endswith(".py"):
            compile(raw, name, "exec", dont_inherit=True)
    return files


BACKUP = '''
def monitor(phase):
    command = ("import runpy; lesson=runpy.run_path('transfer_lesson.py')['load_lesson'](); "
               "assert runpy.run_path('field_backup.py')['exercise'](lesson," + repr(phase) + ") is True")
    run(*USER, ROOT / ".venv/bin/python", "-IB", "-c", command, timeout=60, report=True)
    print("[field] " + phase, flush=True)
'''


def controller(common, prior):
    inputs = previous.controller(common, prior)
    code = change(inputs["controller.py"], OLD, kit.RELEASE, 2)
    code = change(code, PREFIX, NEW)
    code = change(code, 'def distribution(when):', BACKUP + '\ndef distribution(when):')
    code = change(code, "    digest = result.pop('csv_sha256')",
                  '    print("[field] " + when, flush=True)\n    digest = result.pop(\'csv_sha256\')')
    code = change(code, '    distribution("extra")', '''    monitor("baseline")
    distribution("extra")
    monitor("download")''')
    code = change(code, '    _, proof = check("source", archive, pin)', '''    monitor("change")
    archive, pin = backup()
    monitor("saved")
    _, proof = check("source", archive, pin)''')
    code = change(code, '    mark("backed-up")', '    monitor("replacement")\n    mark("backed-up")')
    # Record the exact controller identity in the per-machine trace as well as
    # on the private receipt disk, so replay rejects a different guest program.
    code = change(code, '    fields = second_host() if PRIOR else first()', '''    with DISK.open("rb") as disk:
        print("[field] program-" + disk.read(512).splitlines()[1].decode("ascii"), flush=True)
    fields = second_host() if PRIOR else first()''')
    compile(code, "controller.py", "exec", dont_inherit=True)
    return {**inputs, "controller.py": code}


def verify(common, evidence):
    _require(len(evidence) == 2 and sha256(common["Autograde-Portal-standard.zip"]).hexdigest()
             == kit.ARCHIVES["standard"], ERROR)
    report = previous.verify(common, evidence)
    for i, name in enumerate(("source", "target")):
        prior = move.decode(evidence[0], 0) if i else None
        pins = move.hashes(controller(common, prior))
        lines = evidence[i]["serial"].splitlines()
        # Validate the order of the checks relative to the service lifecycle,
        # not just the set of markers. Reject unexpected logs in public proof.
        trace = ["[boot] " + action for action in move.EVENTS[i]]
        def insert(anchor, extra):
            index = trace.index("[boot] " + anchor)
            trace[index:index] = extra

        if not i:
            insert("stopped", ["[field] before", "[publication] before-" + report["csv_sha256"]])
            insert("checked-source", ["[field] baseline", "[field] download", "[publication] stale-blocked",
                                      "[field] change", "[field] saved"])
        else:
            waits = [line for line in lines if re.fullmatch(r"Waiting for the offline clock (?:[0-9]{1,2}|1[01][0-9]|120)", line)]
            _require(len(waits) <= 1, ERROR)
            insert("blocked-copy", waits)
            insert("graded-100", ["[field] after", "[publication] after-" + report["csv_sha256"]])
            insert("backed-up", ["[field] replacement"])
        trace.insert(0, "[field] program-" + pins["controller.py"])
        trace += ["[boot] proof-" + sha256(evidence[i]["raw"].encode()).hexdigest(), "VZ OK", "STOP"]
        _require(lines == trace, ERROR)
        report[name] = pins
    report.update(release=kit.RELEASE, server_manifest=kit.MANIFESTS["standard"],
                  backup_monitor=FIELDS, personal_content=True, git_revisions=3,
                  withdrawn_exam_denied=True, student_exam_downloads=True, teacher_exam_receipts=True,
                  withdrawn_content_denied=True, stale_content_denied=True)
    return report


def replay(home, media):
    result = verify(material(media), json.loads(_read(home / "evidence.json", 65536)))
    saved = json.loads(_read(home / "verified.json", 65536))
    count = saved["temporary_file_bytes"]
    _require(type(count) is int and count > 28 << 30
             and move.encode(dict(result, temporary_file_bytes=count)) == move.encode(saved)
             and _read(home / "summary.json", 65536) == move.encode(dict(saved, scratch_removed=True)), ERROR)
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
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", type=_cli_path)
    mode.add_argument("--node", type=_cli_path)
    parser.add_argument("--output", type=_cli_path)
    args = parser.parse_args()
    if not __debug__ or bool(args.verify) == bool(args.output):
        parser.error("Use --verify RECORD or --node NODE --output NEW_DIRECTORY")
    if args.verify:
        replay(args.verify, args.media)
        print("Stored Ubuntu, instructor, student, backup and Git records match.")
        return
    home = args.output
    _require(not os.path.lexists(home), ERROR)
    with qa_run.attempt(home.with_name(home.name + "-prepare"), args.media, preserve_busy=True) as (temp, report):
        move.prepare(temp / "base", args.node)
        size = run(temp / "base", home, args.media)
        report.update(passed=True, production_approved=False, blank_disks_removed=True, temporary_file_bytes=size,
                      receipt_sha256=sha256(_read(home / "summary.json", 65536)).hexdigest())


if __name__ == "__main__":
    main()
