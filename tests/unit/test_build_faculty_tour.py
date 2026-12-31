"""Offline rehearsal handoff must include only the five reviewed synthetic images."""
from base64 import b64decode, b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import struct
import subprocess
import sys
import zlib

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/build_faculty_tour.py"
tour = runpy.run_path(str(SCRIPT))


def _image(i):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 480, 120, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress((b"\0" + bytes([i]) * (480 * 3)) * 120)) + chunk(b"IEND", b""))


@pytest.fixture
def screens(tmp_path):
    folder = tmp_path.resolve() / "evidence"
    (folder / "faculty").mkdir(parents=True)
    for i, name in enumerate(tour["SCREENS"]):
        (folder / name).write_bytes(_image(i))
    (folder / "inline-score-60.png").write_bytes(b"never include a receipt")
    return folder


def test_explicit_approval_builds_offline_and_only_embeds_allowed_images(screens):
    assert sha256(tour["PAGE"].encode()).hexdigest() == "d936573ae576649aa8264ed1d6e608bb6b1a7b214d686681a3b07d8026a64c92"
    target = screens.parent / "tour.html"
    command = [sys.executable, "-ISB", str(SCRIPT), "--screens", str(screens)]
    fingerprint = json.loads(subprocess.check_output([*command, "--fingerprint"]))
    assert set(fingerprint["screens"]) == {"faculty/editor-1366.png", "faculty/review-1366.png",
                                           "faculty/readiness.png", "custom-60.png", "custom-100.png"}
    with pytest.raises(ValueError, match="Unapproved"):
        tour["build"](screens, target)
    assert not target.exists()
    result = json.loads(subprocess.check_output([*command, "--output", target, "--approved-sha256", fingerprint["sha256"]]))
    assert result["sha256"] == sha256(target.read_bytes()).hexdigest()
    text = target.read_text(encoding="utf-8")
    assert "오프라인 안내" in text and "합성 수업" in text and "공개 최고점" in text
    assert [b64decode(raw) for raw in re.findall(r'data:image/png;base64,([^"]+)', text)] == [_image(i) for i in range(5)]
    assert not any(term in text for term in ("fetch(", "http:", "https:", "localStorage", "document.cookie"))
    assert "connect-src 'none'" in text and "default-src 'none'" in text
    for tag in ("script", "style"):
        body = text.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
        assert f"{tag}-src 'sha256-{b64encode(sha256(body.encode()).digest()).decode()}'" in text
    with pytest.raises(FileExistsError):
        tour["build"](screens, target, fingerprint["sha256"])


def test_studio_tour_has_separate_approval_and_keeps_five_screens(screens, monkeypatch):
    assert tour["STUDIO_REVIEWED"] == "418697a84e71b0cff40a251e98bfa14f46f292a7d04f4efd8d75a7b6a7092772"
    assert tour["REVIEWED"] != tour["STUDIO_REVIEWED"]
    command = [sys.executable, "-ISB", str(SCRIPT), "--faculty-studio", "--screens", str(screens)]
    fingerprint = json.loads(subprocess.check_output([*command, "--fingerprint"]))["sha256"]
    destination = screens.parent / "studio.html"
    with pytest.raises(ValueError, match="Unapproved"):
        tour["build"](screens, destination, faculty_studio=True)
    assert not destination.exists()
    monkeypatch.setitem(tour["render"].__globals__, "STUDIO_REVIEWED", fingerprint)
    with pytest.raises(ValueError, match="Unapproved"):
        tour["render"](screens)
    data = tour["render"](screens, faculty_studio=True)
    output = json.loads(subprocess.check_output([*command, "--output", destination, "--approved-sha256", fingerprint]))
    assert destination.read_bytes() == data
    assert output == dict(sha256=sha256(data).hexdigest(), screens_sha256=fingerprint, bytes=len(data))
    page = data.decode()
    assert "R10.35" not in page and "@@" not in page
    for phrase in ("R10.38", "모의 채점 편집기 받기", "MAKE-LESSON.html", "세 코드 실행",
                   "학생용 연습 ZIP 받기", "교수자용 ZIP 받기", "비공개 초안", "60 → 100 → 60점"):
        assert phrase in page
    assert [b64decode(raw) for raw in re.findall(r'data:image/png;base64,([^"]+)', page)] == [_image(i) for i in range(5)]
    assert not any(token in page for token in ("fetch(", "http:", "https:", "localStorage", "document.cookie", "href="))
    for tag in ("style", "script"):
        body, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        assert f"{tag}-src 'sha256-{b64encode(sha256(body.encode()).digest()).decode()}'" in page
    (screens / "faculty" / "editor-1366.png").write_bytes(_image(9))
    with pytest.raises(ValueError, match="Unapproved"):
        tour["render"](screens, faculty_studio=True)


