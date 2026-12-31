"""Each synthetic student's original and replacement must lead to their own source."""
from html import escape
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

MODULE = Path(__file__).resolve().parents[1] / "isolated" / "portal_review_returns.py"
verify = run_path(str(MODULE))["verify_navigation"]
TRIAL = SimpleNamespace(course="s-2", assignment="a-b")
HOME = "/app?course_key=s-2&assignment_id=a-b&status=published&sort=student"
QUERY = "?assignment_id=a-b&status=published&sort=student"


class Teacher:
    def __init__(self, fault=None):
        self.visited = []
        self.fault = fault

    def request(self, path):
        self.visited.append(path)
        if path == HOME:
            return b"" if self.fault == "missing" else b"/app/_next/static/chunks/app/page-abc"
        receipt = urlsplit(path).path
        if receipt.endswith("/files/0"):
            parent = receipt.removesuffix("/files/0")
            if self.fault == "previous" and parent.endswith("-2"):
                parent = parent[:-2] + "-1"
            anchor = b"" if self.fault == "no-source" else b'<main id="review-source">'
            return f'<a data-parent-link href="{escape(parent+QUERY)}">'.encode() + anchor
        home = HOME
        if self.fault == "filter":
            home = HOME.replace("published", "queued")
        if self.fault == "foreign":
            home = "https://example.invalid" + HOME
        parent = f'<a data-parent-link href="{escape(home)}">'
        source = f'<a href="{escape(receipt+"/files/0"+QUERY)}#review-source">'
        return ((2 if self.fault == "duplicate" else 1) * parent +
                ("" if self.fault == "link" else source)).encode()


def roster(n=20):
    return {student: [(f"sub_{student}-{i}", 60 if i == 1 else 100) for i in (1, 2)] for student in range(n)}


def test_all_forty_submissions_are_checked_independently():
    teacher = Teacher()
    assert verify(teacher, TRIAL, roster()) == 40
    assert len(teacher.visited) == len(set(teacher.visited)) == 81
    assert teacher.visited[0] == HOME
    for path in teacher.visited[1:]:
        assert path.startswith("/courses/s-2/instructor/submissions/sub_") and path.endswith(QUERY)


@pytest.mark.parametrize("fault", ["missing", "previous", "no-source", "filter", "foreign", "duplicate", "link"])
def test_wrong_context_fails_without_following_redirected_parent(fault):
    teacher = Teacher(fault)
    with pytest.raises(AssertionError):
        verify(teacher, TRIAL, roster())
    assert all(p.startswith("/") and "example.invalid" not in p for p in teacher.visited)


@pytest.mark.parametrize("pair", [[("sub1",)], [("sub1",), ("sub1",)], [("a/b",), ("sub2",)]])
def test_malformed_or_replayed_receipts_cannot_count_for_two_attempts(pair):
    with pytest.raises(AssertionError):
        verify(Teacher(), TRIAL, {1: pair})
