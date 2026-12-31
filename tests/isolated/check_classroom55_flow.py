"""Offline Chrome acceptance for the actual selector, six installer forms and role exports."""

import argparse
import json
import os
import sys
from hashlib import file_digest
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_classroom55 as kit
from scripts.deploy.deployment_config import validate_profile
from scripts.qa_files import _cli_path

WIDTHS = [
    320,
    375,
    390,
    545,
    546,
    610,
    611,
    680,
    681,
    768,
    880,
    881,
    940,
    941,
    1100,
    1366,
]
THEMES = ["light", "dark"]
PORTAL = "https://portal.lab.test"
API = "https://grade.lab.test"
BAD = [
    "https://portal.example.edu",
    "https://portal.lab.test:18080",
    "http://portal.lab.test",
    PORTAL + "/app",
    PORTAL + "?token=INVALID",
    "https://not-an-account@portal.lab.test",
]
GEOMETRY = """() => {
 const pos=n=>{const r=n.getBoundingClientRect();return [r.x,r.y+scrollY,r.width,r.height].map(Math.round)};
 const buttons=[...document.querySelectorAll('nav a')];
 const visible=[...document.querySelectorAll('nav a,select,input,button,.primary')].filter(n=>n.offsetWidth);
 return {tabs: buttons.map(pos),
   active:buttons.filter(n=>n.getAttribute('aria-current')==='page').map(n=>n.hash),
   overflow:document.documentElement.scrollWidth > innerWidth,
   clipped:visible.filter(n=>n.tagName!=='INPUT' && n.scrollWidth > n.clientWidth+1).map(n=>n.id||n.textContent.slice(0,15)),
   action:document.querySelector('main').clientWidth
 };
}"""


def geometry(page, width, memo=None):
    got = page.evaluate(GEOMETRY)
    assert not got["overflow"] and not got["clipped"], (width, got)
    if memo is not None:
        assert got["tabs"] == memo, (width, got, memo)
    return got["tabs"]


def shot(page, dest, name):
    page.evaluate("scrollTo({top:0,behavior:'instant'})")
    page.screenshot(path=dest / f"{name}.png", animations="disabled")


def verify_download(page, anchor, filename, row):
    assert anchor.get_attribute("download") == anchor.get_attribute("href") == filename
    with page.expect_download(timeout=20000) as started:
        anchor.click()
    download = started.value
    assert not download.failure() and download.suggested_filename == filename
    assert download.path().stat().st_size == row["bytes"]
    with download.path().open("rb") as f:
        assert file_digest(f, "sha256").hexdigest() == row["sha256"]
    download.delete()


