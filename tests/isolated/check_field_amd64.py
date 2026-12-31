"""Ubuntu x86-64 offline smoke test of field checker dependencies and the actual Next.js portal.

Starts only short-lived Next processes inside network-isolated containers. The exercise
does not mount a Docker socket or issue an install, enrollment or grading receipt.
"""
from argparse import ArgumentParser
from hashlib import sha256
from inspect import getsource
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import runpy
import secrets
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryFile
import time


HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from prepare_installed_ubuntu50 import APT, BASE, NODE, Engine
from field_profiles import profile, select_release
from scripts import build_field_check as build
from scripts.qa_files import _cli_path, _read, _require
from scripts.institution_receiving.receive import _write


def exercise(edition):
    root = Path.cwd()
    assert platform.machine() == "x86_64" and platform.freedesktop_os_release()["VERSION_ID"] == "24.04"
    assert len(Path("/proc/net/route").read_text().splitlines()) == 1 and os.getuid() == 1000
    assert not os.path.lexists("/var/run/docker.sock")
    checker = root / "check.pyz"
    archive = root / "server.zip"
    cli = [sys.executable, "-ISB", checker, "--archive", archive]
    subprocess.run([*cli, "--verify-only"], check=True, stdout=sys.stderr)
    probe = subprocess.run([*cli, "--check"], capture_output=True)
    assert probe.returncode != 0 and "Docker 소켓" in probe.stderr.decode()
    tools = runpy.run_path(str(checker), run_name="verified_field_assets")
    arch, cache, grader, driver = tools["payload"](checker.read_bytes())
    assert arch == "amd64" and tools["operator"](archive.read_bytes())[0] == edition
    work = root / "cache"
    tools["field_cache"].extract(cache, work, arch)
    os.environ.update(PIP_FIND_LINKS=(work / "wheels").as_uri(), PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1",
                      PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_CACHE_DIR="1", NEXT_TELEMETRY_DISABLED="1",
                      npm_config_cache=str(work / "npm"), npm_config_offline="true", npm_config_userconfig=os.devnull)
    subprocess.run([sys.executable, "-ISB", archive, "--prepare", "kit"], check=True, stdout=sys.stderr)
    src = root / "kit/Autograde-Institution-Python/source"
    sys.path.insert(0, str(src / "scripts/deploy"))
    import deploy

    config = json.loads((src / "config/deployment/institution-ubuntu.example.json").read_bytes())
    target = root / "installed"
    config.update(install_dir=str(target), web_url="https://web.example.invalid",
                  api_url="https://api.example.invalid", google_client_enabled=edition == "google",
                  runner_image=tools["report"].image(arch), instructor_rubric_web_enabled=True)
    # Follow the shipped entry point so optional deployment fields such as
    # instructor rubric assessment go through the installed feature renderer.
    profile_file = root / "test.json"
    profile_file.write_text(json.dumps(config))
    profile = deploy.load_profile(profile_file)
    assert profile["instructor_rubric_web_enabled"] is True
    target.mkdir(mode=0o700)
    deploy.write_json(target / "deployment.json", profile)
    manifest = deploy.copy_source(src, target / "source")
    deploy.require_rubric_runtime(profile, manifest)
    deploy.require_google_runtime(profile, target / "source", manifest)
    for name in (*deploy.RUNTIME_DIRECTORIES, "data"):
        (target / name).mkdir(parents=True, exist_ok=True)
    for name, content in deploy.render_installation(profile, target / "source", target).items():
        deploy.write_private(target / name, content)
    wheel = deploy._server_wheel(manifest)
    assert wheel
    print("Starting offline runtime build", edition, file=sys.stderr, flush=True)
    deploy.build_runtime(target, profile, wheel, {k: shutil.which(k) for k in ("node", "npm")})
    web_pin = deploy.web_runtime_digest(target)
    python = target / ".venv/bin/python"
    subprocess.run([python, "-IB", "-m", "pip", "check"], check=True, stdout=sys.stderr)
    packages = json.loads(subprocess.check_output([python, "-IB", "-c",
        "from importlib.metadata import distributions; import json; print(json.dumps([d.name.lower() for d in distributions()]))"]))
    assert not {"iniconfig", "packaging", "pluggy", "pygments", "pytest"}.intersection(packages)
    assert ("google-auth" in packages) == (edition == "google")
    retry = tools["report"]._SOURCE.startswith("08ca712571a0")
    if retry:
        # Use only the installed wheel inside the guest, never the supplier checkout.
        subprocess.run([python, "-IB", "-c",
            "from pathlib import Path; import sys; "
            "from autograde import instructor_recovery_browser as ui, instructor_recovery_progress as report; "
            "assert all(Path(m.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()) for m in (ui,report)); "
            "assert ui.SCRIPT_CSP and callable(report.render)"], check=True, stdout=sys.stderr)
    web = target / "source/web"
    locked = json.loads((web / "package-lock.json").read_bytes())["packages"]
    count = sum(1 for n in locked if n and (web / n / "package.json").is_file())
    assert count == 66
    subprocess.run(["node", "-e", "require('@next/swc-linux-x64-gnu'); require('@img/sharp-linux-x64/sharp.node');"
                    "require('sharp'); require('next')"], cwd=web, check=True, stdout=sys.stderr)
    port = "18082"
    origin = "http://127.0.0.1:" + port
    proc = subprocess.Popen(["node", "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", port],
                            cwd=web, stdout=sys.stderr)
    try:
        for _ in range(180):
            if deploy._check_endpoint("next", origin + "/app/healthz"):
                break
            assert proc.poll() is None
            time.sleep(.25)
        checks = {name: deploy._check_endpoint(name, origin + path, asset_cache={})
                  for name, path in (("next", "/app/healthz"), ("instructor_portal", "/app"),
                                     ("student_portal", "/app/student"))}
        assert all(checks.values()), checks
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=30)
    data = dict(edition=edition, arch=arch, ubuntu="24.04", machine=platform.machine(), python=platform.python_version(),
                node=subprocess.check_output(["node", "-v"], text=True).strip(), routes=checks,
                npm_packages=count, native_imports=True, pip_check=True, qa_packages=0, docker_socket_denied=True,
                actual_google_signin=False, google_dependencies=edition == "google",
                web_runtime_sha256=web_pin, wheel_sha256=sha256((target / "source" / wheel).read_bytes()).hexdigest(),
                checker_sha256=sha256(checker.read_bytes()).hexdigest(), archive_sha256=sha256(archive.read_bytes()).hexdigest())
    if retry:
        data["installed_recovery_modules"] = True
    (root / "result.json").write_text(json.dumps(data))


