"""Retire unchanged local QA scratch after success, optionally including matching retries."""
import json
import os
import re
import stat
from contextlib import contextmanager, suppress
from hashlib import sha256
from secrets import token_hex

from scripts.maintenance import qa_run, verified_builds
from scripts.qa_files import _read, _require

_CHANGED = "시험 기록, 경로 또는 파일이 변경되어 작업 자료를 보존합니다."
_IDLE_ATTEMPTS = 3
_LARGE_TREE = 10_000
_INDEXING_ATTEMPTS = 20


def _snapshot(parent, name, expected):
    """Inspect metadata through the original directory, never through fixture links."""
    entries = {}

    def stamp(info):
        _require(info.st_uid == expected[2] and info.st_dev == expected[0], _CHANGED)
        return verified_builds.stamp(info)

    for base, dirs, files, fd in os.fwalk(name, dir_fd=parent, follow_symlinks=False,
                                         onerror=qa_run._propagate):
        info = os.fstat(fd)
        if not entries:
            _require(qa_run._identity(info) == expected, _CHANGED)
        entries[base] = stamp(info)
        for child in (*dirs, *files):
            entries[os.path.join(base, child)] = stamp(os.stat(child, dir_fd=fd, follow_symlinks=False))
    _require(entries, _CHANGED)
    return entries


def _encoded(record):
    return (json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def _passed(result):
    return (isinstance(result, dict) and result.get("passed") is True
            and result.get("production_approved") is False
            and not {"scratch_removed", "retained_empty_directories", "busy_scratch"} & result.keys())


def _marker(name):
    return "failed-" + name.removeprefix("work-") + ".json"


def _failure(output, parent, media, key, name, expected):
    """Bind a retry to the same private directory, inputs and complete metadata snapshot."""
    tree = _snapshot(parent, name, expected)
    binding = [str(output), qa_run._identity(os.fstat(parent)), str(media.resolve()), key, name, tree]
    return {"schema": "web-retry-v1", "retry_key": key, "scratch": name,
            "fingerprint": sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest()}


def _review(output, parent, media, key, name):
    folder = os.stat(name, dir_fd=parent, follow_symlinks=False)
    marker = output / _marker(name)
    stamp = marker.lstat()
    _require(stat.S_ISDIR(folder.st_mode) and folder.st_dev == os.fstat(parent).st_dev
             and folder.st_uid == stamp.st_uid == os.getuid() and stat.S_IMODE(stamp.st_mode) == 0o600, _CHANGED)
    identity = qa_run._identity(folder)
    failure = _failure(output, parent, media, key, name, identity)
    _require(_read(marker, 1024) == _encoded(failure), _CHANGED)
    return identity, verified_builds.stamp(stamp)


def _pending(name):
    return "pending-" + name.removeprefix("work-") + ".json"


def _ticket(output, parent, media, key, name, snapshot, prior, raw, stamp):
    # A later run must be able to prove this is the exact tree that passed,
    # even if the session is closed before the OS indexer releases it.
    binding = [str(output), qa_run._identity(os.fstat(parent)), str(media.resolve()),
               qa_run._identity(media.stat()), key, name, snapshot, prior, sha256(raw).hexdigest(), stamp]
    return {"schema": "busy-success-v1", "scratch": name,
            "fingerprint": sha256(_encoded(binding)).hexdigest()}


def _resume_current(output, parent, media, key):
    proof = output / "verified.json"
    ticket = output / "waiting.json"
    stamp, ticket_stamp = (verified_builds.stamp(p.lstat()) for p in (proof, ticket))
    raw = _read(proof, 1 << 20)
    result = json.loads(raw)
    _require(_passed(result) and _encoded(result) == raw, _CHANGED)
    data = json.loads(_read(ticket, 512))
    name = data.get("scratch") if isinstance(data, dict) else None
    _require(isinstance(name, str) and re.fullmatch(r"work-[0-9a-f]{16}", name), _CHANGED)
    entries = set(os.listdir(parent))
    previous = sorted(s for s in entries if s != name and re.fullmatch(r"work-[0-9a-f]{16}", s))
    _require(entries == {name, proof.name, ticket.name} | set(previous) | {_marker(s) for s in previous}, _CHANGED)
    prior = {s: _review(output, parent, media, key, s) for s in previous}
    current = os.stat(name, dir_fd=parent, follow_symlinks=False)
    expected = qa_run._identity(current)
    _require(stat.S_ISDIR(current.st_mode) and expected[0] == os.fstat(parent).st_dev
             and expected[2] == os.getuid() and stat.S_IMODE(current.st_mode) == 0o700, _CHANGED)
    directory = verified_builds.stamp(os.fstat(parent))

    def check():
        qa_run._available(output, parent)
        _require(output.resolve(strict=True) == output and set(os.listdir(parent)) == entries
                 and verified_builds.stamp(os.fstat(parent)) == directory, _CHANGED)
        for p, receipt, content in ((proof, stamp, raw), (ticket, ticket_stamp, _encoded(data))):
            info = p.lstat()
            _require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o600
                     and verified_builds.stamp(info) == receipt and _read(p, len(content)) == content, _CHANGED)
        _require(all(_review(output, parent, media, key, s) == prior[s] for s in previous), _CHANGED)
        tree = _snapshot(parent, name, expected)
        _require(data == _ticket(output, parent, media, key, name, tree, prior, raw, stamp), _CHANGED)

    check()
    verified_builds.wait_idle(output / name)
    check()
    verified_builds.idle(output / name)
    check()
    qa_run._discard(parent, name, expected)
    summary = dict(result, scratch_removed=True)
    qa_run._record(parent, "summary.json", summary)
    _require(verified_builds.stamp(ticket.lstat()) == ticket_stamp, _CHANGED)
    os.unlink(ticket.name, dir_fd=parent)
    if prior:
        _retire_prior(output, parent, media, key, prior, raw, stamp, _encoded(summary))
    return result