def selector(page, folder, out, rows):
    page.goto((folder / "START.html").as_uri())
    assert not page.locator("a[download]:visible").count()
    page.select_option("#host", "ubuntu-amd64")
    assert not page.locator("a[download]:visible").count()
    page.select_option("#edition", "standard")
    views = 0
    for width, theme in product(WIDTHS, THEMES):
        page.set_viewport_size({"width": width, "height": 830})
        page.emulate_media(color_scheme=theme)
        memo = None
        for task in ("install", "update", "test", "share"):
            page.locator(f'nav a[href="#{task}"]').click()
            page.evaluate("scrollTo(0,0)")
            assert page.locator("main section:visible").get_attribute("id") == task
            assert (
                page.locator("nav [aria-current]").get_attribute("href") == "#" + task
            )
            assert page.locator("#host").input_value() == "ubuntu-amd64"
            assert page.locator("#edition").input_value() == "standard"
            memo = geometry(page, width, memo)
            views += 1
            if (task, width, theme) in (
                ("install", 1366, "light"),
                ("update", 390, "dark"),
            ):
                shot(page, out, f"select-{task}-{width}")
    page.set_viewport_size({"width": 1366, "height": 850})
    page.locator('nav a[href="#install"]').click()
    page.go_back()
    assert page.locator("#share").is_visible()
    page.go_forward()
    assert page.locator("#install").is_visible()
    for filename, row in rows.items():
        if row["kind"] != "install":
            continue
        page.select_option("#host", row["target"])
        page.select_option("#edition", row["edition"])
        assert page.locator("#chosen details code").text_content() == row["sha256"]
        verify_download(page, page.locator("#chosen a"), filename, row)
        page.select_option("#edition", "")
        assert not page.locator("#chosen a").count()
    page.locator('nav a[href="#update"]').click()
    for filename, row in rows.items():
        if row["kind"] != "install":
            verify_download(
                page, page.locator(f'#update a[href="{filename}"]'), filename, row
            )
    expected = {name for name, row in rows.items() if row["kind"] != "install"}
    assert len(expected) == 2 and "두 설치판 공통" in page.locator("#update-files").inner_text()
    switches = 0
    for filename, row in rows.items():
        if row["kind"] != "install":
            continue
        # A new-install filter remains visible on the update tab. It must
        # never change the update or intake pair, even via browser history.
        page.select_option("#host", row["target"])
        page.select_option("#edition", row["edition"])
        assert set(page.locator("a[download]:visible").evaluate_all(
            "nodes => nodes.map(n => n.getAttribute('href'))")) == expected
        page.locator('nav a[href="#install"]').click()
        assert page.locator("a[download]:visible").get_attribute("href") == filename
        page.go_back()
        assert page.locator("#update").is_visible()
        switches += 1
    assert switches == 6
    return views, switches


def settings(page, folder, cfg, out):
    page.goto((folder / "server/START.html").as_uri())
    assert not page.locator("#runner_image").is_editable()
    assert (
        page.input_value("#target") == cfg["target"]
        and page.input_value("#edition") == cfg["edition"]
    )
    assert page.locator('a[href="../START.html#install"]').first.is_visible()
    assert not page.locator("text=Autograde-Setup.pyz check").count()
    for key, value in {
        "install_dir": "/srv/practical",
        "tls_key": "/srv/tls/key.pem",
        "tls_certificate": "/srv/tls/cert.pem",
        "allowed_cidrs": "192.168.2.0/24",
    }.items():
        page.fill("#" + key, value)
    page.fill("#web_url", PORTAL)
    for url in [*BAD, PORTAL.upper() + ":443/"]:
        page.fill("#api_url", url)
        page.click("#save")
        assert page.locator("#api_url_error").is_visible(), url
    for web, api in [(PORTAL, API), (PORTAL + ":20010", PORTAL + ":20000")]:
        for key, value in [("web_url", web), ("api_url", api)]:
            page.fill(
                "#" + key, value.upper() + (":443/" if value in (PORTAL, API) else "/")
            )
        with page.expect_download() as event:
            page.click("#save")
        assert event.value.suggested_filename == "classroom.json"
        profile = validate_profile(json.loads(event.value.path().read_bytes()))
        assert profile["web_url"] == web and profile["api_url"] == api
        assert profile["platform"] == cfg["target"].split("-")[0]
        assert profile["google_client_enabled"] is (cfg["edition"] == "google")
        assert profile["instructor_assignment_languages"] == "python"
        pin = kit.IMAGES[cfg["target"].split("-")[1]]
        assert (
            profile["runner_image"]
            == f"docker.io/library/autograde-kit-python-312-{pin[:16]}@sha256:{pin}"
        )
        event.value.delete()
    if cfg["target"] == "ubuntu-amd64" and cfg["edition"] == "standard":
        page.locator("#grading").scroll_into_view_if_needed()
        page.screenshot(path=out / "setup.png")
    for w in WIDTHS:
        page.set_viewport_size({"width": w, "height": 844})
        assert page.locator('a[href="../START.html#install"]').first.is_visible()
        geometry(page, w)
    return len(WIDTHS)


