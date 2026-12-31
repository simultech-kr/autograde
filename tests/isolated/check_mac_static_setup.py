"""Exercise a pinned Finder engine and AppKit button in disposable homes only."""
import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import plistlib
import pwd
import re
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
try:
    import build_mac_static_setup as builder
    import mac_portal_static as portal
    import mac_trial_sign as signing
finally:
    sys.path.pop(0)

BASE = runpy.run_path(str(HERE / "check_mac_trial_setup.py"))
GATEKEEPER = ("/usr/sbin/spctl", "--assess", "--type", "execute", "--ignore-cache", "--no-cache")
REVIEWED_CONTENTS = "79b5237f8052128361345a51a39fa474414be821afe658d5cbc49241d64de4b1"
REVIEWED_DEMO = "5fcdd4fb9967e1b2081f6f01e52dbe5371b0426baa41bb69dd8fb503710def46"


SIGNED_INPUTS = {
    "10.49.7": (REVIEWED_CONTENTS, REVIEWED_DEMO),
    "10.49.8": ("170e8e3f598ac10a0e33230f49d749aa497f4f91cc5f135bf63b3aa07f364dc5",
                "b4003a8d753c5a116464d3444e23d5846c4d0489ec2ac6cd2803f7c9e79a84ad"),
    "10.49.14": ("9aa7ca49d96df803966eaa812a673a6a18d38f43ad40a9ce4d6e5f19fc3cdde1",
                 "826fc377de11f2694d9061443619de3a1eb9b2af384d285e81381fe3dee7d07e"),
}


@dataclass(frozen=True)
class Release:
    build: str
    previous: str
    portal: str
    manifest: str
    server: str


# Independent of builder constants. The server pin includes the whole installed
# institution tree (release metadata, wheel, sources and both lesson helpers).
RELEASES = {
    "10.49.4": Release(
        "1049.4", "1049.2",
        "fcc18c91fa053b65c4a1338155f25c3341314cd28915ce85813e3dea4dcd1b67",
        "78e0d5245c81cd37e2b9cf67725bbdc88da86380449dfc86e48d510353487611",
        "a6bfa24a01ba1b38483ba1f93f67286a37137a5817f994e7e7daefbd07b8fa7a",
    ),
    "10.49.8": Release(
        "1049.8", "1049.7",
        "805848d59d98bc0cd05f9acd11c6436012352900dd25e3333255fe1730604d99",
        "f95e22f993eada6f0b009a32d9e77e1ba5d029768c2994e43610880f9abaea59",
        "63c11a42fdfa1d95624f6c4c2326a1dd12beb708bef359333248140ba3c4f0b5",
    ),
    "10.49.14": Release(
        "1049.14", "1049.8",
        "0b61d97eaa0a2537374515ef3a07416937878dd651f551d742550add12dcbd21",
        "197953f600fc9309326899c2c42e18325cdb2a6fb2fe54311146deb4937e1579",
        "c2d559b503bca95ca160c5f5b9220a62a3db503da6fa6c4b4dd6c8f050aee4ff",
    ),
    "10.49.7": Release(
        "1049.7", "1049.4",
        "a159c96ad3c88b09775f15dbe10a4e31ea4116e3fb2f3ad76b6eb75f4c2d56b5",
        "192f3269c1d12b6f3d89bb31667ece425cbcf8fff2f00c14cc28caac55af6565",
        "13b7849d825a3688cdfdea3563ae1d273f0db49fa0ada5b968a7e2d66e85e79c",
    ),
}


