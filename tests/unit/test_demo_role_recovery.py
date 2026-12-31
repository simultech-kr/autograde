"""Recovery must be explicit, local to one synthetic role and failure-atomic."""
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from scripts import faculty_feedback_live as demo


@pytest.fixture
def classroom(monkeypatch):
    monkeypatch.setitem(demo.live.PEOPLE, "c", "학생 C")
    monkeypatch.setitem(demo.live.SEATS, "c", "990003")
    group = [dict(id="seed"), dict(id="other")]
    monkeypatch.setattr(demo, "lessons", Mock(return_value=group))
    trial = demo.FeedbackTrial.__new__(demo.FeedbackTrial)
    trial.origin = "https://127.0.0.1:58230"
    trial.address = trial.origin + "/__faculty_live"
    trial.control = NS(url=trial.address, main_frame=object(), is_closed=lambda: False)
    trial.browser = NS(is_connected=lambda: True)
    trial.deadline = trial.wall_limit = float("inf")
    trial.stopping, trial.check = False, True
    trial.admin = object()
    trial.course = "py101"
    trial.selected = trial.assignment = "seed"
    trial.prepared = ("pending", "lesson.zip", b"lesson")
    trial.tabs = {(role, key): Mock() for role in demo.live.PEOPLE for key in ("seed", "other", None)}
    trial.views = {role: trial.tabs[role, "seed"] for role in demo.live.PEOPLE}
    trial.contexts = {role: Mock() for role in demo.live.PEOPLE}
    trial.authenticate = Mock(return_value={"name": "temporary", "value": "must-not-return"})
    context = Mock()
    monkeypatch.setattr(demo.live, "new_context", Mock(return_value=context))
    page = context.new_page.return_value
    page.is_closed.return_value = False
    page.get_by_test_id.return_value.input_value.return_value = "seed"

    def navigate(dest):
        page.url = dest
        return NS(ok=True, url=dest)

    page.goto.side_effect = navigate
    return trial, {"page": trial.control, "frame": trial.control.main_frame}, context, page


@pytest.mark.parametrize("role", ["a", "b", "c", "teacher"])
def test_explicit_reopen_detaches_only_requested_shortcuts(classroom, role):
    trial, source, ctx, page = classroom
    existing_tabs, contexts = trial.tabs.copy(), trial.contexts.copy()
    reply = trial.action(source, "recover:" + role)
    assert reply == dict(ok=True, role=role, selected="seed", importing=False)
    trial.authenticate.assert_called_once_with(role)
    ctx.add_cookies.assert_called_once_with([trial.authenticate.return_value])
    assert trial.contexts[role] is ctx and trial.views[role] is page and trial.tabs[role, "seed"] is page
    ctx.close.assert_not_called()
    if role == "teacher":
        assert page.url.endswith("/app?course_key=py101&assignment_id=seed")
        page.get_by_test_id.assert_called_once_with("assignment-select")
    else:
        assert page.url.endswith("/app/student?course_key=py101&assignment=seed&view=scores")
        page.locator.return_value.get_by_text.assert_called_once_with(demo.live.SEATS[role], exact=True)
    for key, tab in existing_tabs.items():
        assert not tab.mock_calls
        if key[0] != role:
            assert trial.tabs[key] is tab and trial.contexts[key[0]] is contexts[key[0]]
        elif key[1] != "seed":
            assert key not in trial.tabs
    assert all(not value.mock_calls for value in contexts.values())
    assert trial.prepared == ("pending", "lesson.zip", b"lesson")


def test_reopen_second_lesson_and_teacher_import_with_no_selection(classroom):
    trial, source, _, page = classroom
    trial.selected = "other"
    assert trial.action(source, "recover:b")["ok"]
    assert page.url.endswith("/app/student?course_key=py101&assignment=other")
    page.locator.assert_called_with('article[data-assignment="other"]')
    trial.selected = None
    assert trial.action(source, "recover:a") == dict(ok=False, reason="selection")
    assert trial.action(source, "recover:teacher") == dict(ok=True, role="teacher", selected=None, importing=True)
    assert page.url.endswith("/courses/py101/instructor/assignments/import")
    assert trial.tabs["teacher", None] is page


def test_only_live_local_control_can_recover_known_role(classroom):
    trial, source, _, _ = classroom
    for command in ("recover:", "recover:owner", "recover:a:other", "recover:a\n", "recover:../a", "recover:990001"):
        assert not trial.action(source, command)["ok"]
    for bad in (dict(source, page=object()), dict(source, frame=object())):
        assert not trial.action(bad, "recover:a")["ok"]
    trial.selected = "archived"
    assert trial.action(source, "recover:a") == dict(ok=False, reason="selection")
    trial.selected = "seed"
    trial.recovering = True
    assert not trial.action(source, "recover:a")["ok"]
    trial.recovering = False
    trial.deadline = 0
    assert not trial.action(source, "recover:a")["ok"]
    trial.deadline = float("inf")
    trial.origin = "https://demo.example"
    assert not trial.action(source, "recover:a")["ok"]
    trial.authenticate.assert_not_called()


@pytest.mark.parametrize("fault", ["login", "cookie", "navigation", "redirect", "wrong-view", "closed",
                                   "unpublished", "changed", "expired"])
def test_failed_recovery_discards_only_new_context(classroom, fault):
    trial, source, ctx, page = classroom
    views, contexts, tabs = trial.views.copy(), trial.contexts.copy(), trial.tabs.copy()
    if fault == "login":
        trial.authenticate.side_effect = RuntimeError("never include details")
    elif fault == "cookie":
        ctx.add_cookies.side_effect = RuntimeError("never include details")
    elif fault == "navigation":
        page.goto.side_effect = TimeoutError("never include details")
    elif fault == "redirect":
        page.goto.side_effect = lambda _: NS(ok=True, url=trial.origin + "/instructor/login")
    elif fault == "wrong-view":
        page.get_by_test_id.return_value.input_value.return_value = "other"
    elif fault == "closed":
        page.is_closed.return_value = True
    elif fault == "unpublished":
        demo.lessons.side_effect = [[dict(id="seed")], []]
    elif fault == "changed":
        page.bring_to_front.side_effect = lambda: setattr(trial, "selected", "other")
    elif fault == "expired":
        page.bring_to_front.side_effect = trial.stop
    result = trial.action(source, "recover:teacher")
    assert result == dict(ok=False, reason="selection" if fault in ("changed", "unpublished") else "recovery")
    if fault == "login":
        demo.live.new_context.assert_not_called()
    else:
        ctx.close.assert_called_once_with()
    assert (trial.views, trial.contexts, trial.tabs) == (views, contexts, tabs)
    assert not trial.recovering
    assert all(not tab.mock_calls for tab in tabs.values())
