"""Native Mac launcher bridge for a disposable two-student faculty desk."""
from __future__ import annotations

from queue import Empty


def _command(commands):
    """Coalesce repeated Dock activations. A pending parent EOF always wins."""
    action = None
    while True:
        try:
            event = commands.get_nowait()
        except Empty:
            return action
        if event == "finish":
            return event
        if event == "review-exit" or (event == "show-guide" and not action):
            action = event


def _present(trial, commands, report, browser_error):
    # Closing the desk is an explicit end in this release. Chrome disconnects
    # may also close the desk first, so neither event can reopen the same data.
    page = trial.control
    if not trial.active() or _command(commands) == "finish":
        return
    try:
        page.locator("#teacher").wait_for(state="visible", timeout=3000)
        if not trial.active() or _command(commands) == "finish":
            return
        report("READY")
        while trial.active():
            event = _command(commands)
            if event == "finish":
                return
            if event and page.url == trial.address:
                try:
                    page.bring_to_front()
                    if event == "review-exit":
                        # The app's native warning takes over after six seconds
                        # if the desk cannot display its confirmation dialog.
                        dialog = page.locator("#ending")
                        if not dialog.is_visible():
                            page.locator("#end").click(timeout=1000)
                        if dialog.is_visible() and trial.active():
                            report("EXIT_REVIEW")
                except browser_error:
                    # A failed focus or review is never consent to delete.
                    if not trial.active():
                        return
            # Pump Playwright so that bindings, role windows and closure events
            # are handled even if no new native command arrives.
            page.wait_for_timeout(150)
    except browser_error:
        if trial.active():
            raise


def run(live, room, temp, commands, report, *, headless=False):
    """Own Chrome only. The caller owns the class server, cleanup and STOPPED."""
    if _command(commands) == "finish":
        return
    from playwright.sync_api import Error, sync_playwright

    report("PROGRESS Chrome에서 교수자와 두 학생의 수업 전환 화면을 엽니다.")
    with sync_playwright() as pw:
        if _command(commands) == "finish":
            return
        with pw.chromium.launch(
            channel="chrome", headless=headless, chromium_sandbox=True, timeout=15_000,
            args=[live.certificate_flag(room[1]), "--no-proxy-server"],
            handle_sigint=False, handle_sighup=False, handle_sigterm=False,
        ) as browser:
            if _command(commands) == "finish":
                return
            trial = live.Trial(browser, room, temp, check=headless)
            _present(trial, commands, report, Error)
