"""Package the reviewed timed Python lesson, keeping private material off student PCs."""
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
    from scripts import build_scheduled_classroom as kit
    from scripts import build_ubuntu_classroom as ubuntu, inspect_teaching_runtime as notices
finally:
    sys.path.pop(0)


RELEASE = "R10.49.7"
BASE_RELEASE = "R10.49.6"
GUIDE = "python-r1049-7.md"
SERVER = f"Autograde-Python-Institution-{RELEASE}.zip"
DEMO = f"Autograde-Python-Teaching-{RELEASE}-Instructor-Only.zip"
BASELINE = notices.APPROVED_EDITIONS[BASE_RELEASE]
LESSON = "0ae264c5db052f88b727b959c5c766da7659628176be753beb410d610d770381"
RECORDS = {
    "standard": "68496e749a27b13bcfc09be56b32e9fe106f4786e5de12ab8b13f892c331dd35",
    "google": "e91ce6aa3ba5dbc9ff6945d5cd2c857447f08749df858f2527f7ecf08a130d89",
}

# The offline professor ZIP and the installation carrier have different
# audiences. Keep graded answers out of the deployment checklist.
RESTORE_RELEASE = "R10.49.9"
RESTORE_RECORDS = {
    "standard": "13f6d963ce25c3c89d7b9614ff00a5b4d0bc12601248002ae2e42b2c39a973e9",
    "google": "d322696e21cd65d769dc31d353dfbd973ac5b98dcc624184889a035fc4c5fd88",
}


CLASSROOM_RELEASE = "R10.49.10"
CLASSROOM_RECORDS = {
    "standard": "01690e55191f0656203a0ec055bc2ee51e256cadd593b5085efed1af0af80f66",
    "google": "a5909b7eddf00856f79877794314c1f2e11b6183644e30f9c6e6b717d83650ea",
}


RECOVERY_RELEASE = "R10.49.11"
RECOVERY_RECORDS = {
    "standard": "baf78c971d232a2ad48d34399b6f40936e92f19f4540a1127dd53bf2d2083e1f",
    "google": "9db0785a0defaee5a5889857236ef6b999758689523f58b6449bb837f60a0cef",
}

DASHBOARD_RELEASE = "R10.49.13"
DASHBOARD_RECORDS = {
    "standard": "fab4d73b2158024dd86211d1cacd3b4fa423840e5bfdb0cb343f4fd04eecbe85",
    "google": "a1ed765effb0852af2e961b9d8e7d230e10c75c2044606bb7257649853e08291",
}

MAINTENANCE_RELEASE = "R10.49.18"
MAINTENANCE_RECORDS = {
    "standard": "23fe07d4fba348adebe51f8fade04740ced9ff8a98daa53d045722e39521093d",
    "google": "912884e8f54c9592d2d3d0f970f829c69dbe3cc2204fdc154fc77e7c6e7399b9",
}

GUIDED_RELEASE = "R10.49.17"
GUIDED_RECORDS = {
    "standard": "e14d9470a322a0073a1ae49530b0221aadc78b1884445e0a1f6f675aa272f319",
    "google": "04901fed719e9be0b79c6d82717e4823dc131ccdbf7011e8da1f1f347e6a836d",
}

FOLLOWUP_RELEASE = "R10.49.16"
FOLLOWUP_RECORDS = {
    "standard": "80d81ee243ca8e632f4d2ba8d92a9e4fe66386882768cae985b938619cfb4e96",
    "google": "168e880d44b79075b9d6de63daa99c4b9f824d0cba65c7b979d4c39e283f2fff",
}

BATCH_RELEASE = "R10.49.15"
BATCH_RECORDS = {
    "standard": "60c4037397b0903c0e65fbf83a7d66d880e63586e36076444d2f8bb00593f9d4",
    "google": "9b332fea843398a3cb547229bd4f95f67b15de86148af34bbb1757aa7209bdc8",
}

SEAT_RELEASE = "R10.49.14"
SEAT_RECORDS = {
    "standard": "6c2206a87b3302ec688e62b0f88b00d15d4882a554710375c7422e4d927a3779",
    "google": "cfc16f9e2903a9a6cfd792aa92fd5e72e59cdece397dbfd76e8911efb2e9a948",
}


