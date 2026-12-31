"""Offline receiving rehearsal for the .50 portal. Never use a publisher's key here."""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_portal_receiving as app, build_portal_inventory as inventory


TARGET = "R10.49.50"
MANIFEST = "fff53ba83ded692eca3f282624952bf9b0f887f9156ed2bead9ba88b6336337b"
VERIFY = f"Autograde-Portal-Verify-{TARGET}"
INVENTORY = f"Autograde-Portal-Inventory-{TARGET}"
KEYGEN = "/usr/bin/ssh-keygen"


def env(work):
    return {"PATH": "/usr/bin:/bin", "HOME": str(work), "TMPDIR": str(work),
            "LC_ALL": "C", "SSH_ASKPASS_REQUIRE": "never"}


@contextmanager
def cases(folder):
    """Generate keys and proofs only in an automatically deleted private directory."""
    raw = app.manifest(TARGET)
    if sha256(raw).hexdigest() != MANIFEST or (folder / VERIFY / "delivery.json").read_bytes() != raw:
        raise ValueError("Unexpected test manifest")
    artifact = folder / app.UX_OPERATOR
    if sha256(artifact.read_bytes()).hexdigest() != app.UX_PACKAGES[artifact.name][3]:
        raise ValueError("Unexpected test operator ZIP")
    with TemporaryDirectory(prefix="ag-receiving-test-") as tmp:
        work = Path(tmp).resolve()

        def ssh(*args, data=b""):
            return subprocess.run([KEYGEN, *args], cwd=work, input=data, capture_output=True,
                                  env=env(work), check=True, timeout=15).stdout

        ssh("-q", "-t", "ed25519", "-N", "", "-C", "temporary-rehearsal", "-f", "test")
        key = work / "test.pub"
        pin = ssh("-lf", key, "-E", "sha256").decode().split()[1]

        def proof(name, contents, namespace):
            path = work / name
            path.write_bytes(ssh("-Y", "sign", "-f", "test", "-n", namespace,
                                 "-O", "hashalg=sha512", data=contents))
            return path

        good = proof("test.sig", raw, app.kit.NAMESPACE)
        previous = proof("previous.sig", app.manifest(app.LAB_RELEASE), app.kit.NAMESPACE)
        practice = proof("practice.sig", raw, app.delivery.PRACTICE)
        (work / "test").unlink()
        wrong = "SHA256:" + ("B" if pin[7] == "A" else "A") + pin[8:]
        damaged = work / artifact.name
        shutil.copyfile(artifact, damaged)
        with damaged.open("r+b") as stream:
            stream.seek(-1, 2)
            last = stream.read(1)
            stream.seek(-1, 2)
            stream.write(bytes([last[0] ^ 1]))
        short = work / "short" / artifact.name
        short.parent.mkdir()
        short.write_bytes(b"short")
        other = work / app.LAB_OPERATOR
        shutil.copyfile(artifact, other)
        yield work, key, {
            "match": (artifact, good, pin),
            "missing-zip": (None, good, pin),
            "wrong-name": (other, good, pin),
            "short-zip": (short, good, pin),
            "missing-proof": (artifact, None, pin),
            "no-pin": (artifact, good, ""),
            "wrong-pin": (artifact, good, wrong),
            "earlier-release": (artifact, previous, pin),
            "practice-only": (artifact, practice, pin),
            "same-size-change": (damaged, good, pin),
        }


def terminal(folder, work, key, samples):
    cli = folder / VERIFY / "Autograde-Verify.pyz"
    assert cli.read_bytes() == app.delivery._terminal(app.manifest(TARGET), False)
    for label, (artifact, signature, pin) in samples.items():
        args = [sys.executable, "-ISB", cli, "--audience", "institution", "--public-key", key]
        if signature:
            args += ["--signature", signature]
        if pin:
            args += ["--fingerprint", pin]
        if artifact:
            args += ["--artifact", artifact]
        result = subprocess.run(args, env=env(work), cwd=work, timeout=15, capture_output=True)
        if label == "match":
            assert result.returncode == 0 and not result.stderr
            assert app.UX_OPERATOR in result.stdout.decode() and "기관 평가판 확인 완료" in result.stdout.decode()
        elif label in ("no-pin", "missing-zip", "missing-proof"):
            assert result.returncode == 2 and not result.stdout, label
        else:
            assert result.returncode == 1 and not result.stdout and "기관 평가판 확인 실패" in result.stderr.decode(), label
            reason = {"wrong-name": "파일 이름", "short-zip": "SHA-256", "same-size-change": "SHA-256",
                      "wrong-pin": "지문", "earlier-release": "서명", "practice-only": "서명"}
            assert reason[label] in result.stderr.decode(), label


def alignment(page, selector, columns):
    boxes = page.locator(selector).evaluate_all("""items => items.map(item => {
      const box = item.getBoundingClientRect();
      return [box.left, box.top, box.right, box.bottom];
    })""")
    assert boxes and all(0 <= x < right <= page.viewport_size["width"] and bottom - y >= 44
                         for x, y, right, bottom in boxes)
    for i, (x, y, right, bottom) in enumerate(boxes):
        if i % columns:
            assert boxes[i - 1][2] < x and abs(boxes[i - 1][3] - bottom) < 1
        if i >= columns:
            left, _, edge, baseline = boxes[i - columns]
            assert abs(left - x) < 1 and abs(edge - right) < 1 and baseline < y


