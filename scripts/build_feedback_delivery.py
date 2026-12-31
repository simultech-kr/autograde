"""Assemble the institution's two-edition Python evaluation folder from verified inputs."""
import argparse
from datetime import datetime, timezone
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import runpy
import shutil
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
TEMPLATES = HERE / "faculty_tryout"
RELEASE = "R10.49.15"
FOLLOWUP = "R10.49.16"
GUIDED = "R10.49.17"
VERSIONS = (RELEASE, FOLLOWUP, GUIDED)
DEMO = f"Autograde-Python-Demo-{RELEASE}-Instructor-Only.zip"
INSTALLER = "operations/Autograde-Python-Institution-R10.49.15.zip"
COMPONENTS = {
    INSTALLER: "e98f58b706138c4d56ad8f2a3d37572fc16d6d757ab5fbc86464075cf37b4573",
    "operations/Autograde-Classroom-Check.pyz": "62566cd5223de0eb06870d9a354658e2ed2ef7e561d988dbd338f912249c76bb",
    "operations/Autograde-Ubuntu.pyz": "77373e59b7a8caaa4971c361a64c4dfcda4648b91ae3cf0481130a6425cc2e63",
    "room/Autograde-Field-R10.49.15.zip": "73ff5e705bae45fefcdd91af761052fe8d516b356a36130591e596edd5d80cba",
}
FOLLOWUP_COMPONENTS = {
    "operations/Autograde-Python-Institution-R10.49.16.zip": "6dcd92537f6fbd8427849d9e50995ab0c910f1791040f77e78cc9ef20b4c0a59",
    "operations/Autograde-Classroom-Check.pyz": "53ecf7cf9ec68b807d75c2d18a30b315b0b4ae14f8bc1ae138ba3e43b7e31ef9",
    "operations/Autograde-Ubuntu.pyz": "4e9a6bbde12f2b9ff5e61b3c3dcd89cf8d65a33446c42ba94d657f070c0f11f2",
    "room/Autograde-Field-R10.49.16.zip": "b22a6820c11a03105cceab4bd3aefdd393ba75f28983b5c6d7f5dcfda3c39f89",
}
FOLLOWUP_WALKTHROUGH = "a80966c02632cc598886eb899a9e7f4156c184461b5538eb7fbd1275336a1993"
GUIDED_WALKTHROUGH = "705c648c386571eebff25694070e11beaaefd36c7041b3ef2258746da9194a79"
WORKSHOP = "46bc9cfef775ab5e262d3d0626608701c8064b6092633969f8712f1c56d92195"
GUIDED_COMPONENTS = {
    "operations/Autograde-Python-Institution-R10.49.17.zip": "99da77a19a9dd241ef174596b011587aec7e2e6cc939ca5ab0e9e20d22f6d62b",
    "operations/Autograde-Classroom-Check.pyz": "216301c2181963ed14e8a46f19cf3dd438f8301897a1f183d6aec40bba354013",
    "operations/Autograde-Ubuntu.pyz": "82dcbdd72f01585ee0ff95f5d3ec73e221f54e1ed40a69883988bc2470f43455",
    "room/Autograde-Field-R10.49.17.zip": "45871453ef0665d1123dea6898821b8a6ceebde26648f583b453ee2d667c5664",
}
FACULTY = {
    "student/Autograde-Student-Bicycle.zip": "4614e32c2702bf38966547076e7cb3868ea5f72842f974c4762d1bbfbb2a8693",
    "instructor-only/Autograde-Instructor-Bicycle.zip": "554cc31218cf2f53919c9f4f2d056ecd5f67b1960ba27a16d0ffd261aa54ba4a",
}
REHEARSAL = "29b583e4e58da6caeaf7c0080964f32e3b7959efb94edb8dc1ef56b78ea5c821"
WALKTHROUGH = "98c2e69040ba2403f0b20a9e90f6e5f25890d4e6030ee82967a377a44663234d"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def regular(path):
    if not path.is_file() or path.absolute() != path.resolve(strict=True):
        raise ValueError(f"Use original regular file: {path.name}")
    return path


