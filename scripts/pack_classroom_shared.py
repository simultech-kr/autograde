"""Assemble a reproducible R10.49.42 new-install kit from the two reviewed servers."""
import argparse
from hashlib import sha256
import html
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import pack_python_classroom as previous
from scripts.python_source_4942 import ARCHIVES


NAME = "Autograde-Python-Setup-R10.49.42"
SCRIPTS = ROOT / "scripts"
PINS = {
    "CHECK.json": "41850a2768767010c0e91bc474b7cd0104b8e5165aa9a30caba632405e9c0621",
    "README.md": "154928750a46e245527fe0379e4084162fe868cec5e7dd8318c5ea68413ee4a8",
    **{f"server/{key}.tar.gz": pin for key, (_, pin) in ARCHIVES.items()},
}
RECOVERY = {
    "python_source_4942.py": "08506c1a4ebff29506f9cc0aa78327ef150c1fa0dac81a1e3e7c499d7b9af739",
    **previous.RECOVERY,
}
GUIDE = "72ddf2151b1f5fe7c82aaf29cd160ea94d963f44b2bd4959d01fe7a9c8dd784a"
PREPARE = "20b8e46c302ebb0e24dbc59429c540e906fd6cd6e6e2049aed51d60a0d3f29b8"
TEMPLATE = "2930df399a31ddd4a7ef2a429eeb00f065fe6e70e5954f02bb8e800ca6121f3c"
TOUR = "294d6b7735398a1b88e72f5e42358e67bd4442297d44e0ec3624a1d2dccebe01"
LAB = "c82d558b423770e55b1c6e97647b85db338ba0a6acd3c18fd6e5c964b059e308"
SLIDE = "d53bfa9ab737329790f79962300ea256037b3464620130d7254b7c3d22bc06cf"


def replace(page, old, new):
    if page.count(old) != 1:
        raise ValueError("Review the handoff template before assembling")
    return page.replace(old, new)


def walkthrough():
    old = previous.tour.document()
    if sha256(old.encode()).hexdigest() != TOUR:
        raise ValueError("Unexpected classroom recording")
    # Keep the five authentic captures. Never imply the old performance trial
    # was a measurement on the new server or on the recipient's own equipment.
    first, last = old.split('<article data-title="수업 규모">')
    _, end = last.split("</article>")
    slide = previous.pin(SCRIPTS / "classroom_shared_slide_4942.html", SLIDE).decode()
    page = replace(first + slide + end, "교수자용 시연 · 합성 계정", "화면 기록 1–5 · R10.49.41 자료")
    page = replace(page, "개발판 화면 기록 · 실제 수업 정보는 저장하거나 전송하지 않습니다.",
                   '<a href="START.html#lab">저장 대기 안내로 돌아가기</a>')
    return replace(page, "</style>", """
header{flex-wrap:wrap}.note a{color:var(--blue);text-underline-offset:4px}
.choices td{text-align:left}.choices th:first-child{width:31%}
@media(max-width:540px){.choices{table-layout:fixed}.choices th:first-child{width:35%}}
</style>""")


