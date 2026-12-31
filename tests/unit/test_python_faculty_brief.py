"""Keep the offline Python walkthrough separate from the institution installation."""
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
import json
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_python_faculty_brief as faculty
finally:
    sys.path.pop(0)


def pin(file):
    return sha256(file.read_bytes()).hexdigest()


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.downloads = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.links.append(dict(attrs)['href'])
            if 'download' in dict(attrs):
                self.downloads.append(self.links[-1])


def exercise(student, instructor, *, code="return -1", public_count=3, extra=None):
    cases = [dict(name=f"example {i}", input=str(i), output=str(i)) for i in range(3)]
    lesson = dict(id="assigned", topic="수업 과제", title="test", task="prompt", starter=code, cases=cases)
    payload = json.dumps({"lessons": [lesson]})
    with ZipFile(student, "w") as archive:
        archive.writestr("Autograde-Python-Lab.html", f'<script type="application/json" id="data">{payload}</script>')
        if extra:
            archive.writestr(extra, "private")
    starter = BytesIO()
    with ZipFile(starter, "w") as source:
        source.writestr("main.py", "return -1")
    tests = [dict(title=f"example {i}", input=str(i), output=str(i),
                  public=i < public_count, practice=True) for i in range(5)]
    with ZipFile(instructor, "w") as archive:
        archive.writestr("starter.zip", starter.getvalue())
        archive.writestr("document.json", json.dumps(dict(title="test", description="prompt",
                                                          tests=tests, negative_score=60)))
        archive.writestr("solution.zip", "private")


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    public, private = tmp_path / "bike-public.zip", tmp_path / "bike-private.zip"
    exercise(public, private)
    monkeypatch.setattr(faculty, "BICYCLE_STUDENT", pin(public))
    monkeypatch.setattr(faculty, "BICYCLE_INSTRUCTOR", pin(private))
    server = tmp_path / "institution.zip"
    teacher = tmp_path / "private.zip"
    guidance = tmp_path / "demo.html"
    guidance.write_text("Synthetic example")
    (tmp_path / "student").mkdir()
    (tmp_path / "review").mkdir()
    (tmp_path / "student/answers.zip").write_bytes(b"unrelated")
    student = {}
    for name in faculty.STUDENT:
        path = tmp_path / "student" / name
        path.write_bytes(b"student")
        student[name] = pin(path)
    notice = tmp_path / "review/START.html"
    notice.write_text("Runtime notices")
    sums = tmp_path / "review/SHA256SUMS"
    sums.write_text(pin(notice) + "  START.html\n")
    with ZipFile(teacher, "w") as archive:
        for name in ('START.html', 'examples.html', 'MAKE-LESSON.html', 'answers.zip'):
            archive.writestr(name, "private")
    records = {}
    with ZipFile(server, "w") as archive:
        archive.writestr("ignored.csv", "not for export")
        for index, edition in enumerate(("standard", "google")):
            metrics = {"first_visible_seconds": {"p95": 5.54 + index},
                       "final_visible_seconds": {"p95": 7.89 + index}}
            report = json.dumps({"runs": [{"web_capacity": metrics}]}).encode()
            records[edition] = sha256(report).hexdigest()
            archive.writestr(edition + "/classroom-20.json", report)
            archive.writestr(edition + "/classroom-20.html", "results")
    monkeypatch.setattr(faculty, "STUDENT", student)
    monkeypatch.setattr(faculty, "NOTICES", pin(sums))
    monkeypatch.setattr(faculty, "REHEARSAL", pin(teacher))
    monkeypatch.setattr(faculty, "GUIDANCE", pin(guidance))
    monkeypatch.setattr(faculty.opening, "DASHBOARD_RECORDS", records)
    monkeypatch.setitem(faculty.opening.ubuntu.RELEASES, faculty.VERSION, pin(server))
    return server, teacher, guidance, tmp_path, public, private


