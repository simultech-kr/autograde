"""Operator entry point for the optional dedicated Ubuntu engine, Python d833beb51633."""
from argparse import ArgumentParser, REMAINDER
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import stat
import sys
from tempfile import TemporaryDirectory, mkdtemp
from zipfile import ZipFile

from scripts import engine83 as engine
from scripts.classroom_trial import Stop, check_tools
from scripts.delivery_signature.verify import _stamp
from scripts.maintenance import qa_run
from scripts.portal_installer import field_check as check, field_report as report, rehearsal as trial
from scripts.qa_files import _cli_path, _read


VERSION = "d833beb51633"
CHECKERS = {"arm64": "eb9284716e8251c1196a54094ea4084afcfa5cb4431ddefb8df96de6bb05c052",
            "amd64": "81eb32c8520ed3ccbf8a565c6f07d290ef0dec62c8fe86f94afebe92ead0b1a9"}
DRIVER = "tests/isolated/check_engine_class.py"
HINTS = dict(engine.HINTS,
             needs_grader="prepare --checker 명령으로 해당 CPU용 검사기에서 채점기를 등록하세요.",
             media="이번 설치판과 같은 버전의 Ubuntu 검사기, CPU와 원본 ZIP을 확인하세요.",
             default_engine="기본 Docker 소켓 또는 PID가 있습니다. 서비스를 변경하지 말고 별도 시험 장비를 사용하세요.",
             report="결과 파일 3개와 검사기, 엔진 도구 및 설치 ZIP이 모두 같은 시험의 원본인지 확인하세요.",
             verified="전용 엔진 모의 수업 결과 파일 3개와 원본이 일치합니다.",
             completed="전용 엔진 점검이 끝났습니다. 결과 폴더에서 RESULT.html을 여세요.")


def checker(path, cpu=None):
    raw = _read(path, check.LIMIT)
    pin = sha256(raw).hexdigest()
    arch = next((k for k, digest in CHECKERS.items() if pin == digest), None)
    engine.require(arch and (cpu is None or arch == cpu), "media")
    assets = check.payload(raw)
    engine.require(assets[0] == arch and report.image(arch) == engine.media.image(arch), "media")
    return assets


def exclusive_endpoint():
    if any(os.path.lexists(p) for p in ("/run/docker.sock", "/run/docker.pid")):
        raise engine.Failure("default_engine")


def unchanged(cpu, env, start, *, ready=True):
    exclusive_endpoint()
    engine.require(engine.info(cpu, env) == start, "changed")
    engine.require(not engine.docker(env, "ps", "--all", "--quiet"), "occupied")
    if ready:
        engine.require(engine.image_ready(cpu, env), "needs_grader")


def prepare(assets, env, start):
    cpu, _, grader, _ = assets
    unchanged(cpu, env, start, ready=False)
    present = engine.image_ready(cpu, env)
    with TemporaryDirectory(prefix="ag-engine-", dir="/tmp") as folder:
        tool = Path(folder) / "grader.pyz"
        trial._write(tool, grader)
        stamp = _stamp(tool.lstat())
        child = dict(env, TMPDIR=folder)
        def invoke(mode):
            unchanged(cpu, env, start, ready=False)
            return engine.media._invoke(tool, stamp, cpu, child, mode)
        invoke("--verify-only")
        status = invoke("--check")
        engine.require(status == ("reused" if present else "missing"), "changed")
        if not present:
            engine.require(invoke("--install") == "installed", "load")
            engine.require(invoke("--check") == "reused", "grader")
        unchanged(cpu, env, start)
    return "present" if present else "installed"


def result_page(result, edition, cpu, tool_pin):
    body = result.copy()
    engine.require(body.pop("engine_sha256", None) == tool_pin, "report")
    report.validate(body, edition, cpu, CHECKERS[cpu])
    page = report.render(body)
    marker = b"</h1>"
    engine.require(page.count(marker) == 1, "report")
    return page.replace(marker, marker + (
        f"<p>전용 채점 엔진 · 작업자 2개 · 도구 지문 {tool_pin[:12]}</p>").encode())


def verify(folder, edition, cpu, tool_pin):
    try:
        result = trial.pair(folder)
        page = result_page(result, edition, cpu, tool_pin)
        engine.require(page == _read(folder / "RESULT.html", 256 << 10), "report")
    except (ValueError, KeyError, TypeError, OSError, Stop):
        raise engine.Failure("report") from None
    return result


