"""Install both handouts of a reviewed release on blank Ubuntu ARM64 or replay a portable receipt.

Use --media MEDIA --node NODE --output NEW, or --media MEDIA --verify NEW/update.json.
For an independently prepared practice/prepare.py image, replace --node NODE with
--base SCRATCH/base. Only --release-base discards those four external image files.
"""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import os
from pathlib import Path
import sys
import tarfile
from tempfile import TemporaryFile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
import check_field_trial as field
from scripts import build_publication_operations as kit
from scripts.maintenance import qa_run
from scripts.ubuntu_release import BOARD, COURSE, PROFILES, resolve
from scripts.portal_installer.field_report import image
from scripts.qa_files import _cli_path, _read, _require

ARCH = "arm64"
GUEST_PIN = "b11a6c3887192911338c65ec4c7159b4be482441d7901f3d7ca81c954c9841fc"
INSTALL = "Autograde-Install.pyz"
RUNTIME = "Autograde-Runtime-arm64.zip"
ERROR = "Review both Ubuntu handouts, the installed manifests, and service checks"
UNPACK = '''
from hashlib import file_digest
from shutil import copyfileobj
from zipfile import ZipFile


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def bundle(edition):
    return HOME / ("Autograde-Classroom-43753621c90a-" + edition + "-arm64.zip")


def unpack(edition):
    root = HOME / ("delivery-" + edition)
    root.mkdir(mode=0o700)
    names = {"START.html", "SHA256SUMS", "Autograde-Portal-" + edition + ".zip",
             "Autograde-Install.pyz", "Autograde-Runtime-arm64.zip",
             "Autograde-Ubuntu-Operations-43753621c90a.zip"}
    with ZipFile(bundle(edition)) as archive:
        assert len(archive.namelist()) == len(names) and set(archive.namelist()) == names
        for name in names:
            with archive.open(name) as src, (root / name).open("xb") as target:
                copyfileobj(src, target, 1 << 20)
    # Verify every member before executing the installer from this edition.
    lines = (root / "SHA256SUMS").read_text("ascii").splitlines()
    assert len(lines) == len(names) - 1
    assert {line[66:] for line in lines} == names - {"SHA256SUMS"}
    for line in lines:
        assert line[64:66] in ("  ", " *") and digest(root / line[66:]) == line[:64]
    subprocess.run(["sha256sum", "--strict", "--status", "-c", "SHA256SUMS"], cwd=root, check=True)
    return root
'''


def guest(*, release=kit.RELEASE):
    """Adapt the pinned offline trial in memory. Keep all earlier installation assertions."""
    raw = _read(HERE / "offline_install_guest.py", 65536)
    _require(sha256(raw).hexdigest() == GUEST_PIN, "Review the original guest checks")
    profile = resolve(release)
    code = raw.decode()
    substitutions = (
        ('CHECKER = HOME / "Autograde-Check-ubuntu-arm64.pyz"\nPROGRAM = HOME / "Autograde-Install.pyz"', UNPACK),
        ('    archive = HOME / f"Autograde-Portal-{edition}.zip"', '''    folder = unpack(edition)
    archive = folder / f"Autograde-Portal-{edition}.zip"
    program, runtime = folder / "Autograde-Install.pyz", folder / "Autograde-Runtime-arm64.zip"'''),
        ('PROGRAM, action, "--checker", CHECKER, "--archive", archive',
         'program, action, "--archive", archive, "--runtime", runtime'),
        ('        reply = json.loads(raw)', '''        reply = json.loads(raw)
        assert reply["release"] == "43753621c90a" and reply["offline"] and reply["action"] == action'''),
        ('len(state["source_manifest"]) == 461', '''len(state["source_manifest"]) == 464
    manifest = sha256(json.dumps(state["source_manifest"], sort_keys=True).encode()).hexdigest()'''),
        ('    def control(action, *, reject=False):', '''    image = json.loads((root / "deployment.json").read_bytes())["runner_image"]
    assert image == prepared["image"]
    # Run the installed grader's fixed positive and negative examples. No student submission.
    probe = ("import json,sys; from autograde.operations_python import exercise_python; "
             "print(json.dumps(exercise_python('docker',sys.argv[1])))")
    report = json.loads(run([py, "-IB", "-c", probe, image]))
    assert report["code"] == "ok", report["code"]
    scores = {k: report[k] for k in ("solution_score", "negative_score", "tests_per_answer")}
    assert scores == dict(solution_score=100, negative_score=0, tests_per_answer=5)
    assert not run(["docker", "ps", "-aq"]).strip() and not list(temp.iterdir())
    print("AG-GRADER", edition, flush=True)

    def control(action, *, reject=False):'''),
        ('    nginx = [', '''    assert control("status")["running"] is True
    nginx = ['''),
        ('    return dict(edition=edition,', '''    return dict(edition=edition, source_manifest_sha256=manifest,
                handout_sha256=digest(bundle(edition)),
                installer_sha256=digest(program), runtime_sha256=digest(runtime),
                service_running=True, grader_registered=edition == "standard", python_probe=scores,'''),
        ('installer_sha256=sha256(PROGRAM.read_bytes()).hexdigest(), checker_sha256=sha256(CHECKER.read_bytes()).hexdigest()',
         'release="43753621c90a", offline=True'),
    )
    for old, new in substitutions:
        _require(code.count(old) == 1, ERROR)
        code = code.replace(old, new)
    code = code.replace("43753621c90a", profile.release)
    if release == BOARD:
        _require(code.count('len(state["source_manifest"]) == 464') == 1, ERROR)
        code = code.replace('len(state["source_manifest"]) == 464', 'len(state["source_manifest"]) == 469')
    compile(code, "offline_install_guest.py", "exec", dont_inherit=True)
    return code.encode()


