"""Check R10.29 with ephemeral OpenSSH test credentials, never a publisher key."""
from pathlib import Path
import argparse
import json
import runpy
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright, expect

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
import check_python_live_delivery as delivery


def exercise(folder):
    if not __debug__:
        raise ValueError("Assertions required")
    helpers = runpy.run_path(str(HERE / "test_delivery_signature_browser.py"))
    with TemporaryDirectory(prefix="ag-recipients-") as tmp:
        root = Path(tmp).resolve() / "verification"
        delivery.prepare(folder, root)
        raw = (root / "delivery.json").read_bytes()
        fp, signatures = helpers["_temporary_signatures"](raw)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            page = browser.new_page(offline=True, service_workers="block")
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.on("request", lambda req: errors.append(req.url[:128]) if req.url.startswith(("http:", "https:")) else None)
            page.goto((root / "NOTICES.html").as_uri())
            expect(page.locator("details")).to_have_count(14)
            page.goto((root / "VERIFY.html").as_uri())
            audience = page.locator("#audience")
            expect(audience.locator("option")).to_have_count(2)
            page.locator("#fingerprint").fill(fp)
            page.locator("#signature").set_input_files(helpers["_file"]("delivery.sig", signatures["evaluation"]))

            def check(state):
                page.locator("#verify").click()
                expect(page.locator("#result")).to_have_attribute("data-state", state, timeout=10000)

            for item in json.loads(raw)["artifacts"]:
                role = item["audience"]
                path = folder / ("student" if role == "student" else "") / item["name"]
                page.locator("#artifact").set_input_files(path)
                audience.select_option(role)
                check("success")
                expect(page.locator("#hash")).to_have_text(item["sha256"])
                audience.select_option("student" if role == "instructor" else "instructor")
                check("failure")
                expect(page.locator("#who")).to_have_attribute("data-state", "fail")
            audience.select_option(role)
            raw = path.read_bytes()
            page.locator("#artifact").set_input_files(helpers["_file"](path.name, raw[:-1] + bytes([raw[-1] ^ 1])))
            check("failure")
            expect(page.locator("#content")).to_have_attribute("data-state", "fail")
            page.locator("#artifact").set_input_files(path)
            page.locator("#signature").set_input_files(helpers["_file"]("other.sig", signatures["practice"]))
            check("failure")
            expect(page.locator("#trust")).to_have_attribute("data-state", "fail")
            assert not errors, errors
            browser.close()
        print("Four files matched. Wrong recipients, changed content and practice signature refused.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    exercise(parser.parse_args().folder.resolve(strict=True))
