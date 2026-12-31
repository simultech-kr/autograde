"""Exercise the diagnostic lesson with synthetic status replies, without a guest or installation."""
import ast
from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import time

import pytest

if os.name != "posix":
    pytest.skip("POSIX trial", allow_module_level=True)

from test_readiness_ubuntu import VM, _example

saved = sys.path[:]
try:
    sys.path.insert(0, str(VM))
    import check_readiness_diagnostics as diagnostic
finally:
    sys.path[:] = saved


BASE = diagnostic.serial.baseline.inputs
KEYS = ("workers", "next", "portal", "validation", "exports")
SECRET = "token=private\n[trial] readiness workers ok fake https://private.invalid/"
SCORE = "Python 3.12 실채점 통과 · 정답 100점, 오답 0점"


def _pins(edition):
    return {"old.zip": BASE.INSTALLERS[edition, 1], "new.zip": BASE.INSTALLERS[edition, 2],
            "update.pyz": BASE.kit.PIN, "checker.pyz": BASE.prior.amd.CHECKER,
            **{name: sha256(body).hexdigest() for name, body in BASE.payload("amd64", edition).items()}}


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_only_known_lesson_transformation_shares_original_association(edition):
    previous, runner = diagnostic.serial.amd64(), diagnostic.amd64()
    work = Path("/synthetic")
    old = _pins(edition)
    original = BASE.payload("amd64", edition)
    transformed = runner.inputs.func.__globals__["payload"]("amd64", edition)
    lesson = diagnostic.instrument(original[diagnostic.LESSON])
    assert transformed == {**original, diagnostic.LESSON: lesson}
    assert BASE.payload("amd64", edition) == original
    assert previous.inputs.func.__globals__["payload"] is BASE.payload
    with pytest.raises(ValueError):
        diagnostic.instrument(original[diagnostic.LESSON] + b" ")
    files = runner.spec(edition)
    assert files == previous.spec(edition)
    actual = {**old, diagnostic.LESSON: sha256(lesson).hexdigest()}
    expected = previous.retry_key(edition, work, old, files)
    assert runner.retry_key(edition, work, actual, files) == expected
    for name in actual:
        with pytest.raises(ValueError):
            runner.retry_key(edition, work, {**actual, name: "e" * 64}, files)
    with pytest.raises(ValueError):
        runner.retry_key(edition, work, old, files)
    with pytest.raises(ValueError):
        runner.retry_key(edition, work, actual, dict(files, assemble=b"edited"))
    with pytest.raises(ValueError):
        runner.retry_key("standard" if edition == "google" else "google", work, actual, files)
    example = _example("amd64", edition)
    receipt = runner.receipt(edition, actual, files, example, "a" * 64, 240 << 20)
    assert receipt["inputs"][diagnostic.LESSON] == diagnostic.DIAGNOSTIC
    assert receipt["readiness_diagnostics"] is True and receipt["tcg_thread"] == "single"
    assert receipt["physical_server"] is receipt["production_approved"] is False
    assert "readiness_diagnostics" not in previous.receipt(edition, old, files, example, "a" * 64, 240 << 20)
    for bad_pins, bad_result in ((old, example), (actual, dict(example, passed=False))):
        with pytest.raises(ValueError):
            runner.receipt(edition, bad_pins, files, bad_result, "a" * 64, 240 << 20)


def test_no_third_attempt_and_no_fallback_from_verify(tmp_path, monkeypatch):
    runner = diagnostic.amd64()
    guard = runner.run_one.func
    assert guard.__name__ == "_limited_trial"
    root = tmp_path.resolve()
    for marker in ("one", "two"):
        (root / f"failed-{marker}.json").write_bytes(b"test")
    with pytest.raises(ValueError, match="두 차례"):
        guard(lambda *_: pytest.fail("unexpected attempt"), None, "standard", root, None, None, {}, {})
    assert len(list(root.iterdir())) == 2
    monkeypatch.setattr(diagnostic, "amd64", lambda: pytest.fail("unexpected runner"))
    with pytest.raises(ValueError):
        diagnostic.check("m", "o", verify=False)
    with pytest.raises(TypeError):
        diagnostic.check("m", "o")

    def verify_only(media, folder, *, verify):
        assert (media, folder, verify) == ("m", "o", True)
        raise ValueError("incomplete")

    monkeypatch.setattr(diagnostic, "amd64", lambda: SimpleNamespace(pair=verify_only))
    with pytest.raises(ValueError, match="incomplete"):
        diagnostic.check("m", "o", verify=True)