def welcome(guide):
    page = previous.pin(SCRIPTS / "classroom_install_start.html", TEMPLATE).decode()
    page = replace(page, "기관 평가판 · R10.49.41", "신규 설치 평가판 · R10.49.42")
    page = replace(page, "학생의 실습 저장, 첫 제출과 재제출, 교수자의 코드 비교까지 여섯 장면입니다. 합성 계정으로 촬영한 화면을 인터넷 없이 열 수 있습니다.",
                   "R10.49.41의 합성 수업 기록 다섯 장면에서 코드 저장부터 재제출까지 살펴봅니다. "
                   "마지막 장면은 R10.49.42의 저장 대기 안내입니다.")
    page = replace(page, "R10.49.40에서는 별도 갱신 도구를 사용해 같은 판으로만 갱신하세요. 먼저 중지하고 백업과 복원 점검을 마치세요.",
                   "이 파일은 신규 설치 전용입니다. R10.49.41을 포함한 기존 설치에서는 "
                   "이 파일로 갱신하거나 기존 수업 폴더에 압축을 풀지 마세요.")
    page = replace(page, '<div class="grid">', '''<nav class="bar" aria-label="준비 단계">
<a href="#setup">설치 파일 준비</a><a href="#lab">공용 실습실 점검</a><a href="#course">첫 수업 진행</a>
</nav><div class="grid">''')
    page = replace(page, "</style>", """
nav.bar{margin:16px 0 0;justify-content:flex-start;column-gap:24px;row-gap:0}
nav a{display:inline-flex;min-height:44px;align-items:center}#setup{scroll-margin-top:12px}
@media(max-width:540px){nav.bar{column-gap:14px;font-size:15px}}
</style>""")
    page = replace(page, "<h2>새 시험 장비에", '<h2 id="setup">새 시험 장비에')
    page = replace(page, "파일을 푼 상태에서 1단계부터 진행합니다.",
                   '파일을 푼 상태에서 1단계부터 진행합니다. HTTPS 연결 전 <a href="#lab">공용 실습실 점검</a>을 확인하세요.')
    lab = previous.pin(SCRIPTS / "classroom_shared_4942.html", LAB).decode()
    page = replace(page, '<section id="course"', lab + '<section id="course"')
    # The distribution guide starts at the raw archive. The preparation tool
    # already checks and extracts it, so continue at the installed guide.
    intro, first, rest = guide.split("\n## ", 2)
    title = first.splitlines()[0]
    _, remaining = first.split("3. `Autograde-Institution-Python/START-HERE.md`")
    steps = (title + "\n\n1. 새 시험 장비에서 위의 **설치 파일 준비**를 한 번만 실행하세요.\n"
             "2. 출력한 `installation/Autograde-Institution-Python/START-HERE.md`" + remaining)
    page = replace(page, "__GUIDE__", previous.instructions("\n## ".join((intro, steps, rest))))
    return replace(page, "__PREPARE__", html.escape(previous.PREPARE, quote=False))


def assemble(folder):
    files = {name: previous.pin(folder.absolute() / name, pin) for name, pin in PINS.items()}
    for name, pin in RECOVERY.items():
        files["recovery/" + name] = previous.pin(SCRIPTS / name, pin)
    recovery = previous.pin(ROOT / "docs/operations/python-source-1049-42.md", GUIDE)
    files["recovery/RECOVER.md"] = recovery.replace(b"../../scripts/", b"")
    files["prepare.sh"] = previous.pin(SCRIPTS / "prepare_python_classroom.sh", PREPARE)
    files["Python-Class.html"] = walkthrough().encode()
    files["START.html"] = welcome(files["README.md"].decode()).encode()
    files["SHA256SUMS"] = "".join(
        f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())
    ).encode()
    return files


def pack(folder, output):
    output = output.absolute()
    if (output.name != NAME + ".zip" or output.parent.resolve(strict=True) != output.parent
            or os.path.lexists(output)):
        raise ValueError("Use a new file named " + NAME + ".zip")
    files = {NAME + "/" + name: data for name, data in sorted(assemble(folder).items())}
    with TemporaryDirectory(dir=output.parent) as temp:
        archive = Path(temp) / output.name
        with ZipFile(archive, "x") as z:
            for name, data in files.items():
                item = ZipInfo(name)
                item.create_system = 3
                item.external_attr = 0o100600 << 16
                item.compress_type = ZIP_STORED if name.endswith(".gz") else ZIP_DEFLATED
                z.writestr(item, data)
        with ZipFile(archive) as z:
            if z.namelist() != list(files) or any(z.read(key) != data for key, data in files.items()):
                raise ValueError("The completed package differs from reviewed inputs")
        archive.chmod(0o600)
        os.link(archive, output)
    return sha256(output.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--server", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(pack(args.server, args.output), args.output.name, sep="  ")
    except (ValueError, OSError) as error:
        parser.error(str(error))
