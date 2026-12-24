"""Verify an independently pinned review ZIP offline with local Chrome and Playwright."""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import stat
import tempfile
import zipfile

from playwright.sync_api import expect, sync_playwright


RELEASES = {"R8.9": "-Classroom", "R9.0": "-Teaching", "R9.5": ""}
PIP_STATUS = "소스 원문 · 채점기 미동봉"


def verify_pip(files, report):
    supplement = report["graders"].get("pip_source")
    if report["release"] == "R8.9":
        assert supplement is None
        return
    assert supplement["sha256"] == "932fde6820648d3f8c866b2c845e19d27bb356ffe15460730a1e8f341eefa684"
    assert supplement["shipped_in_grader"] is False
    source = json.loads(files[supplement["review_path"]])
    assert source["production_approved"] is source["license_review_complete"] is False
    assert len(source["matched_sha256"]) == supplement["matched_per_image"] == 280
    assert len(source["images"]) == 2
    vendors = [dict(name=v["name"], version=v["version"]) for v in source["vendors"]]
    assert len(vendors) == supplement["vendor_count"] == 18
    for image, actual in zip(source["images"], report["graders"]["images"], strict=True):
        assert image["grader_sha256"] == actual["sha256"]
        assert all(image[k] == actual[k] for k in ("arch", "archive_sha256", "manifest_sha256"))
        assert json.loads(files[actual["inventory_path"]])["pip_vendored"] == vendors
    linked = {"notices/pip-source/" + item["path"]: item["sha256"]
              for vendor in source["vendors"] for item in vendor["notices"]}
    assert len(linked) == source["notice_count"] == supplement["notice_count"] == 21
    assert linked == {k: sha256(v).hexdigest() for k, v in files.items()
                      if k.startswith("notices/pip-source/") and k != supplement["review_path"]}


def verify_ide_sources(files, report):
    ide = report["ide"]
    if report["release"] != "R9.5":
        assert "sources" not in ide
        return
    sources = ide["sources"]
    assert report["kits"]["Autograde-Institution-Evaluation-R9.5.zip"] == (
        "cca53d6a9a7056b45c247068dafb02f94c55db8d8f44a11bf08837f79a6ebc6f")
    assert report["kits"]["Autograde-Python-Presenter-0.5.34-R9.5.zip"] == (
        "63973c4a92025136348b14072f15df260693a9d524edb0282d52fe508f18c213")
    assert report["server"]["sha256"] == "f3ecc5c45898ac5c4c5d27186bcb2d833fb9315e21c034c04b5eb253c3c20ab1"
    assert report["server"]["app_payload_identical"] is True
    assert report["server"]["release"]["wheel_sha256"] == (
        "fc54a423a105731b15a9e0a9cdd3ce7e44023c7ff3687febdcc65cfb69bd6105")
    assert report["server"]["release"]["trial"] is True
    assert sources["sha256"] == "7291554d30df5f373111fd4bab5f577669dfec0337ca38395a9490943a2767cd"
    assert sources["ubuntu_sha256"] == "9762a650215941003815beb92a8a8c4631c7f4aaf86ffa8b1eae4b79957a8719"
    artifacts = {r["path"]: r["sha256"] for r in ide["artifacts"]}
    assert artifacts["Autograde IDE.app.zip"] == "56ecd9c76a2c8d15bf1ba856c8bd41fb84a412e4fa35558c4739671c92341054"
    assert artifacts["linux-0.5.34/Autograde-IDE-0.5.34-linux-x64.tar.gz"] == (
        "2925a9f34b694569d91d830ca6c6a6bb418f3c86aa375586ec93df586ad2258a")
    for item in ("catalog", "builtin", "report"):
        data = json.loads(files[sources[item]])
        assert data["license_review_complete"] is data["deployment_ready"] is False
        assert data["review_sha256"] == sha256(files[ide["review_path"]]).hexdigest()
    catalog = json.loads(files[sources["catalog"]])
    assert catalog["artifacts"] == ide["artifacts"]
    for key, extra in (("macos-native", 59), ("linux-native", 60)):
        assert sources["counts"][key] == dict(builtin=91, supplemental=extra, own=4, included=1067)
        for row in catalog["platforms"][key]["rows"]:
            if row["kind"] in ("builtin", "supplemental"):
                assert row["docs"]
                for name, path in row["docs"]:
                    assert sha256(files[path]).hexdigest() == Path(path).stem
    texts = [sha256(b).hexdigest() for p, b in files.items()
             if re.fullmatch("notices/(?:ides/text/)?[0-9a-f]{64}\\.txt", p)]
    assert sources["text_files"] == len(texts) == 461
    assert sources["unique_texts"] == len(set(texts)) == 454