def copy_pin(src, dest, pin):
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with regular(src).open("rb") as source, dest.open("xb") as target:
        shutil.copyfileobj(source, target)
    if digest(dest) != pin:
        raise ValueError(f"Wrong component: {src.name}")


def gallery(src, *, release=RELEASE):
    data = regular(src).read_bytes()
    expected = {RELEASE: WALKTHROUGH, FOLLOWUP: FOLLOWUP_WALKTHROUGH, GUIDED: GUIDED_WALKTHROUGH}
    if sha256(data).hexdigest() != expected.get(release):
        raise ValueError("Unexpected classroom walkthrough")
    intro = ('<p><a href="../START.html">← 수업 시작 화면</a> · 실제로 촬영한 모의 수업입니다. '
             'Python 모의 채점은 시작 화면에서 해볼 수 있습니다. 피드백을 전송하려면 시험 분반을 준비하세요.</p>')
    before, rest = data.decode().split("<p>이 안내는 인터넷 없이도", 1)
    return before + intro + rest.split("</p>", 1)[1]


def rehearsal(faculty, stage):
    # The offline editor, notices, examples and replay pages link to one another.
    folder = Path("instructor-only")
    manifest = stage / folder / "SHA256SUMS"
    copy_pin(faculty / folder / "SHA256SUMS", manifest, REHEARSAL)
    for entry in manifest.read_text("ascii").splitlines():
        pin, name = entry.split("  ")
        if name != Path(name).name or name in (".", ".."):
            raise ValueError("Invalid rehearsal file")
        rel = folder / name
        if FACULTY.get(rel.as_posix()) != pin:
            copy_pin(faculty / rel, stage / rel, pin)


def policy(tool):
    if tool["release"] not in VERSIONS:
        raise ValueError("Unsupported feedback release")
    images = runpy.run_path(str(HERE / "classroom_trial.py"))["IMAGES"]
    return dict(release=tool["release"], schema=tool["schema"], kits=tool["kits"],
                tool=tool["sha256"], runner=tool["runner_sha256"],
                test=tool["test_sha256"], metrics=tool["metrics"], help=tool["help"],
                images={"linux/" + a: h for a, h in images.items()})


def evidence(raw, ed, pins):
    """Allow only the complete canonical non-personal report for this exact tool and kit."""
    if not 0 < len(raw) <= 8192:
        raise ValueError("Report size")
    item = json.loads(raw)
    if not isinstance(item, dict) or item.get("image_platform") not in pins["images"]:
        raise ValueError("Report platform")
    started = datetime.fromisoformat(item["started_utc"])
    if started.tzinfo != timezone.utc:
        raise ValueError("Report timestamp")
    expected = dict(schema=pins["schema"], release=pins["release"], edition=ed,
                    synthetic=True, passed=True, production_approved=False, mode="run",
                    started_utc=started.isoformat(), kit_sha256=pins["kits"][ed], runner_sha256=pins["runner"],
                    test_sha256=pins["test"], tool_sha256=pins["tool"], image_platform=item["image_platform"],
                    image_sha256=pins["images"][item["image_platform"]], workers=8, metrics=pins["metrics"])
    line = (json.dumps(expected, sort_keys=True) + "\n").encode()
    if raw != line:
        raise ValueError(f"Require an original passing {ed} --run report")
    return line