def expected(pins, installer, runtime, *, release=kit.RELEASE):
    profile = resolve(release)
    routes = dict.fromkeys(("api", "api_route", "instructor_login", "instructor_portal", "next",
                            "student_bootstrap", "student_portal", "web"), True)
    rows = {ed: dict(edition=ed, archive_sha256=pin, release_id="classroom-" + profile.manifests[ed][:16],
                     source_manifest_sha256=profile.manifests[ed],
                     handout_sha256=pins[f"Autograde-Classroom-{profile.release}-{ed}-{ARCH}.zip"],
                     installer_sha256=installer, runtime_sha256=runtime, service_running=True,
                     python_probe=dict(solution_score=100, negative_score=0, tests_per_answer=5),
                     grader_registered=ed == "standard", image=image(ARCH), checks=routes, https=routes,
                     repeated_install=True, changed_profile_blocked=True, admin_created=True,
                     google_dependency=ed == "google", synthetic_google_config=ed == "google",
                     restarted=True, stopped=True, cache_removed=True, grade_tested=False)
            for ed, pin in profile.archives.items()}
    return dict(operator_zip="both", ubuntu="24.04", arch=ARCH, interfaces=["lo"], synthetic=True,
                actual_google_signin=False, production_approved=False, passed=True, editions=rows,
                release=profile.release, offline=True)


def material(media, channel, tar=None, *, release=kit.RELEASE):
    """Stream each real handoff ZIP into the read-only guest disk, one edition at a time."""
    from scripts import build_publication_handoff as delivery, build_publication_install as tool

    def add(name, stream, size):
        if tar is not None:
            info = tarfile.TarInfo(name)
            info.size, info.mode = size, 0o600
            tar.addfile(info, stream)

    pins = {}
    profile = resolve(release)
    installer = sha256(tool.build(release=release)).hexdigest()
    _require(installer == profile.installer, ERROR)
    runtime = tool.PINS[ARCH]
    for edition in ("standard", "google"):
        pin = profile.archives[edition]
        name = delivery.filename(edition, ARCH, release=release)
        if tar is None:
            # Replay calculates the identical ZIP stream without writing any archive.
            row = delivery.assemble(media, edition, ARCH, release=release)
            _require(row["name"] == name and row["release"] == profile.release and 0 < row["size"] <= 256 << 20, ERROR)
            pins[name] = row["sha256"]
            continue
        with TemporaryFile() as stream:
            row = delivery.assemble(media, edition, ARCH, stream, release=release)
            size = stream.seek(0, os.SEEK_END)
            _require(row["name"] == name and row["release"] == profile.release
                     and 0 < size == row["size"] <= 256 << 20, ERROR)
            with ZipFile(stream) as archive:
                approved = {INSTALL: installer, RUNTIME: runtime, f"Autograde-Portal-{edition}.zip": pin}
                approved[profile.kit + ".zip"] = profile.operations
                names = {*approved, "START.html", "SHA256SUMS"}
                _require(set(archive.namelist()) == names and len(archive.namelist()) == len(names)
                         and sum(m.file_size for m in archive.infolist()) <= 256 << 20, ERROR)
                for member, digest in approved.items():
                    with archive.open(member) as source:
                        _require(file_digest(source, "sha256").hexdigest() == digest, ERROR)
            stream.seek(0)
            pins[name] = file_digest(stream, "sha256").hexdigest()
            _require(pins[name] == row["sha256"], ERROR)
            stream.seek(0)
            add(name, stream, size)
    driver = field._private_module("check_offline_install").DRIVER
    for name, raw in (("offline_install_guest.py", guest(release=release)), ("fast_update_trial", driver)):
        pins[name] = sha256(raw).hexdigest()
        add(name, BytesIO(raw), len(raw))
    listing = channel.arm.run.sums(pins)
    add("SHA256SUMS", BytesIO(listing), len(listing))
    return pins, expected(pins, installer, runtime, release=release)


