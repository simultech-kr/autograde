"""Verify an installed local rehearsal, including the presenter UI and room teardown."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.parse import parse_qs, urlsplit


def _open_local(page, link, origin):
    """Exercise the real link, including the new-tab behavior of the dashboard."""
    from playwright.sync_api import expect

    expect(link).to_be_visible()
    target = link.evaluate("a => a.href")
    assert target.startswith(origin + "/")
    if link.get_attribute("target") == "_blank":
        with page.expect_popup() as opened:
            link.click()
        page = opened.value
    else:
        link.click()
    page.wait_for_url(target)
    return page


def _audience(page, trial, seats, *, improved):
    from playwright.sync_api import expect

    address = urlsplit(page.url)
    assert address.path == f"/courses/{trial.course}/instructor/submissions/guidance-followup"
    assert parse_qs(address.query)["assignment_id"] == [trial.assignment]
    rows = page.get_by_test_id("followup-row")
    expect(rows).to_have_count(2)
    expect(page.locator("body")).not_to_contain_text(seats["c"])
    first = rows.filter(has_text=seats["a"])
    expect(first).to_have_attribute("data-state", "improved" if improved else "waiting")
    expect(rows.filter(has_text=seats["b"])).to_have_attribute("data-state", "waiting")
    expect(rows.get_by_test_id("followup-compare")).to_have_count(int(improved))
    return first


def _focused_progress(page, trial, seats, output):
    """Reopen the same selection after A's resubmission, then inspect the two different next actions."""
    from playwright.sync_api import expect

    page.bring_to_front()
    page = _open_local(page, page.get_by_test_id("followup-refresh"), trial.origin)
    first = _audience(page, trial, seats, improved=True)
    expect(page.get_by_test_id("followup-topic")).to_contain_text("피드백 당시 · 테스트 3")
    page.locator(".fu-explain summary").click()
    expect(page.locator(".fu-explain p").last).to_contain_text("최대 2시간")
    page.locator(".fu-explain summary").click()
    expect(first).to_have_attribute("data-focus", "passed")
    expect(first.get_by_test_id("followup-focus")).to_contain_text("테스트 3 · 통과")
    expect(first).to_contain_text("+40")
    for key, count in (("all", 2), ("confirmed", 1), ("resubmitted", 1), ("passed", 1), ("review", 0)):
        expect(page.locator(f'[data-filter="{key}"] strong')).to_have_text(f"{count}명")
    for scheme in ("dark", "light"):
        page.emulate_media(color_scheme=scheme)
        for width in (320, 375, 768, 1366):
            page.set_viewport_size(dict(width=width, height=960))
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (scheme, width)
            if (scheme, width) in (("dark", 375), ("light", 1366)):
                page.locator("section.followup").screenshot(path=output / f"focus-{width}.png")
    for view, role in (("passed", "a"), ("waiting", "b"), ("confirmed", "a"), ("unconfirmed", "b")):
        page = _open_local(page, page.locator(f'[data-filter="{view}"]'), trial.origin)
        expect(page.get_by_test_id("followup-row")).to_have_count(1)
        expect(page.get_by_test_id("followup-row")).to_contain_text(seats[role])
        expect(page.locator("body")).not_to_contain_text(seats["c"])
    page = _open_local(page, page.locator('[data-filter="all"]'), trial.origin)
    _audience(page, trial, seats, improved=True)
    print("PASS · reviewed answer in new tab, retained draft, only A passed test 3, B waiting, C excluded, eight layouts")