def _text(suffix, release):
    if release not in VERSIONS:
        raise ValueError("Unsupported feedback release")
    text = (TEMPLATES / ("feedback-institution." + suffix)).read_text("utf-8")
    values = {"VERSION": release, "PREVIOUS": "R10.49.15" if release == FOLLOWUP else "R10.49.14",
              "SCREENS": "7" if release == FOLLOWUP else "5", "FOLLOWUP": "", "SCOPE": "",
              "INTRO": ("세 학생 모두 31분 대여료를 잘못 계산했습니다. 두 명에게만 힌트를 공개하고, "
                        "한 명이 코드를 고친 뒤 점수가 어떻게 달라지는지 확인하세요."), "TRIAL": ""}
    values["PRACTICE_STEPS"] = 'Chrome에서 <strong>모의 제출 → 한 줄 수정 적용 → 다시 모의 제출</strong>을 눌러 보세요. 설치 없이 실행되며 성적에 반영되지 않습니다.'
    values["PRACTICE_START"] = '1. **START.html**을 Chrome에서 열고 **Python 모의 채점 시작**을 선택하세요. 새 탭에서 **모의 제출 → 한 줄 수정 적용 → 다시 모의 제출**로 60점에서 100점으로 오른 이유를 확인합니다. 이 탭의 실행 기록은 탭을 닫을 때 사라집니다.'
    values["PRACTICE_ACTIONS"] = '<a class="action primary" href="faculty/instructor-only/START.html" target="_blank" rel="noopener" aria-label="Python 모의 채점 시작, 새 탭">Python 모의 채점 시작 ↗</a>'
    if release in (FOLLOWUP, GUIDED):
        values["INTRO"] = ("31분을 빌렸는데 요금이 0원입니다. 모의 채점에서 직접 한 줄을 고치고 "
                           "점수와 코드를 비교해 보세요. 학생에게 힌트를 보낸 과정은 수업 화면 7장에 담았습니다.")
        values["TRIAL"] = ('<h2 style="padding-top:20px">시험 분반에서 피드백 보내기</h2>\n'
                           '    <p>다음 세 단계는 서버에 로그인한 뒤 진행합니다. 오프라인 모의 채점에서는 '
                           '학생에게 메시지가 전송되지 않습니다.</p>\n    ')
        values["FOLLOWUP"] = ("교수자의 ‘피드백 이후 변화’에서 재제출 대기인 B를 찾고 "
                              "A의 ‘코드 비교’에서 바뀐 줄을 확인합니다.")
        values["SCOPE"] = "재제출 후에도 확인 기록을 유지하고 학생별 점수 상승과 코드 비교가 가능한지 점검합니다."
    values["RETRY_STEPS"] = ("A의 <strong>내 점수</strong>에서 힌트를 읽고 <strong>확인했어요</strong>를 누릅니다. "
                             "코드를 고쳐 다시 제출하고 두 점수를 비교합니다. " + values["FOLLOWUP"])
    values["COMPARE"] = ""
    values["CHECK_FILES"] = ""
    if release == GUIDED:
        values["CHECK_FILES"] = ('<p style="margin:15px 0"><a href="check-files.html">'
                                 '학생에게 보낼 ZIP 확인하기</a> · 파일 이름이 바뀌어도 내용으로 확인합니다.</p>')
        values["PRACTICE_STEPS"] = (
            "3분 체험에서 A와 B에게 힌트를 보내세요. <strong>학생 A → 확인했어요 → 예제로 실행</strong>을 "
            "선택하고 한 줄을 고쳐 모의 재제출하세요. 실제 성적에는 반영되지 않습니다.")
        values["PRACTICE_START"] = (
            "1. **START.html**을 Chrome에서 열고 **3분 수업 체험 시작**을 선택하세요. 오답 지도에서 3번을 열고 "
            "가상 학생 A와 B에게만 힌트를 공개합니다. **학생 A → 확인했어요 → 예제로 실행 → 두 예제 실행**을 누르세요. "
            "창을 닫고 **한 줄 수정 적용** 후 두 예제를 다시 실행합니다. 점수는 여전히 60점입니다. "
            "**모의 재제출 → 피드백 이후 변화 보기**에서 100점이 된 A의 코드와 재제출을 기다리는 B를 확인합니다. "
            "모의 실습은 탭을 닫으면 초기화됩니다.")
        simple = values["PRACTICE_ACTIONS"].replace('class="action primary"', 'class="action"')
        values["PRACTICE_ACTIONS"] = (
            '<a class="action primary" href="faculty/workshop.html" target="_blank" rel="noopener" '
            'aria-label="3분 수업 체험 시작, 새 탭">3분 수업 체험 시작 ↗</a>\n        ' + simple)
        values.update(PREVIOUS=FOLLOWUP, SCREENS="9", INTRO=(
            "첫 30분은 무료입니다. 이후 10분당 500원이고 1분만 초과해도 500원이 더 붙습니다. "
            "40분과 41분의 요금이 모두 500원이라면 어느 줄을 고쳐야 할까요?"))
        values["RETRY_STEPS"] = (
            "A의 <strong>내 점수</strong>에서 힌트를 읽고 <strong>확인했어요</strong>를 누릅니다. "
            "입력 비교로 코드를 점검한 뒤 다시 제출합니다.")
        values["COMPARE"] = (
            '<p style="padding-bottom:20px;font-size:15px"><strong>교수자 확인</strong> · '
            '피드백 이후 변화에서 A의 코드 비교를 열어 60점에서 100점으로 오른 이유를 살펴보세요. '
            '재제출 대기만 보기를 누르면 B만 남습니다.</p>')
        values["FOLLOWUP"] = ("편집기의 ‘입력 비교’에서 40과 41을 실행해 보세요. "
                              "첫 답안은 500과 500, 수정한 답안은 500과 1000을 출력합니다. "
                              "연습 중에는 공식 기록이 바뀌지 않습니다. " + values["FOLLOWUP"])
    for name, value in values.items():
        text = text.replace("@" + name + "@", value)
    return text


