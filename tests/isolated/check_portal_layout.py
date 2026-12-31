"""Build and check the current student and faculty screens in disposable storage."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import check_portal_checkout as checkout, portal_browser_smoke as browser, portal_source_bundle
from scripts.maintenance import stable_run
from scripts.qa_files import _read, _require


def checks():
    paths = {test.script.relative_to(ROOT) for test in browser.CHECKS}
    paths.update(Path("scripts") / name for name in (
        "portal_browser_smoke.py", "check_student_portal_fixture.py", "check_nextjs_pilot.py",
        "maintenance/qa_run.py", "maintenance/verified_builds.py", "qa_files.py", "check_portal_checkout.py"))
    paths.add(Path(__file__).resolve().relative_to(ROOT))
    return {path: _read(ROOT / path, 2 << 20) for path in sorted(paths)}


def prepare(stage, sources, tools):
    for path, data in sources.items():
        if path.startswith(("src/autograde/", "web/")):
            target = stage / path
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(data)
    for name, data in tools.items():
        path = stage / name
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open("xb") as f:
            f.write(data)
    # Share only installed dependencies. The running developer portal and its
    # .next directory are never selected as an output location.
    (stage / "web/node_modules").symlink_to(ROOT / "web/node_modules", target_is_directory=True)


def exercise(stage):
    env = dict(browser.environment(), PYTHONPATH=str(stage / "src"), CI="1")
    for cmd in (["node_modules/typescript/bin/tsc", "--noEmit", "--incremental", "false"],
                ["node_modules/next/dist/bin/next", "build", "--webpack"]):
        subprocess.run(["node", *cmd], cwd=stage / "web", env=env, check=True, timeout=360)
    output = stage / "screens"
    subprocess.run([sys.executable, "-B", "scripts/portal_browser_smoke.py", "--output", str(output)],
                   cwd=stage, env=env, check=True, timeout=1200)
    groups = checkout.browser_results(output)
    for test in browser.CHECKS:
        data = json.loads(_read(output / test.name / test.report, 2 << 20))
        browser.validate_result(test.name, data)
    return groups


def run(dest):
    _require(dest.resolve() == dest and dest.is_relative_to(ROOT / "build")
             and dest != ROOT / "build" and dest.parent.is_dir(), "저장소 build 안의 전용 하위 경로를 선택하세요.")
    # The local screen check uses web/ directly. A clean checkout has no
    # sibling delivery folder, and deferred cleanup must still bind its ticket
    # to an existing input directory. Keep delivery aliases out of scratch.
    web = ROOT / "web"
    delivery = (ROOT.parent / "output").resolve()
    _require(web.is_dir() and web.resolve() == web and not dest.is_relative_to(delivery)
             and not delivery.is_relative_to(dest), "웹 원본과 배포 폴더 밖의 전용 경로를 확인하세요.")
    tools = checks()
    # Retry the same test plan at the same destination after fixing a portal
    # defect. A changed plan or modified diagnostic tree cannot be reclaimed.
    key = sha256(b"portal-layout-v1\0")
    for name, data in tools.items():
        key.update(str(name).encode() + b"\0" + sha256(data).digest())
    with stable_run.attempt(dest, web, retry_key=key.hexdigest()) as (stage, proof):
        if stage is None:
            print("이전 검사 통과 기록으로 대기 중인 정리만 처리했습니다.")
            return
        info, sources = portal_source_bundle.inspect(ROOT)
        prepare(stage, sources, tools)
        groups = exercise(stage)
        _require(groups == sorted(c.name for c in browser.CHECKS) and checks() == tools
                 and portal_source_bundle.inspect(ROOT)[0]["inputs_sha256"] == info["inputs_sha256"],
                 "검사 중 입력이 변경되어 작업 사본을 보존합니다.")
        proof.update(passed=True, synthetic=True, production_approved=False, screen_groups=groups,
                     inputs_sha256=info["inputs_sha256"], checks_sha256=key.hexdigest(),
                     screenshots=len(list((stage / "screens").rglob("*.png"))),
                     scratch_bytes=sum(p.stat().st_size for p in stage.rglob("*")
                                       if not p.is_symlink() and p.is_file()))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if (not __debug__ or sys.version_info[:2] != (3, 12) or os.name != "posix"
            or os.geteuid() == 0 or not (ROOT / "web/node_modules/next/dist/bin/next").is_file()):
        parser.error("Mac·Linux 일반 계정의 Python 3.12와 web의 npm ci 결과가 필요합니다.")
    os.umask(0o077)
    dest = args.output.absolute()
    run(dest)
    report = json.loads(_read(dest / "summary.json", 65536))
    _require(report["passed"] is True and report["scratch_removed"] is True
             and set(os.listdir(dest)) == {"verified.json", "summary.json"}, "점유가 끝나면 같은 경로로 정리를 재개하세요.")
    print(f'Chrome {len(report["screen_groups"])}개 묶음 통과 · 임시 빌드와 캡처 정리 완료 · {dest}/summary.json')
