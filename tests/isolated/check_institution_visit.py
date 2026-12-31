"""Exercise both desk pages from their ZIP with synthetic local inputs. No field attestation."""
from argparse import ArgumentParser
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_institution_receiving as app


WIDTHS = [1366, 1024, 865, 864, 768, 561, 560, 480, 375, 320]
RECORDS = ROOT / "scripts/distribution_inputs/classroom-4950"


def raw(data):
    return (json.dumps(data, indent=2) + "\n").encode()


def digest(data):
    return sha256(data).hexdigest()


def select(page, body, name="report"):
    page.locator("#" + name).set_input_files(dict(name=name + ".json", mimeType="application/json", buffer=body))


def save(page, state, measurement):
    with page.expect_download() as out:
        page.locator("#save").click()
    assert digest(measurement)[:12] in out.value.suggested_filename
    content = out.value.path().read_bytes()
    doc = json.loads(content)
    assert doc.pop("link_sha256") == digest(raw(doc))
    assert doc["report_sha256"] == digest(measurement) and doc["review"]["status"] == state
    assert doc["room_confirmed"] and not doc["production_approved"] and not doc["signed"]
    assert not doc["review"]["production_approved"]
    return content


def review(page, edition, workers, example, destination):
    page.reload()
    notice, confirm, count = (page.locator("#" + ident) for ident in ("notice", "confirm", "count"))
    controls = page.locator("#steps select")
    pair = page.locator("#pairNote")
    select(page, example)
    expect(notice).to_contain_text("개발팀 예시")
    sample = json.loads(example)
    sample["started_utc"] = "2026-06-01T23:11:17.000000+00:00"
    select(page, raw(sample))
    expect(notice).to_contain_text("개발팀 예시")
    expect(controls).to_have_count(0)
    # UI-only fixture. Do not save any manual decisions in the evidence folder.
    sample["runs"][0]["web_capacity"]["final_visible_seconds"]["max"] = 30
    local = raw(sample)
    n = 13 if edition == "google" else 12
    select(page, local)
    expect(controls).to_have_count(n)
    expect(page.locator("#reportHash")).to_have_text(digest(local))
    expect(page.locator("#workers")).to_have_text(str(workers) + "개")
    expect(page.locator("#final")).to_have_text("30.000초")
    expect(controls.first).to_be_disabled()
    expect(page.locator("#save")).to_be_disabled()
    confirm.check()
    expect(controls.first).to_be_enabled()
    controls.first.select_option("pass")
    partial = save(page, "incomplete", local)
    page.locator("#handover").select_option("fail")
    page.locator("#next").click()
    expect(page.locator("#handover")).to_be_focused()
    expect(page.locator("#fix3")).to_contain_text("사용을 중단")
    save(page, "blocked", local)
    select(page, partial, "record")
    expect(pair).to_contain_text("측정 일치")
    expect(confirm).not_to_be_checked()
    expect(page.locator("#handover")).to_have_value("pending")
    expect(controls.first).to_have_value("pass")
    confirm.check()
    for el in controls.all():
        el.select_option("pass")
    expect(count).to_contain_text("현장 검토 자료 준비됨")
    full = save(page, "reviewed", local)
    early = json.loads(full)
    early["review"]["saved_utc"] = "2026-06-01T23:11:20.000Z"
    early.pop("link_sha256")
    early["link_sha256"] = digest(raw(early))
    select(page, raw(early), "record")
    expect(pair).to_contain_text("저장 시각")
    expect(confirm).not_to_be_checked()
    select(page, full, "record")
    expect(pair).to_contain_text("측정 일치")
    expect(confirm).not_to_be_checked()
    expect(count).to_contain_text("먼저 확인")
    confirm.check()
    expect(count).to_contain_text("현장 검토 자료 준비됨")
    if edition == "standard" and workers == 4:
        page.locator("#handover").select_option("fail")
        page.evaluate("scrollTo(0,0)")
        for width in WIDTHS:
            page.set_viewport_size(dict(width=width, height=900))
            page.emulate_media(color_scheme="dark" if width in [865, 375] else "light",
                               forced_colors="active" if width == 768 else "none")
            assert page.evaluate("""() => {
              const box = el => el.getBoundingClientRect(), items = [...document.querySelectorAll('select')];
              return document.documentElement.scrollWidth <= innerWidth &&
                items.every(el => Math.abs(box(el).right - box(items[0]).right) <= 1) &&
                [...document.querySelectorAll('button,select,nav a')].every(el =>
                  box(el).height >= 44 && box(el).right <= innerWidth + 1 && box(el).left >= 0)
            }"""), width
            if width in [1366, 375, 320]:
                page.screenshot(path=destination / f"visit-{width}.png")
        page.emulate_media(media="print", color_scheme="light")
        expect(page.locator(".print-value").nth(3)).to_be_visible()
        expect(page.locator(".print-value").nth(3)).to_have_text("문제 발견")
        expect(page.locator("#save")).to_be_hidden()
        page.emulate_media(media="screen")
        page.set_viewport_size(dict(width=1366, height=900))
        save(page, "blocked", local)
    # The report has the same settings, but describes a second measurement.
    different = raw(dict(sample, started_utc="2026-06-02T00:51:00.000000+00:00"))
    select(page, different)
    expect(page.locator("#reportHash")).to_have_text(digest(different))
    select(page, full, "record")
    expect(pair).to_contain_text("다른 회차")
    assert controls.evaluate_all("els=>els.every(el=>el.value==='pending' && el.disabled)")
    select(page, local)
    expect(page.locator("#reportHash")).to_have_text(digest(local))
    for corrupt in [full.replace(b'"reviewed"', b'"blocked"'),
                    full.replace(b'"pass"', b'"fail"', 1),
                    full.replace(b'"signed": false', b'"signed": true'),
                    full.replace(b'"signed": false', b'"signed": true, "signed": false'),
                    full.replace(b'"production_approved": false', b'"production_approved": true'),
                    raw(json.loads(full)["review"]), b'[]', b' ' * 8193]:
        assert corrupt != full
        select(page, corrupt, "record")
        expect(page.locator("#openRecord")).to_be_enabled()
        expect(pair).to_have_attribute("data-error", "true")
        expect(page.locator("#save")).to_be_disabled()
        assert controls.evaluate_all("els=>els.every(el=>el.value==='pending')")
    late = deepcopy(sample)
    late["runs"][0]["web_capacity"]["final_visible_seconds"]["max"] = 30.001
    select(page, raw(late))
    expect(notice).to_contain_text("30초 초과")
    expect(controls).to_have_count(0)
    expect(page.locator("#save")).to_be_disabled()
    for invalid in (local.replace(b'"passed": true', b'"passed": false'),
                    local.replace(b'"passed": true', b'"passed": false, "passed": true', 1),
                    raw(dict(sample, runner_sha256="0"*64)), raw(dict(sample, extra="ignored?")),
                    raw(dict(sample, started_utc="2999-01-01T00:00:00Z")), b"{" * 65537):
        assert invalid != local
        select(page, invalid)
        expect(page.locator("#source")).to_have_attribute("data-state", "fail")
        expect(controls).to_have_count(0)
        expect(page.locator("#save")).to_be_disabled()
    return n


