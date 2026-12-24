"""Exercise opt-in instructor draft recovery with the reviewed local Mac trial.

Run with Python 3.12 -IB, --report NEWFILE and an extracted Autograde Class.app.
Requires Playwright, Chrome and local Docker Desktop. Three ephemeral courses
share one disposable home. No IDE is opened and no credentials are recorded.
"""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import traceback
from urllib.parse import urlsplit
from zipfile import ZipFile

HERE = Path(__file__).resolve()
# -I deliberately leaves the script directory out of sys.path.
sys.path.insert(0, str(HERE.parent))
try:
    from check_mac_instructor_sessions import TOPICS, received, require, verified_app
finally:
    sys.path.pop(0)

TITLE = "교수자 보관함 시험 · 두 정수의 차"
ORIGINAL = "공백으로 구분한 정수 두 개의 차를 한 줄에 출력하세요."
REVISED = ORIGINAL + "\n입력 순서대로 빼세요."
STARTER = "a, b = map(int, input().split())\n# TODO: 차를 출력하세요.\n"
SHELF = Path("Library/Application Support/info.cbchoi.autograde.class/Assignments.aglibrary")


def library_hash(path):
    require(path.resolve(strict=True) == path)
    folder, file = path.parent.stat(), path.stat()
    require(stat.S_ISDIR(folder.st_mode) and stat.S_ISREG(file.st_mode) and file.st_nlink == 1)
    require(folder.st_uid == file.st_uid == os.getuid() and (folder.st_mode | file.st_mode) & 0o077 == 0)
    require(file.st_size > 0)
    return sha256(path.read_bytes()).digest()


def check_only_authored_data(path, description):
    """The single draft is incomplete. No synthetic students or launcher state should be archived."""
    with ZipFile(path) as library:
        require(sorted(library.namelist()) == ["0/problem.json", "0/starter.zip", "manifest.json"])
        metadata = json.loads(library.read("manifest.json"))
        document = json.loads(library.read("0/problem.json"))
        require(document["title"] == TITLE and document["description"] == description)
        require(set(metadata) == {"format", "items"} and len(metadata["items"]) == 1)
        item, = metadata["items"]
        require(set(item) == {"document", "uploads"} and set(item["uploads"]) == {"starter"})
        require(not any(key in json.dumps(document) for key in ("990001", "990002", "990003")))
        with ZipFile(io.BytesIO(library.read("0/starter.zip"))) as starter:
            require(sorted(starter.namelist()) == ["README.md", "main.py"])
            require(starter.read("main.py") == STARTER.encode())


def expect_event(child, name, **fields):
    require(received(child, 60) == dict(event=name, **fields))


@contextmanager
def lesson(browser, resources, env, topic, first=False, *, browser_only=False, library=True, restored_count=1):
    from playwright.sync_api import expect

    print("Mac instructor · " + topic, flush=True)
    with subprocess.Popen(["/usr/bin/env", "python3.12", "-IBS", resources / "Classroom.py", topic,
                           *(["--library"] if library else []),
                           *(["--browser"] if browser_only else [])],
                          cwd=resources, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, bufsize=0) as child:
        try:
            install = [] if browser_only else (["install", "signature"] if first else ["signature"])
            events = ["class", *install, "prepare", "grading"]
            for event in events:
                require(received(child, 475) == {"event": event})
            if library:
                require(received(child, 475) == {"event": "library", "count": 0 if first else restored_count})
            ready = received(child, 60)
            require(ready["event"] == "ready")
            url = ready["url"]
            require(re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{3,4}/#[A-Za-z0-9_-]{43}", url))
            require(1024 <= urlsplit(url).port <= 65535)
            console = url.partition("#")[0]
            with browser.new_context(service_workers="block", locale="ko-KR") as context:
                context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(console) else r.abort())
                page = context.new_page()
                page.set_default_timeout(15000)
                page.add_init_script('Object.defineProperty(navigator, "clipboard", {value: undefined})')
                require(page.goto(url).ok)
                expect(page.locator("#title")).to_contain_text(TOPICS[topic][0])
                expect(page.locator("#lesson option")).to_have_count(1)
                expect(page.locator("#submitted")).to_have_text("2")
                if library:
                    expect(page.locator("#libraryStatus")).to_have_text(
                        f"내 과제 이어 쓰기 · {0 if first else restored_count}개 보관 중")
                    expect(page.locator("#privateDrafts")).to_have_attribute(
                        "href", re.compile(r"^http://127\.0\.0\.1:\d+/courses/py101-[a-z0-9-]+/instructor/assignments\?visibility=draft$"))
                else:
                    expect(page.locator("#personal, #privateDrafts")).to_have_count(0)
                yield child, page
            expect_event(child, "closing")
            expect_event(child, "finished")
            require(child.wait(60) == 0 and not child.stdout.read(1))
        finally:
            child.stdin.close()
            if child.poll() is None:
                child.wait(timeout=475)


