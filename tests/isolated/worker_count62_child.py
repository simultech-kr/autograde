"""Development only. Measure one fresh Google .62 installation in the offline ARM64 guest."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import sys
from tempfile import mkdtemp
from types import SimpleNamespace
from unittest.mock import patch

TOOL = "Autograde-Station-R10.49.62-ubuntu-arm64.pyz"
TOOL_PIN = "820656c07a72f8ccf15beee07c43fa3c6361298a81d1a20867899439f73efea2"
SERVER = "Autograde-Classroom-R10.49.62-google-ubuntu-arm64.zip"
SERVER_PIN = "2773dc999b097cd1d772f9394329ad42101d6d956f84088cad321b2d7fbae275"
PROBE_PIN = "09ad12ff8ae94d0c7280876b34fa1477346418d11a64b714d1d35141ede795d4"
SCHEMA = "autograde.worker-study.v1"


class Stop(Exception):
    pass


def require(ok, code):
    if not ok:
        raise Stop(code)


class Parser(ArgumentParser):
    def error(self, message):
        raise Stop("usage")


def parse(argv):
    parser = Parser(add_help=False, allow_abbrev=False)
    parser.add_argument("--workers", choices=("4", "8"), required=True, action="append")
    for name in ("station", "server", "output"):
        parser.add_argument("--" + name, type=Path, required=True, action="append")
    parser.add_argument("--allow-install-grader", action="count", default=0)
    args = parser.parse_args(argv)
    require(args.allow_install_grader <= 1 and len(args.workers) == 1, "usage")
    args.workers = int(args.workers[0])
    for name in ("station", "server", "output"):
        values = getattr(args, name)
        require(len(values) == 1, "usage")
        setattr(args, name, values[0].absolute())
    require(args.station.name == TOOL and args.server.name == SERVER and args.output.suffix == ".json", "usage")
    return args


def guest():
    require(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and sys.platform == "linux" and os.uname().machine == "aarch64"
            and os.getuid() == os.geteuid() == 1000 and os.environ.get("AUTOGRADE_OFFLINE_WORKER_STUDY") == "1"
            and Path("/dev/vdb").is_block_device() and Path("/dev/vdc").is_block_device()
            and os.listdir("/sys/class/net") == ["lo"]
            and not {"WSL_INTEROP", "WSL_DISTRO_NAME", "container", "AG_QA_X86_TCG"}.intersection(os.environ),
            "guest")


def tool_bytes(path):
    before = path.lstat()
    require(path.resolve(strict=True) == path and stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and 0 < before.st_size < 24 << 20, "tool")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        require(os.path.samestat(before, os.fstat(stream.fileno())), "tool")
        raw = stream.read(before.st_size + 1)
    require(len(raw) == before.st_size and sha256(raw).hexdigest() == TOOL_PIN, "tool")
    return raw


def launcher(raw, work):
    # Import only the private copy made from bytes authenticated before execution.
    require("scripts" not in sys.modules and sha256(raw).hexdigest() == TOOL_PIN, "tool")
    temp = work / TOOL
    with temp.open("xb") as out:
        out.write(raw)
    api = SimpleNamespace(**runpy.run_path(str(temp), run_name="study_launcher"))
    require(api.PACK["servers"][SERVER]["sha256"] == SERVER_PIN and api.PACK["cpu"] == "arm64", "tool")
    return api


class Profile:
    """Override the single in-memory installation setting at the JSON serialization boundary.

    Only the load driver's module sees this adapter. Its template assertion runs first.
    Its later CSV and startup checks must use the same count as the actual installation.
    """
    def __init__(self, root, workers):
        self.root = root
        self.workers = workers
        self.used = False

    def __getattr__(self, key):
        return getattr(json, key)

    def dumps(self, value, *args, **kwargs):
        if isinstance(value, dict) and "worker_count" in value:
            require(not self.used and value["worker_count"] == 4 and value["install_dir"] == str(self.root)
                    and value["google_client_enabled"] is True and value["course_keys"] == []
                    and self.workers in (4, 8), "profile")
            self.used = True
            value["worker_count"] = self.workers
        return json.dumps(value, *args, **kwargs)


def load(workers):
    """Called by the disposable QA Python, which must import the authenticated wheel itself."""
    work = Path.cwd()
    tree = work / "tree"
    qa = tree / "tests/isolated"
    probe = qa / "check_capacity_release.py"
    require(sha256(probe.read_bytes()).hexdigest() == PROBE_PIN, "probe")
    sys.path[:0] = [str(tree), str(qa)]
    from scripts import station62_capacity as capacity
    import check_capacity_release as client

    opts = capacity.arguments(["--students", "40", "--media", str(work / "media"), "--target", "ubuntu-arm64",
                               "--edition", "google", "--work", str(work / "ag-setup-load"),
                               "--output", str(work / "result.json")])
    profile = Profile(opts.work / "server", workers)
    with patch.object(client, "json", profile):
        require(capacity.execute(opts) == "passed" and profile.used, "trial")
    require(sha256(probe.read_bytes()).hexdigest() == PROBE_PIN, "probe")


def startup(stage, workers):
    # _installed_workers has already checked pilot.csv and the live worker count.
    settings = json.loads((stage / "classroom.json").read_bytes())
    require(settings["worker_count"] == workers and settings["google_client_enabled"] is True, "profile")
    rows = []
    with (stage / "server/logs/portal.log").open(encoding="utf-8") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if (isinstance(row, dict) and row.get("ok") is True and row.get("grading") == "docker"
                    and row.get("web") == settings["web_url"] and row.get("api") == settings["api_url"]):
                rows.append(row)
    require(len(rows) == 1 and rows[0].get("workers") == workers, "startup")
    limit = rows[0].get("grading_limit")
    require(type(limit) is int and 1 <= limit <= workers, "grading_limit")
    return limit


def measure(api, args, work):
    spec = api.PACK
    api.base.prerequisites("arm64", args.station, args.output)
    require(not any(os.path.lexists(p / m) for p in args.server.parents
                    for m in ("pilot.csv", "deployment.json", "data/state.sqlite3", "run/control.sock")), "station")
    for name in ("wheels", "media"):
        (work / name).mkdir(mode=0o700)
    require(api.program(work / TOOL, spec, work) == TOOL_PIN and api.server(args.server, spec, work) == "google", "media")
    env = dict(PATH=os.environ["PATH"], LANG="C.UTF-8", HOME=str(work), TMPDIR=str(work),
               PIP_CONFIG_FILE=os.devnull, NEXT_TELEMETRY_DISABLED="1", PYTHONDONTWRITEBYTECODE="1")
    api.base.engine(env)
    py = api.base.qa_python(work, env)
    api.prepare(py, work, env, spec, "google", bool(args.allow_install_grader))
    code = 'import runpy,sys;runpy.run_path(sys.argv[1])["load"](int(sys.argv[2]))'
    child = subprocess.run([py, "-IB", "-c", code, Path(__file__).absolute(), str(args.workers)],
                           cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
    require(child.returncode == 0, "trial")
    require(api.program(args.station, spec) == TOOL_PIN and api.server(args.server, spec) == "google", "media")
    workers = args.workers
    limit = startup(work / "ag-setup-load", workers)
    raw = api.read(work / "result.json", api.REPORT_LIMIT)
    report = json.loads(raw, object_pairs_hook=api._unique)
    metrics = report["metrics"]
    require(report["workers"] == metrics["workers"] == workers and report["server_sha256"] == SERVER_PIN
            and report["clean_stop"] is True and report["production_approved"] is False
            and report["synthetic"] is True and report["external_google_account_tested"] is False
            and metrics["previous_verified"] == report["students"] == 40 and metrics["portal_results"] == 80
            and metrics["improved"] == metrics["regressed"] == 20, "measurement")
    return dict(schema=SCHEMA, workers=workers, grading_limit=limit, capacity=report,
                production_approved=False, synthetic=True)


def run(args):
    guest()
    require(not os.path.lexists(args.output), "output")
    raw = tool_bytes(args.station)
    parent = os.open("/tmp", os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        work = Path(mkdtemp(prefix="ag-", dir="/tmp"))
        info = work.lstat()
        api = launcher(raw, work)
        try:
            result = measure(api, args, work)
        except api.Stop as exc:
            raise Stop(exc.args[0] if exc.args and exc.args[0] in api.HINTS else "station") from None
        # Preserve a checked result before cleanup. Never remove scratch on failure.
        saved = args.output.with_suffix(".verified")
        api.write(saved, api.encode(result))
        require(api.read(saved, 4 << 20) == api.encode(result), "output")
        api.qa_run._discard(parent, work.name, api.qa_run._identity(info))
        final = api.encode(dict(result, scratch_removed=True))
        api.write(args.output, final)
        require(api.read(args.output, 4 << 20) == final and api.read(saved, 4 << 20) == api.encode(result), "output")
        saved.unlink()
    finally:
        os.close(parent)


def main(argv):
    try:
        run(parse(argv))
        return {"ok": True, "code": "measured"}
    except Stop as exc:
        return {"ok": False, "code": exc.args[0]}
    except BaseException:
        return {"ok": False, "code": "study"}


if __name__ == "__main__":
    os.umask(0o077)
    result = main(sys.argv[1:])
    print(json.dumps(result, separators=(",", ":")))
    raise SystemExit(0 if result["ok"] else 1)
