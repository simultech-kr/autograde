"""Exercise the Mac classroom ZIP in disposable student sessions on two installed loopback portals."""
import argparse
import json
import os
import platform
import re
import runpy
import subprocess
import sys
import time
import traceback
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_python_mac_desktop as desktop
from check_mac_pair import (
    ROOT,
    Installation,
    RunnerImageAvailabilityChecker,
    _cli_path,
    _digest,
    _read,
    _signature,
    _size,
    check_ports,
    exclusive_rehearsal,
    exercise_seat,
    normalize_runner_image,
    qa_run,
    verified_builds,
)
from check_teacher_delivery import GUARDED, IMAGE, _visible_score
from classroom_receipt_link import Link

from scripts.build_portal_candidate import verify
from scripts.ide.build_macos_seat import EXTENSIONS, VERSION
from scripts.ide.check_macos_progress import BUILTIN, _compare, _contents


class Turnover:
    """Use the normal close-window command. Never send keys to the OS or an installed profile."""

    def __init__(self, output):
        self.output = output
        self.link = Link(guarded=True)
        self.signed_out = self.closed = self.restored = self.guards = 0
        self.seats = []

    def check_signed_out(self, page, seat):
        assert not os.path.lexists(seat / "current/.autograde-auth-used")
        assert not any((seat / "current/workspace").iterdir())
        field = desktop._visible(page, "#claim-code:enabled")
        assert field.input_value() == "" and not desktop._visible(page, ".result, #switch-assignment")
        self.seats.append(seat)
        self.signed_out += 1

    def check_reopened(self, page, prior):
        assert [score for _, score in prior] == [60, 100, 60]
        _visible_score(page, prior[-1][0], [60, 100])
        self.restored += 1
        print("reopened latest 60, previous best 100", flush=True)

    def check_receipt(self, receipt):
        assert self.link.check("direct")["uploads"] == 1 and self.link.receipt == receipt
        self.guards += 1

    def close_window(self, page, seat):
        # A completed session leaves a marker, code and terminal home to clear.
        marker = seat / "current/.autograde-auth-used"
        assert marker.resolve() == marker and marker.is_file()
        workspace = seat / "current/workspace"
        files = {p: p.read_bytes() for p in workspace.rglob("main.py")}
        assert files
        dialog = page.locator(".monaco-dialog-box:visible")
        for cancel in (True, False):
            page.locator(".tab[role=tab]").filter(has_text="Autograde 학습 홈").first.click()
            page.keyboard.press("Meta+Shift+w")
            close = dialog.get_by_role("button", name=re.compile("^(Close Window|창 닫기)$"))
            close.wait_for(timeout=12_000)
            assert "서버" in dialog.inner_text() and "삭제" in dialog.inner_text()
            assert not dialog.get_by_role("checkbox").count()
            if cancel:
                if not self.closed:
                    assert not re.search(r"99000[12]|bsub_|/private/|https?://", dialog.inner_text())
                    with (self.output / "close-window.png").open("xb") as picture:
                        picture.write(dialog.screenshot(timeout=5000))
                dialog.get_by_role("button", name=re.compile("^(Cancel|취소)$")).click()
                dialog.wait_for(state="hidden", timeout=5000)
                assert marker.is_file() and all(p.read_bytes() == value for p, value in files.items())
                assert desktop._visible(page, "button[data-action=endSession]:enabled")
                print("window close cancelled, workspace preserved", flush=True)
                if not self.closed:
                    # B can finish before the first periodic checkpoint. Follow
                    # the prompt instead of treating a graded answer as a draft.
                    desktop._action(page, "button[data-action=checkpointSave]:enabled")
                    status = 'aside[aria-label="작업 코드 자동 저장"] [role=status]:has-text("서버 저장 확인됨")'
                    desktop._until(page, lambda status=status: desktop._visible(page, status),
                                   "B saved before close", seconds=18)
                    print("server save status confirmed after cancelling close", flush=True)
            else:
                close.click()
                self.closed += 1
                print("confirmed final window close", flush=True)

    def record(self, log):
        a, b, c, d = self.seats
        assert a == b == d and c != a and (self.signed_out, self.closed, self.restored, self.guards) == (4, 2, 2, 5)
        log.update(clean_login_forms=4, isolated_seat_roots=2, cancelled_window_closes=2,
                   # This means observed after the click. An earlier automatic save may suffice.
                   confirmed_window_closes=2, save_after_cancel=True, reopened_scores=[[60, 100]] * 2,
                   guarded_receipts=5)


