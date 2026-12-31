"""Check the two offline readiness update guides against the distributed ZIPs in Chrome."""
from argparse import ArgumentParser
from hashlib import sha256
from html import unescape
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from check_connection_guide import EDITION, THEMES, WIDTHS
from scripts import build_assisted_update as original, build_readiness_update as kit
from scripts.portal_update.assisted_diagnostics import CATALOG
from scripts.qa_files import _cli_path, _read

OLD, NEW = (kit.release.COMMITS[i][:12] for i in (1, 2))
PORTAL = f"Autograde-Portal-Review-{NEW}/candidate/portal"


def commands(page, template):
    # Compare even hidden commands to the earlier reviewed Bash instructions. Never execute them.
    expected = re.findall(r"<pre><code>(.*?)</code></pre>", template.decode(), re.S)
    blocks = page.locator("pre code").all_text_contents()
    assert len(blocks) == 12 and blocks == [unescape(x).replace("6927bcf50145", NEW) for x in expected]
    for command in blocks:
        subprocess.run(["/bin/bash", "-n"], input=command, text=True, check=True, env={"PATH": "/usr/bin:/bin"})
    assert "classroom_update upgrade-plan" in blocks[2]
    assert "rehearse-restore" in blocks[5] and '--compare-data-root "$root/data"' in blocks[5]
    for index, action, other in ((6, "upgrade", "rollback"), (10, "rollback", "upgrade")):
        assert blocks[index] == f'classroom_update {action} --backup "$archive" --backup-sha256 "$digest"'
        checkbox = page.locator(f"#{action}-confirmed")
        snippet = page.locator(f"#{action}-command pre")
        expect(snippet).to_be_hidden()
        checkbox.press("Space")
        expect(snippet).to_be_visible()
        expect(page.locator(f"#{other}-command pre")).to_be_hidden()
        checkbox.press("Space")
        expect(snippet).to_be_hidden()


def exercise(page, url, sibling, template):
    page.set_default_timeout(4000)
    page.goto(url)
    expect(page.locator("script,iframe,form,img,link,object,embed")).to_have_count(0)
    expect(page.locator("#standard")).to_be_checked()
    expect(page.locator(".intro b")).to_have_text([OLD, NEW, "제출물 · 성적 · 수업 자료"])
    body = page.locator("body").text_content()
    for phrase in ("수업 서버", "제출 기록", "다시 점검 필요", "갱신 전 백업은 재사용하지 마세요",
                   "초안을 공개하거나 삭제할 필요가 없습니다", "관리자가 제출 기록, 저장 공간과 채점 지연을 직접 점검"):
        assert phrase in body, phrase
    for stale in ("6927bcf50145", "7b9bba1fb0d4", "UPD-GRADEBOOK-", "이전 도구의 시험 결과",
                  "대책을 마련할 때까지 공용 좌석을 열지 마세요", "복원 초안이 남아 있으면 복귀가 중단",
                  "직전 판에서는 성적표의 이전 공개본을 초안으로 복원할 수 없습니다",
                  "직전 판에서는 학생이 직접 IDE 연결을 해제할 수 없습니다"):
        assert stale not in body, stale
    commands(page, template)
    links = page.locator('a[href^="#"]')
    assert links.count() == 17 and page.locator("a").count() == 18
    for link in links.all():
        fragment = link.get_attribute("href")
        link.press("Enter")
        page.wait_for_url(url + fragment)
        expect(page.locator(fragment)).to_be_in_viewport()
    summary, article = page.locator("#support summary"), page.locator("#support article")
    expect(article).to_be_hidden()
    summary.press("Enter")
    expect(article).to_be_visible()
    assert article.locator("dt code").all_text_contents() == [
        "previous_restored", "recovery_required", "unknown", *sorted(CATALOG)]
    for code, (_, message, remedy) in CATALOG.items():
        row = article.locator("#" + code)
        expect(row).to_contain_text(message)
        expect(row).to_contain_text(remedy)
    summary.press("Space")
    expect(article).to_be_hidden()
    page.goto(url + "#UPD-BACKUP-STALE")
    expect(page.locator("#UPD-BACKUP-STALE")).to_be_in_viewport()
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 900})
        for theme in THEMES:
            page.emulate_media(color_scheme=theme)
            for edition in EDITION:
                page.locator("#" + edition).press("Space")
                expect(page.locator("#" + edition)).to_be_checked()
                panel = page.locator("[data-edition]:visible")
                expect(panel).to_have_attribute("data-edition", edition)
                expect(panel.locator(".pin")).to_have_text([kit.PIN, kit.release.INSTALLERS[edition, 2]])
                snippet = panel.locator("pre").text_content()
                assert f'tool="$media/{kit.FOLDER}/{kit.NAME}"' in snippet
                assert f'zip="$media/{PORTAL}/Autograde-Portal-{edition}.zip"' in snippet
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert page.locator("nav a,label,#support summary").evaluate_all(
                    "els=>els.every(el=>el.getBoundingClientRect().height>=44)")
                assert page.locator("dd,dt,.gate,pre:visible,.pin:visible,nav a,label,.meter").evaluate_all(
                    """els=>els.every(e=>e.scrollWidth<=e.clientWidth+1 &&
                    e.getBoundingClientRect().left>=0 && e.getBoundingClientRect().right<=innerWidth+1)""")
    page.emulate_media(media="print")
    expect(page.locator("nav")).to_be_hidden()
    expect(page.locator("[data-edition]:visible")).to_have_attribute("data-edition", "google")
    for mode in ("upgrade", "rollback"):
        expect(page.locator(f"#{mode}-command pre")).to_be_visible()
    page.emulate_media(media="screen")
    page.locator("a.platform").press("Enter")
    page.wait_for_url(sibling)


def check(media):
    folder = media / kit.FOLDER
    archive, _ = kit.pack(folder, check=True)
    for edition in EDITION:
        raw = _read(media / PORTAL / f"Autograde-Portal-{edition}.zip", 34 << 20)
        assert sha256(raw).hexdigest() == kit.release.INSTALLERS[edition, 2]
    templates = original.files()
    names = ("START.html", "Mac.html")
    urls = [(folder / name).as_uri() for name in names]
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
        for index, url in enumerate(urls):
            with chrome.new_context(offline=True, java_script_enabled=False, service_workers="block",
                                    accept_downloads=False, locale="ko-KR") as context:
                context.route("**/*", lambda r: r.continue_() if r.request.url in urls else r.abort())
                context.on("request", lambda r: errors.append(r.resource_type) if r.url not in urls else None)
                page = context.new_page()
                page.on("pageerror", lambda e: errors.append(type(e).__name__))
                page.on("console", lambda m: errors.append(m.type) if m.type == "error" else None)
                exercise(page, url, urls[1-index], templates[names[index]])
        assert not errors, errors
        assert kit.pack(folder, check=True)[0] == archive
        return dict(passed=True, chrome=chrome.version, platforms=["Ubuntu 24.04", "Mac"], widths=WIDTHS,
                    layouts=len(WIDTHS)*len(THEMES)*len(EDITION)*2, javascript=False, external_requests=0,
                    archive_sha256=archive, keyboard_links_per_page=18, bash_blocks_per_page=12,
                    codes_per_page=len(CATALOG), direct_code_link=True, print_checked=True,
                    production_approved=False, updater_sha256=kit.PIN, previous=OLD, target=NEW)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB as an ordinary account.")
    os.umask(0o077)
    print(json.dumps(check(cli.parse_args().media), sort_keys=True))
