"""Check the unopened institutional handoff on a teaching host."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp
from zipfile import BadZipFile, ZipFile

if __package__:
    from .build_ubuntu_classroom import DEFAULT as RELEASE, RELEASES
    from . import check_ubuntu_host as machine, classroom_trial as host
    from . import prepare_offline_classroom as offline, ubuntu_rehearsal_report as report
    PIN = RELEASES[RELEASE]
else:
    from _ubuntu_handoff import PIN, RELEASE
    import check_ubuntu_host as machine, classroom_trial as host
    import prepare_offline_classroom as offline, ubuntu_rehearsal_report as report


SOURCE = f"Autograde-Python-Institution-{RELEASE}.zip"
LABELS = {"standard": "표준판", "google": "Google 선택판"}
REVIEW = "Ubuntu 24.04 x86-64에서 선택한 판으로 새로 진행한 20명 수업의 classroom-20.json을 확인하세요."
LIMIT = 128 << 20


def stage(source, edition, folder):
    """Only extract the three reviewed inputs, never sample reports or student files."""
    if not source.is_file():
        raise host.Stop(f"{SOURCE} 원본과 점검기를 같은 폴더에 두세요.")
    raw = offline.local(source, LIMIT)
    if sha256(raw).hexdigest() != PIN:
        raise host.Stop(f"{RELEASE} 기관 ZIP의 SHA-256이 다릅니다. 압축을 다시 만들지 말고 원본을 사용하세요.")
    pins = offline.WEB_RELEASES[f"{RELEASE}-{edition}"]
    with ZipFile(BytesIO(raw)) as kit:
        for name, target, pin in (
            (edition + "/" + host.KIT, host.KIT, pins.kit),
            (edition + "/" + offline.WEB, offline.WEB, pins.wrapper),
            ("amd64/Autograde-Python-Grader-linux-amd64.pyz", "grader.pyz", host.GRADERS["amd64"]),
        ):
            data = kit.read(name)
            if sha256(data).hexdigest() != pin:
                raise host.Stop("선택한 설치본과 점검기, 채점기가 일치하지 않습니다.")
            with (folder / target).open("xb") as stream:
                stream.write(data)
    if offline.reviewed_release(folder)[0] != f"{RELEASE}-{edition}":
        raise host.Stop("선택한 판의 파일 구성을 확인하세요.")


def preflight(tool):
    # Do not invoke any tool from the transfer directory or a relative search path.
    if (not machine._ubuntu() or platform.machine() != "x86_64" or not os.geteuid()
            or any(Path(p).exists() for p in ("/.dockerenv", "/run/.containerenv"))):
        raise host.Stop("Ubuntu 24.04 LTS x86-64 시험 서버에서 컨테이너 밖의 일반 사용자로 실행하세요.")
    blocked = {Path.cwd().resolve(), tool.resolve().parent}
    paths = []
    for directory in os.get_exec_path():
        item = Path(directory)
        if item.is_absolute() and item.is_dir() and not any(item.resolve().is_relative_to(p) for p in blocked):
            paths.append(str(item.resolve()))
    if not paths:
        raise host.Stop("설치 도구가 포함된 절대 경로를 PATH에 지정하세요. 시험 폴더는 제외합니다.")
    os.environ["PATH"] = os.pathsep.join(paths)
    os.environ.pop("NODE_OPTIONS", None)
    checks = machine.check()
    for row in checks["checks"]:
        print("통과" if row["ok"] else "확인 필요", "·", row["label"], row["action"])
    if not checks["ok"]:
        raise host.Stop("확인 필요 항목을 해결하고 같은 명령을 다시 실행하세요.")
    env = host.local_environment()
    host.check_tools(None, env)
    print("통과 · 18080~18082 포트와 결과 폴더 쓰기 권한")
    return env


def profile_for(edition):
    pins = offline.WEB_RELEASES[f"{RELEASE}-{edition}"]
    return dict(arch="x86_64", workers=8, kit_sha256=pins.kit, runner_sha256=pins.checker,
                image_sha256=host.IMAGES["amd64"], image_platform="linux/amd64", require_stages=True,
                require_restore=pins.restore, require_guidance=pins.guidance,
                release=f"{RELEASE} · {LABELS[edition]}", guidance={})


def review(record, edition, *, started=None):
    try:
        data = report.capacity._load(record)
        m = report._verified(data, profile_for(edition))
        required = report.capacity.CORE_CHECKS | report.REQUIRED | {"web_capacity"}
        if data["runs"][0]["checks"].keys() != required:
            raise ValueError
        stamp = datetime.fromisoformat(data["started_utc"])
        if started is not None and not started <= stamp <= datetime.now(timezone.utc):
            raise ValueError
    except (OSError, KeyError, ValueError, OverflowError, TypeError, RecursionError):
        raise host.Stop(REVIEW) from None
    print(f"{RELEASE} {LABELS[edition]} · {stamp:%Y-%m-%d %H:%M} UTC · Ubuntu 수업 기록 형식·수치 확인")
    print(f"학생 {m['students']}명 · 제출 {m['web_submissions']}건 · 점수 조회 {m['portal_results']}건 · "
          f"자동 재시도 {sum(m['retries'].values())}회")
    print(f"학생 점수 확인 P95 · 첫 제출 {m['first_visible_seconds']['p95']:.2f}초 · "
          f"재제출 {m['final_visible_seconds']['p95']:.2f}초")
    if "restore" in m:
        print(f"최신 제출본 {m['restore']['verified_latest']}건 복원 · 이전 제출본과 다른 학생 답안 접근 차단")
    if "guidance" in m:
        print(f"개별 피드백 {m['guidance']['acknowledged']}명 확인 · 재제출 후 첫 답안과 확인 시각 유지")
    print("기록 자체로 시험 장소나 실물 장비, 교내망 접속과 운영 승인을 증명하지 않습니다.")


def run(folder, edition, env, install):
    host.prepare(folder, "amd64", install, env)
    print("격리 채점기 확인 · 모의 학생 20명의 제출을 시작합니다.", flush=True)
    # Never scan the handoff or an existing result directory for a successful run.
    output = Path(mkdtemp(prefix="Ubuntu-" + edition + "-", dir=Path.cwd()))
    started = datetime.now(timezone.utc)
    child = subprocess.run([sys.executable, "-ISB", folder / offline.WEB, "--run"], cwd=output, env=env)
    if child.returncode:
        raise host.Stop("모의 수업을 마치지 못했습니다. 이번 실행의 터미널 안내와 결과 폴더를 확인하세요.")
    records = list(output.glob("Autograde-Web-*/classroom-20.json"))
    if len(records) != 1 or records[0].resolve() != records[0]:
        raise host.Stop(REVIEW)
    record = records[0]
    with ZipFile(folder / offline.WEB) as wrapper:
        template = wrapper.read("ubuntu_rehearsal_report.html").decode()
    passed, expected = report.render(record, profile_for(edition), template, 0)
    if not passed or offline.local(record.with_suffix(".html"), 64 << 10) != expected.encode():
        raise host.Stop("이번 시험의 결과 화면과 점검 기록을 함께 확인하세요.")
    review(record, edition, started=started)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description=f"기관 시험판 {RELEASE} · 기본은 Ubuntu 장비와 파일 점검입니다.")
    parser.add_argument("--edition", choices=LABELS, default="standard", help="기관 설치판 선택. 기본은 표준판입니다.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--verify-only", action="store_true", help="기관 ZIP과 시험 도구만 대조합니다.")
    modes.add_argument("--run", action="store_true", help="이미 준비한 로컬 채점기로 모의 수업을 실행합니다.")
    modes.add_argument("--review", type=Path, metavar="classroom-20.json", help="다른 장비에서 받은 수업 기록을 오프라인으로 검사합니다.")
    parser.add_argument("--install-grader", action="store_true", help="--run과 함께 사용하면 로컬 채점 이미지를 등록합니다.")
    args = parser.parse_args()
    if args.install_grader and not args.run:
        parser.error("--install-grader는 승인된 장비의 첫 실행에서 --run과 함께 사용하세요.")
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
            and sys.version_info[:2] == (3, 12)):
        parser.error("python3.12 -ISB Autograde-Ubuntu.pyz 로 실행하세요.")
    try:
        if args.review:
            review(args.review, args.edition)
            return 0
        os.umask(0o077)
        tool = Path(sys.argv[0]).resolve(strict=True)
        with TemporaryDirectory(prefix="ag-host-") as tmp:
            folder = Path(tmp).resolve()
            stage(tool.with_name(SOURCE), args.edition, folder)
            print(f"{RELEASE} {LABELS[args.edition]} · 서버와 채점기, 점검 파일 일치")
            if args.verify_only:
                print("장비와 실제 채점은 검사하지 않았습니다.")
                return 0
            env = preflight(tool)
            if args.run:
                run(folder, args.edition, env, args.install_grader)
            else:
                print("장비 점검 통과 · 채점기 등록 및 수업 시험은 남아 있습니다. 준비한 장비에서 --run을 추가하세요.")
            return 0
    except (host.Stop, offline.Stop) as exc:
        print("확인 필요 ·", exc, file=sys.stderr)
    except (ValueError, OSError, KeyError, BadZipFile, subprocess.SubprocessError):
        print("파일 위치, 저장 공간, 실행 권한과 Docker 상태를 확인하세요.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