def exercise(options, metadata, edition, bundle, cdhash):
    server = metadata["editions"][edition]
    args = SimpleNamespace(archive=options.candidate / "portal" / server["file"], sha256=server["zip_sha256"],
                           operator=edition, image=IMAGE, offline=options.offline / edition,
                           mac_extension=options.extension, mac_ide=options.mac_ide, mac_sha256=options.mac_sha256,
                           mac_polling=None)
    output = options.output / edition
    print("installing", edition, flush=True)
    with qa_run.attempt(output, options.media, mac_grading=True) as (work, log):
        check_ports()
        assert _digest(args.archive) == args.sha256 and _signature(bundle) == cdhash
        app = Installation(work, args, log)
        exercise_seat(app, args, verified_bundle=bundle, turnover=Turnover(output))
        check_ports()
        assert len(log["routes"]) == 2 and log["source_commit"] == GUARDED.commit
        assert log["mac_cdhash"] == cdhash == _signature(bundle)
        assert _digest(args.archive) == args.sha256
        assert [(r["seat"], r["score"], r["previous_best"]) for r in log["scores"]] == [
            ("A", 60, None), ("A", 100, 60), ("A", 60, 100), ("B", 100, None), ("A", 100, 100)]
        log.update(passed=True, synthetic=True, production_approved=False, bytes=_size(work))
    summary = json.loads(_read(output / "summary.json", 65536))
    if summary["scratch_removed"]:
        assert summary == dict(log, scratch_removed=True) and not os.path.lexists(work)
    else:
        held = summary["retained_empty_directories"]
        assert held in (4, 7) and summary == dict(log, scratch_removed=False, retained_empty_directories=held)
        assert _size(work) == 0 and len(list(work.rglob("*"))) == held - 1
    print("installation files cleaned", edition, flush=True)


def carry_extraction(previous, work, pin):
    """Move only an intact, idle test extraction made by an unfinished run."""
    assert re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/shared/work-[a-z0-9_]{8}", str(previous))
    assert previous.resolve(strict=True) == previous and previous.parent.parent != work.parent.parent
    bundle = previous / "reuse" if set(previous.iterdir()) == {previous / "reuse"} else previous
    for path in (previous, previous.parent, previous.parent.parent, bundle, bundle / "extracted"):
        meta = path.lstat()
        assert path.is_dir() and not path.is_symlink() and meta.st_uid == os.geteuid() and not meta.st_mode & 0o077
    assert set(previous.parent.iterdir()) == {previous}
    folder, archive = bundle / "extracted", bundle / "pinned.zip"
    app = folder / "Autograde IDE.app"
    assert set(bundle.iterdir()) == {archive, folder} and set(folder.iterdir()) == {app}
    assert app.is_dir() and not app.is_symlink() and not any(work.iterdir())
    assert _digest(archive) == pin
    cutoff = time.time()
    with ZipFile(archive) as original:
        snapshot, _ = verified_builds.inspect_tree(app, cutoff, original)
    verified_builds.check_metadata(app)
    verified_builds.wait_idle(previous)
    verified_builds.inspect_tree(app, cutoff, previous=snapshot)
    assert _digest(archive) == pin and not any(work.iterdir())
    verified_builds.idle(previous)
    assert set(bundle.iterdir()) == {archive, folder} and set(folder.iterdir()) == {app}
    # Move the private pair as one unit. A crash must never split the app
    # and the copy of the archive used to verify it.
    bundle.rename(work / "reuse")
    if previous != bundle:
        previous.rmdir()
    return work / "reuse" / folder.name / app.name


