"""Run the shipped inventory reader and the six pinned school pages in offline Chrome."""
from argparse import ArgumentParser
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]
from scripts import build_school_installed as kit
from scripts.qa_files import _cli_path, _read
from scripts.school_evidence import bundle
from check_school_evidence_ui import layouts, shot

ASSETS = ROOT / "docs/testing/assets/grade215"


def samples(key):
    edition, target = key.split("-",1)
    return ASSETS / ("mac/"+edition if target == "macos-arm64" else "ubuntu/"+key)


def choose(page, sources, state, fragment=""):
    control = "#again" if page.locator("#result").is_visible() else "#open"
    with page.expect_file_chooser() as event:
        page.locator(control).click()
    expect(page.locator("#result")).to_be_hidden()
    expect(page.locator("#verdict")).to_have_text("")
    event.value.set_files(sources)
    if state == "error":
        expect(page.locator("#error")).to_be_visible()
        expect(page.locator("#error")).to_contain_text(fragment)
        expect(page.locator("#result")).to_be_hidden()
        expect(page.locator("#rows tr")).to_have_count(0)
        expect(page.locator("#open")).to_be_focused()
    else:
        expect(page.locator('#result[data-state="'+state+'"]')).to_be_visible()
        expect(page.locator("#verdict")).to_be_focused()
        expect(page.locator("#verdict")).to_contain_text(fragment)
    assert page.locator("#files").evaluate("el => el.files.length === 0")


def exercise(p, key, shots):
    folder = samples(key)
    mac = "macos" in key
    count = 112 if key.startswith("standard-") else 120
    review, bom, delta = (folder / name for name in ("review.json","installed.cdx.json","difference.json"))
    alternate = samples(("google-" if count == 112 else "standard-") + key.split("-",1)[1])
    choose(p,[review],"single","요약")
    expect(p.locator("#notes")).to_contain_text("요약만")
    choose(p,[bom],"single","명세")
    expect(p.locator("#stamp")).to_contain_text("시각이 없습니다")
    choose(p,[bom, review],"matched","일치")
    expect(p.locator("#good")).to_have_text(str(count - 33))
    expect(p.locator("#tools")).to_have_text("1")
    expect(p.locator("#absent")).to_have_text("32")
    expect(p.locator("#stamp")).to_contain_text(json.loads(review.read_bytes())["checked_at"])
    expect(p.locator("#rows tr")).to_have_count(10)
    expect(p.locator("#prev")).to_be_disabled()
    p.locator("#next").click()
    expect(p.locator("#counter")).to_have_text("2 / 12")
    p.locator("#prev").click()
    assert p.evaluate("() => { dispatchEvent(new Event('beforeprint'));return document.querySelectorAll('#rows tr').length }") == count
    p.evaluate("dispatchEvent(new Event('afterprint'))")
    expect(p.locator("#rows tr")).to_have_count(10)
    if key == "standard-macos-arm64":
        document = p.pdf(format="A4")
        assert document.startswith(b"%PDF-") and len(re.findall(rb"/Type\s*/Page\b",document)) >= 3
        expect(p.locator("#rows tr")).to_have_count(10)
    p.locator("#filter").select_option("notice")
    expect(p.locator("#rows tr")).to_have_count(5)
    total = layouts(p)
    if key == "standard-macos-arm64":
        assert len(re.findall(rb"/Type\s*/Page\b",p.pdf(format="A4"))) == 1
        shot(p,shots,"matched.png")
    p.locator("#query").fill("CLIENT-ONLY")
    expect(p.locator("#rows tr")).to_have_count(1)
    assert "client-only" in p.locator("#rows").inner_text()
    p.locator("#query").fill("not a package")
    expect(p.locator("#empty")).to_be_visible()
    p.locator("#reset").click()
    expect(p.locator("#query")).to_be_focused()
    for value, expected in (("optional",32),("installed",count-32),("different",0)):
        p.locator("#filter").select_option(value)
        expect(p.locator("#count")).to_contain_text(str(expected)+"개")
    choose(p,[delta],"difference","설치 차이")
    expect(p.locator("#filter")).to_have_value("different")
    expect(p.locator("#rows tr")).to_have_count(1 if mac else 2)
    expect(p.locator("#rows")).to_contain_text("필수 항목 누락" if mac else "내용 불일치")
    assert "client-only" in p.locator("#rows").inner_text()
    total += layouts(p)
    if key == "google-ubuntu-amd64":
        p.emulate_media(color_scheme="dark")
        shot(p,shots,"difference.png")
        p.set_viewport_size({"width":390,"height":1180})
        shot(p,shots,"mobile.png")
        p.set_viewport_size({"width":1200,"height":880})
        p.emulate_media(color_scheme="light")
    choose(p,[delta,bom],"error","설치 차이")
    choose(p,[review,alternate/"installed.cdx.json"],"error","서로 다른")
    choose(p,[review,review],"error","같은 종류")
    choose(p,[review,bom],"matched")
    p.locator("#clear").click()
    expect(p.locator("#open")).to_be_focused()
    expect(p.locator("#count")).to_have_text("")
    expect(p.locator("#rows tr")).to_have_count(0)
    return total


