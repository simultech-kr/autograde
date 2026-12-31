"""Guest probe for the authenticated course board before and after each official submission."""


def watch(instructor, base, assignment, accepted, attempts):
    submitted, repeated = int(attempts > 0), int(attempts > 1)
    counts = dict(enrolled=1, accepted=accepted, submitted=submitted, resubmitted=repeated,
                  published=submitted, waiting=0, errors=0)
    assert f'href="{base}?view=board"' in instructor.request(base).decode()
    course = base.split("/")[2]
    scopes = set()
    for selected in (None, assignment):
        query = urlencode(dict(assignment_id=selected)) if selected else ""
        html = instructor.request(base + "?view=board" + ("&" + query if selected else "")).decode()
        doc = instructor.request(base + "/overview/live" + ("?" + query if selected else ""))
        assert set(doc) == {"schema", "scope", "course", "selected", "total", "rows", "as_of"}
        assert doc["schema"] == "autograde.course-board.v1" and doc["course"] == course
        assert doc["selected"] == selected and doc["total"] == 1
        assert doc["scope"] and f'data-board-scope="{doc["scope"]}"' in html
        scopes.add(doc["scope"])
        row, = doc["rows"]
        assert set(row) == {"assignment", "title", "due", *counts}
        assert row["assignment"] == assignment and row["title"] == "캠퍼스 자전거 대여료 계산하기"
        assert all(type(row[k]) is int and row[k] == v for k, v in counts.items())
        card = html.split("<div data-board-list>", 1)[1].split("</article>", 1)[0]
        assert f'data-assignment="{assignment}"' in card and row["title"] in card
        assert f"전체 제출 {submitted}명 / 1명" in card
        assert ("전원 제출" if submitted else "미제출 1명") in card
        for key in ("accepted", "resubmitted", "waiting", "published", "errors"):
            assert f'data-count="{key}">{counts[key]}명</dd>' in card
    assert len(scopes) == 2
    return counts


def logout_and_verify(instructor, base):
    # Reuse the old browser cookie to confirm revocation, not just removal from the browser.
    csrf = field(instructor.request(base))
    previous = instructor.headers["Cookie"]
    instructor.request("/instructor/logout", status=303, form=dict(csrf=csrf))
    instructor.headers["Cookie"] = previous
    result = instructor.request(base + "/overview/live", status=401)
    assert "error" in result and "rows" not in result
