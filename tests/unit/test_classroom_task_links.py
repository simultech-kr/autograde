"""Exercise the Python classroom links with a local, synthetic browser session."""
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

from autograde.instructor_classroom import page


BASE = "/courses/lab01/instructor"
NEXT = "/app?course_key=lab01"
FALLBACK = BASE + "/submissions"
ROOM = "/app/classroom?course_key=lab01"
AUTH = "/instructor/api/v1/entry?screen=classroom&course_key=lab01"
ORIGIN = "https://classroom.invalid"


def shell(enabled, status="active", rail=None):
    ui = SimpleNamespace(_base=lambda _: BASE, next_ui_policy=lambda: {"lab01"} if enabled else set())
    _, body = page(ui, {"course_key": "lab01", "status": status}, {"csrf": "fixture"})
    results = rail or (NEXT if enabled else FALLBACK)
    return ('<!doctype html><html lang="ko"><meta charset="utf-8"><body>'
            f'<nav class="portal-navigation"><a data-task="results" href="{results}">Results</a></nav>'
            + body + '</body></html>')


@pytest.fixture(scope="module")
def chrome():
    sync = pytest.importorskip("playwright.sync_api")
    with sync.sync_playwright() as pw:
        if Path(pw.chromium.executable_path).exists():
            browser = pw.chromium.launch()
        elif Path("/Applications/Google Chrome.app").is_dir() or shutil.which("google-chrome"):
            browser = pw.chromium.launch(channel="chrome")
        else:
            pytest.skip("Requires local Chromium or Chrome")
        try:
            yield browser
        finally:
            browser.close()


@pytest.fixture
def classroom(chrome):
    context = chrome.new_context(offline=True)
    tab = context.new_page()
    tab.set_default_timeout(2500)
    errors = []
    tab.on("pageerror", lambda error: errors.append(str(error)))
    # Exercise the actual script but supply responses manually. This also lets
    # tests inspect links while a new assignment is still awaiting confirmation.
    tab.add_init_script("""
        Object.defineProperty(navigator, 'onLine', {value: true});
        window.requests = [];
        window.fetch = url => new Promise(resolve => {
          window.requests.push(url);
          window.reply = (status, value) => resolve({status, ok: status === 200, json: async () => value});
        });
        window.EventSource = class extends EventTarget {
          constructor() { super(); window.stream = this; }
          close() {}
        };
    """)

    def open_page(query, **options):
        tab.route("**/*", lambda route: route.fulfill(content_type="text/html", body=shell(**options)))
        tab.goto(ORIGIN + BASE + "/classroom" + query)
        return tab

    try:
        yield open_page
    finally:
        context.close()
    assert not errors


def snapshot(tab, assignment="lesson_one", **values):
    choices = [{"assignment_id": key, "title": key} for key in ("lesson_one", "lesson_two")]
    payload = dict(contract_version="1", course_key="lab01", version="a" * 64, server_time="2026-08-27T00:00:00Z",
                   selected_assignment_id=assignment, assignments=choices, students=[], summary={"total": 0})
    payload.update(values)
    tab.evaluate("payload => window.reply(200, payload)", payload)


def href(tab, selector):
    return tab.locator(selector).get_attribute("href")


def links(tab, results, task=None):
    def expected(path):
        return path if not task else path + ("&" if "?" in path else "?") + "assignment_id=" + task

    assert href(tab, "[data-cr-results]") == href(tab, "[data-task=results]") == expected(results)
    assert href(tab, "[data-cr-next]") == expected(ROOM)


@pytest.mark.parametrize("enabled,query,results", [
    (True, "?", NEXT), (False, "?", FALLBACK), (True, "?legacy=1&", FALLBACK + "?legacy=1"),
])
def test_confirmed_selection_on_same_course_only(classroom, enabled, query, results):
    tab = classroom(query + "assignment_id=lesson_one#student-private", enabled=enabled)
    links(tab, results)
    snapshot(tab)
    links(tab, results, "lesson_one")
    tab.select_option("[data-cr-assignment]", "lesson_two")
    assert tab.url == ORIGIN + BASE + "/classroom" + query + "assignment_id=lesson_two"
    links(tab, results)
    snapshot(tab, "lesson_two")
    links(tab, results, "lesson_two")
    tab.click("[data-cr-refresh]")
    links(tab, results)
    snapshot(tab, "lesson_two")
    links(tab, results, "lesson_two")
    tab.select_option("[data-cr-assignment]", "")
    links(tab, results)
    snapshot(tab, None)
    links(tab, results)
    assert tab.url.endswith("/classroom" + ("?legacy=1" if "legacy" in query else ""))


