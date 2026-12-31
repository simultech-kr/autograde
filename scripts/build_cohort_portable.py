"""Assemble the faculty-only R10.49.24 offline walkthrough from two reviewed inputs."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.build_python_teaching_4920 import packet


BASE = "5538222d985bb7e422e2d55af7ec14f95a85c1fbf550fb9aecbd30ac342dde41"
FEEDBACK = "fc753b52223ca6c4ce974ae3b57ebdb160eb6983301370c7173604addd8e116f"
NAME = "Autograde-Python-Portable-R10.49.24.zip"
START = "START.html"
README = "00-START-HERE.txt"
SUMS = "SHA256SUMS"
GUIDE = "feedback.html"
CARD = """    <section class="author" aria-labelledby="feedback-title">
      <div>
        <h2 id="feedback-title">힌트를 받은 두 학생은 어떻게 달라졌을까요?</h2>
        <p>테스트를 통과한 학생과 다시 도울 학생을 구분합니다. 다음 수업에 다시 로그인해
        같은 두 학생의 답안을 찾는 과정까지 모의 수업 사진과 해설로 확인하세요.</p>
      </div>
      <a href="feedback.html" target="_blank" rel="noopener">피드백 이후 변화 · 사진 7장 (새 탭) →</a>
    </section>
"""


def _read(path, limit, expected):
    path = Path(os.path.abspath(path))
    if (not path.is_file() or path.resolve() != path or path.stat().st_size > limit
            or path.stat().st_nlink != 1):
        raise ValueError(f"검증된 일반 파일을 확인하세요. {path.name}")
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"검증된 파일과 일치하지 않습니다. {path.name}")
    return data


def _manifest(pages):
    return "".join(f"{sha256(data).hexdigest()}  {name}\n"
                   for name, data in sorted(pages.items())).encode()


def _replace(text, marker, updated):
    if text.count(marker) != 1:
        raise ValueError("기존 교수자 안내의 구성을 확인하세요.")
    return text.replace(marker, updated)


def assemble(base, feedback):
    raw = _read(base, 20 << 20, BASE)
    guide = _read(feedback, 2 << 20, FEEDBACK)
    with ZipFile(BytesIO(raw)) as archive:
        pages = {name: archive.read(name) for name in archive.namelist()}
    if pages.pop(SUMS) != _manifest(pages) or GUIDE in pages:
        raise ValueError("기존 시연 자료의 파일 목록을 확인하세요.")

    marker = '    <section aria-labelledby="tour-title">'
    pages[START] = _replace(pages[START].decode(), marker, CARD + marker).encode()
    readme = _replace(pages[README].decode(), "R10.49.22-r2", "R10.49.24")
    pages[README] = _replace(readme, "수업 운영을 보여 줄 때", (
        "수업 운영을 보여 줄 때\r\n"
        "‘피드백 이후 변화’에서 두 학생의 재제출과 코드 비교를 사진 7장으로 확인하세요.\r\n"
        "마지막 장면은 개인 교수자가 다시 로그인해 같은 명단을 찾는 방법입니다.\r\n"
        "사진 아래 ‘해설 보기’를 펼치세요. 이 파일에서는 실시간 계정이나 성적을 관리하지 않습니다."
    )).encode()
    pages[GUIDE] = guide
    pages[SUMS] = _manifest(pages)
    return packet(pages)


def build(base, feedback, output, *, check=False):
    target = Path(os.path.abspath(output))
    if target.name != NAME or target.parent.resolve(strict=True) != target.parent:
        raise ValueError(f"출력 폴더와 파일명을 확인하세요. {NAME}")
    data = assemble(base, feedback)
    digest = sha256(data).hexdigest()
    if check:
        _read(target, 24 << 20, digest)
    else:
        with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
            stream.write(data)
    return digest


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--feedback", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="Compare the ZIP without writing any files")
    args = parser.parse_args()
    try:
        result = build(args.base, args.feedback, args.output, check=args.check)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f"{result}  {NAME}")
