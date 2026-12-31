"""Offline Chromium checks for the standalone queue report. Never read a classroom database."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.institution_receiving import receive
from scripts.maintenance import qa_run
from scripts.portal_setup import queue_page
from scripts.qa_files import _cli_path, _read


STATUS = {
    "quiet": "대기", "resolved": "공개", "waiting": "작업자", "interrupted": "학생",
    "attention": "보류", "engine": "보류",
}
FAILURE = {
    "configuration": "설치", "installation": "설치", "stopped": "기동", "changed": "처음",
    "database": "접근", "mismatch": "보존", "limit": "수업", "cancelled": "부분", "internal": "버전",
}
WIDTHS = (320, 390, 580, 581, 800, 801, 1024, 1366)
CANARY = "QA_UNTRUSTED_FIELD"


def cases(release=queue_page._RELEASE):
    def sample(code, counts, follow, engine="ready", scope="course"):
        row = dict(schema="autograde.queue.v1", release=release, ok=code in ("quiet", "resolved"),
                   code=code, scope=scope, checked_at="2026-10-07T16:04:05+00:00",
                   samples=3, elapsed_seconds=20, engine=engine, production_approved=False)
        row["counts"] = dict(zip(("waiting", "running", "latest", "older", "blocked", "other_failures"),
                                 counts, strict=True))
        row["follow"] = dict(zip(("tracked", "completed", "published", "held", "unresolved"),
                                 follow, strict=True))
        return row

    empty, zero = (0,) * 6, (0,) * 5
    yield "quiet", sample("quiet", empty, zero, "not_checked", "site")
    yield "resolved", sample("resolved", empty, (40, 40, 37, 3, 0))
    yield "waiting", sample("waiting", (12345, 8, 0, 0, 0, 0), (12353, 0, 0, 0, 12353), scope="site")
    yield "interrupted", sample("interrupted", (0, 0, 3, 1, 0, 0), (40, 36, 34, 2, 4))
    yield "attention", sample("attention", (0, 0, 0, 0, 1, 1), (1, 0, 0, 0, 1), "unknown")
    yield "engine", sample("engine", (2, 0, 1, 0, 0, 0), (3, 0, 0, 0, 3), "offline")
    yield "registration", sample("engine", empty, zero, "needs_grader")
    for code in FAILURE:
        yield code, dict(ok=False, code=code, counts=None, follow=None, production_approved=False)
    yield "bad-total", sample("resolved", empty, (40, 40, 40, 9, 0))
    yield "unknown", dict(code=f"<script>{CANARY}</script>")


# The document itself runs without JavaScript. Only the automation controller
# reads computed styles and line boxes. No raw text, host paths or logs are saved.
LAYOUT = r"""
() => {
  const visible = el => el.getClientRects().length > 0;
  const blocks = [...document.querySelectorAll(
    'html,body,main,article,header,section,footer,h1,h2,p,dl,dt,dd,div,li,ol')].filter(visible);
  const clipped = blocks.filter(el => el.scrollWidth > el.clientWidth + 1 ||
    (el!==document.documentElement && el.scrollHeight > el.clientHeight + 1));
  const columns = [...document.querySelectorAll('dl')].filter(visible);
  const overlap = columns.some(dl => {
    const boxes = Array.from(dl.children, el=>el.getBoundingClientRect());
    return boxes.some((a, i) => boxes.slice(i+1).some(b =>
      Math.min(a.right,b.right)-Math.max(a.left,b.left) > 1 &&
      Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top) > 1));
  });
  const rgb = s => s.match(/[0-9.]+/g).map(Number);
  const luma = c => c.slice(0,3).map(n=>n/255).map(x => x<=.04045 ? x/12.92 : ((x+.055)/1.055)**2.4)
    .reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
  const walker = document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  let minContrast = Infinity, lines = 0, cropped = 0, unreadable = 0;
  while (walker.nextNode()) {
    const node = walker.currentNode, el = node.parentElement;
    if (!node.textContent.trim() || !visible(el) || el.closest('[aria-hidden="true"]')) continue;
    range.selectNodeContents(node);
    const style = getComputedStyle(el);
    const color = rgb(style.color);
    let bg = null;
    for (let p=el;p;p=p.parentElement) {
      const fill = rgb(getComputedStyle(p).backgroundColor);
      if (fill[3]===0) continue;
      bg = fill; break;
    }
    if (!bg || (bg[3] ?? 1)!==1 || (color[3] ?? 1)!==1) throw Error("Unverified colors");
    const a = luma(color), b = luma(bg);
    const contrast = (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    minContrast = Math.min(contrast,minContrast);
    if (contrast < 4.5 || parseFloat(style.fontSize)<12 || style.visibility!=='visible') unreadable++;
    for (const rect of range.getClientRects()) {
      if (rect.left < -1 || rect.right > innerWidth + 1 || rect.height < 1) cropped++;
      lines++;
    }
  }
  return {overlap, clipped:clipped.length,lines,cropped,unreadable,minContrast,
    visibleStatus:document.querySelector('.status').getBoundingClientRect().bottom <= innerHeight,
    background:getComputedStyle(document.body).backgroundColor,
    width:document.documentElement.clientWidth};
}
"""


def content(page, name, row, expected, renderer=queue_page):
    assert page.locator('html[lang="ko"]').count() == 1
    assert "width=device-width" in page.locator('meta[name="viewport"]').get_attribute("content")
    assert page.get_by_role("main").count() == page.get_by_role("contentinfo").count() == 1
    assert page.get_by_role("heading", level=1).inner_text() == "채점 대기열 점검"
    assert "채점 대기열 점검" in page.title() and "내부 평가용" in page.locator("header").inner_text()
    assert "점검만" in page.locator("footer").inner_text()
    assert page.locator("script,iframe,object,form,a[href],img,link").count() == 0
    policy = page.locator('meta[http-equiv="Content-Security-Policy"]').get_attribute("content")
    assert "default-src 'none'" in policy and "form-action 'none'" in policy
    assert page.locator(".status code").inner_text() == expected, name
    label, detail = [page.locator(".status " + key).inner_text() for key in ("strong", "p")]
    assert re.search("[가-힣]", label) and (STATUS | FAILURE)[expected] in detail, name
    assert label in renderer.text(row) and detail in renderer.text(row)
    if expected in FAILURE:
        assert not page.locator(".figures,.handoff,.meta").count(), name
        return
    assert page.get_by_role("heading", level=2).count() == 3
    assert "2026-10-08 01:04:05 KST" in page.locator(".meta").inner_text()
    assert "2026-10-07 16:04:05 UTC" in page.locator(".meta").inner_text()
    assert ("기관 전체" if row["scope"] == "site" else "선택한 수업") in page.locator(".meta").inner_text()
    assert page.locator(".figures b").all_text_contents() == [
        f"{value:,}" for group in ("counts", "follow") for value in row[group].values()]
    handoff = page.locator(".handoff").inner_text()
    if expected == "interrupted":
        assert "다시 받지" in detail and "원래 접수" in handoff and "최대 50건" in handoff
    if expected in ("attention", "engine"):
        assert "복구를 보류" in handoff and "여러 건 복구" not in handoff
    if expected == "resolved":
        assert "공개 대기" in handoff


def exercise(work, output, renderer=queue_page):
    errors, extra, images, pages, hashes = [], [], {}, {}, {}
    checked, minimum = 0, 21.0
    fixtures = list(cases(renderer._RELEASE))
    with sync_playwright() as api:
        browser = api.chromium.launch(channel="chrome", chromium_sandbox=True)
        offline = dict(java_script_enabled=False, offline=True, service_workers="block",
                       accept_downloads=False, locale="ko-KR")
        context = browser.new_context(**offline)
        page = context.new_page()
        page.set_default_timeout(4000)
        page.on("pageerror", lambda _: errors.append(1))
        page.on("console", lambda msg: errors.append(1) if msg.type == "error" else None)
        page.on("request", lambda req: extra.append(1) if req.url != target else None)
        for name, raw in fixtures:
            row = dict(raw, message=CANARY, path=CANARY, student=CANARY, log=CANARY)
            code = {"registration": "engine", "bad-total": "internal", "unknown": "internal"}.get(name, name)
            path = work / (name + ".html")
            html = renderer.render(row)
            assert CANARY not in html and CANARY not in renderer.text(row)
            data = html.encode("utf-8")
            receive._write(path, data)
            target = path.as_uri()
            page.emulate_media(media="screen", color_scheme="light")
            page.goto(target)
            content(page, name, row, code, renderer)
            previous = None
            for theme in ("light", "dark"):
                page.emulate_media(media="screen", color_scheme=theme)
                for width in WIDTHS:
                    page.set_viewport_size(dict(width=width, height=800))
                    metrics = page.evaluate(LAYOUT)
                    assert (metrics["width"] == width and metrics["visibleStatus"] and metrics["lines"] > 5
                            and not any(metrics[k] for k in ("overlap", "clipped", "cropped", "unreadable"))), (
                                name, width, theme, metrics)
                    checked += 1
                    minimum = min(metrics["minContrast"], minimum)
                    if name == "interrupted" and (width, theme) in [(1024, "light"), (390, "dark")]:
                        # Capture one full-height frame to avoid tiled images repeating above-the-fold content.
                        height = page.evaluate("document.documentElement.scrollHeight")
                        page.set_viewport_size(dict(width=width, height=height))
                        assert page.evaluate("document.documentElement.scrollHeight") == height
                        image = page.screenshot()
                        filename = theme + ".png"
                        receive._write(output / filename, image)
                        assert _read(output / filename, 512 << 10) == image
                        images[filename] = sha256(image).hexdigest()
                assert previous != metrics["background"]
                previous = metrics["background"]
            if name == "interrupted":
                mobile = browser.new_context(is_mobile=True, has_touch=True, **offline)
                phone = mobile.new_page()
                phone.on("request", lambda req: extra.append(1) if req.url != target else None)
                for width, theme in [(320, "light"), (390, "dark")]:
                    phone.set_viewport_size(dict(width=width, height=720))
                    phone.emulate_media(media="screen", color_scheme=theme)
                    phone.goto(target)
                    metrics = phone.evaluate(LAYOUT)
                    assert metrics["width"] == width and metrics["visibleStatus"]
                    assert not any(metrics[k] for k in ("overlap", "clipped", "cropped", "unreadable")), metrics
                    minimum = min(metrics["minContrast"], minimum)
                mobile.close()
            if name in ("interrupted", "resolved", "database", "engine"):
                page.emulate_media(media="print", color_scheme="light")
                printed = page.pdf(format="A4", print_background=False, prefer_css_page_size=True)
                pages[name] = len(re.findall(rb"/Type\s*/Page\b", printed))
                assert pages[name] == 1, name
            assert _read(path, 64 << 10) == data == renderer.render(row).encode("utf-8")
            hashes[name] = sha256(data).hexdigest()
        version = browser.version
        context.close()
        browser.close()
    assert not errors and not extra and checked == len(fixtures) * 2 * len(WIDTHS)
    return dict(version=version, layouts=checked, widths=WIDTHS, themes=["light", "dark"], offline=True,
                javascript_enabled=False, synthetic=True, external_requests=0, errors=0, print_pages=pages,
                mobile_spot_checks=[320, 390], min_text_contrast=round(minimum, 3), images=images, rendered_sha256=hashes)


def field_renderer(media):
    """Only execute our locally rebuilt bytes, never source supplied in the delivery directory."""
    from io import BytesIO
    from types import ModuleType
    from zipfile import ZipFile
    from scripts import build_field_queue as build

    built = build.program()
    assert built == _read(media / build.NAME / build.TOOL, 128 << 10)
    path = "scripts/portal_setup/queue_page.py"
    with ZipFile(BytesIO(built)) as package:
        body = package.read(path)
    renderer = ModuleType("field_queue_report")
    exec(compile(body, path, "exec"), vars(renderer))
    assert renderer._RELEASE == build.VERSION
    return renderer, sha256(body).hexdigest()


def main():
    cli = ArgumentParser(allow_abbrev=False)
    cli.add_argument("--field", action="store_true", help="Verify the d833beb51633 operator instead of R10.49.62")
    cli.add_argument("--output", type=_cli_path, required=True, help="New private output directory")
    cli.add_argument("--media", type=_cli_path, default=ROOT.parent / "output", help="Protected distribution directory")
    args = cli.parse_args()
    if not __debug__:
        cli.error("Run without -O")
    source = Path(queue_page.__file__)
    def selected():
        return field_renderer(args.media) if args.field else (queue_page, sha256(_read(source, 128 << 10)).hexdigest())
    renderer, stamp = selected()
    with qa_run.attempt(args.output, args.media) as (work, result):
        result.update(exercise(work, args.output, renderer))
        assert stamp == selected()[1]
        if args.field:
            result["release"] = renderer._RELEASE
        result.update(renderer_sha256=stamp, passed=True, production_approved=False,
                      temporary_file_bytes=sum(f.stat().st_size for f in work.iterdir()))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
