"""Build the offline faculty demonstration from reviewed, synthetic material only."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from string import Template
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from scripts import build_opening_release as opening
finally:
    sys.path.pop(0)


VERSION = opening.DASHBOARD_RELEASE
SEAT_KIT = "ebe17fc9549314e34f6d6bd0c64c28675716ce9d4bd8c99a544ba05576bb45a8"
SEAT_DEFAULTS = {
    "standard": "39d660b0a8576b00b62e2f6890f23fd815344fb2029203b5243aaf992299ab83",
    "google": "4f9d02ddfe114e4a7b62228e3c8e2a5c41f57dc91b196429332968dd40bda25c",
}
DEFAULT_RECORDS = {
    "standard": "5359851187fb0de0839047bf9626b426770a4677dae264ef77c8b44664f03815",
    "google": "bf6edd818d87f1130582f7e591157ba0838024fe5d3be68dfa0bd8823dc70638",
}
REHEARSAL = "4cb6e2d309bab01e46e1949747e1802fd419bed4767ac6b61ac8eb3f81f2cf50"
GUIDANCE = "8fabc2bc5e5fbd3296d0e5b6c9208a478b5d60148bb39bae0b9e3d55bf76c783"
NOTICES = "11d1e6de4ab03329d435ecd0c4c827193768cf88d4800e5e06c3efeb94fbbcb3"
BICYCLE_STUDENT = "4614e32c2702bf38966547076e7cb3868ea5f72842f974c4762d1bbfbb2a8693"
BICYCLE_INSTRUCTOR = "554cc31218cf2f53919c9f4f2d056ecd5f67b1960ba27a16d0ffd261aa54ba4a"
STUDENT = {
    "Autograde-Student-Cafe.zip": "ee06afda3a0969223b5b735f0f49b23f02aa47edeed52113818d1bc6558c3e5a",
    "Autograde-Student-Decimal.zip": "75ef3a22956715cfe16fb3bd998c21cb52dc078ccd7259d9f31ff234bf031498",
}


def default_report(edition, release=VERSION):
    # The kit itself contains a deliberately tuned 8-worker run. Use a separate
    # fresh installation for the default. Never infer timings by scaling.
    kit = opening.kit
    records = SEAT_DEFAULTS if release == opening.SEAT_RELEASE else DEFAULT_RECORDS
    path = kit.DOCS / "evidence" / ("python-1049-" + release.rsplit(".", 1)[1]) / f"{edition}-default.json"
    raw = kit.read(path, records[edition])
    pins = kit.offline.WEB_RELEASES[f"{release}-{edition}"]
    profile = dict(release=kit.web.EDITIONS[pins.kit], arch="arm64", image_platform="linux/arm64",
                   workers=4, kit_sha256=pins.kit, runner_sha256=pins.checker,
                   image_sha256=kit.web.host.IMAGES["arm64"], require_stages=True,
                   require_restore=True, require_guidance=True, guidance={})
    template = (kit.HERE / "ubuntu_rehearsal_report.html").read_text(encoding="utf-8")
    passed, html = kit.web.report.render(path, profile, template, 0)
    if not passed or path.read_bytes() != raw:
        raise ValueError("설치 기본값으로 진행한 모의 수업 결과를 확인하세요.")
    return raw, html.encode()


def reports(server, release=VERSION):
    # Only the two reviewed reports are included. Never pick up an operator's
    # live gradebook, per-student files, or an adjacent rehearsal directory.
    data = opening.kit.read(server, opening.ubuntu.RELEASES[release], 128)
    records = opening.SEAT_RECORDS if release == opening.SEAT_RELEASE else opening.DASHBOARD_RECORDS
    files, times = {}, {}
    with ZipFile(BytesIO(data)) as archive:
        for edition, pin in records.items():
            key = f"{edition}/classroom-20"
            raw = archive.read(key + ".json")
            if sha256(raw).hexdigest() != pin:
                raise ValueError("검증한 합성 수업 기록과 다릅니다.")
            run, = json.loads(raw)["runs"]
            stats = run["web_capacity"]
            for stage in ("first", "final"):
                times[f"{edition}_{stage}"] = format(stats[stage + "_visible_seconds"]["p95"], ".2f")
            files[f"checks/{key}.html"] = archive.read(key + ".html")
            files[f"checks/{key}.json"] = raw
            default, page = default_report(edition, release)
            files[f"checks/{edition}/default.html"] = page
            files[f"checks/{edition}/default.json"] = default
            stats = json.loads(default)["runs"][0]["web_capacity"]
            for stage in ("first", "final"):
                times[f"{edition}_default_{stage}"] = format(stats[stage + "_visible_seconds"]["p95"], ".2f")
    return files, times


def bicycle_pair(student, instructor):
    # Authenticate both originals before opening either archive. Never construct
    # a student download by removing answers from a private teaching package.
    public = opening.kit.read(student, BICYCLE_STUDENT, 16)
    private = opening.kit.read(instructor, BICYCLE_INSTRUCTOR)
    with ZipFile(BytesIO(public)) as practice:
        if practice.namelist() != ["Autograde-Python-Lab.html"]:
            raise ValueError("학생용 ZIP에는 자전거 실습 화면 한 개만 허용합니다.")
        page = practice.read("Autograde-Python-Lab.html")
        lessons = json.loads(page.partition(b'<script type="application/json" id="data">')[2]
                             .partition(b"</script>")[0])["lessons"]
    with ZipFile(BytesIO(private)) as assignment:
        document = json.loads(assignment.read("document.json"))
        with ZipFile(BytesIO(assignment.read("starter.zip"))) as starter:
            code = starter.read("main.py").decode("utf-8")
    cases = [dict(name=c["title"], input=c["input"], output=c["output"])
             for c in document["tests"] if c["public"] is True and c.get("practice") is True]
    expected = dict(id="assigned", topic="수업 과제", title=document["title"], task=document["description"],
                    starter=code, cases=cases)
    if (lessons != [expected] or len(cases) != 3 or len(document["tests"]) != 5
            or document["negative_score"] != 60):
        raise ValueError("자전거 과제의 학생용 연습과 교수자용 채점 구성이 다릅니다.")
    return public, private


def brief(server, rehearsal, guidance, baseline, bicycle_student, bicycle_instructor, *, seat_kit=None):
    public, private = bicycle_pair(bicycle_student, bicycle_instructor)
    release = opening.SEAT_RELEASE if seat_kit else VERSION
    files, times = reports(server, release)
    seat_card = ""
    if seat_kit:
        # Faculty need the offline tour, not an executable or a real login.
        with ZipFile(BytesIO(opening.kit.read(seat_kit, SEAT_KIT, 1))) as seat:
            for name in ("START.html", "README.md"):
                files["seat/" + name] = seat.read(name)
        seat_card = """  <div class="row">
    <div><h3>공용 PC에서 다음 학생으로 교대하기</h3>
    <p>미제출 코드를 두고 다른 탭에서 로그아웃하면 어떤 경고가 나오는지 살펴보세요. 좌석 시작 도구는 전산 담당자가 별도로 설치합니다.</p></div>
    <div class="buttons"><a href="seat/START.html">자리 교대 화면 보기</a></div>
  </div>
