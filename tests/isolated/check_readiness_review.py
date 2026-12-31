"""Exercise the packaged review desk in offline Chrome, without writing to --home."""
import argparse
from base64 import b64encode
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.sync_api import sync_playwright


TEMPLATE = Path(__file__).resolve().parents[2] / "scripts/readiness_review.html"
WIDTHS = (320, 375, 768, 1366)
NOTE = '=SUM(1,2)\n문서 "A", <img src="" onerror="alert(1)">'


def _read(folder):
    """Verify the repository template, CSP hashes and local link boundaries before execution."""
    page = folder / "START.html"
    assert page.resolve(strict=True) == page
    raw = page.read_text(encoding="utf-8")
    template = TEMPLATE.read_text(encoding="utf-8")
    delivery = 'data.release==="R10.49.23"' in raw
    version = "R10.49.23" if delivery else "R10.49.22"
    template = template.replace("R10.49.22", version)
    for kind in ("style", "script"):
        body = template.split(f"<{kind}>")[1].split(f"</{kind}>")[0].encode()
        pin = "sha256-" + b64encode(sha256(body).digest()).decode()
        template = template.replace(f"@@{kind.upper()}@@", pin)
    before, after = template.split("@@JSON@@")
    assert raw.startswith(before) and raw.endswith(after), "unexpected executable content or CSP"
    payload = raw[len(before):-len(after)]
    assert "<" not in payload
    report = json.loads(payload)
    assert report["release"] == version and len(report["rows"]) == 36
    assert len({r["id"] for r in report["rows"]}) == 36
    for row in report["rows"]:
        for item in row["links"]:
            path = folder / item["path"]
            assert path.resolve(strict=True) == path and path.is_file() and path.is_relative_to(folder)
            assert path.suffix.lower() in {".txt", ".json", ".md", ".csv"}, path
    return report


def _display(page, rows):
    widest = max(rows, key=lambda r: len(r["name"]))
    page.locator(f'#list button[value="{widest["id"]}"]').click()
    for theme in ("light", "dark"):
        page.emulate_media(color_scheme=theme)
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": 900})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (theme, width)
            assert page.locator("button:visible, select:visible, a:visible, input:visible, textarea:visible").evaluate_all(
                "els => els.every(el=>el.getBoundingClientRect().height>=44)")
    page.emulate_media(color_scheme="light")
    first = next(r for r in rows if any(i["path"].endswith((".txt", ".json")) for i in r["links"]))
    link = next(i for i in first["links"] if i["path"].endswith((".txt", ".json")))
    for i, row in enumerate(rows):
        page.locator("#list button").nth(i).click()
        for field in ("name", "summary", "remaining"):
            assert page.locator("#" + field).text_content() == row[field]
        links = page.locator("#links a").evaluate_all("""els=>els.map(a=>({
           path:a.getAttribute('href'), label:a.textContent, guarded:a.target==='_blank' && a.relList.contains('noopener')
        }))""")
        assert all(a["guarded"] for a in links)
        assert [{"path": unquote(a["path"]), "label": a["label"]} for a in links] == row["links"]
    for target in sorted({t for r in rows for t in r["targets"]}):
        page.locator("#target").select_option(target)
        size = sum(target in r["targets"] for r in rows)
        assert page.locator("#list button").count() == size
        assert page.locator("#states b").all_text_contents() == [str(size), str(size), "0", "0"]
    page.locator("#task").select_option(first["task"])
    page.locator("#target").select_option(first["targets"][0])
    page.locator("#query").fill(link["path"])
    chosen = page.locator(f'#list button[value="{first["id"]}"]')
    chosen.focus()
    page.keyboard.press("Enter")
    assert page.locator("#name").evaluate("el=>el===document.activeElement")
    anchor = page.locator("#links a").nth(first["links"].index(link))
    with page.expect_popup(timeout=5000) as popup:
        anchor.click()
    opened = popup.value
    opened.wait_for_load_state()
    assert opened.url == anchor.evaluate("a=>a.href") and opened.evaluate("window.opener===null")
    opened.close()
    page.locator("#back").click()
    assert chosen.evaluate("el=>el===document.activeElement")
    page.locator("#query").fill("missing-" + "x"*80)
    assert page.locator("#empty").is_visible() and page.locator("#detail").is_hidden()
    page.locator("#reset").click()
    assert page.locator("#query").evaluate("el=>el===document.activeElement")


