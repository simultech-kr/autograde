"""Private Ubuntu rehearsal child. Only the parent may publish or discard a run."""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import file_digest
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "tests/isolated"), str(ROOT / "src")]

TOOL = "69fd2418acaf92c5f145ee4d7db39c8a18ef81af181fd98d25be13788aab34b4"
ERRORS = frozenset(("usage", "python", "target", "station", "paths", "media", "tools", "space", "qa",
                    "ports", "engine", "grader", "install", "restore", "trial", "receipt", "interrupted", "internal"))


class Stop(Exception):
    """Private system calls and exception text never cross the process boundary."""


def need(condition, code):
    if not condition:
        raise Stop(code)


@contextmanager
def stage(code):
    try:
        yield
    except Stop:
        raise
    except Exception:
        raise Stop(code) from None


class Parser(ArgumentParser):
    def error(self, message):
        raise Stop("usage")


def arguments(argv):
    parser = Parser(allow_abbrev=False, add_help=False)
    for flag in ("media", "work", "output"):
        parser.add_argument("--" + flag, type=Path, action="append", required=True)
    parser.add_argument("--target", choices=("ubuntu-amd64", "ubuntu-arm64"), action="append", required=True)
    parser.add_argument("--edition", choices=("standard", "google"), action="append", required=True)
    parser.add_argument("--preflight", action="count", default=0)
    opts = parser.parse_args(argv)
    need(opts.preflight <= 1, "usage")
    for key, values in vars(opts).items():
        if isinstance(values, list):
            need(len(values) == 1, "usage")
            setattr(opts, key, values[0])
    return opts


def host_check(target):
    # Full Ubuntu VMs are supported. A successful test does not establish bare metal.
    with stage("target"):
        need(sys.platform == "linux" and platform.machine() == {
            "ubuntu-arm64": "aarch64", "ubuntu-amd64": "x86_64"}[target], "target")
        system = platform.freedesktop_os_release()
        need(system.get("ID") == "ubuntu" and system.get("VERSION_ID") == "24.04", "target")
        kernel = (platform.release() + " " + platform.version()).lower()
        need("microsoft" not in kernel and "wsl" not in kernel, "target")
        need(not {"WSL_INTEROP", "WSL_DISTRO_NAME", "container", "AG_QA_X86_TCG"}.intersection(os.environ),
             "target")
        need(not any(os.path.lexists(p) for p in ("/.dockerenv", "/run/.containerenv", "/run/systemd/container")),
             "target")
        need(not any(k in Path("/proc/1/cgroup").read_text() for k in ("docker", "kubepods", "libpod", "lxc")),
             "target")
    with stage("station"):
        need(not {"SUDO_USER", "AUTOGRADE_CONFIG", "AUTOGRADE_PILOT_CONFIG"}.intersection(os.environ), "station")
        for path in (ROOT, Path.cwd(), Path.home()):
            need(not any(os.path.lexists(p / marker) for p in (path, *path.parents)
                         for marker in ("pilot.csv", "deployment.json", "data/state.sqlite3", "run/control.sock")),
                 "station")


def paths(opts):
    base = ROOT.parent
    with stage("paths"):
        need(base.is_relative_to("/tmp") and base != Path("/tmp"), "paths")
        need(all(p.is_absolute() and p.parent == base and p.name != ".."
                 for p in (opts.work, opts.output, opts.media)), "paths")
        need(opts.work != opts.output and not any(os.path.lexists(p) for p in (opts.work, opts.output)), "paths")
        for path in (base, opts.media, ROOT):
            info = path.lstat()
            need(stat.S_ISDIR(info.st_mode) and path.resolve(strict=True) == path and info.st_uid == os.getuid()
                 and not info.st_mode & 0o077, "paths")
        need(os.access(base, os.W_OK | os.X_OK) and len(os.fsencode(opts.work / "install/s/run/control.sock")) <= 100,
             "paths")
    with stage("space"):
        need(shutil.disk_usage(base).free >= 6 << 30, "space")


def media(opts):
    from scripts.delivery_signature.verify import _regular
    from scripts.portal_update import ide_release as release

    folder = "Autograde-Server-R10.49.61"
    name = f"{folder}-{opts.edition}-{opts.target}.zip"
    with stage("media"):
        items = ((opts.media / folder / name, 160 << 20, release.DELIVERIES[name]),
                 (opts.media / "Autograde-Continuity.pyz", 1 << 20, TOOL),
                 (ROOT / "docs/testing/assets/compact61/SHA256SUMS", 4096, release.SUMS_PIN))
        for path, limit, pin in items:
            with _regular(path) as (stream, size):
                need(0 < size <= limit and file_digest(stream, "sha256").hexdigest() == pin, "media")


