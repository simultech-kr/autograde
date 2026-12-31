"""Verify and exercise the selected evidence page in offline Chrome.

Supply an independently received digest for SHA256SUMS. A hash from the same
untrusted bundle is not a publisher identity. No installer or package code runs.
"""
from __future__ import annotations

import argparse
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_evidence_pins as inputs
    from scripts import institution_evidence_view as view
    from scripts import institution_crate_view as rust
    from scripts.prepare_offline_classroom import local
finally:
    sys.path.pop(0)


def _verified(root, sha256sums, release=inputs.DEFAULT):
    manifest = local(root / "SHA256SUMS", 256 << 10)
    if not re.fullmatch(r"[0-9a-f]{64}", sha256sums) or sha256(manifest).hexdigest() != sha256sums:
        raise ValueError("검토 자료 SHA256SUMS의 SHA-256이 다릅니다.")
    pins = {}
    for line in manifest.decode("utf-8").splitlines():
        pin, name = line.split("  ", 1)
        if not re.fullmatch("[0-9a-f]{64}", pin) or name in pins or name == "SHA256SUMS":
            raise ValueError("검토 파일 목록이 다릅니다.")
        pins[name] = pin
    files = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError("검토 경로에 링크를 사용할 수 없습니다.")
        if path.is_dir() or path == root / "SHA256SUMS":
            continue
        name = path.relative_to(root).as_posix()
        if name not in pins:
            raise ValueError("목록 밖의 파일이 있습니다.")
        data = local(path, 16 << 20)
        if sha256(data).hexdigest() != pins[name]:
            raise ValueError(f"검토 파일 해시가 다릅니다. {name}")
        files[name] = data
    if files.keys() != pins.keys():
        raise ValueError("검토 파일이 누락되었습니다.")
    report = json.loads(files["report.json"])
    revision = report["revision"]
    if (report["release"] != release or revision["inventory"] != 2
            or revision["original_manifest"] != inputs.manifest_pin(release)
            or revision["original_report"] != inputs.report_pin(release)
            or revision["decisions_sha256"] != pins["evidence.json"]):
        raise ValueError("선택한 평가판과 검토 근거가 일치하지 않습니다.")
    decisions = json.loads(files["evidence.json"])
    if files["evidence.html"] != view.page(decisions, files, release=release):
        raise ValueError("검토 화면이 이 저장소의 검증된 템플릿과 다릅니다.")
    platforms = {d["platform"]: d["crates"] for d in decisions if "crates" in d}
    if files["rust.html"] != rust.page(json.loads(files["evidence/crates/index.json"]), platforms):
        raise ValueError("SWC 근거 화면과 패키지별 기록이 다릅니다.")
    return decisions, files


def _proof(row):
    return "proof-" + row["evidence"]


def _links(page, files):
    links = page.locator("a").evaluate_all(
        "els=>els.map(el=>[el.getAttribute('href'),el.href,el.textContent.trim()])")
    current = urlsplit(page.url).path
    ids = page.locator("[id]").evaluate_all("els=>els.map(el=>el.id)")
    assert len(ids) == len(set(ids))
    names = set()
    for raw, absolute, label in links:
        assert raw and label
        url = urlsplit(raw)
        assert not (url.scheme or url.netloc or url.query or "\\" in raw)
        if url.path:
            name = unquote(url.path)
            assert name in files and files[name].strip(), raw
            assert urlsplit(absolute).scheme == "file" and not url.fragment, raw
            names.add(name)
        else:
            assert urlsplit(absolute).path == current and unquote(url.fragment) in ids, raw
    assert {"START.html", "rust.html", "check-files.html", "evidence.json", "evidence.csv"} <= names
    return len(links)


def _visible(page, rows):
    items = page.locator("#records details:visible").evaluate_all("els=>els.map(el=>el.id)")
    assert items == [_proof(r) for r in rows], items
    message = f"표시 {len(rows)}개 · 점검 필요 {sum(r['pending'] for r in rows)}개"
    expect(page.locator("#count")).to_have_text(message)
    assert page.locator("#empty").is_visible() == (not rows)


def _records(page, rows):
    assert len(rows) == 36 and len({r["evidence"] for r in rows}) == 36
    assert [(r["name"], r["version"]) for r in rows if not r["pending"]] == [("undici/lib/milo", "0.9.0")]
    state = page.locator("#records details").evaluate_all("""els=>els.map(el=>({
      id:el.id, targets:el.dataset.targets, task:el.dataset.task, pending:el.dataset.pending,
      label:el.querySelector("summary").textContent, body:el.querySelector(".body").textContent
    }))""")
    for row, item in zip(rows, state, strict=True):
        assert re.fullmatch(r"[a-f0-9]{64}", row["evidence"])
        assert item["id"] == _proof(row) and item["task"] == row["task"]
        assert item["targets"] == "|".join(row["targets"]) and item["pending"] == str(int(row["pending"]))
        assert row["name"] in item["label"] and row["task"] in item["label"]
        for key in ("summary", "remaining"):
            assert row[key] and row[key] in item["body"], (key, row["name"])
    _visible(page, rows)
    assert page.locator(".stats strong").all_text_contents() == ["36 → 35", "9 → 8", "7 → 6"]


