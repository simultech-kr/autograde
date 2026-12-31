"""Run source and replacement Ubuntu x86-64 systems in separate disposable offline VMs."""
from argparse import ArgumentParser
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
from first_x86_payload import BUS, ERROR, common, controller, machine, materials, move, observe, runtime
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read, _require
from scripts.maintenance import stable_run, verified_builds


def pins(files, prior, edition):
    return [move.hashes(controller(files, item, edition)) for item in (None, prior)]


def verified(edition, files, evidence, logs, size):
    from first_x86_verify import decode, verify
    _require(len(evidence) == 2 and len(logs) == 2 and type(size) is int and 455 << 20 < size < 560 << 20, ERROR)
    for pin in logs:
        _require(type(pin) is str and len(pin) == 64 and bytes.fromhex(pin).hex() == pin, ERROR)
    prior = decode(evidence[0], 0)
    data = verify(edition, evidence, pins(files, prior, edition))
    return dict(data, os_builder=move.hashes({**machine(), "dbus-setup": BUS.encode()}), node_sha256=runtime.NODE_PIN,
                dbus_package="1.14.10-4ubuntu4.2", installer_system_bus=True,
                console_sha256=logs, temporary_file_bytes=size)


def receipt(folder, edition, files, *, waiting=False):
    raw = _read(folder / "verified.json", 1 << 20)
    record = json.loads(raw, object_pairs_hook=_unique)
    data = verified(edition, files, record["evidence"], record["console_sha256"], record["temporary_file_bytes"])
    _require(raw == move.encode(data), ERROR)
    if not waiting:
        _require(_read(folder / "summary.json", 1 << 20) == move.encode(dict(data, scratch_removed=True)), ERROR)
    return raw, [json.loads(e["raw"]) for e in data["evidence"]]


def read(folder, edition, files):
    _require(folder.resolve(strict=True) == folder and set(os.listdir(folder)) == {"verified.json", "summary.json"}, ERROR)
    raw, rows = receipt(folder, edition, files)
    print(edition, "AMD64 verified", sha256(raw).hexdigest(), flush=True)
    return rows


def retry_key(edition, builder, files, work):
    return sha256(move.encode([common.FIRST_CLASS, edition, runtime.NODE_PIN, move.hashes(builder),
                               move.hashes(files), str(work)])).hexdigest()


def run_one(folder, media, work, node, edition):
    files = materials(media, edition)
    if node and (not (folder / "summary.json").exists() or list(folder.glob("pending-*.json"))):
        runtime.check_runtime(node)
        identity = runtime.profile.trusted(work)
        builder = machine()
        retry = retry_key(edition, builder, files, work)
        with stable_run.attempt(folder, media, retry_key=retry) as (scratch, proof):
            if scratch is not None:
                first, prior, transfer, a = observe(work, scratch / "source", node, controller(files, None, edition), 0)
                target = controller(files, prior, edition)
                target["transfer.tar.gz"] = transfer
                second, _, _, b = observe(work, scratch / "replacement", node, target, 1)
                _require(identity == runtime.profile.trusted(work) and builder == machine()
                         and files == materials(media, edition), ERROR)
                runtime.check_runtime(node)
                size = sum(p.stat().st_size for p in scratch.rglob("*") if p.is_file())
                proof.update(verified(edition, files, [first, second], [a, b], size))
    return read(folder, edition, files)


def cleanup_state(folder):
    """Admit only complete receipts or the two exact deferred-cleanup layouts."""
    _require(folder.resolve(strict=True) == folder and folder.is_dir(), ERROR)
    entries = set(os.listdir(folder))
    names = {name for name in entries if re.fullmatch(r"work-[0-9a-f]{16}", name)}
    waiting = "waiting.json" in entries
    if waiting:
        current = json.loads(_read(folder / "waiting.json", 512), object_pairs_hook=_unique)
        _require(isinstance(current, dict) and isinstance(current.get("scratch"), str)
                 and current["scratch"] in names, ERROR)
        others = names - {current["scratch"]}
        expected = {"verified.json", "waiting.json"} | names | {stable_run._marker(n) for n in others}
    else:
        expected = {"verified.json", "summary.json"} | names | {
            marker for n in names for marker in (stable_run._marker(n), stable_run._pending(n))}
    _require(entries == expected, ERROR)
    targets = [folder / n for n in sorted(names)]
    _require(all(stat.S_ISDIR(p.lstat().st_mode) and p.lstat().st_uid == os.getuid() for p in targets), ERROR)
    return waiting, targets