def exercise(args, env, start, assets, edition, raw, source, tool, pin):
    from institution_guard import exclusive_rehearsal

    cpu, cache, _, driver = assets
    out = args.output
    trial._destination(out)
    child = {k: env[k] for k in ("PATH", "LANG", "LC_ALL", "USER", "DOCKER_HOST", "DOCKER_CONFIG") if k in env}
    child.update(PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
                 PIP_NO_CACHE_DIR="1", NEXT_TELEMETRY_DISABLED="1", npm_config_offline="true")
    check_tools(out, child)
    with exclusive_rehearsal():
        unchanged(cpu, child, start)
        engine.probe(cpu, child)
    with qa_run.attempt(out, args.archive) as (work, result):
        child["HOME"] = str(work / "home")
        Path(child["HOME"]).mkdir()
        trial._write(work / "input/server.zip", raw)
        check.field_cache.extract(cache, work / "cache", cpu)
        with ZipFile(tool) as packed:
            extra = packed.read(DRIVER)
        command = trial._driver(work, source, {**driver, DRIVER: extra}, child)
        command[-1] = work / "driver" / DRIVER
        unchanged(cpu, child, start)
        short = Path(mkdtemp(dir="/tmp", prefix="ag-class-"))
        folder = short / "run"
        print("전용 엔진 모의 수업 시작 · 임시 위치", short, flush=True)
        trial._exercise([*command, "--operator", edition, "--sha256", report.PINS[edition],
                         "--image", report.image(cpu), "--offline", work / "cache",
                         "--archive", work / "input/server.zip", "--replacement", "--output", folder], work, child)
        receipt = trial.pair(folder)
        unchanged(cpu, child, start)
        total = sum(m.st_size for p in work.rglob("*") if stat.S_ISREG((m := p.lstat()).st_mode))
        result.update(passed=True, production_approved=False, trial=receipt, edition=edition, architecture=cpu,
                      archive_sha256=report.PINS[edition], kit_sha256=CHECKERS[cpu], engine_sha256=pin,
                      temporary_file_bytes=total + receipt["temporary_file_bytes"])
        final = dict(result, scratch_removed=True)
        html = result_page(final, edition, cpu, pin)
        engine.require(_read(args.archive, 34 << 20) == raw and sha256(_read(tool, 1 << 20)).hexdigest() == pin
                       and sha256(_read(args.checker, check.LIMIT)).hexdigest() == CHECKERS[cpu], "media")
    engine.require(trial.pair(out) == final and trial.pair(folder) == receipt, "report")
    trial._write(out / "RESULT.html", html)
    verify(out, edition, cpu, pin)
    for name in ("verified.json", "summary.json"):
        (folder / name).unlink()
    folder.rmdir()
    short.rmdir()


def act(args, cpu, tool):
    if args.action == "verify":
        # Recheck the three files on an offline workstation without runtime privileges.
        arch = checker(args.checker)[0]
        edition, _ = check.operator(_read(args.archive, 34 << 20))
        verify(args.output, edition, arch, sha256(_read(tool, 1 << 20)).hexdigest())
        return "verified"
    engine.local(cpu)
    os.umask(0o077)
    exclusive_endpoint()
    if args.action in ("status", "probe", "run"):
        return engine.act(args, cpu)
    env = engine.environment(os.environ)
    engine.check_cli(env)
    assets = checker(args.checker, cpu)
    start = engine.info(cpu, env)
    if args.action == "prepare":
        return prepare(assets, env, start)
    engine.require(args.action == "trial", "command")
    raw = _read(args.archive, 34 << 20)
    edition, source = check.operator(raw)
    from institution_guard import GuardError
    try:
        exercise(args, env, start, assets, edition, raw, source, tool, sha256(_read(tool, 1 << 20)).hexdigest())
    except GuardError as exc:
        raise Stop(str(exc)) from None
    return "completed"


def parse(argv):
    parser = ArgumentParser(allow_abbrev=False, description="Ubuntu 24.04 전용 채점 엔진 · " + VERSION)
    modes = parser.add_subparsers(dest="action", required=True)
    for mode, label in [("status", "전용 엔진과 이미지 점검"), ("prepare", "검사기에서 채점기 등록"),
                        ("probe", "격리 실행 확인"), ("trial", "40명 모의 수업 및 복원"),
                        ("verify", "서버 실행 없이 결과 확인"), ("run", "지정한 명령에만 엔진 연결")]:
        sub = modes.add_parser(mode, help=label, allow_abbrev=False)
        if mode in ("prepare", "probe", "status"):
            sub.add_argument("--json", action="store_true")
        if mode == "run":
            sub.add_argument("command", nargs=REMAINDER)
        if mode in ("prepare", "trial", "verify"):
            for name in (("checker",) if mode == "prepare" else ("checker", "archive", "output")):
                sub.add_argument("--" + name, required=True, type=_cli_path, action="append")
    args = parser.parse_args(argv)
    for name in ("checker", "archive", "output"):
        if hasattr(args, name):
            paths = getattr(args, name)
            if len(paths) != 1:
                parser.error("각 경로를 한 번씩만 지정하세요.")
            setattr(args, name, paths[0])
    if args.action == "run":
        if len(args.command) < 2 or args.command[0] != "--" or not args.command[1]:
            parser.error(HINTS["command"])
        args.command = args.command[1:]
    return args


def main():
    args = parse(sys.argv[1:])
    cpu = engine.ARCH.get(platform.machine())
    message = None
    try:
        engine.require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
                       and sys.flags.no_site and sys.dont_write_bytecode, "account")
        code = act(args, cpu, _cli_path(sys.argv[0]))
        ok = code in ("ready", "installed", "present", "passed", "completed", "verified")
    except (engine.Failure, engine.media.MediaError) as exc:
        code, ok = str(exc), False
    except Stop as exc:
        code, ok, message = "media", False, str(exc)
    except KeyboardInterrupt:
        code, ok = "interrupted", False
    except (OSError, ValueError, KeyError, TypeError):
        code, ok = "media", False
    except Exception:
        code, ok = "internal", False
    if code not in HINTS:
        code, ok = "internal", False
    if getattr(args, "json", False):
        print(json.dumps(dict(schema="autograde.engine.v1", release=VERSION, cpu=cpu, ok=ok,
                              code=code, production_approved=False), sort_keys=True))
    else:
        print(f"[{code}] {message or HINTS[code]}", file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1
