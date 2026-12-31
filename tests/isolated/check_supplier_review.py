"""Check the saved supplier reader and ZIP without unpacking it to disk or using the build cache."""
from argparse import ArgumentParser
from base64 import b64decode, b64encode
from collections import Counter
from hashlib import sha256
from io import BytesIO
from itertools import product
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile
from zlib import decompress

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.qa_files import _read, _cli_path

TYPES = ("swc","markers","images","env","saxes")
WIDTHS = (320, 390, 620, 621, 860, 861, 1024, 1366)
TARGETS = {"ubuntu-amd64":262, "ubuntu-arm64":259, "macos-arm64":256}
THEMES = ("light","dark")


def digest(data):
    return sha256(data).hexdigest()


def examine(path, pin):
    html = _read(path, 8 << 20)
    assert digest(html) == pin
    for tag in (b"style", b"script"):
        unit, = re.findall(b"<"+tag+b">(.*?)</"+tag+b">", html, re.S)
        assert b"sha256-" + b64encode(sha256(unit).digest()) in html
    assert b"connect-src 'none'" in html and b"default-src 'none'" in html
    data, = re.findall(br'<script type="application/json" id="data">(.*?)</script>',html,re.S)
    packet = json.loads(data)
    raw = b64decode(packet["packet"], validate=True)
    assert digest(raw) == packet["sha256"]
    with ZipFile(BytesIO(raw)) as z:
        assert len(z.namelist()) == len(packet["entries"]) == 264
        assert set(z.namelist()) == packet["entries"].keys()
        files = {}
        for info in z.infolist():
            name = info.filename
            assert info.file_size < 2 << 20 and info.external_attr >> 16 == 0o100600
            start, size, expected, sha = packet["entries"][name]
            body = z.read(info)
            assert expected == len(body) and info.compress_size == size and digest(body) == sha
            assert decompress(raw[start:start+size],-15) == body
            files[name] = body
    sums = "".join(digest(body)+"  "+name+"\n" for name,body in sorted(files.items()) if name!="SHA256SUMS")
    assert files["SHA256SUMS"] == sums.encode()
    text = files["evidence.json"].decode()
    assert not re.search(r"/Users/|/private/var/|/home/|file://",text)
    r = json.loads(text)
    assert r["schema"]=="autograde.supplier-evidence.v1" and r["release"]=="3d1ca87cd4ba"
    assert all(r[k] is False for k in ("license_review_complete","redistribution_approved","production_approved",
                                       "document_signed","full_sbom","approvals_transferred"))
    assert r["candidate"]["production_approved"] is r["candidate"]["school_delivery_verified"] is False
    assert set(r["profiles"]) == {ed+"-"+t for ed in ("standard","google") for t in TARGETS}
    assert len(r["packages"])==9 and len({c["scope_sha256"] for c in r["markers"]["copies"]})==3
    for key, row in r["profiles"].items():
        target = row["target"]
        assert set(row["gaps"])==set(TYPES) and key==row["edition"]+"-"+target
        for kind, package in row["gaps"].items():
            name = "requests/"+kind+".txt"
            assert package.encode() in files[name] and r["packages"][package]["family"]==kind
        native = r["images"]["targets"][target]
        assert row["gaps"]["images"]==native["sha256"]
        assert native["native_sha256"]==r["vips"]["targets"][target]["native_sha256"]
        assert len(native["components"])==29
        compiler = r["swc"]["targets"][target]
        assert compiler["archive_sha256"]==row["gaps"]["swc"] and len(compiler["ids"])==TARGETS[target]
        assert len(compiler["git_files"])==7 and set(compiler["git_files"])==set(r["swc"]["git"]["files"])
    refs = [item["sha256"] for pkg in r["packages"].values() for item in pkg["references"]]
    refs += [item["sha256"] for group in ("env","vips") for lib in r[group]["libraries"]
             for source in lib["sources"] for item in source["notices"]]
    rust = r["swc"]["crates"]
    assert Counter(row["status"] for row in rust.values())=={"unresolved":2,"repository":68,"crate":195}
    for row in [*rust.values(),r["swc"]["git"]]:
        refs.extend(row["notices"].values())
    assert len(refs)==553 and len(set(refs))==256
    for token in set(refs):
        body = files["texts/"+token+".txt"]
        assert digest(body)==token and body.decode().strip()
    assert {n for n in files if n.startswith("texts/")} == {"texts/"+k+".txt" for k in refs}
    assert set(files)=={"SHA256SUMS","README.txt","evidence.json"} | {"texts/"+k+".txt" for k in refs} | {
        "requests/"+name+".txt" for name in TYPES}
    return raw, files, r


def fits(page):
    bad = page.evaluate("""() => Array.from(document.querySelectorAll(
      'body,main,section,div,details,summary,dialog,button,dd,label')).filter(e =>
      e.clientWidth && e.scrollWidth > e.clientWidth+2).map(e => [e.tagName,e.id,e.clientWidth,e.scrollWidth])""")
    assert not bad, (page.viewport_size,bad[:4])


def save(button):
    with button.page.expect_download() as started:
        button.click()
    download = started.value
    result = download.path().read_bytes()
    download.delete()
    return result


