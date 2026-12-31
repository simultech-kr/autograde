"""Ubuntu 24.04 Python 수업 점검 · CPU를 자동으로 선택합니다."""
import argparse
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import secrets
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, BadZipFile

VERSION = "R10.49.31"
KITS = {
    "amd64": "9b53e1c1ccdc1385d3c29974cc3a27f9f551083b7eda97529392e3867cae6cf9",
    "arm64": "cf4a9dcebd162bffba35880c46c03f8d5d132ecda01151756393e2474a76aadf",
}
BUNDLES = {
    "amd64": {
        "standard": "94f7a4297cadc45b54e9734900efa8c00b8418c13eddc0b2912f4ea297f33d7d",
        "google": "039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5",
    },
    "arm64": {
        "standard": "051c5b48d37edc87b8baa68b67bbf137c53efbf9a39075808a5eb3bdb43d202e",
        "google": "d3926703de45ab0e382860670c1a458552e03525db3c9f5a1e9e0dad6faf1114",
    },
}


def target():
    if sys.platform != "linux" or sys.version_info[:2] != (3, 12):
        raise ValueError("Ubuntu 24.04의 Python 3.12로 실행하세요.")
    info = platform.freedesktop_os_release()
    cpu = {"x86_64": "amd64", "aarch64": "arm64"}.get(platform.machine())
    if not cpu or (info.get("ID"), info.get("VERSION_ID")) != ("ubuntu", "24.04"):
        raise ValueError("Ubuntu 24.04가 설치된 x86-64 또는 ARM64 PC에서 실행하세요.")
    if os.geteuid() == 0:
        raise ValueError("sudo 없이 시험용 일반 계정으로 실행하세요.")
    return cpu


def checked(path, pin, limit):
    message = f"{path.name} 파일을 확인하세요. 선택한 판의 원본을 같은 폴더 구조로 다시 복사하세요."
    try:
        if path.resolve(strict=True) != path or not path.is_file():
            raise ValueError(message)
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as src:
            if not stat.S_ISREG(os.fstat(src.fileno()).st_mode):
                raise ValueError(message)
            data = src.read(limit + 1)
    except OSError:
        raise ValueError(message) from None
    if len(data) > limit or sha256(data).hexdigest() != pin:
        raise ValueError(message)
    return data


def stage(folder, work, cpu, edition):
    """Only extract the complete, pinned bytes into a newly created private directory."""
    kit = folder / cpu / f"Autograde-Ubuntu-Field-{VERSION}-{cpu}.zip"
    bundle = f"ubuntu-{cpu}.zip"
    transfer = folder / "offline" / edition / bundle
    with ZipFile(BytesIO(checked(kit, KITS[cpu], 72 << 20))) as archive:
        archive.extractall(work)
    local = work / bundle
    with local.open("xb") as out:
        out.write(checked(transfer, BUNDLES[cpu][edition], 120 << 20))
    return local


def execute(folder, args):
    cpu = target()
    edition = args.edition
    workers = args.workers or 4
    label = "표준판" if edition == "standard" else "Google 선택판"
    print(f"Ubuntu 24.04 · {cpu} · {VERSION} · {label}", flush=True)
    with TemporaryDirectory(prefix="autograde-lab-") as tmp:
        work = Path(tmp).resolve(strict=True)
        bundle = stage(folder, work, cpu, edition)
        cmd = [sys.executable, "-ISB", work / "prepare.pyz", "--edition", edition, "--bundle", bundle]
        check = subprocess.run([*cmd, "--verify-only"], cwd=work, stdout=subprocess.PIPE)
        if check.returncode:
            return 1
        verified = json.loads(check.stdout)
        if (not isinstance(verified, dict) or verified.get("mode") != "verify-only"
                or verified.get("release") != VERSION or verified.get("edition") != edition
                or verified.get("target") != f"ubuntu-{cpu}"
                or verified.get("sha256") != BUNDLES[cpu][edition]):
            raise ValueError("의존성 확인 결과와 시험 장비가 다릅니다.")
        print(f'파일 확인 완료 · Python {verified["wheels"]}개 · npm {verified["npm_tarballs"]}개', flush=True)
        if not args.rehearse:
            print("아직 서버와 채점기를 실행하지 않았습니다. 모의 수업은 --rehearse 옵션으로 진행하세요.")
            return 0
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        home = Path.home().resolve(strict=True)
        output = home / f"autograde-test-31-{edition}-{stamp}-{secrets.token_hex(3)}"
        if os.path.lexists(output):
            raise ValueError("결과 경로가 이미 있습니다. 이전 기록을 보존하고 다시 실행하세요.")
        if args.install_grader:
            cmd.append("--install-grader")
        print(f"모의 학생 20명 · 채점 작업자 {workers}개 · 결과 폴더 {output}", flush=True)
        run = subprocess.run([*cmd, "--workers", str(workers), "--rehearse", output], cwd=work)
        if run.returncode:
            return 1
        for filename in ("report.json", "RESULT.html"):
            path = output / filename
            if not path.is_file() or path.resolve() != path or path.stat().st_size == 0:
                raise ValueError("결과 저장을 확인하지 못했습니다. 결과 폴더와 디스크 여유를 확인하세요.")
        return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--edition", choices=("standard", "google"), default="standard",
                        help="기본은 표준판, Google 선택판은 google")
    parser.add_argument("--rehearse", action="store_true", help="임시 서버에서 모의 수업 실행 · 기본은 파일 확인만")
    parser.add_argument("--install-grader", action="store_true", help="로컬 Docker에 채점 이미지 등록 · 시험 후 유지")
    parser.add_argument("--workers", choices=(4, 8), type=int, help="동시 채점 작업자 수 · 기본 4")
    args = parser.parse_args(argv)
    if (args.install_grader or args.workers) and not args.rehearse:
        parser.error("--install-grader와 --workers는 --rehearse와 함께 사용하세요.")
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__):
        parser.error("python3.12 -ISB check-lab.py 로 실행하세요.")
    try:
        return execute(Path(__file__).resolve(strict=True).parent, args)
    except ValueError as exc:
        print(f"점검 중단 · {exc}", file=sys.stderr)
    except (OSError, BadZipFile, RuntimeError, KeyError):
        print("점검 중단 · 원본, 설치 경로, 임시 폴더 권한과 디스크 공간을 확인하세요.", file=sys.stderr)
    except KeyboardInterrupt:
        print("점검을 중단했습니다. 진행 중인 작업과 결과 폴더를 확인하세요.", file=sys.stderr)
        return 130
    return 1


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
