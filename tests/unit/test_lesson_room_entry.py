"""Instructor shortcuts must take the selected lesson through the scoped classroom gateway."""
from html.parser import HTMLParser
from types import SimpleNamespace

import pytest

from autograde import instructor_course_board as board
from autograde.instructor_course_start import open_lessons
from autograde.platform_state import PlatformNotFound


COURSE = dict(course_key="lab_02", code="LAB", status="active", revision=3)
BASE = "/courses/lab_02/instructor"
SESSION = {"sid": "private-session"}


class Links(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.rooms = []
        self.feed(body)

    def handle_starttag(self, tag, attrs):
        link = dict(attrs)
        if tag == "a" and "/classroom?" in link.get("href", ""):
            self.rooms.append((link["href"], link["aria-label"]))


def catalog(*tasks, enrolled=2):
    rows = [
        dict(assignment_id=task, title='정수 <합> & "차"', title_context=f"과제 {i} · 마감일 미설정",
             due_at=None, enrolled=enrolled, submitted_students=0, accepted_students=0,
             resubmitted_students=0, published_students=0, waiting=0, errors=0)
        for i, task in enumerate(tasks, 1)
    ]
    return dict(count=len(rows), items=rows, generated_at="2026-01-01T00:00:00Z")


def board_view(data, *, selected=None, course=COURSE, current=COURSE, results=True):
    def read(key, *, include_progress, assignment_id):
        assert key == "lab_02" and not include_progress and assignment_id == selected
        return data

    web = SimpleNamespace(catalog=SimpleNamespace(course_overview=read), secret=b"x" * 32,
                          dashboard_service=results, submissions=None, _base=lambda _: BASE)
    form = {"view": "board"}
    if selected:
        form["assignment_id"] = selected
    return board.page(web, course, SESSION, form, lambda: current)[1]


@pytest.mark.parametrize("results", [False, True])
def test_same_title_lessons_link_to_exact_room_from_both_surfaces(results):
    tasks = ("task-A_1", "b" * 128)
    data = catalog(*tasks)
    expected = [(f"{BASE}/classroom?assignment_id={task}", f'과제 {i} · 정수 <합> & "차" 실습 교실 열기')
                for i, task in enumerate(tasks, 1)]
    for body in (open_lessons(BASE, data, "09:00", results=results), board_view(data, results=results)):
        assert Links(body).rooms == expected
        assert ("/submissions?" in body) is results
        assert "private-session" not in body and "<합>" not in body and "/app/classroom" not in body
    pinned = board_view(catalog(tasks[0]), selected=tasks[0], results=results)
    assert Links(pinned).rooms == expected[:1]


@pytest.mark.parametrize("data", [
    catalog(), catalog("empty", enrolled=0), catalog("v1.2", "cli:1", "x" * 129, "a?student=someone"),
])
def test_no_room_target_for_empty_or_incompatible_rows(data):
    for body in (open_lessons(BASE, data, "09:00", results=True), board_view(data)):
        assert not Links(body).rooms


def test_board_routes_each_legacy_key_only_to_gateways_that_accept_it():
    data = catalog("_classroom", "-lab", "results.v1", "results:2", "other?key")
    body = board_view(data).split("<template>")[0]
    assert [url for url, _ in Links(body).rooms] == [
        BASE + "/classroom?assignment_id=_classroom",
        BASE + "/classroom?assignment_id=-lab",
    ]
    for key in ("_classroom", "-lab"):
        assert f"view=board&amp;assignment_id={key}" not in body
        assert f"/submissions?assignment_id={key}" not in body
    for key in ("results.v1", "results%3A2"):
        assert f"/submissions?assignment_id={key}" in body
    assert "other?key" not in body


def test_board_guards_course_status_and_rechecks_authority_before_exposing_links():
    for status in ("archived", "preparation"):
        with pytest.raises(PlatformNotFound):
            board_view(catalog("task"), course=dict(COURSE, status=status))
    with pytest.raises(PlatformNotFound):
        board_view(catalog("task"), current=None)
    assert not Links(board_view(catalog(), selected="expired")).rooms
