"""Download-only instructor rehearsal materials and the two independent disclosure states."""
from html.parser import HTMLParser
from types import SimpleNamespace

import pytest

from autograde import instructor_trial as trial
from autograde.instructor_identity import InstructorPrincipal
from autograde.instructor_portal import STYLE, portal_home
from autograde.instructor_trial_files import build_files


class Markup(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.tags = []
        self.feed(body)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def controller(role="admin", *, grants=(), courses=()):
    principal = None if role is None else InstructorPrincipal(
        "synthetic", "operator", "교수자", role, 1, frozenset(grants))
    return SimpleNamespace(
        principal=principal, gradebook=object(), student_materials=object(),
        assignments=SimpleNamespace(python_enabled=True),
        courses=SimpleNamespace(management_overview=lambda: courses),
        next_ui_policy=lambda: frozenset(), _base=lambda c: "/courses/" + c["course_key"] + "/instructor",
    )


@pytest.mark.parametrize("role,grants,allowed", [
    ("admin", (), True), (None, (), True), ("instructor", ("lab",), True),
    ("instructor", (), False), ("assistant", ("lab",), False), ("evaluator", ("lab",), False),
    ("unrecognized", ("lab",), False),
])
def test_kit_and_all_download_links_are_hidden_without_authoring_rights(role, grants, allowed):
    web = controller(role, grants=grants)
    assert trial.can_offer_kit(web) is allowed
    _, body = portal_home(web, {})
    assert ('data-testid="instructor-trial-kit"' in body) is allowed
    assert ("/instructor/trial-kit" in body) is allowed
    assert ("990001" in body) is allowed


@pytest.mark.parametrize("feature", ["assignments", "student_materials", "gradebook", "python"])
def test_incomplete_installations_do_not_offer_inapplicable_steps(feature):
    web = controller()
    if feature == "python":
        web.assignments.python_enabled = False
    else:
        setattr(web, feature, None)
    assert not trial.can_offer_kit(web)
    assert "instructor-trial-kit" not in portal_home(web, {})[1]


def test_first_use_is_prominent_and_search_or_course_cards_keep_priority():
    key = 'data-testid="instructor-trial-kit"'
    _, first = portal_home(controller(), {})
    assert key + " open" in first
    assert first.index("교과목·분반 등록") < first.index(key)
    for query in ({"q": "missing"}, {"status": "archived"}):
        assert key + ">" in portal_home(controller(), query)[1]
    web = controller(courses=[dict(code="code", course_key="lab", name="새 수업", status="preparation",
                                   active_students=0, active_assignments=0, submitted=0, waiting=0, errors=0)])
    _, populated = portal_home(web, {})
    assert populated.index("수업 열기") < populated.index(key + ">")
    assert key + ">" in portal_home(web, {"q": "missing"})[1]
    assert trial.KIT_STYLE in STYLE


@pytest.mark.parametrize("offline", [False, True])
def test_downloads_are_fixed_read_only_and_disconnected_from_production_courses(offline):
    body = trial.kit_body(offline=offline)
    tags = Markup(body).tags
    links = [attrs for tag, attrs in tags if tag == "a"]
    assert not {"script", "style", "input", "form", "button", "iframe"} & {tag for tag, _ in tags}
    assert all("download" in item for item in links)
    assert not any(k.lower().startswith("on") for _, attrs in tags for k in attrs)
    base = "/instructor/trial-kit"
    expected = list(build_files())
    if not offline:
        expected = [base] + [base + "?file=" + name for name in expected]
    assert [item["href"] for item in links] == expected
    for phrase in ("빈 분반", "성적표가 교체", "990001.pdf", "990002.pdf", "두 좌석으로 수업 점검하기",
                   "최신 60점", "이전 최고 100점", "과제 미제출", "중간고사 72점", "중간고사 98점",
                   "개인 확인 문구", "교수자 메모", "SEAT_ALPHA", "SEAT_BRAVO", "로그아웃"):
        assert phrase in body
    assert all(phrase not in body for phrase in ("main.py", "print(", "FACULTY_ONLY", "/courses/", "csrf"))
