"""Run the d833beb51633 mixed-class restore exercise on the dedicated local engine."""
import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_installed_class import kit, _read
from mixed_class import exercise


_ARCHIVES = {
    "standard": "4b3ec0e6cf3aa4a34f8faaa216f11e53e1b0837419215363e7c3002aed200e66",
    "google": "285d56598852ed42044f7e3f44eecae08fed4c2fb241ef2385d492c8638bfb02",
}
_SOCKET = Path("/run/autograde-grader/docker.sock")
_CLIENT = _SOCKET.with_name("client")
_ENGINE = dict(DOCKER_HOST="unix://" + str(_SOCKET), DOCKER_CONFIG=str(_CLIENT))


def _engine(env):
    settings = {key: value for key, value in env.items() if key.startswith("DOCKER_")}
    if (settings != _ENGINE or not stat.S_ISSOCK(_SOCKET.lstat().st_mode)
            or not stat.S_ISDIR(_CLIENT.lstat().st_mode)
            or any(os.path.lexists(name) for name in ("/run/docker.sock", "/var/run/docker.sock"))):
        raise RuntimeError("Dedicated local grading engine required")
    return settings


class Installation(kit.Installation):
    def __init__(self, stage, args, log):
        settings = _engine(os.environ)
        super().__init__(stage, args, log)
        # The offline cache helper creates a fresh environment. Both deploy.py
        # and the directly owned supervisor in test_institution_outage use it.
        self.env.update(settings)
        _engine(self.env)

    def invoke(self, verb, *items, **kwargs):
        if verb in ("install", "preflight", "start", "check"):
            _engine(self.env)
        return super().invoke(verb, *items, **kwargs)


def _workers(app, root, count):
    with (root / "pilot.csv").open(newline="", encoding="utf-8-sig") as stream:
        assert [r["value"] for r in csv.DictReader(stream) if r["key"] == "bundle_worker_count"] == ["2"]
    starts = 0
    with (root / "logs/portal.log").open(encoding="utf-8") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict) or row.get("ok") is not True or "workers" not in row:
                continue
            assert row["web"] == app.web.public_base_url and row["api"] == app.api.public_base_url
            assert row["grading"] == "docker"
            assert all(type(row[key]) is int and row[key] == 2 for key in ("workers", "grading_limit"))
            starts += 1
    assert starts == count


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--operator", choices=tuple(_ARCHIVES), required=True)
    for arg in ("archive", "offline", "output"):
        parser.add_argument("--" + arg, required=True, type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--replacement", action="store_true", required=True)
    args = parser.parse_args()
    args.archive, args.offline, out = args.archive.absolute(), args.offline.absolute(), args.output.absolute()
    if (not __debug__ or sys.platform != "linux" or os.getuid() != os.geteuid() or not os.getuid()
            or args.sha256 != _ARCHIVES[args.operator]
            or not re.fullmatch(r"docker\.io/library/autograde-kit-python-312-[a-f0-9]{16}@sha256:[a-f0-9]{64}", args.image)
            or not out.parent.is_dir() or out.parent.resolve() != out.parent or os.path.lexists(out)
            or any(out.is_relative_to(p.resolve()) for p in (kit.ROOT, args.offline, args.archive.parent,
                                                               kit.ROOT.parent / "output"))
            or len(os.fsencode(out / "work-xxxxxxxx/ag-setup-run/server/run/control.sock")) > 100):
        parser.error("Use the verified Ubuntu field inputs and a new short output path outside the input folders.")
    os.umask(0o077)
    with kit.exclusive_rehearsal(), kit.qa_run.attempt(out, kit.ROOT.parent / "output") as (work, log):
        stage = work / "ag-setup-run"
        stage.mkdir(mode=0o700)
        app = Installation(stage, args, log)
        assert log["worker_count"] == 2
        owner, password = (secrets.token_urlsafe(26) for _ in range(2))
        demo = runpy.run_path(str(kit.ROOT / "scripts/demo_python_class.py"))
        app.install()
        app.accounts(owner, password)
        exercise(app, demo, owner, password, replacement=True)
        kit.check_ports()
        _engine(app.env)
        # Preflight start, directly supervised outage and restart, then the new installation.
        _workers(app, stage / "offline", 3)
        _workers(app, app.root, 1)
        assert sha256(_read(args.archive, 34 << 20)).hexdigest() == args.sha256
        total = sum(s.st_size for p in work.rglob("*") if stat.S_ISREG((s := p.lstat()).st_mode))
        log.update(passed=True, synthetic=True, production_approved=False, temporary_file_bytes=total)
    assert json.loads(_read(out / "summary.json", 128 << 10)) == dict(log, scratch_removed=True)
    print("Verified and cleaned", flush=True)


if __name__ == "__main__":
    main()
