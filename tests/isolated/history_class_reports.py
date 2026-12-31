"""Exercise report links outside the timed submission waves of the private 40-seat trial."""
from html import unescape
import re
from types import SimpleNamespace

import installed_report_progress as progress
from institution_web_capacity import WebSeat


class Reports:
    """Keep private evidence in memory. Recheck via the instructor alone after restoration."""

    def __init__(self, demo, teacher, base, task, roster, seats):
        assert __debug__ and base == f"/courses/{task.course}/instructor"
        assert len(roster) == len(seats) == 40 and not any(roster.values())
        assert all(re.fullmatch(r"998\d{3}", key) for key in roster)
        self._roster = roster
        self._path = f"{base}/assignments/{task.assignment}/reports"
        scope = f"/student/api/course/{task.course}/assignments/{task.assignment}"
        self._endpoint = scope + "/report"
        self._authors = {}
        self._versions = {}
        progress._enable(demo, teacher, self._path)
        for index, website in ((1, False), (20, True)):
            key = list(roster)[index]
            assert isinstance(seats[index], WebSeat) is website
            portal = seats[index].portal
            view = portal.request(scope)["result"]
            assert view["student_key"] == key and view["assignment_scope"] == task.assignment
            seat = SimpleNamespace(portal=portal, csrf=view["csrf"])
            blank = progress._report(portal, seat.csrf, self._endpoint, "load")
            assert blank["student_key"] == key and blank["editable"] and not blank["head"]
            draft = progress._save(seat, self._endpoint, blank)
            assert not draft["submissions"] and draft["blocks"][0]["evidence"] is None
            self._authors[key] = seat
            self._versions[key] = [draft]
        self._filters(teacher, submitted=False)

    def _filters(self, teacher, *, submitted):
        keys, writers = set(self._roster), set(self._authors)
        groups = dict(saved=writers, unsaved=keys - writers,
                      submitted=keys if submitted else set(), missing=set() if submitted else keys)
        links = {}
        for group, expected in groups.items():
            page = teacher.request(self._path + "?progress=" + group).decode()
            panel = page.split('id="report-list"', 1)[1].split("</section>", 1)[0]
            assert "현재 수강생 40명" in panel and progress.DRAFT not in panel
            assert f'data-progress="{group}" aria-current="true"' in panel
            counts = re.findall(r'data-progress="(\w+)"[^>]*>[^<]*<strong>(\d+)명', panel)
            assert {name: int(n) for name, n in counts} == dict(all=40, **{k: len(v) for k, v in groups.items()})
            # All 40 fit on the first page. Inspect each row, not just the filter badges.
            body = panel.partition('<tbody role="rowgroup">')[2].partition('</tbody>')[0]
            rows = re.findall(r'<tr role="row">(.*?)</tr>', body, re.S)
            assert len(rows) == len(expected)
            seen = set()
            for row in rows:
                key, = re.findall(r'<div class="cell-value">(?:[^<]*\()?(998\d{3})\)?</div>', row)
                assert key in expected and key not in seen
                seen.add(key)
                assert (">접수</span>" if submitted else ">미제출</span>") in row
                if key in writers:
                    assert f"저장 · 버전 {len(self._versions[key])}<" in row
                    if group == "saved":
                        link, = re.findall(r'aria-label="' + key + r' 작성본 보기" href="(' +
                                           re.escape(self._path) + r'/[1-9]\d*)\?progress=saved"', row)
                        links[key] = link
                else:
                    assert ">미저장</div>" in row and "작성본 보기" not in row
            assert seen == expected
        assert set(links) == writers and len(set(links.values())) == 2
        return links

    def linked(self, teacher, version):
        """Attach each student's own published code, retaining the previous Git commit."""
        assert version in (1, 2) and all(len(attempts) == version for attempts in self._roster.values())
        for key, seat in self._authors.items():
            versions = self._versions[key]
            assert len(versions) == version
            sid, score, _, raw = self._roster[key][-1]
            saved = progress._save(seat, self._endpoint, versions[-1], sid)
            item = saved["blocks"][0]["evidence"]
            assert (item["submission_id"], item["version"], item["score"], item["max_score"]) == (
                sid, version, score, 100)
            assert item["source"].encode() == raw
            versions.append(saved)
        self._filters(teacher, submitted=True)

    def review(self, teacher):
        links = self._filters(teacher, submitted=True)
        for key, link in links.items():
            versions, attempts = self._versions[key], self._roster[key]
            assert len(versions) == 3 and len(attempts) == 2
            latest = teacher.request(link + "?progress=saved").decode()
            assert f'href="{self._path}?progress=saved#report-list"' in latest
            for number, saved in enumerate(versions, 1):
                commit = saved["head"]
                assert re.fullmatch("[0-9a-f]{40}", commit)
                if number == 3:
                    page = latest
                else:
                    url = link + "/" + commit + "?progress=saved"
                    assert f'href="{url}"' in latest
                    page = teacher.request(url).decode()
                    assert "이전 버전을 보고 있습니다" in page
                assert re.search(r'<strong>(?:[^<]*\()?' + key + rf'\)?</strong> · 작성본 버전 {number}', page)
                assert f"Git <code>{commit[:12]}</code>" in page
                blocks = re.findall(r'<pre class="report-source"[^>]*><code>(.*?)</code></pre>', page, re.S)
                assert unescape(blocks[0]) == progress.DRAFT
                if number == 1:
                    assert len(blocks) == 1 and "공식 제출본 · 버전" not in page
                    continue
                _, score, _, raw = attempts[number - 2]
                assert f"공식 제출본 · 버전 {number - 1} · {score} / 100점" in page
                assert len(blocks) == 2 and unescape(blocks[1]).encode() == raw

    def peer_check(self):
        """Two identical drafts may share a commit ID. Use the distinct, linked versions."""
        for key, seat in self._authors.items():
            peer, = set(self._authors) - {key}
            commit = self._versions[peer][-1]["head"]
            assert commit != self._versions[key][-1]["head"]
            sid = self._roster[peer][-1][0]
            for fields in (dict(action="version", commit=commit), dict(action="source", submission_id=sid)):
                reply = seat.portal.request(self._endpoint, form=dict(csrf=seat.csrf, **fields), expected=(404,))
                assert reply["error"]["code"] == "report_not_found"
