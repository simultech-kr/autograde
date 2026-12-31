"""Watch the same receipt in the real Mac editor and through the installed server's API.

Use the archive's wheel and Next build on loopback, with a dedicated synthetic
class. Hold the second grader before it starts, never change clocks or scores.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
from urllib.parse import urlsplit

import pytest

from test_python_https_classroom import classroom_tls, faculty  # noqa: F401
import test_python_mac_desktop as desktop
from test_mac_seat_turnover import workbench


def _pending(page, receipt, earlier, *, slow):
    """Read all fields in one render. A poll can replace either webview."""
    from playwright.sync_api import Error

    for frame in page.frames:
        try:
            view = frame.evaluate("""() => {
                const status = document.querySelector('body > p[role=status]');
                if (!status?.getClientRects().length) return null;
                const value = s => document.querySelector(s)?.textContent;
                return { notice: status.innerText, id: value('body > .hint'),
                    step: value('.steps [aria-current=step]'), current: value('section .score'),
                    earlier: value('.previous-best p'), prior: value('.previous-best summary'),
                    guidance: value('section[aria-label="채점 결과 요약"]') };
            }""")
            if not view or receipt not in (view["id"] or "") or view["step"] != "채점 대기":
                continue
            assert view["current"] == "점수 미확정"
            assert "다시 제출할 필요는 없습니다" in view["guidance"]
            assert earlier in (view["earlier"] or "") and "60 / 100점" in (view["prior"] or "")
            text = view["notice"]
            if slow and not ("1분 이상 같은 상태" in text and "약 15초 간격" in text):
                continue
            if not slow and "약 3초 간격" not in text:
                continue
            assert re.fullmatch(r"(1분 이상 같은 상태입니다\. )?약 (3|15)초 간격으로 이 접수번호의 결과를 자동 확인합니다\.", text)
            element = frame.locator('body > p[role=status]')
            assert element.inner_text(timeout=2000) == text
            return element.screenshot(timeout=3000)
        except Error as error:
            if not frame.is_detached() and "Execution context was destroyed" not in str(error):
                raise
    return None


def test_mac_progress(classroom_tls, request, monkeypatch, tmp_path):
    supplied = request.config.getoption("--mac-ide-app")
    if not (supplied and request.config.getoption("--mac-ide-gui")
            and request.config.getoption("--classroom-long-wait") and sys.platform == "darwin"):
        pytest.skip("Requires the installed Mac progress rehearsal")
    import autograde
    from autograde.platform_service import StudentPlatformService
    from playwright.sync_api import sync_playwright
    from installed_mac_seat import _seat

    resources = Path(supplied).resolve(strict=True) / "Contents/Resources"
    assert json.loads((resources / "autograde/bundle.json").read_bytes())["extensionVersion"] == "0.5.42"
    server = Path(request.config.getoption("--classroom-next")).resolve(strict=True).parents[1]
    assert Path(autograde.__file__).resolve().is_relative_to(server / ".venv")
    evidence = Path(os.environ["AUTOGRADE_MAC_PROGRESS"])
    evidence.mkdir(mode=0o700)
    demo, proxy, session, teacher, base = classroom_tls
    web, api, course, _, pins, admin, _ = session
    assert all(urlsplit(s.public_base_url).hostname == "127.0.0.1" for s in (web, api))
    assignment = demo["publish"](teacher, base, course, admin)
    processor = web.readiness_check.workers[0].registry.processor(course)
    gate, queued = threading.Event(), threading.Event()
    original, status = processor._grade, StudentPlatformService.get_submission
    captures, pending, checks = {}, [], []

    def paused(record):
        pending.append(record.submission_id)
        queued.set()
        assert gate.wait(165), "UI did not confirm the pending receipt"
        return original(record)

    def reading(self, access_token, submission_id):
        result = status(self, access_token, submission_id)
        if pending and submission_id == pending[0] and not gate.is_set():
            checks.append(time.monotonic())
        return result

    with _seat() as seat, sync_playwright() as pw:
        with workbench(pw, resources, seat, tmp_path, web, api, ca=proxy.ca_path.resolve()) as page:
            entry, editor = desktop._receive(page, seat, lambda: demo["claim"](
                web, course, "990001", pins["990001"], assignment))
            first = desktop._submit(page, editor, entry, "partial.py", ["60 / 100점"], None, None)
            monkeypatch.setattr(processor, "_grade", paused)
            monkeypatch.setattr(StudentPlatformService, "get_submission", reading)

            def observe(page):
                desktop._until(page, queued.is_set, "second submission queued")
                assert len(pending) == 1 and pending[0] != first
                for slow in (False, True):
                    raw = desktop._until(page, lambda: _pending(page, pending[0], first, slow=slow),
                                         "extended wait notice" if slow else "initial wait notice", seconds=85)
                    name = "slow.png" if slow else "waiting.png"
                    with (evidence / name).open("xb") as stream:
                        stream.write(raw)
                    captures[name] = sha256(raw).hexdigest()
                desktop._until(page, lambda: len(checks) > 2 and all(14 <= b-a <= 24 for a, b in
                               zip(checks[-3:], checks[-2:])), "two consecutive slow polls", seconds=45)
                gate.set()

            try:
                current = desktop._submit(page, editor, entry, "solution.py", ["100 / 100점", "60 / 100점"],
                                          first, None, observe=observe)
            finally:
                gate.set()
            assert pending == [current] and current != first and checks[-1] - checks[0] >= 88
            rows = admin.state.list_bundle_dashboard_rows(course_key=course, assignment_id=assignment)
            assert next(row for row in rows if row.student_key == "990001").submission_count == 2
        assert not any(seat.iterdir())
    intervals = [int((b-a)*1000) for a, b in zip(checks, checks[1:])]
    assert sum(2800 <= ms < 6000 for ms in intervals) >= 10
    record = dict(synthetic=True, installed_wheel=True, installed_next=True, same_receipt=True, current=100,
                  previous_best=60, hidden_while_pending=True, recovered_empty_seat=True, submissions=2,
                  check_intervals_ms=intervals, captures=captures)
    with (evidence / "observed.json").open("x") as stream:
        json.dump(record, stream, sort_keys=True, indent=2)
