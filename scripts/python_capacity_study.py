"""One-command comparison of two fresh institutional Python classroom installations."""
from __future__ import annotations

import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile

import classroom_trial as host
import python_capacity_review as review
import python_web_rehearsal as web
import ubuntu_rehearsal_report as rehearsal


RELEASE = "R10.49.17"
CARRIER = "Autograde-Python-Institution-" + RELEASE + ".zip"
CARRIER_PIN = "99da77a19a9dd241ef174596b011587aec7e2e6cc939ca5ab0e9e20d22f6d62b"
LABELS = {"standard": "표준판", "google": "Google 선택판"}
CURRENT = {pin: title for pin, title in web.EDITIONS.items() if title.startswith(RELEASE + " · ")}
FEEDBACK_KITS = {pin: title for pin, title in web.EDITIONS.items()
                 if pin in CURRENT or title.startswith(("R10.49.13 · ", "R10.49.14 · ", "R10.49.15 · ", "R10.49.16 · "))}
SERVERS = {
    **{title: pin for pin, title in FEEDBACK_KITS.items()},
    "R10.42": "1d089cfe8f484e0608f8362d008e795b9a0929de846954757d7a1ca9943eb2f5",
    "R10.44": "627c2162d0c4ec26aba13c3398670f5ad294c2f6a1617a0a421965dc9c8a9e15",
    "R10.45": "ebcc4b589892d9e22fe143de4276569285f0f707ce64d79430a1242c95f68f18",
    "R10.46": "198ab0589c2bfd43667c58a26913cb1152a579711158d77852f122acaa61a67f",
    "R10.48": "2aaa94aa7a026416c1c536a8cfa6365533830664dbe52ed04eb11571ec7ee895",
    "R10.47": "40173da9e1d9fa5b4f6327c9431aeb7dff69e3a7f1911bb1321bad63f4b44b9d",
}
IMAGE = re.compile(r"[a-z0-9][a-z0-9.:-]*(?:/[a-z0-9][a-z0-9._-]*)+@sha256:[a-f0-9]{64}")


def _component(path, edition, arch):
    """Open only the selected server and grader after checking the complete carrier."""
    if (path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= 128 << 20):
        raise ValueError(f"점검 도구 옆에 {CARRIER} 원본을 두세요.")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != CARRIER_PIN:
        raise ValueError("기관 ZIP 검증값이 다릅니다. 출처와 버전을 확인하세요.")
    with zipfile.ZipFile(BytesIO(raw)) as bundle:
        server = bundle.read(f"{edition}/{host.KIT}")
        grader = bundle.read(f"{arch}/Autograde-Python-Grader-linux-{arch}.pyz")
    if (CURRENT.get(hashlib.sha256(server).hexdigest()) != f"{RELEASE} · {LABELS[edition]}"
            or hashlib.sha256(grader).hexdigest() != host.GRADERS[arch]):
        raise ValueError("선택한 판과 채점기 검증값을 확인하세요.")
    return server, grader


def _edition_study(tool, args, runner):
    arch = {("darwin", "arm64"): "arm64", ("linux", "x86_64"): "amd64"}.get(
        (sys.platform, platform.machine().lower()))
    if not arch:
        raise ValueError("Apple Silicon Mac 또는 Ubuntu 24.04 x86-64에서 실행하세요.")
    server, grader = _component(tool.with_name(CARRIER), args.edition, arch)
    if hashlib.sha256(runner).hexdigest() != web.CHECKER:
        raise ValueError("비교 도구의 내장 검사기가 기존 수업 시험과 다릅니다.")
    print(f"{RELEASE} · {LABELS[args.edition]} · 서버, 채점기, 내장 검사기 대조 완료", flush=True)
    if args.verify_only:
        print("파일만 확인했습니다. 장비 점검과 수업 시험은 실행하지 않았습니다.")
        return
    with tempfile.TemporaryDirectory(prefix="ag-compare-") as tmp:
        stage = Path(tmp).resolve()
        args.kit = stage / host.KIT
        args.kit.write_bytes(server)
        (stage / "grader.pyz").write_bytes(grader)
        env = host.local_environment()
        host.check_tools(args.output, env)
        args.image = host.prepare(stage, arch, False, env)
        study(args, runner, env=env)


