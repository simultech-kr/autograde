"""School package QA on fresh offline Ubuntu 24.04 trees, with synthetic install status.

Use Python 3.12 -ISB --media MEDIA --tool INSTALLED_PYZ --output DIR
and either --target ubuntu-arm64|ubuntu-amd64 --node NODE_TGZ to run
one architecture, or --verify to replay both sets of records without Docker.
Use a fresh output directory for both architectures and run one at a time.
No mounts, student accounts or school services. Only the empty OS fixture needs a network.
"""
from argparse import ArgumentParser
from base64 import b64decode, b64encode
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import signal
import sys
from tempfile import TemporaryFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import check_ubuntu_package_tree as original
from scripts import build_deadlines_order as order
from scripts import deadlines_components, deadlines_match
from scripts.build_gradebook_delivery import _private
from scripts.delivery_signature.verify import _require, _unique
from scripts.qa_files import _cli_path, _read

RELEASE = "3d1ca87cd4ba"
CLI = "2cd5835b4cfccc45f288e5324df19cfd31f94ea889d855c366bcda2e997c7818"
INSPECT = "b0a4dffe3b1e69bb19b3f3e33f052e22009cb09ad7f285b369480086df702bf1"
FIXTURE = "75830a1b6a4fef7a63a8010850baca0a5c7e8506915c6b72782f41b0ac6473e9"
ENGINE = "d7735554bb7297f3bfe9796771502fc1730555c09fb9becac00343e7a05e3d53"
FILES = {"installed.cdx.json", "review.json", "difference.json"}
TARGETS = ("ubuntu-arm64", "ubuntu-amd64")
EDITIONS = ("standard", "google")
ERROR = "Unexpected School package identity or installation observation."


def digest(data):
    return sha256(data).hexdigest()


def inputs(media, tool):
    cli = _read(tool, 512 << 10)
    inspect = _read(media / ("Autograde-School-" + RELEASE) / "site/Inspect.pyz", 512 << 10)
    _require(order.intake.RELEASE == RELEASE and digest(cli) == CLI and digest(inspect) == INSPECT, ERROR)
    driver = (b"TOOL_PIN = " + repr(CLI).encode() + b"\nINSPECT_BYTES = " + repr(b64encode(inspect)).encode()
              + b"\n" + _read(HERE / "school_installed_guest.py", 16 << 10))
    compile(driver, "observe_packages.py", "exec")
    return cli, driver


def fixture(target):
    _require(target in TARGETS and digest(_read(HERE / "prepare_installed_ubuntu50.py", 64 << 10)) == ENGINE, ERROR)
    packages = _private(original, FIXTURE)
    packages.order = order
    packages.TARGET = target
    packages.ARCH = target.removeprefix("ubuntu-")
    if target == "ubuntu-arm64":
        packages.SETUP = packages.SETUP.replace("= amd64", "= arm64").replace("linux-x64", "linux-arm64")
        packages.TRIAL = packages.TRIAL.replace("x86_64", "aarch64").replace("ubuntu-amd64", target)
    else:
        packages.APT = packages.APT.replace("ports.ubuntu.com/ubuntu-ports/", "archive.ubuntu.com/ubuntu/")
    return packages


def validate(files, profile):
    _require(set(files) == FILES and all(0 < len(data) < 256 << 10 for data in files.values()), ERROR)
    clean, changed, bom = [json.loads(files[name], object_pairs_hook=_unique)
                           for name in ("review.json", "difference.json", "installed.cdx.json")]
    _require(clean["code"] == "ok" and clean["release"] == RELEASE and clean["production_approved"] is False
             and clean["schema"] == "autograde.installed-pack.v1"
             and clean["edition"] == profile["edition"] and clean["target"] == profile["target"], ERROR)
    rows = clean["components"]
    _require(all(r["status"] in {"present", "optional_absent", "tool"} for r in rows), ERROR)
    failures = {("python", "h11"), ("npm", "client-only")}
    expected = [dict(r, status="mismatch") if (r["ecosystem"], r["name"]) in failures else r for r in rows]
    _require(sum(r["status"] == "mismatch" for r in expected) == 2
             and changed == dict(clean, code="difference", checked_at=changed["checked_at"], components=expected), ERROR)
    present = [r for r in rows if r["status"] == "present"]
    python = profile["python"]
    npm = sum(r["ecosystem"] == "npm" for r in present)
    props = {p["name"]: p["value"] for p in bom["metadata"]["properties"]}
    _require(len(rows) == python + 100 and len(present) == npm + python + 1 and 66 <= npm <= 68
             and [r["name"] for r in rows if r["status"] == "tool"] == ["pip"]
             and sum(r["direct_notice"] is False for r in present) == 5
             and bom["bomFormat"] == "CycloneDX" and bom["specVersion"] == "1.6"
             and len(bom["components"]) == len(present)
             and props["autograde:kit-sha256"] == profile["installer_sha256"], ERROR)
    return dict(edition=profile["edition"], target=profile["target"], verified=len(present), npm=npm,
                python_dependencies=python, changed_packages=2, checked_at=clean["checked_at"],
                files={k: digest(v) for k, v in files.items()}, installer_sha256=profile["installer_sha256"],
                offline_sha256=profile["sha256"], inspect_agrees=True, changed_bom_withheld=True,
                restored_bom_identical=True, package_metadata_unchanged_by_checks=True)


