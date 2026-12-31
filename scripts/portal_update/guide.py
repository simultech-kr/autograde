"""Offline .46 → .47 guides. Keep the issued .46 templates and their CSP intact."""
from hashlib import sha256
from pathlib import Path


ASSETS = Path(__file__).resolve().parents[1] / "fast_update"
SOURCES = {
    "START.html": "ee522b94df18ce3d539748638f539945c29844859a71ac25747db61d67249650",
    "handoff.html": "d0ab40db550ac59f721eb259caa041189d38be5ff1c6a50703b3eb573755c4b3",
    "README.md": "357c202b9ea728ef60a0051e14551eca5807eff21369fb1f4e284d742cc67f04",
}
ARCHIVE = "Autograde-Portal-Update-R10.49.47.zip"
PORTAL = (
    "화면을 바꿔도 상단과 왼쪽 메뉴 순서가 유지되는지 확인합니다. "
    "Tab으로 ‘본문으로 이동’을 선택하고 Enter를 누르면 현재 화면의 본문으로 이동합니다."
)
PATHS = "과제 목록에서 실습과 결과를 열고 과제명과 이동 경로를 확인합니다."


def _start(text):
    label = '<label><input type="checkbox" autocomplete="off"><span>'
    return (text.replace("Python 수업 서버 업데이트", "수업 포털 업데이트")
            .replace("기존 과제와 학생 기록을 확인하면서 Python 채점기를 갱신합니다.",
                     "기존 수업·자료·성적을 유지하고 포털 메뉴를 갱신합니다. 채점기는 그대로입니다.")
            .replace("배포 파일 확인</h3>", f"배포 파일 확인</h3>\n<p><code>{ARCHIVE}</code></p>")
            .replace("과제명, 임시본", "과제명, 배포 자료, 임시본")
            .replace('<div id="items">', f'<div id="items">\n{label}<b>포털 메뉴와 키보드 이동</b>{PORTAL}</span></label>')
            .replace("과제명, 마감, 배점과 결과 공개 대상이 이전 설정과 같습니다.",
                     f"{PATHS} 배포 자료, 마감, 배점과 공개 대상이 이전과 같습니다.")
            .replace("한 번만 제출하고 점수 공개까지 기다립니다.",
                     "모의 학생이 Python 코드를 실행하고 한 번만 재제출합니다. 접수가 한 건만 늘었는지 확인합니다."))


def _handoff(text):
    return (text.replace("Autograde Python", "Autograde 수업 포털")
            .replace("자료 객체", "Git 강의자료")
            .replace("자료는 서버에 저장된 객체 기준으로 셉니다.",
                     "Git 강의자료는 수업별로 중복을 뺀 파일 수입니다. 학생별 배포 파일과 시험지는 따로 확인하세요.")
            .replace("<ol>", f'<ol>\n<li><label><input type="checkbox"><span><b>포털 메뉴와 키보드 이동</b>'
                     f'<small>{PORTAL}</small></span></label></li>')
            .replace("담당 분반, 기존 제출", "담당 분반, 배포 자료, 기존 제출")
            .replace("다른 브라우저에서 모의 학생으로 로그인해 서버 임시본과 이전 제출을 엽니다. 실제 학생 계정은 사용하지 마세요.",
                     f"모의 학생으로 서버 임시본과 이전 제출을 엽니다. {PATHS}")
            .replace("시험 분반에서 한 번 제출합니다.", "시험 분반에서 Python 코드를 실행하고 한 번 재제출합니다."))


def _readme(text):
    start = text.index("기존 Python 기관 시험 서버")
    end = text.index("| 판과 설치 상태", start)
    intro = (
        f"기관 시험용 **{ARCHIVE}**로 같은 판의 수업 포털을 갱신합니다. "
        "기존 수업·자료·성적, Python 채점기와 SQLite 스키마 28을 유지합니다.\n\n"
    )
    text = text[:start] + intro + text[end:]
    return (text.replace("# Python 수업 서버 갱신", "# 수업 포털 갱신")
            .replace("임시 코드, 제출 파일", "임시 코드, 배포 자료, 제출 파일")
            .replace("3. 교수자 확인서에 따라 담당 분반, 제출 소스, 공개 성적과 학생 임시본을 확인합니다. 기존 Python 과제에",
                     f"3. {PORTAL} {PATHS}\n"
                     "4. 교수자 확인서에 따라 담당 분반, 배포 자료, 제출 소스, 공개 성적과 학생 임시본을 확인합니다. "
                     "기존 Python 과제의 코드를 실행하고")
            .replace("4. 다시 채점", "5. 다시 채점"))


def render(name: str) -> str:
    """Render only an approved document from its original issued bytes."""
    if name not in SOURCES:
        raise ValueError("지원하지 않는 포털 갱신 문서입니다.")
    raw = (ASSETS / name).read_bytes()
    if sha256(raw).hexdigest() != SOURCES[name]:
        raise ValueError(f"기존 갱신 안내서 원본을 확인하세요. {name}")
    text = raw.decode("utf-8").replace("R10.49.46", "R10.49.47").replace("R10.49.45", "R10.49.46")
    if name == "README.md":
        text = text.replace(" .46", " .47").replace(" .45", " .46")
    return {"START.html": _start, "handoff.html": _handoff, "README.md": _readme}[name](text)