@contextmanager
def instructor(console):
    """Use the UI reveal action with clipboard disabled, scoped to one fresh web origin."""
    from playwright.sync_api import expect

    console.bring_to_front()
    ui = console.locator
    ui("#panel0 [data-copy=teacher]").click()
    expect(ui("#fallback")).to_be_visible()
    expect(ui("#secret")).to_be_hidden()
    ui("#revealSecret").click()
    secret = ui("#secret").text_content()
    require(secret)
    ui("#clear").click()
    require(not ui("#secret").text_content())
    link = ui("#panel0 [data-link=new]").get_attribute("href")
    require(re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{3,4}/courses/py101-[a-z0-9-]+/instructor/assignments/new", link))
    web = urlsplit(link)
    require(1024 <= web.port <= 65535 and web.port != urlsplit(console.url).port)
    origin = "http://" + web.netloc
    credentials = dict(origin=origin, username="instructor", password=secret)
    with console.context.browser.new_context(service_workers="block", locale="ko-KR",
                                             http_credentials=credentials) as context:
        context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/") else r.abort())
        page = context.new_page()
        page.set_default_timeout(15000)
        yield page, link.removesuffix("/assignments/new")
    console.bring_to_front()


def create_draft(child, page, base, path):
    from playwright.sync_api import expect

    require(page.goto(base + "/assignments/new").ok)
    form = page.locator(".assignment-create")
    form.locator("[name=title]").fill(TITLE)
    form.locator("[name=description]").fill(ORIGINAL)
    form.locator("[name=no_deadline]").check()
    form.locator("button[type=submit]").click()
    revision = page.locator("[data-draft-revision]")
    expect(revision).to_have_text("1")
    expect_event(child, "library", count=1)
    created = library_hash(path)
    starter = page.locator("[data-python-editor=starter]")
    starter.locator("[data-open-code]").click()
    starter.locator("[name=starter]").fill(STARTER)
    starter.locator("[name=starter_confirm]").check()
    starter.locator("button[type=submit]").click()
    expect(revision).to_have_text("2")
    expect_event(child, "library", count=1)
    require(library_hash(path) != created)
    return draft_id(page, base)


def draft_id(page, base):
    match = re.fullmatch(re.escape(urlsplit(base).path) + r"/drafts/([A-Za-z0-9_-]+)", urlsplit(page.url).path)
    require(match)
    return match[1]


def restored(page, base, seen, description):
    from playwright.sync_api import expect

    require(page.goto(base + "/assignments?visibility=draft").ok)
    entry = page.locator("a.catalog-title")
    expect(entry).to_have_count(1)
    expect(entry).to_have_text(TITLE)
    expect(page.locator("main")).to_contain_text("아직 비공개")
    entry.click()
    expect(page.locator("#draft-problem [name=description]")).to_have_value(description)
    fresh = draft_id(page, base)
    require(fresh not in seen)
    seen.add(fresh)
    starter = page.locator("[data-python-editor=starter]")
    starter.locator("[data-open-code]").click()
    expect(starter.locator("[name=starter]")).to_have_value(STARTER)


def finish_in_browser(console):
    from playwright.sync_api import expect

    console.bring_to_front()
    console.locator("#end").click()
    expect(console.locator("#exit")).to_be_visible()
    with console.expect_response(lambda r: r.url == console.url.partition("#")[0] + "finish") as result:
        console.locator("#confirm").click()
    return result.value.status


def outage(child, console, page, path):
    """Only the synthetic library directory is moved. A regular file prevents recreation."""
    from playwright.sync_api import expect

    digest = library_hash(path)
    directory = path.parent
    saved = directory.with_name("paused-test-library")
    require(not os.path.lexists(saved))
    directory.rename(saved)
    try:
        directory.touch(mode=0o600, exist_ok=False)
        problem = page.locator("form[data-form-kind=problem]")
        revision = page.locator("[data-draft-revision]")
        before = int(revision.inner_text())
        problem.locator("[name=description]").fill(REVISED)
        problem.locator("button[type=submit]").click()
        expect(revision).to_have_text(str(before + 1))
        expect_event(child, "libraryProblem")
        require(finish_in_browser(console) == 507)
        expect_event(child, "libraryBlocked")
        expect(console.locator("#libraryStatus")).to_contain_text("보관 실패")
        require(child.poll() is None and library_hash(saved / path.name) == digest)
        require(page.reload().ok)
        expect(problem.locator("[name=description]")).to_have_value(REVISED)
    finally:
        if directory.is_file() and not directory.is_symlink():
            directory.unlink()
        saved.rename(directory)
    child.stdin.write(b"finish\n")
    expect_event(child, "library", count=1)
    require(library_hash(path) != digest)


@contextmanager
def trial(app):
    from playwright.sync_api import sync_playwright

    resources, code = verified_app(app)
    with tempfile.TemporaryDirectory(dir="/private/tmp", prefix="ag-instructor-library-") as temp:
        home = Path(temp)
        path = home / SHELF
        (home / "Library/Caches").mkdir(parents=True)
        (home / "Library/Application Support").mkdir(mode=0o700)
        env = dict(HOME=temp, LANG="ko_KR.UTF-8", TMPDIR="/private/tmp", LC_ALL="en_US.UTF-8",
                   PATH="/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin:"
                   "/Library/Frameworks/Python.framework/Versions/3.12/bin:" + str(Path.home() / ".docker/bin"),
                   DOCKER_CONFIG=str(Path.home() / ".docker"))
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
            yield browser, resources, env, path, code
    require(not home.exists())


def run(args):
    with trial(args.app) as (browser, resources, env, path, code):
        with lesson(browser, resources, env, "signal", first=True) as (child, console):
            with instructor(console) as (page, base):
                seen = {create_draft(child, page, base, path)}
            require(finish_in_browser(console) == 200)
        check_only_authored_data(path, ORIGINAL)
        with lesson(browser, resources, env, "studio") as (child, console):
            with instructor(console) as (page, base):
                restored(page, base, seen, ORIGINAL)
                outage(child, console, page, path)
        check_only_authored_data(path, REVISED)
        with lesson(browser, resources, env, "route") as (child, console):
            with instructor(console) as (page, base):
                restored(page, base, seen, REVISED)
            child.stdin.write(b"finish\n")
    return dict(schema="autograde.class.library.v1", cdhash=code, synthetic=True, approved_for_production=False,
                courses=3, draft_and_starter_restored=True, private_new_ids=True, browser_finish=True,
                blocked_on_storage_failure=True, retry_persisted=True, temporary_home_removed=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("app", type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    if os.path.lexists(args.report) or not args.report.parent.is_dir():
        parser.error("Choose a new report path")
    try:
        result = run(args)
        with args.report.open("x") as file:
            json.dump(result, file, indent=2)
            file.write("\n")
        print("Passed")
    except Exception as error:
        frames = [frame.lineno for frame in traceback.extract_tb(error.__traceback__)
                  if Path(frame.filename).resolve() == HERE]
        print("Failed", type(error).__name__, frames)
        sys.exit(1)
