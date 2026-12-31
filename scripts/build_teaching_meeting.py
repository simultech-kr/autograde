"""Prepare the offline faculty meeting from the reviewed .41 teaching archive only."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

NAME = "Autograde-Python-Teaching-Demo"
ISSUED = "c80ded97a6440232efbc910942173af130c29601fe7307473be2c6f2ce2b4319"
FILES = {"START.html", "scores.html", "score-input.xlsx", "classroom.html",
         "workshop.html", "practice.html", "results.html", "SHA256SUMS"}

# The meeting is a set of independent examples. The Mac basic lesson is the
# only one with the pair of students in the workbook. Never send a score.
GUIDE = """<div class="mode">
      <label for="lesson">시연 환경 선택</label>
      <select id="lesson">
        <option value="offline">오프라인 시연</option>
        <option value="basic">Mac 1.10 · 기본 수업</option>
        <option value="sections">Mac 1.10 · 분반 수업</option>
        <option value="institution">기관 평가판 R10.49.42</option>
      </select>
    </div>
    <div id="guide" role="status">
      <p data-lesson="offline">‘공개 후 비교하기’를 눌러 보세요. 별도 모의 수업의 예시입니다. 앞서 실행한 코드와 점수는 옮겨지지 않습니다.</p>
      <p data-lesson="basic" hidden>분반 수업을 종료한 뒤 <b>수업 점검 → 수업 시작</b>을 누르세요. 학생 A와 B가 있는 기본 수업에서 아래 엑셀의 중간고사와 출석만 선택하세요. 교수자 메모는 제외합니다.</p>
      <p data-lesson="sections" hidden><b>분반 점검 → 분반 수업 시작</b>에서 실습생 990004의 제출 두 건을 비교합니다. 두 학생의 엑셀을 쓰려면 분반 수업을 끝내고 기본 수업을 여세요.</p>
      <p data-lesson="institution" hidden>시험 분반의 990003 한 명으로 제출과 재제출을 확인하세요. 설치 자료의 START.html에서 ‘첫 수업 진행’을 따르세요. Mac용 엑셀은 사용하지 마세요.</p>
    </div>
    <div class="actions" id="guide-actions">
      <a class="primary" id="scores" href="scores.html" target="_blank" rel="noopener">기본 수업 성적표 보기 <span aria-hidden="true">↗</span></a>
      <a href="score-input.xlsx" download="Autograde-Python-990001-990002.xlsx" id="excel" hidden>두 학생 엑셀 받기</a>
    </div>"""
GUIDE_JS = """
function showLesson() {
  const lesson = byId('lesson').value;
  for (const row of byId('guide').children) row.hidden = row.dataset.lesson !== lesson;
  byId('excel').hidden = lesson !== 'basic';
  byId('scores').hidden = !['offline', 'basic'].includes(lesson);
  byId('guide-actions').hidden = byId('scores').hidden;
}
byId('lesson').addEventListener('change', showLesson);
window.addEventListener('pageshow', showLesson);
showLesson();
"""
GUIDE_CSS = """
.mode{display:flex;align-items:center;flex-wrap:wrap;gap:10px;margin:17px 0 9px}
.mode label{font-size:14px;color:var(--ink)}
.mode select{margin:0;max-width:100%;min-width:0;padding-inline:9px;font-size:15px}
#guide-actions{margin-bottom:0}
#guide p{font-size:15px;line-height:1.65}
#guide b,#panel-workshop p b{color:var(--ink)}
#panel-scores aside{align-self:center}
@media(max-width:650px){.mode{display:grid;gap:4px}.mode select{width:100%}}
"""


def _replace(text: str, old: str, new: str) -> str:
    if not old or text.count(old) != 1:
        raise ValueError("시연 자료의 교체 위치를 확인하세요.")
    return text.replace(old, new)


def _digest(page: str, tag: str) -> str:
    block = page.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0]
    return "sha256-" + b64encode(sha256(block.encode()).digest()).decode()


def landing(source: bytes) -> bytes:
    page = original = source.decode()
    start = page.index('<div class="actions">', page.index('<section id="panel-scores"'))
    end = page.index("\n  </article>", start)
    page = _replace(page, page[start:end], GUIDE)
    for old, new in (
        ("장면을 골라 직접 실행해 보세요. 시연 파일은 인터넷에 연결하지 않고 사용할 수 있습니다.",
         "데스크톱 Chrome에서 인터넷 없이 시작하세요. 각 장면은 독립된 예시입니다. 새 탭을 닫으면 이 화면으로 돌아옵니다."),
        ("교수자 · 조건문과 반복문", "2분 시연 · 조건문과 반복문"),
        ("비교 연산자를 바꿔 결과를 예측해 보세요. 이어서 실습을 열면 예시 오답을 Python으로 실행하고, 한 줄을 고쳐 60점에서 100점으로 올릴 수 있습니다.",
         "두 조건을 비교한 뒤 실습을 여세요. <b>예시 오답 → 채점 실행</b>에서 60점을 확인하세요. "
         "비교 연산자를 한 글자 고쳐 다시 실행하면 100점입니다."),
        ("Python 과제 만들기 <span", "Python 실습 열기 <span"),
        ("새 탭에서 기준 점수나 반영 개수를 바꾸면 문제와 테스트가 함께 바뀝니다. ‘수업용 파일 받기’에서 교수자용 ZIP과 학생용 자료를 따로 받으세요.",
         "다른 과제를 만들려면 기준 점수나 반영 개수를 바꾸세요. ‘수업용 파일 받기’에서 교수자용 ZIP과 학생 연습 파일을 따로 받을 수 있습니다."),
        ("학생 관점 · 자전거 대여료 실습", "학생 관점 · 별도 연습 문제"),
        ("교수자 · 성적표 검토", "교수자 · 두 학생의 성적표 예시"),
        ("접수번호를 받은 뒤<br>다시 제출해야 할까요?", "학생 20명이 동시에 제출하면<br>언제 점수를 볼 수 있나요?"),
        ("</style>", GUIDE_CSS + "</style>"),
        ("</script>", GUIDE_JS + "</script>"),
    ):
        page = _replace(page, old, new)
    for tag in ("style", "script"):
        page = _replace(page, _digest(original, tag), _digest(page, tag))
    return page.encode()


def score_guide(source: bytes) -> bytes:
    page = source.decode()
    for old, new in (
        ("교수자 시연 &nbsp; 1.7</span>", 'Mac 1.10 기본 수업</span>'
         '<a href="START.html#class-scores">성적 공개 시연으로</a>'),
        ("</style>", "header{flex-wrap:wrap;gap:6px 14px}a{max-width:100%}\n</style>"),
        ("Mac 앱에서 수업을 시작하고 교수자 창에서",
         "Mac 앱에서 분반 수업을 종료하세요. <b>수업 점검 → 수업 시작</b>으로 기본 수업을 연 뒤 교수자 창에서"),
        ("모의 학생 성적표 받기 (.xlsx)", "기본 수업용 엑셀 받기 (.xlsx)"),
        ("시연 분반 전용입니다. 교수자 메모는 선택하지 마세요.",
         "학생 A(990001)와 B(990002)의 기본 수업 전용입니다. 교수자 메모는 선택하지 마세요. "
         "분반 수업(990004)과 기관 평가판의 시험 분반(990003)에는 올리지 마세요."),
    ):
        page = _replace(page, old, new)
    return page.encode()


def _sums(items: dict[str, bytes]) -> bytes:
    return "".join(f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(items.items())).encode()


def materials(issued: Path) -> dict[str, bytes]:
    with os.fdopen(os.open(issued, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > 32 << 20:
            raise ValueError("원본 교수자 시연 ZIP을 확인하세요.")
        raw = stream.read((32 << 20) + 1)
    if sha256(raw).hexdigest() != ISSUED:
        raise ValueError("검증한 R10.49.41 교수자 시연 ZIP이 필요합니다.")
    with ZipFile(BytesIO(raw)) as archive:
        if sorted(archive.namelist()) != sorted(f"{NAME}/{name}" for name in FILES):
            raise ValueError("시연 원본 목록을 확인하세요.")
        items = {name: archive.read(f"{NAME}/{name}") for name in FILES - {"SHA256SUMS"}}
        if _sums(items) != archive.read(f"{NAME}/SHA256SUMS"):
            raise ValueError("시연 원본 파일을 확인하세요.")
    items["START.html"] = landing(items["START.html"])
    items["scores.html"] = score_guide(items["scores.html"])
    if b64encode(items["score-input.xlsx"]) not in items["scores.html"]:
        raise ValueError("성적표 예제가 일치하지 않습니다.")
    items["SHA256SUMS"] = _sums(items)
    return items


def build(issued: Path, output: Path) -> str:
    if output.exists() or output.is_symlink():
        raise FileExistsError("새 출력 폴더를 지정하세요.")
    items = materials(issued)
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp)
        folder = stage / NAME
        folder.mkdir(mode=0o700)
        archive = stage / (NAME + ".zip")
        with ZipFile(archive, "x") as zipped:
            for name, data in sorted(items.items()):
                path = folder / name
                path.write_bytes(data)
                path.chmod(0o600)
                info = ZipInfo(f"{NAME}/{name}")
                info.create_system = 3
                info.external_attr = 0o100600 << 16
                info.compress_type = ZIP_DEFLATED
                zipped.writestr(info, data)
        archive.chmod(0o600)
        with ZipFile(archive) as zipped:
            if any(zipped.read(f"{NAME}/{name}") != data for name, data in items.items()):
                raise ValueError("생성한 ZIP의 내용이 다릅니다.")
        receipt = _sums({archive.name: archive.read_bytes()})
        (stage / (archive.name + ".sha256")).write_bytes(receipt)
        output.mkdir(mode=0o700)
        for path in list(stage.iterdir()):
            path.rename(output / path.name)
    return receipt.decode().split()[0]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--issued", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(build(args.issued, args.output))


if __name__ == "__main__":
    os.umask(0o077)
    main()