def test_offline_links_and_report_times_are_derived_from_pinned_files(inputs):
    files = faculty.brief(*inputs)
    page = files["START.html"].decode()
    links = Links()
    links.feed(page)
    assert len(links.links) == len(set(links.links)) == 13 and all(path in files for path in links.links)
    assert "탭만 닫으면 로그인 상태가 남습니다" in page
    for edition in ("standard", "google"):
        run, = json.loads(files[f"checks/{edition}/default.json"])["runs"]
        assert run["web_capacity"]["workers"] == 4 and run["web_capacity"]["students"] == 20
        assert f'{run["web_capacity"]["first_visible_seconds"]["p95"]:.2f}초' in page
    assert "5.54초" in page and "6.54초" in page and "7.89초" in page and "8.89초" in page
    assert "ignored.csv" not in files
    student = "student/Autograde-Student-Bicycle.zip"
    private = "instructor-only/Autograde-Instructor-Bicycle.zip"
    public_links = {student, *("student/" + n for n in faculty.STUDENT)}
    assert set(links.downloads) == {private, *public_links}
    assert {name for name in files if name.startswith("student/")} == public_links
    assert files[student] == inputs[-2].read_bytes() and files[private] == inputs[-1].read_bytes()
    assert f"{pin(inputs[-1])}  Autograde-Instructor-Bicycle.zip\n".encode() in files["instructor-only/SHA256SUMS"]
    assert all(files[name] != files[private] for name in public_links)
    assert all(term in page for term in ("이전 과제 가져오기", "return -1", "main.py", "웹에서 공식 제출", "접수번호"))
    assert all(name.startswith('instructor-only/') for name, body in files.items() if body == b"private")


@pytest.mark.parametrize("item", ["institution.zip", "private.zip", "demo.html", "student/Autograde-Student-Cafe.zip",
                                  "review/START.html", "review/SHA256SUMS", "bike-public.zip", "bike-private.zip"])
def test_unreviewed_content_is_refused(inputs, item):
    (inputs[3] / item).write_bytes(b"unreviewed")
    with pytest.raises(ValueError):
        faculty.brief(*inputs)


def test_swapped_archives_never_reach_student_folder(inputs):
    with pytest.raises(ValueError):
        faculty.brief(*inputs[:-2], inputs[-1], inputs[-2])


@pytest.mark.parametrize("change", [{"code": "wrong"}, {"public_count": 4}, {"extra": "solution.zip"}])
def test_mismatched_originals_are_refused_even_after_repinning(inputs, monkeypatch, change):
    public, private = inputs[-2:]
    exercise(public, private, **change)
    monkeypatch.setattr(faculty, "BICYCLE_STUDENT", pin(public))
    monkeypatch.setattr(faculty, "BICYCLE_INSTRUCTOR", pin(private))
    with pytest.raises(ValueError):
        faculty.brief(*inputs)


def test_wrong_edition_record_refused_even_inside_trusted_carrier(inputs, monkeypatch):
    records = faculty.opening.DASHBOARD_RECORDS
    monkeypatch.setitem(records, "google", records["standard"])
    with pytest.raises(ValueError):
        faculty.brief(*inputs)


def test_baseline_cannot_substitute_another_edition(monkeypatch):
    monkeypatch.setitem(faculty.DEFAULT_RECORDS, "standard", faculty.DEFAULT_RECORDS["google"])
    with pytest.raises(ValueError):
        faculty.default_report("standard")


def test_shared_seat_walkthrough_never_includes_the_launcher(inputs, monkeypatch):
    server, _, _, root, _, _ = inputs
    release = faculty.opening.SEAT_RELEASE
    # The synthetic carrier has the correct file layout but its own checksums.
    monkeypatch.setitem(faculty.opening.ubuntu.RELEASES, release, pin(server))
    monkeypatch.setattr(faculty.opening, "SEAT_RECORDS", faculty.opening.DASHBOARD_RECORDS.copy())
    seat = root / "Autograde-Student-Seat.zip"
    with ZipFile(seat, "w") as package:
        package.writestr("START.html", "공용 PC 시연")
        package.writestr("README.md", "전산 담당자 읽기")
        package.writestr("Autograde-Student-Seat.pyz", b"not for faculty")
    with pytest.raises(ValueError):
        faculty.brief(*inputs, seat_kit=seat)
    monkeypatch.setattr(faculty, "SEAT_KIT", pin(seat))
    files = faculty.brief(*inputs, seat_kit=seat)
    assert release in files["START.html"].decode()
    links = Links()
    links.feed(files["START.html"].decode())
    assert "seat/START.html" in links.links and len(set(links.links)) == 14
    assert files["seat/START.html"].decode() == "공용 PC 시연"
    assert set(key for key in files if key.startswith("seat/")) == {"seat/START.html", "seat/README.md"}
    assert not any(name.endswith(".pyz") for name in files)
    for edition in ("standard", "google"):
        report = json.loads(files[f"checks/{edition}/default.json"])
        assert report["kit_sha256"] == faculty.opening.kit.offline.WEB_RELEASES[f"{release}-{edition}"].kit
    seat.write_bytes(b"changed")
    with pytest.raises(ValueError):
        faculty.brief(*inputs, seat_kit=seat)
