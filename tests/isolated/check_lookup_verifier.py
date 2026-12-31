"""Exercise the delivered verifier with local ZIPs, an ephemeral test signer and offline Chrome."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_classroom55_receipt_cli import sign
from check_lookup_cli import exercise
from scripts import build_lookup_verifier as build
from scripts.institution_receiving import receive
from scripts.maintenance import qa_run
from scripts.maintenance.lab_regression62 import _bytes
from scripts.qa_files import _cli_path, _read, _require

WIDTHS = [320, 375, 768, 1024, 1366]
THEMES = ["light", "dark"]


def fit(page):
    _require(page.evaluate("""() => !navigator.onLine &&
      document.documentElement.scrollWidth <= innerWidth &&
      Array.from(document.querySelectorAll('select,input,button,nav a,li a')).every(el => {
        if (!el.getClientRects().length) return true;
        const box = el.getBoundingClientRect();
        return box.height >= 44 && box.left >= 0 && box.right <= innerWidth;
      })"""), "화면 폭·조작 영역 또는 오프라인 상태를 확인하세요.")


def submit(page, state):
    page.locator("#verify").click()
    expect(page.locator("#result")).to_have_attribute("data-state", state, timeout=15000)
    expect(page.locator("#status")).to_be_in_viewport()
    fit(page)


def profile(page, edition, target):
    page.locator("#edition").select_option(edition)
    page.locator("#target").select_option(target)
    hint = page.locator("#zip-previous-hint")
    expect(hint).to_contain_text(build.classroom.filename(target, edition))
    expect(hint).to_contain_text(f"Autograde-Compact-{edition}-{target}.zip")


def desktop(page, assets, previous, work, pin):
    update = page.locator("#zip-update")
    proof = page.locator("#signature")
    finger = page.locator("#fingerprint")
    mode = page.locator("#mode")

    submit(page, "failed")
    expect(page.locator("#rows li")).to_have_attribute("data-state", "missing")
    page.locator("#rows a").click()
    expect(update).to_be_focused()
    update.set_input_files(assets["replacement"])
    submit(page, "failed")
    expect(page.locator("#rows li")).to_have_attribute("data-state", "wrong")
    update.set_input_files(assets["update"])
    submit(page, "unsigned")
    expect(page.locator("#next-action")).to_contain_text("압축을 풀지 마세요")
    finger.fill(pin)
    submit(page, "failed")
    finger.fill("")
    submit(page, "failed")
    expect(page.locator("#signature-mode")).to_have_text("서명 확인 필요")
    proof.set_input_files(work / "delivery.json.sig")
    finger.fill("SHA256:" + ("B" if pin[7] == "A" else "A") + pin[8:])
    submit(page, "failed")
    expect(page.locator("#status")).to_have_text("서명 확인 실패")
    finger.fill(pin)
    submit(page, "signed")
    expect(page.locator("#next-action")).to_contain_text("갱신 ZIP")
    # A genuine signature for the wrong release must not be accepted.
    proof.set_input_files({"name": "delivery.json.sig", "mimeType": "text/plain", "buffer": _read(work / "other.sig", 4096)})
    submit(page, "failed")
    expect(page.locator("#status")).to_have_text("서명 확인 실패")
    proof.set_input_files(work / "delivery.json.sig")
    mode.select_option("replacement")
    page.locator("#verify").click()
    expect(page.locator("#edition")).to_be_focused()
    profile(page, "standard", "ubuntu-amd64")
    page.locator("#zip-replacement").set_input_files(assets["replacement"])
    old = page.locator("#zip-previous")
    old.set_input_files(previous)
    submit(page, "signed")
    expect(page.locator("#next-action")).to_contain_text("교체 ZIP")
    # Trigger a reset during asynchronous hashing, then ensure no stale success.
    page.evaluate("""() => {document.querySelector('#verify').click(); document.querySelector('#reset').click();}""")
    expect(page.locator("#zip-update")).to_have_value("")
    expect(finger).to_have_value("")
    expect(proof).to_have_value("")
    expect(mode).to_have_value("update")
    expect(page.locator("#profile")).to_be_hidden()
    page.wait_for_function("() => document.querySelector('#result').dataset.state === 'idle'")
    page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    expect(page.locator("#result")).to_have_attribute("data-state", "idle")
    # A single bad file must not clear any other selection.
    mode.select_option("continuity")
    profile(page, "standard", "ubuntu-amd64")
    old.set_input_files(previous)
    update.set_input_files(assets["update"])
    page.locator("#zip-replacement").set_input_files(assets["replacement"])
    bad = page.locator("#zip-continuity")
    name = assets["continuity"].name
    original = _read(assets["continuity"], 512 << 10)
    for state, sample in [("size", original[:-1]), ("mismatch", original[:-1] + bytes([original[-1] ^ 1]))]:
        bad.set_input_files({"name": name, "mimeType": "application/zip", "buffer": sample})
        submit(page, "failed")
        expect(page.locator(f'#rows li[data-state="{state}"]')).to_have_count(1)
        expect(page.locator('#rows li[data-state="match"]')).to_have_count(3)
    bad.set_input_files(assets["continuity"])
    submit(page, "unsigned")
    expect(page.locator('#rows li[data-state="match"]')).to_have_count(4)
    page.locator("#edition").select_option("google")
    expect(old).to_have_value("")
    expect(page.locator("#result")).to_have_attribute("data-state", "idle")
    old.set_input_files(previous)
    submit(page, "failed")
    expect(page.locator('#rows li[data-state="wrong"]')).to_have_count(1)
    proof.set_input_files(work / "delivery.json.sig")
    finger.fill(pin)
    return dict(wrong_signature=True, missing_proof=True, no_unsigned_fallback=True, wrong_fingerprint=True,
                wrong_name=True, missing_file=True, same_size_change=True, truncated=True,
                profile_invalidates_selection=True, reset_during_read=True, repair_single_file=True)


def compact_trials(page, media, work, tool, checked):
    # Keep the .62 Compact for just one combination at a time.
    records = {}
    for edition in build.classroom.EDITIONS:
        for target in build.classroom.TARGETS:
            key = f"{edition}-{target}"
            name = f"Autograde-Compact-{key}.zip"
            with qa_run.attempt(work / key, media) as (folder, report):
                receive._write(folder / name, build.classroom.server_files(media, target, edition)[name])
                profile(page, edition, target)
                page.locator("#zip-previous").set_input_files(folder / name)
                submit(page, "signed")
                expect(page.locator("#next-action")).to_contain_text("CHECKLIST.html")
                expect(page.locator('#rows li[data-state="match"]')).to_have_count(4)
                page.locator("#zip-previous").set_input_files([])
                expect(page.locator("#result")).to_have_attribute("data-state", "idle")
                _require(build.build(media, tool, check=True) == checked, "검증기나 원본이 변경됐습니다.")
                report.update(passed=True, production_approved=False, temporary_file_bytes=_bytes(folder))
            row = json.loads(_read(work / key / "summary.json", 4096))
            _require(row == dict(report, scratch_removed=True), "설치 사본 정리를 확인하세요.")
            records[key] = row["temporary_file_bytes"]
    return records


def screens(media, tool, work, output, pin, checked):
    assets = {k: media / Path(v).stem / v for k, v in build.recipient.ARCHIVES.items()}
    previous = media / build.classroom.BASENAME / build.classroom.filename("ubuntu-amd64", "standard")
    url = (tool / "VERIFY.html").as_uri()
    images, errors, outside = {}, [], []
    with sync_playwright() as api, api.chromium.launch(channel="chrome", headless=True) as browser:
        for width in WIDTHS:
            for theme in THEMES:
                with browser.new_context(offline=True, service_workers="block", locale="ko-KR",
                                         color_scheme=theme, viewport={"width": width, "height": 768}) as context:
                    context.on("request", lambda req: outside.append(True) if req.url.split("#")[0] != url else None)
                    page = context.new_page()
                    page.on("pageerror", lambda _: errors.append("page"))
                    page.on("console", lambda msg: errors.append("console") if msg.type == "error" else None)
                    page.goto(url)
                    expect(page.locator("#verify")).to_be_enabled()
                    fit(page)
                    page.keyboard.press("Tab")
                    expect(page.locator(".skip")).to_be_focused()
                    page.keyboard.press("Enter")
                    expect(page.locator("#main")).to_be_focused()
                    for task, count in [("replacement", 3), ("continuity", 4), ("update", 1)]:
                        page.locator("#mode").select_option(task)
                        if task != "update":
                            profile(page, "standard", "ubuntu-amd64")
                        expect(page.locator("#files input")).to_have_count(count)
                        fit(page)
                    page.locator("#reset").click()
                    if (width, theme) == (1366, "light"):
                        outcomes = desktop(page, assets, previous, work, pin)
                        copies = compact_trials(page, media, work, tool, checked)
                        page.locator("#reset").click()
                    page.locator("#zip-update").set_input_files(assets["update"])
                    submit(page, "unsigned")
                    if (width, theme) in [(1366, "light"), (375, "dark")]:
                        name = f"verify-{width}-{theme}.png"
                        page.evaluate("window.scrollTo(0,0)")
                        image = page.screenshot(full_page=True)
                        receive._write(output / name, image)
                        images[name] = sha256(image).hexdigest()
                    page.reload()
                    expect(page.locator("#zip-update")).to_have_value("")
                    expect(page.locator("#result")).to_have_attribute("data-state", "idle")
                    _require(not errors and not outside, "브라우저 오류나 외부 요청이 감지됐습니다.")
        return dict(chrome=browser.version, widths=WIDTHS, themes=THEMES, views=len(WIDTHS)*len(THEMES),
                    errors=0, external_requests=0, offline=True, keyboard=True, images=images, outcomes=outcomes,
                    compact_bytes_removed=copies, signed_profiles=len(copies), signed_replacement=True, signed_update=True)


def run(media, tool, output):
    _require(__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)
             and os.getuid() == os.geteuid() != 0 and not output.is_relative_to(tool),
             "Use a regular account, Python 3.12 -IB and a separate output directory.")
    issued = build.build(media, tool, check=True)
    with qa_run.attempt(output, media) as (work, report):
        # The disposable private key is gone before any verifier runs.
        pin, _ = sign(work, {"delivery.json": build.manifest(), "other": build.base.manifest()})
        with qa_run.attempt(work / "cli", media) as (folder, result):
            for name in ("trial.pub", "delivery.json.sig", "other.sig"):
                receive._write(folder / name, _read(work / name, 4096))
            name = "Autograde-Compact-google-macos-arm64.zip"
            receive._write(folder / name, build.classroom.server_files(media, "macos-arm64", "google")[name])
            receipt = exercise(media, tool, folder, pin)
            _require(build.build(media, tool, check=True) == issued, "CLI 원본이 변경됐습니다.")
            result.update(**receipt, temporary_file_bytes=_bytes(folder))
        cli = json.loads(_read(work / "cli/summary.json", 4096))
        _require(cli == dict(result, scratch_removed=True), "CLI 자료 정리를 확인하세요.")
        chrome = screens(media, tool, work, output, pin, issued)
        _require(build.build(media, tool, check=True) == issued, "시험 중 원본이 변경됐습니다.")
        for name, digest in chrome["images"].items():
            _require(sha256(_read(output / name, 1 << 20)).hexdigest() == digest, "화면 기록 대조가 필요합니다.")
        total = _bytes(work) + cli["temporary_file_bytes"] + sum(chrome["compact_bytes_removed"].values())
        report.update(passed=True, production_approved=False, publisher_verified=False, synthetic_signer=True,
                      cli=cli, browser=chrome, release=build.recipient.VERSION, sha256=issued["sha256"],
                      temporary_file_bytes=total)
    print(output / "summary.json")


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False)
    for option in ("media", "tool", "output"):
        parser.add_argument("--" + option, required=True, type=_cli_path)
    os.umask(0o077)
    run(**vars(parser.parse_args()))
