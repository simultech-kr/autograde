"""Run a pinned instructor kit in a disposable local classroom and record observed results."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import date
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import queue
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
import zipfile

WHEEL = "school_autograde-0.1.0-py3-none-any.whl"
KIT_INPUTS = {
    WHEEL, "runtime/fixed-stdio/Dockerfile", "scripts/author-python.command",
    "scripts/demo-python.command", "scripts/demo_python_class.py", "scripts/ide/demo-macos-seat.mjs",
    "scripts/prepare-python-demo.command", "scripts/teach-python.command",
    "scripts/python_demo_console.html", "scripts/python_demo_console.py",
}
KIT_PATHS = {"server/" + name for name in KIT_INPUTS} | {
    "server/KIT-SHA256.json", "START-HERE.txt", "class-preview.html", "student/starter.zip",
    "instructor/assignment.json", "instructor/grading-private.zip", "instructor/partial.py",
    "instructor/solution.py", "server/docs/operations/python-class-demo.md",
    "server/docs/testing/python-feedback.md", "server/docs/testing/python-instructor-evaluation.md",
}
DEPENDENCIES = ("cffi", "cryptography", "defusedxml", "dill", "et_xmlfile", "openpyxl",
                "pycparser", "pyjevsim", "python-multipart")
IMAGE = r"[a-z0-9][a-z0-9.-]*(?::[0-9]{1,5})?(?:/[a-z0-9]+(?:[._-]+[a-z0-9]+)*)+@sha256:[0-9a-f]{64}"
ORIGIN = r"http://127\.0\.0\.1:[1-9][0-9]{3,4}"
EXPORT = "학기 정산 통과 · 전체 학생 CSV, ZIP 원본, 미제출 상태 확인"
RESTORED = "백업 복원 통과 · 과제 1개, 제출 3건, 강의자료 1개, 교수자 2단계 인증 확인"
RESUMED = "수업 재개 통과 · 이전 IDE 세션 거절, 새 수령 코드, 재제출 100점, 이전 최고 60점"
DENIED = "파기 이력 대조 통과 · 수업 보관 이전의 백업 복원 차단"


class TrialError(ValueError):
    """Messages contain no process output, course IDs, access URLs or credentials."""


def require(value, message):
    if not value:
        raise TrialError(message)


def unpack(kit, sha, folder):
    require(not kit.is_symlink() and kit.is_file() and kit.stat().st_size <= 64 << 20, "kit source")
    content = kit.read_bytes()
    require(hashlib.sha256(content).hexdigest() == sha, "kit SHA-256")
    with zipfile.ZipFile(io.BytesIO(content)) as zipped:
        members = zipped.infolist()
        require(len(members) == len(KIT_PATHS) and set(zipped.namelist()) == KIT_PATHS
                and sum(m.file_size for m in members) <= 64 << 20, "kit layout")
        for entry in members:
            require(entry.orig_filename == entry.filename and stat.S_ISREG(entry.external_attr >> 16)
                    and not entry.flag_bits & 1 and (not entry.filename.endswith(".command")
                    or entry.external_attr >> 16 & stat.S_IXUSR), "kit file type")
        checks = json.loads(zipped.read("server/KIT-SHA256.json"))
        require(isinstance(checks, dict) and checks.keys() == KIT_INPUTS, "kit manifest")
        for name, expected in checks.items():
            require(hashlib.sha256(zipped.read("server/" + name)).hexdigest() == expected, "kit member digest")
        for name in sorted(KIT_PATHS):
            target = folder / name
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(zipped.read(name))
            target.chmod(0o700 if name.endswith(".command") else 0o600)
    return len(checks)


def run(command, cwd, env, timeout=60):
    completed = subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=timeout)
    require(completed.returncode == 0, "subprocess exit")
    return completed.stdout.decode("utf-8").strip()


def local_environment(server, image):
    require(re.fullmatch(IMAGE, image), "pinned image")
    require(os.environ.get("DOCKER_HOST", "unix:///").startswith("unix:///"), "remote Docker")
    env = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "USER", "LANG", "DOCKER_CONTEXT", "DOCKER_CONFIG")
           if k in os.environ}
    # The browser helper prints only to a private pipe. Playwright opens the target itself.
    env.update(BROWSER="/bin/echo %s", PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1",
               PYTHONUNBUFFERED="1", PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    context = run(["docker", "context", "show"], server, env, 10)
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", context), "Docker context")
    endpoint = run(["docker", "context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}"],
                   server, env, 10)
    require(endpoint.startswith("unix:///"), "remote Docker")
    env["DOCKER_CONTEXT"] = context
    digests = json.loads(run(["docker", "image", "inspect", "--format", "{{json .RepoDigests}}", image],
                             server, env, 15))
    require(any(d.endswith("@" + image.split("@")[1]) for d in digests or []), "local image")
    return env


def install(server, env, image):
    # Only copy the runtime dependencies' regular distribution files, never the QA
    # environment's editable project, .pth hooks, configuration or launch scripts.
    folder = server / ".venv"
    require(not folder.exists(), "fresh venv")
    run([sys.executable, "-I", "-m", "venv", str(folder)], server, env)
    python = folder / "bin/python"
    site = Path(run([python, "-I", "-c", "import sysconfig;print(sysconfig.get_path('purelib'))"], server, env))
    require(site.resolve().is_relative_to(folder.resolve()), "venv isolation")
    for dependency in DEPENDENCIES:
        dist = importlib.metadata.distribution(dependency)
        root = Path(dist.locate_file("")).resolve()
        for item in dist.files or ():
            if ".." in item.parts or item.suffix in (".pyc", ".pth") or "__pycache__" in item.parts:
                continue
            source = Path(dist.locate_file(item))
            dest = site / item
            require(not item.is_absolute() and source.is_file() and not source.is_symlink()
                    and source.resolve().is_relative_to(root) and not dest.exists(), "dependency layout")
            dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copyfile(source, dest)
    pip = [python, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "--no-input"]
    run([*pip, "install", "--no-index", "--no-cache-dir", "--no-deps", str(server / WHEEL)], server, env)
    run([*pip, "check"], server, env)
    imported = run([python, "-I", "-c", "import autograde.python_workshop as m;print(m.__file__)"], server, env)
    require(Path(imported).resolve() == (site / "autograde/python_workshop.py").resolve(), "wheel origin")
    with zipfile.ZipFile(server / WHEEL) as package:
        for name in package.namelist():
            if name.startswith("autograde/") and not name.endswith("/"):
                require(".." not in Path(name).parts and (site / name).read_bytes() == package.read(name),
                        "installed wheel files")
    demo = server / "build/python-class-demo"
    demo.mkdir(mode=0o700, parents=True)
    (demo / "image.txt").write_text(image + "\n")


@contextmanager
def launched(server, env, *command):
    child = subprocess.Popen(command, cwd=server, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, encoding="utf-8")
    lines = queue.Queue()

    def read():
        with child.stdout:
            for line in child.stdout:
                lines.put(line.strip())
        lines.put(None)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    try:
        yield child, lines
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=30)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
                raise TrialError("launcher cleanup") from None
        reader.join(timeout=5)
        require(child.returncode == 0 and not reader.is_alive(), "launcher exit")


def wait_line(lines, pattern, deadline):
    while time.monotonic() < deadline:
        line = lines.get(timeout=max(.01, deadline - time.monotonic()))
        require(line is not None, "launcher stopped early")
        match = re.fullmatch(pattern, line)
        if match:
            return match[1]
    raise TrialError("launcher timeout")


def open_page(browser, url, **settings):
    origin = "http://" + urlsplit(url).netloc
    require(re.fullmatch(ORIGIN, origin) and 1024 <= urlsplit(url).port <= 65535, "loopback address")
    page = browser.new_page(locale="ko-KR", service_workers="block", **settings)
    errors = []
    page.on("pageerror", lambda _: errors.append("browser error"))

    def only_local(route):
        if route.request.url.startswith(origin + "/"):
            return route.continue_()
        errors.append("outside origin")
        return route.abort()

    page.route("**/*", only_local)
    require(page.goto(url).ok, "browser response")
    return page, errors


def authoring(server, env, browser):
    from playwright.sync_api import expect
    with launched(server, env, "./scripts/author-python.command") as (_, lines):
        end = time.monotonic() + 90
        url = wait_line(lines, rf"교수자\s+({ORIGIN}/courses/py101-[a-z0-9-]+/instructor/assignments/new)", end)
        password = wait_line(lines, r"교수자 계정\s+instructor\s+(\S+)", end)
        origin = "http://" + urlsplit(url).netloc
        page, errors = open_page(browser, url, http_credentials={
            "origin": origin, "username": "instructor", "password": password})
        form = page.locator(".assignment-create")
        expect(form.locator("[name=title]")).to_have_value("")
        expect(form.locator("[name=description]")).to_have_value("")
        expect(form.locator("select[name=language]")).to_have_value("python")
        page.close()
        require(not errors, "empty assignment login")


def guided(server, env, browser):
    from playwright.sync_api import expect
    with launched(server, env, "./scripts/teach-python.command", "--runtime", "docker") as (child, lines):
        url = wait_line(lines, rf"({ORIGIN}/#[-\w]{{40,75}})", time.monotonic() + 180)
        page, errors = open_page(browser, url)
        expect(page.locator("#app")).to_be_visible()
        page.locator('[data-next="1"]').click()
        scores = []
        for action, score in (("first", 60), ("second", 100)):
            page.locator("#" + action).click()
            expected = "이번 제출 60점" if score == 60 else "이번 제출 100점 · 이전 최고 60점"
            expect(page.locator("#score")).to_have_text(expected, timeout=120_000)
            scores.append(score)
        expect(page.locator("#roster tr").last.locator("td")).to_have_text(["990003", "만점", "100점", "60점"])
        page.locator("#end").click()
        page.locator("#confirm").click()
        expect(page.locator("#message")).to_contain_text("종료")
        page.close()
        require(not errors and child.wait(timeout=30) == 0, "guided exit")
        return scores


def restore_results(log):
    # In the shipped --restore-check these milestones are printed only after HTTP
    # CSV/ZIP/source checks, restoring a snapshot, re-authenticating and testing
    # a pre-destruction archive against the course's post-destruction state.
    lines = iter(log.splitlines())
    for marker in (EXPORT, RESTORED, RESUMED, DENIED):
        require(marker in lines, "missing restore milestone")


def verify(args):
    require(sys.version_info[:2] == (3, 12) and os.name == "posix", "Python 3.12 POSIX")
    require(not os.path.lexists(args.output), "new output file required")
    stage = "teacher kit"
    try:
        with tempfile.TemporaryDirectory(prefix="autograde-trial-") as directory:
            root = Path(directory).resolve()
            server = root / "server"
            members = unpack(args.kit, args.sha256, root)
            stage = "local Docker and fresh wheel installation"
            env = local_environment(server, args.image)
            install(server, env, args.image)
            stage = "offline Chrome"
            from playwright.sync_api import sync_playwright
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="chrome", headless=True,
                    args=["--no-proxy-server", "--disable-background-networking",
                          "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
                try:
                    stage = "empty authoring login"
                    authoring(server, env, browser)
                    stage = "guided browser grading"
                    scores = guided(server, env, browser)
                finally:
                    browser.close()
            stage = "semester export and restore-check"
            restore_results(run(["./scripts/demo-python.command", "--restore-check"], server, env, 300))
    except TrialError:
        raise
    except Exception as exc:
        # Playwright exceptions and child process output may contain the one-time credentials.
        raise TrialError(f"{stage} ({type(exc).__name__})") from None
    receipt = {
        "kit_sha256": args.sha256, "kit_members_verified": members, "image": args.image,
        "tested_on": date.today().isoformat(),
        "kit": {"fresh_install": True, "empty_authoring_login": True, "guided_browser_grading": scores,
                "previous_best": 60, "instructor_semester_export": True, "backup_and_restore": True,
                "archive_revival_denied": True},
    }
    args.output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as directory:
        candidate = Path(directory) / "receipt.json"
        candidate.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        candidate.chmod(0o600)
        os.link(candidate, args.output)
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, required=True)
    parser.add_argument("--sha256", required=True, help="Expected SHA-256 from the release owner")
    parser.add_argument("--image", required=True, help="Preloaded Docker repository@sha256:digest")
    parser.add_argument("--qa-python", type=Path, required=True, help="Python 3.12 with runtime dependencies and Playwright")
    parser.add_argument("--output", type=Path, required=True, help="New local evidence JSON file")
    args = parser.parse_args(argv)
    if not args.qa_python.is_file():
        parser.error("QA Python not found")
    if not sys.flags.isolated or not sys.dont_write_bytecode or args.qa_python.absolute() != Path(sys.executable):
        os.execv(args.qa_python, [str(args.qa_python), "-I", "-B", str(Path(__file__).resolve()), *sys.argv[1:]])
    try:
        verify(args)
    except TrialError as exc:
        parser.error(str(exc))
    except OSError:
        parser.error("cannot publish receipt")
    print("Teacher trial passed. Local synthetic course only.")


if __name__ == "__main__":
    main()
