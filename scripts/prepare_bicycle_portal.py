"""Build a disposable faculty rehearsal on the development Mac, from this checkout.

Uses the local virtualenv, Node modules and already provisioned Docker image.
Produces no institution installer. Never include local pilot data or credentials.
"""
from argparse import ArgumentParser
from html import escape
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
from scripts import prepare_faculty_live as host
from scripts.prepare_python_rehearsal import TEMPLATES, _local_room, once

LAB = "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6"
STUDENT = "6eaa5c454defae8c582da82529eb9f43625192f09165076be58cc386228147a3"
SUPPORT = (
    "scripts/demo_python_class.py", "tests/isolated/classroom_https.py",
    "scripts/deploy/deploy.py", "scripts/deploy/deployment_config.py", "scripts/deploy/supervisor.py",
    "config/nginx-autograde-portal.conf.example", "config/nginx-autograde-next.locations.conf.example",
    "web/package.json", "web/package-lock.json", "web/next-env.d.ts", "web/next.config.ts", "web/tsconfig.json",
    "web/tests/fixtures.ts",  # Synthetic rows imported by /app/preview.
)
CHECK = "실행 환경 점검.command"


def desk(partial):
    """Keep the same CSP, role boundaries, timer and cancellation as the existing Mac trial."""
    page = (TEMPLATES / "live-desk.html").read_text(encoding="utf-8")
    steps = (TEMPLATES / "bicycle-steps.html").read_text(encoding="utf-8")
    script = (TEMPLATES / "bicycle-steps.js").read_text(encoding="utf-8")
    start = page.index('  <section class="files"')
    page = page[:start] + once(steps, "PARTIAL_CODE", escape(partial)) + page[page.index("</main>", start):]
    page = once(page, "  let pending = false;", script + "\n  let pending = false;")
    page = once(page, "    pending = false;", "    guide(snapshot);\n    pending = false;")
    page = once(page, "코드 제출 · 의견 확인 · 재제출", "연습 실행 · 힌트 확인 · 재제출")
    return once(page, "</style>", """
textarea{box-sizing:border-box;display:block;width:100%;margin:12px 0;padding:12px;
  background:var(--pale);color:var(--ink);font:15px/1.5 ui-monospace,monospace;
  border:1px solid var(--line);border-radius:8px;white-space:pre}
textarea:focus-visible{outline:3px solid var(--focus);outline-offset:3px}
details[open]{padding-bottom:12px}
</style>""")


def stage_host(runtime):
    # Apply only in the new local copy. Keep released .14 and .24 source pins intact.
    server = runtime / "faculty_live.py"
    shutil.copyfile(ROOT / "scripts/faculty_live.py", server)
    _local_room(runtime, {server: server.read_bytes()})
    room = runtime / "mac_room.py"
    room.write_text(once(room.read_text(encoding="utf-8"), 'http_server = "builtin-pilot"',
                         'http_server = "uvicorn-asgi"'), encoding="utf-8")
    # -I deliberately keeps sibling files off sys.path. Only the private
    # prepared directory may provide the Mac room adapter.
    code = once(server.read_text(encoding="utf-8"), "import mac_room\n",
                "import sys\nsys.path.insert(0, str(Path(__file__).resolve().parent))\nimport mac_room\n")
    code = once(code, "    with demo._serve_demo(",
                "    from autograde.asgi_server import create_asgi_server\n    with demo._serve_demo(")
    code = once(code, "identities=identities) as session:", "identities=identities, server_factory=create_asgi_server) as session:")
    server.write_text(code, encoding="utf-8")


def copy_sources(source):
    for path in SUPPORT:
        (source / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, source / path, follow_symlinks=False)
        if (source / path).is_symlink():
            raise ValueError(f"연결된 파일 대신 원본을 사용하세요. {path}")
    for folder, extensions in [
        ("src/autograde", {".py", ".js", ".css", ".json", ".html", ".md"}),
        ("web/src", {".ts", ".tsx", ".css", ".json", ".svg", ".js"}),
    ]:
        for file in (ROOT / folder).rglob("*"):
            relative = file.relative_to(ROOT)
            if file.is_symlink():
                raise ValueError(f"연결된 파일을 복사할 수 없습니다. {relative}")
            if (file.suffix not in extensions or not file.is_file()
                    or any(p.startswith(".") or p == "__pycache__" for p in relative.parts)):
                continue
            (source / relative).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(file, source / relative)


