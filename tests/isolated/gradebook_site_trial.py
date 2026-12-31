"""Retry only the two Mac site-check rehearsals. Neither trial mounts a grading workspace."""
from contextlib import contextmanager, nullcontext
import fcntl
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import signal
import stat

from scripts import build_gradebook_site as site
from scripts.check_gradebook_site import ROUTES
from scripts.delivery_signature.verify import _regular
from scripts.maintenance import stable_run
from scripts.portal_update import gradebook_release as release
from scripts.qa_files import _read, _require

HERE = Path(__file__).resolve().parent
LAB_ROOT = Path("/private/tmp")
COMPLETE = {"verified.json", "summary.json"}
ERROR = "시험 경로, 입력 파일 또는 검증 기록이 일치하지 않아 기존 자료를 보존합니다."


def _private(path):
    info = path.lstat()
    _require(path.resolve(strict=True) == path and stat.S_ISDIR(info.st_mode)
             and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700, ERROR)
    return info


@contextmanager
def _lab(args):
    output, home = args.output, args.output.parent
    _require(home.parent == LAB_ROOT and re.fullmatch(r"aglab\.[A-Za-z0-9]{8}", home.name)
             and output.name == "test", ERROR)
    original = _private(home)
    for path in (args.media, args.offline):
        _require(path.resolve(strict=True) == path and path.is_dir()
                 and not home.is_relative_to(path) and not path.is_relative_to(home), ERROR)
    fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _require(os.path.samestat(os.fstat(fd), original) and os.path.samestat(_private(home), original), ERROR)
        if os.path.lexists(output):
            _private(output)
        yield
        _require(os.path.samestat(_private(home), original), ERROR)
    finally:
        os.close(fd)


def _tree(root):
    """Hash source inputs in place, including the read-only wheel and npm mirrors."""
    _require(root.resolve(strict=True) == root and root.is_dir(), ERROR)
    result = {}

    def fail(error):
        raise error

    for base, dirs, files in os.walk(root, onerror=fail):
        parent = Path(base)
        _require(not any((parent / name).is_symlink() for name in dirs), ERROR)
        for name in files:
            path = parent / name
            with _regular(path) as (stream, _):
                result[path.relative_to(root).as_posix()] = file_digest(stream, "sha256").hexdigest()
    return sha256(stable_run._encoded(result)).hexdigest()


def _inputs(args, mode):
    _require(mode in {"install", "update"} and args.operator in {"standard", "google"}, ERROR)
    version = 1 if mode == "update" else 2
    live = dict(edition=args.operator, production_approved=False, release=site.VERSION, ok=True,
                installation="verified", routes="passed", internal=[], https=[])
    fields = dict(trial=mode, operator_zip=args.operator, image=args.image,
                  archive_sha256=release.INSTALLERS[args.operator, version],
                  source_commit=release.COMMITS[version], google_available=args.operator == "google",
                  passed=True, synthetic=True, production_approved=False, stopped=True, active_unchanged=True,
                  report_live=live)
    scripts = [Path(__file__).name, "check_gradebook_site_install.py", "check_rubric_installation.py"]
    if mode == "update":
        from scripts import build_gradebook_update as tool
        fields.update(updater_sha256=tool.PIN, target_sha256=release.INSTALLERS[args.operator, 2],
                      target_commit=release.COMMITS[2], previous_rejected=True, partial_advice=True,
                      backup_rehearsals=2, route_exit=2, https_api_status=503, proxy_unchanged=True,
                      report_recovered=live, report_partial=dict(live, ok=False, routes="failed", https=["api_route"]),
                      report_previous=dict(live, ok=False, routes="not_checked", installation="release",
                                           internal=None, https=None))
        scripts += ["check_gradebook_site_update.py", "check_progress_upgrade.py"]
    else:
        fields.update(wrong_edition_rejected=True, local_files_only=True,
                      report_stopped=dict(live, ok=False, routes="failed", https=list(ROUTES), internal=list(ROUTES)))
    inputs = dict(schema="gradebook-site-v1", trial=fields,
                  harness={name: sha256(_read(HERE / name, 64 << 10)).hexdigest() for name in scripts},
                  kit=sha256(site.files()["SHA256SUMS"]).hexdigest(),
                  media=[_tree(args.media / ("Autograde-Portal-Review-" + pin[:12]) / "candidate")
                         for pin in release.COMMITS.values()],
                  updater=_tree(args.updater.parent) if mode == "update" else None,
                  offline=[_tree(args.offline / name) for name in ("wheels", "npm/_cacache")])
    return dict(fields, trial_sha256=sha256(stable_run._encoded(inputs)).hexdigest())