def _save(page, kind):
    with page.expect_download(timeout=5000) as event:
        page.locator("#" + kind).click()
    item = event.value
    assert item.suggested_filename.endswith("." + kind)
    return item.path().read_bytes()


def _load(page, kind, content, invalid=False):
    with page.expect_file_chooser() as event:
        page.locator("#load").click()
    event.value.set_files({"name": "review." + kind, "mimeType": "application/octet-stream", "buffer": content})
    page.locator("#load:enabled").wait_for()
    message = page.locator("#message").text_content()
    assert ("현재 기록은 그대로" if invalid else "불러왔습니다") in message, message


def _transfer(page, report):
    page.locator("#list button").first.click()
    page.locator("#result").select_option("추가 자료 필요")
    page.locator("#note").fill(NOTE)
    page.locator("#next").click()
    page.locator("#result").select_option("사실 확인")
    page.locator("#note").fill("'인용")
    page.locator("#prev").click()
    assert page.locator("#note").input_value() == NOTE
    page.locator("#states button").last.click()
    assert page.locator("#list button").count() == 1
    assert page.locator("#states b").all_text_contents() == ["36", "34", "1", "1"]
    files = {kind: _save(page, kind) for kind in ("json", "csv")}
    obj = json.loads(files["json"])
    assert [r["id"] for r in obj["records"]] == [r["id"] for r in report["rows"]]
    assert obj["report_sha256"] == report["report_sha256"] and obj["release"] == report["release"]
    exported = list(csv.reader(StringIO(files["csv"].decode("utf-8-sig"))))
    assert len(exported) == 37 and exported[1][-1] == "'" + NOTE and exported[2][-1] == "''인용"
    for kind, content in files.items():
        page.reload()
        assert page.locator("#note").input_value() == ""
        assert page.locator("#states b").all_text_contents() == ["36", "36", "0", "0"]
        _load(page, kind, content)
        assert page.locator("#note").input_value() == NOTE
        assert page.locator("#detail img").count() == 0
        assert _save(page, "json") == files["json"]
    records = obj["records"]
    bad = [dict(obj, release="R10.49.21"), dict(obj, report_sha256="0"*64),
           dict(obj, records=records[:-1]), dict(obj, records=records[1:] + records[1:2])]
    for change in ({"id": "0"*64}, {"state": "승인"}, {"note": "a"*2001}, {"note": 1}, {"approved": True}):
        bad.append(dict(obj, records=records[:-1] + [dict(records[-1], **change)]))
    csv_data = files["csv"]
    invalid = [("json", json.dumps(item).encode()) for item in bad]
    invalid += [("json", b"{"), ("json", b"\xff"), ("csv", csv_data[:-5]),
                ("csv", csv_data.replace(report["release"].encode(), b"R10.49.21", 1)),
                ("csv", csv_data.replace(records[0]["id"].encode(), records[1]["id"].encode(), 1)),
                ("csv", csv_data.replace(b"'=SUM", b"=SUM", 1))]
    for kind, broken in invalid:
        _load(page, kind, broken, invalid=True)
        assert page.locator("#note").input_value() == NOTE
        assert page.locator("#states b").all_text_contents() == ["36", "34", "1", "1"]
    assert _save(page, "json") == files["json"]
    return len(invalid)


def check(home):
    folder = home.resolve(strict=True)
    report = _read(folder)
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        context = browser.new_context(offline=True, service_workers="block", locale="ko-KR")
        context.on("weberror", lambda event: errors.append(str(event.error)))
        context.on("request", lambda req: errors.append("unexpected request")
                   if urlsplit(req.url).scheme not in ("file", "blob") else None)
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.goto((folder / "START.html").as_uri())
        assert page.locator("#error").is_hidden(), errors
        assert page.locator("#release").inner_text() == report["release"]
        assert page.locator("#pin").inner_text() == report["report_sha256"]
        _display(page, report["rows"])
        rejected = _transfer(page, report)
        assert not errors, errors
        print(json.dumps(dict(passed=True, offline=True, chrome=browser.version, widths=WIDTHS,
                              release=report["release"], rows=len(report["rows"]), rejected=rejected,
                              links=sum(len(r["links"]) for r in report["rows"]), recovered=["JSON", "CSV"])))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    if not __debug__:
        parser.error("Run without -O")
    check(parser.parse_args().home)
