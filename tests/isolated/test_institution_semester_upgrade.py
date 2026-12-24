"""Exercise the private semester schedule through an adjacent upgrade and rollback over HTTPS."""
import re
import time

import pytest

import test_python_institution_install as installation


_R1022 = "23f6801483cf242c9c9b06d29d9c11912bea3129174ee2d6ca828fb84c4fec70"
_R1041 = "b366d72ac9eeeec0a0398a2a471b9802202832b58af788bf35089c7497932844"


def test_semester_schedule_round_trip(request, isolated_image, monkeypatch, tmp_path):
    option = request.config.getoption
    if not option("--rehearse-institution-install") or not all(
        option(name) for name in ("--candidate-archive", "--candidate-sha256",
                                  "--upgrade-from-archive", "--upgrade-from-sha256")
    ):
        pytest.skip("Requires an explicit semester installation rehearsal and both trusted hashes")
    if option("--institution-class-size"):
        pytest.skip("Run separately from the capacity test")

    original_draft = installation._table_draft
    # Assert the expected capabilities of the pinned old release independently
    # of what the live page happens to render. R10.21 had no batch validation.
    previous = option("--upgrade-from-sha256")
    supports_batch = previous in {_R1022, _R1041}
    original_grades = installation._check_grade_files
    phases = []
    state = {}

    def schedule(teacher, demo, course, phase, saved):
        original_draft(teacher, demo, course, phase, saved)
        if phase != "fresh":
            return
        field = demo["field"]
        path = f"/courses/{course}/instructor/assignments/semester"
        new = teacher.request(f"/courses/{course}/instructor/assignments/new")
        form = dict(csrf=field(new, "csrf"), creation_key=field(new, "creation_key"),
                    lesson_08="08-grid", lesson_10="10-summary",
                    term_start="2031-03-04T09:10", term_due="2031-03-04T10:00")
        preview = teacher.request(path, form=form)
        assert b"data-term-schedule" in preview
        form.update(term_stage="review", start_08=form["term_start"], due_08=form["term_due"],
                    start_10="2031-03-18T09:10", due_10="2031-03-18T10:00")
        teacher.request(path, form=form, expected=(303,))
        state.update(course=course, path=path, field=field)
        check(teacher, phase)

    def check(teacher, phase):
        path, field = state["path"], state["field"]
        def lesson_card(html, num):
            return html.split(f'data-term-lesson="{num}"', 1)[1].split("</li>", 1)[0]

        page = teacher.request(path).decode()
        assert ("data-check-review" in page) == (phase == "upgrade" or supports_batch)
        if previous == _R1041:
            # Matching dates alone would also pass if the switch silently
            # recreated a pair of drafts. Check the originals before grading.
            assert re.findall(r'data-term-lesson="(\d+)"', page) == ["08", "10"]
            drafts = {}
            for num in ("08", "10"):
                card = lesson_card(page, num)
                url, = re.findall(r'href="([^"]+)"', card)
                assert url.startswith(f'/courses/{state["course"]}/instructor/drafts/')
                assert 'data-term-revision="1"' in card
                drafts[num] = url.split("?", 1)[0]
                if phase == "upgrade":
                    assert "검증 전" in card
            assert drafts["08"] != drafts["10"]
            if phase == "fresh":
                state["drafts"] = drafts
            else:
                assert drafts == state["drafts"]
        if phase == "upgrade":
            review = teacher.request(path + "?checks=review")
            assert field(review, "check_08") and field(review, "check_10")
            teacher.request(path, form=dict(csrf=field(review, "csrf"), trusted_code="yes",
                            term_stage="validate", check_10=field(review, "check_10")), expected=(303,))
            limit = time.monotonic() + 90
            while True:
                page = teacher.request(path).decode()
                current = lesson_card(page, "10")
                if "검증 통과" in current:
                    break
                assert time.monotonic() < limit and "검증 실패" not in current
                time.sleep(1)
        for num, day in (("08", "04"), ("10", "18")):
            card = lesson_card(page, num)
            assert f"2031-03-{day} 09:10" in card and f"2031-03-{day} 10:00" in card
            assert "/drafts/" in card and "초안" in card
            expected = "검증 전" if phase == "fresh" or num == "08" else "검증 통과"
            assert expected in card
        phases.append(phase)
        print("Private semester ·", phase, "two dates, drafts and selected validation verified", flush=True)

    def grades(teacher, course, policy, *args, **kwargs):
        original_grades(teacher, course, policy, *args, **kwargs)
        if course == state.get("course") and policy == "best":
            check(teacher, "upgrade" if len(phases) == 1 else "rollback")

    monkeypatch.setattr(installation, "_table_draft", schedule)
    monkeypatch.setattr(installation, "_check_grade_files", grades)
    installation.test_python_institution_from_clean_archive(request, isolated_image, tmp_path)
    assert phases == ["fresh", "upgrade", "rollback"]