def _history(page, trial, seats, output, hint, comparisons):
    """A fresh instructor login must discover the group, not inherit the first session's link."""
    from playwright.sync_api import expect

    page = _open_local(page, page.get_by_test_id("followup-history"), trial.origin)
    expect(page.get_by_test_id("followup-history-list")).to_contain_text("테스트 3")
    reopen = page.get_by_test_id("followup-reopen")
    expect(reopen).to_have_text("2명 변화 보기")
    expect(reopen).to_have_accessible_name("테스트 3 · 실패 · 2명 변화 보기")
    date = page.get_by_test_id("followup-history-list").locator("li p")
    expect(date).to_contain_text("KST 공개")
    expect(reopen).to_have_accessible_description(date.inner_text())
    old_link = reopen.evaluate("a => a.href")
    assert old_link.startswith(trial.origin + "/") and "batch" in parse_qs(urlsplit(old_link).query)
    for text in (*seats.values(), hint):
        expect(page.locator("body")).not_to_contain_text(text)
    for width, scheme in ((320, "dark"), (375, "dark"), (768, "light"), (1366, "light")):
        page.emulate_media(color_scheme=scheme)
        page.set_viewport_size(dict(width=width, height=960))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        if width in (375, 1366):
            page.locator("section.followup").screenshot(path=output / f"history-{width}.png")

    ctx = trial.new_role_context("teacher")
    try:
        fresh = ctx.new_page()
        response = fresh.goto(old_link)
        assert response and response.status == 404
        expect(fresh.get_by_test_id("followup-row")).to_have_count(0)
        for text in (*seats.values(), hint):
            expect(fresh.locator("body")).not_to_contain_text(text)
        fresh = _open_local(fresh, fresh.get_by_test_id("followup-history"), trial.origin)
        fresh = _open_local(fresh, fresh.get_by_test_id("followup-reopen"), trial.origin)
        assert fresh.url != old_link
        expect(fresh.get_by_test_id("followup-topic")).to_contain_text("테스트 3")
        expect(fresh.get_by_test_id("followup-row")).to_have_count(2)
        expect(fresh.locator("body")).not_to_contain_text(seats["c"])
        for role, comparison in comparisons.items():
            row = fresh.get_by_test_id("followup-row").filter(has_text=seats[role])
            expect(row).to_have_attribute("data-focus", "failed")
            expect(row).to_contain_text("#3 · 60점")
            expect(row.get_by_test_id("followup-compare")).to_have_attribute("href", comparison)
    finally:
        ctx.close()
    print("PASS · private group history, previous link refused, fresh login restored both original comparisons")


def _focused_finish(page, trial, seats, output, repeated, history_hint=None):
    from playwright.sync_api import expect

    page.bring_to_front()
    comparisons = {}
    if repeated:
        page = _open_local(page, page.get_by_test_id("followup-refresh"), trial.origin)
        expect(page.locator('[data-filter="passed"] strong')).to_have_text("0명")
        expect(page.locator('[data-filter="review"] strong')).to_have_text("2명")
        page = _open_local(page, page.locator('[data-filter="review"]'), trial.origin)
        rows = page.get_by_test_id("followup-row")
        expect(rows).to_have_count(2)
        expect(page.locator("body")).not_to_contain_text(seats["c"])
        for role in ("a", "b"):
            row = rows.filter(has_text=seats[role])
            expect(row).to_have_attribute("data-focus", "failed")
            expect(row).to_contain_text("#3 · 60점")
            expect(row).to_contain_text("테스트 3 · 실패")
            if history_hint:
                comparisons[role] = row.get_by_test_id("followup-compare").get_attribute("href")
        page.locator("section.followup").screenshot(path=output / "focus-repeat.png")
        print("PASS · latest retry supersedes earlier pass, review targets only A and B")
    page = _open_local(page, page.get_by_test_id("followup-all"), trial.origin)
    assert "batch" not in parse_qs(urlsplit(page.url).query)
    expect(page.get_by_test_id("followup-row")).to_have_count(2)
    if history_hint:
        assert len(comparisons) == 2 and all(comparisons.values())
        _history(page, trial, seats, output, history_hint, comparisons)
    page.close()