def _read_server(path):
    if not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= 64 << 20:
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest in SERVERS.values():
            return data, digest
    raise ValueError(f"{', '.join(SERVERS)} 기관용 Autograde-Institution-Python.tar.gz 중 한 원본을 지정하세요.")


def _example(server, workers):
    """Use the verified package's example, never a real institution's settings."""
    host = "macos" if sys.platform == "darwin" else "ubuntu"
    name = f"Autograde-Institution-Python/source/config/deployment/institution-{host}.example.json"
    with tarfile.open(server, "r:gz") as archive:
        profile = json.loads(archive.extractfile(name).read())
    if (profile["platform"] != host or profile["deployment"] != "institution"
            or profile["http_server"] != "uvicorn-asgi" or profile["instructor_assignment_languages"] != "python"):
        raise ValueError("기관용 Python 설치 설정을 확인할 수 없습니다.")
    profile["worker_count"] = workers
    return json.dumps(profile, ensure_ascii=False, indent=2) + "\n"


def _evidence(report, digest, runner_pin, image_pin, route, count, students):
    data = review._load(report)
    channel, metrics, _ = review._validate(data)
    if (channel != ("web_capacity" if route == "web" else "capacity")
            or data["kit_sha256"] != digest or data["runner_sha256"] != runner_pin
            or data["image_sha256"] != image_pin
            or metrics["workers"] != count or metrics["students"] != students):
        raise ValueError("설치본, 시험 도구, 클래스 규모 또는 작업자 수가 요청과 다릅니다.")
    if digest in FEEDBACK_KITS and route == "web":
        required = review.CORE_CHECKS | rehearsal.REQUIRED | {channel}
        if (runner_pin != web.CHECKER or set(data["runs"][0]["checks"]) != required
                or not {"restore", "guidance", "retry_stages"} <= metrics.keys()):
            raise ValueError("현재 판의 웹 시험에 필요한 수업 점검, 답안 복원, 피드백 또는 재시도 기록이 없습니다.")
    return data


def _measure(runner, server, digest, args, route, count, env):
    report = args.output / f"{route}-{count}.json"
    flag = "--web-class-size" if route == "web" else "--class-size"
    # Omitting the override exercises the shipped setting. The runner checks
    # both the installed CSV and the worker count reported at server startup.
    override = [] if digest in FEEDBACK_KITS and count == 4 else ["--workers", str(count)]
    cmd = [sys.executable, "-ISB", runner, "--kit", server, "--sha256", digest,
           "--image", args.image, flag, str(args.students), *override, "--phases", "--report", report]
    if subprocess.run(cmd, env=env).returncode:
        raise ValueError(f"{report.name} 시험을 중단했습니다. 앞의 안내와 남아 있는 결과를 확인하세요.")
    return _evidence(report, digest, hashlib.sha256(runner.read_bytes()).hexdigest(),
                     args.image.rsplit(":", 1)[1], route, count, args.students)


def _write(path, content):
    with path.open("x", encoding="utf-8") as stream:
        stream.write(content)


