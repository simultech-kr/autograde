"""Two real packaged Mac IDE launches, each with an integrated terminal and a graded answer.

Opt in explicitly on a Mac. Only trust the new empty synthetic classroom folder.
Do not use the system clipboard, a production service, or the installed lab seat.
"""
import base64
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import time

import pytest

import test_python_mac_desktop as desktop


@contextmanager
def workbench(pw, resources, seat, home, web, api, *, ca=None, interrupt=False, close_window=None):
    """Run one private seat. Interrupt only after all checks in the body pass."""
    assert re.fullmatch(r"/private/tmp/agui-[a-zA-Z0-9_-]+", str(seat))
    assert not (interrupt and close_window)
    assert seat.resolve() == seat and not any(seat.iterdir())
    command = [resources / "runtime/bin/node", Path(__file__).with_name("python_mac_desktop.mjs"),
               seat, resources, web.public_base_url, api.public_base_url, "interrupt" if interrupt else "finish"]
    if ca is not None:
        command.append(ca)
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "SHELL": "/bin/zsh",
           "LANG": "en_US.UTF-8", "GITHUB_TOKEN": "synthetic", "HISTFILE": str(home / "previous"),
           "GIT_CONFIG_GLOBAL": str(home / "old-config"), "PYTHONSTARTUP": str(home / "old-python")}
    child = subprocess.Popen(command, cwd=desktop.ROOT, env=env,
                             stdin=subprocess.PIPE if interrupt else subprocess.DEVNULL)
    try:
        marker = seat / "current/r/user-data/DevToolsActivePort"
        deadline = time.monotonic() + 60
        while not marker.exists() or not marker.stat().st_size:
            assert child.poll() is None and time.monotonic() < deadline, "test seat startup"
            time.sleep(.1)
        assert marker.resolve() == marker and marker.stat().st_uid == os.getuid()
        port, endpoint = marker.read_text().splitlines()
        assert 1024 <= int(port) <= 65535 and re.fullmatch(r"/devtools/browser/[a-f0-9-]+", endpoint)
        browser = pw.chromium.connect_over_cdp(f"ws://127.0.0.1:{port}{endpoint}", timeout=15_000)
        context, = browser.contexts
        page = context.pages[0] if context.pages else context.wait_for_event("page", timeout=30_000)
        page.wait_for_url(re.compile(r"^vscode-file:.*?/workbench\.html(?:$|[?#])"), timeout=45_000)
        yield page
        if interrupt:
            assert child.poll() is None and child.stdin is not None and not page.is_closed()
            child.stdin.write(b"!")
            child.stdin.close()
        elif close_window:
            close_window(page, seat)
        else:
            desktop._finish_session(page)
        status = child.wait(timeout=45)
        assert status == 0, "IDE exit reason or session cleanup did not match"
        assert not any(seat.iterdir())
    finally:
        if child.stdin is not None and not child.stdin.closed:
            child.stdin.close()
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=35)


def check_terminal(page, seat, prior):
    root = seat / "current"
    marker = json.loads((root / ".autograde-session.json").read_bytes())
    assert re.fullmatch("[0-9a-f]{24}", marker["sessionId"])
    suffix = base64.urlsafe_b64encode(bytes.fromhex(marker["sessionId"])).decode()
    home = root / "home" / suffix
    assert home.resolve() == home and home.is_dir()
    for item in (".shell_history", ".zsh_history", ".python_history", ".synthetic-seat"):
        assert not (home / item).exists()
    if prior:
        assert prior != home
        with pytest.raises(FileNotFoundError):
            (prior / ".zsh_history").write_text("late synthetic history")
    # The temporary probe can only write a marker to the verified disposable
    # home and its own status file. No account or environment values are logged.
    check = root / "shell-check.zsh"
    done = root / "shell-status"
    check.write_text(f"""
function seat_check {{
  [[ -n "$ZSH_VERSION" ]] || return 11
  [[ "$HOME" == "{home}" && "$TMPDIR" == "{root}/tmp/{suffix}" ]] || return 12
  [[ "$HISTFILE" == "$HOME/.zsh_history" || "$HISTFILE" == "$HOME/.shell_history" ]] || return 13
  [[ "$PYTHON_HISTORY" == "$HOME/.python_history" ]] || return 14
  [[ -z "$GITHUB_TOKEN" && -z "$GIT_CONFIG_GLOBAL" && -z "$PYTHONSTARTUP" ]] || return 15
  [[ "$XDG_CONFIG_HOME" == "{root}/config/{suffix}" && "$XDG_CACHE_HOME" == "{root}/cache/{suffix}" ]] || return 16
  [[ ! -e "$HOME/.synthetic-seat" && ! -L "$HOME/.synthetic-seat" ]] || return 17
  print -r -- synthetic > "$HOME/.synthetic-seat"
}}
seat_check
echo $? > "{done}"
""", encoding="utf-8")
    page.keyboard.press("Control+Backquote")
    terminal = page.locator(".xterm-helper-textarea:focus")
    terminal.wait_for(state="attached", timeout=15_000)
    assert check.is_file() and check.resolve() == check
    page.keyboard.type("source " + str(check))
    page.keyboard.press("Enter")
    desktop._until(page, lambda: done.exists() and done.stat().st_size, "integrated zsh result", seconds=22)
    assert done.read_text().strip() == "0", "unexpected integrated terminal settings"
    assert (home / ".synthetic-seat").read_text().strip() == "synthetic"
    terminal.wait_for(state="attached", timeout=5000)
    page.keyboard.type("exit")
    page.keyboard.press("Enter")
    terminal.wait_for(state="detached", timeout=12_000)
    return home


