"""Verify new Ubuntu classroom servers and restore each into a different VM without the source disk."""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
from first_class_payload import (EDITIONS, ERROR, EVENTS, FIRST_CLASS, PROFILE, controller,
                                 field, lesson, material, move)
from scripts.institution_receiving.receive import _write
from scripts.maintenance import stable_run, verified_builds
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_boot.reboot_check import encode


def replay_module():
    # Validate exactly the same five receipts as the prior disaster drill. Set
    # only the release constant in a private copy, never the shared validator.
    trial = field._private_module("check_emergency")
    spec = importlib.util.spec_from_file_location("scripts.portal_installer._first_class_report",
                                                  trial.emergency.__file__)
    model = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(model)
    model.RELEASE = trial.BOARD = FIRST_CLASS
    trial.emergency = model
    trial.move = move
    return trial


def decode(evidence, step):
    _require(step in (0, 1) and set(evidence) == {"raw", "serial"}, ERROR)
    raw = evidence["raw"].encode()
    _require(0 < len(raw) < 8192, "Ubuntu 시험이 완료되지 않았습니다. 해당 회차의 serial.log를 확인하세요.")
    row = json.loads(raw)
    pins = {"boot", "machine", "cert", "transfer"}
    if not step:
        pins |= {"archive", "proof"}
        _require(type(row["length"]) is int and 0 < row["length"] < move.LIMIT - move.OFFSET, ERROR)
    else:
        _require(type(row["checked_receipts"]) is int and row["checked_receipts"] == 2, ERROR)
    steps = [line[7:] for line in evidence["serial"].splitlines() if line.startswith("[boot] ")]
    _require(set(row) == pins | {"systemd", "score", "docker", "checked_receipts" if step else "length"}
             and all(re.fullmatch("[0-9a-f]{64}", row[key]) for key in pins)
             and re.fullmatch(r"\d{1,3}\.\d{1,3}\.\d{1,3}", row["docker"]) and row["systemd"] == 255
             and row["score"] == (100, 60)[step]
             and raw == json.dumps(row, sort_keys=True, separators=(",", ":")).encode()
             and steps == EVENTS[step] + ["proof-" + sha256(raw).hexdigest()]
             and evidence["serial"].splitlines()[-2:] == ["VZ OK", "STOP"], ERROR)
    return row


move.decode = decode


def verify(files, edition, evidence):
    _require(len(evidence) == 2, ERROR)
    a, b = [decode(row, i) for i, row in enumerate(evidence)]
    _require(a["transfer"] == b["transfer"] and a["docker"] == b["docker"]
             and all(a[key] != b[key] for key in ("boot", "cert", "machine")), ERROR)
    docs = replay_module().reports(evidence, edition)
    pins = move.hashes({k: encode(v) for k, v in docs.items()})
    inputs = []
    for step, row in enumerate(evidence):
        hashes = move.hashes(controller(files, a if step else None, edition))
        inputs.append(hashes)
        lines = row["serial"].splitlines()
        expected = ["[field] program-" + hashes["controller.py"]]
        for event in EVENTS[step]:
            if event.startswith("graded-"):
                data = json.dumps(lesson(edition, step), sort_keys=True, separators=(",", ":"))
                expected.append("[lesson] " + data)
            if event == "blocked-reserve":
                waits = [s for s in lines if re.fullmatch(r"Waiting for the offline clock (\d{1,2}|1[01]\d|120)", s)]
                _require(len(waits) <= 1, ERROR)
                expected.extend(waits)
            phase = {"checked-source": "source", "sealed": "reserve", "rehearsed": "rehearse",
                     "restored": "restore", "verified": "verify"}.get(event)
            if phase:
                tag = "[report]" if phase == "source" else "[recovery]"
                expected.append(f"{tag} {phase} {pins[phase]} {encode(docs[phase])[:-1].decode()}")
            expected.append("[boot] " + event)
        expected.extend(["[boot] proof-" + sha256(row["raw"].encode()).hexdigest(), "VZ OK", "STOP"])
        _require(expected == lines, ERROR)
    return dict(passed=True, synthetic=True, production_approved=False, physical_server_verified=False,
                actual_google_signin=False, edition=edition, release=FIRST_CLASS, guests=2,
                source_data_transferred=False, simulated_access_review=True, source_manifest=PROFILE.manifests[edition],
                system="Ubuntu 24.04 ARM64", interfaces=["lo"], distinct_machines=True, distinct_certificates=True,
                docker=a["docker"], systemd=a["systemd"], verified_receipts=b["checked_receipts"],
                admin_resumed=True, pending_start_refused=True, previous_best=100, current=60,
                steps=EVENTS, os_builder=move.hashes(move.template()), inputs=inputs, reports=pins, evidence=evidence)