def build_web(source):
    web = source / "web"
    (web / "node_modules").symlink_to((ROOT / "web/node_modules").resolve(strict=True), target_is_directory=True)
    env = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG") if k in os.environ}
    env["NEXT_TELEMETRY_DISABLED"] = "1"
    subprocess.run(["node", "node_modules/next/dist/bin/next", "build", "--webpack"],
                   cwd=web, env=env, check=True, timeout=420)
    if not (web / ".next/BUILD_ID").is_file():
        raise ValueError("시연용 Next.js 빌드가 없습니다.")
    cache = web / ".next/cache"
    if cache.is_dir():
        shutil.rmtree(cache)


def provision(dest, lab, student):
    if os.path.lexists(dest):
        raise ValueError("새 시연 폴더 경로를 지정하세요. 기존 폴더는 유지됩니다.")
    if platform.system() != "Darwin" or platform.machine() != "arm64" or os.geteuid() == 0:
        raise ValueError("Apple Silicon Mac의 일반 사용자로 실행하세요.")
    lab_data = host.checked(lab, LAB, 8 << 20)
    student_data = host.checked(student, STUDENT, 8 << 20)
    with TemporaryDirectory(dir=dest.parent, prefix=".bicycle-") as scratch:
        kit = Path(scratch).resolve() / "class"
        runtime = kit / ".live"
        source = runtime / "Autograde-Institution-Python/source"
        (source / "release").mkdir(parents=True)
        (source / "release/Autograde-Python-Lab.zip").write_bytes(lab_data)
        copy_sources(source)
        stage_host(runtime)
        files = runtime / "Samples"
        (files / "student").mkdir(parents=True)
        (files / "student" / host.STUDENT).write_bytes(student_data)
        partial = (source / "src/autograde/workshops/python_bicycle/instructor/partial.py").read_text(encoding="utf-8")
        (files / "1-60.py").write_text(partial, encoding="utf-8")
        (files / "2-100.py").write_text(once(partial, "extra_minutes // 10", "(extra_minutes + 9) // 10"),
                                        encoding="utf-8")
        (runtime / "live-desk.html").write_text(desk(partial), encoding="utf-8")
        for name, launch in [(host.BOOT, host.launcher()), (CHECK, '#!/bin/bash\nset -eu\ncd "$(dirname "$0")"\n'
                                                                  'exec "./수업 시작.command" --check\n')]:
            (kit / name).write_text(launch, encoding="utf-8")
            (kit / name).chmod(0o700)
        (kit / "먼저 읽기.txt").write_text(
            "이 Mac 전용 Python 시연\n\nDocker Desktop과 Chrome을 준비하세요. 먼저 ‘실행 환경 점검’을 실행하세요.\n"
            "‘수업 시작’을 두 번 클릭하고 교수자 카드에서 시작하세요. 별도 로그인이나 ZIP 업로드는 필요 없습니다.\n"
            "Chrome 창 메뉴의 ‘수업 전환 · Autograde’에서 각 역할, 예시 코드와 시연 순서를 찾을 수 있습니다.\n"
            "제출 전에도 코드를 저장하고 싶다면 ‘다른 자리에서 이어 쓰기’ 안내를 펼쳐 보세요.\n"
            "모의 계정 전용입니다. 실제 학생 정보는 입력하지 마세요. 종료하거나 45분이 지나면 임시 수업이 정리됩니다.\n"
            "이 폴더는 현재 Mac의 개발 환경을 사용합니다. 다른 PC로 복사하거나 학생에게 배포하지 마세요.\n",
            encoding="utf-8")
        build_web(source)
        subprocess.run([kit / CHECK], check=True, timeout=150)
        if os.path.lexists(dest):
            raise ValueError("시연 폴더가 이미 존재합니다.")
        kit.rename(dest)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("dest", "lab", "student"):
        parser.add_argument("--" + key, required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        provision(args.dest.absolute(), args.lab, args.student)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"시연 준비 중단 · {exc}") from None
    print("수업 준비 완료 ·", args.dest / host.BOOT)


if __name__ == "__main__":
    main()
