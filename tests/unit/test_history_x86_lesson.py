"""Run the generated AMD64 readiness client against in-memory replies and a virtual clock."""
import ast
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("POSIX classroom trials", allow_module_level=True)

from autograde import operations_history

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import history_x86 as adapter
finally:
    sys.path[:] = saved


BOARD = "/instructor/operations"
STATUS = BOARD + "/readiness"
HISTORY = STATUS + "/history"
REDIRECT = BOARD + "#classroom-readiness"
CARDS = ("workers", "next", "portal", "validation", "exports")
PRIVATE = "https://private.invalid/token\n[trial] forged"
SCORE = "Python 3.12 실채점 통과 · 정답 100점, 오답 0점"


@pytest.fixture(scope="module")
def client():
    # Do not execute guest imports, installers or any top-level driver code.
    tree = ast.parse(adapter.lesson())
    names = {"_check", "_notice", "_basic", "_failed_cards", "_durations", "_observe"}
    tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in tree.body} == names
    return compile(tree, "seat_lesson.py", "exec")


def test_all_reviewed_assertions_survive_the_client_adaptation():
    def assertions(raw):
        return {fn.name: [ast.dump(n) for n in ast.walk(fn) if isinstance(n, ast.Assert)]
                for fn in ast.parse(raw).body if isinstance(fn, ast.FunctionDef) and fn.name in ("_check", "_basic")}

    original = assertions(adapter.history.history_guest.lesson())
    assert set(original) == {"_check", "_basic"} and all(original.values())
    assert assertions(adapter.lesson()) == original


def history_text(full):
    # Use the real TXT renderer, including grouped thousands and an older entry.
    def entry(requested, durations):
        return operations_history.Entry("2026-12-30T01:02:03Z", 12345, requested, (), tuple(durations.items()))

    timings = dict(next=0, external=1234, portal=8000, engine=3000, image=15,
                   **({"python": 120001} if full else {}), exports=400, local=3600000)
    return operations_history.text([entry(full, timings), entry(not full, {"next": 999})]).encode()


class Trial:
    def __init__(self, client, full):
        self.full = full
        self.scope = "python" if full else "basic"
        self.cards = {key: dict(id=key, state="ok", summary=PRIVATE, details=[PRIVATE]) for key in CARDS}
        self.cards["validation"].update(summary=SCORE if full else PRIVATE,
                                        reasons=["python_passed" if full else "image_only"])
        self.cards["external"] = dict(id="external", state="warning", summary="14일 이내")
        self.state = "attention"
        self.text = history_text(full)
        self.now = self.downloads = 0
        self.posts, self.polls = [], []
        self.ready_after = 4
        self.ttl = 300000
        self.log = {}
        self.ns = dict(re=re, time=self, BOARD=BOARD, STATUS=STATUS, HISTORY=HISTORY,
                       lesson=SimpleNamespace(STATUS=STATUS))
        exec(client, self.ns)

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds

    def request(self, path, *, form=None, expected=None):
        if path == BOARD:
            return b'name="python_check"'
        if path == STATUS:
            self.posts.append((self.now, form, expected))
            return REDIRECT
        if path == STATUS + "/status":
            if not self.posts:
                return dict(checking=False, checked_at="previous", retry_after_seconds=30)
            elapsed = self.now - self.posts[0][0]
            self.polls.append(elapsed)
            if len(self.polls) > 301:
                pytest.fail("unbounded status polling")
            if elapsed < self.ready_after:
                # A basic request may still see the previous completed Python result.
                return dict(checking=self.full, checked_at="previous")
            return dict(checking=False, checked_at="current", state=self.state, checks=list(self.cards.values()))
        if path == HISTORY + ".txt":
            self.downloads += 1
            if isinstance(self.text, Exception):
                raise self.text
            return self.text
        if path == "/course":
            return f'<aside data-testid="course-service-check">{REDIRECT}</aside>'.encode()
        pytest.fail("unexpected administrator request")

    def run(self):
        demo = {"field": lambda *_: "csrf"}
        if not self.full:
            return self.ns["_basic"](self, demo)
        notices = iter(("점검 전", f'확인 필요 · 외부 접속·제출 경로 data-lesson-fresh-ms="{self.ttl}"'))

        def teacher(path, *, expected=None):
            if path == STATUS + "/status" and expected == (403,):
                return
            if path == "/course":
                return f'<aside data-testid="course-service-check">{next(notices)}</aside>'.encode()
            pytest.fail("unexpected professor request")

        self.ns["_check"](self, demo, self, SimpleNamespace(request=teacher), "/course")