SETUP = r"""
set -euo pipefail
umask 077
test "$(id -u)" = 1000
test "$(wc -l </proc/net/route)" = 1
tar --no-same-owner --no-same-permissions -xf -
sha256sum --quiet -c INPUTS
mkdir tools
tar --no-same-owner -xzf node.tgz -C tools --strip-components=1
export PATH="$PWD/tools/bin:$PATH"
test "$(node -v)" = v26.15.1
python3.12 -ISB smoke.py "$1" >&2
cat result.json
"""


def stage(stream, media, delivery, node, edition, *, checker=build):
    files = {
        "node.tgz": (node, NODE["amd64"], 64 << 20),
        "check.pyz": (delivery / checker.app.PACKAGE.format("amd64"), checker.PINS["amd64"], checker.app.LIMIT),
        "server.zip": (media / checker.FOLDER / f"Autograde-Portal-{edition}.zip", checker.app.PINS[edition], 34 << 20),
    }
    driver = ("from hashlib import sha256\nimport json,os,platform,runpy,shutil,subprocess,sys,time\n"
              "from pathlib import Path\n" + getsource(exercise) + "\nexercise(sys.argv[1])\n").encode()
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        def add(name, data):
            info = tarfile.TarInfo(name)
            info.mode, info.size = 0o600, len(data)
            tar.addfile(info, BytesIO(data))
        for name, (source, pin, limit) in files.items():
            data = _read(source, limit)
            _require(sha256(data).hexdigest() == pin, "Wrong " + name)
            add(name, data)
        add("smoke.py", driver)
        lines = [f"{pin}  {name}" for name, (_, pin, _) in files.items()] + [sha256(driver).hexdigest() + "  smoke.py"]
        add("INPUTS", ("\n".join(lines) + "\n").encode("ascii"))
    size = stream.tell()
    stream.seek(0)
    return size


