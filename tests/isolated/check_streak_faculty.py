"""Test the two ZIPs as received, in a fresh offline Chrome profile."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT),str(ROOT / "src")]
from scripts.streak_class import build, package


def exercise(browser, root, output, width, height, theme, js, target):
    issues=[]
    with browser.new_context(offline=True,service_workers="block",color_scheme=theme,
                             java_script_enabled=js, viewport=dict(width=width,height=height)) as ctx:
        ctx.on("request", lambda req: issues.append("external") if req.url.startswith(("http:","https:")) else None)
        page = ctx.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror",lambda error:issues.append(str(error)))
        page.on("console",lambda m:issues.append(m.text[:90]) if m.type=="error" else None)
        if js:
            page.add_init_script("Object.defineProperty(navigator,'clipboard',{value:{writeText:()=>Promise.reject(new Error('offline'))}})")
        page.goto((root/"START.html").as_uri())
        at=page.locator

        def capture(name):
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            page.screenshot(path=output/f"{name}-{width}.png",full_page=True)
        expect(at("article:visible")).to_have_count(1 if js else 5)
        assert page.evaluate("Array.from(document.images).every(i=>i.complete && i.naturalWidth>0)")
        if not js:
            assert not issues, issues
            return
        capture("start")
        at("#part-1 summary").click()
        if target == 46:
            student_zip = package.names(target)[1] + ".zip"
            handout = student_zip, sha256((root/student_zip).read_bytes()).hexdigest()
            expect(at("aside a[download]")).to_have_text("학생용 ZIP 받기 ↓")
            expect(at("aside a[download]")).to_have_count(1)
        else:
            handout = "student/starter.zip",build.STARTER
        for filename,digest in [("faculty/instructor.zip",build.INSTRUCTOR),handout]:
            with page.expect_download() as requested:
                at(f'a[href="{filename}"]').click()
            result=requested.value
            assert result.suggested_filename==filename.split("/")[-1]
            assert sha256(result.path().read_bytes()).hexdigest()==digest
            result.delete()
        if target == 46:
            candidate, decision = at("#candidate"), at("#decision")
            with page.expect_file_chooser() as picker:
                at("#pick").click()
            picker.value.set_files(root/student_zip)
            expect(decision).to_have_text("학생용 ZIP과 일치합니다")
            capture("distribution")
            # A misleading filename must not turn an answer key into a handout.
            def disguised(data):
                candidate.set_input_files(dict(name=student_zip, mimeType="application/zip", buffer=data))
            disguised((root/"faculty/instructor.zip").read_bytes())
            expect(decision).to_have_text("이 파일은 공유하지 마세요")
            expect(at("#reason")).to_contain_text("정답")
            capture("warning")
            candidate.set_input_files(root/"student/starter.zip")
            expect(decision).to_have_text("IDE 시작 파일만 들어 있습니다")
            disguised(b"changed")
            expect(at("#reason")).to_contain_text("내용이 다릅니다")
            disguised(b"")
            expect(at("#reason")).to_contain_text("크기가 다릅니다")
            # A late read of an earlier valid ZIP must never overwrite a stop.
            page.evaluate("""() => {
                const original = File.prototype.arrayBuffer;
                File.prototype.arrayBuffer = function() {
                    const pending = original.call(this);
                    File.prototype.arrayBuffer = original;
                    return new Promise(resolve => { window.resumeRead = () => resolve(pending); });
                };
            }""")
            candidate.set_input_files(root/student_zip)
            expect(at("#verdict")).to_have_attribute("data-result","reading")
            disguised(b"changed")
            expect(at("#reason")).to_contain_text("내용이 다릅니다")
            page.evaluate("() => window.resumeRead()")
            at("#dismiss").click()
            expect(at("#verdict")).to_be_hidden()
            assert not candidate.input_value()
            expect(at("#pick")).to_be_focused()
        with ctx.expect_page() as opened:
            at("a[target=_blank]").click()
        student = opened.value
        expect(student.locator("#question")).to_be_visible()
        assert student.evaluate("!window.opener")
        student.close()
        page.bring_to_front()
        expect(at("#prev")).to_be_disabled()
        page.keyboard.press("ArrowRight")
        expect(at("#part-2")).to_be_visible()
        capture("predict")
        at("#part-2 figure button").click()
        expect(at("#zoom")).to_be_visible()
        page.keyboard.press("ArrowRight")
        expect(at("#part-2")).to_be_visible()
        page.keyboard.press("Escape")
        row=build._row("streak",70)
        for key,part in (("negative",2),("solution",4)):
            btn=at(f"#part-{part} button.example")
            btn.click()
            expect(at("#code")).to_have_value(row[key])
            at("#copy").click()
            expect(at("#copied")).to_contain_text("전체 선택")
            assert at("#code").evaluate("node=>node.selectionStart===0 && node.selectionEnd===node.value.length")
            for event in ("blur","beforeprint"):
                page.evaluate("name=>window.dispatchEvent(new Event(name))",event)
                expect(at("#example")).to_be_hidden()
                expect(at("#code")).to_have_value("")
                btn.click()
            page.emulate_media(media="print")
            expect(at("#code")).to_be_hidden()
            page.emulate_media(media="screen")
            page.keyboard.press("Escape")
            expect(at("#code")).to_have_value("")
            if part==2:
                at("#next").click()
                capture("submit")
                page.keyboard.press("ArrowRight")
                capture("revision")
        at("#next").click()
        at("#part-5 summary").click()
        expect(at("table tbody tr")).to_have_count(4)
        if target == 45:
            expect(at("td.slow").first).to_be_visible()
        else:
            durations=at("tbody td").all_inner_texts()
            waits = [float(t[:-1]) for t in durations if t.endswith("초")]
            assert len(waits) == 8
            slow = sum(n > 30 for n in waits)
            expect(at("td.slow")).to_have_count(slow)
            expect(at("#part-5 details")).to_contain_text(
                f"8회 중 {slow}회" if slow else "8회는 모두 30초 이내")
        capture("capacity")
        at("#part-5 summary").click()
        capture("finish")
        at("#next").click()
        expect(at("#part-1")).to_be_visible()
        expect(at("#code")).to_have_value("")
        assert not ctx.cookies() and page.evaluate("!localStorage.length && !sessionStorage.length")
        assert not issues, issues


def verify(folder, output, target=45):
    output.mkdir(mode=0o700)
    checks = {}
    with TemporaryDirectory(prefix="오프라인 Python ") as tmp:
        temp=Path(tmp).resolve()
        _, public, private = package.names(target)
        teacher_files=["START.html","student/"+build.STUDENT,"student/starter.zip","faculty/instructor.zip","SHA256SUMS"]
        if target == 46:
            teacher_files.append(public+".zip")
        for stem, members in [(public, [build.STUDENT,"starter.zip"]), (private, teacher_files)]:
            name=stem+".zip"
            digest=sha256((folder/name).read_bytes()).hexdigest()
            assert (folder/(name+".sha256")).read_text()==digest+"  "+name+"\n"
            with ZipFile(folder/name) as z:
                assert z.namelist()==sorted(stem+"/"+m for m in members)
                for m in members:
                    ref=folder/("student" if stem==public else "")/m
                    assert z.read(stem+"/"+m)==ref.read_bytes()
            checks[name]=digest
        assert (folder/"START.html").read_bytes()==package.faculty(target)
        with ZipFile(folder/(private+".zip")) as z:
            z.extractall(temp)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome",chromium_sandbox=True) as browser:
            for width,height,theme in [(1366,768,"light"),(320,720,"dark"),(768,980,"light")]:
                exercise(browser,temp/private,output,width,height,theme,True,target)
            exercise(browser,temp/private,output,1366,768,"light",False,target)
            report=dict(chrome=browser.version,widths=[320,768,1366],packages=checks,js_disabled_readable=True,
                        copied_using_fallback=True,code_closed_on_blur_and_print=True,exercise_opened=True,
                        external_requests=0,production_approved=False)
            if target == 46:
                report.update(student_zip_verified=True, renamed_answer_key_rejected=True,
                              altered_zip_rejected=True, starter_recognized=True, interrupted_read_checked=True)
    (output/"faculty.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report))


if __name__=="__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--target",type=int,choices=(45,46),default=45)
    parser.add_argument("folder",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    if not __debug__ or not sys.flags.isolated:
        parser.error("Use python3.12 -IB")
    os.umask(0o077)
    verify(args.folder,args.output,args.target)