def test_mac_classroom_preview_has_independent_approval_and_no_account_data(screens):
    for i, name in enumerate(tour["CLASS_SCREENS"]):
        (screens / name).write_bytes(_image(i + 10))
    record = dict(tour["CLASS_TRIAL"], ignored="private trial notes")
    (screens / "trial.json").write_text(json.dumps(record))
    command = [sys.executable, "-ISB", str(SCRIPT), "--mac-class", "--screens", str(screens)]
    manifest = json.loads(subprocess.check_output([*command, "--fingerprint"]))
    assert tuple(manifest["screens"]) == tour["CLASS_SCREENS"]
    with pytest.raises(ValueError, match="Unapproved"):
        tour["render"](screens, mac_class=True)
    with pytest.raises(ValueError, match="Choose one"):
        tour["render"](screens, mac_class=True, faculty_studio=True)
    output = screens.parent / "classroom.html"
    subprocess.run([*command, "--output", str(output), "--approved-sha256", manifest["sha256"]], check=True)
    page = output.read_text()
    assert "10.49.0" in page and "10.48.0" not in page and "10.46.1" not in page and "R10.35" not in page and "R10.38" not in page
    assert "private trial notes" not in page and record["application_sha256"] not in page
    assert "이전 최고점 60점" in page and "교수자용 ZIP" in page
    rubric = SCRIPT.parents[1] / "src/autograde/workshops/python_bicycle/instructor/tests.json"
    tests = json.loads(rubric.read_text(encoding="utf-8"))["tests"]
    assert all(case["evaluation"] in page for case in tests)
    assert [case["hint"] in page for case in tests] == [False, False, True, True, False]
    assert all(case["input"].strip() + "분" not in page and case["title"] not in page
               for case in tests if not case["public"])
    assert "최대 요금은 3,000원" in page
    assert "second-published.png" in manifest["screens"] and "second-pending.png" not in manifest["screens"]
    assert [b64decode(raw) for raw in re.findall(r'data:image/png;base64,([^"]+)', page)] == [
        _image(i + 10) for i in range(5)]
    assert not any(name in page for name in ("localStorage", "document.cookie", "fetch(", "AK1-", "http:", "https:"))
    for tag in ("style", "script"):
        body, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        assert f"{tag}-src 'sha256-{b64encode(sha256(body.encode()).digest()).decode()}'" in page
    (screens / "scores.png").write_bytes(_image(8))
    with pytest.raises(ValueError, match="Unapproved"):
        tour["render"](screens, manifest["sha256"], mac_class=True)


@pytest.mark.parametrize("bad", [
    None, {"release": "R10.46.1"}, {"application_sha256": "0" * 64}, {"local": False},
    {"passed": False}, {"synthetic": 1}, {"production_approved": True}, {"exports": ["latest"]},
    {"scores": [60, 100]}, {"class_missing": 0}, {"distinct_submissions": 2},
])
def test_reviewed_captures_require_matching_synthetic_trial_record(screens, bad):
    for i, name in enumerate(tour["CLASS_SCREENS"]):
        (screens / name).write_bytes(_image(i + 10))
    if bad is not None:
        (screens / "trial.json").write_text(json.dumps(tour["CLASS_TRIAL"] | bad))
    fingerprint, _ = tour["_screens"](screens, tour["CLASS_SCREENS"])
    output = screens.parent / "invalid.html"
    with pytest.raises(ValueError, match="trial.json"):
        tour["build"](screens, output, fingerprint, mac_class=True)
    assert not output.exists()


