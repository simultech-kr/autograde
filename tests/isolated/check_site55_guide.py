"""Offline Chrome worksheet checks with synthetic CLI-format records. No external probes or seat commands."""
from argparse import ArgumentParser
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from scripts.build_site55 import program
from scripts.site55 import cli, guide, receipt
from scripts.site55.catalog import GUIDANCE, LABELS
from scripts.site55.versions import RELEASES, identify
from unittest.mock import patch

WIDTHS = (320, 374, 375, 390, 620, 621, 680, 768, 880, 881, 1080, 1081, 1100, 1366)
THEMES = ("light", "dark")
STEPS = ("prepare", "seats", "compare", "field")
PORTAL, API = "https://lab.classroom.test:20010", "https://lab.classroom.test:20000"
NOW = int(time.time())
MOCK = """
window.fakeClock=__NOW__;
Date.now=()=>window.fakeClock*1000;
Object.defineProperty(navigator,'clipboard',{value:{writeText:async value=>{
 if(window.denied)throw new Error('mock permission denied');
 window.copied=value;
}}});
window.print=()=>{window.printed=true;window.dispatchEvent(new Event('beforeprint'));};
document.addEventListener('copy',e=>e.preventDefault(),true);
""".replace("__NOW__", str(NOW))

MEASURE = """
()=>{
 const errors=[], shown=e=>e.getClientRects().length>0;
 const rect=e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height]};
 const node=id=>document.getElementById(id);
 window.scrollTo(0,0);
 if(document.documentElement.scrollWidth>innerWidth)errors.push('page');
 for(const el of document.querySelectorAll('header,nav,nav a,h1,h2,h3,section,aside,.toolbar,p,button,pre,label,summary,select,fieldset,li,footer,td,th')){
  if(!shown(el))continue;
  const [x,y,w,h]=rect(el);
  if(x<-.5||x+w>innerWidth+.5||el.scrollWidth>el.clientWidth+1)errors.push(el.id||el.tagName);
  if(el.matches('nav a,button,select,summary,fieldset label')&&(h<44||w<44))errors.push('target '+(el.id||el.tagName));
  if(el.tagName==='SELECT'){
   const copy=el.cloneNode(true);copy.removeAttribute('id');
   Object.assign(copy.style,{position:'fixed',visibility:'hidden',width:'max-content',top:0,left:0});
   el.after(copy);
   if(el.offsetWidth<copy.offsetWidth)errors.push('clipped '+el.id);
   copy.remove();
  }
 }
 if(innerWidth>880&&Math.abs(rect(node('action'))[1]-rect(document.querySelector('aside'))[1])>1)errors.push('column alignment');
 if(Math.abs(rect(node('seat'))[1]-rect(node('os'))[1])>1)errors.push('select alignment');
 if(shown(node('copy'))){
  const bar=rect(document.querySelector('#commands .toolbar')),button=rect(node('copy'));
  if(Math.abs(bar[0]+bar[2]-button[0]-button[2])>1)errors.push('copy alignment');
 }
 return {menu:[...document.querySelectorAll('nav a')].map(rect),errors};
}
"""


def navigate(page, step):
    page.locator(f'nav a[href="#{step}"]').click()
    expect(page.locator("nav a[aria-current]")).to_have_attribute("href", "#" + step)
    expect(page.locator("#" + step)).to_be_visible()


def snapshot(page, captures, name):
    page.mouse.move(0, 0)
    page.evaluate("document.activeElement.blur();window.scrollTo(0,0)")
    captures[name + ".png"] = page.screenshot(full_page=True, animations="disabled")


def begin(page):
    page.fill("#portal", PORTAL.upper() + "/")
    page.click("#pair")
    assert page.input_value("#api") == API
    page.focus("#start")
    page.keyboard.press("Enter")
    expect(page.locator("#command")).to_be_visible()
    visit = page.inner_text("#visit")
    assert receipt.ID.fullmatch(visit)
    return visit


