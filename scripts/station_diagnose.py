"""Offline .62 field check. Only a byte-pinned, synthetic Station invocation sees the private Node entry."""
import argparse
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from scripts.delivery_signature.verify import _regular, _unique
from scripts.qa_files import _read, _cli_path
from scripts.station_one_entry import Stop, need, real_directory, step
from scripts.web_trial_report import events, issue, encode, render, HINTS

RELEASE = "R10.49.62"
SCHEMA = "autograde.web-diagnosis.v1"
SUCCESS = {"verified", "passed", "ready", "rechecked", "capacity_passed"}


def write(path, raw, mode=0o600):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, "wb") as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())
    need(_read(path, len(raw)) == raw, "output")


def publish(folder, identity, row, hints):
    """Read back both private files before publishing. Commit the human verdict last."""
    need(real_directory(folder), "output")
    parent = os.open(folder, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        def current():
            need(os.path.samestat(identity, os.fstat(parent)) and real_directory(folder)
                 and os.path.samestat(identity, folder.lstat()), "output")

        def owned(name, stamp):
            try:
                return os.path.samestat(stamp, os.stat(name, dir_fd=parent, follow_symlinks=False))
            except FileNotFoundError:
                return False

        current()
        files = {"diagnosis.json": encode(row), "INDEX.html": render(row, hints)}
        created = {}
        try:
            for name, payload in files.items():
                pending = "." + name + ".part"
                fd = os.open(pending, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_RDWR, 0o600, dir_fd=parent)
                with os.fdopen(fd, "w+b") as stream:
                    created[pending] = os.fstat(fd)
                    stream.write(payload)
                    stream.flush()
                    os.fsync(fd)
                    stream.seek(0)
                    need(stream.read(len(payload) + 1) == payload, "output")
            for name in files:
                current()
                pending = "." + name + ".part"
                need(owned(pending, created[pending]), "output")
                os.link(pending, name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
                created[name] = created[pending]
                need(owned(name, created[name]) and owned(pending, created[pending]), "output")
                os.unlink(pending, dir_fd=parent)
                os.fsync(parent)
            current()
            need(all(_read(folder / name, len(raw)) == raw for name, raw in files.items()), "output")
        except BaseException:
            # Never remove a pre-existing result or a file replaced by someone else.
            for name, stamp in reversed(created.items()):
                if owned(name, stamp):
                    os.unlink(name, dir_fd=parent)
            raise
    finally:
        os.close(parent)


def server_pin(path):
    with _regular(path) as (file, size):
        need(0 < size <= 200 << 20, "server")
        return file_digest(file, "sha256").hexdigest()


def identify(station, server, pins):
    with step("media"):
        raw = _read(station, 16 << 20)
        digest = sha256(raw).hexdigest()
        cpu = next((cpu for cpu, pin in pins.items() if pin == digest), None)
        need(cpu and station.name == f"Autograde-Station-{RELEASE}-ubuntu-{cpu}.pyz", "media")
    with step("server"):
        edition = next((item for item in ("standard", "google")
                        if server.name == f"Autograde-Classroom-{RELEASE}-{item}-ubuntu-{cpu}.zip"), None)
        need(edition is not None, "server")
        return raw, dict(target="ubuntu-" + cpu, edition=edition, station_sha256=digest, server_sha256=server_pin(server))


def invoke(station, args, expected, row, hints, env=None):
    child = subprocess.run([sys.executable, "-ISB", station, *args, "--json"], env=env,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    need(0 < len(child.stdout) < 8192, "internal")
    body = json.loads(child.stdout, object_pairs_hook=_unique)
    need(body["release"] == RELEASE and "ubuntu-" + body["cpu"] == row["target"]
         and body["production_approved"] is False and body["signed"] is False
         and body["physical_hardware_verified"] is False and body["external_google_account_tested"] is False,
         "internal")
    if child.returncode == 1 and body["ok"] is False and body["code"] in hints.keys() - SUCCESS:
        raise Stop(body["code"])
    need(child.returncode == 0 and body["ok"] is True and body["code"] == expected
         and body["edition"] == row["edition"], "internal")


def launcher(folder, node, probe):
    python = Path(sys.executable).resolve(strict=True)
    need(node.is_absolute() and re.fullmatch(r"/[a-zA-Z0-9_+./-]{1,210}", str(python)), "tools")
    script = f"#!{python} -ISB\n{probe}\nsys.exit(main(Path({str(node)!r})))\n"
    write(folder / "node", script.encode(), 0o700)
    return dict(os.environ, PATH=str(folder) + os.pathsep + os.environ["PATH"])


def monitor(tmp, probe, row, run):
    row["stage"] = "node"
    with step("tools"):
        node = Path(shutil.which("node"))
        env = launcher(tmp, node, probe)
        version = subprocess.check_output([tmp / "node", "--version"], env={"PATH": env["PATH"]},
                                          stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=30).strip()
        need(re.fullmatch(rb"v(?:24|26)\.[0-9]{1,5}\.[0-9]{1,5}", version), "tools")
        row["node_version"] = version.decode("ascii")
    row["stage"] = "rehearsal"
    try:
        run(env)
    finally:
        with step("incomplete"):
            row["runs"] = events(tmp)
    row["stage"] = "diagnosis"
    failure = issue(row["runs"])
    if failure:
        raise Stop(failure)


def evidence(row, folder, program, hints):
    with step("receipt"):
        receipt = _read(folder / "receipt.json", 1 << 20)
        invoke(program, ["--verify-result", folder], "rechecked", row, hints)
        summary = json.loads(_read(folder / "summary.json", 8192), object_pairs_hook=_unique)
        need(_read(folder / "receipt.json", 1 << 20) == receipt, "receipt")
        data = json.loads(receipt, object_pairs_hook=_unique)
        need(summary["action"] == "rehearse" and summary["scratch_removed"] is True
             and summary["program_sha256"] == row["station_sha256"] and data["restored"] is True
             and data["portal_and_api_history"] == [60, 100, 60] and data["previous_best"] == 100
             and data["student_latest_and_previous_best"] == [60, 100], "receipt")
        # Station validates the template without elapsed_seconds. Bind this particular full receipt too.
        return dict(scores=data["portal_and_api_history"], previous_best=data["previous_best"], restored=True,
                    receipt_sha256=sha256(receipt).hexdigest())


def validate_events(row, stored):
    version = stored["node_version"]
    need(re.fullmatch(r"v(?:24|26)\.(?:0|[1-9][0-9]{0,4})\.(?:0|[1-9][0-9]{0,4})", version)
         and (version.startswith("v26.") or int(version.split(".")[1]) >= 15), "receipt")
    runs = stored["runs"]
    need(type(runs) is list and len(runs) == 2
         and all(set(run) == {"phase", "result", "value", "stop_requested"}
                 and type(run["value"]) is int for run in runs) and issue(runs) is None, "receipt")
    row.update(node_version=version, runs=runs)


def diagnose(row, args, folder, pins, hints, probe):
    data, inputs = identify(args.station, args.server, pins)
    row.update(inputs)
    result = folder / "rehearsal"
    with TemporaryDirectory(prefix="ag-diag-", dir=Path("/tmp").resolve(strict=True)) as home:
        tmp = Path(home)
        program = tmp / args.station.name
        write(program, data)
        source = ["--server", args.server]
        row["stage"] = "verify_only"
        invoke(program, [*source, "--verify-only"], "verified", row, hints)
        if args.output:
            # The preflight runs uninstrumented. There is no install, upgrade or image-import switch.
            row["stage"] = "preflight"
            invoke(program, [*source, "--preflight"], "ready", row, hints)
            monitor(tmp, probe, row, lambda env: invoke(
                program, [*source, "--rehearse", result], "passed", row, hints, env))
        row["stage"] = "recheck"
        checked = evidence(row, result, program, hints)
        need(identify(args.station, args.server, pins)[1] == inputs, "media")
        if args.recheck:
            with step("receipt"):
                saved = _read(folder / "diagnosis.json", 8192)
                validate_events(row, json.loads(saved, object_pairs_hook=_unique))
                expected = dict(row, **checked, verified=True, ok=True, code="passed", stage="verified")
                need(encode(expected) == saved and render(expected, hints) == _read(folder / "INDEX.html", 65536)
                     and {p.name for p in folder.iterdir()} == {"rehearsal", "INDEX.html", "diagnosis.json"}, "receipt")
    row.update(checked, verified=True, ok=True, code="passed", stage="verified")


def main(pins, hints, probe):
    parser = argparse.ArgumentParser(allow_abbrev=False, description="빈 Ubuntu 24.04 시험 장비 · 모의 수업 웹 종료 진단")
    parser.add_argument("--station", type=_cli_path, required=True, help="원본 Station .pyz")
    parser.add_argument("--server", type=_cli_path, required=True, help="같은 CPU의 원본 통합 설치 ZIP")
    dest = parser.add_mutually_exclusive_group(required=True)
    dest.add_argument("--output", type=_cli_path, help="새 결과 폴더에 시험 결과 저장")
    dest.add_argument("--recheck", type=_cli_path, help="기존 성공 결과와 원본 파일을 읽기 전용으로 대조")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    row = dict(schema=SCHEMA, release=RELEASE, target=None, edition=None, ok=False, code="internal", stage="media",
               production_approved=False, synthetic=True, station_sha256=None, server_sha256=None, node_version=None,
               scores=[], previous_best=None, restored=False, verified=False, runs=[])
    folder = args.output or args.recheck
    identity = None
    try:
        need(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site and __debug__
             and sys.platform in ("linux", "darwin") and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0,
             "python")
        with step("output"):
            need(real_directory(folder.parent) and folder.name not in ("", ".."), "output")
            if args.output:
                folder.mkdir(mode=0o700)
                identity = folder.lstat()
            else:
                need(real_directory(folder), "output")
        diagnose(row, args, folder, pins, hints, probe)
    except Stop as exc:
        code = exc.args[0]
        row["code"] = code if code in hints or code in HINTS else "internal"
        if row["stage"] == "rehearsal" and issue(row["runs"]) in ("web_exit", "web_signal"):
            row["code"] = issue(row["runs"])
    except KeyboardInterrupt:
        row["code"] = "interrupted"
    except Exception:
        row["code"] = "internal"
    if identity is not None:
        try:
            publish(folder, identity, row, hints)
        except Exception:
            row.pop("receipt_sha256", None)
            row.update(ok=False, verified=False, code="output", stage="diagnosis", scores=[], previous_best=None,
                       restored=False)
    if args.json:
        print(json.dumps(row, ensure_ascii=False, sort_keys=True))
    else:
        print(f'[{row["code"]}] ' + {**hints, **HINTS}[row["code"]])
        if identity is not None and row["code"] != "output":
            print("결과 폴더의 INDEX.html을 여세요.")
    return 0 if row["ok"] else 1
