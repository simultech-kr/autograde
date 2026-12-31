"""Exercise instructor report filters and versioned grading evidence via installed HTTPS routes."""
from base64 import urlsafe_b64encode
from html import unescape
import json
import re

import check_rubric_installation as kit
from check_installed_shared_seat import IMAGE
import institution_capacity as ide


AUTHOR, PEER = "990001", "990002"
TITLE = "요금 계산 결과"
DRAFT = "경계값의 대여 요금을 비교합니다."


def _enable(demo, teacher, path):
    page = teacher.request(path)
    field = demo["field"]
    form = dict(csrf=field(page, "csrf"), revision=field(page, "revision"), state="on",
                b1_order="1", b1_title=TITLE, b1_prompt="입력과 결과를 설명하세요.", b1_required="yes")
    assert form["revision"] == "0"
    location = teacher.request(path, form=form, expected=(303,))
    assert location == path + "#report-status"


def _roster(viewer, path, group, selected, *, saved, submitted):
    page = viewer.request(path + "?progress=" + group).decode()
    panel = page.split('id="report-list"', 1)[1].split("</section>", 1)[0]
    assert "현재 수강생 2명" in panel and DRAFT not in panel
    counts = {name: int(n) for name, n in re.findall(r'data-progress="(\w+)"[^>]*>[^<]*<strong>(\d+)명', panel)}
    assert counts == dict(all=2, saved=saved, unsaved=2 - saved, submitted=submitted, missing=2 - submitted)
    assert f'data-progress="{group}" aria-current="true"' in panel
    assert {s for s in (AUTHOR, PEER) if s in panel} == selected
    return panel


def _report(portal, csrf, endpoint, action, **fields):
    response = portal.request(endpoint, form=dict(action=action, csrf=csrf, **fields))
    return response["result"]


def _save(seat, endpoint, prior, evidence=None):
    block, = prior["blocks"]
    assert block["title"] == TITLE
    attachment = dict(kind="submission", submission_id=evidence) if evidence else None
    raw = json.dumps([dict(block, markdown=DRAFT, evidence=attachment)], ensure_ascii=False).encode()
    saved = _report(seat.portal, seat.csrf, endpoint, "save", base=prior["head"],
                    template_version=str(prior["template_version"]),
                    blocks=urlsafe_b64encode(raw).decode().rstrip("="))
    assert saved["head"] == saved["commit"] != prior["head"]
    assert [s["commit"] for s in saved["history"]] == [saved["head"], *(s["commit"] for s in prior["history"])]
    return saved


def _review(teacher, path, current, first):
    rows = _roster(teacher, path, "submitted", {AUTHOR}, saved=1, submitted=1)
    link, = re.findall(r'href="(' + re.escape(path) + r'/[1-9]\d*)\?progress=submitted"', rows)
    latest = teacher.request(link + "?progress=submitted").decode()
    assert DRAFT in latest and '작성본 버전 3' in latest and current["head"][:12] in latest
    assert '공식 제출본 · 버전 2 · 60 / 100점' in latest
    assert f'href="{path}?progress=submitted#report-list"' in latest
    old = link + "/" + first["head"] + "?progress=submitted"
    assert f'href="{old}"' in latest
    previous = teacher.request(old).decode()
    assert '이전 버전을 보고 있습니다' in previous and '작성본 버전 2' in previous
    assert '공식 제출본 · 버전 1 · 100 / 100점' in previous and '60 / 100점' not in previous
    for html, version in ((latest, current), (previous, first)):
        source, = re.findall(r'<pre class="report-source"[^>]*><code>(.*?)</code></pre>', html, re.S)[1:]
        assert unescape(source) == version["blocks"][0]["evidence"]["source"]


def _peer(demo, app, pin, endpoint, commit, sid):
    portal, csrf = ide._login(demo, app.web, PEER, pin)
    try:
        blank = _report(portal, csrf, endpoint, "load")
        assert blank["student_key"] == PEER and not blank["history"] and not blank["submissions"]
        assert blank["blocks"][0]["markdown"] == ""
        for fields in (dict(action="version", commit=commit), dict(action="source", submission_id=sid)):
            problem = portal.request(endpoint, form=dict(csrf=csrf, **fields), expected=(404,))
            assert problem["error"]["code"] == "report_not_found"
    finally:
        portal.request("/student/api/logout", form=dict(csrf=csrf))


def check(app, demo, admin, teacher, base, course):
    """Run in an already started, fresh kit.Installation with the two scoped instructor sessions."""
    if not __debug__ or base != f"/courses/{course}/instructor" or not all(
            re.fullmatch(r"https://127\.0\.0\.1:[1-9]\d{0,4}", server.public_base_url)
            for server in (app.web, app.api)):
        raise ValueError("A loopback installation and enabled assertions are required")
    pins = {key: kit.enroll_one(demo, teacher, course, key) for key in (AUTHOR, PEER)}
    task = demo["publish"](teacher, base, course, kit._assignment_admin(app.root, IMAGE))
    path = f"{base}/assignments/{task}/reports"
    endpoint = f"/student/api/course/{course}/assignments/{task}/report"
    _enable(demo, teacher, path)
    _roster(teacher, path, "unsaved", {AUTHOR, PEER}, saved=0, submitted=0)
    root = app.source / "src/autograde/workshops/python_bicycle"
    starter = {"main.py": (root / "starter/main.py").read_bytes()}
    store = kit.BundleStore(app.stage / "client")
    seat = ide._connect(demo, starter, app.web, app.api, course, AUTHOR, pins[AUTHOR], task)
    try:
        blank = _report(seat.portal, seat.csrf, endpoint, "load")
        assert blank["student_key"] == AUTHOR and not blank["head"] and blank["editable"]
        current = _save(seat, endpoint, blank)
        assert not current["submissions"]
        _roster(teacher, path, "saved", {AUTHOR}, saved=1, submitted=0)
        _roster(teacher, path, "missing", {AUTHOR, PEER}, saved=1, submitted=0)
        previous = None
        versions = []
        for version, (filename, score) in enumerate((("solution.py", 100), ("partial.py", 60)), 1):
            source = (root / "instructor" / filename).read_bytes()
            sid, result = demo["submit"](seat.client, task, store, source)
            ide._verify(seat, course, task, sid, result["source_sha256"], score, previous, result, AUTHOR)
            previous = sid, score
            current = _save(seat, endpoint, current, sid)
            item = current["blocks"][0]["evidence"]
            assert (item["submission_id"], item["version"], item["score"], item["max_score"]) == (sid, version, score, 100)
            assert item["source"].encode() == source
            versions.append(current)
        _review(teacher, path, current, versions[0])
        _roster(teacher, path, "unsaved", {PEER}, saved=1, submitted=1)
        _roster(admin, path, "missing", {PEER}, saved=1, submitted=1)
    finally:
        ide._logout(seat)
    _peer(demo, app, pins[PEER], endpoint, current["head"], sid)
    return dict(report_progress=dict(enrolled=2, saved=1, submitted=1, versions=3, peer_isolated=True,
                                     linked_scores=[100, 60], filters_checked=True, teacher_history=True),
                latest=60, previous_best=100)
