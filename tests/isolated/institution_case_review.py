"""Verify private Python drafts through the live HTTPS server on both installed releases."""
from math import isclose
import re
import time


TRANSITION = "python-case-review-r10.49.2-r10.49.3"


class CaseReview:
    def __init__(self):
        self.original = []
        self.decimal = []
        self.jobs = {}

    def exercise(self, table_draft, teacher, demo, course, phase):
        # Reopen by the original draft path. Do not resave or revalidate it.
        drafts = [self.original] if phase == "fresh" else [self.original, self.decimal]
        for saved in drafts:
            fractional = saved is self.decimal
            page = table_draft(teacher, demo, course, phase, saved, retained=True, fractional=fractional)
            path, _ = saved
            job, = re.findall(r"<p>작업 ([\w-]+) · 검증 버전 4 / 현재 4</p>", page)
            if phase == ("upgrade" if fractional else "fresh"):
                assert path not in self.jobs and job not in self.jobs.values()
                self.jobs[path] = job
            assert self.jobs[path] == job
            status = teacher.request(f"/courses/{course}/instructor/checks/{job}/status")
            assert status == dict(job_id=job, status="succeeded", revision=4, draft_revision=4)
            assert "아직 학생에게 공개되지 않았습니다" in page
            assert ("data-saved-case-review" in page) == (phase == "upgrade")
            if phase == "upgrade":
                summary = ("테스트 3개 · 서로 다른 입력 3개 · 공개 0.1점 · 비공개 0.9점" if fractional else
                           "테스트 2개 · 서로 다른 입력 2개 · 공개 60점 · 비공개 40점")
                assert f"<p data-case-saved-summary>{summary}</p>" in page
            rows = re.findall(r"<tr><td>(정답|오답)</td><td>([^<]+)</td><td>([^<]+)</td><td>통과</td></tr>", page)
            assert [role for role, _, _ in rows] == ["정답", "오답"]
            for (_, expected, actual), score in zip(rows, (1, 0.3) if fractional else (100, 60)):
                assert float(expected) == score and isclose(float(actual), score, rel_tol=0, abs_tol=1e-12)
            # Leave room in the shared HTTPS request budget before the next draft.
            time.sleep(.5)
        if phase != "fresh":
            assert len(self.jobs) == 2
            print("Python case review verified ·", phase, flush=True)
