"""Check the support-history update guides and both installers offline, without installing."""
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
from scripts import build_assisted_update as original, build_operations_history_update as kit
from scripts.portal_update import assisted_guide, operations_history_release as release
from scripts.portal_update.assisted_diagnostics import CATALOG
from scripts.qa_files import _cli_path, _read

OLD, NEW = "e0d6c0c18db4", "3405e7cc80d5"
PORTAL = f"Autograde-Portal-Review-{NEW}/candidate/portal"
PAGES = {"START.html": "Ubuntu 24.04", "Mac.html": "Mac"}


def media_pins(media):
    """Compare guidance with the files on the medium, not just the generator's constants."""
    assert (release.COMMITS[1][:12], release.COMMITS[2][:12]) == (OLD, NEW)
    assert kit.FOLDER == "Autograde-Portal-Maintenance-" + NEW
    assert kit.NAME == "Autograde-Update-" + NEW + ".pyz"
    folder = media / kit.FOLDER
    archive, _ = kit.pack(folder, check=True)
    updater = sha256(_read(folder / kit.NAME, 4 << 20)).hexdigest()
    assert updater == kit.PIN
    installers = {}
    for edition in EDITION:
        raw = _read(media / PORTAL / f"Autograde-Portal-{edition}.zip", 34 << 20)
        installers[edition] = sha256(raw).hexdigest()
        assert installers[edition] == release.INSTALLERS[edition, 2]
    return archive, updater, installers


def check_commands(page, platform):
    # All twelve snippets, including initially hidden actions, must retain the reviewed Bash.
    # -n only parses the commands. Never run a command from the guide.
    ubuntu = platform == "Ubuntu 24.04"
    reviewed = assisted_guide.render("ubuntu" if ubuntu else "mac", original.PIN)
    expected = re.findall(r"<pre><code>(.*?)</code></pre>", reviewed, re.S)
    blocks = page.locator("pre code").all_text_contents()
    assert len(blocks) == 12 and blocks == [unescape(x).replace("6927bcf50145", NEW) for x in expected]
    for command in blocks:
        subprocess.run(["/bin/bash", "-n"], input=command, text=True, check=True, env={"PATH": "/usr/bin:/bin"})
    checksum = "sha256sum" if ubuntu else "shasum -a 256"
    for edition, command in zip(EDITION, blocks[:2], strict=True):
        assert f'tool="$media/{kit.FOLDER}/{kit.NAME}"' in command
        assert f'zip="$media/{PORTAL}/Autograde-Portal-{edition}.zip"' in command
        assert f'{checksum} "$tool" "$zip"' in command
    assert "classroom_update upgrade-plan" in blocks[2]
    assert "rehearse-restore" in blocks[5] and '--compare-data-root "$root/data"' in blocks[5]
    assert blocks[9] == "classroom_update rollback-plan"
    assert blocks[11] == "classroom_update recover-upgrade && classroom_update upgrade-plan"
    for index, action, other in ((6, "upgrade", "rollback"), (10, "rollback", "upgrade")):
        assert blocks[index] == f'classroom_update {action} --backup "$archive" --backup-sha256 "$digest"'
        checkbox = page.locator(f"#{action}-confirmed")
        expect(checkbox).to_have_attribute("aria-controls", action + "-command")
        snippet = page.locator(f"#{action}-command pre")
        expect(snippet).to_be_hidden()
        checkbox.press("Space")
        expect(snippet).to_be_visible()
        expect(page.locator(f"#{other}-command pre")).to_be_hidden()
        checkbox.press("Space")
        expect(snippet).to_be_hidden()


def check_copy(page, platform):
    expect(page.locator("script,iframe,form,img,link,object,embed")).to_have_count(0)
    expect(page.locator("header")).to_contain_text(platform + " 검토판")
    expect(page.locator(".intro b")).to_have_text([OLD, NEW, "제출물 · 성적 · 수업 자료"])
    for selector, phrases in {
        "#plan": ("installed_version=" + OLD, "requested_version=" + NEW),
        "#apply": ("installed_version=" + NEW, "backup_checks=2", "data_restored=false"),
        "#verify": ("수업 서버", "성적표", "점검 이력", "학생별 작성 현황", "보고서 미저장", "코드 미제출"),
        "#rollback": (NEW + " ZIP", "requested_version=" + OLD, "installed_version=" + OLD,
                      "복귀 전에", "점검 이력 저장 (TXT)", "최근 10건", "점검 이력이 초기화됩니다",
                      "갱신 전 백업은 재사용하지 마세요", "직전 판에서는 점검 이력과 학생별 작성 현황 필터를 사용할 수 없습니다.",
                      "성적표의 비공개 초안과 학생에게 보이는 점수를 각각 대조하세요."),
    }.items():
        for phrase in phrases:
            expect(page.locator(selector)).to_contain_text(phrase)
    body = page.locator("body").text_content()
    for stale in ("abc69d6ee0b9", "6927bcf50145", "7b9bba1fb0d4", "UPD-GRADEBOOK-", "이전 도구의 시험 결과",
                  "직전 판에서는 수업 개요가 정상이어도", "직전 판에서는 학생이 직접 IDE 연결을 해제할 수 없습니다"):
        assert stale not in body, stale


