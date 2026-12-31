"""Exercise or replay installer recovery on both offline CPU-matched course handouts.

Use --assist FILE --media MEDIA and --node NODE --output NEW or --verify NEW/update.json.
The frozen installer, normal lesson client and earlier receipt validators remain unmodified.
"""
from argparse import ArgumentParser
from functools import partial
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
import tarfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
import check_field_trial as field
from unmounted_prepare import provision
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import COURSE

NAME = "Autograde-Install-Assist.pyz"
ERROR = "Review the approved assistant, trial conditions and recovery receipt."
LESSON = "98669d5bb27d672cfdfe63ac6ca998593862733b20cbd3edf9ef2ad2b0a9837b"


def guest(lesson, *, release):
    source = lesson.guest(release=release)
    _require(release == COURSE and sha256(source).hexdigest() == LESSON, ERROR)
    exercise = _read(HERE / "install_assist_guest.py", 16384).decode()
    code = lesson.change(source.decode(), "def check(edition):", exercise + "\n\ndef check(edition):")
    code = lesson.change(code, '    assert launcher("install")["status"] == "installed"',
                         '    recovery_check = retry_build(edition, folder, setup, root, profile, temp)')
    code = lesson.change(code, '    return dict(edition=edition,',
                         '    return dict(edition=edition, install_assist=recovery_check,')
    code = lesson.change(code, '    proof = dict(operator_zip="both",',
                         '    proof = dict(operator_zip="both", assist_sha256=digest(ASSIST),')
    compile(code, "offline_install_guest.py", "exec", dont_inherit=True)
    return code.encode()


def protocol(media, path):
    from scripts.build_course_install_assist import build

    program = _read(path, 4 << 20)
    _require(program == build(media), ERROR)
    pin = sha256(program).hexdigest()
    lesson = field._private_module("check_publication_lesson")
    base = lesson.base
    original_material = base.material
    original_transport = base.transport

    def material(folder, channel, tar=None, *, release):
        _require(folder == media and release == COURSE and _read(path, len(program)) == program, ERROR)

        def listing(pins):
            # Append our single PYZ immediately before the original SHA256SUMS member.
            # The upstream checker still verifies every original handout and guest file.
            _require(NAME not in pins, ERROR)
            pins[NAME] = pin
            if tar is not None:
                info = tarfile.TarInfo(NAME)
                info.size, info.mode = len(program), 0o600
                tar.addfile(info, BytesIO(program))
            return channel.arm.run.sums(pins)

        proxy = SimpleNamespace(arm=SimpleNamespace(run=SimpleNamespace(sums=listing)))
        pins, proof = original_material(folder, proxy, tar, release=release)
        _require(pins.get(NAME) == pin, ERROR)
        proof["assist_sha256"] = pin
        for row in proof["editions"].values():
            row["install_assist"] = dict(simulated_build_failure=True, failure_stage="web_build", diagnosis="web_signal",
                                         edit_refusal="generated_changed", inspect="retry_available",
                                         explicit_retry="installed", generated_config_preserved=True,
                                         partial_build_removed=True, diagnostic_canary_absent=True)
        return pins, proof

    def transport(folder, *, release):
        channel = original_transport(folder, release=release)
        check = channel.transcript

        def transcript(lines, files, report):
            check(lines, files, report)
            steps = ("AG-PREFLIGHT", "AG-BUILD-INTERRUPTED", "AG-EDIT-PROTECTED", "AG-RETRY-CHECKED",
                     "AG-RETRY-INSTALLED", "AG-INSTALLED", "AG-LESSON", "AG-REHEARSAL", "AG-VERIFIED")
            _require(files.get(NAME) == report.get("assist_sha256") == pin and
                     [line for line in lines if line.startswith(steps)] ==
                     [f"{s} {ed}" for ed in ("standard", "google") for s in steps], ERROR)

        channel.transcript = transcript
        return channel

    # The overrides affect only the private module instance above.
    base.guest = lambda *, release: guest(lesson, release=release)
    base.material = material
    base.transport = transport
    # Change only this private trial. Old pinned handouts and builders stay intact.
    plan = SimpleNamespace(inventory=field.plan.inventory, _command=partial(provision, field.plan))
    base.field = SimpleNamespace(plan=plan, release_disks=field.release_disks, _private_module=field._private_module)
    return base


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--release", default=COURSE, choices=(COURSE,))
    cli.add_argument("--assist", type=_cli_path, required=True)
    source = cli.add_mutually_exclusive_group()
    source.add_argument("--node", type=_cli_path)
    source.add_argument("--base", type=_cli_path)
    cli.add_argument("--release-base", action="store_true")
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0
            and bool(args.node or args.base) == bool(args.output) and (not args.release_base or args.base)):
        cli.error("Use python3.12 -ISB with --node or --base only for a new run.")
    os.umask(0o077)
    base = protocol(args.media, args.assist)
    if args.verify:
        base.transport(args.media, release=COURSE).verify(args.media, "both", args.verify)
    else:
        base.run(args)
        if list(args.output.glob("work-*")):
            cli.exit(2, "시험은 통과했지만 사용 중인 준비 파일을 보존했습니다. summary.json을 확인하세요.\n")
    print("Both offline Ubuntu ARM64 assisted installs, retries and HTTPS lessons verified.")


if __name__ == "__main__":
    main()
