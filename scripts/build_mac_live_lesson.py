"""Assemble one instructor-only Mac lesson from the tested 10.49.7 artifacts."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from scripts import build_scheduled_classroom as kit, inspect_teaching_runtime as runtime
finally:
    sys.path.pop(0)

RELEASE = "R10.49.7"
MAC = "Autograde-Python-Classroom-Setup-10.49.7-arm64.zip"
DEMO = "Autograde-Python-Professor-10.49.7-arm64.zip"
SAMPLES = "Autograde-Semester-10.49.7-Instructor-Only.zip"
IMPORT = "instructor-only/Autograde-Instructor-Python.zip"
INSTALL = "5c2ebaaddb983d89497a727dc55289b8e1317f224086ea2095e1840518d3db3c"
LESSON = "cb9f6669a1cc96b017c02cf151b08e6f0fecf80aaa432e0052a46c8991dcdc33"
CLASS = "b460dfd8ec7c7b0ac051b32c3a961e8acbeb425ff8640158ba9b2da7a0cf0f99"


def _checked(folder, name, pin):
    data = kit.read(folder / name, pin)
    record = json.loads(data)
    if (record["release"].removeprefix("R") != RELEASE[1:] or record["passed"] is not True
            or record["synthetic"] is not True or record["production_approved"] is not False):
        raise ValueError("이번 Mac 시험판의 모의 수업 기록을 지정하세요.")
    return data, record


def _page(original):
    fragment = (kit.HERE / "faculty_tryout/mac-live.html").read_bytes()
    marker = b'<section class="record">'
    if original.count(marker) != 1 or fragment.count(MAC.encode()) != 1 or IMPORT.encode() not in fragment:
        raise ValueError("Mac 안내 화면과 교수자용 파일 경로를 확인하세요.")
    return original.replace(marker, fragment + marker)


def contents(handoff, setup, installation, lesson, settlement):
    # Read only the pinned classroom kit. Never enumerate a working Downloads
    # directory that might contain other instructors' grades, codes or accounts.
    with ZipFile(BytesIO(runtime._read(handoff, "teaching", RELEASE))) as archive:
        files = {k: archive.read(k) for k in archive.namelist() if k != "SHA256SUMS"}
    files["mac/setup.json"], installed = _checked(installation, "setup.json", INSTALL)
    files["mac/lesson.json"], taught = _checked(lesson, "lesson.json", LESSON)
    files["mac/trial.json"], graded = _checked(settlement, "trial.json", CLASS)
    if (taught["source_manifest_sha256"] != installed["source_manifest_sha256"]
            or taught["static_inventory_sha256"] != installed["static_inventory_sha256"]
            or taught["guide_sha256"] != graded["guide_sha256"]
            or taught["application_sha256"] != graded["application_sha256"]
            or taught["scores"] != [70, 100] or graded["scores"] != [60, 100, 60]
            or sha256(files[IMPORT]).hexdigest() != taught["instructor_zip_sha256"]
            or files[kit.PRACTICE] != runtime._read(handoff, "student", RELEASE)):
        raise ValueError("교수자·학생·설치 자료와 수업 기록이 일치하지 않습니다.")
    files["mac/" + MAC] = kit.read(setup, installed["setup_sha256"], 128)
    for name in ("guide.png", "class.png", "roster.png", "publish.png"):
        files["mac/" + name] = kit.read(lesson / name, taught["screens"][name], 2)
    sample = kit.read(settlement / SAMPLES, graded["samples_sha256"], 8)
    with ZipFile(BytesIO(sample)) as archive:
        expected = {f"{policy}/{name}" for policy in ("latest", "best")
                    for name in ("check.html", "grades.csv", "submissions.zip")} | {"START.html"}
        if sorted(archive.namelist()) != sorted(expected):
            raise ValueError("정산 예시의 최신 제출과 최고점 파일을 확인하세요.")
        for name in expected:
            files["settlement/" + name] = archive.read(name)
    files["START.html"] = _page(files["START.html"])
    return files


def build(output, **sources):
    output = kit.offline._new(output)
    if output.name != DEMO:
        raise ValueError(f"교수자용 파일명은 {DEMO}입니다.")
    files = contents(**sources)
    with TemporaryDirectory(dir=output.parent) as tmp:
        path = Path(tmp) / "lesson.zip"
        kit.pack(path, files)
        with ZipFile(path) as archive:
            if (sorted(archive.namelist()) != sorted([*files, "SHA256SUMS"])
                    or archive.read("SHA256SUMS") != kit.checksums(files)
                    or any(archive.read(k) != data for k, data in files.items())):
                raise ValueError("교수자용 수업 ZIP 내용이 원본과 다릅니다.")
        os.link(path, output)
    return sha256(output.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for field in ("handoff", "setup", "installation", "lesson", "settlement", "output"):
        parser.add_argument("--" + field, type=Path, required=True)
    os.umask(0o077)
    options = parser.parse_args()
    print(build(**vars(options)), options.output.name)