def check_addresses(page):
    inputs = ["HTTPS://LAB.CLASSROOM.TEST:443/", "https://lab", API, PORTAL, "https://10.3.4.8:1",
              "https://lab.example.edu", "HTTPS://TEST.EXAMPLE.EDU:20010/",
              "https://lab:18080", "https://lab:18081/", "https://lab:18082",
              "https://0xlab:65535/", "https://127.0.0.1", "http://example.edu", "https://user@host",
              "https://lab.edu/?x", "https://lab:0", "https://lab:0001", "https://lab:65536",
              "https://lab.", "https://a..b", "https://a-","https://-lab", "https://127.1", "https://1.2.3.01",
              "https://0x7f.0.0.1", "https://0.0.0.0", "https://169.254.1.1", "https://224.0.0.1",
              "https://[::1]", "https://a\n", "https://한글.example", "https://lab;$x", "https://" + "a"*64]
    actual = page.evaluate("a=>a.map(canonical)", inputs)
    for value, js in zip(inputs, actual, strict=True):
        try:
            expected = receipt.canonical(value)
        except receipt.Invalid:
            expected = None
        assert js == expected
    navigate(page, "compare")
    expect(page.locator("#need-visit")).to_be_visible()
    page.click("#focus-target")
    expect(page.locator("#portal")).to_be_focused()
    page.fill("#portal", PORTAL)
    page.click("#pair")
    assert page.input_value("#api") == API
    page.fill("#portal", "https://lab.classroom.test:443/")
    assert not page.input_value("#api") and not page.is_visible("#pair")
    expect(page.locator("#url-hint")).to_contain_text("다른 호스트 또는 포트")
    page.fill("#api", "https://portal.classroom.test/secret")
    page.click("#start")
    expect(page.locator("#api")).to_have_attribute("aria-invalid", "true")
    assert not page.text_content("#command")
    assert "secret" not in page.inner_text("body")
    navigate(page, "prepare")
    page.fill("#portal", PORTAL)
    page.click("#pair")
    return len(inputs)


def check_origins(page):
    school = "https://portal.classroom.test"
    grading = "https://grading.classroom.test"
    for resume in (False, True):
        if resume:
            page.click("#resume summary")
            page.fill("#resume-code", "7"*32)
        button = "#continue" if resume else "#start"
        for web, api, message in (
            (PORTAL, PORTAL, "다른 호스트 또는 포트"),
            (school.upper()+":443/", school, "다른 호스트 또는 포트"),
            (school, school.upper()+":443/", "다른 호스트 또는 포트"),
            ("https://portal.example.edu", grading, "예시 도메인"),
            (school, "https://api.example.edu", "예시 도메인"),
            (school+":18080", grading, "내부 포트"),
            (school, grading+":18081", "내부 포트"),
            (school, grading+":18082", "내부 포트"),
        ):
            page.fill("#portal", web)
            page.fill("#api", api)
            page.click(button)
            expect(page.locator("#target-error")).to_contain_text(message)
            assert not page.text_content("#visit") and not page.text_content("#command")
        page.fill("#portal", school.upper()+":443/")
        page.fill("#api", grading+":443/")
        assert not page.is_visible("#pair")
        page.click(button)
        expect(page.locator("#active")).to_be_visible()
        assert page.inner_text("#portal-value") == school and page.inner_text("#api-value") == grading
        assert f"--portal-url {school} --api-url {grading} " in page.text_content("#command")
        if resume:
            assert page.inner_text("#visit") == "7"*32
            expect(page.locator("#comparison")).to_be_visible()
        page.reload()
        navigate(page, "prepare")
    # A manual API entry is not a suggestion and must survive portal edits.
    page.fill("#portal", PORTAL)
    page.fill("#api", grading)
    page.fill("#portal", school+":8443")
    assert not page.is_visible("#pair") and page.input_value("#api") == grading
    page.fill("#portal", PORTAL)
    page.click("#pair")