def verify_files(path, pin, root, *, release="R8.9"):
    if release not in RELEASES:
        raise ValueError("Unexpected review release")
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 32 << 20:
        raise ValueError("Unexpected file")
    data = path.read_bytes()
    if sha256(data).hexdigest() != pin:
        raise ValueError("Unexpected review digest")
    folder = "Autograde-Python-Review-" + release + "/"
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        entries = package.infolist()
        if len(entries) > 5000 or sum(i.file_size for i in entries) > 130 << 20:
            raise ValueError("Unexpected review size")
        files = {}
        for item in entries:
            key = item.filename.removeprefix(folder)
            if (item.orig_filename != folder + key or key in files
                    or not re.fullmatch(r"(?:SHA256SUMS|index\.html|review\.json|notices/[\w./+-]+\.(?:json|txt))", key)
                    or any(x in ("", ".", "..") for x in key.split("/"))
                    or not stat.S_ISREG(item.external_attr >> 16)):
                raise ValueError("Unexpected member")
            files[key] = package.read(item)
    expected = "".join(sha256(files[k]).hexdigest() + "  " + k + "\n" for k in sorted(files) if k != "SHA256SUMS")
    if files["SHA256SUMS"] != expected.encode():
        raise ValueError("Unexpected contents")
    report = json.loads(files["review.json"])
    expected_kits = {f"Autograde-Python-Presenter-0.5.34-{release}{RELEASES[release]}.zip",
                     f"Autograde-Institution-Evaluation-{release}.zip"}
    if (report["release"] != release or report["production_approved"] is not False
            or report["license_review_complete"] is not False or set(report["kits"]) != expected_kits
            or report["server"]["release"]["production_approved"] is not False):
        raise ValueError("Not an evaluation")
    verify_pip(files, report)
    verify_ide_sources(files, report)
    for key, content in files.items():
        output = root / key
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("xb") as target:
            target.write(content)
    return files, report