def _retire_prior(output, parent, media, key, prior, proof, proof_stamp, summary, *, resume=False):
    """Never discard failed work before *both* receipts of the fresh run are durable."""
    receipts = {output / "verified.json": proof, output / "summary.json": summary}
    stamps = {output / "verified.json": proof_stamp,
              output / "summary.json": verified_builds.stamp((output / "summary.json").lstat())}
    evidence = [(p.name, stamps[p], sha256(data).hexdigest()) for p, data in receipts.items()]
    entries = {name for work in prior for name in (work, _marker(work))}
    pending = {}

    def ticket(work):
        # A failed tree and two successful reports are not enough. Require a
        # record of the positive open-file check for this exact combination.
        binding = [key, qa_run._identity(media.stat()), work, prior[work], evidence]
        return {"schema": "busy-retry-v1", "fingerprint": sha256(_encoded(binding)).hexdigest()}

    def check(work):
        root = os.fstat(parent)
        _require(output.resolve(strict=True) == output and os.path.samestat(output.lstat(), root)
                 and root.st_uid == os.getuid() and stat.S_IMODE(root.st_mode) == 0o700
                 and set(os.listdir(parent)) == entries | {p.name for p in receipts}, _CHANGED)
        for path, raw in receipts.items():
            info = path.lstat()
            _require(info.st_uid == os.getuid() and verified_builds.stamp(info) == stamps[path]
                     and _read(path, len(raw)) == raw, _CHANGED)
        _require(_review(output, parent, media, key, work) == prior[work], _CHANGED)
        if work in pending:
            path = output / _pending(work)
            info = path.lstat()
            _require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o600
                     and verified_builds.stamp(info) == pending[work]
                     and _read(path, 512) == _encoded(ticket(work)), _CHANGED)

    if resume:
        entries.update(_pending(name) for name in prior)
        pending = {name: verified_builds.stamp((output / _pending(name)).lstat()) for name in prior}
        for name in prior:
            check(name)

    for name, (identity, marker_stamp) in prior.items():
        check(name)
        try:
            verified_builds.wait_idle(output / name)
            check(name)
            verified_builds.idle(output / name)
        except verified_builds.StillOpen:
            check(name)
            if not resume:
                qa_run._record(parent, _pending(name), ticket(name))
                entries.add(_pending(name))
                pending[name] = verified_builds.stamp((output / _pending(name)).lstat())
                check(name)
            continue
        check(name)
        qa_run._discard(parent, name, identity)
        entries.remove(name)
        markers = {_marker(name): marker_stamp}
        if resume:
            markers[_pending(name)] = pending.pop(name)
        for marker, expected in markers.items():
            info = os.stat(marker, dir_fd=parent, follow_symlinks=False)
            _require(verified_builds.stamp(info) == expected, _CHANGED)
            os.unlink(marker, dir_fd=parent)
            entries.remove(marker)
    _require(not pending, "이전 시험 사본이 사용 중입니다. 정리 기록을 보존했습니다. 같은 경로로 다시 실행하세요.")


