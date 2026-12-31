"""Verify the exact handoff independently in offline Chrome and with a temporary test signing key.

AUTOGRADE_VISIT_DELIVERY points to the directory containing the three input ZIPs.
For R10.49.31 also set AUTOGRADE_VISIT_EDITION=R10.49.31.
No persistent keys, accounts, services or real student data are used.
"""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_classroom_receiving as receiving
    from scripts import build_python_visit as app
    from scripts import build_practice_visit as practice
finally:
    sys.path.pop(0)


@pytest.fixture
def delivery():
    version = os.environ.get("AUTOGRADE_VISIT_EDITION", app.RELEASE)
    return {app.RELEASE: app, practice.RELEASE: practice}[version]


@pytest.fixture
def inputs(delivery):
    name = os.environ.get("AUTOGRADE_VISIT_DELIVERY")
    if not name:
        pytest.skip("Supply the three reviewed classroom handouts")
    folder = Path(name).absolute()
    files = receiving.kit.snapshot(folder, receiving.catalog(delivery.RELEASE).packages)
    return folder, files


@pytest.fixture
def visit(tmp_path, inputs, delivery):
    with ZipFile(BytesIO(inputs[1][delivery.NAME])) as source:
        folder = tmp_path.resolve() / ("시연 " + delivery.RELEASE)
        for item in source.namelist():
            assert ".." not in Path(item).parts and not Path(item).is_absolute()
            source.extract(item, folder)
    return folder


@pytest.fixture
def offline():
    from playwright.sync_api import sync_playwright

    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome, \
            chrome.new_context(locale="ko-KR", viewport={"width": 1366, "height": 768},
                               offline=True, service_workers="block") as ctx:
        ctx.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        ctx.on("weberror", lambda _: errors.append("script"))
        ctx.on("console", lambda msg: errors.append("CSP") if "Content Security Policy" in msg.text else None)
        ctx.set_default_timeout(10000)
        yield ctx
        assert not errors and not ctx.cookies()


def _open(home, selector, path):
    with home.expect_popup() as event:
        home.locator(selector).click()
    page = event.value
    page.wait_for_load_state()
    assert page.url.split("#")[0] == path.as_uri()
    return page