def shell_guard(body, binary, application):
    # Substitute only the interpreter; a changed binary or existing output must never reach it.
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        stub = root / "python3.12"
        stub.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\" > called\n", encoding="utf-8")
        stub.chmod(0o700)
        target = root / application
        target.write_bytes(binary)
        result = root / body.split("--report ")[1].splitlines()[0]
        for condition in ("safe", "exists", "corrupt"):
            if condition == "exists":
                result.write_bytes(b"protected")
            if condition == "corrupt":
                result.unlink()
                target.write_bytes(b"changed")
            attempt = subprocess.run(["/bin/bash", "--noprofile", "--norc"], input=body.encode(),
                                     env={"PATH": f"{root}:/usr/bin:/bin:/sbin"}, capture_output=True, timeout=5, cwd=root)
            called = root / "called"
            assert (attempt.returncode == 0) == called.exists() == (condition == "safe")
            if condition == "exists":
                assert result.read_bytes() == b"protected"
            if called.exists():
                assert called.read_text().splitlines() == body.split("python3.12 ")[1].splitlines()[0].split()
                called.unlink()


def check_commands(page, binary, visit, application):
    navigate(page, "seats")
    for os_name, seat in product(("windows", "mac", "linux"), ("A", "B")):
        page.select_option("#os", os_name)
        page.select_option("#seat", seat)
        command = page.text_content("#command")
        assert sha256(binary).hexdigest() in command
        lines = command.splitlines()
        invocation, = [line.strip() for line in lines if " -ISB " in line]
        prefix = ("py -3.12 -ISB .\\" if os_name == "windows" else "python3.12 -ISB ") + application + " "
        assert invocation.startswith(prefix)
        args = cli.parse(invocation[len(prefix):].split())
        assert (args.portal_url, args.api_url, args.seat, args.visit) == (PORTAL, API, seat, visit)
        assert args.report == f"seat-{seat}-{visit[:8]}.json" == page.inner_text("#filename")
        if os_name == "windows":
            assert command.index("Test-Path") < command.index("Get-FileHash") < command.index(invocation)
            assert " -Algorithm SHA256" in command and "throw" in command
        else:
            shell_guard(command, binary, application)
    page.click("#copy")
    assert page.evaluate("window.copied") == page.text_content("#command")
    page.evaluate("window.denied=true;window.copied=null")
    page.click("#copy")
    expect(page.locator("#copy-status")).to_contain_text("선택했습니다")
    assert page.evaluate("window.copied===null&&String(getSelection())===document.getElementById('command').textContent")
    page.go_back()
    expect(page.locator("#prepare")).to_be_visible()
    page.go_forward()
    expect(page.locator("#seats")).to_be_visible()
    assert page.inner_text("#visit") == visit


def select(page, seat, raw, name="seat.json"):
    with page.expect_file_chooser() as pending:
        page.click("#read-" + seat)
    pending.value.set_files(dict(name=name, mimeType="application/json", buffer=raw))
    page.wait_for_function("k=>document.getElementById('status-'+k).textContent!=='파일 확인 중…'", arg=seat)
    assert not page.input_value("#file-" + seat)
    return page.locator("#status-" + seat)


def record(visit, seat, **changes):
    row = receipt.create(visit, seat, PORTAL, API, dict.fromkeys(LABELS, "ok"), NOW)
    row.update(changes)
    return row


