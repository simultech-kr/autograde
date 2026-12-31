"""Inspect one live, synthetic instructor overview in the isolated Ubuntu guest."""


def progress(instructor, base, assignment, accepted, sent):
    html = instructor.request(base).decode()
    assert html.count('data-testid="course-lessons"') == 1
    section = html.split('data-testid="course-lessons"', 1)[1].split('</section>', 1)[0]
    assert "진행 중인 과제 1개" in section and "캠퍼스 자전거 대여료 계산하기" in section
    assert f'전체 제출 {sent}명 · IDE 수락 {accepted}명' in section
    assert ("전원 제출" if sent else "미제출 1명") in section
    assert ("미제출 1명" if sent else "전원 제출") not in section
    assert all(text not in section for text in (STUDENT, "처리 오류", "채점·공개 대기"))
    assert f'href="{base}/assignments/{assignment}"' in section
    assert f'href="{base}/submissions?assignment_id={assignment}"' in section
    return [accepted, sent]