def check_links(page, url):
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
    for code, (stage, message, remedy) in CATALOG.items():
        row = article.locator("#" + code)
        expect(row.locator("dt small")).to_have_text(stage)
        expect(row).to_contain_text(message)
        expect(row).to_contain_text(remedy)
    summary.press("Space")
    expect(article).to_be_hidden()
    page.goto(url + "#UPD-BACKUP-STALE")
    expect(page.locator("#UPD-BACKUP-STALE")).to_be_in_viewport()


def check_layout(page, updater, installers):
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 900})
        for theme in THEMES:
            page.emulate_media(color_scheme=theme)
            for edition in EDITION:
                radio = page.locator("#" + edition)
                if width <= 390:
                    page.locator(f"label:has(#{edition})").click()
                else:
                    radio.press("Space")
                expect(radio).to_be_checked()
                panel = page.locator("[data-edition]:visible")
                expect(panel).to_have_attribute("data-edition", edition)
                expect(panel.locator(".pin")).to_have_text([updater, installers[edition]])
                expect(panel.locator("pre")).to_contain_text(f"Autograde-Portal-{edition}.zip")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert page.locator("nav a,label,#support summary").evaluate_all(
                    "els=>els.every(el=>el.getBoundingClientRect().height>=44)")
                assert page.locator("dd,dt,.gate,pre:visible,.pin:visible,nav a,label,.meter,#verify li").evaluate_all(
                    """els=>els.every(e=>e.scrollWidth<=e.clientWidth+1 &&
                    e.getBoundingClientRect().left>=0 && e.getBoundingClientRect().right<=innerWidth+1)"""), (
                        width, theme, edition)
    for edition in EDITION:
        page.locator("#" + edition).press("Space")
        page.emulate_media(media="print")
        expect(page.locator("nav:visible,fieldset:visible,a.platform:visible")).to_have_count(0)
        expect(page.locator("[data-edition]:visible")).to_have_attribute("data-edition", edition)
        expect(page.locator(".pin:visible")).to_have_text([updater, installers[edition]])
        for action in ("upgrade", "rollback"):
            expect(page.locator(f"#{action}-command pre")).to_be_visible()
        page.emulate_media(media="screen")


def check(media):
    archive, updater, installers = media_pins(media)
    urls = [(media / kit.FOLDER / name).as_uri() for name in PAGES]
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
        for index, platform in enumerate(PAGES.values()):
            with chrome.new_context(offline=True, java_script_enabled=False, service_workers="block",
                                    accept_downloads=False, locale="ko-KR") as context:
                context.route("**/*", lambda r: r.continue_() if r.request.url in urls else r.abort())
                context.on("request", lambda r: errors.append(r.resource_type) if r.url not in urls else None)
                page = context.new_page()
                page.set_default_timeout(4000)
                page.on("pageerror", lambda e: errors.append(type(e).__name__))
                page.on("console", lambda m: errors.append(m.type) if m.type == "error" else None)
                page.goto(urls[index])
                expect(page.locator("#standard")).to_be_checked()
                check_copy(page, platform)
                check_commands(page, platform)
                check_links(page, urls[index])
                check_layout(page, updater, installers)
                page.locator("a.platform").press("Enter")
                page.wait_for_url(urls[1-index])
        assert not errors, errors
        assert media_pins(media) == (archive, updater, installers)
        return dict(passed=True, chrome=chrome.version, platforms=list(PAGES.values()), widths=WIDTHS,
                    layouts=len(WIDTHS)*len(THEMES)*len(EDITION)*len(PAGES), javascript=False, external_requests=0,
                    archive_sha256=archive, keyboard_links_per_page=18, bash_blocks_per_page=12,
                    codes_per_page=len(CATALOG), direct_code_link=True, print_checked=True,
                    production_approved=False, updater_sha256=updater, installer_sha256=installers,
                    previous=OLD, target=NEW)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB as an ordinary account.")
    os.umask(0o077)
    print(json.dumps(check(cli.parse_args().media), sort_keys=True))