def check_records(page, visit):
    navigate(page, "compare")
    a, b = record(visit, "A"), record(visit, "B")
    valid_a, valid_b = receipt.encode(a), receipt.encode(b)
    for seat, raw in (("A", valid_a), ("B", valid_b)):
        expect(select(page, seat, raw)).to_have_attribute("data-state", "ok")
    expect(page.locator("#automatic")).to_have_text("두 좌석 모두 정상")
    kst = datetime.fromtimestamp(NOW, tz=timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M:%S KST")
    expect(page.locator("#status-A")).to_contain_text(kst)
    assert page.locator("#checks tr").count() == len(LABELS)
    invalid = [b"", valid_a, b"\xff", b"x"*4097, b"\xef\xbb\xbf"+valid_b,
               valid_b+b"\n", valid_b.replace(b'"passed":true', b'"passed":false,"passed":true'),
               valid_b.replace(b'"passed":true', b'"passed":1'), valid_b.replace(b"\n", b"\r\n")]
    for changes in [
        dict(run=a["run"]), dict(run="z"*32), dict(visit="1"*32), dict(target="0"*64),
        dict(checked_at=NOW-7201), dict(checked_at=NOW+121), dict(checked_at=float(NOW)),
        dict(checked_at=True), dict(release="other"), dict(schema="other"), dict(seat="A"),
        dict(production_approved=True), dict(production_approved=0), dict(passed=False),
        dict(checks=dict(reversed(list(b["checks"].items())))),dict(checks=None),
        dict(checks={**b["checks"], "public_api": "toString"}), dict(extra="PRIVATE-SENTINEL"),
    ]:
        invalid.append(receipt.encode(dict(b, **changes)))
    for data in invalid:
        try:
            receipt.compare(valid_a, data, visit=visit, portal=PORTAL, api=API, now=NOW)
        except receipt.Invalid:
            pass
        else:
            raise ValueError("An invalid browser test record was accepted by the CLI")
        expect(select(page, "B", data)).to_have_attribute("data-state", "warn")
        assert "정상" not in page.inner_text("#automatic") and "PRIVATE-SENTINEL" not in page.inner_text("body")
        assert page.locator("#checks td").all_text_contents().count("대기") == len(LABELS)
    expect(select(page, "B", valid_b, "wrong.txt")).to_have_attribute("data-state", "warn")
    select(page, "A", receipt.encode(dict(a, checked_at=NOW-7200)))
    expect(select(page, "B", receipt.encode(dict(b, checked_at=NOW+1)))).to_contain_text("시각 차이")
    select(page, "B", valid_b)
    expect(page.locator("#automatic")).to_have_text("두 좌석 모두 정상")
    page.evaluate("window.fakeClock++;recheckTime()")
    expect(page.locator("#status-A")).to_contain_text("시각")
    assert "정상" not in page.inner_text("#automatic")
    page.evaluate("window.fakeClock--")
    select(page, "A", valid_a)
    expect(select(page, "B", receipt.encode(dict(b, checked_at=NOW+120)))).to_have_attribute("data-state", "ok")
    for code, message in GUIDANCE.items():
        if code == "ok":
            continue
        altered = dict(b, passed=False, checks={**b["checks"], "instructor_login": code})
        select(page, "B", receipt.encode(altered))
        expect(page.locator("#advice")).to_contain_text(message)
        expect(page.locator("#automatic")).to_contain_text("재점검")
    return len(invalid)+2


def check_layout(page, visit, captures):
    navigate(page, "compare")
    row = record(visit, "B", passed=False)
    row["checks"]["instructor_login"] = "cookie_policy"
    row["checks"]["public_api"] = "tls_error"
    select(page, "B", receipt.encode(row))
    page.check("#oauth")
    page.check("#classroom")
    count = 0
    for width, theme in product(WIDTHS, THEMES):
        page.set_viewport_size({"width": width, "height": 840})
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == theme
        baseline = None
        for step in STEPS:
            navigate(page, step)
            for os_name, seat in product(("windows", "mac", "linux"), ("A", "B")):
                page.evaluate("""([system,letter])=>{
                    for(const [key,value] of [['os',system],['seat',letter]]){
                        const el=document.getElementById(key);
                        el.value=value;
                        el.dispatchEvent(new Event('change'));
                    }
                }""", [os_name, seat])
                data = page.evaluate(MEASURE)
                assert not data["errors"], (step, width, os_name, data["errors"])
                baseline = baseline or data["menu"]
                assert baseline == data["menu"]
                count += 1
            if (width, theme, step) in ((390, "dark", "seats"), (1100, "light", "compare")):
                snapshot(page, captures, f"{step}-{width}")
    assert count == len(WIDTHS)*len(THEMES)*len(STEPS)*6
    return count


def check_manual(page, visit, captures, application):
    navigate(page, "field")
    expect(page.locator("#auto-summary")).to_contain_text("재점검")
    expect(page.locator("#manual-summary")).to_have_text("0 / 9개 확인")
    page.check("#task-oauth")
    page.uncheck("#oauth")
    assert not page.is_visible("#task-oauth") and not page.is_checked("#task-oauth")
    expect(page.locator("#manual-summary")).to_have_text("0 / 8개 확인")
    page.check("#oauth")
    page.uncheck("#classroom")
    assert page.is_visible("#task-oauth") and not page.is_visible("#task-classroom")
    page.uncheck("#oauth")
    expect(page.locator("#manual-summary")).to_have_text("0 / 7개 확인")
    page.check("#classroom")
    page.check("#oauth")
    for item in page.locator("#tasks input").all():
        item.focus()
        page.keyboard.press("Space")
    expect(page.locator("#manual-summary")).to_have_text("9 / 9개 확인")
    expect(page.locator("#auto-summary")).to_contain_text("재점검")
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 1100, "height": 840})
    snapshot(page, captures, "field-1100")
    page.click("#print")
    assert page.evaluate("window.printed")
    page.emulate_media(media="print")
    expect(page.locator("#printout")).to_be_visible()
    assert not page.is_visible("nav")
    printable = page.inner_text("#printout")
    assert all(text in printable for text in ("재점검", "9 / 9개", "상용 배포", "cookie_policy", "MFA", "자료", visit))
    assert all(text not in printable for text in (PORTAL, API, "PRIVATE-SENTINEL", application))
    assert not page.evaluate("document.documentElement.scrollWidth>innerWidth")
    snapshot(page, captures, "print")
    page.evaluate("window.dispatchEvent(new Event('afterprint'))")
    page.emulate_media(media="screen")
    assert not page.text_content("#printout")