def validate(row, edition, *, checker=build):
    expected = dict(edition=edition, arch="amd64", ubuntu="24.04", machine="x86_64", node="v26.15.1",
                    routes=dict(next=True, instructor_portal=True, student_portal=True), npm_packages=66,
                    native_imports=True, pip_check=True, qa_packages=0, docker_socket_denied=True,
                    actual_google_signin=False, google_dependencies=edition == "google",
                    wheel_sha256=checker.app.report._WHEEL,
                    checker_sha256=checker.PINS["amd64"], archive_sha256=checker.app.PINS[edition])
    if checker.RELEASE == "08ca712571a0":
        expected["installed_recovery_modules"] = True
    _require(type(row) is dict and re.fullmatch(r"3\.12\.\d+", row["python"])
             and re.fullmatch("[0-9a-f]{64}", row["web_runtime_sha256"]), "Review the x86 runtime")
    expected.update(python=row["python"], web_runtime_sha256=row["web_runtime_sha256"])
    _require(json.dumps(expected, sort_keys=True) == json.dumps(row, sort_keys=True), "Review x86 runtime details")


def encode(result):
    return (json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def verify(path, *, checker=build):
    raw = _read(path, 16 << 10)
    result = json.loads(raw)
    rows, inputs = result["editions"], result["input_tar_bytes"]
    _require(rows.keys() == inputs.keys() == checker.app.PINS.keys(), "Check both editions")
    for ed in rows:
        validate(rows[ed], ed, checker=checker)
        _require(type(inputs[ed]) is int and 0 < inputs[ed] < 300 << 20 and inputs[ed] % tarfile.RECORDSIZE == 0,
                 "Review temporary tar sizes")
    expected = dict(editions=rows, input_tar_bytes=inputs, ubuntu_image=BASE, apt_network=True, install_network=False,
                    node_sha256=NODE["amd64"], production_approved=False, real_workstations=False,
                    grading_tested=False, temporary_resources_removed=True)
    _require(raw == encode(expected), "Review the x86-64 test scope and cleanup record")


def run(media, delivery, node, output, *, checker=build):
    _require(output.parent.resolve(strict=True) == output.parent and not os.path.lexists(output),
             "Choose a new output file")
    _require(sha256(_read(node, 64 << 20)).hexdigest() == NODE["amd64"], "Check the original x86-64 Node archive")
    checker.check(media, delivery)
    engine = Engine(secrets.token_hex(16), "amd64")
    _require(engine.docker("image", "inspect", "--platform", engine.platform,
                           "--format", "{{.Os}}/{{.Architecture}}", BASE) == engine.platform, "Check Ubuntu image")
    packages = APT.replace("ports.ubuntu.com/ubuntu-ports/", "archive.ubuntu.com/ubuntu/")
    images, rows, inputs = [], {}, {}
    try:
        with engine.container(BASE, "bash", "-ec", packages, online=True) as apt:
            engine.docker("start", "-a", apt)
            images.append(engine.commit(apt))
        for ed in checker.app.PINS:
            with TemporaryFile(dir=output.parent) as stream:
                inputs[ed] = stage(stream, media, delivery, node, ed, checker=checker)
                with engine.container(images[0], "bash", "-ec", SETUP, "offline", ed) as job:
                    rows[ed] = json.loads(engine.docker("start", "-ai", job, stdin=stream))
                    validate(rows[ed], ed, checker=checker)
    finally:
        engine.clean(images)
    result = dict(editions=rows, input_tar_bytes=inputs, ubuntu_image=BASE, apt_network=True, install_network=False,
                  node_sha256=NODE["amd64"], production_approved=False, real_workstations=False,
                  grading_tested=False, temporary_resources_removed=True)
    _write(output, encode(result))
    verify(output, checker=checker)
    print("Both Ubuntu x86-64 builds and portals verified.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    select_release(parser)
    for option in ("media", "delivery"):
        parser.add_argument("--" + option, type=_cli_path, required=True)
    parser.add_argument("--node", type=_cli_path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as a normal user")
    os.umask(0o077)
    if bool(args.node) != bool(args.output):
        parser.error("Supply --node only with --output.")
    checker = profile(args.release)
    if args.verify:
        checker.check(args.media, args.delivery)
        verify(args.verify, checker=checker)
        print("Existing x86-64 record checked without Docker, installation or network.")
    else:
        run(args.media, args.delivery, args.node, args.output, checker=checker)