@contextmanager
def attempt(output, media, *, retry_key=None):
    """Use fresh scratch. Keyed callers get (None, proof) after deferred cleanup only."""
    _require(os.name == "posix" and output.is_absolute() and output.resolve() == output
             and not output.is_relative_to(media.resolve()) and not media.resolve().is_relative_to(output),
             "원본 밖의 실제 경로에 새 검사 폴더를 지정하세요.")
    _require(retry_key is None or isinstance(retry_key, str) and re.fullmatch(r"[0-9a-f]{64}", retry_key),
             "재시험 입력의 SHA-256 지문을 확인하세요.")
    fresh = True
    try:
        output.mkdir(mode=0o700)
    except FileExistsError:
        if retry_key is None:
            raise
        fresh = False
    parent = os.open(output, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        prior, entries = {}, set()
        if retry_key is not None:
            import fcntl
            fcntl.flock(parent, fcntl.LOCK_EX | fcntl.LOCK_NB)
            info = os.fstat(parent)
            _require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700, _CHANGED)
            if not fresh:
                entries = set(os.listdir(parent))
                if "waiting.json" in entries:
                    yield None, _resume_current(output, parent, media, retry_key)
                    return
                names = {s for s in entries if re.fullmatch(r"work-[0-9a-f]{16}", s)}
                expected = names | {_marker(s) for s in names}
                resume = "verified.json" in entries
                if resume:
                    expected.update({"verified.json", "summary.json"} | {_pending(s) for s in names})
                _require(names and entries == expected, _CHANGED)
                prior = {s: _review(output, parent, media, retry_key, s) for s in sorted(names)}
                if resume:
                    path = output / "verified.json"
                    stamp = verified_builds.stamp(path.lstat())
                    raw = _read(path, 1 << 20)
                    result = json.loads(raw)
                    _require(_passed(result) and _encoded(result) == raw, _CHANGED)
                    _retire_prior(output, parent, media, retry_key, prior, raw, stamp,
                                  _encoded(dict(result, scratch_removed=True)), resume=True)
                    yield None, result
                    return
        qa_run._available(output, parent)
        scratch = output / ("work-" + token_hex(8))
        os.mkdir(scratch.name, 0o700, dir_fd=parent)
        expected = qa_run._identity(os.stat(scratch.name, dir_fd=parent, follow_symlinks=False))
        _require(expected[0] == os.fstat(parent).st_dev and expected[2] == os.getuid()
                 and os.fstat(parent).st_uid == os.getuid(), _CHANGED)
        result = {}
        try:
            yield scratch, result
            _require(_passed(result),
                     "평가판 검사에 통과하지 않아 작업 파일을 보존합니다.")
        except (Exception, SystemExit, KeyboardInterrupt):
            # A CLI can deliberately signal failure via SystemExit. Record
            # that attempt too, without suppressing the exit or Ctrl-C.
            if retry_key is not None:
                # Failure to write a complete marker prevents reuse, without hiding the test error.
                with suppress(Exception):
                    qa_run._available(output, parent)
                    failure = _failure(output, parent, media, retry_key, scratch.name, expected)
                    qa_run._record(parent, _marker(scratch.name), failure)
            raise
        qa_run._available(output, parent)
        snapshot = _snapshot(parent, scratch.name, expected)
        qa_run._record(parent, "verified.json", result)
        proof = output / "verified.json"
        identity = verified_builds.stamp(proof.lstat())
        directory = verified_builds.stamp(os.fstat(parent))
        raw = _encoded(result)

        def check():
            qa_run._available(output, parent)
            _require(output.resolve(strict=True) == output
                     and set(os.listdir(parent)) == {proof.name, scratch.name} | entries
                     and verified_builds.stamp(os.fstat(parent)) == directory
                     and proof.lstat().st_uid == expected[2] and verified_builds.stamp(proof.lstat()) == identity
                     and _read(proof, len(raw)) == raw
                     and _snapshot(parent, scratch.name, expected) == snapshot, _CHANGED)

        check()
        # Indexing can reopen a finished fixture between the two probes. Retry
        # both probes, never the test or the original snapshot and receipt.
        # A full checkout suite can leave indexers busy for several minutes.
        # Give it longer only for big retryable trees, and only on positive
        # open-file probes. The common idle case still needs just one pass.
        attempts = _INDEXING_ATTEMPTS if retry_key and len(snapshot) >= _LARGE_TREE else _IDLE_ATTEMPTS
        for _ in range(attempts):
            try:
                verified_builds.wait_idle(scratch)
                check()
                verified_builds.idle(scratch)
            except verified_builds.StillOpen:
                check()
                continue
            break
        else:
            if retry_key is not None:
                pending = _ticket(output, parent, media, retry_key, scratch.name, snapshot, prior, raw, identity)
                qa_run._record(parent, "waiting.json", pending)
                raise verified_builds.StillOpen(
                    "시험은 통과했습니다. 사본을 닫은 뒤 같은 경로로 실행하면 정리만 재개합니다.")
            qa_run._record(parent, "summary.json", dict(json.loads(raw), scratch_removed=False, busy_scratch=True))
            return
        check()
        qa_run._discard(parent, scratch.name, expected)
        summary = dict(json.loads(raw), scratch_removed=True)
        qa_run._record(parent, "summary.json", summary)
        if prior:
            _retire_prior(output, parent, media, retry_key, prior, raw, identity, _encoded(summary))
    finally:
        os.close(parent)