def invalid(p, media):
    sample = samples("standard-macos-arm64")
    a,b = sample/"review.json",sample/"installed.cdx.json"
    review, cdx = a.read_bytes(), b.read_bytes()
    def bad(body, message="원본"):
        choose(p, [{"name":"test.json","mimeType":"application/json","buffer":body}], "error",message)
    choose(p,[ASSETS.parent/"grade194/sample.json"],"error","이전 판")
    choose(p,[a,samples("standard-ubuntu-arm64")/"installed.cdx.json"],"error","서로 다른")
    choose(p,[media / kit.inputs.base.FOLDER / "sbom/standard-macos-arm64.cdx.json"],"error","설치 전")
    choose(p,[a,b,a],"error","1~2개")
    bad(b'{"schema":"autograde.inspection.v1"}',"report.json")
    bad(b"x"*(512*1024+1),"512 KiB")
    bad(review[:-5])
    bad(review.replace(b'"code":"ok"',b'"code":"ok","code":"ok"'))
    bad(review.replace(b'"present"',b'"missing"',1))
    bad(review.replace(b'"cffi"',b'"<b>unexpected</b>"',1))
    bad(review.replace(b'"production_approved":false',b'"production_approved":true'))
    bad(cdx.replace(b'"component-2"',b'"component-1"',1),"지문")
    bad(cdx.replace(b"site-packages/cffi-",b"site-packages/moved-",1),"지문")
    doc = json.loads(cdx)
    doc["components"].pop(0)
    bad((json.dumps(doc,indent=2)+"\n").encode(),"지문")
    bad(cdx.replace(b'"MIT"',b'"changed"',1),"지문")
    # A delayed successful result cannot erase the rejection of the next selection.
    p.evaluate("""() => {
        const load = File.prototype.arrayBuffer;
        File.prototype.arrayBuffer = async function() {
          delete File.prototype.arrayBuffer;
          const bytes = await load.call(this);
          return new Promise(resolve => {window.resumeRead = () => resolve(bytes)});
        };
    }""")
    p.locator("#files").set_input_files(a)
    p.wait_for_function("() => typeof window.resumeRead === 'function'")
    bad(b"{}")
    p.evaluate("() => new Promise(done=>{window.resumeRead();requestAnimationFrame(()=>done())})")
    expect(p.locator("#error")).to_be_visible()
    expect(p.locator("#result")).to_be_hidden()
    return layouts(p)


def run(media, shots, archive):
    # Check every byte before opening any HTML. Do not extract user-supplied paths.
    raw = _read(archive, 1<<20)
    parts = kit.files(media)
    assert raw == kit.archive({kit.FOLDER+"/"+name: content for name,content in parts.items()})
    with ZipFile(BytesIO(raw)) as file:
        html = file.read(kit.FOLDER+"/START.html")
    external, errors, checked = [], [], {}
    with TemporaryDirectory() as folder, sync_playwright() as driver:
        work = Path(folder).resolve()
        path = work / "START.html"
        path.write_bytes(html)
        browser = driver.chromium.launch(channel="chrome")
        ctx = browser.new_context(offline=True, locale="ko-KR", timezone_id="Asia/Seoul")
        ctx.on("request",lambda req: external.append(req.url) if not req.url.startswith("file:") else None)
        ctx.on("weberror",lambda exc:errors.append(str(exc.error)))
        ctx.on("console",lambda msg:errors.append(msg.text[:200]) if msg.type == "error" else None)
        page = ctx.new_page()
        page.set_default_timeout(4500)
        page.goto(path.as_uri())
        expect(page.locator("#version")).to_have_text(kit.VERSION)
        expect(page.locator("#digest")).to_have_text(kit.digest(parts[kit.PROGRAM]))
        page.locator("#guide summary").click()
        page.locator("#limits summary").click()
        total = layouts(page)
        page.locator("#limits summary").click()
        page.locator("#guide summary").click()
        shot(page,shots,"start.png")
        total += invalid(page,media)
        for key,inputs,_,source in bundle.portals(media):
            total += exercise(page,key,shots)
            original = work / (key+".html")
            original.write_bytes(source)
            view = ctx.new_page()
            view.goto(original.as_uri())
            expect(view.locator("#ready")).to_be_visible()
            alt = ("google-" if key.startswith("standard-") else "standard-") + key.split("-",1)[1]
            for expected,variant in (("matched",key),("different",alt)):
                view.locator("#installed").set_input_files(samples(variant)/"installed.cdx.json")
                expect(view.locator("#result")).to_have_attribute("data-state",expected)
            view.close()
            checked[key] = inputs["components.html"]["sha256"]
        assert len(checked) == 6 and not external and not errors, (len(checked),external,errors)
        ctx.close()
        browser.close()
    assert not work.exists() and raw == _read(archive, 1<<20)
    return dict(release=kit.VERSION, zip_sha256=kit.digest(raw), offline=True, external_requests=len(external),
                layouts=total, matched_pairs=6, single_reports=12, differences=6, school_pages=checked,
                school_page_mismatch_refused=6, cross_edition_refused=6, cross_target_refused=True,
                delayed_read_discarded=True, print_all_pages=True, private_workspace_removed=True,
                production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--media",required=True,type=_cli_path)
    parser.add_argument("--screens",type=_cli_path)
    parser.add_argument("--zip",type=_cli_path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Assertions must be enabled")
    if args.screens:
        args.screens.mkdir(mode=0o700)
    print(json.dumps(run(args.media, args.screens, args.zip or args.media/kit.ZIP), indent=2,sort_keys=True))
