"""Autograde R10.49.19 · Ubuntu 24.04 Python 수업 오프라인 준비와 모의 수업"""
import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import shlex
import stat
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZipFile

if __package__:
    from . import ubuntu_readiness_4919 as ready
    from . import prepare_offline_classroom as offline
else:
    import ubuntu_readiness_4919 as ready
    import prepare_offline_classroom as offline

RELEASE = "R10.49.19"
FILES = frozenset(("Autograde-Python-Institution-R10.49.19.zip", "Autograde-Classroom-Check.pyz",
                   "Feedback-Check.pyz", "Autograde-Ubuntu.pyz", "setup.py", "START.html", "README.md", "SHA256SUMS"))
TARGET = "ubuntu-amd64"
UBUNTU = "Autograde-Ubuntu.pyz"
FEEDBACK = "Feedback-Check.pyz"
GRADER = "4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab"
FEEDBACK_SHA = "065b58d1198dadcdaa5dd5adfa001e59456c270e0ba44e1a52bb15eac886e21f"
COUNTS = dict.fromkeys(("students", "same_case_failures", "recipients", "acknowledgements",
                        "foreign_reads_denied", "foreign_acknowledgements_denied", "latest_scores_unchanged",
                        "verified_logouts", "followup_retries", "followup_improved", "followup_compared",
                        "followup_confirmed", "followup_private_denials"), 20)
COUNTS.update(publications=1, duplicate_denied=1, pending_after=0)


class Stop(Exception):
    pass


def require(value, action):
    if not value:
        raise Stop(action)


def read_original(root, name):
    """Read and hash the same file description. A positive preflight can become stale."""
    size, digest = ready.PINS[name]
    path = root / name
    require(path.resolve(strict=True) == path, "수령 경로에 링크가 있습니다. 원본 ZIP을 복사하세요.")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        meta = os.fstat(fd)
        require(stat.S_ISREG(meta.st_mode) and meta.st_size == size and meta.st_nlink == 1,
                f"{name} 원본의 크기와 형식을 확인하세요.")
        data = stream.read(size + 1)
    require(len(data) == size and hashlib.sha256(data).hexdigest() == digest,
            f"{name} 내용이 다릅니다. 새 원본을 확인하세요.")
    return data


def save(path, data):
    with path.open("xb") as stream:
        stream.write(data)


def unpack(source, edition, folder):
    name = f"offline/{edition}/{TARGET}.zip"
    with ZipFile(BytesIO(read_original(source, ready.SETUP))) as payload:
        require(len(payload.infolist()) == len(FILES) and set(payload.namelist()) == FILES,
                "설치 ZIP 파일 목록을 확인하세요.")
        for item in FILES:
            save(folder / item, payload.read(item))
    dest = folder / name
    dest.parent.mkdir(mode=0o700, parents=True)
    save(dest, read_original(source, name))
    return dest