def handouts(page, folder, edition, out, number=55):
    page.goto((folder / "classroom/START.html").as_uri() + "#student")
    modes = ["portal", "google"] if edition == "google" else ["portal"]
    assert page.locator("#method option").evaluate_all("a=>a.map(n=>n.value)") == modes
    page.fill("#portal", PORTAL)
    for url in [*BAD, PORTAL.upper() + ":443/"]:
        page.fill("#ide", url)
        page.click("#apply")
        assert (
            not page.locator(".route a").count()
            and page.locator("#ide").get_attribute("aria-invalid") == "true"
        )
    page.fill("#ide", API)
    page.click("#apply")
    assert (
        page.locator("#student .route a").get_attribute("href")
        == PORTAL + "/app/student"
    )
    page.fill("#portal", PORTAL + "/app")
    assert (
        not page.locator(".route a").count()
        and page.locator("#ide-instructions").is_hidden()
    )
    page.click("#student .primary")
    assert page.locator("#portal").get_attribute("aria-invalid") == "true"
    page.fill("#portal", PORTAL.upper() + ":443/")
    page.press("#portal", "Enter")
    assert page.input_value("#portal") == PORTAL
    views = 0
    for width, theme in product(WIDTHS, THEMES):
        page.set_viewport_size({"width": width, "height": 830})
        page.emulate_media(color_scheme=theme)
        memo = None
        for role in ["student", "teacher", "operator"]:
            page.locator(f'nav a[href="#{role}"]').click()
            page.evaluate("scrollTo(0,0)")
            assert page.locator("article:visible").get_attribute("id") == role
            assert (
                page.locator("nav [aria-current]").get_attribute("href") == "#" + role
            )
            memo = geometry(page, width, memo)
            if width > 940:
                positions = page.locator("#portal,#apply,#ide,#method").evaluate_all(
                    "a=>a.map(n=>Math.round(n.getBoundingClientRect().y))"
                )
                assert max(positions) - min(positions) <= 1, positions
            if (
                role == "student"
                and edition == "google"
                and (width, theme) in ((1366, "light"), (390, "dark"))
            ):
                shot(page, out, f"roles-{width}")
            views += 1
    page.set_viewport_size({"width": 1366, "height": 830})
    proof = page.context.new_page()
    invite = PORTAL + "/app/student?course_key=py101-2027-1-test"
    if number >= 56:
        for extra in ["&token=demo", "#secret", "&course_key=elsewhere", "/"]:
            page.fill("#portal", invite + extra)
            page.click("#apply")
            assert not page.locator(".route a").count()
            assert page.locator("#portal").get_attribute("aria-invalid") == "true"
        page.fill("#portal", invite)
    downloads = 0
    for mode, with_api, role in product(
        modes, [True, False], ["student", "teacher", "operator"]
    ):
        page.locator(f'nav a[href="#{role}"]').click()
        page.select_option("#method", mode)
        page.fill("#ide", API if with_api else "")
        page.click("#apply")
        with page.expect_download() as event:
            page.locator(f"#{role} button.primary").click()
        assert (
            event.value.suggested_filename
            == f"Autograde-{role}-{mode}-R10.49.{number}.html"
        )
        copy = folder / "saved.html"
        event.value.save_as(copy)
        event.value.delete()
        raw = copy.read_text()
        assert (
            "script-src 'none'" in raw
            and "<script" not in raw
            and "<template" not in raw
            and "<input" not in raw
            and "<button" not in raw
            and "../" not in raw
        )
        assert (API in raw) is (role == "student" and with_api)
        proof.goto(copy.as_uri() + "?view=" + str(downloads))
        assert (
            proof.locator("article").count() == 1
            and proof.locator("article").get_attribute("id") == role
        )
        assert proof.locator(".method-name").text_content() == (
            "학번·비밀번호" if mode == "portal" else "Google 계정"
        )
        assert proof.locator("a").count() == 1
        student_url = invite if number >= 56 else PORTAL + "/app/student"
        assert proof.locator("a").get_attribute("href") == (
            student_url if role == "student" else PORTAL + "/instructor")
        assert ("py101-2027-1-test" in raw) == (role == "student" and number >= 56)
        if number >= 57:
            # A teacher's sign-out instructions must survive role export, without
            # leaking account-management links into a student handout.
            text = proof.locator("article").inner_text()
            if role == "teacher":
                assert "계정·포털" in text and "로그아웃" in text
            if role == "student":
                assert "계정·포털" not in text
        if role == "student":
            assert all(
                x not in raw
                for x in (
                    "server/",
                    "/instructor",
                    "classroom.json",
                    "채점 이미지",
                    "정답 100점",
                    "운영 도구",
                )
            )
            if with_api and mode == "google":
                proof.set_viewport_size({"width": 390, "height": 900})
                geometry(proof, 390)
                shot(proof, out, "student-390")
        downloads += 1
    proof.close()
    page.reload()
    assert (
        not page.input_value("#ide")
        and not page.input_value("#portal")
        and not page.locator(".route a").count()
    )
    return views, downloads


