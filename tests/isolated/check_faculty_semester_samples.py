"""Check the synthetic bicycle class's two faculty exports in offline Chrome."""
from __future__ import annotations

import argparse
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


POLICIES = {"latest": "최신 제출", "best": "공개 최고점"}
FILES = {f"{p}/{name}" for p in POLICIES for name in ("grades.csv", "submissions.zip", "check.html")}
LIMIT = 8 * 1024 * 1024


def unpack(bundle, root):
    """Write only the seven expected files, never archive-provided paths."""
    assert bundle.is_file() and not bundle.is_symlink() and bundle.stat().st_size <= LIMIT
    with ZipFile(bundle) as archive:
        entries = archive.infolist()
        assert len(entries) == len(set(archive.namelist()))
        assert sum(item.file_size for item in entries) <= LIMIT
        assert {item.filename for item in entries if not item.is_dir()} == FILES | {"START.html"}
        for item in entries:
            assert item.orig_filename == item.filename and not stat.S_ISLNK(item.external_attr >> 16)
            if item.is_dir():
                assert item.filename in {"latest/", "best/"} and not item.file_size
        for name in FILES | {"START.html"}:
            path = root / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(archive.read(name))


def records(root, policy):
    """Verify the original selection independently of the checker's aggregate counts."""
    sheet = (root / "grades.csv").read_bytes()
    rows = list(csv.DictReader(StringIO(sheet.decode("utf-8-sig"), newline="")))
    grades = {row["학번"]: row for row in rows}
    assert len(rows) == 3 and set(grades) == {"990001", "990002", "990003"}
    legacy = sheet.decode("utf-8-sig").startswith("수업 식별자,")
    if legacy:
        assert all(row["반영 기준"] == POLICIES[policy] for row in rows)

    def column(label):
        result, = [key for key in rows[0] if key.endswith("] " + label)]
        return result

    if legacy:
        score, receipt, status = map(column, ("점수", "제출 ID", "상태"))
    with ZipFile(root / "submissions.zip") as archive:
        assert sum(info.file_size for info in archive.infolist()) <= LIMIT
        assert archive.read("grades.csv") == sheet
        report = json.loads(archive.read("manifest.json"))
        assert report["policy"] == policy and len(report["assignments"]) == 1
        students = {s["student_key"]: s for s in report["students"]}
        assert len(report["students"]) == 3 and students.keys() == grades.keys()
        missing = grades["990003"]
        cell, = students["990003"]["cells"]
        if legacy:
            assert missing[status] == "미제출" and not missing[receipt]
        else:
            score = report["assignments"][0]["title"]
            assert next(csv.reader(StringIO(sheet.decode("utf-8-sig")))) == ["학번", "이름", score, "총점"]
        assert not missing[score] and not missing["총점"]
        assert cell["state"] == "unsubmitted" and not cell["has_receipt"]
        assert all(cell[k] is None for k in ("score", "submission_id", "version", "directory"))
        points, version = (60, 3) if policy == "latest" else (100, 2)
        sources = set()
        for key, expected in (("990001", 100), ("990002", points)):
            row = grades[key]
            cell, = students[key]["cells"]
            assert cell["has_receipt"] and cell["submission_id"] and cell["latest"]["has_receipt"]
            if legacy:
                assert cell["submission_id"] == row[receipt]
                assert cell["latest"]["submission_id"] == row[column("최신 접수 ID")]
            assert float(row[score]) == float(row["총점"]) == cell["score"] == expected
            if key == "990002":
                assert cell["version"] == version
            source = cell["directory"] + "/main.py"
            assert archive.read(source).strip()
            sources.add(source)
        assert len(sources) == 2 and sources == {n for n in archive.namelist() if n.endswith("/main.py")}
        chosen, = students["990002"]["cells"]
        return chosen["submission_id"], chosen["latest"]["submission_id"]


def links(page, root):
    page.goto((root / "START.html").as_uri())
    anchors = page.locator("a[href]")
    targets = set()
    for link in anchors.all():
        href = link.get_attribute("href")
        address = urlsplit(href)
        assert not (address.scheme or address.netloc or address.query or address.fragment)
        name = href.removeprefix("./")
        assert name in FILES and link.evaluate("a => a.href") == (root / name).as_uri()
        expect(link).to_be_visible()
        targets.add(name)
    assert targets == FILES


def verify(page, root, policy, opposite, evidence):
    folder = root / policy
    page.goto((folder / "check.html").as_uri())
    ui = page.locator
    expect(ui("#demo")).to_be_hidden()
    expect(ui("#intro")).to_contain_text("분반 전체 · " + POLICIES[policy])
    for choice in (policy, opposite):
        ui("#csv").set_input_files(root / choice / "grades.csv")
        ui("#zip").set_input_files(folder / "submissions.zip")
        expect(ui("#feedback")).to_be_hidden()
        ui("#start").click()
        matched = choice == policy
        expect(ui("#feedback")).to_have_attribute("data-tone", "ok" if matched else "failed", timeout=35_000)
        if matched:
            expect(ui("#outcome")).to_contain_text("포털에서 받은 두 원본과 일치")
            expect(ui("#proof")).to_be_visible()
            for key, text in (("students", "3명"), ("assignments", "1개"), ("submissions", "2건")):
                expect(ui("#" + key)).to_have_text(text)
            expect(ui("#review")).to_contain_text("미제출 1건")
            if policy == "best":
                expect(ui("#version")).to_contain_text("앞선 버전이 1건")
        else:
            expect(ui("#outcome")).to_contain_text("이 점수표는 대조 도구의 기준과 다릅니다")
            expect(ui("#proof")).to_be_hidden()
        suffix = "matched" if matched else "rejected"
        ui("#feedback").screenshot(path=evidence / f"{policy}-{suffix}.png", animations="disabled")
    assert page.evaluate("localStorage.length + sessionStorage.length") == 0


def run(bundle, evidence):
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    evidence.mkdir(mode=0o700, exist_ok=False)
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        unpack(bundle, root)
        latest, last = records(root / "latest", "latest")
        best, recent = records(root / "best", "best")
        assert latest == last == recent and latest != best
        errors = []
        with sync_playwright() as p, p.chromium.launch(channel="chrome") as browser:
            with browser.new_context(offline=True, service_workers="block", locale="ko-KR") as context:
                context.on("weberror", lambda _: errors.append("script"))
                context.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
                page = context.new_page()
                page.set_default_timeout(8000)
                links(page, root)
                for policy, opposite in (("latest", "best"), ("best", "latest")):
                    verify(page, root, policy, opposite, evidence)
                assert not errors
                return dict(synthetic=True, offline=True, chrome=browser.version, links=len(FILES),
                            bundle_sha256=sha256(bundle.read_bytes()).hexdigest(),
                            verified_pairs=2, rejected_mixed_pairs=2, submitted=2, missing=1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = run(args.bundle, args.evidence)
        output = json.dumps(report, ensure_ascii=False, sort_keys=True)
        (args.evidence / "report.json").write_text(output + "\n", encoding="utf-8")
        print(output)
    except Exception as exc:
        # Exceptions can include manifest members and the browser's DOM snapshot.
        tb = exc.__traceback__
        while tb.tb_next and tb.tb_next.tb_frame.f_code.co_filename == __file__:
            tb = tb.tb_next
        print(f"Faculty sample verification failed · {tb.tb_frame.f_code.co_name}:{tb.tb_lineno}"
              f" · {type(exc).__name__}", file=sys.stderr)
        sys.exit(1)