def installed_server(root, release):
    server = root / ".runtime/Autograde-Institution-Python"
    assert server.resolve(strict=True) == server
    files = {}
    for path in server.rglob("*"):
        assert not path.is_symlink()
        if not path.is_dir():
            assert path.is_file() and path.stat().st_nlink == 1
            files[path.relative_to(server).as_posix()] = sha256(path.read_bytes()).hexdigest()
    assert files["source/.autograde-source-manifest.json"] == release.manifest
    assert sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest() == release.server
    metadata = json.loads((server / "RELEASE.json").read_bytes())
    manifest = json.loads((server / "source/.autograde-source-manifest.json").read_bytes())
    assert metadata["manifest_sha256"] == release.manifest and metadata["source_files"] == len(manifest)
    assert all(files["source/" + name] == pin for name, pin in manifest.items())
    assert files["source/release/school_autograde-0.1.0-py3-none-any.whl"] == metadata["wheel_sha256"]
    portal_inputs = json.loads((root / ".runtime/static-portal/inventory.json").read_bytes())["inputs"]
    if release == RELEASES["10.49.14"]:
        assert len(manifest) == 388 and len(files) == 402
        assert {"web/src/features/student/seat.ts", "web/src/features/results/ResultsView.tsx"} <= portal_inputs.keys()
    for name, digest in portal_inputs.items():
        if not name.startswith("web/node_modules/"):
            assert files["source/" + name] == digest, name
    return len(manifest)


@contextmanager
def retain_click_home(folder, evidence):
    """Never move a provisioned venv. Both Swift harnesses require /private/tmp."""
    if folder is None:
        yield None
        return
    if (folder.parent != Path("/private/tmp") or folder.resolve() != folder
            or not folder.name.isascii() or not folder.name.replace("-", "").replace("_", "").isalnum()
            or evidence.resolve().is_relative_to(folder)):
        raise ValueError("--keep-install requires a new /private/tmp/NAME separate from the evidence directory")
    folder.mkdir(mode=0o700, exist_ok=False)
    created = folder.lstat()
    try:
        yield folder / "ClickHome"
    except BaseException:
        if os.path.lexists(folder) and os.path.samestat(created, folder.lstat()):
            shutil.rmtree(folder)
        raise


def native_files(setup, payload):
    """Verify the 74 retained native files, excluding the three removed SWC/Sharp binaries."""
    result = {}
    with ZipFile(payload) as package:
        inventory = json.loads(package.read("index.json"))
        assert not any({".next", "node_modules"}.intersection(Path(k).parts) for k in inventory)
        native = setup.compat.audit_payload(package, inventory, setup.MINIMUM)
        for key, version in native.items():
            path, _, leaf = key.partition("!")
            if leaf:
                with ZipFile(BytesIO(package.read(path))) as wheel:
                    pin = sha256(wheel.read(leaf)).hexdigest()
                path = ".local/venv/lib/python3.12/site-packages/" + leaf
            else:
                pin = inventory[path][0]
            result[path] = (version, pin)
    assert len(result) == len(native) == 74
    return result


def validate_options(args):
    if args.team_id is not None and (
            args.release not in SIGNED_INPUTS or not re.fullmatch(r"[A-Z0-9]{10}", args.team_id)):
        raise ValueError("Post-notarization testing requires a reviewed release and a ten-character Team ID.")
    if not all(re.fullmatch("[0-9a-f]{64}", pin) for pin in (args.sha256, args.installer_sha256)):
        raise ValueError("Supply the final setup ZIP and embedded installer SHA-256 digests.")


def inspect_setup(args, setup, bundle, run):
    """Bind the final archived app to its payload before trusting any new native hashes."""
    resources = bundle / "Contents/Resources"
    payload = resources / "Trial.pyz"
    setup.verify(bundle, args.installer_sha256)
    if args.team_id is None:
        # This path must still pin the complete pre-signing runtime and notices.
        assert setup.reviewed_icon(payload, args.installer_sha256) == (resources / "Class.icns").read_bytes()
        return None
    signature = signing.verify_setup(bundle, args.team_id)
    content, lesson = SIGNED_INPUTS[args.release]
    expected = dict(version=args.release, profile="static-classroom", native_files=75,
                    architecture_signatures=78, wheels=14, installer_sha256=args.installer_sha256,
                    preserved_sha256=content, professor_zip_sha256=lesson)
    if any(signature.get(k) != v for k, v in expected.items()):
        raise ValueError("Unexpected signed static classroom payload or release.")
    with ZipFile(payload) as package:
        assert package.read(setup.CLASS + "Resources/Class.icns") == (resources / "Class.icns").read_bytes()
    run("/usr/bin/xcrun", "stapler", "validate", bundle, timeout=120)
    run(*GATEKEEPER, bundle, timeout=120)
    return signature


