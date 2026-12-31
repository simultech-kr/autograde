"""Run a second, isolated Python lesson inside the Mac app and its existing lease."""


def run(live, temp, mode, commands, checkpoint, progress):
    demo, tls = live.dependencies(live.ROOT)
    from autograde.asgi_server import create_asgi_server
    from autograde.python_lab_browser import PACKAGE
    from live_supervisor import _command
    from playwright.sync_api import sync_playwright
    from section_lesson import accounts_at, prepare, smoke, teacher_session
    from section_rehearsal import SessionDesk, add_learner, student_cookie

    checking = mode == "--sections-check"
    interactive = not checking
    hidden = mode != "--sections"
    if interactive and _command(commands) == "finish":
        return
    users, password = accounts_at(temp / "users.sqlite3")
    proxy = live.mac_room.MacRoom(tls, temp, live.IMAGE, live.TrialError)
    paths = demo.AppPaths(temp / "data").ensure()
    with demo._serve_demo(paths, live.IMAGE, "docker", identities=users, proxy=proxy,
                          server_factory=create_asgi_server) as session:
        web, api, source, _, _, admin, _ = session
        live.mac_room.verify(web, api, live.TrialError)
        target, _, original = prepare(admin, source, users)
        web.facade.instructor.next_ui_policy = lambda: frozenset({source, target})
        learner = add_learner(admin, target, live.ROOT / "release" / PACKAGE)
        if interactive and _command(commands) == "finish":
            return
        checkpoint("BROWSER")
        with sync_playwright() as pw, pw.chromium.launch(
            channel="chrome", headless=hidden, chromium_sandbox=True, timeout=15_000,
            args=[live.certificate_flag(proxy), "--no-proxy-server"],
            handle_sigint=False, handle_sighup=False, handle_sigterm=False,
        ) as browser:
            desk = SessionDesk(browser, web, admin, target, lambda: teacher_session(web, password),
                               lambda: student_cookie(web, learner), check=hidden)
            if checking:
                from check_section_rehearsal import exercise
                exercise(desk, smoke, source, original, checkpoint=checkpoint)
            else:
                desk.show(commands=commands, report=progress)