def pending_work(path):
    entries = {p.name for p in path.iterdir()}
    names = {n for n in entries if re.fullmatch(r"work-[a-f0-9]{16}", n)}
    _require(entries == {"verified.json", "summary.json"} | names
             | {kind + "-" + n[5:] + ".json" for kind in ("failed", "pending") for n in names}, ERROR)
    return [path / n for n in sorted(names)]


def record(path, files, edition, *, archived=True):
    result = json.loads(_read(path / "summary.json", 1 << 20))
    size = result["temporary_file_bytes"]
    _require(type(size) is int and size > 28 << 30, ERROR)
    validated = verify(files, edition, result["evidence"])
    expected = dict(validated, temporary_file_bytes=size)
    _require(_read(path / "verified.json", 1 << 20) == move.encode(expected)
             and _read(path / "summary.json", 1 << 20) == move.encode(dict(expected, scratch_removed=True))
             and (not pending_work(path) or not archived), ERROR)
    return sha256(move.encode(result)).hexdigest()


def blank_identity(home):
    blank, stamps = move.inspect_blank(home / "base")
    identity = move.encode({p.name: list(stamp) for p, stamp in stamps.items()})
    _require(_read(home / "blank.json", 8192) == identity, ERROR)
    return blank, stamps


def retry_key(edition, blank):
    return sha256(move.encode([FIRST_CLASS, edition, PROFILE.installer, PROFILE.archives[edition],
                               move.hashes(move.template()), str(blank)])).hexdigest()


def scratch_bytes(scratch):
    return sum(p.stat().st_size for p in scratch.rglob("*") if p.is_file())


@contextmanager
def defer_busy_prior(folder):
    # stable_run reports a busy *previous* tree only after writing both
    # successful receipts and its busy ticket. Never defer a busy current
    # run, a changed snapshot, or a failure to inspect open files.
    try:
        yield
    except ValueError as exc:
        if (type(exc) is not ValueError
                or exc.args != ("이전 시험 사본이 사용 중입니다. 정리 기록을 보존했습니다. 같은 경로로 다시 실행하세요.",)
                or not pending_work(folder)):
            raise


def execute(home, media, edition, check):
    files = material(media, edition)
    folder = home / edition
    if not check and not (folder / "summary.json").exists():
        blank, before = blank_identity(home)
        retry = retry_key(edition, blank)
        with defer_busy_prior(folder), stable_run.attempt(folder, media, retry_key=retry) as (scratch, proof):
            if scratch is not None:
                print("Fresh and replacement", edition, flush=True)
                first, prior, transfer = move.observe(blank, scratch, controller(files, None, edition), 0)
                second = controller(files, prior, edition)
                second["transfer.tar.gz"] = transfer
                after, _, _ = move.observe(blank, scratch, second, 1)
                _require(blank_identity(home)[1] == before and material(media, edition) == files, ERROR)
                proof.update(verify(files, edition, [first, after]))
                proof["temporary_file_bytes"] = scratch_bytes(scratch)
    pin = record(folder, files, edition, archived=check)
    if not check and pending_work(folder):
        # Re-enter the keyed storage guard before accepting a deferred trial.
        # This validates every failed snapshot and its ticket against the
        # receipts above, including work left by an earlier --resume.
        blank, _ = blank_identity(home)
        with defer_busy_prior(folder), stable_run.attempt(
                folder, media, retry_key=retry_key(edition, blank)) as (scratch, _):
            _require(scratch is None, ERROR)
        _require(record(folder, files, edition, archived=False) == pin, ERROR)
    print("Verified", edition, pin, flush=True)
    return pin


def check_result(home, pins):
    raw = _read(home / "result.json", 8192)
    size = json.loads(raw)["blank_logical_bytes"]
    _require(type(size) is int and size > 14 << 30 and raw == move.encode(dict(
        passed=True, production_approved=False, release=FIRST_CLASS, editions=pins, guests=4,
        blank_logical_bytes=size, blank_disks_removed=True, trial_disks_removed=True,
        source_data_transferred=False)), ERROR)
    print("Ubuntu rehearsal verified", sha256(raw).hexdigest(), flush=True)