def build_installation(baseline, candidate, output):
    """Bundle only fresh installations and their reviewed, synthetic 20-seat runs."""
    dest = kit.offline._new(output)
    if dest.name == f"Autograde-Python-Institution-{MAINTENANCE_RELEASE}.zip":
        release, records = MAINTENANCE_RELEASE, MAINTENANCE_RECORDS
        guide = "python-r1049-18.md"
    elif dest.name == f"Autograde-Python-Institution-{GUIDED_RELEASE}.zip":
        release, records = GUIDED_RELEASE, GUIDED_RECORDS
        guide = "python-r1049-17.md"
    elif dest.name == f"Autograde-Python-Institution-{FOLLOWUP_RELEASE}.zip":
        release, records = FOLLOWUP_RELEASE, FOLLOWUP_RECORDS
        guide = "python-r1049-16.md"
    elif dest.name == f"Autograde-Python-Institution-{BATCH_RELEASE}.zip":
        release, records = BATCH_RELEASE, BATCH_RECORDS
        guide = "python-r1049-15.md"
    elif dest.name == f"Autograde-Python-Institution-{SEAT_RELEASE}.zip":
        release, records = SEAT_RELEASE, SEAT_RECORDS
        guide = "python-r1049-14.md"
    elif dest.name == f"Autograde-Python-Institution-{DASHBOARD_RELEASE}.zip":
        release, records = DASHBOARD_RELEASE, DASHBOARD_RECORDS
        guide = "python-r1049-13.md"
    elif dest.name == f"Autograde-Python-Institution-{RECOVERY_RELEASE}.zip":
        release, records = RECOVERY_RELEASE, RECOVERY_RECORDS
        guide = "python-r1049-11.md"
    elif dest.name == f"Autograde-Python-Institution-{CLASSROOM_RELEASE}.zip":
        release, records = CLASSROOM_RELEASE, CLASSROOM_RECORDS
        guide = "python-r1049-10.md"
    elif dest.name == f"Autograde-Python-Institution-{RESTORE_RELEASE}.zip":
        release, records = RESTORE_RELEASE, RESTORE_RECORDS
        guide = "python-r1049-9.md"
    else:
        raise ValueError("기관 시험판의 파일명과 버전을 확인하세요.")
    if set(records) != {"standard", "google"}:
        raise ValueError("표준판과 Google 선택판의 실제 모의 수업 결과를 검토하세요.")
    # Reuse the verified CPU images without rebuilding the original server.
    # The older archive also carries its own historical offline utility.
    pin = ubuntu.RELEASES[RESTORE_RELEASE]
    previous = baseline / f"Autograde-Python-Institution-{RESTORE_RELEASE}.zip"
    with ZipFile(BytesIO(kit.read(previous, pin, 128))) as original:
        offline = ((kit.DOCS / "python-offline-r1049-18.md").read_text(encoding="utf-8")
                   if release == MAINTENANCE_RELEASE
                   else original.read("OFFLINE.md").decode().replace(RESTORE_RELEASE, release))
        utility = (original.read("prepare_offline_classroom.py") if release == RESTORE_RELEASE
                   else (kit.HERE / "prepare_offline_classroom.py").read_bytes())
    files = {
        "README.md": (kit.DOCS / guide).read_bytes(),
        "OFFLINE.md": offline.encode(),
        "prepare_offline_classroom.py": utility,
        **kit.graders(previous, pin),
    }
    if release in (DASHBOARD_RELEASE, SEAT_RELEASE, BATCH_RELEASE, FOLLOWUP_RELEASE, GUIDED_RELEASE, MAINTENANCE_RELEASE):
        files["prepare.py"] = (kit.HERE / "prepare_python_feedback_update.py").read_bytes()
    for edition in records:
        files.update(kit.reviewed_class(candidate / edition, edition, release=release, records=records))
    with TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / dest.name
        kit.pack(stage, files)
        digest = sha256(stage.read_bytes()).hexdigest()
        if release in ubuntu.RELEASES and digest != ubuntu.RELEASES[release]:
            raise ValueError("기관 ZIP과 Ubuntu 점검기의 검증값이 다릅니다.")
        os.link(stage, dest)
    return digest


