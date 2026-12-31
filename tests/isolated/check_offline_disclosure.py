"""Verify a retained disclosure trial without reinstallation. Optional browser and real Mac tests."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
import disclosure_installed as installed
from scripts import build_offline_disclosure as review
from scripts.qa_files import _cli_path, _read

PROOF = ROOT / "docs/testing/assets/grade199"
SOURCE = PROOF.with_name("grade194") / "mac.json"
digest = review.digest


def read(name):
    return json.loads(_read(PROOF / name, 1 << 20))


def attest(observed):
    """Keep just the non-pinned pip metadata and prove exact replay using both recorded CLI digests."""
    mac = _read(SOURCE, 8192)
    assert digest(mac) == installed.MAC_RECORD
    record = json.loads(mac)
    tools = {}
    for edition in ("standard", "google"):
        body = observed[edition + "-macos-arm64"]
        assert digest(body) == record["editions"][edition]["cdx_sha256"]
        row, = (c for c in json.loads(body)["components"] if c["purl"].startswith("pkg:pypi/pip@"))
        tools[edition] = row
    return dict(pip=tools, sha256={key: digest(data) for key, data in observed.items()},
                observed_macos=2, synthetic_ubuntu=4, installed_on_ubuntu=False,
                temporary_removed=True, production_approved=False)


def prepare(media, evidence):
    data = review.inputs(media)
    pages, cases, libs = {}, {}, {}
    for key in data["inv"]["profiles"]:
        edition, target = key.split("-", 1)
        selected = review.files(media, data, edition, target)
        reference = review.installed_reference.reference(media, data["inv"], key)
        pages[key] = review.render(selected, reference)
        pip = evidence["pip"][edition]
        reconstructed = installed.replay(reference, pip)
        cases[key] = dict(downloads=selected, installed=reconstructed)
        doc = json.loads(selected["details"])
        info = doc["vips"]
        assert info["sha256"] in {r["pin"] for r in doc["missing_direct_notice"]}
        assert not doc["document_signed"] and all(not doc[k] for k in review.history.base.FLAGS)
        assert libs.setdefault(target, info) == info
    assert attest({k: v["installed"] for k, v in cases.items()}) == evidence
    assert len(libs) == 3 and len({p["native_sha256"] for p in libs.values()}) == 3
    return pages, cases


def verify(media, pages, cases):
    signed, browser, tests = read("signed.json"), read("browser.json"), read("tests.json")
    assert signed["passed"] and signed["synthetic_signer"] and signed["temporary_removed"]
    assert signed["profiles"].keys() == pages.keys() and len(pages) == len(set(pages.values())) == 6
    assert not signed["institution_orders"] and signed["rejected"] == 18
    guide = read("instructions.json")
    assert guide["passed"] and guide["temporary_removed"] and guide["synthetic_signer"]
    assert guide["doc_sha256"] == digest(_read(ROOT / "docs/operations/offline-disclosure.md", 48 << 10))
    assert guide["html_sha256"] == signed["profiles"]["standard-ubuntu-arm64"]["html_sha256"]
    assert browser["passed"] and browser["offline"] and browser["client_storage_empty"] and browser["temporary_removed"]
    assert browser["profiles"] == 6 and browser["downloads"] == 18 and not browser["external_requests"]
    assert browser["stale_reads"] == 12
    assert browser["layouts"] == 912 and browser["rejections"] == browser["recoveries"] == 96
    assert browser["screenshot_sha256"] == digest(_read(PROOF / "page.png", 1 << 20))
    for key, page in pages.items():
        item = signed["profiles"][key]
        assert item["ok"] and item["action"] == "prepare" and item["order_signatures_verified"]
        assert not item["document_signed"] and not item["orders_created"]
        assert all(item[k] is False for k in review.history.base.FLAGS)
        assert item["edition"] + "-" + item["target"] == key and item["release"] == review.VERSION
        assert item["html_sha256"] == browser["page_sha256"][key] == digest(page) and item["html_bytes"] == len(page)
        assert item["downloads"] == browser["download_sha256"][key] == {
            name: digest(raw) for name, raw in cases[key]["downloads"].items()}
    assert tests["passed"] == 252 and not tests["skipped"] and len(tests["tests"]) == 10
    for name, pin in tests["tests"].items():
        assert Path(name).parent == Path("tests/unit") and digest(_read(ROOT / name, 128 << 10)) == pin
    assert review.order.publish(media, media / review.order.FOLDER, verify=True)["orders_created"] == 0
    return dict(ok=True, release=review.VERSION, profiles=len(pages), installed_mac_reports=2,
                synthetic_ubuntu_reports=4, recorded_downloads=browser["downloads"], recorded_layouts=browser["layouts"],
                orders_created=0, browser_replayed=False, production_approved=False, redistribution_approved=False)


def main():
    os.umask(0o077)
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode or sys.version_info[:2] != (3, 12):
        sys.exit("Python 3.12 -IB required.")
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--verify", action="store_true")
    actions.add_argument("--browser", action="store_true")
    actions.add_argument("--mac", action="store_true")
    parser.add_argument("--screenshot", type=_cli_path)
    args = parser.parse_args()
    if args.screenshot and (not args.browser or args.screenshot.suffix != ".png" or os.path.lexists(args.screenshot)
                            or args.screenshot.resolve() != args.screenshot or args.screenshot.is_relative_to(args.media)):
        parser.error("Use a new screenshot path outside the source folder with --browser.")
    if args.mac:
        return attest(installed.obtain(args.media))
    pages, cases = prepare(args.media, read("fixtures.json"))
    if args.browser:
        from check_disclosure_page import check
        return check(pages, cases, args.screenshot)
    return verify(args.media, pages, cases)


if __name__ == "__main__":
    print(json.dumps(main(), sort_keys=True, indent=2))
