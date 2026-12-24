"""Compare the local instructor's semester downloads with three observed IDE submissions."""
import csv
import io
import json
import re
from zipfile import ZipFile

from playwright.sync_api import expect

from check_mac_instructor_sessions import require


def _download(page, label):
    with page.expect_download() as event:
        page.get_by_role("link", name=label, exact=True).click()
    artifact = event.value
    try:
        return artifact.path().read_bytes()
    finally:
        artifact.delete()


def _verify_policy(page, course, title, submissions, policy, label, version):
    selected, points, source = submissions[version - 1]
    latest = submissions[-1][0]
    expect(page.locator("#policy")).to_have_value(policy)
    expect(page.locator("#policy option:checked")).to_have_text(label)
    raw = _download(page, "전체 학생 점수 CSV")
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    cohort = {"990001", "990002", "990003"}
    require(len(rows) == 3 and {r["학번"] for r in rows} == cohort)
    with ZipFile(io.BytesIO(_download(page, "전체 학생 제출물 ZIP"))) as archive:
        require(archive.read("grades.csv") == raw)
        report = json.loads(archive.read("manifest.json"))
        require(report["policy"] == policy and report["course_key"] == course)
        require(len(report["students"]) == 3 and {s["student_key"] for s in report["students"]} == cohort)
        require(all(r["반영 기준"] == label and r["수업 식별자"] == course and
                    r["기준 ID"] == report["snapshot_id"] for r in rows))
        student, = [s for s in report["students"] if s["student_key"] == "990003"]
        cell, = [c for c in student["cells"] if c["title"] == title]
        require(cell["version"] == version and cell["score"] == points and cell["max_score"] == 100
                and cell["state"] == "published" and cell["has_receipt"] is True
                and cell["submission_id"] == selected and cell["latest"]["submission_id"] == latest)
        prefix = cell["directory"] + "/"
        require(prefix.startswith(student["directory"] + "/") and prefix.endswith(f"-v{version}/"))
        require(archive.read(prefix + "main.py") == source)
        row, = [r for r in rows if r["학번"] == "990003"]
        field = f"{title} [{cell['assignment_key']}] "
        require(float(row[field + "점수"]) == points and float(row[field + "배점"]) == 100
                and row[field + "제출 ID"] == selected and row[field + "최신 접수 ID"] == latest)
        return {"version": version, "score": points, "csv_matches_zip": True, "source_matches": True}


def verify_exports(page, base, link, material, submissions):
    """Exercise the teacher UI for a lower final score, keeping identifiers out of the report."""
    require(re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{3,4}/courses/py101-[a-z0-9-]+/instructor", base))
    require(link == base + "/semester-results")
    require([score for _, score, _ in submissions] == [80, 100, 80])
    require(len({sid for sid, _, _ in submissions}) == len({src for _, _, src in submissions}) == 3)
    require(all(re.fullmatch(r"bsub_[A-Za-z0-9_-]+", sid) for sid, _, _ in submissions))
    title = material["README.md"].strip().splitlines()[0].removeprefix("# ")
    course = base.split("/")[-2]
    page.bring_to_front()
    require(page.goto(link).ok)
    result = {"latest": _verify_policy(page, course, title, submissions, "latest", "최신 제출", 3)}
    page.locator("#policy").select_option("best")
    with page.expect_navigation() as response:
        page.get_by_role("button", name="기준 적용 · 조회", exact=True).click()
    require(response.value.ok)
    result["best"] = _verify_policy(page, course, title, submissions, "best", "공개 최고점", 2)
    # The first revision is absent from both policy exports. Check it too.
    for sid, _, source in submissions:
        require(page.goto(base + "/submissions/" + sid).ok)
        with ZipFile(io.BytesIO(_download(page, "이 접수의 제출 원본 ZIP 다운로드"))) as archive:
            require(archive.read("main.py") == source)
    return {**result, "individual_sources": len(submissions)}