@pytest.fixture(params=[True, False], ids=["python", "basic"])
def trial(request, client):
    return Trial(client, request.param)


def test_one_request_and_two_second_polls_for_slow_success(trial, capsys):
    trial.ready_after = 598
    trial.run()
    expected = dict(csrf="csrf", **({"python_check": "yes"} if trial.full else {}))
    assert trial.posts == [(0 if trial.full else 30, expected, (303,))]
    assert trial.polls == list(range(2, 600, 2))
    assert trial.downloads == 1
    timing = "next=0 external=1234 portal=8000 engine=3000 image=15"
    if trial.full:
        timing += " python=120001"
        assert trial.log["python_validation"] == [100, 0] and trial.log["ttl_present"] is True
    lines = [f"[trial] completed {trial.scope} attention",
             f"[trial] stage_ms {trial.scope} {timing} exports=400 local=3600000"]
    if trial.full:
        lines.append("Verified scoped submission check")
    assert capsys.readouterr() == ("\n".join(lines) + "\n", "")


def test_poll_expiry_is_not_a_completed_check_or_a_retry(trial, capsys):
    trial.ready_after = 602
    with pytest.raises(AssertionError):
        trial.run()
    assert trial.polls == list(range(2, 602, 2))
    assert len(trial.posts) == 1 and trial.downloads == 0 and not trial.log
    assert capsys.readouterr() == (f"[trial] poll expired {trial.scope}\n", "")


@pytest.mark.parametrize("key,code", [
    ("workers", "engine.timeout"), ("next", "timeout"), ("portal", "javascript.timeout"),
    ("validation", "runner_image_inspect_timeout"), ("exports", "export_cache_busy"),
])
def test_completed_failure_keeps_only_known_labels(trial, key, code, capsys):
    trial.state = PRIVATE
    trial.cards[key].update(state="error", reasons=[PRIVATE, code, code])
    trial.cards[PRIVATE] = dict(id=PRIVATE, state=PRIVATE)
    trial.text = OSError(PRIVATE)
    with pytest.raises(AssertionError):
        trial.run()
    lines = [f"[trial] completed {trial.scope} other", f"[trial] stage_ms {trial.scope} unavailable",
             f"[trial] readiness {key} error {code}"]
    if key == "validation" and not trial.full:
        lines.append("[trial] validation scope mismatch basic")
    assert capsys.readouterr() == ("\n".join(lines) + "\n", "")
    assert not trial.log and len(trial.posts) == 1


def test_missing_card_still_fails_when_history_is_malformed(trial, capsys):
    del trial.cards["portal"]
    trial.text = PRIVATE.encode()
    with pytest.raises(KeyError, match="portal"):
        trial.run()
    assert capsys.readouterr().out.splitlines() == [
        f"[trial] completed {trial.scope} attention", f"[trial] stage_ms {trial.scope} unavailable",
        "[trial] readiness portal missing"]


def test_ok_cannot_substitute_another_scope(trial, capsys):
    trial.cards["validation"].update(summary=PRIVATE if trial.full else SCORE,
                                     reasons=["image_only" if trial.full else "python_passed"])
    trial.text = history_text(not trial.full)
    with pytest.raises(AssertionError):
        trial.run()
    assert capsys.readouterr().out.splitlines() == [
        f"[trial] completed {trial.scope} attention", f"[trial] stage_ms {trial.scope} unavailable",
        f"[trial] validation scope mismatch {trial.scope}"]


@pytest.mark.parametrize("state,summary", [("ok", "14일 이내"), ("warning", PRIVATE)])
def test_certificate_warning_must_match(client, state, summary, capsys):
    trial = Trial(client, True)
    trial.cards["external"].update(state=state, summary=summary)
    with pytest.raises(AssertionError):
        trial.run()
    out = capsys.readouterr().out
    assert "[trial] readiness external unexpected" in out and PRIVATE not in out


@pytest.mark.parametrize("ttl", [0, 300001])
def test_longer_poll_budget_does_not_extend_course_freshness(client, ttl):
    trial = Trial(client, True)
    trial.ttl = ttl
    with pytest.raises(AssertionError):
        trial.run()
    assert not trial.log


def test_timing_line_ignores_unbounded_and_unrecognized_values(trial, capsys):
    lines = trial.text.decode().splitlines()
    lines[4] = "Next.js 3,600,001 ms · 임시 ZIP -3 ms · 포털 122 ms · fake 4 ms · " + PRIVATE
    trial.text = "\n".join(lines).encode()
    trial.ns["_durations"](trial, trial.full)
    assert capsys.readouterr() == (f"[trial] stage_ms {trial.scope} portal=122\n", "")
