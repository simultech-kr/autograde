"""Actual logout and recovery in a newly built Mac demo. Only synthetic seats are used."""

from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import sys

from playwright.sync_api import expect


def open_role(trial, role):
    control = trial.control
    control.bring_to_front()
    control.locator("#" + role).click()
    expect(control.locator("#status")).to_contain_text("창을 열었습니다", timeout=20_000)
    page = trial.views["teacher" if role == "import" else role]
    assert page.evaluate("typeof window.facultyAction") == "undefined"
    return page


def recover(trial, role):
    control = trial.control
    previous = trial.views[role]
    control.bring_to_front()
    for cancel in (True, False):
        control.locator("#recover").click()
        expect(control.locator("#role-recovery")).to_be_visible()
        expect(control.locator("#recover-role")).to_have_value("")
        expect(control.locator("#confirm-recover")).to_be_disabled()
        control.locator("#recover-role").select_option(role)
        if cancel:
            control.locator("#cancel-recover").click()
            expect(control.locator("#role-recovery")).to_be_hidden()
            assert trial.views[role] is previous
        else:
            control.locator("#confirm-recover").click()
    expect(control.locator("#status")).to_contain_text("새 창", timeout=35_000)
    current = trial.views[role]
    assert not previous.is_closed() and previous.context is not current.context
    assert current.evaluate("typeof window.facultyAction") == "undefined"
    assert open_role(trial, role) is current
    return current


def verify(home):
    runtime = home.resolve(strict=True) / ".live"
    assert runtime.is_dir() and not runtime.is_symlink()
    for line in (runtime / "preview-inputs.sha256").read_text().splitlines():
        digest, filename = line.split("  ", 1)
        source = (runtime / filename).resolve(strict=True)
        assert source.is_relative_to(runtime) and sha256(source.read_bytes()).hexdigest() == digest
    sys.path.insert(0, str(runtime))
    import faculty_feedback_live as run
    assert run.HERE == runtime
    with run.start(check=True) as trial:
        temp = trial.materials.parent
        draft = open_role(trial, "import")
        deadline = "2099-11-10T10:10"
        draft.locator("[name=due_at]").fill(deadline)
        teacher = open_role(trial, "teacher")
        assert teacher.context is draft.context
        expect(teacher.get_by_test_id("assignment-select")).to_have_value(trial.assignment)
        other = open_role(trial, "b")
        student = open_role(trial, "a")
        score = f'article[data-score-assignment="{trial.assignment}"] dd'
        expect(student.locator(score).first).to_have_text("60 / 100점")
        student.get_by_role("button", name="나중에 선택", exact=True).click()
        student.get_by_role("button", name="로그아웃", exact=True).click()
        expect(student.locator("form input[name=student_key]")).to_be_visible()
        assert open_role(trial, "a") is student
        expect(student.locator("form input[name=student_key]")).to_be_visible()
        fresh = recover(trial, "a")
        expect(fresh.locator("header")).to_contain_text(run.live.SEATS["a"])
        expect(fresh.locator(score).first).to_have_text("60 / 100점")
        assert trial.views["b"] is other and trial.views["teacher"] is teacher
        expect(draft.locator("[name=due_at]")).to_have_value(deadline)
        print("PASS · student logout, cancel, explicit recovery and score", flush=True)

        teacher.bring_to_front()
        teacher.goto(trial.origin + "/instructor/account")
        teacher.locator('form[action="/instructor/logout"] button').click()
        expect(teacher).to_have_url(trial.origin + "/instructor/login")
        assert open_role(trial, "teacher") is teacher
        expect(teacher).to_have_url(trial.origin + "/instructor/login")
        current = recover(trial, "teacher")
        expect(current.get_by_test_id("assignment-select")).to_have_value(trial.assignment)
        expect(current.get_by_test_id("case-failed-3")).to_contain_text("3명")
        new_import = open_role(trial, "import")
        assert new_import.context is current.context and new_import is not draft
        expect(new_import.locator("[name=due_at]")).to_be_visible()
        expect(draft.locator("[name=due_at]")).to_have_value(deadline)
        assert open_role(trial, "a") is fresh and open_role(trial, "b") is other
        assert trial.active() and not trial.errors
        print("PASS · instructor logout, recovery, old draft, separate student windows", flush=True)
    assert not temp.exists()
    print("PASS · temporary classroom removed")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions are required.")
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--home", required=True, type=Path)
    verify(parser.parse_args().home)
