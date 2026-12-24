"""Check an extracted R10.18–20 REVIEW.html offline with Chrome. Supply an independent --sha256 pin."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


EVIDENCE = {
    "R10.18": {"verification/results.json", "verification/delivery.json", "verification/seat.json"},
    "R10.19": {"verification/results.json", "verification/delivery.json", "verification/live.json",
               "verification/batch.json"},
    "R10.20": {"verification/results.json", "verification/delivery.json", "verification/live.json",
               "verification/batch.json"},
}
STATIC = {"report.json", "SBOM.cdx.json", "SHA256SUMS"}
PROFILES = (("desktop", 1366, 900, "light"), ("mobile", 320, 800, "light"), ("dark", 390, 844, "dark"))


def stage(review, pin, work):
    """Authenticate the exact bytes before reading the bundle or launching a browser."""
    assert review.name == "REVIEW.html" and not review.is_symlink()
    root = review.parent.resolve(strict=True)

    def read(name, limit):
        path = root / name
        assert path.resolve(strict=True) == path and path.is_file() and 0 < path.stat().st_size <= limit, name
        return path.read_bytes()

    html = read("REVIEW.html", 16 << 20)
    if not re.fullmatch("[0-9a-f]{64}", pin) or sha256(html).hexdigest() != pin:
        raise ValueError("REVIEW.html SHA-256 mismatch")
    hashes = {}
    budget = 80 << 20
    manifest = read("SHA256SUMS", 256 << 10)
    (work / "SHA256SUMS").write_bytes(manifest)
    for line in manifest.decode("ascii").splitlines():
        digest, name = line.split("  ")
        assert name in (STATIC - {"SHA256SUMS"}) | {"REVIEW.html"} or re.fullmatch(
            r"(notices|verification)/[A-Za-z0-9_+./-]+\.(txt|json)", name), name
        assert name not in hashes and not {"", ".", ".."}.intersection(name.split("/")), name
        raw = html if name == "REVIEW.html" else read(name, budget)
        budget -= len(raw)
        assert budget >= 0 and sha256(raw).hexdigest() == digest, name
        hashes[name] = digest
        target = work / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    assert (STATIC - {"SHA256SUMS"}) | {"REVIEW.html"} <= hashes.keys()
    report = json.loads((work / "report.json").read_bytes())
    release = report["release"]
    assert release in EVIDENCE and report["payload"]["release"] == release and report["production_approved"] is False
    evidence = EVIDENCE[release]
    assert {path for path in hashes if path.startswith("verification/")} == evidence
    assert report["verified_tests"] == {name: hashes[name] for name in evidence}
    if release in ("R10.19", "R10.20"):
        live = json.loads((work / "verification/live.json").read_bytes())
        batch = json.loads((work / "verification/batch.json").read_bytes())
        assert live["release"] == release and live["mac_zip_sha256"] == report["payload"]["sha256"]
        assert live["cdhash"] == batch["cdhash"] and live["exercise"] == batch["exercise"] == "10-summary"
        assert live["scores"] == [80, 100, 80] and live["previous"] == [None, 80, 100]
        assert live["exports"]["individual_sources"] == 3 and live["public_passed"] == [2, 2]
        for key, version, score in (("latest", 3, 80), ("best", 2, 100)):
            export = live["exports"][key]
            assert (export["version"], export["score"]) == (version, score)
            assert export["csv_matches_zip"] is True and export["source_matches"] is True
        assert live["receipts_match"] is True and live["seat_clean"] is True
        assert batch["private_created"] == batch["private_restored"] == 10 and batch["roster"] == 3
        assert (batch["first"], batch["revised"], batch["previous_best"]) == (80, 100, 80)
        assert all(r[k] is True for r in (batch, live)
                   for k in ("synthetic", "wrong_file_cancelled", "temporary_home_removed"))
    embedded, = re.findall(rb'<script type="application/json" id="data">(.*?)</script>', html, re.S)
    assert all(report[key] == value for key, value in json.loads(embedded).items())
    refs = [name for row in report["rows"] for _, name in row["links"]] + [n for _, n in report["unassigned"]]
    assert len(set(refs)) == report["notice_count"]
    assert all(n in hashes and n.startswith("notices/") and n.endswith(".txt") for n in refs)
    return report, dict(checked_files=len(hashes), links=len(refs) + len(STATIC | evidence), notices=len(set(refs)))


def exercise(page, work, report, scheme, screen):
    page.goto((work / "REVIEW.html").as_uri())
    get = page.locator

    def fits():
        assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
            [...document.querySelectorAll('dialog[open]')].every(d => d.scrollWidth <= d.clientWidth)""")

    assert page.evaluate("matchMedia('(prefers-color-scheme: dark)').matches") == (scheme == "dark")
    paths = get("a").evaluate_all("links => links.map(a => a.getAttribute('href'))")
    assert set(paths) == STATIC | EVIDENCE[report["release"]] | {name for _, name in report["unassigned"]}
    assert report["release"] in page.title()
    expect(get("#rowCount")).to_have_text(f"{len(report['rows']):,}")
    expect(get("#priorityCount")).to_have_text(f"{report['priority_count']:,}")
    expect(get("#rows tr")).to_have_count(12)
    fits()
    if screen:
        page.screenshot(path=screen)
    get("#jumpPriority").click()
    expect(get("#rows .flag")).to_have_count(12)
    get("#next").click()
    expect(get("#page")).to_contain_text("2 /")
    get("#group").select_option("Mac 학생 IDE")
    get("#issue").select_option("파일 차이")
    get("#query").fill("@vscode/fs-copyfile")
    expect(get("#rows tr")).to_have_count(2)
    get("#rows .detail").first.click()
    fits()
    notice = get("#docs a")
    href = notice.get_attribute("href")
    assert href == next(row["links"][0][1] for row in report["rows"] if row["name"] == "@vscode/fs-copyfile")
    with page.context.expect_page() as opened:
        notice.click()
    opened.value.wait_for_url((work / href).as_uri())
    expect(opened.value.locator("body")).to_contain_text("MIT License")
    opened.value.close()
    page.keyboard.press("Escape")
    get('[data-view="artifacts"]').click()
    expect(get("#downloads .file")).to_have_count(14)
    roles = get("#downloads .file small").all_text_contents()
    assert sum(t.startswith("교수자") for t in roles) == 4 and sum(t.startswith("학생") for t in roles) == 10
    if report["release"] in ("R10.19", "R10.20"):
        expect(get("#audiences b")).to_have_text(["학생", "교수자", "전산 담당자"])
        expect(get("#audiences")).to_contain_text("원본 14개와 기관 전용 검토 ZIP 한 개")
        expect(get("#audiences")).to_contain_text("외부 배포 목록은 총 15개")
    assert "undefined" not in get("#downloads").inner_text()
    assert set(get("#downloads code").all_text_contents()) == {a["sha256"] for a in report["artifacts"]}
    get("#contentsLabel").click()
    expect(get("#contents .file")).to_have_count(len(report["payload"]["members"]))
    fits()
    get("#jumpChecklist").click()
    expect(get("#scores li")).to_have_text([
        f"{r['title']} · 첫 제출 {r['first']}점 → 재제출 100점" for r in report["scores"]])
    expect(get("#scores li")).to_have_count(10)
    expect(get("#validation")).to_contain_text("첫 제출 80점 → 재제출 100점")
    if report["release"] in ("R10.19", "R10.20"):
        expect(get("#regression")).to_contain_text(f"Mac 학생 IDE {report['payload']['ide_version']}")
        expect(get("#regression")).to_contain_text(report["scores"][-1]["title"])
        expect(get(".attempts dt")).to_have_text(["1차 제출", "2차 제출", "3차 제출"])
        expect(get(".attempts dd")).to_have_text(["80점이전 기록 없음", "100점이전 최고 80점", "80점이전 최고 100점"])
        expect(get("#regression")).to_contain_text("최신 제출은 3차 80점, 공개 최고점은 2차 100점")
        expect(get("#regression")).to_contain_text("불러오기를 취소하면 작업 중인 코드가 유지")
        if report["release"] == "R10.20":
            expect(get("#regression")).to_contain_text("주변 서버 검색이 꺼지고")
            expect(get("#regression")).to_contain_text("다시 열고 정상 종료")
            expect(get("#validation")).to_contain_text("선택한 실습으로 바로 연결")
        else:
            expect(get("#validation")).to_contain_text("R10.18과 동일한 교수자용 HTML")
        if screen:
            get("#regression").screenshot(path=screen.with_name(f"{screen.stem}-results.png"))
    expect(get("#count")).to_have_text("현장 확인 0 / 6")
    get("#checks input").first.check()
    expect(get("#count")).to_have_text("현장 확인 1 / 6")
    fits()
    get('[data-view="catalog"]').click()
    expect(get("#rows tr")).to_have_count(2)
    get("#query").fill("QA_NO_SUCH_COMPONENT")
    expect(get("#empty")).to_be_visible()
    get("#reset").click()
    expect(get("#rows tr")).to_have_count(12)
    for view in ("catalog", "artifacts", "validation"):
        get(f'[data-view="{view}"]').click()
        pdf = page.pdf(format="A4")
        assert len(re.findall(rb"/Type\s*/Page\b", pdf)) == 1, view
    page.emulate_media(media="print")
    expect(get(".box:visible")).to_have_count(1)
    expect(get("#checklist")).to_be_visible()
    if report["release"] in ("R10.19", "R10.20"):
        expect(get("#checklist .printOnly").first).to_contain_text("최신 제출 3차 80점 · 공개 최고점 2차 100점")
    expect(get("#manifestHash")).to_have_text(report["verified_tests"]["verification/delivery.json"])
    expect(get("#count")).to_have_text("현장 확인 1 / 6")
    expect(get("#print")).to_be_hidden()