def verify(page, samples):
    from playwright.sync_api import expect

    fields = [page.locator("#" + name) for name in ("artifact", "signature", "fingerprint")]
    alignment(page, ".layout input", 1)
    receipt, fingerprint = page.locator("#receipt"), page.locator("#hash")
    for label, (artifact, signature, pin) in samples.items():
        fields[0].set_input_files(artifact or [])
        fields[1].set_input_files(signature or [])
        fields[2].fill(pin)
        expect(page.locator("#headline")).to_have_attribute("data-state", "idle")
        expect(receipt).to_be_hidden()
        expect(fingerprint).to_be_empty()
        page.locator("#verify").click()
        good = label == "match"
        expect(page.locator("#headline")).to_have_attribute("data-state", "pass" if good else "fail")
        steps = [page.locator("#" + name).get_attribute("data-state") for name in ("name", "trust", "content")]
        if good:
            assert steps == ["pass"] * 3
            expect(receipt).to_be_visible()
            expect(fingerprint).to_have_text(app.UX_PACKAGES[app.UX_OPERATOR][3])
        else:
            expected = (0 if label in ("missing-zip", "wrong-name", "short-zip") else
                        2 if label == "same-size-change" else 1)
            assert steps == ["pass"] * expected + ["fail"] + ["idle"] * (2 - expected), label
            reason = {"wrong-name": "파일 이름", "short-zip": "크기", "same-size-change": "ZIP의 내용",
                      "wrong-pin": "지문", "no-pin": "지문", "earlier-release": "서명",
                      "practice-only": "서명", "missing-proof": "서명", "missing-zip": "ZIP"}
            expect(page.locator("#message")).to_contain_text(reason[label])
            expect(receipt).to_be_hidden()
            expect(fingerprint).to_be_empty()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), label
    page.locator("#reset").click()
    expect(fields[0]).to_be_focused()
    assert all(not item.input_value() for item in fields)


def review(page, directory, report):
    from playwright.sync_api import expect

    expect(page.locator("#release")).to_contain_text(TARGET)
    width = page.viewport_size["width"]
    alignment(page, ".controls input, .controls select, .controls button", 1 if width <= 480 else 2 if width <= 760 else 4)
    search, scope, target = [page.locator("#" + item) for item in ("search", "scope", "target")]
    results = page.locator("#results article")
    counts = report["counts"]

    def check(count):
        expect(results).to_have_count(count)
        expect(page.locator("#status")).to_contain_text(f"검색 결과 {count}건" if count else "일치하는 항목이 없습니다")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    check(counts["issues"])
    for value, key in (("notice", "missing_text"), ("version", "missing_version"), ("all", "rows")):
        scope.select_option(value)
        check(counts[key])
    links = results.locator("details a").evaluate_all("links => links.map(a => a.getAttribute('href'))")
    assert set(links) == {n for item in report["components"] for n in item["notices"]}
    assert len(set(links)) == counts["originals"]
    for href in page.locator("nav a").evaluate_all("links => links.map(a => a.getAttribute('href'))"):
        item = directory / href
        assert item.parent == directory and item.is_file()
    for name, count in counts["targets"].items():
        target.select_option(name)
        check(count)
    target.select_option("")
    search.fill(" SeMvEr ")
    check(2)
    assert results.locator("h3").all_text_contents() == ["semver", "semver"]
    search.fill("no-such-component-ux-50")
    check(0)
    search.fill("")
    first = next(c for c in report["components"] if c["notices"] and c["evidence"])
    search.fill(first["evidence"])
    card = results.first
    card.locator("summary").click()
    expect(card.locator("details code")).to_have_text(first["evidence"])
    expect(card.locator("details a").first).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#reset").click()
    expect(search).to_be_focused()
    assert not search.input_value() and not target.input_value() and scope.input_value() == "issues"
    check(counts["issues"])


def run(folder):
    from playwright.sync_api import sync_playwright

    if not __debug__:
        raise ValueError("Enable assertions to run the verification tests")
    folder = folder.resolve(strict=True)
    verify_dir, review_dir = folder / VERIFY, folder / INVENTORY
    pins = app.prepare(folder, verify_dir, target=TARGET, check=True)
    result = inventory.build(folder, review_dir, target=TARGET, check=True)
    report = json.loads((review_dir / "report.json").read_bytes())
    documents = [(verify_dir / "VERIFY.html").as_uri(), (review_dir / "START.html").as_uri()]
    events, layouts = [], []
    with cases(folder) as (work, key, samples):
        terminal(folder, work, key, samples)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
            version = browser.version
            for width, theme in ((1366, "light"), (768, "dark"), (760, "light"),
                                 (481, "dark"), (375, "light"), (320, "dark")):
                with browser.new_context(offline=True, service_workers="block", locale="ko-KR", color_scheme=theme,
                                         viewport={"width": width, "height": 850}) as context:
                    def restrict(route):
                        if route.request.url in documents and route.request.method == "GET":
                            route.continue_()
                        else:
                            events.append("unexpected request")
                            route.abort()

                    context.route("**/*", restrict)
                    page = context.new_page()
                    page.on("pageerror", lambda _: events.append("script error"))
                    page.goto(documents[0])
                    verify(page, samples)
                    page.goto(documents[1])
                    review(page, review_dir, report)
                    assert not events, events
                    layouts.append(dict(width=width, theme=theme))
    assert not work.exists()
    return dict(release=TARGET, chrome=version, layouts=layouts, external_requests=0, local_only=True,
                operator_files=len(report["operator_files"]), archive_bytes=(folder / app.UX_OPERATOR).stat().st_size,
                verifier_sha256=pins[VERIFY + ".zip"], inventory_sha256=result["archive_sha256"],
                cli_and_browser_cases=list(samples), matching_test_case="match", alignment_checked=True,
                temporary_keys_deleted=True, inventory_counts=report["counts"], synthetic=True,
                actual_publisher_tested=False, production_approved=False)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="New JSON path")
    args = parser.parse_args()
    summary = run(args.folder)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(summary, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
