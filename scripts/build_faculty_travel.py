"""Create or recheck the instructor-only offline presenter ZIP from R10.49.17."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from scripts import build_faculty_launch as launch
    from scripts import build_feedback_receipt as archives
    from scripts import institution_feedback_release as delivery
    from scripts import prepare_offline_classroom as offline
    from scripts.build_python_handoff import checksums
finally:
    sys.path.pop(0)


RELEASE = "R10.49.17"
WORKSHOP = "faculty/workshop.html"
GALLERY = "faculty/feedback.html"
STUDENT = "faculty/student/Autograde-Student-Bicycle.zip"
GUIDE = f"""# Autograde · Python 수업 시연 {RELEASE}

**교수자 전용입니다.** 수업 체험에는 정답과 비공개 테스트가 있습니다.
학생에게는 `{STUDENT}` 하나만 따로 전달하세요.

1. 전달받은 ZIP의 SHA-256을 다른 신뢰할 수 있는 경로로 받은 값과 대조하세요.
2. 새 폴더에 압축을 모두 풀고 **START.html**을 Chrome으로 여세요. 파일 위치를 그대로 유지하세요.
3. **3분 수업 체험 열기**에서 가상 학생에게 힌트를 보내고 재제출 전후를 비교하세요.
   설치나 인터넷 연결이 필요 없습니다. 실제 학생 정보나 수업 답안을 입력하지 마세요.
4. 첫 화면의 **수업 화면 9장 보기**에서 서버로 진행한 모의 수업을 확인하세요.
5. **교수자 직접 실습 기록**은 선택 사항입니다. 한 항목부터 CSV로 저장할 수 있습니다. 빈 항목은 ‘미시도’로 표시됩니다.
   저장한 파일은 PC에 남습니다. 공용 PC에서는 필요한 파일을 가져간 뒤 시연 폴더와 다운로드를 정리하세요.

체험 탭을 닫으면 모의 수업 기록이 사라집니다. 실제 성적은 수업 포털에서 공식 제출한 뒤 확인하세요.
실행 환경 고지는 수업 체험 하단의 **Python 실행 환경과 고지**에서 열 수 있습니다.
SHA256SUMS는 압축을 푼 파일을 대조하는 용도입니다. 이 묶음에는 발행자 서명이 없습니다.
""".encode("utf-8")


def _path(path):
    absolute = Path(os.path.abspath(path))
    if Path(path).resolve() != absolute:
        raise ValueError("연결 경로를 제외한 실제 경로를 지정하세요.")
    return absolute


def build(handoff, *, output=None, check=None):
    if (output is None) == (check is None):
        raise ValueError("새 ZIP 또는 검사할 ZIP 중 하나를 지정하세요.")
    root = _path(handoff)
    target = _path(check if check is not None else output)
    if target.suffix.lower() != ".zip" or target.is_relative_to(root):
        raise ValueError("배포 원본 폴더 밖의 ZIP 경로를 지정하세요.")
    if launch.RELEASE != RELEASE:
        raise ValueError("시연 화면과 수업 자료의 버전이 다릅니다.")

    # Check the entire handoff, then re-check each selected payload at read time.
    # Never copy a directory, the institutional start page, or instructor bundles.
    entries, _ = delivery.verify(root, release=RELEASE)
    files = {"START.html": launch.render(portable=True), "README.md": GUIDE}
    for name in (WORKSHOP, GALLERY, STUDENT):
        files[name] = delivery.source(root, entries, name)
    files["SHA256SUMS"] = checksums(files)

    # Byte-compare existing archives without extracting an untrusted ZIP.
    result = archives._publish_zip(target, lambda archive: archives._write_archive(archive, files),
                                   existing=check is not None)
    return dict(result, release=RELEASE, files=len(files), audience="instructor", signed=False,
                production_approved=False, student_file=STUDENT, student_sha256=entries[STUDENT])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--handoff", type=Path, required=True, help="R10.49.17 기관 전달 원본 폴더")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path, help="새 교수자용 시연 ZIP")
    mode.add_argument("--check", type=Path, help="기존 교수자용 시연 ZIP 대조")
    try:
        print(json.dumps(build(**vars(parser.parse_args())), sort_keys=True))
    except (ValueError, OSError, offline.Stop) as exc:
        parser.error(str(exc))