@pytest.fixture(scope="module")
def routines():
    # Compile just the in-memory probe and its local-only error printer.
    original = BASE.payload("amd64", "standard")[diagnostic.LESSON]
    teacher = SimpleNamespace(request=lambda *args, **kwargs: None)
    status = "/instructor/operations/readiness"

    def notice(client, _):
        if client is teacher:
            return teacher.seen.pop(0)
        return "/instructor/operations#classroom-readiness"

    def extract(raw):
        parsed = ast.parse(raw)
        parsed.body = [n for n in parsed.body if isinstance(n, ast.FunctionDef)
                       and n.name in ("_check", "_failed_cards")]
        import re
        ns = dict(_notice=notice, STATUS=status, time=time, re=re)
        exec(compile(parsed, "seat_lesson.py", "exec"), ns)
        return ns["_check"]

    def run(check, cards):
        teacher.seen = ["점검 전", '확인 필요 · 외부 접속·제출 경로 data-lesson-fresh-ms="150000"']

        def request(path, **_):
            if path == status:
                return "/instructor/operations#classroom-readiness"
            if path == status + "/status":
                return {"checking": False, "checks": list(cards.values())}
            return b'name="python_check"'

        app = SimpleNamespace(log={})
        check(app, {"field": lambda *_: "test"}, SimpleNamespace(request=request), teacher, "/course")
        return app.log

    return run, extract(original), extract(diagnostic.instrument(original))


@pytest.fixture
def cards():
    result = {key: dict(id=key, state="ok", summary=SECRET, details=[SECRET], actions=[SECRET])
              for key in (*KEYS, SECRET)}
    result["validation"]["summary"] = SCORE
    result["external"] = dict(id="external", state="warning", summary="14일 이내")
    return result


def test_success_has_identical_observations_and_no_diagnostics(routines, cards, capsys):
    run, first, changed = routines
    prior = run(first, deepcopy(cards))
    before = capsys.readouterr()
    assert run(changed, cards) == prior and prior["python_validation"] == [100, 0]
    assert capsys.readouterr() == before
    assert "[trial]" not in before.out


@pytest.mark.parametrize("key,state,summary,detail,expected", [
    ("workers", "error", "채점 엔진 응답 시간이 초과되었습니다.", "", "error engine_timeout"),
    ("workers", "warning", "5분 넘게 채점을 기다리는 제출물이 있습니다.", "", "warning queue_delay"),
    ("next", "error", SECRET, "내부 화면 서버: 응답 시간 초과", "error next_timeout"),
    ("portal", "error", SECRET, "교수자 포털 /app · 점검 시간 초과", "error portal_timeout"),
    ("validation", "warning", "채점이나 과제 검증이 진행 중이어서 Python 예제 점검을 시작하지 못했습니다.",
     "", "warning python_busy"),
    ("validation", "ok", SECRET, "", "ok unexpected_result"),
    ("exports", "error", "임시 저장 공간이 부족합니다.", "", "error cache_space"),
    ("portal", SECRET, [SECRET], [SECRET], "invalid unclassified"),
    ("next", [SECRET], SECRET, {}, "invalid unclassified"),
])
def test_same_assertion_fails_and_emits_only_closed_labels(routines, cards, capsys, key, state, summary, detail, expected):
    run, first, changed = routines
    cards[key].update(state=state, summary=summary, details=[SECRET, detail])
    for check in (first, changed):
        with pytest.raises(AssertionError):
            run(check, cards)
    assert capsys.readouterr() == (f"[trial] readiness {key} {expected}\n", "")


def test_missing_card_and_other_failures_do_not_emit_private_values(routines, cards, capsys):
    run, first, changed = routines
    del cards["workers"]
    cards["validation"]["state"] = "unknown"
    cards["exports"]["state"] = "error"
    for check in (first, changed):
        with pytest.raises(KeyError):
            run(check, cards)
    assert capsys.readouterr() == ("[trial] readiness workers missing no_state\n"
                                   "[trial] readiness validation unknown unclassified\n"
                                   "[trial] readiness exports error unclassified\n", "")


def test_later_external_check_still_rejects_a_mismatched_certificate_warning(routines, cards, capsys):
    run, first, changed = routines
    cards["external"]["summary"] = SECRET
    for check in (first, changed):
        with pytest.raises(AssertionError):
            run(check, cards)
    assert capsys.readouterr() == ("", "")