def retire(home, media, pins, wait):
    """Only recheck old failed copies, never allocate or boot a new disk."""
    import time
    blank = Path(_read(home / "base/path", 4096).decode())
    _require(blank.parent == home / "base" and re.fullmatch(r"autograde-classroom\.[A-Za-z0-9]{6}", blank.name)
             and blank.resolve(strict=True) == blank and not list(blank.iterdir()), ERROR)
    deadline = time.monotonic() + wait
    for edition in EDITIONS:
        path = home / edition
        while targets := pending_work(path):
            if any(verified_builds._open_names(target) for target in targets):
                left = deadline - time.monotonic()
                if left <= 0:
                    raise verified_builds.StillOpen("이전 사본이 사용 중입니다. 같은 경로에 --cleanup을 사용하세요.")
                time.sleep(min(left, 60))
                continue
            _require(record(path, material(media, edition), edition, archived=False) == pins[edition], ERROR)
            # The storage guard checks both durable receipts, file identities,
            # the prior snapshot, its busy ticket, and open handles again.
            with stable_run.attempt(path, media, retry_key=retry_key(edition, blank)) as (scratch, _):
                _require(scratch is None, ERROR)
            _require(record(path, material(media, edition), edition) == pins[edition], ERROR)
            print("Retired previous trial", edition, flush=True)


def run(media, output, *, node=None, resume=None, check=False, cleanup=False, wait=0):
    import fcntl
    import stat
    _require(media.is_absolute() and media.resolve(strict=True) == media
             and output.is_absolute() and output.resolve() == output
             and not output.is_relative_to(media) and not media.is_relative_to(output), ERROR)
    _require(0 <= wait <= 86400 and (not check or wait == 0), ERROR)
    if check:
        # Public receipts may be in a read-only checkout. Never require a
        # private work directory, a writable lock, Node or a VM on replay.
        pins = {ed: execute(output, media, ed, True) for ed in EDITIONS}
        return check_result(output, pins)
    if not cleanup:
        move.boot.vm.base.precheck(output.parent)
    if node:
        _require(node.resolve(strict=True) == node, ERROR)
        output.mkdir(mode=0o700)
    fd = os.open(output, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current = os.fstat(fd)
        _require(current.st_uid == os.getuid() and stat.S_IMODE(current.st_mode) == 0o700, ERROR)
        marker = output / "blank.json"
        if node:
            move.prepare(output / "base", node)
            _, stamp = move.inspect_blank(output / "base")
            _write(marker, move.encode({p.name: list(row) for p, row in stamp.items()}))
            print("Prepared · --resume", sha256(_read(marker, 8192)).hexdigest(), flush=True)
        if cleanup:
            pins = {ed: record(output / ed, material(media, ed), ed, archived=False) for ed in EDITIONS}
            check_result(output, pins)
            retire(output, media, pins, wait)
            return
        _require(not os.path.lexists(output / "result.json")
                 and (node or sha256(_read(marker, 8192)).hexdigest() == resume), ERROR)
        blank, stamp = blank_identity(output)
        pins = {ed: execute(output, media, ed, False) for ed in EDITIONS}
        _require(os.path.samestat(current, output.lstat()) and blank_identity(output) == (blank, stamp), ERROR)
        size = field.release_disks(output / "base", stamp)
        _require(not list(blank.iterdir()), ERROR)
        _write(output / "result.json", move.encode(dict(
            passed=True, production_approved=False, release=FIRST_CLASS, editions=pins, guests=4,
            blank_logical_bytes=size, blank_disks_removed=True, trial_disks_removed=True,
            source_data_transferred=False)))
        check_result(output, pins)
        retire(output, media, pins, wait)
    finally:
        os.close(fd)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "output"):
        parser.add_argument("--" + name, required=True, type=_cli_path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--node", type=_cli_path)
    mode.add_argument("--resume", metavar="BLANK_SHA256")
    mode.add_argument("--verify", dest="check", action="store_true")
    mode.add_argument("--cleanup", action="store_true", help="Only retire previous, verified pending copies")
    parser.add_argument("--wait", type=int, default=0, help="Wait up to this many seconds for busy previous copies")
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as a regular user.")
    os.umask(0o077)
    run(**vars(parser.parse_args()))
