"""Run a synthetic .61 classroom on one spare Ubuntu host, independent of the development checkout."""
import argparse
from contextlib import contextmanager
from hashlib import file_digest, sha256
from io import BytesIO
import json
import math
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import mkdtemp
from zipfile import ZipFile, ZIP_STORED

from scripts import station_one_entry as base, station61_report
from scripts.delivery_signature.verify import _regular, _unique
from scripts.maintenance import qa_run
from scripts.station_one_entry import Stop, need, step

PACK = None
REPORT_LIMIT = 1 << 20
HINTS = base.ERRORS | {
    "needs_grader": "채점 이미지가 없습니다. 전용 장비의 모의 수업 또는 동시 제출 시험에서만 --install-grader를 추가하세요.",
    "capacity_passed": "동시 제출 시험을 마쳤습니다. RESULT.html에서 대기 시간과 기관의 수업 기준을 대조하세요.",
    "server": "원래 파일명과 CPU가 일치하는 .61 서버 ZIP을 지정하세요. 압축을 풀거나 링크를 사용하지 마세요.",
    "paths": "일반 계정으로 전용 장비의 /tmp 쓰기 권한과 경로를 확인하세요.",
    "install": "시험 설치 실패 · 시스템 도구와 채점기, 여유 공간을 확인하세요. 실제 서버는 시작하지 마세요.",
    "receipt": "결과 대조 실패 · 같은 판과 CPU의 점검 도구를 사용하고 보고서 폴더 전체를 확인하세요.",
    "cleanup": "작업 경로가 달라졌거나 정리에 실패했습니다. 임시 폴더와 실행 중인 시험 프로세스를 확인하세요.",
    "usage": "옵션을 확인하세요. --help로 사용법을 볼 수 있습니다.",
    "verified": "점검 도구와 서버 ZIP 대조를 마쳤습니다. 장비 점검은 --preflight로 진행하세요.",
    "ready": "사전 점검 통과 · --rehearse로 설치와 복원을, --capacity로 동시 제출을 확인하세요.",
    "passed": "모의 수업 통과 · 최신 60점, 이전 최고 100점입니다. 결과 폴더에서 RESULT.html을 여세요.",
    "rechecked": "보관한 보고서와 점검 도구의 시험 기준이 일치합니다. 실제 장비와 제출자의 신원은 별도로 확인하세요.",
}


def encode(data):
    return (json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()


def digest(raw):
    return sha256(raw).hexdigest()


def read(path, limit):
    with _regular(path) as (stream, length):
        need(0 < length <= limit, "receipt")
        return stream.read(length + 1)


def write(path, raw, *, directory=None):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
    with os.fdopen(fd, "wb") as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())


def unpack(bundle, tree):
    size = 0
    tree.mkdir(mode=0o700)
    with ZipFile(BytesIO(bundle)) as z:
        need(len(z.namelist()) == len(set(z.namelist())) and not z.comment, "media")
        for item in z.infolist():
            key = Path(item.filename)
            size += item.file_size
            need(not key.is_absolute() and key.as_posix() == item.filename and ".." not in key.parts
                 and key.parts[0] in {"src", "scripts", "tests", "docs"} and not item.is_dir()
                 and stat.S_ISREG(item.external_attr >> 16) and size <= 16 << 20, "media")
            output = tree / key
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("xb") as stream:
                stream.write(z.read(item))


def program(path, spec, work=None):
    """Reject changed payloads before any child runs. Verify the outer file separately before launch."""
    with step("media"), _regular(path) as (stream, length):
        need(path.name == spec["file"] and 0 < length <= 110 << 20, "media")
        pin = file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        with ZipFile(stream) as z:
            pins = spec["pins"]
            need(z.namelist() == ["__main__.py", *sorted(pins)] and not z.comment, "media")
            for name, (size, checksum) in pins.items():
                item = z.getinfo(name)
                need(item.compress_type == ZIP_STORED and not item.flag_bits and not item.extra
                     and item.external_attr >> 16 == 0o100600 and item.file_size == item.compress_size == size
                     and 0 <= size <= 90 << 20, "media")
                raw = z.read(name)
                need(digest(raw) == checksum, "media")
                if work is None or name.startswith("scripts/") or name == "components.json":
                    continue
                if name == "qa.zip":
                    unpack(raw, work / "tree")
                elif name == "Autograde-Continuity.pyz":
                    write(work / "media" / name, raw)
                else:
                    need(name == "grader.pyz" or (Path(name).parent == Path("wheels") and name.endswith(".whl")),
                         "media")
                    write(work / name, raw)
        return pin


def server(path, spec, work=None):
    with step("server"), _regular(path) as (source, length):
        need(path.name in spec["servers"] and 0 < length <= 160 << 20, "server")
        target = spec["servers"][path.name]
        result = sha256()
        dest = None
        if work is not None:
            folder = work / "media" / ("Autograde-Server-" + spec["release"])
            folder.mkdir(mode=0o700)
            dest = (folder / path.name).open("xb")
        try:
            while chunk := source.read(1 << 20):
                result.update(chunk)
                if dest is not None:
                    dest.write(chunk)
        finally:
            if dest is not None:
                dest.close()
        need(result.hexdigest() == target["sha256"], "server")
        return target["edition"]


