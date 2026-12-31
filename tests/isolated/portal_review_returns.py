"""Check both receipts per synthetic seat after timing the submission waves."""
from html import unescape
from urllib.parse import urlencode
import re

import pytest


def _parent(page):
    links = re.findall(r'data-parent-link href="([^"]+)"', page)
    if len(links) != 1:
        raise AssertionError("Expected exactly one parent link")
    return unescape(links[0])


def verify_navigation(teacher, trial, roster):
    # Use only server-issued IDs from the synthetic roster. Never follow a
    # response-provided URL or print a student's search, name or source.
    query = dict(assignment_id=trial.assignment, status="published", sort="student")
    home = "/app?" + urlencode(dict(course_key=trial.course, **query))
    if b"/app/_next/static/chunks/app/page-" not in teacher.request(home):
        raise AssertionError("Missing instructor results page")
    verified = set()
    for pair in roster.values():
        if len(pair) != 2:
            raise AssertionError("Expected one submission and one resubmission")
        for record in pair:
            sid = record[0]
            if sid in verified or not re.fullmatch(r"[a-zA-Z0-9_-]+", sid):
                raise AssertionError("Missing or repeated receipt")
            base = f"/courses/{trial.course}/instructor/submissions/{sid}"
            receipt = base + "?" + urlencode(query)
            source = base + "/files/0?" + urlencode(query)
            html = teacher.request(receipt).decode()
            if _parent(html) != home or source + "#review-source" not in unescape(html):
                raise AssertionError("Review did not retain the current result filters")
            detail = teacher.request(source).decode()
            if _parent(detail) != receipt or 'id="review-source"' not in detail:
                raise AssertionError("Source does not lead back to the selected submission")
            verified.add(sid)
    return len(verified)


@pytest.fixture(autouse=True)
def review_returns(monkeypatch, request):
    import institution_web_capacity as web

    seats_expected = request.config.getoption("--institution-web-class-size")
    original = web._retained_guidance
    completed = []

    def checked(teacher, seats, trial, roster, confirmed):
        result = original(teacher, seats, trial, roster, confirmed)
        if not seats_expected or len(roster) != seats_expected:
            raise AssertionError("Classroom size does not match the review sample")
        completed.append(verify_navigation(teacher, trial, roster))
        return result

    monkeypatch.setattr(web, "_retained_guidance", checked)
    yield
    if completed != [2 * seats_expected]:
        raise AssertionError("Incomplete navigation checks for classroom submissions")