def test_review_override_cannot_relabel_previous_classroom_images(screens, monkeypatch):
    for i, name in enumerate(tour["CLASS_SCREENS"]):
        (screens / name).write_bytes(_image(i + 10))
    (screens / "trial.json").write_text(json.dumps(tour["CLASS_TRIAL"]))
    assert tour["CLASS_REVIEWED"] != tour["CLASS_PREVIOUS"]
    fingerprint, _ = tour["_screens"](screens, tour["CLASS_SCREENS"])
    monkeypatch.setitem(tour["render"].__globals__, "CLASS_PREVIOUS", fingerprint)
    with pytest.raises(ValueError, match="trial.json"):
        tour["render"](screens, fingerprint, mac_class=True)


def test_older_tour_keeps_its_own_evidence_and_label(screens, monkeypatch):
    for i, name in enumerate(tour["CLASS_SCREENS"]):
        (screens / name).write_bytes(_image(i + 10))
    fingerprint, _ = tour["_screens"](screens, tour["CLASS_SCREENS"])
    monkeypatch.setitem(tour["render"].__globals__, "CLASS_1048_REVIEWED", fingerprint)
    (screens / "trial.json").write_text(json.dumps(tour["CLASS_TRIAL"]))
    with pytest.raises(ValueError, match="trial.json"):
        tour["render"](screens, mac_class=True)
    previous = dict(tour["CLASS_TRIAL"], release="R10.48.0",
                    application_sha256="f500a87912f33296afcca79be431e525ed522528e6d67ff2860c74fea8de36e0")
    (screens / "trial.json").write_text(json.dumps(previous))
    data = tour["render"](screens, mac_class=True).decode()
    assert "10.48.0" in data and "10.49.0" not in data


def test_instructor_report_separates_machine_checks_and_human_observations(screens):
    api = pytest.importorskip("playwright.sync_api")
    sys.path.insert(0, str(SCRIPT.parents[1]))
    try:
        from scripts.portal_trial.trial_review import FacultyReview
    finally:
        sys.path.pop(0)
    for i, name in enumerate(tour["CLASS_SCREENS"]):
        (screens / name).write_bytes(_image(i))
    (screens / "trial.json").write_text(json.dumps(tour["CLASS_TRIAL"]))
    path = screens.parent / "Mac-tour.html"
    pin = tour["_screens"](screens, tour["CLASS_SCREENS"])[0]
    tour["build"](screens, path, pin, mac_class=True)
    review = FacultyReview()
    review.verified = [True] * 4
    review.policies = ("latest", "best")
    with api.sync_playwright() as pw:
        import shutil
        if Path(pw.chromium.executable_path).exists():
            browser = pw.chromium.launch()
        elif Path("/Applications/Google Chrome.app").is_dir() or shutil.which("google-chrome"):
            browser = pw.chromium.launch(channel="chrome")
        else:
            pytest.skip("Requires Chrome or local Chromium")
        page = browser.new_page(offline=True)
        requests = []
        page.on("request", lambda req: requests.append(req.url))
        page.goto(path.as_uri())
        page.click("#open-debrief")

        def encode(value):
            return json.dumps(value, ensure_ascii=False, indent=2).encode()

        def attach(raw, filename="sensitive.json"):
            page.set_input_files("#session-json", dict(name=filename, buffer=raw, mimeType="application/json"))

        attach(encode(review.record()))
        api.expect(page.locator("#record-overview")).to_contain_text("미기록 4")
        api.expect(page.locator("#followup")).to_contain_text("진행자가 수행 방식")
        review.outcomes = ["alone"] * 4
        valid = review.record()
        attach(encode(valid))
        api.expect(page.locator("#priority")).to_contain_text("네 단계를 모두 독립적으로")
        assert "최신 제출과 공개 최고점" in page.inner_text("#settlement-rule")
        broken = [encode(valid | patch) for patch in (
            dict(production_approved=True), dict(synthetic_class=False), dict(counts={"alone": 4}),
            dict(settlement_policies=[]), dict(settlement_policies=["best", "best"]),
            dict(tasks=valid["tasks"][::-1]), dict(student="sensitive"), dict(schema="v2"),
        )]
        review.verified[0] = False
        for raw in [*broken, encode(review.record()), b'{"student":"sensitive"}', b"{" * 9000, b"{",
                    encode(valid).replace(b'"alone": 4', b'"alone": 1, "alone": 4')]:
            attach(raw)
            api.expect(page.locator("#read-error")).to_contain_text("다시 선택")
            assert "sensitive" not in page.inner_text("body")
            api.expect(page.locator("#settlement-rule")).to_be_empty()
            api.expect(page.locator("#clear-session")).to_be_hidden()
        attach(encode(valid))
        api.expect(page.locator("#priority")).to_contain_text("네 단계를 모두 독립적으로")
        page.click("#return-tour")
        page.click("#open-debrief")
        api.expect(page.locator("#settlement-rule")).to_be_empty()
        assert not page.locator("#session-json").input_value()
        assert requests == [path.as_uri()]
        browser.close()


