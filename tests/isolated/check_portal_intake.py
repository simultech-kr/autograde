"""Offline Chrome rehearsal for one institution ZIP at a time.

Only the independent verifier is opened. No issued ZIP is extracted or
modified. Both signing keys are disposable and are deleted before Chrome runs.
"""
from argparse import ArgumentParser
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[2]
TARGETS = ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")
EDITIONS = ("standard", "google")
WIDTHS = (320, 375, 768, 1024, 1366)
NAMESPACE = "autograde-evaluation-v1@simultech-kr"
CHUNK = 8 << 20
PINS = {
    52: ("29048f40fa89ef67ba6290db89e60bb5539b9cc4f1993986b5a7bd3bb99bd3f9",
         "89c074ac1d3b053b6ea959ee3c7c7c5f537ed50f1c8e88e57b591cb71b964242",
         "34172d7afbdcfbf1a7a04d01e04542705a413b95b15a026a31a9ce639a5b068d"),
    53: ("6dec2bb8107b48c22c8b7fb28a9f7e3e319cafc8df21b0fb3206ed40215eac35",
         "6bbfbab22bc9372856997e8a7dfb5d37ab9ed4912fad5d236b3fd3c4be1526e7",
         "2e0bb89a5cb0c592405d2bdfcadc3fce9f32ec0fcae6220bd7ac266a22a33cf2"),
    54: ("0cba2f751bf998802a8d2cc778fcdbd8ffe372e2ac82fd8d38ab068e82e986c9",
         "07343ce64fdd20bcc3618c5884d428b647656aff55aaf8176fab231079cba59b",
         "b5727e57e590384d8971572a7b28717eb77aebfcb2388e18c7fe309dc4042895"),
    55: ("01b2a3c0093d7239e74b355cff3cf78e12ec0a35a3cc8d63fda60abe3a0822a1",
         "b7263b754090bcae89c636d6e12e64d2f47700f2ed7262526ecc297788c20aa6",
         "701138d54830ae4d29732d863beefdc8303427cad3b10ce24a5ee0257eca2f9a"),
    56: ("ee483bdc3cd5e889c22a69975622addec65d21398a2b710a189c8ebb51aecd1b",
         "984e550494ba5138b61a5f1457d4b3d5bf555a5aabbb543a3106c992e5b0814e",
         "d1aa5030eabf99ad07a937ab863be28f67c06bcedb4558de73a39ba9a1da02da"),
    57: ("1f43b0e463cf302291d6d49667c1547946972e49d907c49b0a145b9ce6720b6e",
         "cdb2ee93fcb662a130ce3a267c739d3e2b3b8f0ac85af88771ee0f975167cc8f",
         "3024016b73c5af94da84fd1255e516a1347a13f4235033b184918c40d9066196"),
    58: ("9e682f5083a1fbdee17ef03cb85efc611f5635f4e736c5f9d0fe35e4ee18755e",
         "f69adbfee34b7759b54757e9291602058b644b855811146695e634f1159ffed0",
         "6146bce87da8a68d7352ba753ba53a28c70331a914e8de0f37356fe8461ff646"),
    59: ("77cef15bc6374289d6982e04e821df2f3546990f9c51d1a0dba61ebcf229f83a",
         "1906973d9d35bced71dfbf859345d580a54af76e4c291ff7a1efb172745ce928",
         "7d0fc47744415e43184e08b4ac168a936d5d286fc29ef5f79c9180f3fd89b6c0"),
    60: ("e6ddc98ed1bda4ee15f753f0ada0ac24069f835e726c7da6f8af9841661c76ac",
         "34fd06415a341aac91cb51d6b3feaf09428ad81cee478a0f1b09cd84d6ae1d01",
         "90e0450a2ae8698a0c8e37177f463b063c903d4031006fd25b929c94e3b56ffb"),
    61: ("082114c952fe4524fba9b88f9e0d3739ca682a4d0263779a771ed4304a12bfc8",
         "e39865bde91041cf4c43ba6183154d20b68466dc70fcf21ccdabf5e80f4e0d46",
         "8bad4f39613e0512b108930a444759bc221d4b3c3270b280288b6c57a31473bd"),
}