def check_view(browser, root, files, report, width):
    errors = []
    context = browser.new_context(viewport=dict(width=width, height=865), offline=True)
    context.on("request", lambda req: errors.append("external request")
               if not req.url.startswith(root.as_uri() + "/") else None)
    page = context.new_page()
    page.on("pageerror", lambda _: errors.append("page error"))
    page.goto((root / "index.html").as_uri())
    assert page.title().endswith(report["release"])
    page.locator("#files summary").click()
    for name, pin in report["kits"].items():
        term = page.locator("#files").get_by_text(name, exact=True)
        expect(term).to_be_visible()
        expect(term.locator("+ dd code")).to_have_text(pin)
    rows = json.loads(page.locator("#data").text_content())
    links = {path for row in rows for _, path in row["links"]}
    links.update(page.locator("#files a").evaluate_all("links => links.map(a=>a.getAttribute('href'))"))
    assert links == files.keys() - {"index.html"}
    assert len(rows) == 2892
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    expect(page.locator("#results tr")).to_have_count(15)
    page.click("#next")
    expect(page.locator("#page")).to_have_text("2 / 193")
    extended = report["release"] == "R9.5"
    if extended:
        expect(page.locator(".stats")).to_contain_text("454개")
        expect(page.locator(".stats")).to_contain_text("461개")
        for name in ("sha256", "ubuntu_sha256"):
            expect(page.locator("#files")).to_contain_text(report["ide"]["sources"][name])
        page.locator("#group").select_option(label="Linux IDE")
        page.locator("#status").select_option(label="별도 원문 후보")
        page.locator("#query").fill("@vscode/l10n")
        expect(page.locator("#count")).to_have_text("5건")
        expect(page.locator("#results tr").first).to_contain_text("커밋 확인")
        with page.expect_popup() as opened:
            page.locator("#results a").first.click()
        tab = opened.value
        tab.wait_for_load_state()
        assert Path(tab.url).stem == "c2cfccb812fe482101a8f04597dfc5a9991a6b2748266c47ac91b6a5aae15383"
        assert len(tab.locator("body").text_content()) > 500
        tab.close()
    for os_name, amount in [("Mac IDE", 4 if extended else 154), ("Linux IDE", 4 if extended else 155),
                            ("pip", 36), ("서버 웹", 98)]:
        page.locator(f'[data-choice="{os_name}"]').click()
        expect(page.locator("#count")).to_have_text(f"{amount}건")
        expect(page.locator("#query")).to_be_focused()
        if os_name == "pip" and report["release"] != "R8.9":
            source = report["graders"]["pip_source"]
            expect(page.locator("#files")).to_contain_text(source["sha256"])
            expect(page.locator("#status")).to_have_value(PIP_STATUS)
            table = json.loads(files[source["review_path"]])
            vendors = {(v["name"], v["version"]): ["notices/pip-source/" + n["path"] for n in v["notices"]]
                       for v in table["vendors"]}
            for group in ("채점기 arm64", "채점기 amd64"):
                actual = [r for r in rows if r["group"] == group and r["status"] == PIP_STATUS]
                assert len(actual) == len(vendors)
                assert {(r["name"], r["version"]): [path for _, path in r["links"]] for r in actual} == vendors
            page.locator("#query").fill("packaging 24.2")
            expect(page.locator("#count")).to_have_text("2건")
            expect(page.locator("#results a")).to_have_count(6)
            with page.expect_popup() as opened:
                page.locator("#results a").first.click()
            tab = opened.value
            tab.wait_for_load_state()
            assert tab.url == (root / "notices/pip-source/notices/packaging/LICENSE.txt").as_uri()
            assert len(tab.locator("body").text_content()) > 100
            tab.close()
    page.click("#reset")
    page.locator("#group").select_option(label="Mac IDE")
    page.locator("#status").select_option(label="선언 확인")
    page.locator("#query").fill("Code-OSS 1.143")
    expect(page.locator("#results tr")).to_have_count(1)
    with page.expect_popup() as opened:
        page.locator("#results a").first.click()
    tab = opened.value
    tab.wait_for_load_state()
    assert tab.url.startswith((root / "notices/ides/text").as_uri() + "/")
    assert len(tab.locator("body").text_content()) > 500
    tab.close()
    page.locator("#query").fill("no.such.component")
    expect(page.locator("#empty")).to_be_visible()
    page.click("#reset")
    for location, query, count in [("교수자 키트", "openpyxl", 1), ("채점기 amd64", "pip/_vendor", 18),
                                   ("서버 웹", "next 16.4.6", 10)]:
        page.locator("#group").select_option(label=location)
        page.locator("#query").fill(query)
        expect(page.locator("#count")).to_have_text(f"{count}건")
    if report["mac"]["signature"] == "adhoc":
        expect(page.get_by_text("임시 서명", exact=False)).to_be_visible()
    context.close()
    assert not errors


def main():
    if not __debug__:
        raise RuntimeError("Run without Python optimization")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", choices=tuple(RELEASES), default="R8.9")
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    widths = [320, 360, 768, 1300] if args.release == "R9.5" else [360, 768, 1300]
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        files, report = verify_files(args.archive, args.sha256, root, release=args.release)
        with sync_playwright() as engine, engine.chromium.launch(channel="chrome") as browser:
            for width in widths:
                check_view(browser, root, files, report, width)
    print(json.dumps(dict(ok=True, offline=True, widths=widths, files=len(files), sha256=args.sha256, release=args.release)))


if __name__ == "__main__":
    main()
