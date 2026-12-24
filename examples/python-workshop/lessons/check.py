"""Rehearse instructor import, grading and student resubmission on a disposable server.

Run from a development checkout with Playwright, Chrome and a pinned local Docker image:
    python examples/python-workshop/lessons/build.py --output build/my-lessons
    python examples/python-workshop/lessons/check.py build/my-lessons --image "$(cat build/python-class-demo/image.txt)"
"""
from __future__ import annotations

import argparse
import base64
import io
import runpy
import tarfile
import tempfile
import time
import zipfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from build import LESSONS, TEACHER_ZIP, build

ROOT = Path(__file__).resolve().parents[3]


def verify_files(directory):
    # Only run sources that match the reviewed workshop byte-for-byte.
    # Read the package once so a concurrent replacement can never change the
    # bytes submitted after the comparison. The individual copies are checked too.
    payload = (directory / TEACHER_ZIP).read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        reference = build(Path(tmp) / "reviewed")
        for expected in reference.parent.iterdir():
            actual = payload if expected == reference else (directory / expected.name).read_bytes()
            if actual != expected.read_bytes():
                raise ValueError(f"검토한 원본과 다른 파일입니다. {expected.name}")
    with zipfile.ZipFile(io.BytesIO(payload)) as package:
        return {name: package.read(f"{name}-all.zip") for name in LESSONS}


def import_and_publish(page, root, course, admin, name, data):
    path = root + "/assignments/import"
    assert page.goto(path).ok
    upload = page.locator('form[action$="/assignments/import"]')
    upload.locator('input[type="file"]').set_input_files(
        dict(name=f"{name}-all.zip", mimeType="application/zip", buffer=data))
    upload.locator("[name=no_deadline]").check()
    upload.locator('button[type="submit"]').click()
    page.wait_for_url(root + "/drafts/**")
    return verify_and_publish(page, course, admin)


def verify_and_publish(page, course, admin):
    path = page.url.split("?")[0]
    draft_id = path.rsplit("/", 1)[1]
    draft = admin.get_draft(course, draft_id)
    assert not draft["can_publish"] and not draft["published_assignment_id"]
    page.locator("[name=trusted_code]").check()
    page.locator('form[action$="/checks"] button[type="submit"]').click()
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        draft = admin.get_draft(course, draft_id)
        check = draft["latest_check"]
        if check and check["status"] not in ("queued", "running"):
            break
        page.wait_for_timeout(250)
    assert draft["can_publish"], draft["latest_check"]
    assert [row["score"] for row in check["details"]["cases"]] == [100, draft["negative_score"]]
    page.goto(path)
    publish = page.locator('form[action$="/publish"]')
    publish.locator("[name=confirm]").check()
    publish.locator('button[type="submit"]').click()
    expect(page.locator("#draft-publish")).to_contain_text("공개 완료")
    return admin.get_draft(course, draft_id)


def student_attempts(demo, session, draft, data):
    web, api, course, _, pins, _, bundles = session
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        def source(role):
            with zipfile.ZipFile(io.BytesIO(archive.read(role + ".zip"))) as z:
                return z.read("main.py")
        starter, partial, solution = map(source, ("starter", "negative", "solution"))
    aid = draft["published_assignment_id"]
    client = demo["connect"](web, api, course, "990003", pins["990003"], aid, starter_source=starter)
    try:
        item, = client.request("/v1/accepted-assignments")["assignments"]
        assert item["practice_examples"] == [
            {field: case[field] for field in ("title", "input", "output")}
            for case in draft["tests"] if case["public"]]
        package = client.request(f"/v1/assignments/{aid}/starter")
        with tarfile.open(fileobj=io.BytesIO(package), mode="r:gz") as archive:
            readme = archive.extractfile("README.md").read().decode()
        for case in draft["tests"]:
            assert (case["title"] in readme) == case["public"]
        _, first = demo["submit"](client, aid, bundles, partial)
        assert first["score"] == draft["negative_score"]
        for index, case in enumerate(draft["tests"], 1):
            item = first["rubric"][f"case_{index}"]
            assert case["evaluation"] in item["feedback"]
            if item["status"] == "failed":
                assert case["hint"] in item["hint"]
            if not case["public"]:
                details = str(item).replace(case["evaluation"], "").replace(case["hint"], "")
                assert case["title"] not in details and "예상 출력:" not in details and "입력:" not in details
        _, last = demo["submit"](client, aid, bundles, solution)
        assert last["score"] == 100 and last["previous_best"]["score"] == first["score"]
        print(f'{draft["title"]} · {first["score"]:g} → 100 · 이전 최고 {last["previous_best"]["score"]:g}', flush=True)
    finally:
        client.request("/v1/sessions/current", method="DELETE", expected=(204,))


def main():
    if not __debug__:
        raise SystemExit("검증을 위해 Python 최적화 옵션을 끄고 실행하세요.")
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    files = verify_files(args.directory)
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with demo["classroom"](args.image) as session, sync_playwright() as pw:
        web, _, course, teacher, _, admin, _ = session
        origin = web.public_base_url
        root = origin + f"/courses/{course}/instructor"
        auth = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(locale="ko-KR")
        page.set_default_timeout(10000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.route("**/*", lambda r: r.continue_(headers={**r.request.headers, "Authorization": auth})
                   if r.request.url.startswith(origin + "/") else r.abort())
        for name, data in files.items():
            draft = import_and_publish(page, root, course, admin, name, data)
            student_attempts(demo, session, draft, data)
        browser.close()
        assert not errors, errors


if __name__ == "__main__":
    main()