def unique(entries):
    result = dict(entries)
    assert len(result) == len(entries)
    return result


def verify_inputs(media, raw, release=52):
    # Independent of the receipt builder and its embedded catalog.
    version = f"R10.49.{release}"
    installer = f"Autograde-Server-{version}"
    update = f"Autograde-Portal-Update-{version}"
    index_pin, update_pin, manifest_pin = PINS[release]
    index = (ROOT / f"docs/testing/assets/compact{release}/delivery.sha256").read_bytes()
    assert sha256(index).hexdigest() == index_pin and sha256(raw).hexdigest() == manifest_pin
    pins = {name: digest for digest, name in (line.split("  ") for line in index.decode().splitlines())}
    pins.pop("START.html")
    pins[update + ".zip"] = update_pin
    data = json.loads(raw, object_pairs_hook=unique)
    assert set(data) == {"artifacts", "schema", "production_approved"}
    assert data["schema"] == "autograde.delivery.v1" and data["production_approved"] is False
    rows = unique([(row["name"], row) for row in data["artifacts"]])
    files = {(target, edition): media / installer / f"{installer}-{edition}-{target}.zip"
             for target in TARGETS for edition in EDITIONS}
    files[None] = media / update / (update + ".zip")
    assert pins.keys() == rows.keys() == {path.name for path in files.values()}
    for path in files.values():
        assert path.is_file() and path.resolve(strict=True) == path and path.stat().st_nlink == 1
        digest, chunks = sha256(), []
        with path.open("rb") as stream:
            while block := stream.read(CHUNK):
                digest.update(block)
                chunks.append(sha256(block).hexdigest())
        assert digest.hexdigest() == pins[path.name]
        assert rows[path.name] == dict(name=path.name, release=version, audience="institution",
                                      sha256=digest.hexdigest(), chunks=chunks, size=path.stat().st_size)
    return files


def fixtures(work, manifest, release=52):
    with TemporaryDirectory(dir=work) as folder:
        def ssh(*args, payload=b""):
            return subprocess.run(["/usr/bin/ssh-keygen", *args], input=payload, capture_output=True,
                                  cwd=folder, timeout=20, check=True, env={"HOME": folder, "LC_ALL": "C",
                                  "PATH": "/usr/bin:/bin", "SSH_ASKPASS_REQUIRE": "never"}).stdout

        def key(name):
            ssh("-q", "-t", "ed25519", "-C", "temporary-browser-check", "-N", "", "-f", name)
            return ssh("-lf", name + ".pub", "-E", "sha256").decode().split()[1]

        def sign(label, namespace=NAMESPACE, *, name="first", body=manifest):
            directory = work / label
            directory.mkdir(mode=0o700)
            proof = directory / "delivery.json.sig"
            proof.write_bytes(ssh("-Y", "sign", "-f", name, "-n", namespace,
                                  "-O", "hashalg=sha512", payload=body))
            return proof

        pin, other = key("first"), key("second")
        assert pin != other
        signatures = dict(good=sign("good"), other=sign("other", name="second"),
                          namespace=sign("namespace", "autograde-practice-v1@simultech-kr"),
                          different=sign("different", body=manifest + b"\n"))
        if release > 52:
            name = "delivery.json" if release == 53 else f"delivery{release - 1}.json"
            prior = (ROOT / "scripts/portal_intake" / name).read_bytes()
            assert sha256(prior).hexdigest() == PINS[release-1][2]
            signatures["previous"] = sign("previous", body=prior)
    assert not Path(folder).exists()
    return signatures, pin, other


def layout(page):
    assert page.evaluate("""() => {
        const controls = document.querySelectorAll('input, button, select');
        return document.documentElement.scrollWidth <= innerWidth + 1 &&
            Array.from(controls).filter(el => el.checkVisibility()).every(el => {
                const r = el.getBoundingClientRect();
                return r.left >= -1 && r.right <= innerWidth + 1;
            });
    }"""), "Controls must fit the viewport"


