"""Read the two-person class board on both isolated servers and after the next attempt.

The existing transfer lesson checks both 60-point exports on either side of the
move. Only the final check below needs a new instructor session and export.
All state stays in the existing synthetic guest, and no session is printed.
"""
import csv
from html import unescape
from io import StringIO
import re
import runpy
import time
from urllib.parse import parse_qs, urlencode, urlsplit


TITLE = "캠퍼스 자전거 대여료 계산하기"


def watch(teacher, base, assignment, phase):
    """Require agreement between initial HTML, live JSON and the pinned assignment."""
    if not __debug__ or phase not in ("before", "after", "resubmitted"):
        raise ValueError("Unknown board check")
    course = re.fullmatch(r"/courses/([a-z0-9_-]+)/instructor", base)[1]
    assert re.fullmatch(r"[A-Za-z0-9_-]+", assignment)
    # Both students redeem the assignment for field_content. Only the owner submits.
    counts = dict(enrolled=2, accepted=2, submitted=1, published=1, waiting=0, errors=0,
                  resubmitted=int(phase == "resubmitted"))
    assert f'href="{base}?view=board"' in teacher.request(base).decode()
    scopes = set()
    for selected in (None, assignment):
        query = urlencode(dict(assignment_id=selected)) if selected else ""
        html = teacher.request(base + "?view=board" + ("&" + query if selected else "")).decode()
        doc = teacher.request(base + "/overview/live" + ("?" + query if selected else ""))
        assert set(doc) == {"schema", "scope", "course", "selected", "total", "rows", "as_of"}
        assert doc["schema"] == "autograde.course-board.v1" and doc["course"] == course
        assert doc["selected"] == selected and type(doc["total"]) is int and doc["total"] == 1
        assert doc["scope"] and f'data-board-scope="{doc["scope"]}"' in html
        assert f'data-course="{course}" data-selected="{selected or ""}"' in html
        scopes.add(doc["scope"])
        row, = doc["rows"]
        assert set(row) == {"assignment", "title", "due", *counts}
        assert row["assignment"] == assignment and row["title"] == TITLE
        assert all(type(row[k]) is int and row[k] == v for k, v in counts.items())
        card = html.split("<div data-board-list>", 1)[1].split("</article>", 1)[0]
        assert f'data-assignment="{assignment}"' in card and TITLE in card
        assert "전체 제출 1명 / 2명" in card and "미제출 1명" in card
        for key in ("accepted", "resubmitted", "waiting", "published", "errors"):
            assert f'data-count="{key}">{counts[key]}명</dd>' in card
    assert len(scopes) == 2
    return True


def _final_scores(teacher, base, lessons):
    """Use only the export links issued by this instructor's authenticated page."""
    root = base + "/semester-results"
    for policy in ("latest", "best"):
        page = teacher.request(root + "?policy=" + policy).decode()
        links = []
        for text in re.findall(r'href="([^"]+)"', page):
            url = unescape(text)
            path = urlsplit(url)
            query = parse_qs(path.query)
            if path.path == root + "/grades.csv" and query.get("scope") == ["all"]:
                assert url.startswith(root + "/grades.csv?") and query["policy"] == [policy] and query["snapshot"]
                links.append(url)
        link, = links
        raw = teacher.request(link)
        header, owner, peer = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        assert len(owner) == len(peer) == 4
        assert header == ["학번", "이름", TITLE, "총점"]
        assert owner[0] == lessons["OWNER"] and float(owner[2]) == float(owner[3]) == 100
        assert peer[0] == lessons["OTHER"] and peer[2:] == ["", ""]
        assert lessons["NOTE"].encode() not in raw


def resubmitted(saved):
    """Called in boot_lesson.after while the verified private handover still exists."""
    if not __debug__:
        raise ValueError("Guest assertions must be enabled")
    lessons = runpy.run_path("transfer_lesson.py")
    lesson = lessons["load_lesson"]()
    assert lesson.guard() != saved["boot"] and saved["first"][1] == 60
    course = saved["course"]
    assert re.fullmatch(r"[a-z0-9_-]+", course)
    base = f"/courses/{course}/instructor"
    # The after-transfer login has already consumed a TOTP. Wait for a fresh
    # counter in the guest without changing the system clock or the handover.
    access = dict(saved["transfer"], counter=int(time.time()) // 30)
    teacher = lessons["instructor"](lesson, access, False)
    try:
        watch(teacher, base, saved["assignment"], "resubmitted")
        _final_scores(teacher, base, lessons)
    finally:
        cookie = teacher.headers["Cookie"]
        teacher.request("/instructor/logout", status=303, form=dict(csrf=lesson.field(teacher.request(base))))
    teacher.headers["Cookie"] = cookie
    denied = teacher.request(base + "/overview/live", status=401)
    assert "error" in denied and "rows" not in denied
    return True
