"""Check freshly generated local reports against their JSON, with and without JavaScript."""
from argparse import ArgumentParser
from collections import Counter
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


WIDTHS = (1366, 1024, 865, 864, 768, 689, 688, 513, 512, 375, 320)
ANCHORS = ("summary", "components", "actions")
REASONS = {"missing": "누락", "size": "크기 다름", "content": "내용 다름", "unsafe": "경로 확인 필요",
           "changed": "점검 중 변경", "unreadable": "읽기 실패", "extra": "목록 외 항목"}
REVIEW = {"matched": "기준 구성요소 일치", "parent_matched": "브라우저 실습 ZIP 일치",
          "difference": "기준과 차이", "absent_optional": "미설치 선택 항목",
          "other_profile": "다른 판·운영체제", "test_only": "시험 전용"}


def read(folder, name):
    path = folder / name
    assert not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= 8 << 20
    return path.read_bytes()


def load(folder, passed):
    raw = read(folder, "report.json")
    report = json.loads(raw)
    assert report["passed"] is passed and report["production_approved"] is False
    assert not report["redistribution_approved"] and not report["generated_web_assets_checked"]
    assert len(report["review"]) == len({row["id"] for row in report["review"]}) == 50
    assert all(r["status"] in REVIEW for r in report["review"])
    rows = report["components"]
    assert rows and {"python", "source", "server", "npm", "semver"} == {r["group"] for r in rows}
    assert all(len(r["issues"]) <= min(r["failed"], 5) for r in rows)
    semver, = [r for r in rows if r["group"] == "semver"]
    assert semver["version"] == "7.8.6"
    if passed:
        assert not any(r["failed"] for r in rows) and not any(report["unexpected"].values())
        assert not any(r["status"] == "difference" for r in report["review"])
    else:
        assert semver["failed"] and semver["issues"] and report["unexpected"]["npm"] > 0
        assert any(r["status"] == "difference" for r in report["review"])
    return raw, report


def check_review(page, report):
    expect(page.locator("#rights")).to_contain_text("검토 목록 50건 모두 재배포 권한 확인이 필요합니다.")
    assert ("전체 판정 보류" in page.locator("#rights").inner_text()) == (not report["passed"])
    expect(page.locator("#summary")).to_contain_text(".next")
    expect(page.locator("#omitted")).to_contain_text(", ".join(report["absent_optional"]) or "없음")
    opener = page.locator("#review > summary")
    expect(opener).to_be_visible()
    expect(page.locator("#review-items")).to_be_hidden()
    opener.press("Enter")
    expect(page.locator("#review-items > li:visible")).to_have_count(50)
    counts = Counter(r["status"] for r in report["review"])
    for key, label in REVIEW.items():
        expect(page.locator(f'#review-counts li[data-result="{key}"]')).to_have_text(f"{label} {counts[key]}건")
    actual = page.locator("#review-items li").evaluate_all("""items => items.map(el => [
      el.dataset.result, el.querySelector('strong').textContent,
      el.querySelector('div > bdi').textContent, el.querySelector('small span').textContent,
      el.querySelector('small bdi').textContent,
      el.querySelector('code').textContent, el.querySelector('code+code').textContent
    ])""")
    expected = [[r["status"], REVIEW[r["status"]], r["title"], r["group"], r["version"] or "버전 미확인",
                 r["id"], "SHA-256 " + r["sha256"]] for r in report["review"]]
    assert sorted(actual) == sorted(expected)
    assert all(item[0] == "difference" for item in actual[:counts["difference"]])
    opener.press("Enter")
    expect(page.locator("#review-items")).to_be_hidden()


