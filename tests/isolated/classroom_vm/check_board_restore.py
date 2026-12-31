"""Move a synthetic current classroom between distinct, network-isolated Ubuntu ARM64 guests."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
import check_field_trial as field
from scripts import build_board_restore_setup as recovery, build_publication_operations as kit
from scripts.institution_receiving.receive import _write
from scripts.maintenance import qa_run, stable_run
from scripts.portal_installer import restore_setup
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_boot import reboot_check
from scripts.ubuntu_release import BOARD, resolve

# Keep older transports byte-identical. Both hosts now use the current
# installer and the target uses a separate utility with an explicit source pin.
move = field._private_module("check_server_move")
move.receiving = move.controller
suite = field._private_module("check_transfer_review")
suite.move = move
legacy = field._private_module("check_publication_move")
legacy.previous = suite
legacy.move = move
change = legacy.change
PROFILE = resolve(BOARD)
EDITIONS = ("standard", "google")
ERROR = "Check the source, stopped replacement, three signed-off report hashes and subsequent resubmission."


def material(media, edition):
    _require(edition in EDITIONS, ERROR)
    manifest = PROFILE.manifests[edition]
    portal = f"Autograde-Portal-{edition}.zip"
    files = kit.tools(release=BOARD)
    _require(kit.publish(media, media / (PROFILE.kit + ".zip"), True, release=BOARD) == PROFILE.operations, ERROR)
    files[portal] = kit.reviewed(media, release=BOARD)[edition]
    files["Autograde-Install.pyz"] = recovery.installer.build(release=BOARD)
    files["Autograde-Runtime-arm64.zip"] = recovery.installer.runtime(media, "arm64")
    files[recovery.NAME] = recovery.build()
    _require(files[recovery.NAME] == _read(media / recovery.NAME, 1 << 20), ERROR)
    for name in ("offline_install_guest.py", "field_backup.py", "field_exam.py", "field_content.py",
                 "board_restore_lesson.py"):
        files[name] = _read(HERE / name, 32768)
    program = change(_read(HERE / "board_restore_candidate.py", 32768), "BOARD_EDITION", edition)
    files["boot_candidate.py"] = change(program, "BOARD_MANIFEST", manifest)
    lesson = change(_read(HERE / "boot_lesson.py", 32768), legacy.PREFIX, manifest[:16])
    if edition == "google":
        lesson = change(change(lesson, "server-standard", "server-google"), "standard.pem", "google.pem")
    files["boot_lesson.py"] = change(lesson, '        HANDOVER.unlink()', '''        import runpy
        assert runpy.run_path("board_restore_lesson.py")["resubmitted"](saved)
        HANDOVER.unlink()''')
    files["transfer_lesson.py"] = change(legacy.activity(files), "        result = semester(teacher, base)",
        '''        assert runpy.run_path("board_restore_lesson.py")["watch"](teacher, base, handover["assignment"], phase)
        result = semester(teacher, base)''')
    files["transfer_lesson.py"] = change(files["transfer_lesson.py"], 'in (__file__, "boot_lesson.py", "field_exam.py", "field_content.py"):',
        'in (__file__, "boot_lesson.py", "field_exam.py", "field_content.py", "board_restore_lesson.py"):')
    for name, raw in files.items():
        if name.endswith(".py"):
            compile(raw, name, "exec", dont_inherit=True)
    return files


def controller(files, prior, edition):
    payload = legacy.controller(files, prior)
    code = change(payload["controller.py"], kit.RELEASE, BOARD, 2)
    code = change(code, legacy.NEW, PROFILE.manifests[edition][:16])
    # Only successful Autograde-Transfer reports contain the public schema.
    # The failed probes, classroom tree, account material and transfer archive
    # never become part of the exported evidence.
    code = change(code, '    mark("checked-" + phase)', '''    body = report.read_bytes()
    assert len(body) < 2048 and body.endswith(b"\\n") and body.count(b"\\n") == 1
    print("[report]", phase, reply["report_sha256"], body[:-1].decode("ascii"), flush=True)
    mark("checked-" + phase)''')
    code = change(code, '    response = run(*USER, PY, "-ISB", "boot_candidate.py", timeout=1050, report=True)',
                        '    response = run(*USER, PY, "-ISB", "boot_candidate.py", PRIOR["proof"], timeout=1050, report=True)')
    if edition == "google":
        code = change(change(code, "server-standard", "server-google"), "standard.pem", "google.pem")
        code = change(code, 'reply["edition"] == "standard"', 'reply["edition"] == "google"')
        code = change(code, '    check("restored", archive, pin, receipt)', '''    check("restored", archive, pin, receipt)
    run(*USER, PY, "-ISB", "boot_candidate.py", "configure-google", report=True)''')
    compile(code, "controller.py", "exec", dont_inherit=True)
    payload["controller.py"] = code
    return payload


def reports(evidence, edition):
    """Only these fixed synthetic report fields can be saved outside the private trial."""
    approved = {}
    traces = [row["serial"].splitlines() for row in evidence]
    for phase, index in (("source", 0), ("target", 1), ("restored", 1)):
        lines = traces[index]
        marker = lines.index("[boot] checked-" + phase)
        _require(marker > 0, ERROR)
        prefix, name, pin, body = lines[marker - 1].split(" ", 3)
        obj = json.loads(body)
        encoded = reboot_check.encode(obj)
        _require(prefix == "[report]" and phase == name and sha256(encoded).hexdigest() == pin
                 and encoded == (body + "\n").encode() and set(obj) == {"version", "transfer", "publications"}
                 and type(obj["version"]) is int and obj["version"] == 2, ERROR)
        transfer, publications = obj["transfer"], obj["publications"]
        _require(set(publications) == restore_setup.GROUPS and all(map(restore_setup.is_pin, publications.values()))
                 and set(transfer) == {"schema", "phase", "installation", "archive", "source_check", "content",
                                       "machine", "origin", "counts", "production_approved"}
                 and all(restore_setup.is_pin(transfer[k]) for k in
                         ("machine", "origin", "archive", "content", "source_check")), ERROR)
        if index == 0:
            proof = move.decode(evidence[0], 0)
            first = transfer
            _require(proof["proof"] == pin and proof["archive"] == first["archive"]
                     and first["machine"] == first["origin"] and first["phase"] == "source"
                     and first["production_approved"] is False and type(first["schema"]) is int and first["schema"] == 1
                     and move.encode(first["counts"]) == move.encode(dict(receipts=1, results=1, published=1)), ERROR)
            inst = first["installation"]
            _require(set(inst) == {"edition", "release", "cpu", "rubrics", "configuration"}
                     and inst["release"] == BOARD and inst["edition"] == edition and inst["cpu"] == "arm64"
                     and type(inst["rubrics"]) is bool and restore_setup.is_pin(inst["configuration"]), ERROR)
        else:
            if phase == "target":
                target = transfer["machine"]
            _require(first["origin"] != target and move.encode(obj) == move.encode(dict(
                approved["source"], transfer=dict(first, machine=target, phase=phase))), ERROR)
        approved[phase] = obj
    return approved


def verify(files, evidence, edition):
    _require(type(evidence) is list and len(evidence) == 2, ERROR)
    issued = reports(evidence, edition)
    result = suite.verify(files, evidence)
    original = move.decode(evidence[0], 0)
    for i, label in enumerate(("source", "target")):
        pins = move.hashes(controller(files, original if i else None, edition))
        lines = evidence[i]["serial"].splitlines()
        expected = ["[boot] " + item for item in move.EVENTS[i]]

        def before(point, *items):
            at = expected.index("[boot] " + point)
            expected[at:at] = items

        if i == 0:
            before("stopped", "[field] before", "[publication] before-" + result["csv_sha256"])
            before("checked-source", "[field] baseline", "[field] download", "[publication] stale-blocked",
                   "[field] change", "[field] saved")
        else:
            wait = [s for s in lines if re.fullmatch("Waiting for the offline clock (?:[0-9]{1,2}|1[01][0-9]|120)", s)]
            _require(len(wait) <= 1, ERROR)
            before("blocked-copy", *wait)
            before("graded-100", "[field] after", "[publication] after-" + result["csv_sha256"])
            before("backed-up", "[field] replacement")
        for phase in (("source",) if not i else ("target", "restored")):
            data = reboot_check.encode(issued[phase])
            before("checked-" + phase, f"[report] {phase} {sha256(data).hexdigest()} {data[:-1].decode()}")
        expected.insert(0, "[field] program-" + pins["controller.py"])
        expected += ["[boot] proof-" + sha256(evidence[i]["raw"].encode()).hexdigest(), "VZ OK", "STOP"]
        _require(lines == expected, ERROR)
        result[label] = pins
    result.update(edition=edition, release=BOARD, server_manifest=PROFILE.manifests[edition],
                  reports=move.hashes({k: reboot_check.encode(v) for k, v in issued.items()}),
                  offline_restore_setup=True, empty_pending=True, incorrect_pin_refused=True,
                  duplicate_install_refused=True, pending_start_refused=True, synthetic_google_config=edition == "google",
                  exam_withdrawal=True, content_revisions=3, board_enrolled=2, board_submitted=1, board_accepted=2,
                  board_resubmitted=[0, 0, 1], published_latest=[60, 60, 100], best=[60, 60, 100],
                  scoped_board=True, revoked_teacher_cookie=True, backup_monitor=legacy.FIELDS)
    return result


def record(home, media, edition):
    data = _read(home / "evidence.json", 65536)
    evidence = json.loads(data)
    _require(move.encode(evidence) == data, ERROR)
    report = verify(material(media, edition), evidence, edition)
    cleaned = home / "trial"
    saved = json.loads(_read(cleaned / "verified.json", 65536))
    size = saved["temporary_file_bytes"]
    _require(type(size) is int and size > (28 << 30)
             and move.encode(dict(report, temporary_file_bytes=size)) == move.encode(saved)
             and _read(cleaned / "summary.json", 65536) == move.encode(dict(saved, scratch_removed=True))
             and {p.name for p in cleaned.iterdir()} == {"verified.json", "summary.json"}, ERROR)
    return sha256(_read(cleaned / "summary.json", 65536)).hexdigest()


def execute(media, base, home, edition):
    files = material(media, edition)
    blank, before = move.inspect_blank(base)
    home.mkdir(mode=0o700)
    with stable_run.attempt(home / "trial", media) as (temp, proof):
        first, prior, data = move.observe(blank, temp, controller(files, None, edition), 0)
        payload = controller(files, prior, edition)
        payload["transfer.tar.gz"] = data
        second, _, _ = move.observe(blank, temp, payload, 1)
        _require(material(media, edition) == files and move.inspect_blank(base)[1] == before, ERROR)
        raw = move.encode([first, second])
        proof.update(verify(files, json.loads(raw), edition))
        proof.update(temporary_file_bytes=sum(p.stat().st_size for p in temp.rglob("*") if p.is_file()))
        _write(home / "evidence.json", raw)
        _require(_read(home / "evidence.json", 65536) == raw, ERROR)
    pin = record(home, media, edition)
    _require(move.inspect_blank(base)[1] == before, ERROR)
    print(edition, "60 to 100 · verified backup and temporary disk removal", flush=True)
    return pin


def run(media, output, node=None, *, check=False):
    _require(output.resolve() == output and not output.is_relative_to(media.resolve())
             and not media.resolve().is_relative_to(output), ERROR)
    prep = output / "prep"
    if not check:
        _require(sys.platform == "darwin" and os.uname().machine == "arm64" and node
                 and node.resolve(strict=True) == node, ERROR)
        move.boot.vm.base.precheck(output.parent)
        output.mkdir(mode=0o700)
        for ed in EDITIONS:
            files = material(media, ed)
            controller(files, None, ed)
            controller(files, dict(transfer="1"*64, archive="2"*64, proof="3"*64), ed)
        del files
        with stable_run.attempt(prep, media) as (work, report):
            base = work / "base"
            move.prepare(base, node)
            before = move.inspect_blank(base)[1]
            pins = {}
            for ed in EDITIONS:
                _require(move.inspect_blank(base)[1] == before, ERROR)
                pins[ed] = execute(media, base, output / ed, ed)
            _require(move.inspect_blank(base)[1] == before, ERROR)
            size = field.release_disks(base, before)
            report.update(passed=True, synthetic=True, release=BOARD, production_approved=False,
                          blank_disks_removed=True, blank_images_prepared=1, trials=pins, temporary_file_bytes=size)
    proof = json.loads(_read(prep / "verified.json", 8192))
    size = proof["temporary_file_bytes"]
    pins = {ed: record(output / ed, media, ed) for ed in EDITIONS}
    expected = dict(passed=True, synthetic=True, release=BOARD, production_approved=False,
                    blank_disks_removed=True, blank_images_prepared=1, trials=pins, temporary_file_bytes=size)
    _require(type(size) is int and size > 14 << 30 and move.encode(expected) == move.encode(proof), ERROR)
    final = _read(prep / "summary.json", 8192)
    _require(final in (move.encode(dict(expected, scratch_removed=True)),
                       move.encode(dict(expected, scratch_removed=False, busy_scratch=True))), ERROR)
    print("Both cold transfers verified. Preparation scratch removed:", json.loads(final)["scratch_removed"])


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "output"):
        cli.add_argument("--" + key, required=True, type=_cli_path)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--node", type=_cli_path)
    mode.add_argument("--verify", dest="check", action="store_true")
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use python3.12 -ISB as a regular user")
    os.umask(0o077)
    run(**vars(cli.parse_args()))
