"""Validate the R10.49.27 offline field kit. Run the packaged prepare.pyz."""
from __future__ import annotations

import argparse
from contextlib import contextmanager, redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

if __package__:
    from . import classroom_trial as grader, prepare_offline_classroom as offline, ubuntu_classroom_4927 as classroom
    from . import ubuntu_trial_guard_4920 as guard
else:
    # The archive is the only application import root under -ISB. Do not
    # search the unpacked handoff or working directory for classroom.py.
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__):
        sys.exit("python3.12 -ISB prepare.pyz 로 실행하세요.")
    import classroom
    import classroom_trial as grader
    import prepare_offline_classroom as offline
    import ubuntu_trial_guard_4920 as guard

SERVERS = {
    "standard": "4812eaeec1f5195704a4d8b8b3b47476b5b155c59c0eea5418905d6a8e8a84e6",
    "google": "04182ab4a538a50b748d08c401d08a86515659a687b99d2609a8d6f5f520efe6",
}
RUNNER = "7ae078c38662417cde3c5da5fc9e14a40b7ee51e12814c59b046236c4443fb10"
# Only dependency bytes are shared with the earlier delivery. No acceptance
# record, server, test result or approval is imported from it.
BUNDLES = {
    "standard": "94f7a4297cadc45b54e9734900efa8c00b8418c13eddc0b2912f4ea297f33d7d",
    "google": "039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5",
}
TARGET = "ubuntu-amd64"


def location(path):
    # Accept ../output but never walk through a symlink.
    normal = Path(os.path.abspath(path))
    offline.check(path.resolve() == normal, "심볼릭 링크 대신 실제 경로를 지정하세요.")
    return offline._location(normal)


def pinned(path, expected, limit):
    try:
        raw = offline.local(location(path), limit)
    except FileNotFoundError:
        raise offline.Stop(f"{path.name} 원본 파일의 위치를 확인하세요.") from None
    offline.check(sha256(raw).hexdigest() == expected, f"{path.name} SHA-256 불일치 · 판과 원본을 확인하세요.")
    return raw


def locks(kit, runner, edition):
    files = offline._server_locks(kit)
    with ZipFile(BytesIO(runner)) as qa:
        files["qa-requirements.txt"] = qa.read("qa-requirements.txt")
    expected = {**offline.LOCK_PINS, "uv.lock": offline.WEB_UV_LOCK, "package-lock.json": offline.LOCK_4918}
    if edition == "google":
        expected["server-requirements.txt"] = offline.GOOGLE_REQUIREMENTS
    offline.check({name: sha256(data).hexdigest() for name, data in files.items()} == expected,
                  "서버와 점검기의 의존성 명세가 다릅니다.")
    origin = offline.baseline(files)
    manifest = offline.manifest(TARGET, offline.dependencies(files, TARGET)[0], origin=origin)
    offline.check(sha256(manifest).hexdigest() == offline.MANIFEST_PINS_4918[origin][TARGET],
                  "Ubuntu 패키지 목록을 확인하세요.")
    return files


def activate(files, bundle, cache, installer, install, *, manual=True):
    offline.check(sys.version_info[:2] == (3, 12) and offline.host() == TARGET and os.geteuid() != 0,
                  "Ubuntu 24.04 x86-64에서 일반 계정과 Python 3.12를 사용하세요.")
    offline.check(not any(Path(name).exists() for name in ("/.dockerenv", "/run/.containerenv")),
                  "컨테이너 밖의 Ubuntu 시험 장비에서 실행하세요.")
    dest = offline._new(location(cache))
    env = grader.local_environment()
    grader.check_tools(dest, env)
    # Capture the exports until both the offline installation and grader probe
    # succeed. A failed install must not produce a usable partial env file.
    exports = StringIO()
    with tempfile.TemporaryDirectory(prefix="ubuntu-prep-") as tmp:
        stage = Path(tmp).resolve()
        (stage / "grader.pyz").write_bytes(installer)
        with redirect_stdout(exports):
            offline.activate(files, bundle, dest)
        try:
            grader.prepare(stage, "amd64", install, env)
        except BaseException:
            shutil.rmtree(dest)
            raise
    if manual:
        print("로컬 Docker 채점기 확인 완료 · 모의 수업 검증은 별도로 진행하세요.", file=sys.stderr)
        sys.stdout.write(exports.getvalue())


