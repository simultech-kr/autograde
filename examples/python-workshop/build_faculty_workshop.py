"""Package the standalone exercise and the R9.5 or R9.7 instructor workshop."""
import argparse
from base64 import b64encode
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
LESSON = HERE / "lessons/02-signal"
NAME = "Autograde-Python-Workshop-R9.5"
LIVE_NAME = "Autograde-Python-Workshop-R9.7"
MAC_ZIP = "Autograde-Python-Offline-macOS-arm64.zip"
PERFORMANCE = "Autograde-Python-Performance-R9.6.html"
LIVE_MAC_SHA = "94aab4b74cab22ca1b12eb0d7d2d82ac7d1e6c2f1d48d55fd10699893f2da42f"
PERFORMANCE_SHA = "94295bb9f13f2d3aa26b0a8c60033a0ecb7aa03a04bdac25d2d63706af8d0bf3"
STUDENT = "Signal-Practice.html"
PRESENTER_SHA = "63973c4a92025136348b14072f15df260693a9d524edb0282d52fe508f18c213"
EVALUATION_SHA = "cca53d6a9a7056b45c247068dafb02f94c55db8d8f44a11bf08837f79a6ebc6f"
PUBLIC = {
    "README.md": "72b9a119bf893d459451d28d2bef79be7bc5ea344e6eaa719f38d7c56770d755",
    "starter.py": "66bad05bbc9c4c766a1659b1c569680d0a684b07cbb05eb9b0a0816cac9d1f05",
}


def verified(path, digest, limit):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise ValueError("파일의 종류와 크기를 확인하세요.")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit or sha256(data).hexdigest() != digest:
        raise ValueError("검토한 자료와 SHA-256이 다릅니다.")
    return data


def student_page():
    # Build without any instructor ZIP or grades. Only the two samples approved
    # for practice and the README narrative may cross into the public page.
    public = {name: verified(LESSON / name, digest, 32_768) for name, digest in PUBLIC.items()}
    if b"75 80 20 99" not in public["README.md"]:
        raise ValueError("학생용 예제 설명을 확인하세요.")
    records = json.loads((LESSON / "tests.json").read_text("utf-8"))["tests"]
    allowed = [(item["input"], item["output"]) for item in records
               if item.get("public") is True and item.get("practice") is True]
    if allowed != [("5\n75 70 99 62 35\n", "3\n"), ("3\n0 69 15\n", "0\n")]:
        raise ValueError("공개 연습 입력과 출력이 변경되었습니다.")
    # Never serialize the rubric, private cases, hints, model solution or a
    # solver into the student asset. Each trace is for one public example.
    page = (HERE / "signal-practice.html").read_text("utf-8")
    page = page.replace("{{STARTER}}", b64encode(public["starter.py"]).decode("ascii"))
    script = page.split("<script>")[1].split("</script>")[0]
    return page.replace("{{SCRIPT}}", b64encode(sha256(script.encode()).digest()).decode()).encode()


def _manifest(files, prefix=""):
    return "".join(f"{sha256(data).hexdigest()}  {name.removeprefix(prefix)}\n"
                   for name, data in sorted(files.items()) if name.startswith(prefix)).encode()


def _live_guide(original):
    # Edit only the reviewed teaching instructions. The recorded walkthroughs
    # keep their original filenames, version labels and historical results.
    guide = original.decode("utf-8")
    edits = (
        ("교수자 실습판 R9.5 · 평가용.", "교수자 실습판 R9.7 · 평가용. 제출 피드백 시연은 R9.5 기록입니다."),
        ("교수자 시연 탭에서 준비된 답안을 제출하고, 직접 출제한 문제는 코드를 편집해 채점합니다.",
         "자전거 대여료 첫 답안을 제출하고 같은 탭에서 직접 코드를 고쳐 다시 채점할 수 있습니다."),
        ("<b>첫 답안 제출</b>을 눌러 60점과 힌트를 확인한 뒤 <b>수정 답안 재제출</b>을 누릅니다.",
         "<b>학생 실습 → 첫 답안 제출</b>에서 60점과 힌트를 확인하세요. "
         "<b>직접 수정해 채점하기</b>를 누르고 <code>main.py</code>에서 10분 단위로 나눈 나머지가 있을 때 "
         "한 구간을 더하도록 수정하세요. <b>수정 답안 재제출</b>을 누른 뒤 공개된 결과를 확인하세요."),
        ("<li>이번 점수 100점과 이전 최고점 60점을 확인합니다.",
         "<li>모든 테스트를 통과하면 이번 점수 100점과 이전 최고점 60점을 확인합니다."),
        ("기본 실습 파일을 따로 전달할 때는 Mac 키트 안의 <code>student/starter.zip</code>만 사용하세요.",
         "학생에게는 수업 자료의 <code>public/Signal-Practice.html</code>만 전달하세요."),
    )
    for old, new in edits:
        if guide.count(old) != 1:
            raise ValueError("기존 교수자 안내서와 새 실습 절차를 대조하세요.")
        guide = guide.replace(old, new)
    return guide.encode("utf-8")