def start(pins, *, instructor_only=False):
    release = pins.get("release", RELEASE)
    html = _text("html", release)
    if instructor_only:
        if release in (FOLLOWUP, GUIDED):
            html = html.replace("Autograde 기관용", "Autograde 교수자용")
        before, rest = html.split("<!-- OPERATIONS -->")
        after = rest.split("<!-- END OPERATIONS -->")[1]
        return ((before + after).replace("<!-- SCRIPT -->", "")
                .replace("Python 수업 · 기관용", "Python 수업 · 교수자용")
                .replace("기관용 폴더와 교수자 ZIP", "이 폴더와 교수자 ZIP")
                .replace("교수자와 전산 담당자 전용", "교수자 전용"))
    js = (TEMPLATES / "feedback-institution.js").read_text("utf-8")
    if html.count("<!-- SCRIPT -->") != 1 or js.count("__POLICY__") != 1:
        raise ValueError("Check start page templates")
    data = json.dumps(pins, ensure_ascii=False, sort_keys=True).replace("<", "\\u003c")
    return html.replace("<!-- SCRIPT -->", "<script>\n" + js.replace("__POLICY__", data) + "\n</script>")


def faculty_zip(stage, *, release=RELEASE):
    """Keep server installers, checkers and reports out of the portable demonstration."""
    intro = (stage / "README.md").read_text("utf-8").split("## 전산 담당자")[0]
    if release in (FOLLOWUP, GUIDED):
        intro = intro.replace("교수자와 전산 담당자의 기관 평가용", "교수자 시연용")
        intro = intro.replace("정답, 비공개 테스트와 서버 설치 파일이", "정답과 비공개 테스트가")
        intro += ("이번 시연은 자전거 대여료 과제입니다. Autograde-Instructor-Python.zip은 "
                  "별도의 예제입니다. 31분 대여료를 고칠 때는 나머지를 확인하거나 정수 나눗셈 전에 "
                  "9를 더하는 두 방법 모두 가능합니다.\n\n")
    else:
        intro = intro.replace("정답, 비공개 테스트와 서버 설치 파일", "정답과 비공개 테스트")
    intro += "모의 시연에는 설치나 인터넷이 필요 없습니다. 서버 설치와 검수는 기관 담당자에게 문의하세요.\n"
    names = [*(f"faculty/{key}" for key in FACULTY), "faculty/feedback.html", "faculty/instructor-only/SHA256SUMS"]
    manifest = (stage / names[-1]).read_text("ascii")
    names.extend("faculty/instructor-only/" + line.split("  ")[1] for line in manifest.splitlines())
    if release == GUIDED:
        names.append("faculty/workshop.html")
    data = {"START.html": start({"release": release}, instructor_only=True).encode(), "README.md": intro.encode()}
    for name in sorted(set(names)):
        data[name] = regular(stage / name).read_bytes()
    data["SHA256SUMS"] = "".join(f"{sha256(data[name]).hexdigest()}  {name}\n" for name in sorted(data)).encode()
    with ZipFile(stage / DEMO.replace(RELEASE, release), "x") as archive:
        for name, raw in data.items():
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, raw, compress_type=ZIP_STORED if name.endswith(".zip") else ZIP_DEFLATED)


