"""Carry forward the R10.49.17 faculty workshop alongside the R10.49.18 assignment review."""
import argparse
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
try:
    from scripts import build_faculty_travel as travel
    from scripts import prepare_offline_classroom as offline
    from scripts.build_python_handoff import checksums
finally:
    sys.path.pop(0)

RELEASE = "R10.49.18"
ORIGINAL = "84a580d46b4e998f680481549600921d8572e28e07f25e679708c064835208be"
STUDENT_SHA = "4614e32c2702bf38966547076e7cb3868ea5f72842f974c4762d1bbfbb2a8693"
SCREENS = {
    "all-passed-1280.png": "37b30eff87e9ada30aa51853c0b333f60a614f175004fb865247d33b3b6dc77a",
    "all-passed-375.png": "f418dd045fcdd0580c3352284c9adbde283fc7fd29ea525434516ea6a7589235",
    "expectation-1280.png": "63b38488a8eb4c54f076754740fedffc446b75ec128a3b561e37dc7d0f9c43e4",
    "expectation-375.png": "1d6eb165e3dc22111664bda3458267ea8a009a94cd8bc505a4f8d909c06d9fd2",
    "verified-cases-1280.png": "59048f0f6880ab1b46635f8b051fc5e170a9a054d1bc75151f51ec7a03989587",
    "verified-cases-375.png": "604dadfff4b5bad46a244d13ba245abfe290a91f79b052611ad6efbaa377b73b",
}
STEPS = (
    ("all-passed", "오답이 기본 덧셈을 통과했습니다. 테스트 추가와 채점 코드 확인이 표시됩니다."),
    ("expectation", "기본 덧셈 60점, 부호 확인 0점입니다. 오답 기대 점수 수정이 표시됩니다."),
    ("verified-cases", "정답은 2개 모두 통과, 오답은 비공개 2번만 실패했습니다."),
)
GUIDE = f"""# Python 수업 시연 · Autograde {RELEASE}

교수자 전용입니다. 예시 답안과 비공개 채점 항목이 포함되어 있습니다.
전체 ZIP의 SHA-256을 별도 경로로 받은 값과 대조한 뒤 새 폴더에 모두 풀고 Chrome에서 **START.html**을 여세요.

1. **과제 검증 예시**에서 두 정수의 합 과제를 살펴봅니다. 오답이 만점을 받는 이유를 찾고
   테스트 추가, 부분 점수 수정, 검증 통과 순으로 진행하세요. PC·모바일 캡처는 R10.49.18입니다.
   이미지 안의 버튼은 설명용입니다. **시연 첫 화면**으로 돌아가세요.
2. **3분 수업 체험 열기**는 자전거 대여료 과제입니다. 수업 화면 9장과 체험은 R10.49.17 자료입니다.
   가상 학생에게 힌트를 보내고 재제출 후 코드 변화를 확인하세요. 탭을 닫으면 체험이 초기화됩니다.
3. 자전거 대여료 체험의 관찰 기록은 첫 화면에서 선택해 CSV로 저장할 수 있습니다.
   선택하지 않은 항목은 ‘미시도’로 표시됩니다. 직접 저장한 파일은 PC에 남습니다.
4. 학생에게는 **{travel.STUDENT}** 파일 하나만 전달하세요. R10.49.17과 같은 연습 파일입니다.

인터넷이나 서버 설치 없이 열 수 있습니다. 실제 학번이나 답안을 입력하지 마세요.
오프라인 체험은 수업 과제를 발행하지 않으며 실제 제출이나 공식 채점도 수행하지 않습니다.
Python 실행 환경 고지는 수업 체험 하단에 있습니다. 이 ZIP은 서명되지 않은 시연 자료입니다.
""".encode()


def _image(raw, index, device, text):
    data = b64encode(raw).decode()
    return (f'<img hidden data-device="{device}" data-step="{index}" alt="{text}" '
            f'src="data:image/png;base64,{data}">')


def _render(start, folder):
    shots = []
    for index, (key, text) in enumerate(STEPS):
        for device, width in (("pc", "1280"), ("phone", "375")):
            name = f"{key}-{width}.png"
            raw = offline.local(folder / name, 1 << 20)
            if sha256(raw).hexdigest() != SCREENS[name]:
                raise ValueError(f"검증 화면의 원본과 일치하지 않습니다. {name}")
            shots.append(_image(raw, index, device, text))
    # The base page was authenticated before opening the archive. Keep its
    # keyboard controls, observation form and local-only export behavior.
    source = HERE / "faculty_tryout"
    page = (source / "validation.html").read_text("utf-8")
    parts = dict(header=start[start.index("<header>"):start.index("</header>")+9],
                 panels=start[start.index('<details id="guide">'):start.index("</main>")],
                 screens="\n".join(shots))
    for kind, tag in (("css", "style"), ("js", "script")):
        base = start.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
        parts[kind] = base + "\n" + (source / ("validation." + kind)).read_text("utf-8")
        parts[kind + "_pin"] = "sha256-" + b64encode(sha256(parts[kind].encode()).digest()).decode()
    for key, value in parts.items():
        page = page.replace("@@" + key + "@@", value)
    if "@@" in page:
        raise ValueError("시연 화면 템플릿을 확인하세요.")
    return page.encode()


def collect(previous, screens):
    raw = offline.local(travel._path(previous), 32 << 20)
    if sha256(raw).hexdigest() != ORIGINAL:
        raise ValueError("R10.49.17 교수자 시연 ZIP 원본을 확인하세요.")
    with ZipFile(BytesIO(raw)) as archive:
        files = {"START.html": _render(archive.read("START.html").decode(), travel._path(screens)),
                 "README.md": GUIDE}
        for name in (travel.WORKSHOP, travel.GALLERY, travel.STUDENT):
            files[name] = archive.read(name)
    if sha256(files[travel.STUDENT]).hexdigest() != STUDENT_SHA:
        raise ValueError("학생용 ZIP이 변경되었습니다.")
    files["SHA256SUMS"] = checksums(files)
    return files


def build(previous, screens, *, output=None, check=None):
    if (output is None) == (check is None):
        raise ValueError("출력 또는 대조할 파일을 지정하세요.")
    target = travel._path(output or check)
    if target.suffix.lower() != ".zip" or target.is_relative_to(travel._path(screens)):
        raise ValueError("캡처 원본 폴더 밖의 ZIP 경로를 지정하세요.")
    files = collect(previous, screens)
    archive = travel.archives
    result = archive._publish_zip(target, lambda z: archive._write_archive(z, files), existing=check is not None)
    return dict(result, release=RELEASE, files=len(files), workshop_release="R10.49.17",
                audience="instructor", signed=False, production_approved=False,
                student_file=travel.STUDENT, student_sha256=STUDENT_SHA)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--previous", type=Path, required=True)
    parser.add_argument("--screens", type=Path, required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=Path)
    group.add_argument("--check", type=Path)
    try:
        print(json.dumps(build(**vars(parser.parse_args())), sort_keys=True))
    except (ValueError, OSError, offline.Stop) as exc:
        parser.error(str(exc))
