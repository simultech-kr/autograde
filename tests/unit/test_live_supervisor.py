"""Mac launcher protocol with no browser installation or external services."""
from contextlib import contextmanager
from queue import SimpleQueue
import sys
from types import SimpleNamespace as NS

import pytest

from scripts.portal_trial import live_supervisor as bridge


class BrowserError(RuntimeError):
    pass


class Desk:
    address = "https://127.0.0.1:8100/__faculty_live"

    def __init__(self, *steps):
        self.control = self
        self.url = self.address
        self.open = True
        self.dialog = False
        self.events = []
        self.steps = iter(steps)
        self.queue = SimpleQueue()

    def active(self):
        return self.open

    def locator(self, selector):
        if selector == "#teacher":
            return NS(wait_for=lambda **kw: None)
        if selector == "#end":
            return NS(click=self.request_exit)
        assert selector == "#ending"
        return NS(is_visible=lambda: self.dialog)

    def bring_to_front(self):
        self.events.append("focus")

    def request_exit(self, timeout):
        assert timeout < 6000 and not self.dialog
        self.events.append("request")
        self.dialog = True

    def wait_for_timeout(self, ms):
        assert 0 < ms <= 300
        step = next(self.steps)
        if callable(step):
            step(self)
        else:
            for item in step:
                self.queue.put(item)

    def run(self):
        bridge._present(self, self.queue, self.events.append, BrowserError)
        return self.events


def test_repeated_focus_and_exit_review_never_confirm_deletion():
    desk = Desk(["show-guide", "show-guide"], ["review-exit", "show-guide"],
                ["review-exit"], ["finish"])
    assert desk.run() == ["READY", "focus", "focus", "request", "EXIT_REVIEW", "focus", "EXIT_REVIEW"]
    assert desk.open and desk.dialog


def test_review_failure_leaves_native_warning_in_charge():
    def blocked(timeout):
        raise BrowserError("unavailable")

    desk = Desk(["review-exit"], ["show-guide"], ["finish"])
    desk.request_exit = blocked
    assert desk.run() == ["READY", "focus", "focus"]
    assert desk.open


def test_disappearing_dialog_is_not_reported_as_visible():
    desk = Desk(["review-exit"], ["finish"])
    desk.request_exit = lambda timeout: None
    assert desk.run() == ["READY", "focus"]


def test_no_native_review_on_different_page():
    desk = Desk(["review-exit"], ["finish"])
    desk.url = "about:blank"
    assert desk.run() == ["READY"]


def test_finish_supersedes_queued_focus_and_exit_review():
    assert Desk(["show-guide", "review-exit", "finish"]).run() == ["READY"]


def test_preexisting_eof_does_not_launch_chrome():
    commands = SimpleQueue()
    commands.put("finish")
    bridge.run(None, None, None, commands, lambda _: pytest.fail("startup after EOF"))


@pytest.mark.parametrize("disconnect", [True, False])
def test_close_or_browser_loss_never_triggers_automatic_reopen(disconnect):
    def close(desk):
        desk.open = False
        if disconnect:
            raise BrowserError("closed")

    assert Desk(close).run() == ["READY"]


def test_active_browser_failure_propagates_for_parent_cleanup():
    def broken(_):
        raise BrowserError("still active")

    with pytest.raises(BrowserError, match="still active"):
        Desk(broken).run()


def test_sandboxed_ephemeral_launch_and_cleanup(monkeypatch, tmp_path):
    desk = Desk(["finish"])
    room = (desk.address, object())
    browser = object()

    @contextmanager
    def launch(**settings):
        assert settings["channel"] == "chrome" and settings["headless"]
        assert settings["chromium_sandbox"] and "ignore_https_errors" not in settings
        assert settings["args"] == ["short-lived-pin", "--no-proxy-server"]
        assert not any(settings["handle_" + sig] for sig in ("sigint", "sighup", "sigterm"))
        yield browser
        desk.events.append("browser closed")

    @contextmanager
    def engine():
        yield NS(chromium=NS(launch=launch))
        desk.events.append("engine closed")

    def trial(instance, session, path, *, check):
        assert (instance, session, path, check) == (browser, room, tmp_path, True)
        return desk

    monkeypatch.setitem(sys.modules, "playwright.sync_api", NS(sync_playwright=engine, Error=BrowserError))
    live = NS(Trial=trial, certificate_flag=lambda proxy: "short-lived-pin" if proxy is room[1] else None)
    bridge.run(live, room, tmp_path, desk.queue, desk.events.append, headless=True)
    assert desk.events[0].startswith("PROGRESS ")
    assert desk.events[1:] == ["READY", "browser closed", "engine closed"]