@pytest.mark.parametrize("selection", ["", "bad%0A", "x" * 129, "x&assignment_id=y", "x%26student%3Dsecret"])
def test_invalid_bookmark_offers_clean_recovery_without_loading_another_task(classroom, selection):
    tab = classroom("?legacy=1&assignment_id=" + selection, enabled=True)
    assert tab.evaluate("window.requests") == []
    assert tab.is_visible("[data-cr-reselect]")
    assert href(tab, "[data-cr-reselect] a") == BASE + "/classroom?legacy=1"
    links(tab, FALLBACK + "?legacy=1")


@pytest.mark.parametrize("outcome", [401, 403, 404, "revoked", "removed", "mismatched"])
def test_auth_return_cannot_replay_unavailable_or_revoked_assignment(classroom, outcome):
    tab = classroom("?assignment_id=lesson_one", enabled=True)
    snapshot(tab)
    links(tab, NEXT, "lesson_one")
    if outcome == "revoked":
        tab.evaluate("window.stream.dispatchEvent(new Event('access_revoked'))")
    else:
        tab.click("[data-cr-refresh]")
        if outcome == "removed":
            snapshot(tab, assignments=[])
        elif outcome == "mismatched":
            snapshot(tab, course_key="other")
        else:
            tab.evaluate("code => window.reply(code, {})", outcome)
    links(tab, NEXT)
    assert tab.is_visible("[data-cr-reselect]") == (outcome in (404, "removed"))
    expected = AUTH + ("&assignment_id=lesson_one" if outcome == 401 else "")
    assert href(tab, "[data-cr-auth] a") == expected


def test_unconfirmed_links_and_other_course_chooser(classroom):
    chooser = "/instructor?task=results"
    tab = classroom("?assignment_id=lesson_one", enabled=False, rail=chooser)
    tab.evaluate("window.reply(401, {})")
    assert href(tab, "[data-cr-auth] a") == AUTH
    assert href(tab, "[data-task=results]") == chooser
    assert href(tab, "[data-cr-next]") == ROOM


def test_non_active_course_does_not_handoff_even_if_snapshot_is_confirmed(classroom):
    tab = classroom("?assignment_id=lesson_one", enabled=False, status="archived")
    snapshot(tab)
    links(tab, FALLBACK)


def test_time_follows_current_heartbeat_without_reloading_a_quiet_classroom(classroom):
    tab = classroom("?assignment_id=lesson_one", enabled=True)
    snapshot(tab)
    stamp = tab.locator("[data-cr-time]")
    tab.evaluate("""() => {
        window.old = window.stream;
        window.beat = (time, target = window.stream) =>
          target.dispatchEvent(new MessageEvent('heartbeat', {data: JSON.stringify({server_time: time})}));
        beat('2026-08-27T00:10:00.000000Z');
        beat('2026-08-27T00:09:59Z');
        beat('2027-02-30T11:00:00Z');
        window.stream.dispatchEvent(new MessageEvent('heartbeat', {data: 'oops'}));
    }""")
    assert "09:10:00" in stamp.inner_text()
    assert tab.evaluate("window.requests.length") == 1
    tab.click("[data-cr-refresh]")
    snapshot(tab)
    assert "09:10:00" in stamp.inner_text()
    tab.select_option("[data-cr-assignment]", "lesson_two")
    assert "기록 없음" in stamp.inner_text()
    snapshot(tab, "lesson_two")
    tab.evaluate("beat('2026-08-27T00:12:00Z', window.old)")
    assert "09:00:00" in stamp.inner_text()