def check_static(page, report, state):
    """All rows, including paths and causes, must be available without the script."""
    expect(page.locator("h1")).to_have_text("설치 파일 점검")
    expect(page.locator("header")).to_contain_text(report["release"])
    expect(page.locator("#summary")).to_have_attribute("data-state", state)
    expect(page.locator("#headline")).to_contain_text("모두 일치" if state == "pass" else "확인하세요")
    expect(page.locator("#unexpected")).to_contain_text(f'npm {report["unexpected"]["npm"]:,}건')
    stamp = datetime.fromisoformat(report["checked_utc"]).astimezone(timezone(timedelta(hours=9)))
    expect(page.locator("time")).to_have_text(stamp.strftime("%Y. %m. %d. %H:%M:%S"))
    expect(page.locator("#reference summary")).to_be_visible()
    page.locator("#reference summary").press("Enter")
    expect(page.locator("#reference code")).to_be_visible()
    expect(page.locator("#reference code")).to_have_text(report["reference_sha256"])
    page.locator("#reference summary").press("Enter")
    check_review(page, report)
    expect(page.locator("#actions")).to_contain_text("Next.js 내장 semver")
    expect(page.locator("#actions")).to_contain_text("백업")
    assert page.locator("nav a").all_text_contents() == ["결과 요약", "구성요소", "조치 방법"]
    assert [el.get_attribute("href") for el in page.locator("nav a").all()] == ["#" + i for i in ANCHORS]
    rows = report["components"]
    totals = [len(rows), sum(r["files"] for r in rows), sum(r["failed"] for r in rows),
              sum(report["unexpected"].values())]
    assert page.locator("#summary dd").all_text_contents() == [
        f"{n:,}" + ("개" if i < 2 else "건") for i, n in enumerate(totals)]
    data = page.locator("#rows > li").evaluate_all("""items => items.map(el => ({
      group: el.dataset.group, state: el.dataset.state,
      name: el.querySelector('.item > bdi').textContent,
      version: el.querySelector('.item small bdi').textContent,
      counts: [...el.querySelectorAll('.qty')].map(q => q.lastChild.textContent.trim()),
      issues: [...el.querySelectorAll('.issue')].map(q =>
        [q.querySelector('span').textContent,q.querySelector('code').textContent])
    }))""")
    assert len(data) == len(rows)
    assert [r["state"] for r in data] == sorted(r["state"] for r in data)  # fail first
    expected = [dict(group=r["group"], state="fail" if r["failed"] else "pass",
                     name=r["name"], version=r["version"] or "—",
                     counts=[f"{r[k]:,}" for k in ("files", "native", "notices")],
                     issues=[[REASONS[item["reason"]], item["path"]] for item in r["issues"]])
                for r in rows]
    assert sorted(map(json.dumps, data)) == sorted(map(json.dumps, expected))
    expect(page.locator("#rows > li:visible")).to_have_count(len(rows))
    expect(page.locator("#rows .issue:visible")).to_have_count(sum(len(r["issues"]) for r in rows))


def check_nav(page, anchor):
    section = page.locator("#" + anchor)
    link = page.locator(f'nav a[href="#{anchor}"]')
    link.press("Enter")
    expect(link).to_have_attribute("aria-current", "location")
    expect(page.locator("nav a[aria-current]")).to_have_count(1)
    expect(section).to_be_focused()
    assert section.evaluate("""el => {
      const rect = el.getBoundingClientRect();
      return location.hash === '#' + el.id && rect.top >= document.querySelector('header')
        .getBoundingClientRect().bottom - 1 && rect.top < innerHeight;
    }"""), anchor