def _validate(row, expected):
    _require(type(row) is dict and set(expected) <= row.keys() and "scratch_removed" not in row
             and stable_run._encoded({k: row[k] for k in expected}) == stable_run._encoded(expected), ERROR)
    payload = {k: v for k, v in row.items() if k != "result_sha256"}
    _require(row.get("result_sha256") == sha256(stable_run._encoded(payload)).hexdigest(), ERROR)


def _receipt(output, expected, *, pending=False):
    original = _private(output)
    names = set(os.listdir(output))
    _require(pending or names == COMPLETE, ERROR)

    def read(name):
        path = output / name
        info = path.lstat()
        _require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o600, ERROR)
        return _read(path, 65536)

    raw = read("verified.json")
    row = json.loads(raw)
    _validate(row, expected)
    _require(raw == stable_run._encoded(row), ERROR)
    if not pending or "waiting.json" not in names:
        _require(read("summary.json") == stable_run._encoded(dict(row, scratch_removed=True)), ERROR)
    _require(os.path.samestat(original, _private(output)) and names == set(os.listdir(output)), ERROR)
    return row


@contextmanager
def _interruptible():
    # Let existing proxy/server context managers unwind. A second termination
    # request should not interrupt those handlers.
    signals = (signal.SIGTERM, signal.SIGHUP)
    handlers = {s: signal.getsignal(s) for s in signals if signal.getsignal(s) == signal.SIG_DFL}

    def interrupt(*_):
        for sig in handlers:
            signal.signal(sig, signal.SIG_IGN)
        raise KeyboardInterrupt

    try:
        for sig in handlers:
            signal.signal(sig, interrupt)
        yield
    finally:
        for sig, previous in handlers.items():
            signal.signal(sig, previous)


@contextmanager
def attempt(args, mode, guard):
    """Reuse verified records without acquiring network ports or rebuilding the installation."""
    with _lab(args):
        expected = _inputs(args, mode)
        folder = args.output
        entries = set(os.listdir(folder)) if folder.exists() else set()
        if "verified.json" in entries:
            proof = _receipt(folder, expected, pending=entries != COMPLETE)
            if entries == COMPLETE:
                yield None, proof
                return
        else:
            proof = None
            _require(sum(name.startswith("failed-") for name in entries) < 2,
                     "두 차례 실패했습니다. 새 설치 전에 이전 시험 기록과 여유 공간을 확인하세요.")
        # Only stable_run may retire a failed work tree. It checks owner, input
        # key, tree fingerprint, open files and both durable success receipts.
        with (guard() if proof is None else nullcontext()), stable_run.attempt(
                folder, args.media, retry_key=expected["trial_sha256"]) as (scratch, row):
            if scratch is None:
                _require(proof == row, ERROR)
                yield None, row
            else:
                _require(proof is None, ERROR)
                with _interruptible():
                    yield scratch, row
                _require(_inputs(args, mode) == expected, ERROR)
                row.update(trial=mode, trial_sha256=expected["trial_sha256"])
                row["result_sha256"] = sha256(stable_run._encoded(row)).hexdigest()
                _validate(row, expected)
        _require(_receipt(folder, expected) == row, ERROR)
