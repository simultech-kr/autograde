"""Local Mac review of the actual institutional Python workbook importer."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
from io import BytesIO
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tarfile
import time
from tempfile import TemporaryDirectory
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import build_score_catalog_institution as score
import build_workbook_institution as workbook
from faculty_live import IMAGE, TrialError, require

FILENAME = "Autograde-Python-count-75_streak-80_best-4-instructor.zip"
PIN = "da9eae00e3848ac32766549f33124277dc299f841d5b18ac5c714badc006352a"


def docker(*args):
    try:
        return subprocess.check_output(["docker", *args], timeout=15, text=True, stdin=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.SubprocessError):
        raise TrialError("Docker Desktop을 실행하고 준비된 Python 채점 이미지를 확인하세요.") from None


def local_engine():
    require(not os.environ.get("DOCKER_HOST"), "로컬 Docker Desktop 환경을 선택하세요.")
    context = docker("context", "show")
    require(re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.-]*", context), "Docker 환경 이름을 확인하세요.")
    endpoint = docker("context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}")
    require(endpoint.startswith("unix:///"), "로컬 Docker 소켓을 선택하세요.")
    os.environ["DOCKER_CONTEXT"] = context
    require(docker("image", "inspect", IMAGE, "--format", "{{.Os}}") == "linux",
            "시연용 Linux 채점 이미지를 확인하세요.")


@contextmanager
def one_per_mac_user():
    with Path(__file__).open("rb") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise TrialError("시연이 이미 열려 있습니다. 기존 Chrome 시연 창으로 돌아가세요.") from None
        yield


def prepare(output, site, *, catalog=False):
    release = score if catalog else workbook
    try:
        server = output / ("Autograde-Python-Institution-" + release.VERSION) / "server"
        data, lab, _ = release.read_verified(server, "standard")
        private = None if catalog else workbook._checked(
            output / ("Autograde-Python-Workbook-" + workbook.VERSION) / "faculty" / FILENAME, PIN, 32 << 10)
    except (ValueError, OSError):
        label = "표준판" if catalog else "표준판과 교수자 수업 묶음"
        raise TrialError(f"{release.VERSION} {label}의 위치와 무결성을 확인하세요.") from None
    # Only unpack the pinned wheel from the verified server, never the uploaded ZIP.
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as tar:
        wheel = tar.extractfile("Autograde-Institution-Python/source/release/school_autograde-0.1.0-py3-none-any.whl")
        with ZipFile(BytesIO(wheel.read())) as package:
            package.extractall(site)
    sys.path.insert(0, str(site))
    return private, lab


def review(browser, session, content, *, check):
    from playwright.sync_api import expect

    web, _, course, token, _, admin, _ = session
    origin = web.public_base_url
    require(re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}", origin), "임시 수업 주소를 확인하세요.")
    context = browser.new_context(locale="ko-KR", service_workers="block", no_viewport=True,
                                  http_credentials=dict(origin=origin, username="instructor", password=token))
    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin + "/") else route.abort())
    context.route_web_socket("**/*", lambda socket: socket.close())
    page = context.new_page()
    page.set_default_timeout(15000)
    url = origin + f"/courses/{course}/instructor/assignments/import-term"
    catalog = content is None
    page.goto(url + ("#examples" if catalog else ""))
    form = page.locator("form[data-term-import]")
    if catalog:
        expect(form.locator("[data-catalog-panel]")).to_be_visible()
        expect(form.locator("[name=catalog]")).to_have_value("count-75,streak-80,best-4")
        expect(form.locator("[name=file]")).to_be_disabled()
        require(not admin.list_drafts(course), "모의 분반의 초기 상태를 확인하세요.")
        if not check:
            print("문제와 기준을 고른 뒤 과제 목록 확인을 누르세요. 창을 모두 닫거나 30분이 지나면 임시 수업이 삭제됩니다.", flush=True)
            wait_for_exit(browser, context)
            return
        form.locator("[data-value=streak]").select_option("70")
    else:
        form.locator("[name=file]").set_input_files(dict(name=FILENAME, mimeType="application/zip", buffer=content))
    form.locator("[data-term-preview]").click()
    expect(form.locator("[data-term-count]")).to_contain_text("합계 300점")
    expect(form.locator("[data-term-entry]")).to_have_count(3)
    expect(form.locator("[name=confirmed]")).not_to_be_checked()
    expect(form.locator("[type=submit]")).to_be_disabled()
    require(not admin.list_drafts(course), "저장 전 초안 상태가 다릅니다.")
    if catalog:
        expect(form.locator("[data-term-entry]").nth(1)).to_contain_text("70점 이상 최장 연속 통과")
    print("모의 분반 · 3개 선택 · 합계 300점 · 아직 저장된 초안이 없습니다.", flush=True)
    if check:
        context.close()
        return
    print("원하는 문제를 선택하고 분반을 확인한 뒤 저장하세요. 창을 모두 닫거나 30분이 지나면 임시 수업이 삭제됩니다.", flush=True)
    wait_for_exit(browser, context)


def wait_for_exit(browser, context):
    from playwright.sync_api import Error

    deadline = time.monotonic() + 1800
    wall = time.time() + 1800
    while browser.is_connected() and context.pages and time.monotonic() < deadline and time.time() < wall:
        tab = context.pages[0]
        try:
            tab.wait_for_timeout(400)
        except Error:
            if browser.is_connected() and not tab.is_closed():
                raise


def run(args):
    from playwright.sync_api import sync_playwright

    require(os.geteuid() != 0 and sys.version_info[:2] == (3, 12), "일반 사용자로 Python 3.12에서 실행하세요.")
    local_engine()
    print("로컬 교수자 시연을 준비합니다. 개인정보나 실제 수업 파일은 사용하지 마세요.", flush=True)
    with TemporaryDirectory(prefix="autograde-workbook-") as scratch:
        site = Path(scratch).resolve() / "site"
        private, lab = prepare(args.output, site, catalog=getattr(args, "catalog", False))
        import demo_python_class as demo
        from autograde import python_lab_browser

        require(Path(python_lab_browser.__file__).resolve().is_relative_to(site), "표준판 서버 경로를 확인하세요.")
        with demo.classroom(IMAGE) as session, sync_playwright() as pw:
            workspace = session[5].paths.root
            template = workspace / "python-lab" / python_lab_browser.PAGE
            template.parent.mkdir()
            archive = site.parent / "Autograde-Python-Lab.zip"
            archive.write_bytes(lab)
            template.write_bytes(python_lab_browser.read_template(archive, packaged=True))
            browser = pw.chromium.launch(channel="chrome", headless=args.check, chromium_sandbox=True)
            try:
                review(browser, session, private, check=args.check or args.check_window)
            finally:
                if browser.is_connected():
                    browser.close()
    require(not workspace.exists() and not site.exists(), "임시 수업 정리 상태를 확인하세요.")
    print("시연 종료 · 임시 수업과 서버 사본을 정리했습니다.")


def stop(*_):
    raise KeyboardInterrupt


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=SCRIPTS.parents[1] / "output")
    parser.add_argument("--catalog", action="store_true", help="교수자 포털의 점수 실습 만들기에서 시작")
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument("--check", action="store_true", help="화면을 표시하지 않고 점검 후 종료")
    checks.add_argument("--check-window", action="store_true", help="Chrome 화면에서 점검 후 자동 종료")
    for signum in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, stop)
    try:
        with one_per_mac_user():
            run(parser.parse_args())
    except KeyboardInterrupt:
        print("시연을 중지했습니다.")
    except TrialError as exc:
        parser.exit(1, str(exc) + "\n")
    except Exception as exc:
        parser.exit(1, f"시연을 열지 못했습니다 ({type(exc).__name__}). Chrome과 시연용 Python 환경을 확인하세요.\n")


if __name__ == "__main__":
    main()