def check_layout(page, state, output):
    for width in WIDTHS:
        page.set_viewport_size(dict(width=width, height=970))
        page.emulate_media(color_scheme="dark" if width in (865, 688, 375) else "light",
                           forced_colors="active" if width == 768 else "none")
        assert page.evaluate("""() => {
          const boxes = selector => [...document.querySelectorAll(selector)].map(e => e.getBoundingClientRect());
          const nav = boxes('nav a'), buttons = boxes('#download,#search,#group,#status,#clear');
          const rows = boxes('#rows li');
          return document.documentElement.scrollWidth <= innerWidth &&
            nav.every(b => Math.abs(b.top - nav[0].top) < 1) &&
            nav.concat(buttons).every(b => b.height >= 44 && b.left >= 0 && b.right <= innerWidth + 1) &&
            rows.every(b => Math.abs(b.left - rows[0].left) < 1 && Math.abs(b.right - rows[0].right) < 1) &&
            (innerWidth < 865 || buttons.slice(1).every(b => Math.abs(b.bottom - buttons[1].bottom) < 1));
        }"""), (state, width)
        check_nav(page, "summary")
        if width in (1366, 375, 320):
            page.screenshot(path=output / f"{state}-{width}.png")
        review = page.locator("#review > summary")
        review.press("Enter")
        expect(page.locator("#review-items")).to_be_visible()
        assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
            [...document.querySelectorAll('#review-items code,#review-counts li')].every(el => {
              const b = el.getBoundingClientRect();
              return b.left >= 0 && b.right <= innerWidth + 1;
            })"""), width
        if width in (1366, 375):
            page.locator("#rights").evaluate("el=>el.scrollIntoView({block:'start'})")
            assert page.evaluate("""() => document.querySelector('#rights').getBoundingClientRect().top >=
              document.querySelector('header').getBoundingClientRect().bottom""")
            page.screenshot(path=output / f"review-{state}-{width}.png")
        review.press("Enter")
        expect(page.locator("#review-items")).to_be_hidden()
        check_nav(page, "actions")
        check_nav(page, "components")
        if width in (1366, 375) and state == "fail":
            page.screenshot(path=output / f"items-{width}.png")
    page.emulate_media(color_scheme="light", forced_colors="none")
    page.set_viewport_size(dict(width=1366, height=970))


def check_filters(page, report):
    check_nav(page, "components")
    search, group, status, clear = (page.locator("#" + k) for k in ("search", "group", "status", "clear"))
    for target in (search, group, status, clear):
        page.keyboard.press("Tab")
        expect(target).to_be_focused()
        assert target.evaluate("e => getComputedStyle(e).outlineStyle !== 'none'")
    all_rows = report["components"]
    visible = page.locator("#rows > li:visible")
    status.select_option("fail")
    expect(visible).to_have_count(sum(bool(r["failed"]) for r in all_rows))
    if report["passed"]:
        expect(page.locator("#empty")).to_be_visible()
    else:
        group.select_option("semver")
        expect(visible).to_have_count(1)
        expect(visible.locator(".issue").first).to_be_visible()
        path = next(r for r in all_rows if r["group"] == "semver")["issues"][0]["path"]
        search.fill(path[-60:])
        expect(visible).to_have_count(1)
    clear.press("Enter")
    expect(search).to_be_focused()
    expect(visible).to_have_count(len(all_rows))
    search.fill("SEMVER 7.8.6")
    group.select_option("semver")
    expect(visible).to_have_count(1)
    expect(visible).to_have_attribute("data-group", "semver")
    expect(page.locator("#count")).to_contain_text("중 1개 표시")
    search.fill("zz-not-present-5266")
    expect(visible).to_have_count(0)
    expect(page.locator("#empty")).to_be_visible()
    clear.click()
    expect(search).to_have_value("")
    expect(group).to_have_value("all")
    expect(status).to_have_value("all")
    expect(page.locator("#empty")).to_be_hidden()
    expect(visible).to_have_count(len(all_rows))


def check(browser, folder, state, output):
    raw, report = load(folder, state == "pass")
    html = read(folder, "index.html")
    url = (folder / "index.html").as_uri()
    permitted = {url, (folder / "report.json").as_uri()}
    errors, requests = [], []
    for scripting in (False, True):
        context = browser.new_context(locale="ko-KR", offline=True, java_script_enabled=scripting,
                                      viewport=dict(width=1366, height=970), accept_downloads=True,
                                      service_workers="block")
        context.on("request", lambda req: requests.append(req.resource_type)
                   if req.url.partition("#")[0] not in permitted else None)
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda _: errors.append("page"))
        page.on("console", lambda msg: errors.append("console") if msg.type == "error" else None)
        page.on("websocket", lambda _: requests.append("socket"))
        page.goto(url)
        check_static(page, report, state)
        if not scripting:
            expect(page.locator("#controls")).to_be_hidden()
        else:
            expect(page.locator("#controls")).to_be_visible()
            check_layout(page, state, output)
            check_filters(page, report)
            assert page.evaluate("!localStorage.length && !sessionStorage.length")
        with page.expect_download() as result:
            page.locator("#download").press("Enter")
        download = result.value
        assert download.suggested_filename == "report.json" and download.path().read_bytes() == raw
        assert not context.cookies() and not requests and not errors
        context.close()
    assert html == read(folder, "index.html") and raw == read(folder, "report.json")
    return dict(edition=report["edition"], target=report["target"], release=report["release"],
                review_counts=dict(Counter(row["status"] for row in report["review"])),
                redistribution_approved=False,
                components=len(report["components"]), issues_shown=sum(len(r["issues"]) for r in report["components"]),
                unexpected_npm=report["unexpected"]["npm"], index_sha256=sha256(html).hexdigest(),
                report_sha256=sha256(raw).hexdigest(), download_match=True, no_script_readable=True,
                external_requests=len(requests), browser_errors=len(errors))


def main():
    parser = ArgumentParser(allow_abbrev=False)
    for name in ("pass-dir", "fail-dir", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    inputs = {"pass": args.pass_dir.resolve(strict=True), "fail": args.fail_dir.resolve(strict=True)}
    output = args.output.absolute()
    assert len(set(inputs.values())) == 2 and not any(output.resolve().is_relative_to(d) for d in inputs.values())
    output.mkdir(mode=0o700)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            results = {state: check(browser, folder, state, output) for state, folder in inputs.items()}
            summary = dict(chrome=browser.version, offline=True, widths=WIDTHS, keyboard=True, dark=True,
                           filters=True, results=results, production_approved=False)
            (output / "summary.json").write_text(json.dumps(summary, sort_keys=True, indent=2) + "\n")
        finally:
            browser.close()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with Python assertions enabled.")
    os.umask(0o077)
    main()