def _filters(page, rows):
    tasks = sorted({r["task"] for r in rows})
    targets = sorted({target for r in rows for target in r["targets"]})
    for control, values in (("#task", tasks), ("#target", targets)):
        assert sorted(page.locator(control + " option").evaluate_all("els=>els.map(el=>el.value)")) == ["", *values]
    search = page.locator("#search")
    for query, name in (("  ＭiLo  ", "undici/lib/milo"), ("FoNtKiT", "@next/font"), ("zz-no-match-987", None)):
        search.fill(query)
        _visible(page, [r for r in rows if r["name"] == name])
    search.fill("")
    for task in tasks:
        page.locator("#task").select_option(value=task)
        _visible(page, [r for r in rows if r["task"] == task])
    page.locator("#task").select_option(value="")
    for target in targets:
        page.locator("#target").select_option(value=target)
        _visible(page, [r for r in rows if target in r["targets"]])
    page.locator("#target").select_option(value="표준판 · Ubuntu x86-64")
    page.locator("#task").select_option(value="네이티브 구성 확인")
    search.fill("libvips")
    subset = [r for r in rows if r["name"] == "@img/sharp-libvips-linux-x64"]
    assert len(subset) == 1
    _visible(page, subset)
    summary = page.locator("#records details:visible summary")
    summary.focus()
    summary.press("Enter")
    expect(page.locator("#records details[open]")).to_have_count(1)
    page.locator("#clear").click()
    expect(search).to_be_focused()
    for name in ("search", "task", "target"):
        expect(page.locator("#" + name)).to_have_value("")
    expect(page.locator("#records details[open]")).to_have_count(0)
    _visible(page, rows)


def _navigation(page, rows, files, url):
    # Navigate to every real record while a filter hides the requested destination.
    page.locator("#search").fill("zz-no-match-987")
    for row in rows:
        selector = "#" + _proof(row)
        page.goto(url + selector)
        expect(page.locator(selector + "[open]")).to_be_visible()
        expect(page.locator(selector + " summary")).to_be_in_viewport()
        expect(page.locator("#records details[open]")).to_have_count(1)
    _visible(page, rows)
    page.reload()
    expect(page.locator(selector + "[open]")).to_be_visible()
    for section, n in (("vips", 29), ("crypto", 41)):
        page.locator(f'#native a[href="#{section}"]').click()
        expect(page.locator(f"#{section} h2")).to_be_in_viewport()
        body = page.locator(f"#{section} table tbody tr")
        assert body.count() == n
        cells = body.evaluate_all("rows => rows.map(r=>[...r.cells].map(c=>c.textContent.trim()))")
        assert all(len(row) == 3 and all(row) for row in cells)
        if section == "vips":
            modules = next(row["libraries"] for row in rows if "libraries" in row)
            assert [(name, version) for name, version, _ in cells] == [
                (lib["name"], lib["version"] or "미표기") for lib in modules]
        else:
            source = json.loads(files["evidence/crypto/native-sources.json"])["components"]
            assert [name for name, _, _ in cells] == [item["name"] + " " + item["version"] for item in source]
            assert [sum(desc.startswith(key + " · ") for _, desc, _ in cells)
                    for key in ("필수", "제외", "미표기")] == [33, 7, 1]
        page.locator(f'#{section} a[href="#records"]').click()
        expect(page.locator("#records summary").first).to_be_in_viewport()


def _downloads(page, files, rows):
    with page.expect_download() as event:
        page.locator('a[download][href="evidence.csv"]').click()
    download = event.value
    assert download.suggested_filename == "evidence.csv" and download.path().read_bytes() == files["evidence.csv"]
    download.delete()
    assert files["evidence.csv"] == view.sheet(rows)
    header, *cells = csv.reader(StringIO(files["evidence.csv"].decode("utf-8-sig")))
    assert len(header) == 7 and len(cells) == 36
    assert all(len(record) == 7 for record in cells)
    assert all(not cell.lstrip().startswith(("=", "+", "-", "@")) for record in cells for cell in record)
    for fields, row in zip(cells, rows, strict=True):
        assert fields[0].removeprefix("'") == row["name"]
        assert fields[1:4] == [row["version"], " / ".join(row["targets"]), row["task"]]
        assert fields[-1] == row["evidence"]
    # In offline Chrome a file:// JSON URL opens in the built-in viewer.
    link = page.locator('a[href="evidence.json"]')
    target = link.evaluate("el=>el.href")
    page.locator("#search").fill("Milo")
    assert link.get_attribute("target") == "_blank"
    with page.context.expect_page() as popup:
        link.click()
    viewer = popup.value
    viewer.wait_for_url(target)
    assert json.loads(viewer.locator("pre").text_content()) == rows
    assert viewer.evaluate("window.opener === null")
    viewer.close()
    expect(page.locator("#search")).to_have_value("Milo")
    page.locator("#clear").click()