def run(review, pin, screens):
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    with TemporaryDirectory(prefix="semester-review-") as temp:
        work = Path(temp).resolve()
        report, summary = stage(review, pin, work)
        if screens:
            screens.mkdir(mode=0o700)
        allowed = {(work / "REVIEW.html").as_uri()} | {p.as_uri() for p in (work / "notices").rglob("*.txt")}
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            for label, width, height, scheme in PROFILES:
                errors = []
                with browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                         locale="ko-KR", color_scheme=scheme,
                                         viewport={"width": width, "height": height}) as context:
                    context.set_default_timeout(8000)
                    context.on("request", lambda req: errors.append("unexpected request") if req.url not in allowed else None)
                    context.on("weberror", lambda _: errors.append("browser error"))
                    context.on("page", lambda p: p.on("websocket", lambda _: errors.append("unexpected socket")))
                    exercise(context.new_page(), work, report, scheme, screens / f"{label}.png" if screens else None)
                assert not errors, (label, errors)
            summary.update(chrome=browser.version, profiles=PROFILES, offline=True, unexpected_requests=0)
            browser.close()
    return dict(ok=True, release=report["release"], production_approved=False, review_sha256=pin,
                rows=len(report["rows"]), priority=report["priority_count"], checklist=6, a4_pages=1, **summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("review", type=Path)
    parser.add_argument("--sha256", required=True, type=str.lower)
    parser.add_argument("--screens", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result = run(args.review, args.sha256, args.screens)
    if args.report:
        with args.report.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
    print(json.dumps(result, ensure_ascii=False))