def receipt(raw, spec, edition, *, students=None):
    with step("receipt"):
        entry = json.loads(raw, object_pairs_hook=_unique)
        if students is not None:
            from scripts.station61_validate import validate
            validate(entry, spec, edition, students)
            return entry
        elapsed = entry.pop("elapsed_seconds")
        need(type(elapsed) in (int, float) and math.isfinite(elapsed) and elapsed > 0
             and digest(encode(entry)) == spec["receipts"][edition], "receipt")
        return dict(entry, elapsed_seconds=elapsed)


def outputs(data, spec, tool_pin):
    if "students" in data:
        from scripts import station61_capacity_report
        html = station61_capacity_report.render(data)
        action = "capacity"
    else:
        html = station61_report.render(data)
        action = "rehearse"
    files = {"receipt.json": encode(data), "RESULT.html": html}
    need(all(0 < len(blob) <= REPORT_LIMIT for blob in files.values()), "receipt")
    check = dict(action=action, release=spec["release"], target=data["target"], edition=data["edition"],
                 synthetic=True, passed=True, production_approved=False, external_google_account_tested=False,
                 physical_hardware_verified=False, signed=False, program_sha256=tool_pin,
                 sha256={name: digest(raw) for name, raw in files.items()})
    return files | {"verified.json": encode(check), "summary.json": encode(dict(check, scratch_removed=True))}


def recheck(folder, spec, tool_pin):
    with step("receipt"):
        need(base.real_directory(folder), "receipt")
        raw = read(folder / "receipt.json", REPORT_LIMIT)
        row = json.loads(raw, object_pairs_hook=_unique)
        edition = row["edition"]
        expected = outputs(receipt(raw, spec, edition, students=row.get("students")), spec, tool_pin)
        need(set(p.name for p in folder.iterdir()) == set(expected), "receipt")
        for name, blob in expected.items():
            need(read(folder / name, REPORT_LIMIT) == blob, "receipt")
        return edition


def child(py, work, env, spec, edition, *, preflight, students=None):
    script = "station61_capacity.py" if students is not None else "station61_trial.py"
    # The web load driver requires a fresh ag-setup-*/server/data under our private scratch.
    trial_root = work / ("ag-setup-load" if students is not None else "run")
    command = [py, "-IB", work / "tree/scripts" / script, "--media", work / "media",
               "--edition", edition, "--target", "ubuntu-" + spec["cpu"], "--output", work / "result.json",
               "--work", trial_root]
    if preflight:
        command.append("--preflight")
    elif students is not None:
        command.extend(("--students", str(students)))
    with step("trial"):
        proc = subprocess.run(command, env=env, cwd=work, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=180 if preflight else None)
        need(len(proc.stdout) <= 512, "receipt")
        data = json.loads(proc.stdout, object_pairs_hook=_unique)
        need(type(data) is dict and set(data) == {"ok", "code"} and type(data["ok"]) is bool
             and type(data["code"]) is str and proc.returncode == int(not data["ok"]), "receipt")
    if not data["ok"]:
        reason = data["code"]
        raise Stop(reason if reason in HINTS and reason not in ("passed", "capacity_passed", "ready", "verified", "rechecked")
                   else "internal")
    need(data == dict(ok=True, code="ready" if preflight else "passed"), "receipt")


def prepare(py, work, env, spec, edition, install):
    """Verify the local engine before allowing an explicit image import on an empty host."""
    try:
        child(py, work, env, spec, edition, preflight=True)
    except Stop as exc:
        if exc.args != ("grader",):
            raise
        base.missing_image(env, spec)
        need(install, "needs_grader")
        base.grader(py, work, spec, env, "--verify-only")
        base.grader(py, work, spec, env, "--install")
        child(py, work, env, spec, edition, preflight=True)


