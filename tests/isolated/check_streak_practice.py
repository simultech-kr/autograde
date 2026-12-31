"""Run the distributed student HTML from a fresh offline Chrome profile, with real WebAssembly."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from scripts.streak_class import build
from scripts.score_workshop.build import _row

SIZES = [(1366, 768, 'light'), (1024, 720, 'dark'), (375, 812, 'dark'), (320, 720, 'light')]


def exercise(browser, path, output, viewport, row):
    w, h, scheme = viewport
    faults = []
    with browser.new_context(offline=True, service_workers="block", color_scheme=scheme,
                             viewport={"width":w,"height":h}, accept_downloads=True) as ctx:
        ctx.on("request", lambda req: faults.append("external request") if req.url.startswith(("https:","http:")) else None)
        page = ctx.new_page()
        page.set_default_timeout(8000)
        page.on("pageerror",lambda e: faults.append(str(e)))
        page.on("console", lambda m: faults.append(m.text[:180]) if m.type=="error" else None)
        page.goto(path.as_uri())
        at = page.locator
        click = lambda key: at("#"+key).click()
        def shot(name):
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (w,name)
            if w in (1366,375):
                page.screenshot(path=output/f"{name}-{w}.png",full_page=True)
        def score(now, best, step):
            expect(at("#now")).to_have_text(str(now))
            expect(at("#best")).to_have_text(str(best))
            expect(at("#progress")).to_have_text(f"{step} / 6")
            assert at("#steps tr[data-pass]").count() == step
            assert at("#score-list label[data-pass]").count() == step
        score(0,0,0)
        expect(at("#begin")).to_be_disabled()
        expect(at("#reason")).to_be_empty()
        expect(at("#editor")).to_be_hidden()
        shot("question")
        at("#predictions span").nth(5).click()
        click("begin")
        score(1,1,1)
        click("forward")
        click("forward")
        score(0,2,3)
        shot("break")
        click("backward")
        score(2,2,2)
        for _ in range(4): click("forward")
        score(3,3,6)
        expect(at("#reason")).to_contain_text("총 5회")
        expect(at("#reason")).to_contain_text("예상과 다릅니다")
        shot("prediction")
        click("again")
        score(0,0,0)
        third = at("#score-list input").nth(2)
        for value in ["", "-1","101","7.0","1e1"," 5","<p>"]:
            third.fill(value)
            expect(at("#invalid-score")).to_be_visible()
            expect(at("#practice")).to_be_disabled()
            expect(at("#skip")).to_be_disabled()
        third.fill("70")
        expect(at("#scenario")).to_have_value("equal")
        def trace():
            click("skip")
            for _ in range(5): click("forward")
        trace()
        score(6,6,6)
        for k,now,best in [("early",2,3),("none",0,0)]:
            at("#scenario").select_option(k)
            trace()
            score(now,best,6)
        third.fill("100")
        expect(at("#scenario")).to_have_value("edit")
        trace()
        score(0,1,6)
        click("forward")
        expect(at("#sequence-text")).to_have_text("69 51 100 0 62 57")
        starter = json.loads(row["studentJson"])[0]["starter"]
        expect(at("#source")).to_have_value(starter)
        if w in (1024,1366):
            box = at("#run").bounding_box()
            assert box["y"]+box["height"] <= h, box
        click("rules")
        expect(at("#body")).to_contain_text("공개 예제")
        expect(at("#body")).to_contain_text("71 72 69 70 70 75 → 3")
        page.keyboard.press("Escape")
        if w not in (1366,375):
            assert not faults, faults
            return
        at("#source").fill(row["negative"])
        click("run")
        expect(at("#count")).to_have_text("2 / 3 통과",timeout=45000)
        expect(at("#feedback")).to_contain_text("69점 앞의 2회와 뒤의 3회")
        expect(at("#actual")).to_contain_text("5")
        shot("hint")
        click("walk")
        click("start-over")
        click("practice")
        expect(at("#source")).to_have_value(row["negative"])
        click("trial")
        expect(at("#sequence-feedback")).to_contain_text("기대 3 · 내 출력 5", timeout=16000)
        expect(at("#count")).to_have_text("2 / 3 통과")
        at("#source").fill(row["solution"])
        expect(at("#sequence-feedback")).to_be_empty()
        expect(at("#count")).to_be_empty()
        click("run")
        expect(at("#count")).to_have_text("3 / 3 통과",timeout=45000)
        expect(at("#status")).to_contain_text("이전 최고 2 / 3")
        expect(at("#feedback")).to_contain_text("아직 제출되지 않았습니다")
        click("walk")
        third.fill("70")
        click("practice")
        click("trial")
        expect(at("#sequence-feedback")).to_contain_text("기대 6 · 내 출력 6 · 일치합니다", timeout=16000)
        expect(at("#status")).to_contain_text("실행 2회")
        click("export")
        expect(at("#body")).to_contain_text("공용 PC")
        with page.expect_download() as event:
            page.get_by_role("button",name="파일 저장",exact=True).click()
        export = event.value
        assert export.suggested_filename == "main.py" and export.path().read_bytes() == row["solution"].encode()
        export.delete()
        at("#source").fill("while True:\n    pass")
        click("trial")
        expect(at("#walk")).to_be_disabled()
        click("stop")
        expect(at("#sequence-feedback")).to_contain_text("중지")
        expect(at("#walk")).to_be_enabled()
        click("clear")
        page.get_by_role("button",name="전체 초기화").click()
        score(0,0,0)
        click("practice")
        expect(at("#sequence-feedback")).to_be_empty()
        expect(at("#sequence-text")).to_have_text("71 72 69 70 70 75")
        expect(at("#source")).to_have_value(starter)
        expect(at("#history")).to_be_disabled()
        expect(at("#count")).to_be_empty()
        assert not ctx.cookies()
        assert page.evaluate("!localStorage.length && !sessionStorage.length")
        assert not faults, faults


def run(student, server, output, target=45):
    files = build.resources(server, target)
    raw = student.read_bytes()
    assert raw == files["student/" + build.STUDENT]
    row = _row("streak",70)
    output.mkdir(mode=0o700)
    with TemporaryDirectory(prefix="학생 실습 ") as directory:
        path = Path(directory).resolve()/build.STUDENT
        path.write_bytes(raw)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome",chromium_sandbox=True) as browser:
            for size in SIZES:
                exercise(browser,path,output,size,row)
            report = dict(chrome=browser.version, sha256=sha256(raw).hexdigest(), viewports=SIZES, synthetic=True,
                          executed_python_at=[1366,375], custom_scores=[69,70], hits=[2,3],
                          previous_best=2, examples=3, export_matches_source=True, stopped_loop=True,
                          session_reset=True, server_submission=False, external_requests=0)
    (output/"practice.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report))


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--student",type=Path,required=True)
    parser.add_argument("--server",type=Path,required=True)
    parser.add_argument("--target",type=int,choices=(45,46),default=45)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if not __debug__ or not sys.flags.isolated:
        parser.error("Use python3.12 -IB")
    os.umask(0o077)
    run(args.student,args.server,args.output,args.target)