def _swc(page, files, screenshots):
    page.locator('header a[href="rust.html"]').click()
    assert [int(n) for n in page.locator("[data-filter] b").all_text_contents()] == [265, 195, 20, 50]
    page.locator("#next").click()
    expect(page.locator("#position")).to_contain_text("2 / 11")
    page.locator("#previous").click()
    for key, n in (("macos-arm64", 256), ("ubuntu-amd64", 262)):
        page.locator("#platform").select_option(key)
        expect(page.locator("[data-filter=all] b")).to_have_text(str(n))
    page.locator("#reset").click()
    page.locator("#query").fill("qstring")
    expect(page.locator("details:visible .files")).to_contain_text("발췌")
    page.locator("#query").fill("없는 소스")
    expect(page.locator("#empty")).to_be_visible()
    page.locator("#reset").click()
    for value, size in (("notice", 25), ("reference", 20), ("missing", 25)):
        page.locator(f"[data-filter={value}]").click()
        expect(page.locator("details:visible")).to_have_count(size)
        page.locator("details:visible summary").first.click()
        expect(page.locator("details:visible .body").first).to_be_visible()
    page.locator("#reset").click()
    paths = page.locator("details a").evaluate_all('els => els.map(a => a.getAttribute("href"))')
    assert len(paths) == 391
    for path in paths:
        assert path.startswith("evidence/crates/") and path in files
        assert sha256(files[path]).hexdigest() == Path(path).stem
    for mode in ("light", "dark"):
        page.emulate_media(color_scheme=mode)
        for width in (320, 375, 768, 900, 930, 1366):
            page.set_viewport_size({"width": width, "height": 860})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if (width, mode) in ((375, "dark"), (1366, "light")):
                page.screenshot(path=screenshots / f"rust-{width}.png")
    page.locator('a[href="evidence.html"]').first.click()
    expect(page.locator("#records")).to_be_visible()
    return len(paths)


def _layouts(page, screenshots):
    colors = set()
    for theme in ("light", "dark"):
        page.emulate_media(color_scheme=theme)
        colors.add(page.evaluate("getComputedStyle(document.body).backgroundColor"))
        for width in (1366, 768, 375, 320):
            page.set_viewport_size({"width": width, "height": 880})
            for opened in (False, True):
                page.locator("#records details").evaluate_all(
                    "(els, open)=>els.forEach(el=>el.open=open)", opened)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (theme, width, opened)
                assert page.locator("summary:visible, input:visible, select:visible, button:visible, a:visible").evaluate_all(
                    "els=>els.every(el=>el.getBoundingClientRect().height>=44)")
                if (theme, width, opened) in (("light", 1366, False), ("dark", 375, True)):
                    page.evaluate("window.scrollTo(0,0)")
                    page.screenshot(path=screenshots / f"evidence-{width}.png")
    assert len(colors) == 2


def check(root, screenshots, sha256sums, release=inputs.DEFAULT):
    if not __debug__:
        raise ValueError("검증 도구는 Python 최적화 옵션을 끄고 실행하세요.")
    root = root.resolve(strict=True)
    decisions, files = _verified(root, sha256sums, release)
    if screenshots.resolve().is_relative_to(root):
        raise ValueError("캡처는 점검 자료 밖의 새 경로에 저장하세요.")
    screenshots.mkdir(parents=True)
    order = ["원문·계약 확인", "네이티브 구성 확인", "제작 이력 확인", "보충 원문 검토", "버전 확인 완료"]
    rows = sorted(decisions, key=lambda r: (order.index(r["task"]), r["name"], r["group"]))
    errors = []
    # Only copy and render the exact bytes just verified. Test link destinations
    # against the sealed inventory without executing the other applications.
    with TemporaryDirectory() as tmp, sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        folder = Path(tmp).resolve()
        for name in ("evidence.html", "evidence.json", "evidence.csv", "rust.html"):
            (folder / name).write_bytes(files[name])
        context = browser.new_context(offline=True, service_workers="block", locale="ko-KR")
        context.on("request", lambda req: errors.append("non-local request") if urlsplit(req.url).scheme != "file" else None)
        context.on("weberror", lambda event: errors.append(str(event.error)))
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        url = (folder / "evidence.html").as_uri()
        page.goto(url)
        expect(page.locator("main > p").first).to_contain_text(release)
        _records(page, rows)
        links = _links(page, files)
        _filters(page, rows)
        _downloads(page, files, decisions)
        _navigation(page, rows, files, url)
        _layouts(page, screenshots)
        rust_links = _swc(page, files, screenshots)
        context.close()
        assert not errors, errors
        return dict(passed=True, release=release, chrome=browser.version, offline=True, links=links, deep_links=len(rows),
                    layouts=16, vips=29, crypto=41, csv_download=True, json_opened=True, rust_links=rust_links,
                    pending=sum(r["pending"] for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", choices=inputs.RELEASES, default=inputs.DEFAULT)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--sha256sums", required=True, help="Independently supplied SHA-256 of SHA256SUMS")
    parser.add_argument("--screenshots", type=Path, required=True)
    print(json.dumps(check(**vars(parser.parse_args())), sort_keys=True))