def installation(args):
    previous, _, pin = BASELINE["institution"]
    with ZipFile(BytesIO(notices._read(args.baseline, "institution", BASE_RELEASE))) as archive:
        steps = archive.read("OFFLINE.md").decode().replace(BASE_RELEASE, RELEASE)
    files = {"README.md": (kit.DOCS / GUIDE).read_bytes(),
             "OFFLINE.md": steps.encode(),
             "prepare_offline_classroom.py": (kit.HERE / "prepare_offline_classroom.py").read_bytes()}
    files.update(kit.graders(args.baseline / previous, pin))
    for edition in RECORDS:
        files.update(kit.reviewed_class(args.candidate / edition, edition, release=RELEASE, records=RECORDS))
    return files


def demonstration(screens, teaching, public, server):
    record = kit.read(screens / "lesson.json", LESSON)
    report = json.loads(record)
    if (not report["synthetic"] or report["production_approved"]
            or not all(report[key] for key in ("published_with_browser", "early_access_denied",
                                                "submitted_offline_file", "exact_file_resumed",
                                                "teacher_saw_submission", "gradebook_source_checked"))
            or report["scores"] != [70, 100] or report["previous_best"] != 70):
        raise ValueError("모의 과제 공개, 제출, 수정과 정산 결과를 확인하세요.")
    contents = {"START.html": (kit.HERE / "faculty_tryout/python-opening.html").read_bytes(),
                "README.md": server["README.md"], "evidence/lesson.json": record,
                kit.PRACTICE: public}
    with ZipFile(BytesIO(teaching)) as archive:
        for name in archive.namelist():
            if name.startswith(("practice/", "authoring/", "instructor-only/")):
                contents[name] = archive.read(name)
    with ZipFile(BytesIO(public)) as student:
        if student.namelist() != [kit.LAB] or student.read(kit.LAB) != contents["practice/" + kit.LAB]:
            raise ValueError("학생용 실습 파일과 시연본이 다릅니다.")
    if sha256(contents["instructor-only/Autograde-Instructor-Python.zip"]).hexdigest() != report["author_zip_sha256"]:
        raise ValueError("시연에 사용한 교수자 과제 원본이 다릅니다.")
    for name, pin in report["screens"].items():
        contents["evidence/" + name] = kit.read(screens / name, pin)
    contents.update({"evidence/" + key: data for key, data in server.items() if "/classroom-20." in key})
    return contents


def build(args):
    target = kit.offline._new(args.output)
    public = kit.read(args.baseline / kit.PRACTICE, kit.PUBLIC, 8)
    teaching = notices._read(args.baseline, "teaching", BASE_RELEASE)
    server = installation(args)
    demo = demonstration(args.screens, teaching, public, server)
    with TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "handoff"
        stage.mkdir(mode=0o700)
        kit.pack(stage / SERVER, server)
        kit.pack(stage / DEMO, demo)
        # The host checker is distributed next to the installer, never inside
        # the ZIP whose digest it embeds. Keep both out of the professor ZIP.
        bundle = {**demo, "Autograde-Ubuntu.pyz": ubuntu.archive(RELEASE),
                  "UBUNTU.md": (kit.DOCS / GUIDE.replace("python-r", "python-ubuntu-")).read_bytes()}
        if sha256(bundle["Autograde-Ubuntu.pyz"]).hexdigest().encode() not in bundle["UBUNTU.md"]:
            raise ValueError("Ubuntu 점검기의 검증값을 확인하세요.")
        for name, data in bundle.items():
            path = stage / name
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.write_bytes(data)
        for role in ("teaching", "student", "institution"):
            notices._read(stage, role, RELEASE)
        if sha256((stage / SERVER).read_bytes()).hexdigest() != ubuntu.RELEASES[RELEASE]:
            raise ValueError("기관 ZIP과 Ubuntu 점검기의 검증값이 다릅니다.")
        bundle.update({name: (stage / name).read_bytes() for name in (SERVER, DEMO)})
        (stage / "SHA256SUMS").write_bytes(kit.checksums(bundle))
        stage.rename(kit.offline._new(target))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for field in ("baseline", "candidate", "output"):
        parser.add_argument("--" + field, type=Path, required=True)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--screens", type=Path, help="Create the legacy R10.49.7 demonstration and installation")
    modes.add_argument("--installation-only", action="store_true", help="Build a reviewed server ZIP through R10.49.18 using the R10.49.9 baseline")
    args = parser.parse_args()
    if args.installation_only:
        print(build_installation(args.baseline, args.candidate, args.output), args.output.name)
    else:
        build(args)