def test_demonstration_and_paired_delivery(visit, offline, delivery):
    from playwright.sync_api import expect

    home = offline.new_page()
    home.goto((visit / "START.html").as_uri())
    for width in (320, 768, 1366):
        home.set_viewport_size({"width": width, "height": 768})
        for mode in ("light", "dark"):
            home.emulate_media(color_scheme=mode)
            for name in ("share", "prepare", "show"):
                home.locator(f'nav a[href="#{name}"]').click()
                expect(home.locator("#" + name)).to_be_visible()
                assert home.evaluate("document.documentElement.scrollWidth <= innerWidth")
                expect(home.locator("#tools")).to_be_hidden()
                if name == "prepare":
                    home.locator("#private").check()
                    expect(home.locator("#tools")).to_be_visible()
                    assert home.evaluate("document.documentElement.scrollWidth <= innerWidth")
    lab = _open(home, 'a[href="TRY.html"]', visit / "TRY.html")
    expect(lab.locator("#source")).to_have_value("s = input()\nprint(s[:409] + '!' + s[410:])\n")
    lab.locator("#run").click()
    expect(lab.locator("#feedback")).to_contain_text("첫 차이 1행 410열", timeout=45000)
    expect(lab.locator("#actual mark")).to_have_text("!")
    expect(lab.locator("#expected mark")).to_have_text("가")
    lab.locator("#source").fill("s = input()\nprint(s)\n")
    lab.locator("#run").click()
    expect(lab.locator("#count")).to_have_text("1 / 1 통과", timeout=45000)
    assert lab.locator("mark").count() == 0
    lab.close()
    story = _open(home, 'a[href="Feedback.html"]', visit / "Feedback.html")
    if delivery == practice:
        expect(story.locator("img")).to_have_count(8)
        assert story.locator("img").evaluate_all("images=>images.every(i=>i.naturalWidth>0)")
        for width, mode in ((320, "dark"), (375, "light"), (1366, "light")):
            story.set_viewport_size({"width": width, "height": 768})
            story.emulate_media(color_scheme=mode)
            for section in ("practice", "newline", "submit", "teacher"):
                story.locator(f'nav a[href="#{section}"]').click()
                expect(story.locator("#" + section)).to_be_in_viewport()
            assert story.evaluate("document.documentElement.scrollWidth <= innerWidth")
        story.locator('a[href="START.html"]').click()
        expect(story).to_have_url((visit / "START.html").as_uri())
    else:
        for n in range(4):
            expect(story.locator("#progress")).to_have_text(f"{n+1} / 4")
            assert story.locator("section:visible img").evaluate("i=>i.naturalWidth>0")
            story.locator("#next").click()
    story.close()
    report = _open(home, 'a[href="REPORT.html"]', visit / "REPORT.html")
    expect(report.locator("body")).to_contain_text("20명")
    if delivery == practice:
        measured = json.loads((practice.CAPTURES / "check.json").read_bytes())
        for n, edition in enumerate(("standard", "google")):
            load = measured["editions"][edition]["load"]
            expected = [f"{load[phase+'_'+metric+'_seconds']['p95']:.3f}초"
                        for phase in ("first", "final") for metric in ("receipt", "visible")]
            assert report.locator("table").nth(n).locator("td").all_text_contents() == expected
        report.locator('a[href="Feedback.html"]').click()
        expect(report).to_have_url((visit / "Feedback.html").as_uri())
    report.close()
    home.locator('nav a[href="#prepare"]').click()
    expect(home.locator("#tools")).to_be_hidden()
    home.locator("#private").check()
    editor = _open(home, 'a[href$="#delivery"]', visit / "professor/MAKE-LESSON.html")
    expect(editor.locator("#pair")).to_be_visible()
    editor.locator("#pair-teacher").set_input_files(visit / app.TEACHER)
    expect(editor.locator("#pair-status")).to_have_attribute("data-state", "ready")
    editor.locator("#pair-student").set_input_files(visit / app.TEACHER)
    expect(editor.locator("#pair-status")).to_have_attribute("data-state", "private")
    expect(editor.locator("#pair-save")).to_be_hidden()
    editor.locator("#pair-student").set_input_files(visit / app.STUDENT)
    expect(editor.locator("#pair-save")).to_be_visible()
    with editor.expect_download() as download:
        editor.locator("#pair-save").click()
    assert download.value.path().read_bytes() == (visit / app.STUDENT).read_bytes()


def test_only_student_original_can_be_saved_and_selection_expires(visit, offline, tmp_path):
    from playwright.sync_api import expect

    home = offline.new_page()
    home.goto((visit / "START.html").as_uri() + "#share")
    picker = home.locator("#candidate")
    save = home.locator("#save")
    good = visit / app.STUDENT
    wrong = tmp_path / good.name
    for data in [(visit / app.TEACHER).read_bytes(), good.read_bytes()[:-1] + b"!"]:
        wrong.write_bytes(data)
        picker.set_input_files(wrong)
        expect(home.locator("#result")).to_have_attribute("data-state", "fail")
        expect(save).to_be_disabled()
        home.locator("#reset").click()
    picker.set_input_files(good)
    expect(save).to_be_enabled()
    home.locator('a[href="#prepare"]').click()
    home.go_back()
    expect(save).to_be_disabled()
    assert picker.input_value() == ""
    picker.set_input_files(good)
    expect(save).to_be_enabled()
    with home.expect_download() as download:
        save.click()
    assert download.value.suggested_filename == good.name
    assert download.value.path().read_bytes() == good.read_bytes()
    expect(save).to_be_disabled()
    with ZipFile(download.value.path()) as z:
        assert z.namelist() == [app.PAGE]
        raw = z.read(app.PAGE)
        assert sha256(raw).hexdigest() == app.LEARNER_HTML
        data = json.loads(raw.split(app.hints.DATA)[1].split(b"</script>")[0])
        lesson, = data["lessons"]
        assert lesson["starter"] == "line = input()\n# 한 줄을 출력하세요.\n"
        assert len(lesson["cases"]) == 1 and set(lesson["cases"][0]) == {"input", "output", "name"}
        assert "숨은값".encode() not in raw and b"s[:409]" not in raw
        z.extract(app.PAGE, tmp_path)
    lab = offline.new_page()
    lab.goto((tmp_path / app.PAGE).as_uri())
    expect(lab.locator("#source")).to_have_value(lesson["starter"])
    lab.locator("#source").fill("line = input()\nprint(line)\n")
    lab.locator("#run").click()
    expect(lab.locator("#count")).to_have_text("1 / 1 통과", timeout=45000)


