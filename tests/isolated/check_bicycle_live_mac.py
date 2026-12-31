"""End-to-end check of the built Mac bicycle classroom. Uses only disposable role profiles.

Run from the checkout with the local Mac launcher toolchain on PATH:
.cache/asgi-acceptance/bin/python -IB tests/isolated/check_bicycle_live_mac.py \
    ../output/Autograde-Python-Bicycle-Live-Mac/.live/faculty_live.py
"""
from argparse import ArgumentParser
from contextlib import redirect_stderr, redirect_stdout
import json
import os
from pathlib import Path
import re
import sys


HERE = Path(__file__).resolve().parent
APP = "Autograde-Python-Bicycle-Live-Mac"


def _scores(control, teacher, a, b):
    from playwright.sync_api import expect

    control.bring_to_front()
    for role, value in (("teacher", teacher), ("a", a), ("b", b)):
        expect(control.locator("#" + role + "-score")).to_have_text(value, timeout=15000)


def _exercise(trial, seats):
    from playwright.sync_api import expect
    from test_bicycle_portal import AFTER, BEFORE, TITLE, WORKSHOP, _from_catalog, _submit
    from verify_faculty_live import _handoff
    from test_python_practice_draft import _panel_action

    control = trial.control
    assert trial.check and trial.active() and not trial.admin.list_drafts(trial.course)
    assert re.fullmatch(r"https://127\.0\.0\.1:[1-9]\d{0,4}", trial.origin)
    assert seats == {"a": "990001", "b": "990002"}
    control.set_viewport_size({"width": 1366, "height": 850})
    _scores(control, "공개 과제 없음", "공개 대기", "공개 대기")
    expect(control.locator("#next-action")).to_contain_text("교수자 창에서 시작")
    control.locator("#first-draft summary").click()
    partial = control.locator("#first-draft textarea").input_value()
    assert partial == (WORKSHOP / "instructor/partial.py").read_text(encoding="utf-8")
    assert (trial.materials / "1-60.py").read_text(encoding="utf-8") == partial
    assert (trial.materials / "2-100.py").read_text(encoding="utf-8") == partial.replace(BEFORE, AFTER)
    control.locator("#first-draft summary").click()
    trial.smoke()
    teacher, student, peer = (trial.views[key] for key in ("teacher", "a", "b"))
    assert len({p.context for p in (control, teacher, student, peer)}) == 4
    for page in (teacher, student, peer):
        page.set_viewport_size({"width": 1366, "height": 850})
    output = trial.materials.parent / "browser-check"
    output.mkdir(mode=0o700)
    teacher.bring_to_front()
    link, assignment = _from_catalog(teacher, trial.origin, trial.course, output)
    _scores(control, "제출 0명 · 미제출 2명", "미제출", "미제출")
    expect(control.locator("#next-action")).to_contain_text("학생 A로 첫 코드")

    # A's course tab was already open at publication. Refresh that original
    # tab as a student would, instead of starting a second browser session.
    _handoff(student, link, assignment, use_direct_link=False)
    endpoint = f"{trial.origin}/student/api/course/{trial.course}/assignments/{assignment}/submissions"
    draft_url = endpoint.removesuffix("submissions") + "practice-draft"
    get = student.get_by_test_id
    get("practice-open").click()
    get("practice-editor-code").fill(partial)
    assert _panel_action(student, draft_url, "open")["practice_draft"] is None
    saved = _panel_action(student, draft_url, "save")["practice_draft"]
    expect(get("practice-draft-status")).to_contain_text("저장 시각")
    student.close()
    _scores(control, "제출 0명 · 미제출 2명", "미제출", "미제출")
    _handoff(peer, link, assignment, use_direct_link=False)
    expect(peer.get_by_test_id("practice-draft-available")).to_have_count(0)
    control.bring_to_front()
    control.locator("#a").click()
    expect(control.locator("#status")).to_contain_text("학생 A")
    student = trial.views["a"]
    student.set_viewport_size({"width":1366, "height":850})
    _handoff(student, link, assignment, use_direct_link=False)
    get = student.get_by_test_id
    expect(get("practice-draft-available")).to_be_visible()
    get("practice-open").click()
    assert _panel_action(student, draft_url, "open")["practice_draft"] == saved
    _panel_action(student, draft_url, "restore", confirm=True)
    expect(get("practice-editor-code")).to_have_value(partial)
    get("practice-draft-close").click()
    get("practice-editor-close").click()
    posts = []
    student.on("request", lambda req: posts.append(1) if req.url == endpoint and req.method == "POST" else None)
    first = _submit(student, partial, 2, 60, posts, output, restored=True)
    _scores(control, "제출 1명 · 미제출 1명", "1차 60점", "미제출")
    expect(control.locator("#next-action")).to_contain_text("무료 시간보다 1분")
    expect(control.locator("#guide")).to_contain_text("31분")
    student.bring_to_front()
    student.get_by_text("과제로 돌아가기", exact=True).click()
    second = _submit(student, partial.replace(BEFORE, AFTER), 3, 100, posts, output)
    assert first != second and len(posts) == 2
    _scores(control, "제출 1명 · 미제출 1명", "2차 100점 · 이전 최고 60점", "미제출")
    expect(control.locator("#next-action")).to_contain_text("만점")

    # Compare the two independent student pages against the teacher's table.
    _handoff(peer, link, assignment, use_direct_link=True)
    peer.get_by_role("navigation", name="수업 메뉴").get_by_role("link", name="내 점수").click()
    missing = peer.locator(f'article[data-score-assignment="{assignment}"]')
    expect(missing).to_contain_text(TITLE)
    expect(missing).to_contain_text("공식 제출 전")
    expect(missing.locator("dd").first).to_have_text("—")
    assert all(value not in peer.content() for value in (first, second))
    teacher.bring_to_front()
    teacher.get_by_role("link", name="이 과제의 제출·미제출 명단", exact=True).click()
    rows = teacher.get_by_test_id("result-row")
    expect(rows).to_have_count(2, timeout=15000)
    submitted = rows.filter(has_text=seats["a"])
    expect(submitted.get_by_test_id("current-score")).to_contain_text("100 / 100점")
    expect(submitted.get_by_test_id("previous-best")).to_contain_text("60 / 100점")
    expect(submitted).to_contain_text("누적 제출 2회")
    expect(rows.filter(has_text=seats["b"])).to_contain_text("미제출")
    assert trial.active() and not trial.errors
    control.bring_to_front()
    control.locator("#end").click()
    control.locator("#confirm-end").click()
    control.wait_for_timeout(200)
    assert not trial.active() and not trial.errors


