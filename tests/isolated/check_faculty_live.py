"""End-to-end exercise of an already prepared local trial, without live data or visible windows."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import re
import shutil
import sys


def exercise(home, evidence):
    if not __debug__:
        raise ValueError("Checks require Python assertions")
    from playwright.sync_api import expect

    runtime = home.resolve(strict=True) / ".live"
    sys.path.insert(0, str(runtime))
    import faculty_live
    assert faculty_live.HERE == runtime
    before = set((faculty_live.ROOT / "build").glob("tls-class-*"))
    evidence.mkdir(mode=0o700)
    with faculty_live.start(True) as trial, TemporaryDirectory(prefix="faculty-qa-") as temp:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from verify_faculty_live import verify
        from test_python_submission_guidance import CODE
        session = trial.materials.parent
        stage = Path(temp)
        control = trial.control
        for scheme in ("light", "dark"):
            control.emulate_media(color_scheme=scheme)
            for width in (1366, 1024, 768, 375, 320):
                control.set_viewport_size({"width": width, "height": 844})
                assert control.evaluate("document.body.scrollWidth <= window.innerWidth")
                if width in (1366, 375):
                    control.screenshot(path=evidence / f"{scheme}-{width}.png", full_page=True)
        control.set_viewport_size({"width": 1366, "height": 900})
        control.emulate_media(color_scheme="light")
        trial.deadline -= 80
        control.reload()
        expect(control.locator("#timer")).to_have_text(re.compile(r"^43:[0-5][0-9]$"))
        trial.smoke()
        assert not control.evaluate("async () => (await window.facultyAction('not-a-command')).ok")
        assert not control.evaluate("async () => (await window.facultyAction({})).ok")
        assert not trial.action({"page": trial.views["a"], "frame": control.main_frame}, "end")["ok"]
        assert trial.active()
        for role, page in trial.views.items():
            control.locator("#" + role).click()
            expect(control.locator("#status")).to_contain_text(faculty_live.PEOPLE[role])
            assert trial.views[role] == page
            expect(page).to_have_title(re.compile(r"^\[" + faculty_live.PEOPLE[role] + r"\]"))
        control.locator("#kit").click()
        expect(control.locator("#status")).to_contain_text("Finder")
        assert (trial.materials / "1-60.py").read_bytes() == (CODE / "partial.py").read_bytes()
        assert (trial.materials / "2-100.py").read_bytes() == (CODE / "solution.py").read_bytes()
        assert sorted(p.name for p in (trial.materials / "학생용").iterdir()) == ["Autograde-Student-Bicycle.zip"]
        teacher = stage / "instructor-only"
        teacher.mkdir()
        name = "Autograde-Instructor-Bicycle.zip"
        shutil.copyfile(trial.materials / name, teacher / name)
        proof = verify(control, trial.views, trial.origin, trial.course, trial.admin, stage, stage, trial.materials)
        control.bring_to_front()
        control.screenshot(path=evidence / "finished.png", full_page=True)
        downloads = trial.materials / "받은 파일" / "교수자"
        assert len(list(downloads.glob("*/*.csv"))) >= 2
        assert len(list(downloads.glob("*/*.zip"))) >= 2
        assert not trial.errors, trial.errors
        # A closed original tab must not discard another tab in the same role.
        sibling = trial.views["b"].context.new_page()
        assert sibling.goto(trial.origin + "/app/student").ok
        expect(sibling.locator("body")).to_contain_text("990002")
        trial.views["b"].close()
        control.locator("#b").click()
        expect(control.locator("#status")).to_contain_text("학생 B")
        assert trial.views["b"] is sibling and not sibling.is_closed()
        control.locator("#teacher").click()
        expect(control.locator("#status")).to_contain_text("교수자")
        trial.views["b"].close()
        control.locator("#b").click()
        expect(control.locator("#status")).to_contain_text("학생 B")
        expect(trial.views["b"].locator("body")).to_contain_text("990002")
        control.locator("#end").click()
        control.locator("#confirm-end").click()
        control.wait_for_timeout(200)
        assert not trial.active()
    assert not session.exists()
    assert set((faculty_live.ROOT / "build").glob("tls-class-*")) == before
    assert not trial.browser.is_connected()
    return dict(proof, synthetic=True, published_to_school=False, layouts=10, preserved_sibling_tab=True,
                downloads_checked=4, official_file_uploads=2, official_editor_submissions=1,
                normal_shutdown_cleanup=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path)
    parser.add_argument("evidence", type=Path)
    opts = parser.parse_args()
    print(json.dumps(exercise(opts.home, opts.evidence), ensure_ascii=False))