@contextmanager
def offline_environment(cache):
    # The embedded verifier copies its process environment for QA3. Use the
    # actual values, never shell-evaluate the text printed by manual activation.
    settings = offline.exports(cache)
    previous = {key: os.environ.get(key) for key in settings}
    try:
        os.environ.update(settings)
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def prepare(root, args):
    edition = args.edition
    # Reject an existing destination before even probing the Docker daemon.
    # The verifier checks it again at the point of exclusive directory creation.
    output = offline._new(location(args.rehearse)) if args.rehearse is not None else None
    kit = pinned(root / "server" / f"{edition}.tar.gz", SERVERS[edition], 10 << 20)
    runner = pinned(root / "QA3.pyz", RUNNER, 2 << 20)
    installer = pinned(root / "grader.pyz", grader.GRADERS["amd64"], 64 << 20)
    files = locks(kit, runner, edition)
    # Pin before opening the archive. Work only from the private, verified
    # copy so replacing the input path cannot change the activation.
    with tempfile.TemporaryDirectory(prefix="ubuntu-deps-") as tmp:
        bundle = Path(tmp).resolve() / "ubuntu-amd64.zip"
        bundle.write_bytes(pinned(args.bundle, BUNDLES[edition], offline.MAX_BUNDLE))
        if args.verify_only:
            result = offline.verify(files, bundle)
            print(json.dumps(dict(result, edition=edition, release="R10.49.27", mode="verify-only")))
        elif output is not None:
            classroom.check_clock()
            cache = bundle.parent / "cache"
            activate(files, bundle, cache, installer, args.install_grader, manual=False)
            print("로컬 Docker 채점기 확인 완료 · 작업자 4개로 모의 수업을 시작합니다.", flush=True)
            with offline_environment(cache):
                classroom.rehearse(argparse.Namespace(edition=edition, workers=4, run=True, output=output),
                                    root, supervise=guard.run)
        else:
            activate(files, bundle, args.cache, installer, args.install_grader)


def main():
    parser = argparse.ArgumentParser(description="Ubuntu 24.04 x86-64 오프라인 수업 준비", allow_abbrev=False)
    parser.add_argument("--edition", required=True, choices=tuple(SERVERS))
    parser.add_argument("--bundle", required=True, type=Path, help="선택한 판의 ubuntu-amd64.zip")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--verify-only", action="store_true", help="전달 파일만 확인하고 설치하지 않음")
    modes.add_argument("--cache", type=Path, help="새 캐시 경로 지정 · 성공 시 셸 환경 변수 출력")
    modes.add_argument("--rehearse", type=Path, metavar="NEW_OUTPUT",
                       help="임시 캐시로 20명 모의 수업까지 실행 · 작업자 4개 · 새 결과 폴더 지정")
    parser.add_argument("--install-grader", action="store_true", help="이 시험 장비의 Docker에 채점 이미지 등록 허용")
    args = parser.parse_args()
    if args.verify_only and args.install_grader:
        parser.error("--verify-only와 --install-grader는 함께 사용할 수 없습니다.")
    try:
        prepare(location(Path(sys.argv[0])).parent, args)
    except KeyboardInterrupt:
        parser.exit(130, "실행을 중단했습니다. 다시 시도할 때 새 경로를 지정하세요.\n")
    except classroom.Stop as exc:
        parser.exit(1, f"모의 수업 중단 · {exc}\n")
    except (offline.Stop, grader.Stop) as exc:
        parser.exit(1, f"준비 중단 · {exc}\n")
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, subprocess.SubprocessError):
        parser.exit(1, "실행 중단 · 원본 파일 위치와 권한, 여유 공간, Docker 응답과 결과 기록을 확인하세요.\n")


if __name__ == "__main__":
    main()