def run(options):
    # The portal release stays pinned in both rehearsals. The independent
    # Mac runtime must agree with the selected VSIX before launching a seat.
    release = EXTENSIONS[options.extension]
    verify(options.candidate, GUARDED.candidate)
    metadata = json.loads(_read(options.candidate / "portal/release.json", 8192))
    assert metadata["source_commit"] == GUARDED.commit and metadata["production_approved"] is False
    assert _digest(options.mac_ide) == options.mac_sha256
    extension = options.media / release.file
    assert _digest(extension) == release.pin
    assert _compare(_contents(options.mac_ide, BUILTIN, version=release.version),
                    _contents(extension, "extension/", version=release.version)) == 80
    RunnerImageAvailabilityChecker().check(normalize_runner_image(IMAGE))
    unpack = runpy.run_path(str(ROOT / "scripts/ide/check-python-mac-trial.py"))["unpack"]
    with exclusive_rehearsal(), qa_run.attempt(options.output / "shared", options.media) as (work, log):
        bundle = (carry_extraction(options.reuse, work, options.mac_sha256) if options.reuse
                  else unpack(options.mac_ide, options.mac_sha256, work, release.version))
        cdhash = _signature(bundle)
        test = ROOT / "scripts/ide/check-macos-classroom.command"
        probe = subprocess.run(["/bin/bash", test, "--expected-cdhash", cdhash, "--app", bundle],
                               capture_output=True, timeout=100, check=True)
        assert "점검 결과 · 3/3 정상" in probe.stdout.decode()
        for edition in ("standard", "google"):
            exercise(options, metadata, edition, bundle, cdhash)
        assert _digest(bundle.parent.parent / "pinned.zip") == _digest(options.mac_ide) == options.mac_sha256
        assert _digest(extension) == release.pin and _signature(bundle) == cdhash
        verified_builds.wait_idle(work)
        log.update(synthetic=True, production_approved=False, passed=True, mac_ide_sha256=options.mac_sha256,
                   mac_cdhash=cdhash, vsix_sha256=release.pin, extension=release.version,
                   python_probe=True, matched_runtime_files=245, extractions=1, reused=bool(options.reuse),
                   bytes=_size(work))
    assert not os.path.lexists(work)
    print("shared extraction cleaned", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("media", "candidate", "mac-ide", "offline", "output"):
        parser.add_argument("--" + key, type=_cli_path, required=True)
    parser.add_argument("--mac-sha256", required=True)
    parser.add_argument("--extension", choices=EXTENSIONS, default=VERSION)
    parser.add_argument("--reuse", type=_cli_path, help="이전 미완료 시험에서 만든 전용 shared/work-* 사본 재사용")
    options = parser.parse_args()
    path = options.output
    if (not __debug__ or not sys.flags.isolated or not sys.flags.dont_write_bytecode or os.geteuid() == 0
            or (sys.platform, platform.machine()) != ("darwin", "arm64")
            or not re.fullmatch("[a-f0-9]{64}", options.mac_sha256)
            or not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}", str(path))
            or path.resolve(strict=True) != path or path.stat().st_uid != os.geteuid()
            or path.stat().st_mode & 0o077 or any(path.iterdir())):
        parser.error("Apple Silicon 일반 계정, Python -IB, 별도 확인한 ZIP 지문과 새 시험 폴더를 사용하세요.")
    os.umask(0o077)
    try:
        run(options)
    except BaseException as error:  # noqa: BLE001 - redact URLs, credentials and paths in browser failures
        print(type(error).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(error.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