def test_mac_shared_terminal_and_official_results(request, isolated_image, isolated_runtime, tmp_path):
    app = request.config.getoption("--mac-ide-app")
    if not (app and request.config.getoption("--mac-ide-gui") and sys.platform == "darwin"):
        pytest.skip("Use --mac-ide-gui and --mac-ide-app on a Mac desktop")
    from playwright.sync_api import sync_playwright

    resources = Path(app).resolve(strict=True) / "Contents/Resources"
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", app], check=True, timeout=120)
    manifest = json.loads((resources / "autograde/bundle.json").read_bytes())
    omit_empty_best = manifest.get("extensionVersion", manifest["version"]) in {"0.5.40", "0.5.41", "0.5.42"}
    demo = runpy.run_path(str(desktop.ROOT / "scripts/demo_python_class.py"))
    old_home = tmp_path / "synthetic-host"
    old_home.mkdir(mode=0o700)
    (old_home / "previous").write_text("host marker")
    with demo["classroom"](isolated_image, isolated_runtime) as session, sync_playwright() as pw:
        web, api, course, teacher, pins, admin, _ = session
        header = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
        assignment = demo["publish"](demo["Browser"](web, header), "/courses/" + course + "/instructor", course, admin)
        seat = Path(tempfile.mkdtemp(prefix="agui-", dir="/private/tmp"))
        prior = None
        first_starter = None
        receipts = set()
        scores = []
        try:
            for number, student in enumerate(("990001", "990002"), 1):
                with workbench(pw, resources, seat, old_home, web, api) as page:
                    def code(student=student):
                        return demo["claim"](web, course, student, pins[student], assignment)
                    main, editor = desktop._receive(page, seat, code)
                    assert main.is_relative_to(seat / "current/workspace" / student)
                    if number == 1:
                        first_starter = main.read_bytes()
                    else:
                        assert main.read_bytes() == first_starter
                        assert not (seat / "current/workspace/990001").exists()
                    prior = check_terminal(page, seat, prior)
                    print("Synthetic seat", number, "received starter and verified integrated terminal", flush=True)
                    result = tmp_path / f"screen-{number}"
                    result.mkdir(mode=0o700)
                    previous = None
                    attempts = [(60, None), (100, 60), (60, 100)] if number == 1 else [(100, None)]
                    for latest, best in attempts:
                        labels, values = ["이번 제출 점수"], [f"{latest} / 100점"]
                        if best is not None or not omit_empty_best:
                            labels.append("이전 제출 중 최고점")
                            values.append(f"{best} / 100점" if best is not None else "공개 기록 없음")
                        previous = desktop._submit(page, editor, main, "solution.py" if latest == 100 else "partial.py",
                                                   values, previous, result)
                        assert previous not in receipts
                        receipts.add(previous)
                        # Capture only the score fields. Receipt IDs, student IDs and
                        # machine paths must not be part of the review document.
                        card = desktop._until(page, lambda: desktop._visible(page, ".result .scores"), "score fields")
                        assert card.locator("dt").all_inner_texts() == labels
                        assert card.locator("dd").all_inner_texts() == values
                        card.screenshot(path=tmp_path / f"score-{len(scores) + 1}.png", timeout=8_000)
                        scores.append({"seat": number, "latest": latest, "previous_best": best})
                        print("Synthetic seat", number, "latest", latest, "previous best", best, flush=True)
                assert not any(seat.iterdir()) and not prior.exists()
                assert (old_home / "previous").read_text() == "host marker"
        finally:
            if not any(seat.iterdir()):
                seat.rmdir()
    (tmp_path / "desktop-results.json").write_text(json.dumps({
        "macOS": True, "synthetic": True, "gui_sessions": 2, "integrated_zsh": 2, "empty_on_exit": 2,
        "fresh_starter": True, "previous_path_absent": True, "unique_receipts": len(receipts), "results": scores,
    }, indent=2) + "\n")