def environment(source, home):
    """No proxies, registry settings or credentials from the operator's shell."""
    dirs = []
    for name in ("node", "npm", "python3", "git", "openssl", "nginx", "docker"):
        directory = ready.tool(name, source, directory=True)
        require(directory, f"{name} 경로가 달라졌습니다. 사전 점검을 다시 실행하세요.")
        dirs.append(str(directory))
    dirs = list(dict.fromkeys(dirs + ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]))
    endpoint = ready.docker_socket()
    require(endpoint.startswith("/"), ready.REMOTE)
    return dict(PATH=os.pathsep.join(dirs), HOME=str(home), LANG="C.UTF-8", LC_ALL="C.UTF-8",
                DOCKER_HOST="unix://" + endpoint, NEXT_TELEMETRY_DISABLED="1",
                PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1", npm_config_offline="true")


def run_tool(folder, env, name, *args, output=None):
    proc = subprocess.run([sys.executable, "-ISB", folder / name, *args], cwd=folder,
                          stdin=subprocess.DEVNULL, stdout=output, env=env)
    require(proc.returncode == 0, f"{name} 실행이 중단됐습니다. 해당 단계의 안내를 확인하세요.")


def prepare(source, edition, folder, env):
    print("2/4 · 원본을 다시 대조하고 선택한 설치판을 준비합니다.", flush=True)
    bundle = unpack(source, edition, folder)
    run_tool(folder, env, "setup.py", "--prepare", "--offline", "--target", TARGET, "--edition", edition)
    run_tool(folder, env, UBUNTU, "--edition", edition)
    server = folder / "server"
    print("3/4 · Python과 웹 패키지를 새 캐시에 설치하고 모듈을 불러옵니다.", flush=True)
    cache = folder / "cache"
    script = folder / "offline.env"
    with script.open("xb") as output:
        run_tool(folder, env, "server/prepare_offline_classroom.py", "activate", "--release",
                 server / edition, "--bundle", bundle, "--cache", cache, output=output)
    # Do not eval or source child output. Derive the environment from the packaged helper.
    exports = offline.exports(cache)
    expected = "".join(f"export {k}={shlex.quote(v)}\n" for k, v in exports.items()).encode()
    require(script.read_bytes() == expected, "오프라인 설정을 확인할 수 없습니다. 환경 파일을 적용하지 마세요.")
    env.update(exports)
    run_tool(folder, env, UBUNTU, "--edition", edition, "--verify-only")
    run_tool(folder, env, FEEDBACK, "--root", server, "--edition", edition, "--verify-only",
             output=subprocess.DEVNULL)
    complete = folder / "verified-offline.env"
    script.rename(complete)
    return server


def install_hint(folder, edition):
    """Describe a known install-stage stop. A failure report never authorizes further steps."""
    try:
        report, = folder.glob(f"Ubuntu-{edition}-*/Autograde-Web-*/classroom-20.json")
        result = json.loads(offline.local(report, 64 << 10))
        spec = offline.WEB_RELEASES[f"{RELEASE}-{edition}"]
        run, = result["runs"]
        if not (result.get("schema") == "autograde.institution-rehearsal.v1"
                and result.get("kit_sha256") == spec.kit and result.get("runner_sha256") == spec.checker
                and result.get("image_sha256") == GRADER and result.get("image_platform") == "linux/amd64"
                and result.get("synthetic") is True and result.get("production_approved") is False
                and result.get("passed") is False and result.get("failed_stage") == "install"
                and run.get("scenario") == "fresh" and run.get("passed") is False):
            return ""
        seconds = run.get("seconds")
        if type(seconds) not in (int, float) or not 0 <= seconds <= 86400:
            return ""
    except (offline.Stop, AttributeError, KeyError, OSError, RecursionError, RuntimeError, TypeError, ValueError):
        return ""
    return (f"새 설치와 반복 설치 확인 중단 · 이번 시험 전체 경과 {seconds:.1f}초. "
            "20명 제출은 검증되지 않았고 공통 피드백 시험은 시작하지 않았습니다. "
            "GUIDE.md 5절에서 설치 의존성, 임시 공간, 내부 포트와 시험 시간 제한을 확인하세요.")


def rehearse(folder, env, edition, register):
    print("4/4 · 서버 설치와 반복 설치를 확인한 뒤 20명의 제출과 공통 피드백을 차례로 검사합니다.", flush=True)
    extra = ["--install-grader"] if register else []
    try:
        run_tool(folder, env, UBUNTU, "--edition", edition, "--run", *extra)
    except Stop:
        hint = install_hint(folder, edition)
        if hint:
            raise Stop(hint) from None
        raise
    # The packaged Ubuntu runner validates provenance, freshness, HTML, grades and counts.
    reports = list(folder.glob(f"Ubuntu-{edition}-*/Autograde-Web-*/classroom-20.json"))
    require(len(reports) == 1, "이번 시험에서 생성된 20명 결과가 한 개여야 합니다.")
    report = reports[0]
    require(report.resolve(strict=True) == report and report.with_suffix(".html").is_file(),
            "이번 수업의 JSON과 HTML 보고서를 확인하세요.")
    print("모의 수업 보고서 ·", report.with_suffix(".html"), flush=True)
    feedback = folder / "feedback.json"
    run_tool(folder, env, FEEDBACK, "--root", folder / "server", "--edition", edition,
             "--run", "--report", feedback)
    check = json.loads(feedback.read_bytes())
    metrics = check["metrics"]
    release = offline.WEB_RELEASES[f"{RELEASE}-{edition}"]
    require(check.get("schema") == "autograde.batch-feedback-check.v2" and check.get("workers") == 8
            and check["release"] == RELEASE and check["edition"] == edition and check["mode"] == "run"
            and check["passed"] is True and check["synthetic"] is True and check["production_approved"] is False
            and check["image_sha256"] == GRADER and check["image_platform"] == "linux/amd64"
            and check["kit_sha256"] == release.kit and check.get("runner_sha256") == release.checker
            and check.get("tool_sha256") == FEEDBACK_SHA
            and metrics == COUNTS and all(type(v) is int for v in metrics.values()),
            "공통 피드백 결과와 설치판을 확인하세요.")
    print("공통 피드백과 재제출 확인 ·", feedback)
    print("채점기 설정값을 확인할 때 server/amd64/의 채점기 점검 명령을 사용하세요.")


def handle(source, home, args):
    status = ready.check(source, args.edition, True)
    if args.json:
        print(json.dumps(status, ensure_ascii=False))
        return int(not status["ok"])
    print(f"1/4 · Ubuntu 신규 시험 장비 · {ready.EDITIONS[args.edition]} · 오프라인")
    for row in status["checks"]:
        print(("통과" if row["ok"] else "확인 필요") + " · " + row["label"])
        if not row["ok"]:
            print("  " + row["action"])
    if not status["ok"]:
        print("확인 필요", status["failures"], "건 · 문제를 해결한 뒤 같은 명령으로 다시 점검하세요.")
        return 1
    if not args.prepare and not args.run:
        print("장비 점검 통과 · 준비와 채점은 실행하지 않았습니다. 준비만 하려면 --prepare를 추가하세요.")
        return 0
    env = environment(source, home)
    require(home.is_dir() and home.resolve(strict=True) == home and home.stat().st_uid == os.geteuid()
            and not home.stat().st_mode & 0o022 and all(ch.isprintable() for ch in str(home)),
            "본인의 홈 폴더와 쓰기 권한을 확인하세요.")
    folder = Path(tempfile.mkdtemp(dir=home, prefix=f"autograde-{args.edition}-"))
    print("새 수령 폴더 ·", folder, flush=True)
    server = prepare(source, args.edition, folder, env)
    print("서버 준비 완료 ·", server / "INSTALL.md")
    print("이 셸에서 직접 설치를 계속할 때 사용할 환경 파일 ·", folder / "verified-offline.env")
    if args.run:
        rehearse(folder, env, args.edition, args.install_grader)
        print("모의 수업과 공통 피드백 시험 통과 · 기관 운영 승인 및 교내망 검수는 별도입니다.")
    else:
        print("4/4 · 실제 채점은 생략했습니다. GUIDE.md 1절 ‘준비한 폴더에서 이어서 진행’을 확인하세요.")
    return 0


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--edition", required=True, choices=ready.EDITIONS)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--json", action="store_true", help="장비 점검 결과만 JSON으로 출력")
    options.add_argument("--prepare", action="store_true", help="새 수령 폴더와 오프라인 환경 준비")
    options.add_argument("--run", action="store_true", help="새 폴더에서 준비부터 두 모의 수업까지 실행")
    parser.add_argument("--install-grader", action="store_true", help="최초 한 번 승인된 로컬 채점기 등록")
    args = parser.parse_args(argv)
    if args.install_grader and not args.run:
        parser.error("--install-grader는 --run과 함께 사용하세요.")
    return args


def main():
    args = parse(sys.argv[1:])
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__):
        raise SystemExit("python3.12 -ISB Ubuntu-Lab.pyz 로 실행하세요.")
    os.umask(0o077)
    try:
        tool = Path(sys.argv[0]).absolute()
        require(tool.resolve(strict=True) == tool, "도구와 입력 파일을 직접 복사한 폴더에서 실행하세요.")
        return handle(tool.parent, Path.home(), args)
    except Stop as exc:
        print("확인 필요 ·", exc, file=sys.stderr)
    except (KeyError, TypeError, AttributeError, ValueError, OSError, BadZipFile, subprocess.SubprocessError):
        print("실행 중단 · 원본 ZIP, 설치 계정 권한, 저장 공간과 모의 수업 결과를 확인하세요.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