def state(page, value):
    expect(page.locator("#result")).to_have_attribute("data-state", value, timeout=15000)
    layout(page)


def select(page, choice, expected):
    page.locator("#task").select_option("install" if choice else "update")
    if choice:
        target, edition = choice
        page.locator("#target").select_option(target)
        page.locator("#edition").select_option(edition)
    else:
        for field in ("#target", "#edition"):
            expect(page.locator(field)).to_be_hidden()
    expect(page.locator("#expected")).to_have_text(expected.name)
    state(page, "idle")


def inputs(page, path, signature, fingerprint):
    page.locator("#artifact").set_input_files(path)
    page.locator("#signature").set_input_files(signature)
    page.locator("#fingerprint").fill(fingerprint)
    state(page, "idle")


def cleared(page):
    state(page, "idle")
    assert page.evaluate("""() => ['artifact','signature','fingerprint']
        .every(id => !document.getElementById(id).value)""")


def navigation(page, paths):
    menu = page.locator("nav[aria-label='검증 순서'] a")
    expect(menu).to_have_text(["설치 대상", "자료 선택", "검증 결과"])
    before = [link.bounding_box() for link in menu.all()]
    assert all(rect["height"] >= 44 for rect in before)
    for choice in ((TARGETS[1], "standard"), None):
        select(page, choice, paths[choice])
        cleared(page)
        assert [link.bounding_box() for link in menu.all()] == before
    for index, target in enumerate(("settings", "inputs", "result")):
        menu.nth(index).focus()
        page.keyboard.press("Enter")
        expect(page.locator("#" + target)).to_be_focused()
    page.locator("#reset").click()
    expect(page.locator("#task")).to_be_focused()
    page.evaluate("window.scrollTo(0, 0)")
    cleared(page)


def run_cases(page, paths, work, proofs, pin, other):
    for index, (choice, archive) in enumerate(paths.items()):
        width = (1366, 320)[index % 2]
        page.set_viewport_size({"width": width, "height": 930})
        page.emulate_media(color_scheme="dark" if width == 320 else "light")
        select(page, choice, archive)
        cleared(page)
        inputs(page, archive, proofs["good"], pin)
        page.locator("#verify").click()
        state(page, "success")

    # Last choice was the updater. Changing any individual input must remove
    # the previous result before the next verification starts.
    update = paths[None]
    page.locator("#fingerprint").fill(other)
    state(page, "idle")
    page.locator("#verify").click()
    state(page, "error")
    wrong_name = work / "renamed.zip"
    shutil.copyfile(update, wrong_name)
    damaged = work / update.name
    shutil.copyfile(update, damaged)
    with damaged.open("r+b") as stream:
        stream.seek(-1, 2)
        byte = stream.read(1)[0]
        stream.seek(-1, 2)
        stream.write(bytes([byte ^ 1]))
    short = work / "short"
    short.mkdir(mode=0o700)
    (short / update.name).write_bytes(b"truncated")
    failures = {
        "other_signer": (update, proofs["other"]),
        "practice_namespace": (update, proofs["namespace"]),
        "different_manifest": (update, proofs["different"]),
        "renamed": (wrong_name, proofs["good"]),
        "last_byte": (damaged, proofs["good"]),
        "wrong_size": (short / update.name, proofs["good"]),
        "install_for_update": (paths[TARGETS[0], EDITIONS[0]], proofs["good"]),
    }
    if "previous" in proofs:
        failures["previous_release_signature"] = (update, proofs["previous"])
    for path, proof in failures.values():
        inputs(page, path, proof, pin)
        page.locator("#verify").click()
        state(page, "error")
    select(page, (TARGETS[0], "standard"), paths[TARGETS[0], "standard"])
    cleared(page)
    inputs(page, paths[TARGETS[0], "google"], proofs["good"], pin)
    page.locator("#verify").click()
    state(page, "error")
    select(page, None, update)
    inputs(page, update, proofs["good"], pin)
    page.locator("#verify").click()
    state(page, "success")
    page.locator("#signature").set_input_files(proofs["different"])
    state(page, "idle")
    page.locator("#verify").click()
    state(page, "error")
    return ["wrong_fingerprint", *failures, "wrong_edition", "signature_replaced"]