def study(args, runner_bytes, *, env=None):
    server_bytes, digest = _read_server(args.kit)
    baseline, alternative = args.compare
    routes = ("web", "ide") if args.route == "both" else (args.route,)
    args.output.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory(prefix="ag-study-") as tmp:
        runner = Path(tmp) / "check-python-capacity.pyz"
        server = Path(tmp) / "Autograde-Institution-Python.tar.gz"
        runner.write_bytes(runner_bytes)
        server.write_bytes(server_bytes)
        pairs = {}
        for route in routes:
            pair = {}
            # Reverse the order on the second route to avoid always testing
            # the same setting last. Keep the report's baseline unchanged.
            for count in (reversed(args.compare) if route == "ide" else args.compare):
                label = "학생 웹" if route == "web" else "IDE API"
                default = " (설치 기본값)" if count == 4 and digest in FEEDBACK_KITS else ""
                print(f"\n{label} · 모의 학생 {args.students}명 · 채점 작업자 {count}개{default}", flush=True)
                pair[count] = _measure(runner, server, digest, args, route, count, env)
            pairs[route] = pair[baseline], pair[alternative]
        extra = (dict(ide_baseline=pairs["ide"][0], ide_candidate=pairs["ide"][1])
                 if len(routes) == 2 else {})
        html = review.render_comparison(*pairs[routes[0]], target_seconds=args.target_seconds, **extra)
        for count in args.compare:
            _write(args.output / f"workers-{count}.example.json", _example(server, count))
        _write(args.output / "START.html", html)
    print("START.html에서 결과를 비교하세요. 두 설정 예시는 신규 설치용이며 서버에 적용하지 않았습니다.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=f"모의 수업으로 임시 서버의 채점 작업자 수를 비교합니다. 지원 설치본 {', '.join(SERVERS)}")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--kit", type=Path, help="기관용 서버 원본 tar.gz")
    source.add_argument("--edition", choices=LABELS, help=f"도구 옆의 {CARRIER}에서 사용할 판")
    parser.add_argument("--verify-only", action="store_true", help="--edition의 파일 대조만 실행")
    parser.add_argument("--image", help="--kit에 사용할 격리 채점 이미지 이름@sha256:다이제스트")
    parser.add_argument("--students", type=int, default=20, help="동시 제출 인원 20~60명, 기본 20명")
    parser.add_argument("--target-seconds", type=int, help="첫 제출과 재제출에 적용할 P95 목표 시간(1~360초)")
    parser.add_argument("--compare", type=int, nargs=2, default=(4, 8), metavar=("BASE", "OTHER"),
                        help="비교할 작업자 수 두 개(각 1~16개, 기본 4개와 8개)")
    parser.add_argument("--route", choices=("both", "web", "ide"),
                        help="--edition은 웹, --kit은 웹과 IDE API 모두 시험하는 것이 기본입니다.")
    parser.add_argument("--output", type=Path, help="새로 만들 결과 폴더")
    args = parser.parse_args(argv)
    args.route = args.route or ("web" if args.edition else "both")
    if args.verify_only and (not args.edition or args.output):
        parser.error("--verify-only는 --edition과 함께 결과 폴더 없이 사용하세요.")
    if not args.verify_only and not args.output:
        parser.error("--output에 새 결과 폴더를 지정하세요.")
    if args.target_seconds is not None and not 1 <= args.target_seconds <= 360:
        parser.error("목표 시간은 1~360초의 정수로 지정하세요.")
    if not 20 <= args.students <= 60 or len(set(args.compare)) != 2 or not all(1 <= n <= 16 for n in args.compare):
        parser.error("인원은 20~60명, 작업자 수는 1~16개 중 서로 다른 두 값으로 지정하세요.")
    if args.edition and args.image is not None:
        parser.error("--edition은 기관 ZIP의 로컬 채점기를 사용합니다. --image를 제외하세요.")
    if args.kit and not IMAGE.fullmatch(args.image or ""):
        parser.error("로컬에 준비한 채점 이미지의 전체 이름과 SHA-256이 필요합니다.")
    if (sys.version_info[:2] != (3, 12) or sys.platform not in {"darwin", "linux"}
            or os.geteuid() == 0 or not __debug__):
        parser.error("전용 시험 장비에서 일반 사용자로 Python 3.12를 실행하세요.")
    if args.output and os.path.lexists(args.output):
        parser.error("결과 폴더가 이미 있습니다. 새 경로를 지정하세요.")
    os.umask(0o077)
    try:
        with zipfile.ZipFile(sys.argv[0]) as archive:
            runner = archive.read("check-python-capacity.pyz")
        if args.edition:
            _edition_study(Path(sys.argv[0]).resolve(strict=True), args, runner)
        else:
            study(args, runner)
    except (ValueError, host.Stop) as error:
        parser.error(str(error))
    except (KeyError, OSError, tarfile.TarError, zipfile.BadZipFile, subprocess.SubprocessError):
        parser.error("시험 도구와 서버 묶음, 새 결과 폴더의 권한 및 디스크 여유를 확인하세요.")


if __name__ == "__main__":
    main()