def inspect_installed(app, team, run):
    # A successful setup assessment does not cover the separately installed app.
    signing._verify_code(app, signing.LAUNCHER, team)
    run(*GATEKEEPER, app, timeout=120)


def check(args):
    if not __debug__:
        raise SystemExit("Run with assertions enabled.")
    validate_options(args)
    os.umask(0o077)
    with retain_click_home(args.keep_install, args.evidence) as click_home:
        run_checks(args, click_home)


def run_checks(args, click_home):
    release = RELEASES[args.release]
    target = "Applications/AutogradeTrial-" + release.build.replace(".", "-")
    user = pwd.getpwuid(os.getuid())
    home = Path(user.pw_dir)
    assert sys.version_info[:2] == (3, 12) and platform.system() == "Darwin" and platform.machine() == "arm64"
    assert os.getuid() != 0 and home == Path.home() and home.parent == Path("/Users")
    assert not any(os.getenv(key) for key in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG"))
    assert not os.path.lexists(args.evidence) and args.evidence.parent.is_dir()
    assert not args.evidence.resolve().is_relative_to(home / "Applications")
    assert args.setup.is_file() and not args.setup.is_symlink()
    with TemporaryDirectory(dir="/private/tmp", prefix="ag-static-setup-") as tmp:
        stage = Path(tmp)
        setup = (builder.finder(stage / "sources") if args.release == "10.49.4" else
                 builder.finder(stage / "sources", release=args.release))
        assert (setup.VERSION, setup.BUILD) == (args.release, release.build)
        env = dict(HOME=str(home), LOGNAME=user.pw_name, USER=user.pw_name, TMPDIR=tmp,
                   LANG="en_US.UTF-8", PATH="/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin")

        def run(*command, timeout=45):
            return subprocess.run(command, env=env, cwd=tmp, stdin=subprocess.DEVNULL, timeout=timeout,
                                  stdout=subprocess.PIPE, text=True, check=True).stdout.strip()

        def image():
            socket = home / ".docker/run/docker.sock"
            endpoint = "unix://" + str(socket)
            docker = BASE["DOCKER"]
            assert socket.is_socket() and socket.stat().st_uid == user.pw_uid
            assert run(docker, "context", "show") == "desktop-linux"
            assert run(docker, "context", "inspect", "desktop-linux", "--format",
                       "{{.Endpoints.docker.Host}}") == endpoint
            result = run(docker, "--host", endpoint, "image", "inspect", BASE["IMAGE"],
                         "--format", "{{.Os}}/{{.Architecture}} {{.Id}}")
            assert result.startswith("linux/arm64 sha256:")
            return result

        snapshot = stage / "setup.zip"
        shutil.copyfile(args.setup, snapshot)
        assert setup.digest(snapshot) == args.sha256
        extracted = stage / "extracted"
        run("/usr/bin/ditto", "-x", "-k", snapshot, extracted, timeout=120)
        bundle = extracted / setup.APP
        assert list(extracted.iterdir()) == [bundle]
        resources = bundle / "Contents/Resources"
        payload = resources / "Trial.pyz"
        signature = inspect_setup(args, setup, bundle, run)
        native = native_files(setup, payload)
        engine = setup.HERE / "SetupEngine.swift"
        compiler = ["/usr/bin/xcrun", "swiftc", "-framework", "AppKit", "-target", "arm64-apple-macosx15.0",
                    "-module-cache-path", stage / "modules", engine]
        harness = stage / "Harness.swift"
        harness.write_text(BASE["HARNESS"])
        run(*compiler, "-O", harness, "-o", stage / "check", timeout=240)
        ui = stage / "UI.swift"
        ui.write_bytes((setup.HERE / "Setup.swift").read_bytes() + b"\n" + (HERE / "mac_trial_setup.swift").read_bytes())
        run(*compiler, "-D", "SETUP_UI_TEST", ui, "-o", stage / "click", timeout=240)
        setup.verify(bundle, args.installer_sha256)
        baseline = image()
        trial, click = stage / "TrialHome", click_home or stage / "ClickHome"
        apps = trial / "Applications"
        apps.mkdir(parents=True)
        click.mkdir()

        def exercise(action, app, marker):
            assert run(stage / "check", action, app / "Contents/Resources", trial,
                       timeout=900).splitlines()[-1] == marker
            assert not list(stage.glob("ag-setup-python-*"))

        clone = stage / "copy" / setup.APP
        shutil.copytree(bundle, clone)
        setup.verify(clone, args.installer_sha256)
        exercise("tamper", clone, "CHANGE_REJECTED")
        shutil.copyfile(payload, clone / "Contents/Resources/Trial.pyz")
        setup.verify(clone, args.installer_sha256)
        (clone / "Contents/Resources/Trial.sha256").write_bytes(b"0" * 64)
        exercise("damaged", clone, "DAMAGED_REJECTED")
        apps.rmdir()
        outside = stage / "outside"
        outside.mkdir()
        apps.symlink_to(outside)
        exercise("linked", bundle, "LINK_REJECTED")
        assert apps.is_symlink() and not any(outside.iterdir())
        apps.unlink()
        previous = apps / ("AutogradeTrial-" + release.previous.replace(".", "-"))
        previous.mkdir(parents=True)
        (previous / "keep").write_bytes(b"previous")
        print("Verified modified payload, damaged digest and linked destination refusal.", flush=True)
        exercise("install", bundle, str(trial / target / setup.install.APP))
        marker = trial / target / "keep"
        marker.write_bytes(b"installed")
        exercise("existing", bundle, "EXISTING_PRESERVED")
        panels = stage / "panels"
        panels.mkdir()
        assert image() == baseline
        assert run(stage / "click", resources, click, panels, "live", timeout=900).splitlines()[-1] == "UI_OK"
        assert list(previous.iterdir()) == [previous / "keep"] and (previous / "keep").read_bytes() == b"previous"
        assert marker.read_bytes() == b"installed"
        assert all(not list(parent.glob("ag-setup-python-*")) for parent in {stage, click.parent})
        assert image() == baseline
        screenshots = {p.name: p.read_bytes() for p in panels.glob("*.png")}
        assert len(screenshots) == 14 and all(b.startswith(b"\x89PNG\r\n\x1a\n") for b in screenshots.values())
        print("Verified both installations, prior-version preservation and AppKit panels.", flush=True)
        bundle.rename(stage / "Moved Setup.app")
        assert not payload.exists()
        for root in (trial / target, click / target):
            app = root / setup.install.APP
            run("/usr/bin/codesign", "--verify", "--strict", app)
            info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
            assert (info["CFBundleShortVersionString"], info["CFBundleVersion"]) == (args.release, release.build)
            assert info["CFBundleIdentifier"] == "kr.simultech.autograde.python.trial"
            assert info["CFBundleExecutable"] == "AutogradeTrial"
            assert setup.compat.audit_tree(root, setup.MINIMUM) == {k: v[0] for k, v in native.items()}
            assert all(setup.digest(root / path) == digest for path, (_, digest) in native.items())
            if args.team_id is not None:
                inspect_installed(app, args.team_id, run)
            assert not any(p.name in {".next", "node_modules"} for p in (root / ".runtime").rglob("*"))
            pages = portal.load(root / ".runtime/static-portal", release.portal)
            assert len(pages) == 20 and pages["/app/student"][0] == 200 and pages["*"][0] == 404
            source_count = installed_server(root, release)
            probe = """
from pathlib import Path
import runpy, sys
root = Path(sys.argv[2])
runpy.run_path(sys.argv[1])["check_private_runtime"](root)
resources = root / "Autograde Python.app/Contents/Resources"
sys.path.insert(0, str(resources))
import trial
assert trial.RESOURCES == resources and trial.STATIC_WEB == sys.argv[3]
assert trial.PINS[".autograde-source-manifest.json"] == sys.argv[4]
source = root / ".runtime/Autograde-Institution-Python/source"
trial.verify_source(source)
trial.verify_web(source)
if sys.argv[5] in ("10.49.7", "10.49.8"):
    assert trial.COMBINED_PUBLICATION
if sys.argv[5] == "10.49.8":
    assert 'id="resume-help"' in (resources / "guide.html").read_text(encoding="utf-8")
if sys.argv[5] == "10.49.14":
    entry = resources / "live_entry.py"
    assert entry.resolve(strict=True) == entry and entry.stat().st_nlink == 1
    compile(entry.read_bytes(), str(entry), "exec")
    assert (source / "src/autograde/instructor_submission_guidance.py").is_file()
if sys.argv[5] in ("10.49.8", "10.49.14"):
    assert "def restore(" in (source / "src/autograde/python_web_submission.py").read_text(encoding="utf-8")
sys.path.insert(0, str(source / "src"))
from autograde import instructor_web
assert Path(instructor_web.__file__) == source / "src/autograde/instructor_web.py"
from playwright.sync_api import sync_playwright
driver = sync_playwright().start()
driver.stop()
"""
            run(root / ".local/venv/bin/python", "-IB", "-c", probe, HERE / "check_mac_trial_startup.py",
                root, release.portal, release.manifest, args.release)
        assert setup.digest(snapshot) == setup.digest(args.setup) == args.sha256
    assert not stage.exists()
    report = dict(passed=True, synthetic=True, production_approved=False, release=args.release,
                  setup_sha256=args.sha256, installer_sha256=args.installer_sha256, host_macos=platform.mac_ver()[0],
                  grader_manifest_sha256=BASE["MANIFEST"], existing_image_reused=True, existing_install_preserved=True,
                  previous_release_preserved=True, progress_through_scoring=True, offscreen_install_button=True,
                  damaged_digest_refused=True, change_after_inspection_refused=True, linked_parent_refused=True,
                  bootstrap_cleanup=True, independent_after_setup_move=True, temporary_cleanup=True,
                  native_files_checked_twice=len(native), portal_routes_checked_twice=len(pages),
                  click_install_retained=click_home is not None, source_files_checked_twice=source_count,
                  source_manifest_sha256=release.manifest, server_tree_sha256=release.server,
                  static_inventory_sha256=release.portal, screenshots={k: sha256(v).hexdigest() for k, v in screenshots.items()})
    if signature is not None:
        report.update(developer_team=args.team_id, gatekeeper_and_setup_ticket_checked=True,
                      installed_gatekeeper_checked_twice=True, installed_team_checked_twice=True,
                      signed_payload=signature)
    args.evidence.mkdir(mode=0o700)
    for name, data in screenshots.items():
        (args.evidence / name).write_bytes(data)
    (args.evidence / "setup.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Verified the static portal and private interpreter independently of the setup app.", flush=True)
    if click_home is not None:
        print("Retained verified installation:", click_home / target, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--release", choices=RELEASES, default="10.49.4")
    cli.add_argument("--team-id", help="Require Developer ID, a stapled final setup ZIP and Gatekeeper on both installed apps (" + ", ".join(SIGNED_INPUTS) + ").")
    cli.add_argument("--keep-install", type=Path, metavar="/private/tmp/NAME",
                     help="Keep the clicked installation in a new test folder below /private/tmp.")
    cli.add_argument("--setup", type=Path, required=True)
    cli.add_argument("--sha256", type=str.lower, required=True)
    cli.add_argument("--installer-sha256", type=str.lower, required=True)
    cli.add_argument("--evidence", type=Path, required=True)
    check(cli.parse_args())