def build(*, components, faculty, walkthrough, standard, google, output, release=RELEASE):
    if release not in VERSIONS:
        raise ValueError("Unsupported feedback release")
    expected = {RELEASE: COMPONENTS, FOLLOWUP: FOLLOWUP_COMPONENTS, GUIDED: GUIDED_COMPONENTS}[release]
    if {path.replace(RELEASE, release) for path in COMPONENTS} != set(expected):
        raise ValueError("Review all release components")
    dest = output.absolute()
    if os.path.lexists(dest) or dest.parent.resolve(strict=True) != dest.parent:
        raise ValueError("Choose a new output under an existing regular directory")
    with tempfile.TemporaryDirectory(dir=dest.parent) as work:
        stage = Path(work) / "private"
        stage.mkdir(mode=0o700)
        (stage / "operations").mkdir(mode=0o700)
        tool = runpy.run_path(str(HERE / "build_feedback_check.py"))["build"](
            stage / "operations/Feedback-Check.pyz", release=release)
        pins = policy(tool)
        (stage / "checks").mkdir(mode=0o700)
        for ed, src in (("standard", standard), ("google", google)):
            with regular(src).open("rb") as stream:
                record = evidence(stream.read(8193), ed, pins)
            (stage / "checks" / f"{ed}.json").write_bytes(record)
        for name, pin in expected.items():
            copy_pin(components / name, stage / name, pin)
        for name, pin in FACULTY.items():
            copy_pin(faculty / name, stage / "faculty" / name, pin)
        rehearsal(faculty, stage / "faculty")
        if release == GUIDED:
            # Recreate the instructor-only workshop from the verified runtime.
            # The original handoff stays read-only. No HTML from the input is executed.
            build_workshop = runpy.run_path(str(HERE / "build_feedback_workshop.py"))["build"]
            workshop = Path(work) / "workshop.html"
            build_workshop(stage / "faculty/instructor-only/START.html", workshop)
            copy_pin(workshop, stage / "faculty/workshop.html", WORKSHOP)
        with ZipFile(stage / INSTALLER.replace(RELEASE, release)) as source:
            (stage / "operations/README.md").write_bytes(source.read("README.md"))
        (stage / "faculty/feedback.html").write_text(gallery(walkthrough, release=release), "utf-8")
        (stage / "START.html").write_text(start(pins), "utf-8")
        (stage / "README.md").write_text(_text("md", release), "utf-8")
        faculty_zip(stage, release=release)
        if release == GUIDED:
            sys.path.insert(0, str(HERE.parent))
            try:
                from scripts.institution_feedback_release import guided_files_page
            finally:
                sys.path.pop(0)
            (stage / "check-files.html").write_bytes(guided_files_page(stage))
        entries = [f"{digest(p)}  {p.relative_to(stage).as_posix()}\n" for p in sorted(stage.rglob("*")) if p.is_file()]
        (stage / "SHA256SUMS").write_text("".join(entries), "ascii")
        if os.path.lexists(dest):
            raise FileExistsError(dest)
        stage.rename(dest)
    return dict(edition_count=2, release=release, files=len(entries) + 1, production_approved=False,
                sha256sums=digest(dest / "SHA256SUMS"), tool=pins["tool"])


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", choices=VERSIONS, default=RELEASE)
    for flag in ("components", "faculty", "walkthrough", "standard", "google", "output"):
        parser.add_argument("--" + flag, type=Path, required=True)
    print(json.dumps(build(**vars(parser.parse_args())), sort_keys=True))
