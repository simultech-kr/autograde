"""Offline Ubuntu 24.04 AMD64 component trial. No VM, installation, Docker socket or real course.

Run as a regular user with Python 3.12 -ISB --media MEDIA --node NODE_26_15_1_LINUX_X64_TAR_GZ.
Only the disposable, empty Ubuntu package-preparation container may use the network.
The two editions run sequentially without host mounts. Stdout contains the final JSON only.
"""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import signal
import sys
from tempfile import TemporaryFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_ubuntu_package_tree as packages
from publication_amd64_http import COMPONENTS
from scripts.delivery_signature.verify import _require, _unique
from scripts.qa_files import _cli_path, _read


RELEASE = "3405e7cc80d5"
HEALTH = "e64bf027738153d67a7b249f14e49c469f4434727a17b1064cf49899cd21fbd1"
CHECKS = dict.fromkeys(("api", "api_route", "web", "instructor_login", "student_bootstrap",
                        "next", "instructor_portal", "student_portal"), True)
GOOD = dict(health="ok", instructor="ok", student="ok")


def observer(media):
    health = _read(media / ("Autograde-Portal-Health-" + RELEASE) / "Portal-Check.pyz", 512 << 10)
    _require(sha256(health).hexdigest() == HEALTH, "Review Portal-Check.pyz")
    guest = _read(HERE / "portal_components_guest206.py", 32 << 10)
    # The existing package trial calls observe() before destroying its private
    # build. Keep the same authenticated sources and unmodified offline command.
    code = guest + f"\nCOMPONENTS = {COMPONENTS!r}\nHEALTH = {b64encode(health)!r}\n".encode()
    compile(COMPONENTS, "asgi-components", "exec")
    compile(code, "observe_packages.py", "exec")
    return code


def validate(row, edition):
    rounds = dict.fromkeys(("before", "https", "after"), GOOD)
    down = dict.fromkeys(GOOD, "connection")
    expected = dict(edition=edition, http=CHECKS, https=CHECKS, portal_check=rounds,
                    stopped=dict(before=down, https=dict.fromkeys(GOOD, "http_503"), after=down),
                    degraded=dict(CHECKS, next=False, instructor_portal=False, student_portal=False),
                    recovered=True, requested_web_exits=[143, 143],
                    untrusted_tls_rejected=True, startup_denied="runner_image_runtime_unavailable",
                    synthetic_google_config=edition == "google", servers_stopped=True)
    _require(json.dumps(row, sort_keys=True) == json.dumps(expected, sort_keys=True),
             "Unexpected component trial output")


def check(media, node):
    profiles = packages.order.profiles()
    cli = _read(media / packages.pack.FOLDER / packages.pack.COMMAND, 512 << 10)
    _require(packages.order.intake.RELEASE == RELEASE and sha256(cli).hexdigest() == packages.CLI,
             "Check the release and inventory command")
    driver = observer(media)
    engine = packages.Engine(secrets.token_hex(16), packages.ARCH)
    _require(engine.docker("image", "inspect", "--platform", engine.platform, "--format",
                           "{{.Os}}/{{.Architecture}}", packages.BASE) == engine.platform,
             "Missing pinned Ubuntu base")
    apt = packages.APT.replace("ports.ubuntu.com/ubuntu-ports/", "archive.ubuntu.com/ubuntu/")
    _require(apt.count("git libatomic1") == 1, "Check the empty OS fixture")
    apt = apt.replace("git libatomic1", "git libatomic1 nginx openssl")
    images, editions = [], {}
    try:
        with engine.container(packages.BASE, "bash", "-ec", apt, online=True) as job:
            engine.docker("start", "-a", job)
            images.append(engine.commit(job))
        for edition in ("standard", "google"):
            print(edition, "offline component check", file=sys.stderr, flush=True)
            profile = profiles[edition + "-" + packages.TARGET]
            with TemporaryFile() as stream:
                packages._stream(stream, media, node, edition, profile, cli, driver)
                with engine.container(images[0], "bash", "-ec", packages.SETUP, "trial", edition) as job:
                    row = json.loads(engine.docker("start", "-ai", job, stdin=stream), object_pairs_hook=_unique)
                    validate(row, edition)
                    editions[edition] = dict(row, installer_sha256=profile["installer_sha256"],
                                             offline_sha256=profile["sha256"])
    finally:
        engine.clean(images)
    return report(driver, editions)


def report(driver, editions):
    return dict(passed=True, release=RELEASE, target=packages.TARGET, ubuntu="24.04",
                ubuntu_image=packages.BASE, node_sha256=packages.NODE[packages.ARCH],
                portal_check_sha256=HEALTH, driver_sha256=sha256(driver).hexdigest(), editions=editions,
                os_setup_network=True, build_network=False, host_mounts=False, docker_socket=False,
                nonroot=True, loopback_only=True, containers_removed=True, temporary_image_removed=True,
                synthetic_installation=True, full_service_started=False, physical_server=False,
                grading_tested=False, real_google_checked=False, production_approved=False)


def verify(media, record):
    """Compare saved trial results and inputs. Do not connect to Docker or a portal."""
    saved = json.loads(_read(record, 32 << 10), object_pairs_hook=_unique)
    profiles = packages.order.profiles()
    _require(isinstance(saved, dict) and isinstance(saved.get("editions"), dict)
             and set(saved["editions"]) == {"standard", "google"}, "Both editions are required")
    for edition, entry in saved["editions"].items():
        _require(isinstance(entry, dict), "Missing component results")
        row = dict(entry)
        profile = profiles[edition + "-" + packages.TARGET]
        path = media / packages.order.intake.PORTAL / packages.order.intake.server(edition)
        _require(row.pop("installer_sha256", None) == profile["installer_sha256"]
                 == sha256(_read(path, 16 << 20)).hexdigest()
                 and row.pop("offline_sha256", None) == profile["sha256"], "Review the installation inputs")
        validate(row, edition)
    expected = report(observer(media), saved["editions"])
    _require(json.dumps(saved, sort_keys=True) == json.dumps(expected, sort_keys=True), "Trial metadata changed")
    return dict(records_verified=True, release=RELEASE, target=packages.TARGET, editions=sorted(saved["editions"]),
                live_test=False, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", type=_cli_path, help="Compare saved JSON without Docker or a new build")
    mode.add_argument("--node", type=_cli_path, help="Run the isolated trial with this Node.js archive")
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use Python 3.12 -ISB as a regular user.")
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    result = verify(args.media, args.verify) if args.verify else check(args.media, args.node)
    print(json.dumps(result, sort_keys=True, indent=2))