def test_real_artifact_signatures_in_browser_and_cli(offline, inputs, tmp_path, delivery):
    from playwright.sync_api import expect

    source, _ = inputs
    keygen = shutil.which("ssh-keygen")
    assert keygen, "Requires OpenSSH for the ephemeral signing fixture"

    def ssh(*args, stdin=None):
        return subprocess.run([keygen, *args], input=stdin, cwd=tmp_path, capture_output=True,
                              timeout=15, check=True, env={"HOME": str(tmp_path), "LC_ALL": "C"}).stdout

    ssh("-q", "-t", "ed25519", "-N", "", "-C", "sample", "-f", "visit-fixture")
    fingerprint = ssh("-lf", "visit-fixture.pub").decode().split()[1]
    signature = tmp_path / "delivery.json.sig"
    path = tmp_path / "verifier"
    pins = receiving.prepare(source, path, edition=delivery.RELEASE)
    assert pins == receiving.prepare(source, path, edition=delivery.RELEASE, check=True)
    auth = dict(signature=signature, public_key=tmp_path / "visit-fixture.pub", fingerprint=fingerprint)
    home = offline.new_page()
    home.goto((path / "VERIFY.html").as_uri())
    previous = app.RELEASE if delivery == practice else receiving.DELIVERY_RELEASE
    for release in (previous, delivery.RELEASE):
        signature.write_bytes(ssh("-Y", "sign", "-n", receiving.kit.NAMESPACE, "-f", "visit-fixture",
                                  stdin=receiving.manifest(release)))
        if release != delivery.RELEASE:
            with pytest.raises(ValueError, match="서명"):
                receiving.stage(source, tmp_path / "stale", audience="institution", edition=delivery.RELEASE, **auth)
            assert not (tmp_path / "stale").exists()
    for name, (role, base, size, pin) in receiving.catalog(delivery.RELEASE).packages.items():
        dest = tmp_path / role
        record = receiving.stage(source, dest, audience=role, edition=delivery.RELEASE, **auth)
        assert record["files"] == [name] and record["production_approved"] is False
        checked, = (dest / "artifacts").iterdir()
        assert checked.name == name and checked.stat().st_size == size and sha256(checked.read_bytes()).hexdigest() == pin
        cli = [sys.executable, "-ISB", path / "Autograde-Verify.pyz", "--audience", role, "--directory", dest / "artifacts"]
        unsigned = subprocess.run([*cli, "--contents-only"], cwd=dest, text=True, capture_output=True, check=True)
        assert "발행자 미확인" in unsigned.stdout
        subprocess.run([*cli, "--signature", "delivery.json.sig", "--public-key", "publisher.pub",
                        "--fingerprint", fingerprint, "--receipt", "receipt.json"],
                       cwd=dest, capture_output=True, check=True)
        home.locator("#" + role).click()
        home.locator("#files").set_input_files(source / base / name)
        home.locator("#mode").select_option("contents")
        home.locator("#run").click()
        expect(home.locator("#result")).to_have_attribute("data-state", "partial")
        expect(home.locator("#receipt")).to_be_hidden()
        home.locator("#mode").select_option("signature")
        home.locator("#fp").fill(fingerprint)
        home.locator("#proof").set_input_files(signature)
        home.locator("#run").click()
        expect(home.locator("#result")).to_have_attribute("data-state", "success")
        with home.expect_download() as saved:
            home.locator("#save").click()
        browser_receipt = json.loads(saved.value.path().read_bytes())
        cli_receipt = json.loads((dest / "receipt.json").read_bytes())
        for proof in (browser_receipt, cli_receipt):
            assert proof["audience"] == role and proof["release"] == delivery.RELEASE
            assert proof["signature_verified"] is True and proof["production_approved"] is False
            assert proof["manifest_sha256"] == pins["delivery.json"]
    home.locator("#student").click()
    home.locator("#mode").select_option("contents")
    home.locator("#files").set_input_files(source / delivery.NAME)
    home.locator("#run").click()
    expect(home.locator("#result")).to_have_attribute("data-state", "failure")
    expect(home.locator("#copy")).to_be_hidden()
    expect(home.locator("#receipt")).to_be_hidden()