def _followup_after_retry(teacher, trial, seats, output):
    from playwright.sync_api import expect

    teacher.bring_to_front()
    page = _open_local(teacher, teacher.get_by_test_id("guidance-followup"), trial.origin)
    first = _audience(page, trial, seats, improved=True)
    for text in ("60점", "100점", "+40점", "이번에 통과", "테스트 3, 4"):
        expect(first).to_contain_text(text)
    errors = []
    page.on("pageerror", lambda error: errors.append(type(error).__name__))
    for scheme in ("dark", "light"):
        page.emulate_media(color_scheme=scheme)
        for width in (320, 375, 768, 1366):
            page.set_viewport_size(dict(width=width, height=920))
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (scheme, width)
            if (scheme, width) in (("dark", 375), ("light", 1366)):
                height = page.evaluate("document.documentElement.scrollHeight")
                page.set_viewport_size(dict(width=width, height=height))
                page.screenshot(path=output / f"followup-{width}.png")
    page = _open_local(page, page.locator('a[data-filter="waiting"]'), trial.origin)
    expect(page.get_by_test_id("followup-row")).to_have_count(1)
    expect(page.get_by_test_id("followup-row")).to_contain_text(seats["b"])
    page = _open_local(page, page.locator('a[data-filter="all"]'), trial.origin)
    first = _audience(page, trial, seats, improved=True)
    comparison = _open_local(page, first.get_by_test_id("followup-compare"), trial.origin)
    assert "/compare/" in urlsplit(comparison.url).path
    expect(comparison.locator("#compare-head")).to_contain_text(seats["a"])
    expect(comparison.locator(".comparison-head strong")).to_have_text(["60 / 100", "100 / 100", "+40"])
    expect(comparison.locator("#compare-files .diff-added").filter(has_text="extra_minutes % 10").first).to_be_visible()
    comparison.set_viewport_size(dict(width=1300, height=920))
    comparison.locator("#compare-files").screenshot(path=output / "followup-comparison.png")
    if comparison is page:
        comparison.go_back()
    else:
        comparison.close()
    _audience(page, trial, seats, improved=True)
    back = _open_local(page, page.get_by_test_id("followup-back"), trial.origin)
    destination = urlsplit(back.url)
    assert destination.path in ("/app", f"/courses/{trial.course}/instructor/submissions")
    assert parse_qs(destination.query)["assignment_id"] == [trial.assignment]
    expect(back.locator("body")).to_contain_text(seats["c"])
    assert not errors, errors
    if back is not page:
        back.close()
    page.close()
    print("PASS · feedback follow-up, two recipients, one +40, one waiting, eight layouts, code comparison and return")


def _revise_in_browser(page, trial, output, example):
    """Use the student's restored version. No solution file is uploaded in this path."""
    from playwright.sync_api import expect

    get = page.get_by_test_id
    page.set_viewport_size(dict(width=1366, height=900))
    get("restore-server-submission").click()
    editor, code = get("practice-editor"), get("practice-editor-code")
    original = (trial.materials / "1-60.py").read_text(encoding="utf-8")
    expect(code).to_have_value(original, timeout=20_000)
    panel = editor.locator('[data-guidance="practice"]')
    expect(panel).to_contain_text("제출 버전 1 · 확인한 교수자 피드백")
    panel.locator("[data-guidance-open]").click()
    expect(panel.locator("[data-guidance-message]")).to_have_text(example)
    expect(panel.locator("[data-guidance-ack]")).to_have_count(0)
    get("practice-editor-compare").click()
    get("practice-compare-input-a").fill("40")
    get("practice-compare-input-b").fill("41")
    revised = original.replace("    return min(", "    if extra_minutes % 10 != 0:\n        blocks += 1\n    return min(")
    assert revised != original and revised == (trial.materials / "2-100.py").read_text(encoding="utf-8")
    for label, expected, filename in (("같음", "500", "guided-comparison"), ("다름", "1000", "guided-correction")):
        if label == "다름":
            code.fill(revised)
            expect(get("practice-compare-output-a")).to_have_count(0)
            # Show the calculation and both changed lines together in the walkthrough.
            code.press("Control+Home")
            code.evaluate("el => el.scrollTop = 0")
        get("practice-editor-run").click()
        expect(get("practice-editor-results")).to_have_text(f"출력 {label} · 채점 안 함", timeout=30_000)
        expect(get("practice-compare-output-a")).to_have_text("500")
        expect(get("practice-compare-output-b")).to_have_text(expected)
        expect(panel.locator("[data-guidance-message]")).to_have_text(example)
        editor.screenshot(path=output / (filename + ".png"))
    get("practice-editor-examples").click()
    get("practice-editor-run").click()
    expect(get("practice-editor-results")).to_have_text("3 / 3 통과", timeout=30_000)
    get("practice-editor-use").click()
    expect(get("web-submission-preview")).to_have_text(revised)
    expect(get("web-submission-send")).to_be_disabled()
    print("PASS · in-editor feedback, A/B comparison, correction, original receipt undisturbed")