def cancel_on_last_block(page, update, proof, pin):
    # Hold an actual digest result just before it is returned to the caller.
    # This exercises reset during verification without a timing-dependent sleep.
    page.evaluate("""last => {
        const subtle = crypto.subtle, real = subtle.digest.bind(subtle);
        subtle.digest = async (algorithm, data) => {
            const result = await real(algorithm, data);
            if (data.byteLength === last) {
                await new Promise(done => {
                    window.releaseLastBlock = done;
                    document.documentElement.dataset.testHeld = "true";
                });
                subtle.digest = real;
            }
            return result;
        };
    }""", update.stat().st_size % CHUNK)
    inputs(page, update, proof, pin)
    page.locator("#verify").click()
    expect(page.locator("html")).to_have_attribute("data-test-held", "true", timeout=15000)
    state(page, "checking")
    page.locator("#reset").click()
    cleared(page)
    page.evaluate("""async () => {
        window.releaseLastBlock();
        await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    }""")
    cleared(page)


def check(options):
    media = options.media.resolve(strict=True)
    raw = options.manifest.read_bytes()
    html = options.html.read_bytes()
    assert base64.b64encode(raw) in html
    paths = verify_inputs(media, raw, options.release)
    out = options.output.absolute()
    out.mkdir(mode=0o700)
    errors = []
    with TemporaryDirectory(prefix="intake-rehearsal-") as tmp, sync_playwright() as pw:
        work = Path(tmp).resolve()
        proofs, pin, other = fixtures(work, raw, options.release)
        screen = work / "VERIFY.html"
        screen.write_bytes(html)
        url = screen.as_uri()
        with pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            version = browser.version
            with browser.new_context(offline=True, service_workers="block", locale="ko-KR",
                                     accept_downloads=False) as context:
                context.set_default_timeout(6000)
                context.on("request", lambda r: errors.append("external") if r.url.split("#")[0] != url else None)
                context.on("weberror", lambda _: errors.append("script error"))
                context.on("console", lambda m: errors.append("console error") if m.type == "error" else None)
                page = context.new_page()
                page.on("download", lambda _: errors.append("download"))
                page.goto(url)
                for width in WIDTHS:
                    page.set_viewport_size({"width": width, "height": 930})
                    for theme in ("light", "dark"):
                        page.emulate_media(color_scheme=theme)
                        cleared(page)
                        if (width, theme) in ((320, "dark"), (1366, "light")):
                            # Capture in a single viewport, including the action buttons.
                            height = page.evaluate("document.documentElement.scrollHeight")
                            page.set_viewport_size({"width": width, "height": height})
                            page.screenshot(path=out / f"verify-{width}.png")
                            page.set_viewport_size({"width": width, "height": 930})
                        navigation(page, paths)
                failures = run_cases(page, paths, work, proofs, pin, other)
                cancel_on_last_block(page, paths[None], proofs["good"], pin)
                assert context.pages == [page]
    assert not errors, errors[:3]
    report = dict(release=f"R10.49.{options.release}", chrome=version, offline=True, external_requests=0,
                  synthetic_signers=True, publisher_verified=False, production_approved=False,
                  verifier_sha256=sha256(html).hexdigest(), manifest_sha256=sha256(raw).hexdigest(),
                  archives_verified=sorted(path.name for path in paths.values()), rejected=failures,
                  reset_during_verification=True, fixed_top_menu=True, keyboard_navigation=True,
                  widths=WIDTHS, themes=["light", "dark"])
    (out / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable Python assertions for this rehearsal.")
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", type=int, choices=tuple(PINS), default=52)
    for option in ("--media", "--html", "--manifest", "--output"):
        parser.add_argument(option, type=Path, required=True)
    os.umask(0o077)
    check(parser.parse_args())
