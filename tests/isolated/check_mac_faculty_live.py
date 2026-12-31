"""Exercise the installed Mac app's own Python, pinned static UI and native message loop."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import plistlib
from queue import SimpleQueue
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent


def exercise(root, evidence):
    if not __debug__ or not sys.flags.isolated or sys.version_info[:3] != (3, 12, 16):
        raise ValueError("Use the installed .local/venv/bin/python -IB from an isolated test installation")
    assert root.is_relative_to("/private/tmp") and root.name == "AutogradeTrial-1049-14"
    assert not evidence.exists() and not evidence.is_relative_to(root)
    assert not any(os.getenv(key) for key in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG"))
    runpy.run_path(str(HERE / "check_mac_trial_startup.py"))["check_private_runtime"](root)
    content = root / "Autograde Python.app/Contents"
    app = content.parent
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", app], check=True)
    assert plistlib.loads((content / "Info.plist").read_bytes())["CFBundleVersion"] == "1049.14"
    assert Path(shutil.which("node")).resolve().is_relative_to(root / ".local/venv")
    assert Path(shutil.which("nginx")).resolve().is_relative_to(root / ".local/nginx")
    resources = content / "Resources"
    sys.path.insert(0, str(resources))
    import live_entry
    from playwright.sync_api import expect

    trial, live, supervisor = live_entry.tools()
    assert live_entry.INSTALL == root
    assert trial.STATIC_WEB == "0b61d97eaa0a2537374515ef3a07416937878dd651f551d742550add12dcbd21"
    trial.browser_check()
    trial.check_tools()
    trial.docker_check()
    evidence.mkdir(mode=0o700)
    proof = {}
    events = []
    queue = SimpleQueue()
    original = supervisor._present
    # Drive real UI inside the Chrome instance the packaged controller created.
    def operator(desk, commands, report, error):
        sys.path.append(str(HERE))
        from verify_faculty_live import verify
        control = desk.control
        for width in (1366, 375):
            for theme in ("light", "dark"):
                control.set_viewport_size({"width": width, "height": 860})
                control.emulate_media(color_scheme=theme)
                expect(control.locator("#a-score")).to_have_text("공개 대기")
                assert control.evaluate("document.body.scrollWidth <= window.innerWidth")
                control.screenshot(path=evidence / f"{theme}-{width}.png", full_page=True)
        control.set_viewport_size({"width": 1366, "height": 850})
        control.emulate_media(color_scheme="light")
        desk.smoke()
        for role in live.PEOPLE:
            desk.views[role].set_viewport_size({"width": 1366, "height": 860})
        root_dir = desk.materials.parent
        staff = root_dir / "instructor-only"
        staff.mkdir()
        lesson, = desk.materials.glob("*.zip")
        shutil.copyfile(lesson, staff / lesson.name)
        assert type(room[1]).__name__ == "StaticProxy"
        assert desk.active() and not desk.errors
        proof.update(verify(control, desk.views, desk.origin, desk.course, desk.admin, root_dir,
                            root_dir, desk.materials))
        assert not desk.errors
        control.bring_to_front()
        expect(control.locator("#a-score")).to_have_text("3차 60점 · 이전 최고 100점")
        control.screenshot(path=evidence / "results.png", full_page=True)
        assert sum(1 for _ in (desk.materials / "받은 파일").rglob("*.csv")) >= 2
        assert sum(1 for _ in (desk.materials / "받은 파일").rglob("*.zip")) >= 2
        # Use the same app-menu commands as Finder to review, cancel and stop.
        def event(line):
            report(line)
            if line == "READY":
                commands.put("review-exit")
            elif line == "EXIT_REVIEW":
                expect(control.locator("#ending")).to_be_visible()
                control.locator("#cancel-end").click()
                assert desk.active()
                commands.put("finish")
        original(desk, commands, event, error)
        assert events[-2:] == ["READY", "EXIT_REVIEW"]

    supervisor._present = operator
    with TemporaryDirectory(prefix="faculty-test-") as tmp:
        temp = Path(tmp).resolve()
        with live.single_session(resources / "live_entry.py"), live_entry.classroom(trial, live, temp) as room:
            proxy_dir = room[1].ca_path.parent
            import autograde
            assert Path(autograde.__file__).is_relative_to(live_entry.SOURCE / "src")
            assert room[1].configured_workers == 4
            supervisor.run(live, room, temp, queue, events.append, headless=True)
            assert not any((live_entry.SOURCE / "web" / n).exists() for n in ("node_modules", ".next"))
    assert not temp.exists() and not proxy_dir.exists()
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", app], check=True)
    proof.update(version="10.49.14", private_python="3.12.16", synthetic=True, public_network=False,
                 embedded_proxy=True, local_grading=True, student_count=2, cleanup=True,
                 launcher_messages=events[-2:], production_approved=False,
                 files={p.name:sha256(p.read_bytes()).hexdigest() for p in sorted(evidence.glob("*.png"))})
    (evidence / "course.json").write_text(json.dumps(proof, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(proof, ensure_ascii=False))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("installation", type=Path)
    cli.add_argument("evidence", type=Path)
    args = cli.parse_args()
    exercise(args.installation.resolve(strict=True), args.evidence.resolve())
