"""Compare the local instructor's semester downloads with three observed IDE submissions."""
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import re
from zipfile import ZipFile

# The format is chosen before looking at the CSV. Never silently fall back to
# a historical format when today's export has extra columns or missing scores.
_LEGACY_EXPORTERS = {
    "3ca5444f5ba20270e1b470d378226fcfdeb3438ce2509bf0da1a3eddb153ebcb",  # R10.48.1
    "580a6db4c9c67cb3233945d6412855ac429f35306c29bf52ec3ed749c97ef852",  # earlier VSIX classroom
    "21e2dfd688895e1375f13b2273d141ab2bf75ef127278a7022dfb13a44b1a6d1",  # pre-score-only portal
}
_COHORT = {"990001", "990002", "990003"}
_POLICIES = {"latest": "최신 제출", "best": "공개 최고점"}


def legacy_exporter(path):
    return sha256(Path(path).read_bytes()).hexdigest() in _LEGACY_EXPORTERS


def require(value, stage="unexpected classroom result"):
    if not value:
        raise ValueError(stage)


def _unique_object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate manifest key")
    return obj


def _header(columns, legacy):
    if not legacy:
        # These synthetic lessons have distinct, spreadsheet-safe titles.
        return ["학번", "이름", *(a["title"] for a in columns), "총점"]
    labels = ["수업 식별자", "기준 ID", "기준 시각 (UTC)", "반영 기준", "학번", "이름", "수강 상태"]
    for column in columns:
        prefix = f"{column['title']} [{column['assignment_key']}] "
        labels.extend(prefix + key for key in ("점수", "배점", "상태", "제출 ID", "최신 접수 상태", "최신 접수 ID", "점검 필요"))
    return [*labels, "점검 건수", "총점", "총배점"]


def _values(report, student, legacy):
    cells = student["cells"]
    scores = [cell["score"] for cell in cells]
    total = None if None in scores else sum(scores)
    require(student["total"] == total, "semester total")
    if not legacy:
        return [student["student_key"], student["name"], *scores, total]
    values = [report["course_key"], report["snapshot_id"], report["as_of"], _POLICIES[report["policy"]],
              student["student_key"], student["name"], "수강 중" if student["active"] else "이전 수강생"]
    for cell in cells:
        latest = cell["latest"] or cell
        values.extend([cell["score"], cell["max_score"], cell["status"], cell["submission_id"],
                       latest["status"], latest["submission_id"], "예" if cell["needs_review"] else ""])
    return [*values, student["review_count"], total, student["total_max"]]


def verify_semester(archive, raw, course, policy, *, legacy):
    """Match all three synthetic learners to the selected policy and the same ZIP snapshot."""
    names = archive.namelist()
    require(len(names) == len(set(names)), "duplicate ZIP entries")
    require(archive.read("grades.csv") == raw, "embedded and standalone grades")
    report = json.loads(archive.read("manifest.json"), object_pairs_hook=_unique_object)
    require(report["schema"] == "autograde.semester-submissions.v1" and report["policy"] == policy
            and report["course_key"] == course and re.fullmatch("[a-f0-9]{64}", report["snapshot_id"]),
            "semester course, policy or snapshot")
    columns = report["assignments"]
    require(columns and len({a["assignment_key"] for a in columns}) == len(columns), "assignment columns")
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    header = _header(columns, legacy)
    require(next(rows, None) == header and len(set(header)) == len(header), "CSV columns")
    records = {}
    for row in rows:
        require(len(row) == len(header), "CSV shape")
        key = row[header.index("학번")]
        require(key not in records, "duplicate CSV student")
        records[key] = row
    require(records.keys() == _COHORT, "CSV roster")
    submitted = set()
    for student in report["students"]:
        key = student["student_key"]
        require(key in records, "duplicate or unknown ZIP student")
        for column, cell in zip(columns, student["cells"], strict=True):
            require(all(cell[k] == column[k] for k in ("assignment_key", "assignment_id", "release_id", "title", "max_score")),
                    "assignment mismatch")
            if cell["submission_id"] is None:
                require(cell["score"] is None and not cell["has_receipt"] and cell["directory"] is None
                        and cell["latest"] is None and cell["state"] == "unsubmitted", "unexpected missing submission")
                continue
            latest = cell["latest"]
            require(cell["submission_id"] not in submitted and cell["receipt_id"] and cell["score"] is not None
                    and all(c["state"] == "published" and c["has_receipt"] is True for c in (cell, latest))
                    and (policy != "latest" or latest["submission_id"] == cell["submission_id"]), "published receipt")
            submitted.add(cell["submission_id"])
        values = _values(report, student, legacy)
        require(records.pop(key) == ["" if value is None else str(value) for value in values], "CSV values")
    require(not records, "missing ZIP student")
    return report


def _download(page, label):
    with page.expect_download() as event:
        page.get_by_role("link", name=label, exact=True).click()
    artifact = event.value
    try:
        return artifact.path().read_bytes()
    finally:
        artifact.delete()


def _verify_policy(page, course, title, submissions, policy, label, version, *, max_score=100):
    from playwright.sync_api import expect

    selected, points, source = submissions[version - 1]
    latest = submissions[-1][0]
    expect(page.locator("#policy")).to_have_value(policy)
    expect(page.locator("#policy option:checked")).to_have_text(label)
    # The archived Mac IDE trials run a separate packaged server. Identify its
    # own page, independently of whichever server the checkout would import.
    current = page.get_by_test_id("semester-scores").count()
    archived = page.get_by_text("ZIP에는 학생별 제출 원본, 점수 CSV, 선택한 접수본").count()
    require((current, archived) in ((1, 0), (0, 1)), "ambiguous semester export UI")
    raw = _download(page, "전체 학생 점수 CSV")
    with ZipFile(io.BytesIO(_download(page, "전체 학생 제출물 ZIP"))) as archive:
        report = verify_semester(archive, raw, course, policy, legacy=bool(archived))
        student, = [s for s in report["students"] if s["student_key"] == "990003"]
        cell, = [c for c in student["cells"] if c["title"] == title]
        require(cell["version"] == version and cell["score"] == points and cell["max_score"] == max_score
                and cell["state"] == "published" and cell["has_receipt"] is True
                and cell["submission_id"] == selected and cell["latest"]["submission_id"] == latest)
        prefix = cell["directory"] + "/"
        require(prefix.startswith(student["directory"] + "/") and prefix.endswith(f"-v{version}/"))
        require(archive.read(prefix + "main.py") == source)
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