def command(env, *args):
    return subprocess.run(args, cwd=ROOT.parent, env=env, capture_output=True, text=True,
                          timeout=30, check=True, stdin=subprocess.DEVNULL).stdout.strip()


def tools():
    from scripts.portal_setup import host

    with stage("tools"):
        path = os.environ["PATH"]
        need(all(Path(p).is_absolute() for p in path.split(os.pathsep)), "tools")
        env = dict(PATH=path, LANG="C.UTF-8", HOME=str(ROOT.parent), TMPDIR=str(ROOT.parent),
                   PYTHONDONTWRITEBYTECODE="1", NEXT_TELEMETRY_DISABLED="1")
        host.binaries(env)
        need(re.fullmatch(r"v(?:24\.(?:1[5-9]|[2-9]\d|\d{3,})|26\.\d+)\.\d+", command(env, "node", "--version")),
             "tools")
    return env


def engine(target, env):
    from scripts.portal_setup import host
    from check_fast_classroom_upgrade import grader_for

    cpu = target.removeprefix("ubuntu-")
    with stage("engine"):
        # The outer launcher resolves the user's current context before entering
        # this private HOME. Never fall back to another Docker daemon.
        need("DOCKER_CONTEXT" not in os.environ and os.environ.get("DOCKER_HOST", "").startswith("unix:///"), "engine")
        env["DOCKER_HOST"] = os.environ["DOCKER_HOST"]
        host.local_engine(env)
        machine = command(env, "docker", "info", "--format", "{{.OSType}}/{{.Architecture}}")
        need(machine in {"linux/" + cpu, "linux/" + {"arm64": "aarch64", "amd64": "x86_64"}[cpu]}, "engine")
        need(not command(env, "docker", "ps", "--all", "--quiet"), "station")
    with stage("grader"):
        image = grader_for(target)
        row = command(env, "docker", "image", "inspect", "--format",
                      "[{{json .Os}},{{json .Architecture}},{{json .RepoDigests}}]", image)
        system, arch, pins = json.loads(row)
        need(system == "linux" and arch == cpu and type(pins) is list
             and (image in pins or image.removeprefix("docker.io/library/") in pins), "grader")


def run_trial(opts, trial):
    with stage("paths"):
        opts.work.mkdir(mode=0o700)
    try:
        report = trial.run(opts, opts.work)
    except Exception:
        stage_dir = opts.work / "install"
        if os.path.lexists(stage_dir / "offline") or os.path.lexists(stage_dir / "detached"):
            raise Stop("restore") from None
        if not os.path.lexists(stage_dir / "s/deployment.json"):
            raise Stop("install") from None
        raise Stop("trial") from None
    with stage("receipt"):
        # The outer launcher independently checks the complete report against
        # the pinned per-platform schema before anything can leave scratch.
        need(report["ok"] is True and report["release"] == "R10.49.61" and report["target"] == opts.target
             and report["edition"] == opts.edition and report["restored"] is True
             and report["synthetic"] is True and report["production_approved"] is False, "receipt")
        raw = (json.dumps(report, sort_keys=True, allow_nan=False) + "\n").encode()
        need(len(raw) < 64000, "receipt")
        with opts.output.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())


def execute(opts):
    need(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.dont_write_bytecode
         and os.getuid() == os.geteuid() != 0, "python")
    host_check(opts.target)
    paths(opts)
    with stage("qa"):
        from importlib import import_module
        for name in ("cryptography", "defusedxml", "google.auth", "h11", "openpyxl", "pyjevsim",
                     "pytest", "python_multipart", "requests", "uvicorn"):
            import_module(name)
        import ide_vm_install
        from institution_guard import exclusive_rehearsal

    media(opts)
    env = tools()
    with stage("ports"), exclusive_rehearsal():
        engine(opts.target, env)
        if opts.preflight:
            return "ready"
        run_trial(opts, ide_vm_install)
        engine(opts.target, env)
    return "passed"


def main(argv):
    try:
        return dict(ok=True, code=execute(arguments(argv)))
    except Stop as exc:
        code = exc.args[0] if exc.args and exc.args[0] in ERRORS else "internal"
    except KeyboardInterrupt:
        code = "interrupted"
    except BaseException:
        code = "internal"
    return dict(ok=False, code=code)


if __name__ == "__main__":
    os.umask(0o077)
    # Include inherited stdout/stderr of QA subprocesses, not only Python print().
    response = os.dup(1)
    with open(os.devnull, "wb") as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
    result = main(sys.argv[1:])
    os.write(response, json.dumps(result, separators=(",", ":")).encode() + b"\n")
    os.close(response)
    raise SystemExit(0 if result["ok"] else 1)