@contextmanager
def disposable():
    """Only private scratch created in this call is eligible for cleanup."""
    directory = os.open("/tmp", os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        root = Path(mkdtemp(prefix="ag-", dir="/tmp"))
        token = qa_run._identity(root.lstat())
        active = {"trial": False}
        try:
            yield root, active
        finally:
            # Retain a running, interrupted or failed installation for diagnosis.
            if not active["trial"]:
                with step("cleanup"):
                    qa_run._discard(directory, root.name, token)
    finally:
        os.close(directory)


def run(args, spec, path):
    need(__debug__ and sys.platform in ("linux", "darwin") and sys.version_info[:2] == (3, 12)
         and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
         and os.getuid() == os.geteuid() != 0, "python")
    if args.verify_result:
        pin = program(path, spec)
        return "rechecked", recheck(args.verify_result, spec, pin)
    edition = server(args.server, spec)
    if args.verify_only:
        program(path, spec)
        return "verified", edition

    need(not {"WSL_INTEROP", "WSL_DISTRO_NAME", "container", "AG_QA_X86_TCG"}.intersection(os.environ), "target")
    folder = args.rehearse or args.capacity
    base.prerequisites(spec["cpu"], path, folder)
    with step("station"):
        need(not any(os.path.lexists(p / m) for p in args.server.parents
                     for m in ("pilot.csv", "deployment.json", "data/state.sqlite3", "run/control.sock")), "station")
    directory = None
    try:
        with disposable() as (work, active):
            (work / "wheels").mkdir(mode=0o700)
            (work / "media").mkdir(mode=0o700)
            pin = program(path, spec, work)
            need(server(args.server, spec, work) == edition, "server")
            env = dict(PATH=os.environ["PATH"], LANG="C.UTF-8", HOME=str(work), TMPDIR=str(work),
                       PIP_CONFIG_FILE=os.devnull, NEXT_TELEMETRY_DISABLED="1", PYTHONDONTWRITEBYTECODE="1")
            base.engine(env)
            if not args.json:
                print("오프라인 시험 환경과 채점기를 확인합니다.", flush=True)
            py = base.qa_python(work, env)
            prepare(py, work, env, spec, edition, args.install_grader)
            if args.preflight:
                return "ready", edition
            with step("output"):
                folder.mkdir(mode=0o700)
                directory = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
                qa_run._available(folder, directory)
            if not args.json:
                print(f"모의 학생 {args.students}명으로 제출과 재제출을 진행합니다." if args.capacity else
                      "시험 설치, 두 차례 제출, 백업과 새 설치 복원, 재제출을 진행합니다.", flush=True)
                print("실패 시 보존할 전용 시험 경로", work, flush=True)
            active["trial"] = True
            child(py, work, env, spec, edition, preflight=False, students=args.students)
            with step("receipt"):
                data = receipt(read(work / "result.json", REPORT_LIMIT), spec, edition, students=args.students)
                files = outputs(data, spec, pin)
                qa_run._available(folder, directory)
                need(not any(folder.iterdir()), "output")
                for name in ("receipt.json", "verified.json"):
                    qa_run._record(directory, name, json.loads(files[name]))
                write("RESULT.html", files["RESULT.html"], directory=directory)
                os.fsync(directory)
                qa_run._available(folder, directory)
                for name in ("receipt.json", "verified.json", "RESULT.html"):
                    need(read(folder / name, REPORT_LIMIT) == files[name], "receipt")
            active["trial"] = False
        with step("output"):
            qa_run._available(folder, directory)
            qa_run._record(directory, "summary.json", json.loads(files["summary.json"]))
        recheck(folder, spec, pin)
        return ("capacity_passed" if args.capacity else "passed"), edition
    finally:
        if directory is not None:
            os.close(directory)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, HINTS["usage"] + "\n")


def parse(argv):
    parser = Parser(allow_abbrev=False, description="Ubuntu 24.04 기관 모의 수업 · 전용 시험 장비에서만 실행하세요.")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--verify-only", action="store_true", help="도구와 서버 ZIP만 확인")
    modes.add_argument("--preflight", action="store_true", help="장비와 채점기 사전 점검")
    modes.add_argument("--rehearse", type=Path, action="append", metavar="NEW", help="모의 수업 후 새 폴더에 결과 저장")
    modes.add_argument("--capacity", type=Path, action="append", metavar="NEW", help="동시 제출 시험 후 새 폴더에 결과 저장")
    parser.add_argument("--students", type=int, choices=(20, 40), action="append", help="동시 제출 시험 인원")
    modes.add_argument("--verify-result", type=Path, action="append", metavar="DIR", help="기존 결과를 읽기 전용으로 확인")
    parser.add_argument("--server", type=Path, action="append", help="CPU가 일치하는 서버 ZIP 경로")
    parser.add_argument("--install-grader", action="store_true", help="채점 이미지가 없을 때만 설치 허용")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    for key in ("rehearse", "capacity", "verify_result", "server"):
        opts = getattr(args, key)
        if opts is not None:
            if len(opts) != 1:
                parser.error("duplicate")
            setattr(args, key, opts[0].absolute())
    if (bool(args.server) == bool(args.verify_result) or (args.install_grader and not (args.rehearse or args.capacity))
            or bool(args.capacity) != bool(args.students) or len(args.students or []) > 1):
        parser.error("options")
    args.students = args.students[0] if args.students else None
    return args


def main():
    args = parse(sys.argv[1:])
    os.umask(0o077)
    edition = None
    try:
        code, edition = run(args, PACK, Path(sys.argv[0]).absolute())
        ok = True
    except Stop as exc:
        code = exc.args[0] if exc.args and exc.args[0] in HINTS else "internal"
        ok = False
    except KeyboardInterrupt:
        code, ok = "interrupted", False
    except Exception:
        code, ok = "internal", False
    result = dict(ok=ok, code=code, message=HINTS[code], release=PACK["release"], cpu=PACK["cpu"],
                  edition=edition, production_approved=False, physical_hardware_verified=False,
                  signed=False, external_google_account_tested=False)
    if args.json:
        print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    elif ok:
        print(result["message"])
    else:
        print(f'[{code}] {result["message"]}', file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