def test_source_swap_invalidates_approval_and_bad_png_cannot_be_authorized(screens):
    pin = tour["_screens"](screens)[0]
    picture = screens / "custom-60.png"
    picture.write_bytes(_image(9))
    with pytest.raises(ValueError, match="Unapproved"):
        tour["render"](screens, pin)
    picture.write_bytes(b"not a png" * 32)
    with pytest.raises(ValueError, match="format"):
        tour["_screens"](screens)


def test_links_to_unreviewed_files_are_rejected(screens):
    path = screens / "custom-60.png"
    path.unlink()
    try:
        path.symlink_to(screens / "custom-100.png")
    except OSError:
        pytest.skip("This host cannot create test symlinks.")
    with pytest.raises(ValueError, match="links"):
        tour["_screens"](screens)


@pytest.mark.parametrize("studio,width", [(False, 360), (True, 320), (True, 1366)])
def test_offline_comparisons_zoom_and_restart_in_chrome(screens, studio, width):
    import shutil
    api = pytest.importorskip("playwright.sync_api")
    path = screens.parent / "test.html"
    tour["build"](screens, path, tour["_screens"](screens)[0], faculty_studio=studio)
    with api.sync_playwright() as pw:
        if Path(pw.chromium.executable_path).exists():
            browser = pw.chromium.launch()
        elif Path("/Applications/Google Chrome.app").is_dir() or shutil.which("google-chrome"):
            browser = pw.chromium.launch(channel="chrome")
        else:
            pytest.skip("Requires Chrome or local Chromium")
        page = browser.new_page(offline=True, color_scheme="dark" if width < 500 else "light",
                                viewport={"width": width, "height": 768})
        page.set_default_timeout(3000)
        requests, errors = [], []
        page.on("request", lambda req: requests.append(req.url))
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(path.as_uri())
        assert page.locator("figure img").evaluate_all("images => images.every(img=>img.naturalWidth===480)")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if studio:
            for i, (score, reason) in enumerate((("100점", "부호를 유지"), ("60점", "절댓값"), ("0점", "결과를 출력하지"))):
                button = page.locator("#trials button").nth(i)
                assert score in button.text_content()
                button.click()
                assert button.get_attribute("aria-pressed") == "true"
                assert reason in page.inner_text("#trial-explanation")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        else:
            assert not page.locator("#trials").count()
        page.locator(".shot").first.click()
        assert page.locator("dialog").is_visible()
        page.keyboard.press("Escape")
        page.keyboard.press("ArrowRight")
        assert page.inner_text("#counter") == "2 / 5"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        for choice, output, before, after in (("수정 후", "#output", "500원", "1,000원"),
                                               ("재제출", "#score", "60 / 100점", "100 / 100점"),
                                               ("공개 최고점", "#policy", "60점", "100점")):
            page.click("#next")
            assert page.inner_text(output) == before
            if studio and output == "#policy":
                assert page.inner_text("#version") == "세 번째 제출 반영"
            page.get_by_text(choice, exact=True).click()
            assert page.inner_text(output) == after
            if studio and output == "#policy":
                assert page.inner_text("#version") == "두 번째 제출 반영"
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.click("#next")
        assert page.inner_text("#counter") == "1 / 5"
        assert page.text_content("#policy") == "60점"
        if studio:
            assert "절댓값" in page.inner_text("#trial-explanation")
            assert page.locator("#trials button[aria-pressed=true]").count() == 1
        assert requests == [path.as_uri()] and not errors
        browser.close()
