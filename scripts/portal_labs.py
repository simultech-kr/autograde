"""Derive the portal edition of the offline lessons from two reviewed R10.34 files.

This never changes the server's pinned runtime package or repacks a teacher
payload into the student ZIP. The single public HTML is the source of truth
for both the student download and the instructor's "학생용 실습 받기".
"""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if __package__:
    from .installation_review.kit import _read
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from installation_review.kit import _read
    finally:
        sys.path.pop(0)


TEACHER_PIN = "d62d5593f21c28df7444e5b3e3ebc356c6a226eaba763625ca91d47d23e61106"
STUDENT_PIN = "b6a5767fc743a2de0afdf4012c780e472197bf9d246d57718300b5520b5c979f"
PAGE_PIN = "2912379ce3bba6a04cd9d5a811639d3aea78a45630e1fc1adc80ba11c59b506f"
PAGE = "Autograde-Python-Lab.html"


def _replace(source: bytes, old: str, new: str, count=1) -> bytes:
    if source.count(old.encode()) != count:
        raise ValueError("시연 원본에서 안내 문구를 확인할 수 없습니다.")
    return source.replace(old.encode(), new.encode())


def _script_pin(source: bytes) -> bytes:
    return b"sha256-" + b64encode(sha256(source).digest())


def _amend(page: bytes, changes) -> bytes:
    # Only the outer application script is edited. The frame, worker, style
    # and their hashes are unchanged. Both forms of quoted CSP use this token.
    if page.count(b"<script>") != 1:
        raise ValueError("실습 화면에 예상하지 못한 스크립트가 있습니다.")
    head, opening, rest = page.partition(b"<script>")
    original, closing, tail = rest.partition(b"</script>")
    old = _script_pin(original)
    if not closing or b"\r" in original or head.count(old) != 1:
        raise ValueError("실습 화면의 스크립트 검증값이 다릅니다.")
    revised = original
    for change in changes:
        revised = _replace(revised, *change)
    return b"".join((head.replace(old, _script_pin(revised)), opening, revised, closing, tail))


def _student(page: bytes) -> bytes:
    # Restrict task changes to the delivery instructions. Do not deserialize
    # and regenerate the runtime, notices, examples or starter.
    page = _replace(page,
                    "Python 3으로 `main.py`를 실행하고 위 예시를 하나씩 입력해 보세요.",
                    "‘예제 실행’으로 공개 예시를 확인하고 ‘직접 입력’으로 다른 값도 시험하세요.")
    page = _replace(page, "완성한 `main.py`를 과제 폴더 최상위에 저장하고 제출하세요.",
                    "‘저장 → 파일 저장’으로 main.py를 받으세요. 학생 포털에서 이 과제를 열고 ‘웹에서 공식 제출’을 선택하세요. "
                    "웹 제출을 허용하지 않은 수업은 교수자의 제출 안내를 따르세요.")
    return _amend(page, (
        ("공개 연습 예제를 모두 통과했습니다. main.py를 저장한 뒤 수업 IDE에서 공식 제출하세요.",
         "공개 예제 3개를 통과했습니다. 아직 제출되지 않았습니다. main.py를 저장하고 학생 포털에서 이 과제를 여세요."),
        ("3. 직접 풀어 보기", "3. 학생 포털에서 공식 제출하기"),
        ("코드 선택에서 시작 코드를 고르거나 직접 입력으로 다른 값을 시험하세요. 이 연습은 서버에 제출되지 않습니다. "
         "공식 제출과 성적 확인은 수업 IDE에서 진행하세요.",
         "이 파일에서 실행한 결과는 성적에 반영되지 않습니다. ‘저장 → 파일 저장’으로 main.py를 받으세요. "
         "학생 포털에서 해당 과제의 ‘웹에서 공식 제출’ 또는 ‘웹에서 다시 제출’을 선택하세요. "
         "main.py를 골라 미리보기와 본인 작성 여부를 확인하고 ‘이 코드로 공식 제출’을 누르세요. "
         "접수번호와 ‘내 점수’를 확인하세요. 웹 제출 버튼이 없으면 교수자의 제출 안내를 따르세요."),
    ))