def summary(packages, driver, observations):
    return dict(passed=True, release=RELEASE, target=packages.TARGET, ubuntu="24.04", image=packages.BASE,
                node_sha256=packages.NODE[packages.ARCH], cli_sha256=CLI, inspect_sha256=INSPECT,
                driver_sha256=digest(driver), fixture_sha256=FIXTURE, observations=observations,
                real_packages=True, simulated_installation_state=True, web_builds=2,
                os_setup_network=True, build_network=False, host_mounts=False, nonroot=True,
                live_installations=0, service_started=False, physical_server=False, production_approved=False,
                containers_removed=True, temporary_image_removed=True)


def check(media, tool, output, target, node):
    packages = fixture(target)
    cli, driver = inputs(media, tool)
    profiles = order.profiles()
    _require(digest(_read(node, 80 << 20)) == packages.NODE[packages.ARCH], ERROR)
    _require(output.parent.resolve(strict=True) == output.parent, ERROR)
    output.mkdir(exist_ok=True)
    _require(output.resolve(strict=True) == output and output.is_dir()
             and all(not os.path.lexists(output / (e + "-" + target)) for e in EDITIONS)
             and not os.path.lexists(output / (target + ".json")), ERROR)
    engine = packages.Engine(secrets.token_hex(16), packages.ARCH)
    _require(engine.docker("image", "inspect", "--platform", engine.platform, "--format",
                           "{{.Os}}/{{.Architecture}}", packages.BASE) == engine.platform, ERROR)
    images, observations = [], {}
    try:
        with engine.container(packages.BASE, "bash", "-ec", packages.APT, online=True) as job:
            engine.docker("start", "-a", job)
            images.append(engine.commit(job))
        for edition in EDITIONS:
            key = edition + "-" + target
            print(key, "building and comparing offline package checks", file=sys.stderr, flush=True)
            with TemporaryFile() as stream:
                packages._stream(stream, media, node, edition, profiles[key], cli, driver)
                with engine.container(images[0], "bash", "-ec", packages.SETUP, "trial", edition) as job:
                    raw = json.loads(engine.docker("start", "-ai", job, stdin=stream), object_pairs_hook=_unique)
                files = {name: b64decode(data, validate=True) for name, data in raw.items()}
                observations[edition] = validate(files, profiles[key])
                folder = output / key
                folder.mkdir()
                for name, data in files.items():
                    with (folder / name).open("xb") as handle:
                        handle.write(data)
    finally:
        engine.clean(images)
    result = summary(packages, driver, observations)
    with (output / (target + ".json")).open("x") as report:
        print(json.dumps(result, sort_keys=True, indent=2), file=report)
    return result


def verify_reference(files, expected):
    """Compare with independently reconstructed manifests, not just the saved checksums."""
    bom = json.loads(files["installed.cdx.json"])
    rows = json.loads(files["review.json"])["components"]
    pip, = [r for r in rows if r["status"] == "tool"]
    tool, = [c for c in bom["components"] if c["purl"] == "pkg:pypi/pip@" + pip["version"]]

    def package(component):
        if component.get("group"):
            return component["group"] + "/" + component["name"]
        return component["name"]

    # Pip is supplied by Ubuntu. Two wasm fallback packages in the offline
    # bundle can be absent on a host with native support.
    absent = {r["name"] for r in rows if r["status"] == "optional_absent"}
    omit = absent.intersection(deadlines_match.installed_reference.FALLBACK)
    components = [c for c in expected["components"] if package(c) not in omit]
    _require(bom == dict(expected, components=bom["components"])
             and components == [c for c in bom["components"] if c is not tool], ERROR)
    actual = Counter((r["ecosystem"], r["name"], r["version"]) for r in rows if r["status"] != "optional_absent")
    required = Counter(("python" if c["purl"].startswith("pkg:pypi/") else "npm", package(c), c["version"])
                       for c in bom["components"])
    root = expected["metadata"]["component"]
    required["python", root["name"], root["version"]] += 1
    _require(actual == required, ERROR)


def verify(media, tool, output):
    _, driver = inputs(media, tool)
    inventory = deadlines_components.inventory(media)
    profiles = order.profiles()
    for target in TARGETS:
        observations = {}
        for edition in EDITIONS:
            key = edition + "-" + target
            files = {name: _read(output / key / name, 256 << 10) for name in FILES}
            observations[edition] = validate(files, profiles[key])
            verify_reference(files, deadlines_match.installed_reference.reference(media, inventory, key))
        saved = json.loads(_read(output / (target + ".json"), 16 << 10), object_pairs_hook=_unique)
        expected = summary(fixture(target), driver, observations)
        _require(json.dumps(saved, sort_keys=True) == json.dumps(expected, sort_keys=True), ERROR)
    return dict(records_verified=True, component_manifests_verified=True, release=RELEASE,
                targets=TARGETS, editions=EDITIONS, cli_sha256=CLI, live_test=False, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "tool", "output"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--target", choices=TARGETS)
    action.add_argument("--verify", action="store_true")
    parser.add_argument("--node", type=_cli_path)
    args = parser.parse_args()
    if bool(args.target) != bool(args.node):
        parser.error("Use --target with --node.")
    order.intake.environment()
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    result = (verify(args.media, args.tool, args.output) if args.verify else
              check(args.media, args.tool, args.output, args.target, args.node))
    print(json.dumps(result, sort_keys=True, indent=2))