def run(args):
    kits, output = _cli_path(args.kits), _cli_path(args.output)
    result = kit.build(_cli_path(args.media), kits, check=True, with_update=True, number=args.release)
    assert result["sums_sha256"] == args.sha256 and len(result["files"]) == 8
    rows = result["files"]
    errors, network = [], []
    counts = {"settings_views": 0, "profiles": 0, "role_views": 0, "handouts": 0}
    output.mkdir(mode=0o700)
    with TemporaryDirectory(prefix="classroom-flow") as temp, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        ctx = browser.new_context(offline=True, locale="ko-KR", service_workers="block")
        ctx.on(
            "request",
            lambda req: (
                network.append("external")
                if req.url.startswith(("http:", "https:"))
                else None
            ),
        )
        ctx.on(
            "console",
            lambda msg: errors.append(msg.text[:130]) if msg.type == "error" else None,
        )
        ctx.on("weberror", lambda err: errors.append(str(err.error)[:120]))
        page = ctx.new_page()
        page.set_default_timeout(4500)
        counts["selector_views"], counts["update_pair_checks"] = selector(page, kits, output, rows)
        assert not errors, errors[:2]
        for name, cfg in rows.items():
            if cfg["kind"] != "install":
                continue
            print("Checking", cfg["target"], cfg["edition"], flush=True)
            root = Path(temp)
            with ZipFile(kits / name) as z:
                for p in ("server/START.html", "classroom/START.html"):
                    (root / p).parent.mkdir(exist_ok=True)
                    (root / p).write_bytes(z.read(p))
            page.set_viewport_size({"width": 1100, "height": 800})
            counts["settings_views"] += settings(page, root, cfg, output)
            counts["profiles"] += 2
            if (
                cfg["target"] == "ubuntu-amd64"
            ):  # role editor is identical per edition across targets
                views, files = handouts(page, root, cfg["edition"], output, args.release)
                counts["role_views"] += views
                counts["handouts"] += files
            assert not errors, errors[:2]
        version = browser.version
        ctx.close()
        browser.close()
    assert not errors and not network, (errors[:2], network[:2])
    report = dict(
        **counts,
        release=result["release"],
        sums_sha256=args.sha256,
        chrome=version,
        widths=WIDTHS,
        themes=THEMES,
        selector_download_hashes=8,
        external_requests=0,
        console_errors=0,
        profile_rejections=6 * (len(BAD) + 1),
        role_api_rejections=2 * (len(BAD) + 1),
        role_only_exports=True,
        student_has_no_operator_links=True,
        navigation_shifts=0,
        scope="Generated profiles and offline pages",
        synthetic=True,
        production_approved=False,
    )
    (output / "flow.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n"
    )
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    for name in ("kits", "media", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--release", type=int, choices=(55, 56, 57, 58, 59), default=55)
    if not (
        __debug__
        and sys.flags.isolated
        and sys.dont_write_bytecode
        and sys.version_info[:2] == (3, 12)
    ):
        parser.error("Use an isolated Python 3.12 QA environment with -IB")
    os.umask(0o077)
    run(parser.parse_args())
