"""Assemble the tested Mac classroom, Python exercise, and instructor-only examples."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
try:
    from scripts import build_scheduled_classroom as kit
finally:
    sys.path.pop(0)

VERSION = "10.49.8"
NAME = f"Autograde-Python-Professor-{VERSION}-arm64.zip"
INSTALLER = f"mac/Autograde-Python-Classroom-Setup-{VERSION}-arm64.zip"
PRACTICE = "student/Autograde-Python-Lab.zip"
EXTRA = "instructor-only/Autograde-Instructor-Python.zip"
TOUR = "Autograde-Python-Resume.html"
REVIEWED = {
    "setup": "ab0e43172bddd32d901bf4cfefdafe232980459f42082a635264fb530ecb4a0e",
    "lesson": "c7d3fbcf89cb8b78f101e99a906707dcd916899ec09a4ca69512cece0714ab36",
    "authoring": "e2d1e1ea83060a3f90f137ab4bb7bb669a0f31a48ed8703cdec34b6687ffc20f",
    "resume": "6b911f819469bec8f717e2afd6476e4c970beb85601d3b2778a9dc197eff3654",
}
STUDENT_SHA = "b6a5767fc743a2de0afdf4012c780e472197bf9d246d57718300b5520b5c979f"
TOUR_SHA = "640aef5ef6abf5d718b5b7f8bd4ab61e021b91c649010cddefa077a0cd47b0a6"


def page():
    draft = (HERE / "faculty_tryout/mac-resume.html").read_text(encoding="utf-8")
    for tag in ("script", "style"):
        body, = re.findall(fr"<{tag}>(.*?)</{tag}>", draft, re.S)
        pin = b64encode(sha256(body.encode()).digest()).decode()
        key = f"@@{tag.upper()}@@"
        if draft.count(key) != 1:
            raise ValueError("시연 화면 정책을 확인하세요.")
        draft = draft.replace(key, f"'sha256-{pin}'")
    return draft.encode()


def records(checks, resume):
    results = {}
    for kind, folder in (("setup", checks / "install"), ("lesson", checks / "addition"),
                         ("authoring", checks / "authoring"), ("resume", resume)):
        raw = kit.read(folder / (kind + ".json"), REVIEWED[kind])
        doc = results[kind] = json.loads(raw)
        if (doc["release"].removeprefix("R") != VERSION or doc["passed"] is not True
                or doc["synthetic"] is not True or doc["production_approved"] is not False):
            raise ValueError("설치와 수업 점검 기록을 확인하세요.")
    setup, lesson, author, grade = (results[k] for k in ("setup", "lesson", "authoring", "resume"))
    if not (len({d["source_manifest_sha256"] for d in results.values()}) == 1
            and setup["static_inventory_sha256"] == lesson["static_inventory_sha256"] == grade["static_inventory_sha256"]
            and grade["application_sha256"] == lesson["application_sha256"] == author["application_sha256"]
            and grade["guide_sha256"] == lesson["guide_sha256"] == author["guide_sha256"]
            and grade["scores"] == [60, 100, 60] and grade["restored_versions"] == [1, 2, 3]
            and grade["restore_generated_no_submission"] and grade["temporary_directories_removed"]
            and grade["exact_server_answer"] and grade["all_students_csv_and_sources"]
            and lesson["scores"] == [70, 100] and author["scores"] == [60, 100]):
        raise ValueError("서로 다른 설치본 또는 과제의 시험 기록입니다.")
    return results


def contents(setup, tour, student, extra, checks, resume):
    data = records(checks, resume)
    files = {"START.html": page(), INSTALLER: kit.read(setup, data["setup"]["setup_sha256"], 128),
             PRACTICE: kit.read(student, STUDENT_SHA, 8), TOUR: kit.read(tour, TOUR_SHA, 20),
             EXTRA: kit.read(extra, data["lesson"]["instructor_zip_sha256"])}
    # Never include the trial's working folder. Only reviewed synthetic answers
    # and the exact, separately prepared public exercise may leave the machine.
    sample = kit.read(resume / f"Autograde-Semester-{VERSION}-Instructor-Only.zip",
                      data["resume"]["samples_sha256"])
    entries = {f"{basis}/{name}" for basis in ("latest", "best")
               for name in ("grades.csv", "submissions.zip", "check.html")} | {"START.html"}
    with ZipFile(BytesIO(sample)) as z:
        if sorted(z.namelist()) != sorted(entries):
            raise ValueError("정산 예제의 구성을 확인하세요.")
        for name in entries:
            files["settlement/" + name] = z.read(name)
    return files


def build(output, **inputs):
    output = kit.offline._new(output)
    if output.name != NAME:
        raise ValueError(f"교수자용 통합 ZIP의 파일명은 {NAME}입니다.")
    files = contents(**inputs)
    with TemporaryDirectory(dir=output.parent) as tmp:
        path = Path(tmp) / "release.zip"
        kit.pack(path, files)
        with ZipFile(path) as z:
            if (sorted(z.namelist()) != sorted([*files, "SHA256SUMS"]) or z.read("SHA256SUMS") != kit.checksums(files)
                    or any(z.read(name) != raw for name, raw in files.items())):
                raise ValueError("교수자용 ZIP의 원본 대조에 실패했습니다.")
        os.link(path, output)
    return sha256(output.read_bytes()).hexdigest()


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("setup", "tour", "student", "extra", "checks", "resume", "output"):
        cli.add_argument("--" + name, type=Path, required=True)
    print(build(**vars(cli.parse_args())) + "  " + NAME)
