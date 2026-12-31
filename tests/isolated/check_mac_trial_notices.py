"""Open only the hash-checked installed Mac notice page in an isolated, offline Chrome profile."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import check_mac_trial_sbom as checker
finally:
    sys.path.pop(0)


def digest(data):
    return sha256(data).hexdigest()


def check(root: Path, evidence: Path):
    app = root / "Autograde Python.app"
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", app], check=True)
    summary = checker.verify_installed(root)
    folder = root / "notices"
    source = folder / "START.html"
    page_pin = (app / "Contents/Resources/Notices.sha256").read_bytes()
    assert source.resolve() == source and digest(source.read_bytes()).encode() == page_pin
    actual = (folder / "components.json").read_bytes()
    index = json.loads(actual)
    assert summary["catalog_sha256"] == digest(actual) and summary["release"] == index["release"]
    integrated = index["release"] in checker.integrated_pins()
    assert integrated or index["release"] in ("10.41.13", "10.41.14")
    current = index["release"] != "10.41.13"
    rows = index["components"]
    assert len(rows) == 446 and len(index["notices"]) == 529
    sbom_path = folder / "Autograde-Python.cdx.json"
    assert sbom_path.resolve() == sbom_path
    inventory = sbom_path.read_bytes()
    assert summary["sbom_sha256"] == digest(inventory)
    sbom = json.loads(inventory)
    assert sbom["bomFormat"] == "CycloneDX" and sbom["metadata"]["component"]["version"] == index["release"]
    assert any(item["aggregate"] == "incomplete" for item in sbom["compositions"])
    assert len(sbom["components"]) == 428 and len(rows) - len(sbom["components"]) == 18
    assert index["evaluation_only"] and not index["production_approved"]
    assert not (folder / "wheels/pip-24.2").exists()
    evidence.mkdir(mode=0o700)
    traffic, errors = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True, args=[
            "--disable-background-networking", "--disable-component-update", "--disable-sync",
            "--password-store=basic", "--use-mock-keychain"])
        context = browser.new_context(offline=True, service_workers="block", accept_downloads=True)
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("request", lambda req: traffic.append(req.url))
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.goto(source.as_uri())
        find = page.locator
        assert find("#list button").count() == len(rows)
        assert find("#name").inner_text() == "CPython" and find("#version").inner_text() == "3.12.16"
        assert find("#doc option").count() == 24 and find("#doc").input_value().endswith("/LICENSE.cpython.txt")
        # All file:// contents and all recorded hashes must agree with the on-disk package.
        assert page.evaluate("index") == index
        assert page.evaluate("sbom") == sbom
        assert "고지 항목 446개" in find("#summary").inner_text()
        assert f"CycloneDX {sbom['specVersion']} JSON" in find("#inventory").inner_text()
        assert "구성요소 428개" in find("#inventory").inner_text()
        assert "18건" in find("#excluded").inner_text() and "하위 의존성" in find("#coverage").inner_text()
        texts = page.evaluate("texts")
        assert texts.keys() == index["notices"].keys()
        for name, data in texts.items():
            path = folder / name
            assert path.resolve().is_relative_to(folder) and path.is_file()
            assert data.encode() == path.read_bytes() and digest(data.encode()) == index["notices"][name]
        for width, scheme, image in [(1366, "light", "desktop"), (768, "light", "tablet"),
                                      (375, "dark", "mobile"), (320, "dark", "small")]:
            page.set_viewport_size({"width": width, "height": 880})
            page.emulate_media(color_scheme=scheme)
            assert page.evaluate("document.documentElement.scrollWidth") == width
            assert page.evaluate("document.documentElement.scrollHeight") < 1900
            for control in ("#export", "#sbom", "#issues", "#basis"):
                box = find(control).bounding_box()
                assert box and box["x"] >= 0 and box["x"] + box["width"] <= width and box["height"] >= 44
            page.screenshot(path=evidence / (image + ".png"), full_page=True)
        page.set_viewport_size({"width": 1160, "height": 820})
        find("#list button").first.press("ArrowDown")
        assert find("#name").inner_text() == "NGINX"
        find("#list button[aria-current]").press("End")
        assert find("#name").inner_text() == rows[-1]["name"]
        find("#list button[aria-current]").press("Home")
        find("#doc").select_option(index=0)
        assert find("#body").text_content() == texts[find("#doc").input_value()]
        with page.expect_download() as text:
            find("#save").click()
        assert text.value.path().read_bytes() == (folder / find("#doc").input_value()).read_bytes()
        find("#query").fill("NODE.JS 26.15.0")
        assert find("#name").inner_text() == "Node.js" and find("#list button").count() == 1
        find("#origin summary").click()
        assert "playwright/driver/node" in find("#source").inner_text()
        find("#proof summary").click()
        assert digest(find("#body").text_content().encode()) == find("#sha").inner_text()
        find("#group").select_option("browser")
        assert find("#empty").is_visible() and not find("#body").text_content()
        find("#query").fill("playwright")
        assert find("#list button").count() == 2
        find("#list button").last.click()
        assert find("#name").inner_text() == "playwright-core"
        find("#reset").click()
        find("#review").click()
        assert find("#list button").count() == 3 and find("#missing").is_visible()
        assert not find("#save").is_visible() and not find("#body").text_content()
        find("#group").select_option("next")
        assert find("#list button").count() == 2
        page.screenshot(path=evidence / "review.png", full_page=True)
        find("#partial").click()
        assert find("#review").get_attribute("aria-pressed") == "false"
        assert find("#list button").count() == 2 and find("#save").inner_text() == "선언 저장"
        assert "선언" in find("#scope").inner_text()
        find("#references summary").click()
        assert find("#sources li").count() >= 4 and not find("#sources a").count()
        page.screenshot(path=evidence / "declarations.png", full_page=True)
        find("#reset").click()
        assert find("#partial").get_attribute("aria-pressed") == "false"
        find("#query").fill("codicon")
        assert find("#doc option").count() == 2 and find("#version").inner_text() == "1.11"
        assert "name ID 5" in find("#note").inner_text()
        assert find("#body").inner_text().startswith("MIT License")
        find("#doc").select_option(label="codicon-attribution.txt")
        assert find("#body").inner_text().startswith("vscode-codicons")
        find("#references summary").click()
        assert find("#sources li").count() == 4
        for width in (320, 375, 768, 1366):
            page.set_viewport_size({"width": width, "height": 880})
            assert page.evaluate("document.documentElement.scrollWidth") == width
        find("#query").fill("babel-packages")
        assert find("#doc option").count() == 17 and find("#references").get_attribute("open") is None
        find("#doc").select_option(index=16)
        assert find("#body").text_content() == texts[find("#doc").input_value()]
        with page.expect_download() as export:
            find("#export").click()
        assert export.value.path().read_bytes() == actual
        find("#query").fill("cryptography")
        find("#group").select_option("native")
        for name in ("cryptography-rust", "cryptography-crypto"):
            row, = (r for r in rows if r["name"] == name and r["group"] == "native")
            evidence_record = row["evidence"]
            assert evidence_record["scope"] in ("direct", "bundle") and evidence_record["sources"]
            find("#list button").filter(has_text=name).click()
            assert find("#name").inner_text() == name and find("#reader").is_visible()
            assert find("#note").text_content() == evidence_record["note"]
            find("#references summary").click()
            assert find("#sources li").count() == len(evidence_record["sources"])
            for n, ref in enumerate(evidence_record["sources"]):
                entry = find("#sources li").nth(n).text_content()
                assert ref["url"] in entry and ref["sha256"] in entry
        page.screenshot(path=evidence / "native.png", full_page=True)
        # Both downloads cover all groups even when only a handful of matches remain.
        assert 0 < find("#list button").count() < len(sbom["components"])
        with page.expect_download() as saved:
            find("#sbom").click()
        assert saved.value.suggested_filename == f"Autograde-Python-{index['release']}.cdx.json"
        assert saved.value.path().read_bytes() == inventory
        assert find("#name").inner_text() == "cryptography-crypto" and find("#group").input_value() == "native"
        find("#reset").click()
        expected = {
            "10.41.13": dict(unknown=128, reference=120, unresolved=7, reproduced=6, runtime=6, discrepancy=1),
            "10.41.14": dict(unknown=68, reference=60, unresolved=7, reproduced=66, runtime=6, discrepancy=1),
            "10.45.0": dict(unknown=14, reference=7, unresolved=7, reproduced=120, runtime=6, rebuilt=54, notice=5),
        }
        for basis, count in expected["10.45.0" if integrated else index["release"]].items():
            find("#basis").select_option(basis)
            assert find("#list button").count() == count
        if integrated:
            assert "supplement" not in index and "19건" in find("#nextActions").inner_text()
            graph = index["web_evidence"]["graph"]
            assert len(graph["reproduction"]["modules"]) == 54
            assert sum(len(r["files"]) for r in graph["reproduction"]["modules"].values()) == 162
            for key, count in (("unknown", 14), ("notice", 5), ("rebuilt", 54)):
                find("#jump-" + key).click()
                assert find("#list button").count() == count
                assert find("#basis").input_value() == key
            find("#query").fill("@vercel/og/satori")
            assert find("#version").inner_text() == "0.29.0" and "타입 선언" in find("#basisNote").inner_text()
            find("#traceDetails summary").click()
            assert graph["reproduction"]["plugin"]["sha256"] not in find("#traceText").inner_text()
            find("#query").fill("punycode")
            assert find("#version").inner_text() == "2.1.1"
            assert all(v in find("#runtimeWarning").inner_text() for v in ("2.1.0", "2.1.1"))
            details = find("#traceText").text_content()
            assert graph["receipt_sha256"] in details and graph["reproduction"]["plugin"]["sha256"] in details
        else:
            assert find("#version").inner_text() == "버전 미확인"
            assert all(v in find("#basisNote").inner_text() for v in ("2.1.0", "2.1.1"))
        assert find("#name").inner_text() == "punycode"
        page.screenshot(path=evidence / "versions.png", full_page=True)
        find("#traceDetails summary").click()
        assert "punycode.js" in find("#traceText").inner_text() and "2748" in find("#traceText").inner_text()
        for width in (320, 375, 768, 1366):
            page.set_viewport_size({"width": width, "height": 880})
            assert page.evaluate("document.documentElement.scrollWidth") == width
        find("#query").fill("")
        find("#basis").select_option("reference")
        find("#group").select_option("lab")
        assert find("#list button").count() == 2 and find("#traceDetails").get_attribute("open") is None
        find("#query").fill("17.0.4")
        assert find("#name").inner_text() == "LLVM compiler-rt" and find("#version").inner_text() == "버전 미확인"
        find("#reset").click()
        find("#basis").select_option("reproduced")
        if current:
            receipt = index["web_evidence"]["reproduction"]
            assert len(receipt["modules"]) == 60 and sum(len(r["files"]) for r in receipt["modules"].values()) == 174
            find("#query").fill("unistore")
            assert find("#version").inner_text() == "3.4.1" and "선언" in find("#scope").inner_text()
            find("#traceDetails summary").click()
            details = find("#traceText").inner_text()
            assert receipt["plugin"]["sha256"] in details
            for path, sha in receipt["modules"]["unistore"]["files"].items():
                assert path in details and sha in details
        find("#query").fill("scheduler 0.28.0-canary")
        assert find("#list button").count() == 1 and find("#name").inner_text() == "scheduler-builtin"
        with page.expect_download() as pending:
            find("#issues").click()
        assert pending.value.suggested_filename == f"Autograde-review-{index['release']}.json"
        data = pending.value.path().read_bytes()
        review = json.loads(data)
        assert review["catalog_sha256"] == digest(actual) and not review["production_approved"]
        count = 19 if integrated else {"10.41.13": 132, "10.41.14": 73}[index["release"]]
        assert len(review["items"]) == len(set(v["catalog_row"] for v in review["items"])) == count
        assert sum("version_discrepancy" in v["reasons"] for v in review["items"]) == (0 if integrated else 1)
        if current:
            assert [v["reasons"] for v in review["items"] if v["name"] == "unistore"] == [["declaration_only"]]
        assert all(rows[v["catalog_row"] - 1]["source"] == v["source"] for v in review["items"])
        with (evidence / pending.value.suggested_filename).open("xb") as f:
            f.write(data)
        find("#reset").click()
        assert not find("#basis").input_value() and not find("#trace").is_visible()
        assert find("#query").evaluate("e=>e===document.activeElement")
        assert find("#list button").count() == 446
        assert traffic == [source.as_uri()] and not errors
        context.close()
        browser.close()
    report = dict(passed=True, synthetic=True, release=summary["release"], production_approved=False,
                  license_review_complete=False, unknown_versions=summary["unknown_versions"], sha256=page_pin.decode(),
                  catalog_sha256=digest(actual), components=len(rows), notices=len(texts), unlinked=3, declarations=2,
                  sbom_sha256=digest(inventory), sbom_components=len(sbom["components"]),
                  review_sha256=digest(data), review_items=len(review["items"]), versions_verified=True,
                  offline=True, external_requests=0, downloads_verified=True, releases_reviewed=False)
    (evidence / "notices.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Offline Chrome verified documents, origins, byte-exact catalog and SBOM downloads and four layouts.")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled.")
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    check(args.prepared.absolute(), args.evidence)
