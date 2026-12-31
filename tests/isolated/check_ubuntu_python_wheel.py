"""Exercise a reviewed Python institution wheel as an unprivileged Ubuntu student portal.

Run with CPython 3.12 on a local Docker host. Example (both images already local)::

  python3.12 -ISB tests/isolated/check_ubuntu_python_wheel.py \
    --kit Autograde-Institution-Python.tar.gz --sha256 "$KIT_SHA256" \
    --wheels "$WHEELS" --ubuntu-image "$NOBLE_AMD64_ID" \
    --python-image "$CPYTHON312_AMD64_ID" --google

Use sha256:... image IDs. The Ubuntu image needs bash, tar and CPython's shared
library dependencies including SQLite. The CPython image supplies /usr/local/bin
and /usr/local/lib. WHEELS contains the server and acceptance wheels. No mounts,
Docker socket, downloads or real Google users. This exercises the Ubuntu user
space, not the host prerequisites, Nginx, physical seats or nested Docker grading.
"""
import argparse
import hashlib
from importlib.util import find_spec
import io
import json
import os
from pathlib import Path
import platform
import re
import sqlite3
import subprocess
import sys
import tarfile
from xml.etree import ElementTree


INTEGRATION = ("course_portal", "student_registration", "student_membership_api",
               "student_course_api", "google_login", "institution_plugins_http")
FIXTURES = ("student_browser_sessions", "student_portal_home", "student_material_http",
            "exam_paper_http", "instructor_upload_http", "instructor_web")
UNIT = ("institution_plugins", "google_membership")
GOOGLE_ONLY = ("test_off_by_default_and_explicit_web_client_config",
               "test_pilot_process_retains_admin_choices_after_restart")
KIT = "Autograde-Institution-Python"
RUN = ("docker", "run", "--rm", "--pull=never", "--platform=linux/amd64", "--network=none",
       "--cap-drop=ALL", "--security-opt=no-new-privileges", "--read-only", "--pids-limit=128",
       "--memory=2g", "--cpus=2", "--entrypoint=/bin/bash")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pack(args, tests):
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "scripts"))
    from build_python_acceptance import _requirements
    kit = args.kit.read_bytes()
    require(hashlib.sha256(kit).hexdigest() == args.sha256, "Mismatched installation archive")
    with tarfile.open(fileobj=io.BytesIO(kit)) as archive:
        prefix = KIT + "/source/"
        requirements = archive.extractfile(prefix + "release/server-requirements.txt").read()
        qa = _requirements(archive.extractfile(prefix + "uv.lock").read())
    require((b"google-auth==" in requirements) == args.google, "Choose the matching Google profile")
    pins = set(re.findall(rb"--hash=sha256:([a-f0-9]{64})", requirements + qa))
    require(pins, "Missing locked dependencies")
    for image in (args.python_image, args.ubuntu_image):
        require(re.fullmatch(r"sha256:[a-f0-9]{64}", image), "Supply a local immutable image ID")
        arch = subprocess.check_output(["docker", "image", "inspect", image, "--format",
                                        "{{.Os}}/{{.Architecture}}"], text=True).strip()
        require(arch == "linux/amd64", "Use a Linux x86-64 image")

    runtime = subprocess.check_output([*RUN, "--user=65534:65534", args.python_image, "-ec",
                                       "cd /usr/local && tar cf - bin lib"], timeout=60)
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w") as data:
        def add(name, blob):
            entry = tarfile.TarInfo(name)
            entry.size, entry.mode = len(blob), 0o600
            data.addfile(entry, io.BytesIO(blob))

        add("runtime.tar", runtime)
        add("kit.tar.gz", kit)
        add("qa.txt", qa)
        add("check.py", Path(__file__).read_bytes())
        for item in tests + [f"tests/integration/test_{key}.py" for key in FIXTURES]:
            add(item, (root / item).read_bytes())
        for wheel in sorted(args.wheels.glob("*.whl")):
            require(not wheel.is_symlink() and wheel.is_file(), "Use plain wheel files")
            blob = wheel.read_bytes()
            if hashlib.sha256(blob).hexdigest().encode() in pins:
                add("wheels/" + wheel.name, blob)
    return output.getvalue()