def show(page, kind):
    if page.locator("#family").is_visible():
        page.select_option("#family",kind)
    else:
        page.locator("#options button").nth(TYPES.index(kind)).click()


def photo(page, shots, filename):
    if shots:
        page.evaluate("window.scrollTo(0,0)")
        with (shots/filename).open("xb") as f:
            f.write(page.screenshot(animations="disabled"))


def exercise(path, shots, raw, files, r):
    from playwright.sync_api import expect, sync_playwright
    if shots:
        shots.mkdir(mode=0o700)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome",chromium_sandbox=True)
        try:
            version = browser.version
            home = {"width":1366,"height":920}
            context = browser.new_context(offline=True,locale="ko-KR",viewport=home,service_workers="block")
            page = context.new_page()
            page.set_default_timeout(3000)
            page.on("pageerror",lambda error: errors.append(str(error)))
            page.on("request",lambda req: errors.append(req.url) if req.url.startswith(("https:","http:")) else None)
            page.goto(path.as_uri())
            expect(page.locator("#ready")).to_be_visible()
            assert not errors
            photo(page,shots,"review.png")
            assert save(page.locator("#save")) == raw
            page.locator("#compare > summary").click()
            for edition,target in product(("google","standard"),TARGETS):
                page.select_option("#target",target)
                page.select_option("#edition",edition)
                profile = r["profiles"][edition+"-"+target]
                assert profile["installer_sha256"] in page.locator("#hashes").inner_text()
                assert r["candidate"]["editions"][edition]["installer"] in page.locator("#hashes").inner_text()
                for kind in TYPES:
                    show(page,kind)
                    pkg = r["packages"][profile["gaps"][kind]]
                    expect(page.locator("#package")).to_have_text(pkg["name"]+" "+pkg["version"])
                    page.locator("#packageInfo summary").click()
                    assert pkg["sha256"] in page.locator("#proof").inner_text()
                    if edition=="standard" and target=="macos-arm64":
                        assert save(page.locator("#request")) == files["requests/"+kind+".txt"]
                    if kind=="swc":
                        page.select_option("#filter","원문 미확인")
                        assert page.locator("#entries > details").count()==2
                    fits(page)
            page.locator("#compare > summary").click()
            show(page,"swc")
            page.locator("#more").press("Enter")
            assert page.locator("#entries > details").count()==36
            page.fill("#search","mdxjs")
            page.select_option("#filter","Git 소스 원문")
            page.select_option("#edition","google")
            page.select_option("#target","ubuntu-arm64")
            assert page.locator("#filter").input_value()=="Git 소스 원문"
            assert page.locator("#search").input_value()=="mdxjs"
            page.locator("#entries summary").press("Enter")
            opener = page.locator("#entries button").first
            opener.click()
            expect(page.locator("#viewer")).to_be_visible()
            git_pin, = r["swc"]["git"]["notices"].values()
            body = files["texts/"+git_pin+".txt"]
            assert page.locator("#text").text_content()==body.decode()
            assert save(page.locator("#original"))==body
            page.keyboard.press("Escape")
            expect(opener).to_be_focused()
            page.fill("#search","no-matching-component")
            assert page.locator("#entries > details").count()==0
            page.locator("#reset").click()
            expect(page.locator("#search")).to_be_focused()
            assert page.locator("#entries > details").count()==12
            for width,theme in product(WIDTHS,THEMES):
                page.set_viewport_size(dict(home,width=width))
                page.emulate_media(color_scheme=theme)
                for kind in TYPES:
                    show(page,kind)
                    page.locator("#packageInfo summary").click()
                    page.locator("#entries summary").first.click()
                    fits(page)
                    if width==390 and theme=="dark" and kind=="markers":
                        page.locator("#packageInfo summary").click()
                        photo(page,shots,"mobile.png")
                    if width==320 and kind=="env":
                        page.locator("#entries button").first.click()
                        expect(page.locator("#viewer")).to_be_visible()
                        fits(page)
                        page.locator("#close").click()
            assert not errors,errors
            context.close()
        finally:
            browser.close()
    return dict(chrome=version, widths=WIDTHS, themes=THEMES, layouts=len(WIDTHS)*len(THEMES)*len(TYPES),
                verified_downloads=7, compared_profiles=6, outbound_requests=0, offline=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("--html",type=_cli_path,required=True)
    parser.add_argument("--sha256",required=True)
    parser.add_argument("--browser",action="store_true")
    parser.add_argument("--screens",type=_cli_path)
    args = parser.parse_args()
    if not __debug__ or (args.screens and not args.browser):
        parser.error("Keep assertions enabled. Screenshots require --browser.")
    archive, payloads, report = examine(args.html,args.sha256)
    output = dict(release=report["release"],candidate=report["candidate"]["source_commit"][:12],
                  sha256=args.sha256,zip_sha256=digest(archive),entries=len(payloads),
                  texts=256,references=553,production_approved=False,verified=True)
    if args.browser:
        output["browser"] = exercise(args.html,args.screens,archive,payloads,report)
    print(json.dumps(output,indent=2,sort_keys=True))