def check_races(page, visit):
    navigate(page, "compare")
    delayed = receipt.encode(record(visit, "B")).decode()
    defer = """raw=>{
        const pending=new Promise(resolve=>window.releaseSeat=()=>resolve(new TextEncoder().encode(raw).buffer));
        window.waitSeat=readReport('B',{name:'seat.json',size:raw.length,arrayBuffer:()=>pending});
    }"""
    page.evaluate(defer, delayed)
    expect(page.locator("#status-B")).to_contain_text("확인 중")
    select(page, "B", b"bad")
    page.evaluate("async()=>{window.releaseSeat();await window.waitSeat}")
    expect(page.locator("#status-B")).to_have_attribute("data-state", "warn")
    page.evaluate(defer, delayed)
    page.click("#restart")
    expect(page.locator("#cancel")).to_be_focused()
    page.keyboard.press("Escape")
    assert page.inner_text("#visit") == visit
    page.click("#restart")
    page.click("#clear")
    expect(page.locator("#portal")).to_be_visible()
    updated = begin(page)
    assert updated != visit
    navigate(page, "compare")
    page.evaluate("async()=>{window.releaseSeat();await window.waitSeat}")
    expect(page.locator("#status-B")).to_contain_text("선택하세요")
    expect(page.locator("#status-A")).to_contain_text("선택하세요")
    expect(select(page, "B", delayed.encode())).to_contain_text("다른 회차")
    navigate(page, "field")
    expect(page.locator("#manual-summary")).to_have_text("0 / 9개 확인")
    page.reload()
    expect(page.locator("#settings")).to_be_visible()
    assert not page.input_value("#portal") and not page.input_value("#api")
    assert not page.text_content("#visit") and not page.text_content("#command")
    assert not page.evaluate("localStorage.length||sessionStorage.length")