"""
    with ZipFile(BytesIO(opening.kit.read(rehearsal, REHEARSAL, 32))) as teaching:
        for name in teaching.namelist():
            files["instructor-only/" + name] = teaching.read(name)
    files["student/Autograde-Student-Bicycle.zip"] = public
    files["instructor-only/Autograde-Instructor-Bicycle.zip"] = private
    files["instructor-only/SHA256SUMS"] = opening.kit.checksums({
        key.removeprefix("instructor-only/"): body for key, body in files.items()
        if key.startswith("instructor-only/") and key != "instructor-only/SHA256SUMS"
    })
    files["lesson.html"] = opening.kit.read(guidance, GUIDANCE, 32)
    files["review/SHA256SUMS"] = opening.kit.read(baseline / "review/SHA256SUMS", NOTICES)
    for row in files["review/SHA256SUMS"].decode().splitlines():
        pin, name = row.split("  ", 1)
        key = "review/" + name
        files[key] = opening.kit.read(baseline / key, pin, 16)
    for name, pin in STUDENT.items():
        files["student/" + name] = opening.kit.read(baseline / "student" / name, pin, 16)
    template = Template(Path(__file__).with_name("python_faculty_brief.html").read_text(encoding="utf-8"))
    files["START.html"] = template.substitute(release=release, seat_card=seat_card, **times).encode()
    return files


def main():
    parser = ArgumentParser(description=__doc__)
    for key in ("server", "rehearsal", "guidance", "baseline", "output"):
        parser.add_argument("--" + key, required=True, type=Path)
    parser.add_argument("--bicycle-student", required=True, type=Path, help="자전거 과제 학생 연습 ZIP")
    parser.add_argument("--bicycle-instructor", required=True, type=Path, help="자전거 과제 교수자 등록 ZIP")
    parser.add_argument("--seat-kit", type=Path, help="R10.49.14 시연에 사용할 검증된 좌석 시작 도구 ZIP")
    args = parser.parse_args()
    dest = opening.kit.offline._new(args.output)
    release = opening.SEAT_RELEASE if args.seat_kit else VERSION
    if dest.name != f"Autograde-Python-{release}-Instructor-Only.zip":
        parser.error("교수자 전용 표시와 판 번호가 있는 파일명을 사용하세요.")
    files = brief(args.server, args.rehearsal, args.guidance, args.baseline,
                  args.bicycle_student, args.bicycle_instructor, seat_kit=args.seat_kit)
    with TemporaryDirectory(dir=dest.parent) as temp:
        staged = Path(temp) / dest.name
        opening.kit.pack(staged, files)
        os.link(staged, dest)
    print(sha256(dest.read_bytes()).hexdigest(), dest.name)


if __name__ == "__main__":
    main()