def _seat_cycle(trial, switch, result, seats, output):
    """Exercise the field worksheet with the three disposable student accounts."""
    from playwright.sync_api import expect

    def reopen(role):
        old = trial.views[role]
        old.close()
        page = switch(role)
        assert page.context is not old.context
        card = result(page)
        expect(card).to_be_visible(timeout=20_000)
        consent = page.get_by_role("button", name="나중에 선택", exact=True)
        if consent.is_visible():
            consent.click()
        return page, card

    for role, version in (("b", 2), ("c", 2), ("a", 3), ("b", 3), ("c", 3)):
        page, card = reopen(role)
        score, prior = (100, 60) if version == 2 else (60, 100)
        expect(card.locator("dd").first).to_have_text(f"{prior} / 100점")
        link = "복습하러 가기" if prior == 100 else "과제로 돌아가기"
        card.get_by_text(link, exact=True).click()
        get = page.get_by_test_id
        get("web-submission-open").click()
        src = trial.materials / ("2-100.py" if version == 2 else "1-60.py")
        get("web-submission-file").set_input_files(src)
        expect(get("web-submission-preview")).to_have_text(src.read_text(encoding="utf-8"))
        expect(get("web-submission-send")).to_be_disabled()
        get("web-submission-confirm").check()
        get("web-submission-send").click()
        expect(card.locator("dd").first).to_have_text(f"{score} / 100점", timeout=60_000)
        expect(card.locator("dd").nth(1)).to_have_text(f"{prior} / 100점")
        expect(card.locator('[data-guidance="current"]')).to_have_count(0)
        expect(trial.control.locator(f"#{role}-score")).to_contain_text(
            f"{version}차 {score}점 · 이전 최고 {prior}점", timeout=20_000)
        if role == "a":
            card.screenshot(path=output / "third-score.png", animations="disabled")
    trial.control.bring_to_front()
    trial.control.screenshot(path=output / "third-submission.png", full_page=True)
    teacher = switch("teacher")
    teacher.reload()
    page = _open_local(teacher, teacher.get_by_test_id("guidance-followup"), trial.origin)
    rows = page.get_by_test_id("followup-row")
    expect(rows).to_have_count(2)
    expect(rows.filter(has_text=seats["c"])).to_have_count(0)
    for role in ("a", "b"):
        row = rows.filter(has_text=seats[role])
        expect(row).to_have_attribute("data-state", "same")
        expect(row).to_contain_text("#1 · 60점")
        expect(row).to_contain_text("#3 · 60점")
    page.screenshot(path=output / "third-followup.png", full_page=True)
    pending = _open_local(page, page.locator('a[data-filter="unconfirmed"]'), trial.origin)
    expect(pending.get_by_test_id("followup-row")).to_have_count(1)
    expect(pending.get_by_test_id("followup-row")).to_contain_text(seats["b"])
    print("PASS · three students, 9 official submissions, 60 → 100 → 60, previous best 100; only B unconfirmed")


