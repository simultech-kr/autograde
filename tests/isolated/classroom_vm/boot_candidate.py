"""Provision the reviewed standard portal in an empty offline boot-test VM.

The candidate ZIP supplies the program, profile template and installation CLI.
Only locked dependencies and the ARM64 grading image come from shared media.
No service is started by this helper.
"""
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import platform
import runpy
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


HOME = Path("/home/ubuntu")
SETUP = HOME / "setup-standard"
ROOT = HOME / "server-standard"
SOURCE = SETUP / "Autograde-Institution-Python/source"
PROFILE = SETUP / "classroom.local"
KEY = HOME / "standard.key"
CERT = HOME / "standard.pem"
PORTAL = HOME / "Autograde-Portal-standard.zip"
GRADER = HOME / "grader.pyz"
DEPENDENCIES = HOME / "wheels-cache.zip"
MANIFEST = "5e80ad682b83de91a615f6f68ea526eb2effa1d695567076ffb1d25b4780d27c"
RELEASE = "classroom-" + MANIFEST[:16]
IMAGE = ("docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:"
         "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6")
PINS = {
    PORTAL: "e6067c238f056b41557281ce98d9522ec616fe530d36e9e420c36c5f4bdafcf4",
    GRADER: "e7729450bf44014ab6e8c39c92d76e8722d4b371f8dd36ac934fb83c91b7533c",
    HOME / "arm_cache.py": "7f97682ceb27e27ca5369989b4536eb16cfd3ba28ebf22f79e409d3082428b3a",
    HOME / "offline_install_guest.py": "b11a6c3887192911338c65ec4c7159b4be482441d7901f3d7ca81c954c9841fc",
}


def guard():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and sys.platform == "linux"
            and os.getuid() == os.geteuid() == 1000 and platform.machine() == "aarch64"
            and Path.cwd() == Path.home() == HOME and HOME.stat().st_uid == 1000
            and "init=/usr/sbin/ag-init" in Path("/proc/cmdline").read_text().split()
            and Path("/proc/1/comm").read_text().strip() == "systemd"
            and os.listdir("/sys/class/net") == ["lo"] and Path("/var/run/docker.sock").is_socket()
            and Path("/dev/vda").stat().st_rdev == Path("/").stat().st_dev
            and Path("/dev/vdb").is_block_device() and Path("/dev/vdc").is_block_device()
            and Path("/sys/class/block/vdc/ro").read_text().strip() == "1"):
        raise ValueError("Disposable Ubuntu VM only")
    version = platform.freedesktop_os_release()
    assert version["ID"] == "ubuntu" and version["VERSION_ID"] == "24.04"
    assert not any(os.path.lexists(path) for path in (SETUP, ROOT, KEY, CERT))
    for path in (*PINS, DEPENDENCIES):
        meta = path.lstat()
        assert stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1 and 0 < meta.st_size <= 192 << 20
        if path in PINS:
            with path.open("rb") as source:
                assert file_digest(source, "sha256").hexdigest() == PINS[path]


def dependencies(destination):
    cache = runpy.run_path(str(HOME / "arm_cache.py"))
    with ZipFile(DEPENDENCIES) as archive:
        names = archive.namelist()
        assert len(names) == len(set(names)) and set(names) == set(cache["PINS"])
        assert sum(entry.file_size for entry in archive.infolist()) <= 192 << 20
        # arm_cache.extract verifies all input digests before creating files.
        cache["extract"]({name: archive.read(name) for name in names}, destination)


def provision(temp):
    env = dict(HOME=str(temp), TMPDIR=str(temp), PATH="/opt/node/bin:/usr/bin:/bin:/usr/sbin:/sbin",
               LANG="C.UTF-8", LC_ALL="C.UTF-8", PYTHONDONTWRITEBYTECODE="1",
               PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
               PIP_NO_CACHE_DIR="1", PIP_FIND_LINKS=(temp / "cache/wheels").as_uri(),
               npm_config_cache=str(temp / "cache/npm"), npm_config_offline="true",
               npm_config_userconfig=os.devnull, npm_config_audit="false", npm_config_fund="false",
               NEXT_TELEMETRY_DISABLED="1")

    def run(*args):
        job = subprocess.run(args, stdin=subprocess.DEVNULL, env=env, capture_output=True, timeout=760, check=True)
        return job.stdout

    assert not run("docker", "image", "ls", "-aq").strip() and not run("docker", "ps", "-aq").strip()
    run(sys.executable, "-ISB", PORTAL, "--prepare", SETUP)
    manifest = json.loads((SOURCE / ".autograde-source-manifest.json").read_bytes())
    assert sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest() == MANIFEST
    config = json.loads((SOURCE / "config/deployment/institution-ubuntu.example.json").read_bytes())
    assert config["http_server"] == "uvicorn-asgi" and config["instructor_assignment_languages"] == "python"
    config.update(install_dir=str(ROOT), runner_image=IMAGE, google_client_enabled=False, worker_count=2,
                  api_url="https://127.0.0.1:20000", web_url="https://127.0.0.1:20010",
                  allowed_cidrs=["127.0.0.1/32"], tls_key=str(KEY), tls_certificate=str(CERT))
    with PROFILE.open("x") as fp:
        json.dump(config, fp)
    run("openssl", "req", "-newkey", "rsa:2048", "-x509", "-nodes", "-days", "1", "-subj", "/CN=127.0.0.1",
        "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", KEY, "-out", CERT)
    dependencies(temp / "cache")
    for operation in ("--verify-only", "--install", "--check"):
        run(sys.executable, "-ISB", GRADER, operation)

    command = [sys.executable, "-ESB", str(SOURCE / "scripts/deploy/deploy.py")]
    options = ["--profile", str(PROFILE)]

    def control(action):
        answer = json.loads(run(*command, action, *options).splitlines()[-1])
        assert answer["ok"] is True
        return answer["result"]

    assert control("preflight")["digest_verified"] and not ROOT.exists()
    result = control("install")
    assert result["status"] == "installed" and result["started"] is False
    record = json.loads((ROOT / "installation.json").read_bytes())
    assert record["release_id"] == RELEASE and record["source_manifest"] == manifest
    assert control("install")["status"] == "already-installed"
    run(ROOT / ".venv/bin/python", "-IB", "-m", "pip", "check")
    admin = runpy.run_path(str(HOME / "offline_install_guest.py"))["admin"]
    admin([*command, "init-admin", *options, "--username", "owner", "--name", "시험 관리자"])
    assert (ROOT / "data/instructor-identities.sqlite3").stat().st_size > 0
    assert not control("status")["running"] and not run("docker", "ps", "-aq").strip()


if __name__ == "__main__":
    os.umask(0o077)
    try:
        guard()
        with TemporaryDirectory(dir=HOME, prefix=".boot-build-") as scratch:
            provision(Path(scratch))
        assert not os.path.lexists(scratch)
        print(json.dumps(dict(release_id=RELEASE, installed=True), separators=(",", ":")))
    except Exception as error:
        frame, lines = error.__traceback__, []
        while frame and frame.tb_frame.f_code.co_filename == __file__:
            lines.append(str(frame.tb_lineno))
            frame = frame.tb_next
        print("Candidate setup", type(error).__name__, ",".join(lines), file=sys.stderr)
        sys.exit(1)
