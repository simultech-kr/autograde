"""Guidance for common mix-ups at the single-assignment import screen.

These fixed names are never valid top-level members of an assignment export.
A match can suggest a different action, never grant permission to import.
"""
VISIT_ASSIGNMENT = "professor/Autograde-Instructor-Python.zip"
_VISIT = (
    "교수자 시연 ZIP 전체를 선택했습니다. 시연 ZIP만 풀고 "
    f"{VISIT_ASSIGNMENT}을 압축 그대로 선택하세요."
)
_FACULTY = (
    "교수자용 통합 실습 ZIP입니다. 자전거 120점 예제는 통합본을 푼 뒤 "
    "bicycle-120 → instructor-only 안의 Autograde-Instructor-Python.zip을 선택하세요. "
    "직접 만든 과제는 편집기에서 ‘교수자용 ZIP 받기’로 저장하세요."
)
_STUDIO = (
    "과제 편집기 ZIP입니다. 압축을 풀고 MAKE-LESSON.html을 열어 과제를 만든 뒤 "
    "‘교수자용 ZIP 받기’로 저장한 과제 파일을 선택하세요."
)
_STUDENT = (
    "학생용 연습 ZIP입니다. 이 파일에는 정답과 비공개 테스트가 없습니다. "
    "편집기의 ‘교수자용 ZIP 받기’로 저장한 과제 파일을 선택하세요."
)
_TERM = (
    "여러 과제를 묶은 학기 자료라면 ‘Python 학기 ZIP 가져오기’를 이용하세요. "
    "한 과제만 등록하려면 해당 과제의 교수자용 ZIP을 선택하세요."
)
_COMPONENT = (
    "과제의 일부 파일만 선택했습니다. 과제의 ‘등록 자료 전체’ ZIP이나 "
    "편집기에서 저장한 교수자용 ZIP을 선택하세요."
)
HINTS = {
    "Feedback.html": _VISIT,
    "Autograde-Verify.pyz": f"배포 파일 확인 도구입니다. 시연 ZIP을 푼 뒤 {VISIT_ASSIGNMENT}을 선택하세요.",
    "inventory.json": f"구성 요소 안내 자료입니다. 시연 ZIP을 푼 뒤 {VISIT_ASSIGNMENT}을 선택하세요.",
    "START.html": _FACULTY,
    "00-START-HERE.txt": _STUDIO,
    "MAKE-LESSON.html": _STUDIO,
    "Autograde-Python-Lab.html": _STUDENT,
    "0/problem.json": _TERM,
    "manifest.json": _TERM,
    "tests.json": _COMPONENT,
    "README.md": _COMPONENT,
    "main.py": _COMPONENT,
    "main.cpp": _COMPONENT,
    "main.c": _COMPONENT,
}
DEFAULT = "직접 작성한 과제의 ‘등록 자료 전체’ ZIP을 확인하세요. 학생용·정답·오답 코드와 채점 자료가 모두 필요합니다."


def mismatch(content: bytes) -> str:
    """Read only the first ZIP header, with the same byte limit as the browser.

    No file paths from the upload or exception messages reach the page.
    Unknown data always retains the normal validation error.
    """
    if len(content) < 30 or content[:4] != b"PK\x03\x04":
        return DEFAULT
    size = int.from_bytes(content[26:28], "little")
    if not 0 < size <= 96 or len(content) < 30 + size:
        return DEFAULT
    name = content[30:30 + size]
    return HINTS.get(name.decode("ascii"), DEFAULT) if name.isascii() else DEFAULT