def _desk_activity(control, first, second):
    """The controller stops polling while hidden. Wait for the next visible snapshot."""
    from playwright.sync_api import expect

    control.bring_to_front()
    for seat, activity in (("a", first), ("b", second), ("c", "피드백 없음")):
        label = control.locator(f"#{seat}-activity")
        expect(label).to_be_visible(timeout=20_000)
        expect(label).to_contain_text(activity, timeout=20_000)


def _synthetic_desk_review(trial, output):
    """Check the form only. These simulated choices are NOT human evaluation evidence."""
    from playwright.sync_api import expect

    control = trial.control
    _desk_activity(control, "+40점", "확인 대기")
    expect(control.locator("#a-activity")).to_contain_text("확인함")
    expect(control.locator("#a-score")).to_contain_text("2차 100점")
    panel = control.locator("#review")
    summary = panel.locator(":scope > summary")
    summary.click()
    expect(panel.locator("#record-save")).to_be_disabled()
    panel.screenshot(path=output / "review-form.png")
    tasks = ("audience", "acknowledgement", "improvement", "followup")
    choices = ("assisted", "assisted", "assisted", "incomplete")
    for index, choice in enumerate(choices):
        select = panel.locator(f"#record-{index}")
        expect(select).to_have_value("unanswered")
        select.select_option(choice)
        expect(select).to_have_value(choice)
    folder = trial.materials / "받은 파일" / "교수자"
    assert not list(folder.glob("faculty-review-*.json"))
    panel.locator("#record-save").click()
    expect(panel.locator("#record-message")).to_contain_text("저장했습니다", timeout=20_000)
    expect(panel.locator("#record-message")).to_contain_text("도움 후 완료 3건")
    expect(panel.locator("#record-message")).to_contain_text("미완료 1건")
    saved, = folder.glob("faculty-review-*.json")
    assert saved.is_file() and not saved.is_symlink() and saved.stat().st_mode & 0o077 == 0
    # Match the full allowed shape. Even an extra identifier, score, note,
    # timestamp or filename is a failure. Never copy this test file to output.
    assert json.loads(saved.read_text(encoding="utf-8")) == {
        "schema": "autograde.bicycle-faculty-review.v1",
        "synthetic_class": True,
        "production_approved": False,
        "tasks": [dict(task=task, verified_at_check=True, observation=choice)
                  for task, choice in zip(tasks, choices, strict=True)],
        "counts": dict(independent=0, assisted=3, incomplete=1, unanswered=0),
        "scope": "앱은 모의 수업 상태만 확인합니다. 다음에 도울 학생을 찾고 코드 변경을 설명했는지는 진행자가 관찰합니다.",
    }
    if panel.evaluate("el => el.open"):
        summary.click()
    print("PASS · synthetic form and restricted JSON only, not a human usability evaluation")
    return saved