def check(entry):
    if not __debug__ or not sys.flags.isolated:
        raise ValueError("Use Python -IB with assertions enabled")
    expected = HERE.parents[2] / "output" / APP / ".live" / "faculty_live.py"
    path = entry.resolve(strict=True)
    if path != expected or entry.is_symlink() or not path.is_file():
        raise ValueError("Expected the prepared bicycle classroom launcher")
    sys.path.insert(0, str(path.parent))
    import faculty_live

    assert Path(faculty_live.__file__).resolve() == path
    build = faculty_live.ROOT / "build"
    before = set(build.glob("tls-class-*"))
    # Let the installed app import its own server and proxy before importing
    # any test helpers from the checkout. All screenshots live in its temp dir.
    with faculty_live.start(check=True) as trial:
        sys.path.insert(0, str(HERE))
        session = trial.materials.parent
        assert session.is_dir()
        _exercise(trial, faculty_live.SEATS)
    assert not trial.browser.is_connected() and not session.exists()
    assert set(build.glob("tls-class-*")) == before
    return {"synthetic": True, "class_started_empty": True, "draft_restored_after_reopening": True,
            "practice_passes": [2, 3],
            "student_a_scores": [60, 100], "previous_best": 60, "student_b_submitted": False,
            "teacher_verified": True, "control_verified": True, "cleanup": True}


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("entry", type=Path)
    args = parser.parse_args()
    try:
        # A browser assertion may contain full markup. Do not print it or
        # expose account details, credentials, links, cookies or student code.
        with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
            result = check(args.entry)
    except Exception as error:
        trace = error.__traceback__
        stage = "start"
        while trace:
            file = Path(trace.tb_frame.f_code.co_filename)
            if file.parent == HERE:
                stage = f"{file.name} L{trace.tb_lineno}"
            trace = trace.tb_next
        raise SystemExit(f"Mac 시연 확인 실패 · {stage} · {type(error).__name__}") from None
    print(json.dumps(result, ensure_ascii=False))