def workshop_files(presenter, evaluation, *, live_mac=None, performance_report=None):
    if (live_mac is None) != (performance_report is None):
        raise ValueError("R9.7에는 --live-mac과 --performance-report를 함께 지정하세요.")
    # Hardware packages and system reports stay outside public/.
    result = {"public/" + STUDENT: student_page()}
    with zipfile.ZipFile(io.BytesIO(verified(presenter, PRESENTER_SHA, 64 << 20))) as package:
        for info in package.infolist():
            parent, _, leaf = info.filename.partition("/")
            if parent != "Autograde-Python-0.5.34" or not leaf or "/" in leaf or "\\" in leaf or leaf in {".", ".."}:
                raise ValueError("교수자 폴더 경로를 확인하세요.")
            result["private/" + leaf] = package.read(info)
    with zipfile.ZipFile(io.BytesIO(result["private/Python-Lessons-Teacher.zip"])) as course, \
            zipfile.ZipFile(io.BytesIO(course.read("02-signal-all.zip"))) as task, \
            zipfile.ZipFile(io.BytesIO(task.read("starter.zip"))) as starter:
        # The exporter appends the approved practice inputs after the lesson.
        readme = starter.read("README.md").split("\n## 제출 전 연습 예제\n".encode(), 1)[0]
        if (sha256(readme).hexdigest() != PUBLIC["README.md"]
                or sha256(starter.read("main.py")).hexdigest() != PUBLIC["starter.py"]):
            raise ValueError("교수자 과제와 학생용 시작 파일이 다릅니다.")
    with zipfile.ZipFile(io.BytesIO(verified(evaluation, EVALUATION_SHA, 120 << 20))) as records:
        for leaf in ("Python-Readiness.html", "mac-class.html", "ubuntu-class.html"):
            result["reports/" + leaf] = records.read(leaf)
    if live_mac is not None:
        # The presenter is pinned to R9.5. Replace the original archive and
        # manifest in place so there is only one runnable Mac kit in the ZIP.
        previous = result.pop("private/SHA256SUMS")
        if previous != _manifest(result, "private/"):
            raise ValueError("기존 교수자 자료의 파일별 검사값을 확인하세요.")
        result["private/" + MAC_ZIP] = verified(live_mac, LIVE_MAC_SHA, 60 << 20)
        result["reports/" + PERFORMANCE] = verified(performance_report, PERFORMANCE_SHA, 256 << 10)
        result["private/START-HERE.html"] = _live_guide(result["private/START-HERE.html"])
        result["private/SHA256SUMS"] = _manifest(result, "private/")
        result["START.html"] = (HERE / "faculty-workshop-live.html").read_bytes()
    else:
        result["START.html"] = (HERE / "faculty-workshop.html").read_bytes()
    result["SHA256SUMS"] = _manifest(result)
    return result


def build(presenter, evaluation, output, *, live_mac=None, performance_report=None):
    if output.suffix != ".zip" or os.path.lexists(output):
        raise ValueError("새 ZIP 경로를 지정하세요.")
    files = workshop_files(presenter, evaluation, live_mac=live_mac, performance_report=performance_report)
    folder = LIVE_NAME if live_mac is not None else NAME
    with tempfile.TemporaryDirectory(dir=output.parent) as stage:
        temp = Path(stage) / "workshop.zip"
        with zipfile.ZipFile(temp, "x") as archive:
            for name, data in sorted(files.items()):
                info = zipfile.ZipInfo(folder + "/" + name)
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | 0o600) << 16
                archive.writestr(info, data, compress_type=(
                    zipfile.ZIP_STORED if name.endswith(".zip") else zipfile.ZIP_DEFLATED))
        temp.chmod(0o600)
        os.link(temp, output)
    return sha256(output.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--student-only", action="store_true", help="공개 예제와 시작 코드만 담은 HTML 한 개 생성")
    parser.add_argument("--presenter", type=Path)
    parser.add_argument("--evaluation", type=Path)
    parser.add_argument("--live-mac", type=Path, help="R9.7 교수자용 Mac 실습 ZIP")
    parser.add_argument("--performance-report", type=Path, help="R9.6 합성 수업 성능 비교 HTML")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.student_only:
            if (args.presenter or args.evaluation or args.live_mac or args.performance_report
                    or args.output.suffix.lower() != ".html"):
                parser.error("학생용 파일에는 --output으로 새 HTML 경로만 지정하세요.")
            page = student_page()
            with args.output.open("xb") as target:
                target.write(page)
            digest = sha256(page).hexdigest()
        else:
            if not args.presenter or not args.evaluation:
                parser.error("교수자용 ZIP을 만들려면 --presenter와 --evaluation을 지정하세요.")
            digest = build(args.presenter, args.evaluation, args.output,
                           live_mac=args.live_mac, performance_report=args.performance_report)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        parser.error(str(error))
    print(digest, args.output)


if __name__ == "__main__":
    main()