def check_resume(page, visit):
    a, b = (receipt.encode(record(visit, seat)) for seat in ("A", "B"))
    for api in ("https://another.classroom.test", API):
        page.fill("#portal", PORTAL)
        page.fill("#api", api)
        page.locator("#resume summary").focus()
        page.keyboard.press("Enter")
        page.fill("#resume-code", '"'+visit+'"')
        page.click("#continue")
        expect(page.locator("#resume-code")).to_have_attribute("aria-invalid", "true")
        page.fill("#resume-code", visit)
        page.keyboard.press("Enter")
        expect(page.locator("#comparison")).to_be_visible()
        assert page.inner_text("#visit") == visit
        if api != API:
            expect(select(page, "A", a)).to_contain_text("주소가 다릅니다")
            page.reload()
            assert not page.input_value("#resume-code")
    expect(select(page, "A", a)).to_have_attribute("data-state", "ok")
    expired = receipt.encode(record(visit, "B", checked_at=NOW-7201))
    expect(select(page, "B", expired)).to_contain_text("기록 시간")
    expect(select(page, "B", b)).to_have_attribute("data-state", "ok")
    expect(page.locator("#automatic")).to_have_text("두 좌석 모두 정상")
    navigate(page, "field")
    expect(page.locator("#manual-summary")).to_have_text("0 / 7개 확인")


def inspect(path, output, *, release=55):
    version, application = identify(release)
    if output.exists() or output.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError("Choose a regular START.html and a new evidence directory")
    path = path.resolve(strict=True)
    command = path.parent / application
    binary = program(release=release)
    assert command.is_file() and not command.is_symlink() and command.read_bytes() == binary
    pin = sha256(binary).hexdigest()
    body = path.read_bytes()
    assert guide.render(pin, release=release) == body
    url = path.as_uri()
    captures, issues = {}, []
    with patch.object(receipt, "VERSION", version), sync_playwright() as engine:
        browser = engine.chromium.launch(channel="chrome", chromium_sandbox=True)
        context = browser.new_context(locale="ko-KR", offline=True, reduced_motion="reduce", service_workers="block")
        context.set_default_timeout(6000)
        context.add_init_script(MOCK)
        context.on("request", lambda req: issues.append("external") if req.url.split("#")[0] != url else None)
        page = context.new_page()
        page.on("pageerror", lambda _: issues.append("page error"))
        page.on("console", lambda m: issues.append("console") if m.type == "error" else None)
        page.on("websocket", lambda _: issues.append("websocket"))
        page.goto(url)
        assert page.locator("nav a").evaluate_all("links=>links.map(a=>a.hash.slice(1))") == list(STEPS)
        assert page.text_content("#pin") == pin
        count = check_addresses(page)
        check_origins(page)
        snapshot(page, captures, "prepare-1280")
        visit = begin(page)
        check_commands(page, binary, visit, application)
        failures = check_records(page, visit)
        views = check_layout(page, visit, captures)
        check_manual(page, visit, captures, application)
        check_races(page, visit)
        check_resume(page, visit)
        chrome = browser.version
        context.close()
        browser.close()
    assert not issues, issues[:2]
    summary = dict(release=version, guide_sha256=sha256(body).hexdigest(), cli_sha256=pin, chrome=chrome,
                   widths=WIDTHS, themes=THEMES, steps=STEPS, views=views, horizontal_overflow=0,
                   clipped_labels=0, menu_shifts=0, label_count=len(LABELS), warning_codes=len(GUIDANCE)-1,
                   addresses_checked=count, invalid_reports_rejected=failures, report_races_checked=2,
                   automatic_and_manual_separate=True, keyboard=True, print_preview=True,
                   resume_after_reload=True, local_time="Asia/Seoul",
                   separate_origins_on_create_and_resume=True, same_origin_rejected=True,
                   external_requests=0, errors=0, screenshots=sorted(captures), clipboard="mock success and denial",
                   windows="command text only", bash="CLI hash, refusal and argument checks with a stub interpreter",
                   seating_tested=False, synthetic=True, external_google_account_tested=False, production_approved=False)
    output.mkdir(mode=0o700)
    for name, data in captures.items():
        (output / name).write_bytes(data)
    (output / "guide-layout.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", type=int, choices=RELEASES, default=55)
    parser.add_argument("--guide", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable Python assertions.")
    os.umask(0o077)
    inspect(args.guide, args.output, release=args.release)
