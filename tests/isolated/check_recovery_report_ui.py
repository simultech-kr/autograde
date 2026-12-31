"""Inspect synthetic CLI restore reports offline, including the no-script print layout."""
import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


CASES = {
    "matched": "최신 사본과 이력 대조 통과",
    "missing": "복원 중단",
    "changed": "복원 중단",
    "public": "복원 중단",
    "digest": "복원 중단",
    "partial": "최신 제출 이력 확인 필요",
}
IDE_CASES = {
    "current": "최신 사본과 이력 대조 통과",
    "lost": "복원 중단",
    "revoked": "복원 중단",
    "uncompared": "최신 제출 이력 확인 필요",
}
WIDTHS = (320, 375, 640, 710, 711, 768, 1366)


def samples(root, cases=CASES):
    for name, title in cases.items():
        # pytest's "current" symlinks are aliases. Read each generated file once.
        options = sorted(f for f in root.glob(f"test_*/{name}.html") if not f.parent.is_symlink())
        assert options, name
        for path in options:
            yield name, title, path


def run(root, output, *, ide=False):
    cases = IDE_CASES if ide else CASES
    failures, visited = [], []
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        context = browser.new_context(java_script_enabled=False, offline=True)
        page = context.new_page()
        page.on("request", lambda req: failures.append("unexpected request") if
                not req.url.startswith("file:") else None)
        page.on("pageerror", lambda _: failures.append("page error"))
        for name, heading, path in samples(root, cases):
            page.goto(path.as_uri())
            assert heading in page.locator("h1").inner_text()
            assert not page.locator("script,form,iframe,a[href],img").count()
            compared = name not in ("digest", "partial", "lost", "revoked", "uncompared")
            if ide:
                text = page.locator("body").inner_text()
                if name in ("current", "uncompared"):
                    assert "검증한 버전 2건" in text and "등록 VSIX 1건 중 배포 승인 0건" in text
                    assert text.count("대조 미확인" if name == "uncompared" else "이력 대조 통과") >= 2
                else:
                    assert ("checkpoint_history_mismatch" if name == "lost" else "extension_history_mismatch") in text
                    assert "대조 통과" not in text
            assert page.locator("main section").count() == (3 if compared else 0)
            if name == "missing":
                assert page.locator("dd").all_text_contents() == ["2건", "1건", "1건", "0건", "0건"] * 2 + [
                    "2건", "0건", "2건", "0건", "0건"]
            if name == "public":
                assert page.locator(".difference dd").all_text_contents() == ["1건"]
            assert not any(x in page.locator("body").inner_text() for x in
                           ("990001", "bsub_", "private marker", "come2201", "AK1-", str(root)))
            for theme in ("light", "dark"):
                page.emulate_media(media="screen", color_scheme=theme)
                for width in WIDTHS:
                    page.set_viewport_size(dict(width=width, height=890))
                    assert page.evaluate("""() => {
                      let aligns = (a,b) => Math.abs(a - b) < 1;
                      let el = [...document.querySelectorAll('body,header,main,footer,h1,h2,h3,p,section,dl,dt,dd')];
                      if (el.some(n => n.scrollWidth > n.clientWidth+1)) return false;
                      const cards = [...document.querySelectorAll("section")];
                      return cards.every(c => [...c.querySelectorAll('dt,dd')].every((n,i) =>
                        aligns(n.getBoundingClientRect().left,
                               cards[0].querySelectorAll('dt,dd')[i].getBoundingClientRect().left)));
                    }"""), (name, width, theme)
                    capture = (name, width, theme) in {
                        ("missing", 375, "dark"), ("missing", 1366, "light"),
                        ("current", 1366, "light"), ("revoked", 375, "dark"), ("lost", 375, "light"),
                    }
                    if capture:
                        height = page.evaluate("Math.ceil(document.querySelector('main').getBoundingClientRect().height)")
                        page.set_viewport_size(dict(width=width, height=height + 2))
                        assert page.evaluate("document.querySelector('footer').getBoundingClientRect().bottom <= innerHeight")
                        label = name if ide else "comparison"
                        page.screenshot(path=output/f"{label}-{width}.png", animations="disabled")
            page.emulate_media(media="print", color_scheme="light")
            assert page.locator("main section:visible").count() == (3 if compared else 0)
            assert page.locator("footer").is_visible()
            visited.append(name)
        version = browser.version
        context.close()
    assert not failures and set(visited) == set(cases)
    result = dict(synthetic=True, offline=True, javascript=False, chrome=version, cases=visited,
                  widths=list(WIDTHS), themes=["light", "dark"], print_layout=True,
                  compared_alignment=True, external_requests=0)
    (output/"checks.json").write_text(json.dumps(result, indent=2)+"\n")
    print(json.dumps(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", type=Path, help="fresh --basetemp for test_recovery_report.py")
    parser.add_argument("output", type=Path, help="new folder")
    parser.add_argument("--ide", action="store_true", help="use test_restore_learning_checkpoints.py reports")
    args = parser.parse_args()
    run(args.samples.resolve(strict=True), args.output, ide=args.ide)