def verify(home, output, *, check_followup=False, guided=False, learner_copy=None, seat_cycle=False,
           desk_review=False, scoped_followup=False, history=False):
    from playwright.sync_api import expect

    if history:
        desk_review = scoped_followup = True
    if scoped_followup:
        guided = check_followup = True
    if desk_review:
        check_followup = guided = seat_cycle = True
        print("자동 시험용 가상 선택입니다. 교수자가 직접 수행한 관찰 결과가 아닙니다.", flush=True)
    runtime = home.resolve(strict=True) / ".live"
    for line in (runtime / "preview-inputs.sha256").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        target = (runtime / name).resolve(strict=True)
        assert target.is_relative_to(runtime) and sha256(target.read_bytes()).hexdigest() == digest
    sys.path.insert(0, str(runtime))
    import faculty_feedback_live as run
    assert run.HERE == runtime
    output.mkdir(mode=0o700)
    build = run.live.ROOT / "build"
    before = set(build.glob("tls-class-*"))
    with run.start(check=True) as trial:
        root = trial.materials.parent
        control = trial.control
        for scheme in ("dark", "light"):
            control.emulate_media(color_scheme=scheme)
            for width in (320, 375, 768, 1024, 1366):
                control.set_viewport_size(dict(width=width, height=900))
                assert control.evaluate("document.documentElement.scrollWidth <= innerWidth")
                expect(control.locator("#c-score")).to_contain_text("60점")
                if (scheme, width) in (("dark", 375), ("light", 1366)):
                    control.screenshot(path=output / f"desk-{width}.png", full_page=True)
        trial.smoke()
        if desk_review:
            _desk_activity(control, "피드백 없음", "피드백 없음")
            control.locator("#guided").uncheck()
            expect(control.locator("#seed-steps")).to_be_hidden()
            expect(control.locator("#example")).to_be_hidden()
            expect(control.locator("#a-score")).to_contain_text("60점")
            control.locator("#guided").check()
            expect(control.locator("#seed-steps")).to_be_visible()
        example = control.locator("#hint").inner_text()
        assert example and "41분" in example
        if learner_copy is None:
            control.locator("#kit").click()
            expect(control.locator("#status")).to_contain_text("Finder")
        assert not control.evaluate("async () => (await window.facultyAction('noop')).ok")

        def switch(role):
            control.bring_to_front()
            control.locator("#" + role).click()
            expect(control.locator("#status")).to_contain_text(run.live.PEOPLE[role])
            page = trial.views[role]
            expect(page.locator("body")).to_be_visible()
            return page

        def result(page):
            return page.locator(f'article[data-score-assignment="{trial.assignment}"]')

        teacher = switch("teacher")
        teacher.set_viewport_size(dict(width=1400, height=940))
        launch = teacher.get_by_test_id("case-batch-guidance")
        expect(launch).to_be_visible()
        with teacher.expect_popup() as opened:
            launch.click()
        tab = opened.value
        tab.set_viewport_size(dict(width=1366, height=920))
        tab.emulate_media(color_scheme="light")
        for role in ("a", "b"):
            tab.locator(".batch-list label").filter(has_text=run.live.SEATS[role]).click()
        tab.locator("textarea").fill(example)
        if scoped_followup:
            answer = tab.locator(".batch-choice").filter(has_text=run.live.SEATS["a"]).get_by_test_id("batch-answer")
            review = _open_local(tab, answer, trial.origin)
            assert review is not tab
            expect(review.locator("body")).to_contain_text(run.live.SEATS["a"])
            expect(review.locator("body")).to_contain_text("main.py")
            review.close()
            expect(tab.locator("textarea")).to_have_value(example)
            expect(tab.locator(".batch-list input:checked")).to_have_count(2)
        tab.locator(".batch-feedback").screenshot(path=output / "compose.png")
        tab.get_by_test_id("batch-preview").click()
        expect(tab.get_by_test_id("batch-publish")).to_have_text("2명에게 공개")
        tab.locator(".batch-feedback").screenshot(path=output / "confirm.png")
        tab.get_by_test_id("batch-publish").click()
        expect(tab.get_by_test_id("batch-success")).to_contain_text("2명")
        if scoped_followup:
            expect(tab.get_by_test_id("batch-followup")).to_be_visible()
            tab.locator(".batch-feedback").screenshot(path=output / "published.png")
        if check_followup:
            followup = _open_local(tab, tab.get_by_test_id("guidance-followup"), trial.origin)
            _audience(followup, trial, run.live.SEATS, improved=False)
            if followup is not tab:
                followup.close()
        if scoped_followup:
            focused = _open_local(tab, tab.get_by_test_id("batch-followup"), trial.origin)
            expect(focused.get_by_test_id("batch-followup-summary")).to_be_visible()
            _audience(focused, trial, run.live.SEATS, improved=False)
            expect(focused.locator('[data-filter="waiting"] strong')).to_have_text("2명")
            focused.locator("section.followup").screenshot(path=output / "focus-waiting.png")
        else:
            tab.close()
        teacher.bring_to_front()
        expect(teacher.get_by_test_id("submission-guidance").filter(
            has_text="피드백 확인 대기")).to_have_count(2, timeout=20_000)
        if desk_review:
            _desk_activity(control, "확인 대기", "확인 대기")
        for key in ("b", "c", "a"):
            page = switch(key)
            page.get_by_role("button", name="나중에 선택", exact=True).click()
            expect(page.locator("#research-dialog-heading")).to_have_count(0)
            panel = result(page).locator('[data-guidance="current"]')
            if key == "c":
                page.reload()
                expect(result(page).locator("dd").first).to_have_text("60 / 100점")
                expect(panel).to_have_count(0)
                assert example not in page.locator("body").inner_text()
                continue
            expect(panel).to_be_visible(timeout=25_000)
            panel.locator("[data-guidance-open]").click()
            expect(panel.locator("[data-guidance-message]")).to_have_text(example)
            if key == "a":
                panel.locator("[data-guidance-ack]").click()
                expect(panel.get_by_role("status")).to_contain_text("교수자에게 확인을 알렸습니다")
                panel.screenshot(path=output / "student.png")
        if desk_review:
            _desk_activity(control, "확인함", "확인 대기")
            page.bring_to_front()
        card = result(page)
        card.get_by_text("과제로 돌아가기", exact=True).click()
        get = page.get_by_test_id
        if learner_copy is not None:
            assert not guided and learner_copy.name == "main.py"
            assert learner_copy.read_bytes() == (trial.materials / "2-100.py").read_bytes()
            page.set_viewport_size(dict(width=1366, height=920))
            page.emulate_media(color_scheme="light")
            expect(get("web-submission-open")).to_have_text("웹에서 다시 제출")
            get("web-submission-open").click()
            get("web-submission-file").set_input_files(learner_copy)
            expect(get("web-submission-preview")).to_have_text(learner_copy.read_text(encoding="utf-8"))
            expect(get("web-submission-send")).to_be_disabled()
            expect(get("web-submission-confirm")).not_to_be_checked()
            get("web-submission-confirm").scroll_into_view_if_needed()
            page.screenshot(path=output / "upload.png", animations="disabled")
        elif guided:
            _revise_in_browser(page, trial, output, example)
        else:
            get("web-submission-open").click()
            get("web-submission-file").set_input_files(trial.materials / "2-100.py")
        get("web-submission-confirm").check()
        get("web-submission-send").click()
        expect(card.locator("dd").first).to_have_text("100 / 100점", timeout=60_000)
        expect(card.locator("dd").nth(1)).to_have_text("60 / 100점")
        expect(card.locator('[data-guidance="current"]')).to_have_count(0)
        if learner_copy is not None:
            card.screenshot(path=output / "scored.png", animations="disabled")
        # The learner already acknowledged this note. Only unanswered notes
        # belong in the latest receipt's reminder. Reopen the actual version.
        expect(card.locator('[data-guidance="previous"]')).to_have_count(0)
        page.locator("summary").filter(has_text="공식 제출 이력").click()
        page.locator('details[id^="history-"] > summary').filter(has_text="버전 1").click()
        prior = page.locator('[data-guidance="history"]')
        expect(prior).to_contain_text("확인한 교수자 피드백")
        prior.locator("[data-guidance-open]").click()
        expect(prior.locator("[data-guidance-message]")).to_have_text(example)
        control.bring_to_front()
        expect(control.locator("#a-score")).to_contain_text("2차 100점 · 이전 최고 60점")
        for student in ("b", "c"):
            expect(control.locator(f"#{student}-score")).to_have_text("1차 60점")
        control.screenshot(path=output / "retry.png", full_page=True)
        if scoped_followup:
            _focused_progress(focused, trial, run.live.SEATS, output)
            control.bring_to_front()
        if check_followup:
            _followup_after_retry(teacher, trial, run.live.SEATS, output)
            control.bring_to_front()
        if desk_review:
            saved = _synthetic_desk_review(trial, output)
        if guided:
            # A closed student window must not strand a presenter in a sign-in form.
            old = trial.views["a"]
            old.close()
            page = switch("a")
            assert page.context is not old.context
            consent = page.get_by_role("button", name="나중에 선택", exact=True)
            expect(result(page).locator("dd").first).to_have_text("100 / 100점", timeout=20_000)
            if consent.is_visible():
                consent.click()
            expect(result(page).locator("dd").nth(1)).to_have_text("60 / 100점")
            result(page).get_by_text("복습하러 가기", exact=True).click()
            reopen = page.get_by_test_id("restore-server-submission")
            expect(reopen).to_contain_text("버전 2")
            reopen.click()
            expect(page.get_by_test_id("practice-editor-code")).to_have_value(
                (trial.materials / "2-100.py").read_text(encoding="utf-8"), timeout=20_000)
            expect(page.get_by_test_id("practice-editor").locator("[data-guidance]")).to_have_count(0)
            control.bring_to_front()
            expect(control.locator("#a-score")).to_contain_text("2차 100점 · 이전 최고 60점")
            print("PASS · reopened student A in a fresh context, version 2 restored without version 1 feedback")
        if seat_cycle:
            _seat_cycle(trial, switch, result, run.live.SEATS, output)
            control.bring_to_front()
        if scoped_followup:
            _focused_finish(focused, trial, run.live.SEATS, output, seat_cycle, example if history else None)
            control.bring_to_front()
        if desk_review:
            _desk_activity(control, "변동 없음", "변동 없음")
            expect(control.locator("#a-score")).to_contain_text("3차 60점 · 이전 최고 100점")
            expect(control.locator("#a-activity")).not_to_contain_text("+40점")
            checks = control.evaluate("async () => (await window.facultyAction('progress')).checks")
            assert checks == [True, True, False, False]
            assert saved.exists()
        control.locator("#end").click()
        if desk_review:
            expect(control.locator("#end-files")).to_contain_text("진행 기록 1건")
            expect(control.locator("#review-warning")).to_be_hidden()
        control.locator("#confirm-end").click()
        assert not trial.active() and not trial.errors
    assert not root.exists()
    if desk_review:
        assert not saved.exists()
    assert set(build.glob("tls-class-*")) == before
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from feedback_rehearsal_guide import write_guide
    write_guide(output, output / "수업 시연 안내.html", followup=check_followup, guided=guided)
    if scoped_followup and seat_cycle:
        write_guide(output, output / "feedback.html", recipients=True, history=history)
    print("PASS · 3 initial submissions, feedback for A and B only, A acknowledged and improved to 100, cleanup")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions are required.")
    parser = ArgumentParser()
    parser.add_argument("--home", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--check-followup", action="store_true", help="Exercise post-feedback progress on a current build")
    parser.add_argument("--guided", action="store_true", help="Restore, compare, correct and submit in the portal, then inspect progress")
    parser.add_argument("--seat-cycle", action="store_true", help="Include guided practice and verify a third, lower score for each seat")
    parser.add_argument("--desk-review", action="store_true",
                        help="Run the seat cycle and verify disposable synthetic observations on the current desk")
    parser.add_argument("--scoped-followup", action="store_true", help="Check exact recipients and target-case outcomes")
    parser.add_argument("--history", action="store_true", help="Include desk review and reopen personal feedback in a fresh login")
    options = parser.parse_args()
    guided = options.guided or options.seat_cycle
    verify(options.home, options.evidence, check_followup=options.check_followup or guided,
           guided=guided, seat_cycle=options.seat_cycle, desk_review=options.desk_review,
           scoped_followup=options.scoped_followup, history=options.history)
