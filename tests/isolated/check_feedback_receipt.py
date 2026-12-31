"""Check the offline receipt screen against the selected Python classroom handoff.

Use a SHA256SUMS digest from an independent source and an unsigned verification
directory. The disposable test signer is deleted before Chrome starts. Nothing
from the supplied classroom, student, or installation packages is executed.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]
try:
    from scripts import feedback_receipt_manifest as delivery, feedback_receipt_view as view
    from scripts.build_delivery_signature import _terminal
    from scripts.delivery_signature.verify import _regular
    from scripts.prepare_offline_classroom import Stop, local
    from check_portal_delivery_signature import _cli, _sign_for_test
finally:
    del sys.path[:2]

STUDENT = "Autograde-Student-Bicycle.zip"
ROLES = ("instructor", "student", "institution")
SIZES = ((1366, 880), (1280, 720), (768, 880), (375, 812), (320, 760))


def _archives(release):
    workshop = ("workshop.html" if release == delivery.GUIDED
                else f"Autograde-Python-Feedback-Workshop-{release}.html")
    return (workshop, f"Autograde-Python-Demo-{release}-Instructor-Only.zip",
            f"Autograde-Python-Institution-{release}.zip")


def _verified(root: Path, pin: str, artifacts: Path, release: str):
    if not __debug__:
        raise ValueError("검사 중에는 Python 최적화 옵션을 끄세요.")
    names = {"VERIFY.html", "Autograde-Verify.pyz", "delivery.json", "README.md"}
    if not re.fullmatch("[a-f0-9]{64}", pin):
        raise ValueError("별도로 받은 SHA256SUMS의 SHA-256 검증값을 입력하세요.")
    sums = local(root / "SHA256SUMS", 4096)
    if sha256(sums).hexdigest() != pin:
        raise ValueError("검증 도구의 SHA256SUMS가 기준값과 다릅니다.")
    if {p.name for p in root.iterdir()} != names | {"SHA256SUMS"}:
        raise ValueError("서명 전 검증 도구의 원본 폴더를 지정하세요.")
    blobs = {name: local(root / name, 4 << 20) for name in names}
    expected = "".join(f"{sha256(blobs[name]).hexdigest()}  {name}\n" for name in sorted(names))
    if sums != expected.encode("ascii"):
        raise ValueError("검증 도구의 구성 파일이 SHA256SUMS와 다릅니다.")
    manifest = blobs["delivery.json"]
    if manifest != delivery.pinned_manifest(release) or manifest != delivery.manifest(artifacts, release):
        raise ValueError("선택한 수업 자료 또는 배포 목록이 검토한 원본과 다릅니다.")
    if (blobs["VERIFY.html"] != view.render(manifest, release)
            or blobs["Autograde-Verify.pyz"] != _terminal(manifest, False)):
        raise ValueError("현재 저장소와 검증 도구가 일치하지 않습니다.")
    return blobs


def _state(page, state, title=None):
    get = page.locator
    expect(get("#result")).to_have_attribute("data-state", state, timeout=30_000)
    if title:
        expect(get("#headline")).to_contain_text(title)
    if state in {"idle", "failure"}:
        expect(get("#receipt")).to_be_hidden()
        expect(get("#hash")).to_be_empty()
        expect(get("#checked")).to_be_empty()


def _choose(page, entry, path, role=None):
    get = page.locator
    audience = role or entry["audience"]
    get("#audience").select_option(audience)
    get("#artifact").set_input_files(path)
    _state(page, "idle")


def _match(page, entry, *, signed):
    get = page.locator
    get("#verify").click()
    _state(page, "success" if signed else "unsigned", "배포자 서명" if signed else "배포자 미확인")
    expect(get("#who")).to_have_attribute("data-status", "pass")
    expect(get("#trust")).to_have_attribute("data-status", "pass" if signed else "off")
    expect(get("#content")).to_have_attribute("data-status", "pass")
    expect(get("#receipt")).to_be_visible()
    if entry["release"] == delivery.GUIDED:
        expect(get("#receipt .hint")).to_have_text("파일의 SHA-256")
    expect(get("#hash")).to_have_text(entry["sha256"])
    expect(get("#checked")).to_contain_text(entry["name"])


def _reject(page, reason, *, signed):
    page.locator("#verify").click()
    _state(page, "failure", reason)
    assert page.locator("#signed").is_checked() == signed, "검증 방법이 자동으로 바뀌었습니다."


def _reset(page):
    get = page.locator
    get("#reset").click()
    _state(page, "idle")
    expect(get("#audience")).to_have_value("instructor")
    expect(get("#signed")).not_to_be_checked()
    expect(get("#trust")).to_have_attribute("data-status", "off")
    for selector in ("#who", "#content"):
        expect(get(selector)).to_have_attribute("data-status", "idle")
    for selector in ("#artifact", "#signature", "#fingerprint"):
        expect(get(selector)).to_have_value("")


def _layouts(page, screenshots, screen, *, save=True):
    """Capture only unsigned checks. Never put proof material in screenshots."""
    button = page.locator("#verify")
    colors = set()
    for theme in ("light", "dark"):
        page.emulate_media(color_scheme=theme)
        colors.add(page.evaluate("getComputedStyle(document.body).backgroundColor"))
        for width, height in SIZES:
            page.set_viewport_size({"width": width, "height": height})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (screen, theme, width)
            assert button.evaluate("b => b.getBoundingClientRect().height >= 44"), screen
            if save and (theme, width) in (("light", 1366), ("dark", 375)):
                assert page.locator("#fingerprint").input_value() == ""
                assert page.locator("#signature").input_value() == ""
                # Use one viewport to avoid repeated lower tiles in Chrome full-page captures.
                height = page.evaluate("document.documentElement.scrollHeight")
                page.set_viewport_size({"width": width, "height": height})
                page.evaluate("window.scrollTo(0, 0)")
                assert page.evaluate("document.documentElement.scrollHeight <= innerHeight")
                page.screenshot(path=screenshots / f"{screen}-{width}.png")
    assert len(colors) == 2, "화면 테마가 바뀌지 않았습니다."
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 1366, "height": 880})
    return len(colors) * len(SIZES)


def _exercise(page, paths, entries, work, fingerprint, screens, release):
    workshop, demo, server = _archives(release)
    get = page.locator
    expect(get(".version")).to_contain_text(release)
    _reset(page)
    _reject(page, "파일을 선택하세요", signed=False)
    expect(get("#proof")).to_be_hidden()
    get("#inventory-label").click()
    for role in ROLES:
        get("#audience").select_option(role)
        inventory = get("#inventory")
        expect(inventory).to_be_visible()
        count = sum(r["audience"] == role for r in entries.values())
        expect(inventory.locator("li")).to_have_count(count)
        expect(inventory.locator("li > span")).to_have_count(count)
        assert all(label.strip() for label in inventory.locator("li > span").all_text_contents())
        for name, row in entries.items():
            assert (name in inventory.inner_text()) == (role == row["audience"]), (role, name)

    # All artifacts are read in the browser, including every large archive.
    layouts = 0
    for name, entry in entries.items():
        _choose(page, entry, paths[name])
        _match(page, entry, signed=False)
        if name in (workshop, STUDENT, server):
            layouts += _layouts(page, screens, entry["audience"])
    get("#inventory-label").click()
    _choose(page, entries[demo], paths[demo], "student")
    _reject(page, "수령 대상", signed=False)
    layouts += _layouts(page, screens, "wrong-audience")
    # Renaming a private demo to the public handout's name must not make it eligible.
    renamed = work / STUDENT
    with _regular(paths[demo]) as (source, _), renamed.open("xb") as stream:
        shutil.copyfileobj(source, stream)
    _choose(page, entries[STUDENT], renamed)
    _reject(page, "파일 내용", signed=False)
    renamed = renamed.rename(work / "Changed-name.zip")
    _choose(page, entries[STUDENT], renamed)
    _reject(page, "목록에 없는 파일명", signed=False)

    # Corrupt only the final byte of a same-length copy of each chunked archive.
    # The publisher's original is never opened for writing.
    damaged = {}
    for name, entry in entries.items():
        if "chunks" not in entry:
            continue
        altered = work / name
        with _regular(paths[name]) as (source, size), altered.open("x+b") as stream:
            assert size == entry["size"] and size > 32 << 20
            shutil.copyfileobj(source, stream)
            stream.seek(-1, 2)
            byte = stream.read(1)
            stream.seek(-1, 2)
            stream.write(bytes([byte[0] ^ 1]))
        damaged[name] = altered
        _choose(page, entry, altered)
        _reject(page, "파일 내용", signed=False)
        expect(get("#content")).to_have_attribute("data-status", "fail")

    _choose(page, entries[STUDENT], paths[STUDENT])
    _match(page, entries[STUDENT], signed=False)
    get("#signed").check()
    _state(page, "idle")
    expect(get("#proof")).to_be_visible()
    _reject(page, "서명 파일", signed=True)
    layouts += _layouts(page, screens, "proof-needed")
    proof = work / "evaluation.sig"
    get("#signature").set_input_files(proof)
    _state(page, "idle")
    _reject(page, "공개키 지문", signed=True)
    get("#fingerprint").fill(fingerprint)
    _match(page, entries[STUDENT], signed=True)
    layouts += _layouts(page, screens, "verified", save=False)

    wrong = "SHA256:" + ("A" if fingerprint[7] != "A" else "B") + fingerprint[8:]
    get("#fingerprint").fill(wrong)
    _state(page, "idle")
    _reject(page, "공개키 지문", signed=True)
    get("#fingerprint").fill(fingerprint)
    for fixture, reason in (("practice.sig", "서명 용도"), ("other.sig", "서명")):
        get("#signature").set_input_files(work / fixture)
        _state(page, "idle")
        _reject(page, reason, signed=True)
    get("#signature").set_input_files(proof)
    _match(page, entries[STUDENT], signed=True)
    get("#audience").select_option("instructor")
    _state(page, "idle")
    _reject(page, "수령 대상", signed=True)
    for name, altered in damaged.items():
        _choose(page, entries[name], altered)
        _reject(page, "파일 내용", signed=True)
        expect(get("#trust")).to_have_attribute("data-status", "pass")
        expect(get("#content")).to_have_attribute("data-status", "fail")
        _cli(work, (entries[name]["audience"], altered, fingerprint, proof, "content"))
    for name in (demo, workshop, server):
        _choose(page, entries[name], paths[name])
        _match(page, entries[name], signed=True)
    get("#signed").uncheck()
    _state(page, "idle")
    for field in ("#signature", "#fingerprint"):
        expect(get(field)).to_have_value("")

    # Invalidate the large file check while it is reading. Do not replace the
    # file reader, crypto methods or verifier with fakes.
    assert page.evaluate("""() => {
        const state = document.querySelector("#result");
        document.querySelector("#verify").click();
        const started = state.dataset.state === "working";
        document.querySelector("#reset").click();
        return started;
    }""")
    _state(page, "idle")
    _choose(page, entries[STUDENT], paths[STUDENT])
    _match(page, entries[STUDENT], signed=False)
    _reset(page)
    _state(page, "idle")
    assert page.evaluate("() => !localStorage.length && !sessionStorage.length")
    assert not page.context.cookies()
    return layouts


def run(root: Path, sha256sums: str, artifacts: Path, screens: Path, release=delivery.RELEASE):
    blobs = _verified(root, sha256sums, artifacts, release)
    workshop, demo, server = _archives(release)
    raw = blobs["delivery.json"]
    entries = {row["name"]: row for row in json.loads(raw)["artifacts"]}
    paths = {name: artifacts / path for name, path in delivery.paths(release).items()}
    assert entries.keys() == paths.keys() and len(entries) == 11
    assert all(row["release"] == release for row in entries.values())
    assert {n for n, row in entries.items() if row["audience"] == "student"} == {STUDENT}
    assert all(entries[n]["audience"] == "instructor" for n in (workshop, demo))
    assert entries[server]["audience"] == "institution"
    chunks = {name: len(row["chunks"]) for name, row in entries.items() if "chunks" in row}
    assert set(chunks) == ({demo, server} if release == delivery.GUIDED else {server})
    assert all(count == (entries[name]["size"] + (8 << 20) - 1) // (8 << 20) for name, count in chunks.items())
    if screens.absolute() != screens.resolve() or screens.resolve().is_relative_to(root.resolve()):
        raise ValueError("검증 폴더 밖의 연결 경로가 아닌 새 캡처 폴더를 지정하세요.")
    screens.mkdir(parents=True, exist_ok=False, mode=0o700)

    faults = []
    with TemporaryDirectory(prefix="feedback-receipt-") as tmp:
        work = Path(tmp).resolve()
        fingerprint = _sign_for_test(work, raw)
        (work / "Autograde-Verify.pyz").write_bytes(blobs["Autograde-Verify.pyz"])
        _cli(work, ("student", paths[STUDENT], fingerprint, work / "evaluation.sig", None))
        checked_page = work / "VERIFY.html"
        checked_page.write_bytes(blobs["VERIFY.html"])
        url = checked_page.as_uri()
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
            with chrome.new_context(offline=True, locale="ko-KR", service_workers="block",
                                    accept_downloads=False, viewport={"width": 1366, "height": 880}) as ctx:
                ctx.on("request", lambda req: faults.append("external request") if req.url != url else None)
                tab = ctx.new_page()
                tab.on("pageerror", lambda _: faults.append("script error"))
                tab.on("websocket", lambda _: faults.append("websocket"))
                tab.on("popup", lambda _: faults.append("popup"))
                tab.on("download", lambda _: faults.append("download"))
                tab.set_default_timeout(7000)
                tab.goto(url)
                assert not tab.evaluate("navigator.onLine")
                layouts = _exercise(tab, paths, entries, work, fingerprint, screens, release)
                assert not faults, faults
                version = chrome.version
    assert not work.exists()
    return {
        "passed": True, "offline": True, "chrome": version, "release": release,
        "verified_chunks": chunks, "last_chunk_corruptions_rejected": len(chunks),
        "sha256sums": sha256sums, "production_approved": False,
        "publisher_verified": False, "disposable_key_only": True,
        "artifacts": len(entries), "verified_roles": list(ROLES), "layouts": layouts,
        "rejected": ["empty", "wrong-audience", "private-renamed-as-student", "unknown-name",
                     "changed-last-chunk", "missing-signature", "missing-fingerprint",
                     "wrong-fingerprint", "practice-signature", "other-manifest"],
        "stale_result_cleared": True,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", choices=(delivery.RELEASE, delivery.GUIDED), default=delivery.RELEASE)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--sha256sums", required=True)
    parser.add_argument("--artifacts", required=True, type=Path)
    parser.add_argument("--screenshots", required=True, type=Path)
    args = parser.parse_args()
    try:
        report = run(args.root, args.sha256sums, args.artifacts, args.screenshots, args.release)
    except (OSError, ValueError, Stop) as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False))
