"""Build an offline instructor demo with the reviewed original or score-aware editor."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_faculty_start as hub
from scripts import build_python_rehearsal as rehearsal
from scripts import faculty_pack_notices as notices
from scripts.build_cohort_portable import _manifest, _read, _replace, packet


HOME = Path(__file__).with_name("faculty_tryout")
PRACTICE_PIN = "6dfa100d727935bdb586d35d0a694fb5cfcc0f2e297f499eeb2633cf5daa5e5b"
TEXT = """Autograde · Python 교수자 체험판 R10.49.25

교수자 전용입니다. 정답과 비공개 테스트가 들어 있습니다.
1. ZIP의 압축을 모두 풀고 파일 이름과 폴더 구조를 유지하세요.
2. 데스크톱 Chrome에서 START.html을 여세요. 인터넷과 Python 설치 없이 실습할 수 있습니다.
3. ‘모의 제출 시작’을 누르고 처음 코드로 제출한 뒤 한 줄을 수정해 다시 제출합니다.
4. 새 창을 열 수 없으면 같은 폴더의 practice.html을 직접 여세요.
   출제는 MAKE-LESSON.html, 서버에서 촬영한 점수 비교는 scores.html에 있습니다.

학생과 공유할 파일은 bicycle-120/student/Autograde-Python-Lab.zip 하나뿐입니다.
공유 전에 START.html에서 실제로 전달할 파일을 대조하세요.
교수자용 편집기와 실습 HTML, 이 폴더, 전체 ZIP은 학생에게 보내지 마세요.
이 PC에서 직접 만든 연습 과제는 편집기의 배포 전 파일 확인을 사용하세요.
실제 학생 코드와 개인정보를 입력하지 마세요. 직접 만든 코드는 신뢰할 수 있는 것만 실행하세요.
탭을 닫으면 모의 이력은 사라집니다. 다운로드한 파일은 PC에 남습니다.
실수업에서는 기관 포털의 채점 검증과 공개 설정을 별도로 완료하세요.

이 파일은 기관 내부 검토용입니다. 발행자 서명과 외부 재배포 검토는 완료 전입니다.
실행 환경 고지와 구성 목록은 Browser-Notices.zip, 파일별 지문은 SHA256SUMS에 있습니다.
"""


def _landing(pages, *, review_points=False):
    raw = (HOME / "faculty-pack.html").read_text(encoding="utf-8")
    if review_points:
        raw = _replace(raw, notices.RELEASE, notices.POINTS_RELEASE)
        raw = _replace(raw, "위의 120점 과제를 수정하려면 아래 교수자용 ZIP을 편집기에서 여세요.",
                       "120점 과제는 아래 교수자 전용 ZIP을 편집기에서 여세요. "
                       "배점을 변경한 뒤 기존 총점과 다르면 ‘설명 수정’을 누르거나 직접 고치세요.")
    for key, page in (("student", notices.STUDENT), ("instructor", notices.INSTRUCTOR)):
        raw = _replace(raw, f"@@{key}_sha@@", sha256(pages[page]).hexdigest())
        raw = _replace(raw, f"@@{key}_size@@", str(len(pages[page])))
    for tag in ("style", "script"):
        block, = re.findall(fr"<{tag}>(.*?)</{tag}>", raw, re.S)
        digest = b64encode(sha256(block.encode()).digest()).decode("ascii")
        raw = _replace(raw, f"@@{tag}@@", "sha256-" + digest)
    if "@@" in raw or {v.split("#", 1)[0] for v in re.findall(r'href="([^"]+)"', raw) if not v.startswith("#")} != set(pages):
        raise ValueError("교수자 체험 화면의 링크와 파일 구성을 확인하세요.")
    return raw.encode()


def _inputs(folder):
    # Never recursively include the working tree, a live server, course data or private files.
    raw = _read(folder / hub.PORTABLE, 20 << 20, hub.PORTABLE_SHA)
    with ZipFile(BytesIO(raw)) as old:
        photos = {name: old.read(name) for name in ("opening.html", "walkthrough.html", "feedback.html")}
    photos["walkthrough.html"] = _replace(
        photos["walkthrough.html"].decode(), 'href="practice.html"', 'href="practice.html#standard"').encode()
    files = {"scores.html": hub.LINKS["scores"], notices.EDITOR: hub.LINKS["editor"],
             notices.INSTRUCTOR: notices.INSTRUCTOR, notices.STUDENT: notices.STUDENT}
    return {**photos, **{name: _read(folder / rel, 20 << 20, hub.LESSON[rel]) for name, rel in files.items()}}


def assemble(folder, *, points_editor=None):
    pages = _inputs(Path(folder))
    review_points = points_editor is not None
    if review_points:
        pages[notices.EDITOR] = _read(points_editor.absolute(), 20 << 20, notices.POINTS_EDITOR)
    teacher = pages[notices.INSTRUCTOR]
    with ZipFile(BytesIO(teacher)) as archive:
        document = json.loads(archive.read("document.json"))
    pages[notices.PRACTICE] = rehearsal.render(pages[notices.EDITOR], teacher, featured=document)
    if sha256(pages[notices.PRACTICE]).hexdigest() != PRACTICE_PIN:
        raise ValueError("검토한 모의 제출 화면과 다릅니다.")
    pages["Browser-Notices.zip"] = notices.review(pages, review_points=True) if review_points else notices.review(pages)
    start = _landing(pages, review_points=review_points)
    guide = _replace(TEXT, notices.RELEASE, notices.POINTS_RELEASE) if review_points else TEXT
    pages = {"START.html": start, "00-START-HERE.txt": guide.replace("\n", "\r\n").encode("utf-8-sig"), **pages}
    pages["SHA256SUMS"] = _manifest(pages)
    return packet(pages)


def build(folder, output, *, check=False, points_editor=None):
    target = Path(os.path.abspath(output))
    name = notices.POINTS_DISTRIBUTION if points_editor is not None else notices.DISTRIBUTION
    if target.name != name or target.parent.resolve(strict=True) != target.parent:
        raise ValueError("실제 폴더와 파일 이름을 확인하세요. " + name)
    data = assemble(folder, points_editor=points_editor)
    digest = sha256(data).hexdigest()
    if check:
        _read(target, 32 << 20, digest)
    else:
        with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
            stream.write(data)
    return digest


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--points-editor", type=Path, help="R10.49.27 배점 안내 검사를 지원하는 검토된 MAKE-LESSON.html")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        print(build(args.folder, args.output, check=args.check, points_editor=args.points_editor))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