def _teacher(page: bytes, original: bytes, public: bytes) -> bytes:
    old = b64encode(original)
    if page.count(old) != 1 or b'"lab":"' + old + b'"' not in page:
        raise ValueError("교수자 파일에 포함된 학생용 실습 원본이 다릅니다.")
    page = page.replace(old, b64encode(public))
    page = _replace(page, ">제출 이력 <", ">모의 제출 이력 <")
    return _amend(page, (
        ("3. 실제 채점 서버와 비교하기", "3. 수업 포털에서 공식 제출하기"),
        ("코드 저장으로 main.py를 내려받습니다. Mac 모의 수업에서 990003의 첫 제출 결과가 나온 뒤 "
         "직접 수정해 채점하기 → Python 파일 가져오기 → 편집기에 적용 → 수정 답안 재제출을 선택하세요.",
         "교수자가 공개한 과제에서 ‘브라우저 실습 설정’을 열고 연습 자료 공개와 성적 반영을 확인합니다. "
         "‘브라우저 실습 허용’을 눌러 준비 상태가 2/2가 되면 학생에게 과제 링크를 전달합니다."),
        ("이 파일은 브라우저에서 모의 채점만 합니다. 네트워크 전송과 로그인은 없습니다. "
         "코드와 점수는 새로 고침하면 사라지고, 다운로드한 파일은 디스크에 남습니다.",
         '학생 포털에서 ‘브라우저에서 실습 → 예제 실행 → 제출 전 확인하기’를 선택합니다. '
         '저장해 둔 main.py는 ‘웹에서 공식 제출’로 선택합니다. 두 경우 모두 미리보기와 본인 작성 여부를 확인한 다음 '
         '‘이 코드로 공식 제출’을 눌러야 접수됩니다. 접수번호와 ‘내 점수’를 확인하세요."),\n'
         '  text("p","이 파일은 오프라인 모의 채점용입니다. 포털과 연결되지 않습니다. '
         '새로고침하면 이 탭의 코드와 기록이 사라집니다. 다운로드한 파일은 디스크에 남습니다.'),
        ('"제출 "', '"모의 제출 "', 4),
        ('"첫 제출"', '"첫 모의 제출"', 2),
        ("제출 이력", "모의 제출 이력", 2),
    ))


def build(teacher_html: Path, student_zip: Path) -> tuple[bytes, bytes]:
    """Return (faculty HTML, public ZIP) without writing to either input."""
    archive = _read(student_zip, 8 << 20)
    if sha256(archive).hexdigest() != STUDENT_PIN:
        raise ValueError("R10.34 학생용 실습 ZIP 원본을 확인하세요.")
    teacher = _read(teacher_html, 25 << 20)
    if sha256(teacher).hexdigest() != TEACHER_PIN:
        raise ValueError("R10.34 교수자 시연 HTML 원본을 확인하세요.")
    with ZipFile(BytesIO(archive)) as lab:
        if lab.namelist() != [PAGE] or lab.getinfo(PAGE).file_size > 20 << 20:
            raise ValueError("학생용 실습 ZIP의 파일 구성이 다릅니다.")
        page = lab.read(PAGE)
    if sha256(page).hexdigest() != PAGE_PIN:
        raise ValueError("학생용 HTML 원본을 확인하세요.")
    public = _student(page)
    output = BytesIO()
    member = ZipInfo(PAGE)
    member.create_system = 3
    member.external_attr = 0o100644 << 16
    with ZipFile(output, "w") as lab:
        lab.writestr(member, public, compress_type=ZIP_DEFLATED, compresslevel=6)
    return _teacher(teacher, page, public), output.getvalue()