def run(tools, desk, evidence):
    evidence.mkdir(mode=0o700)
    issues, requests = [], []
    with TemporaryDirectory() as tmp, sync_playwright() as play:
        work = Path(tmp).resolve()
        with ZipFile(tools / app.TOOL) as kit:
            for name, data in {"VERIFY.html": app.screen(app.manifest()), "VISIT.html": app.visit()}.items():
                assert data == kit.read(name) == (tools / name).read_bytes()
                (work / name).write_bytes(data)
        browser = play.chromium.launch(channel="chrome", chromium_sandbox=True)
        context = browser.new_context(offline=True, locale="ko-KR", service_workers="block",
                                      viewport=dict(width=1366, height=900))
        issued = context.new_page()
        issued.goto((desk / "START.html").as_uri())
        issued.locator("#edition").select_option("google")
        expected = issued.locator("#field-list select").evaluate_all("""items => items.map(el =>
          [el.dataset.check, el.labels[0].textContent,el.closest('div').querySelector('p').textContent,
           el.closest('.field-row').querySelector('.fix').textContent])""")
        assert len(expected) == 13
        issued.close()
        page = context.new_page()
        page.set_default_timeout(4000)
        page.on("pageerror", lambda e: issues.append(str(e)))
        page.on("console", lambda m: issues.append(m.type) if m.type == "error" else None)
        page.on("dialog", lambda dialog: dialog.accept())
        allowed = [(work / f"{k}.html").as_uri() for k in ("VERIFY", "VISIT")]
        page.on("request", lambda r: requests.append(r.url) if r.url not in allowed and not r.url.startswith("blob:") else None)
        page.goto(allowed[0])
        for target in [1, 0, 1]:
            page.locator("nav a").nth(target).press("Enter")
            expect(page).to_have_url(allowed[target])
            expect(page.locator("nav a").nth(target)).to_have_attribute("aria-current", "page")
            assert page.locator("nav a").all_text_contents() == ["배포 파일 확인", "실습실 점검"]
        conditions = {}
        for edition in ("standard", "google"):
            for workers in [4, 8]:
                sample = (RECORDS / f"workers{workers}" / edition / "report.json").read_bytes()
                conditions[f"{edition}-{workers}"] = review(page, edition, workers, sample, evidence)
        cpu = json.loads(sample)
        cpu["started_utc"] = "2026-06-04T00:00:00+00:00"
        cpu["arch"], cpu["image_platform"] = "x86_64", "linux/amd64"
        cpu["image_sha256"] = "4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab"
        cpu["runs"][0]["web_capacity"]["first_visible_seconds"]["max"] = 30
        select(page, raw(cpu))
        expect(page.locator("#arch")).to_have_text("Ubuntu · x86-64")
        actual = page.locator("#steps li").evaluate_all("""rows=> rows.map(row=> [
         row.querySelector('select').id,row.querySelector('label').textContent.replace(/^\\d+\\. /,''),
         row.querySelector('p').textContent,row.querySelector('small').textContent])""")
        assert actual == expected, [(a,b) for a,b in zip(actual, expected) if a != b]
        # Delayed old file reads cannot replace a later failed attempt.
        page.evaluate("""() => {
           const original = File.prototype.arrayBuffer;
           File.prototype.arrayBuffer = async function () {
             File.prototype.arrayBuffer = original;
             const bytes = await original.call(this);
             await new Promise(ok => { window.resumeOld = ok; });
             return bytes;
           };
        }""")
        select(page, raw(cpu))
        page.wait_for_function("typeof window.resumeOld === 'function'")
        select(page, b"{}")
        expect(page.locator("#source")).to_have_attribute("data-state", "fail")
        page.evaluate("""async () => {
          resumeOld();
          await crypto.subtle.digest('SHA-256', new Uint8Array(65536));
          await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
        }""")
        expect(page.locator("#source")).to_have_attribute("data-state", "fail")
        expect(page.locator("#steps select")).to_have_count(0)
        assert not requests and not issues, (requests, issues)
        assert not context.cookies() and page.evaluate("!sessionStorage.length && !localStorage.length")
        result = dict(chrome=browser.version, controls_by_condition=conditions, widths=WIDTHS,
                      offline=True, external_requests=len(requests), script_errors=len(issues),
                      same_questions_as_issued_desk=True, keyboard_navigation=True, load_reconfirmation=True,
                      rejects=["developer-samples", "retimed-example", "other-run", "changed-content", "old-form",
                               "duplicates", "other-version", "over-30-seconds", "future", "failed",
                               "saved-before-completion", "stale-read"],
                      synthetic_ui_test=True, field_approved=False, production_approved=False,
                      visit_sha256=digest((work / "VISIT.html").read_bytes()))
        (evidence / "visit.json").write_bytes(raw(result))
        browser.close()


if __name__ == "__main__":
    parser = ArgumentParser()
    for name in ("tools", "desk", "evidence"):
        parser.add_argument("--" + name, required=True, type=lambda v: Path(v).resolve())
    run(**vars(parser.parse_args()))