def check_profile(root, google):
    source = root / "source"
    sys.path.insert(0, str(source / "scripts/deploy"))
    from deployment_config import validate_profile, render_installation, RUNTIME_DIRECTORIES
    import deploy
    import autograde
    require(Path(autograde.__file__).is_relative_to(root / ".venv"), "Must import the installed wheel")
    profile = json.loads((source / "config/deployment/institution-ubuntu.example.json").read_text())
    profile.update(installation_id="ubuntu-demo", google_client_enabled=google, install_dir=str(root),
                   http_server="uvicorn-asgi", runner_image="example.edu/grader@sha256:" + "b" * 64)
    profile = validate_profile(profile)
    for name in RUNTIME_DIRECTORIES:
        (root / name).mkdir(mode=0o700, exist_ok=True, parents=True)
    (root / "pilot.csv").write_text(render_installation(profile, source, root)["pilot.csv"])
    manifest = deploy.source_files(source)
    deploy.check_python_runtime(root, profile)
    if not google:
        require(find_spec("google") is None, "Base installation installed Google packages")
        try:
            deploy.require_google_runtime(dict(profile, google_client_enabled=True), source, manifest)
        except ValueError as error:
            require("--with-google" in str(error), "Wrong profile error")
            return
        raise ValueError("Base installation silently accepted an unavailable integration")

    deploy.require_google_runtime(profile, source, manifest)
    redirect = profile["web_url"] + "/auth/google/callback"
    path = root / "google-oauth.local.json"

    def reject():
        try:
            deploy.check_google_client(root, profile)
        except ValueError as error:
            require("synthetic-sentinel" not in str(error) and "google-oauth.local.json" in str(error),
                    "Unexpected Google check failure")
            return
        raise ValueError("Invalid Web client was accepted")

    def client(uri, mode):
        path.write_text(json.dumps({"web": {"client_id": "offline", "client_secret": "synthetic-sentinel",
                                           "redirect_uris": [uri]}}))
        path.chmod(mode)

    reject()
    client("https://other.example.edu/auth/google/callback", 0o600)
    reject()
    client(redirect, 0o644)
    reject()
    client(redirect, 0o600)
    checked = deploy.check_google_client(root, profile)
    require(checked["google_client_ready"] and checked["network_checked"] is False
            and checked["redirect_uri"] == redirect, "Google client verification failed")


def guest(google, tests):
    release = platform.freedesktop_os_release()
    status = dict(row.split(":", 1) for row in Path("/proc/self/status").read_text().splitlines() if ":" in row)
    # Docker Desktop can retain unconfigured kernel tunnel devices with no
    # addresses. Only the loopback link may have IFF_UP in this namespace.
    active = {f.parent.name for f in Path("/sys/class/net").glob("*/flags") if int(f.read_text(), 16) & 1}
    require(os.getuid() == 1000 and int(status["CapEff"], 16) == 0 and int(status["NoNewPrivs"]) == 1
            and not Path("/var/run/docker.sock").exists() and active == {"lo"}
            and release["ID"] == "ubuntu" and release["VERSION_ID"] == "24.04"
            and platform.machine() == "x86_64" and sys.version_info[:2] == (3, 12)
            and Path.cwd() == Path("/tmp"), "Expected a network-isolated Ubuntu 24.04 x86-64 guest")
    check_profile(Path.cwd() / KIT, google)
    command = [sys.executable, "-IB", "-m", "pytest", "-q", "--tb=short", "--junitxml=tests.xml", *tests]
    if not google:
        command.extend(["-k", " and ".join("not " + item for item in GOOGLE_ONLY)])
    subprocess.run(command, check=True)
    cases = ElementTree.parse("tests.xml").findall(".//testcase")
    require(cases and all(not list(case) for case in cases), "Skipped or unverified cases")
    names = {case.get("name") for case in cases}
    require(set(GOOGLE_ONLY).issubset(names) if google else names.isdisjoint(GOOGLE_ONLY),
            "Unexpected Google integration coverage")
    print(json.dumps(dict(os=release["PRETTY_NAME"], architecture=platform.machine(), uid=os.getuid(),
                          python=platform.python_version(), sqlite=sqlite3.sqlite_version, tests=len(cases),
                          profile="google" if google else "base", google_network=False, docker_grading=False)))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("kit", "wheels"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("sha256", "ubuntu-image", "python-image"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--google", action="store_true")
    args = parser.parse_args()
    tests = cases(args.google)
    payload = pack(args, tests)
    script = """
    set -euo pipefail
    cd /tmp
    umask 077
    tar xf -
    tar xf runtime.tar
    tar xzf kit.tar.gz
    base=/tmp/Autograde-Institution-Python
    (cd "$base"; sha256sum --check --quiet SHA256SUMS)
    export LD_LIBRARY_PATH=/tmp/lib PATH="/tmp/bin:$PATH" HOME=/tmp/home
    export PIP_NO_INDEX=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_FIND_LINKS=/tmp/wheels
    mkdir "$HOME"
    python3 -IB -m venv "$base/.venv"
    source "$base/.venv/bin/activate"
    python -IB -m pip install -q --require-hashes --only-binary=:all: -r "$base/source/release/server-requirements.txt"
    python -IB -m pip install -q --no-deps "$base"/source/release/*.whl
    python -IB -m pip check
    python -IB -m pip install -q --require-hashes --only-binary=:all: -r qa.txt
    python -IB check.py guest "$1"
    """
    print(f"Verified archive {args.sha256}. Starting isolated guest.", flush=True)
    subprocess.run([*RUN, "--user=1000:1000", "--tmpfs=/tmp:rw,nosuid,nodev,exec,size=900m", "-i",
                    args.ubuntu_image, "-c", script, "_", "google" if args.google else "base"],
                   input=payload, check=True, timeout=360)


def cases(google):
    unit = (*UNIT, "google_provider") if google else UNIT
    return ([f"tests/integration/test_{name}.py" for name in INTEGRATION] +
            [f"tests/unit/test_{name}.py" for name in unit])


if __name__ == "__main__":
    if sys.argv[1:2] == ["guest"]:
        google = sys.argv[2] == "google"
        guest(google, cases(google))
    else:
        main()