def retire(media, output, work, fd, wait):
    """Finish existing successful trials only. Never start a builder, guest or missing edition."""
    existing = set(os.listdir(fd))
    _require(existing and existing <= set(common.EDITIONS), ERROR)
    plans, rows = [], []
    for edition in sorted(existing):
        folder = output / edition
        waiting, targets = cleanup_state(folder)
        files = materials(media, edition)
        raw, pair = receipt(folder, edition, files, waiting=waiting)
        rows.extend(pair)
        plans.append((folder, edition, waiting, targets, raw, retry_key(edition, machine(), files, work)))
    _require(all(len({row[k] for row in rows}) == len(rows) for k in ("boot", "machine", "cert")), ERROR)
    deadline = time.monotonic() + wait
    for folder, edition, waiting, targets, raw, key in plans:
        while any(verified_builds._open_names(p) for p in targets):
            left = deadline - time.monotonic()
            if left <= 0:
                raise verified_builds.StillOpen("시험 사본이 사용 중입니다. 같은 경로에서 --cleanup을 다시 실행하세요.")
            time.sleep(min(left, 60))
        _require(set(os.listdir(fd)) == existing and os.path.samestat(os.fstat(fd), output.lstat())
                 and cleanup_state(folder) == (waiting, targets), ERROR)
        files = materials(media, edition)
        _require(receipt(folder, edition, files, waiting=waiting)[0] == raw
                 and retry_key(edition, machine(), files, work) == key, ERROR)
        if targets:
            # The keyed guard revalidates the original receipt, retry tickets,
            # file identities, metadata snapshots and open handles before deletion.
            with stable_run.attempt(folder, media, retry_key=key) as (scratch, _):
                _require(scratch is None, ERROR)
        _require(cleanup_state(folder) == (False, []) and receipt(folder, edition, files)[0] == raw, ERROR)
        print(edition, "AMD64 cleanup complete. No guests started.", flush=True)


def finish_edition(media, output, work, node, edition, fd):
    """Wait briefly for a completed trial to become idle, never re-run the trial."""
    folder = output / edition

    def deferred():
        return (folder / "waiting.json").is_file() or any(folder.glob("pending-*.json"))

    if not deferred():
        previous = set(folder.glob("failed-*.json"))
        try:
            return run_one(folder, media, work, node, edition)
        except ValueError:
            # A busy old attempt can be signalled *after* summary.json was written.
            # Installation errors have no cleanup ticket and must still propagate.
            if not deferred():
                # Only compact a new failed synthetic source, inside our own
                # ignored build tree. Keep the original failure visible.
                if (edition == "standard" and output.is_relative_to(HERE.parents[2] / "build")
                        and len(set(folder.glob("failed-*.json")) - previous) == 1):
                    try:
                        from first_x86_compaction import compact
                        rows = compact(output, media, work, node, edition, apply=True)
                        print("Verified failure records:", len(rows), "kept privately. Trial still failed.", flush=True)
                    except Exception as error:
                        print("Failure compaction not completed:", type(error).__name__, flush=True)
                raise
    print(edition, "verified trial awaiting cleanup. Waiting up to 300 seconds.", flush=True)
    retire(media, output, work, fd, 300)
    return read(folder, edition, materials(media, edition))


def run(media, output, work=None, node=None, *, verify=False, cleanup=False, wait=0):
    _require(media.resolve(strict=True) == media and output.resolve() == output and not output.is_relative_to(media)
             and not media.is_relative_to(output), ERROR)
    _require(not (verify and cleanup) and type(wait) is int and 0 <= wait <= 86400 and (cleanup or not wait), ERROR)
    if verify:
        _require(not node and not work, ERROR)
    else:
        _require(work and work.resolve(strict=True) == work and work.is_dir()
                 and (node is not None and node.resolve(strict=True) == node or cleanup and node is None)
                 and not output.is_relative_to(work) and not work.is_relative_to(output), ERROR)
        if not cleanup:
            output.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(output, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        if not verify:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _require(os.fstat(fd).st_uid == os.getuid() and not os.fstat(fd).st_mode & 0o077, ERROR)
        _require(set(os.listdir(fd)) <= set(common.EDITIONS), ERROR)
        if cleanup:
            if node is not None:
                runtime.check_runtime(node)
            return retire(media, output, work, fd, wait)
        rows = []
        for edition in common.EDITIONS:
            if verify:
                rows.extend(read(output / edition, edition, materials(media, edition)))
            else:
                rows.extend(finish_edition(media, output, work, node, edition, fd))
        _require(all(len({row[k] for row in rows}) == 4 for k in ("boot", "machine", "cert"))
                 and os.path.samestat(os.fstat(fd), output.lstat()), ERROR)
        print("Four independent Ubuntu AMD64 guests, both editions, no production approval.")
    finally:
        os.close(fd)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "output", "work", "node"):
        parser.add_argument("--" + name, type=_cli_path, required=name in ("media", "output"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--cleanup", action="store_true", help="Retire verified copies with --work, without booting")
    parser.add_argument("--wait", type=int, default=0, help="Seconds to wait for busy copies with --cleanup (0–86400)")
    _require(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, ERROR)
    os.umask(0o077)
    run(**vars(parser.parse_args()))