def transport(media, *, release=kit.RELEASE):
    channel = field._private_module("check_ubuntu_login_update")
    pins, wanted = material(media, channel, release=release)

    def manifest(root, edition, tar=None, *, retry=False):
        _require(root == media and edition == "both" and not retry, ERROR)
        if tar is not None:
            _require(material(root, channel, tar, release=release) == (pins, wanted), ERROR)
        return pins.copy()

    def check(report, edition, retry):
        _require(edition == "both" and not retry and channel._raw(report) == channel._raw(wanted), ERROR)

    transcript = channel.transcript

    def check_log(lines, files, report):
        transcript(lines, files, report)
        stages = ("AG-SETUP", "AG-PREFLIGHT", "AG-INSTALLED", "AG-GRADER", "AG-ADMIN", "AG-VERIFIED")
        _require([s for s in lines if s.startswith(stages)]
                 == [f"{stage} {ed}" for ed in ("standard", "google") for stage in stages], ERROR)

    channel.manifest = manifest
    channel._check_report = check
    channel.transcript = check_log
    return channel


def run(args):
    _require(sys.platform == "darwin" and os.uname().machine == "arm64", "Use an Apple Silicon QA host")
    if args.base:
        _require(args.base.name == "base" and args.base.resolve(strict=True) == args.base
                 and not args.output.is_relative_to(args.base.parent)
                 and not args.base.is_relative_to(args.media.resolve()), "Use a separate blank ARM64 scratch/base")
    channel = transport(args.media, release=args.release)
    pins = channel.manifest(args.media, "both")
    with qa_run.attempt(args.output, args.media, preserve_busy=True) as (scratch, record):
        base = args.base or scratch / "base"
        if args.node:
            field.plan._command("practice/prepare.py", ARCH, base, "--node", args.node)
        before = field.plan.inventory(base.parent)
        result, count = channel.exercise(base, args.media, "both", pins, args.output, before)
        path = args.output / "update.json"
        _require(result == transport(args.media, release=args.release).verify(args.media, "both", path)
                 and field.plan.inventory(base.parent) == before, ERROR)
        released = bool(args.node or args.release_base)
        disks = field.release_disks(base, before[0]) if released else 0
        record.update(passed=True, production_approved=False, temporary_file_bytes=count + disks,
                      base_disks_removed=released, receipt_sha256=sha256(_read(path, 96 << 10)).hexdigest(),
                      release=args.release, synthetic=True)
    return result


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--release", default=kit.RELEASE, choices=tuple(PROFILES))
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--node", type=_cli_path)
    source.add_argument("--base", type=_cli_path)
    parser.add_argument("--release-base", action="store_true")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0
            and bool(args.node or args.base) == bool(args.output) and (not args.release_base or args.base)):
        parser.error("Use python3.12 -ISB. With --output select --node or --base, otherwise use --verify.")
    os.umask(0o077)
    if args.verify:
        transport(args.media, release=args.release).verify(args.media, "both", args.verify)
    else:
        run(args)
    print("Both Ubuntu 24.04 ARM64 publication installation records verified.")


if __name__ == "__main__":
    main()
