"""Rebuild six local pages and compare their synthesized installation reports to prior Mac runs."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]

from disclosure_installed import replay
from scripts.service_school import components as view
from scripts.qa_files import _cli_path, _read

ASSETS = ROOT / "docs/testing/assets"
EVIDENCE = ASSETS / "grade229/components"


def saved(path, pin):
    data = _read(ASSETS / path, 64 << 10)
    assert view.digest(data) == pin
    return json.loads(data)


def check(media, verify=False):
    pip = saved("grade199/fixtures.json", "b225506418f25d5b8b943d7f85829eb26c2bda39d28949fe4fb477dd7a025306")["pip"]
    mac = saved("grade227/live/summary.json", "fe0bca6af2033117b628f1524951c5654326c82d0c10741323014c92264eb354")
    known = saved("grade229/components/pages.json", "aeaa8be5e474978fdacfb9bc20d18a64d51c6334d62b225ca8ea073f537a74c9")
    assert mac["verified"] and mac["release"] == view.VERSION and mac["lab_sha256"] == view.lab.LAB_PIN
    inputs = view.inputs(media)
    pages, cases, proofs, matches = {}, {}, {}, {}
    for key, row in inputs["inv"]["profiles"].items():
        edition, target = row["edition"], row["target"]
        parts = view.files(media, inputs, edition, target)
        ref = view.installed_reference.reference(media, inputs["inv"], key)
        page = view.render(parts, ref)
        assert known[key] == view.previous.receipt.item(page)
        assert b"Lab.pyz" in page and b"Installed-Pack" not in page
        assert all(view.previous.VERSION.encode() not in data for data in parts.values())
        details = json.loads(parts["details"])
        assert details["release"] == view.VERSION and details["bom_sha256"] == view.lab.BOM_PINS[key]
        assert details["kit_sha256"] == view.order.profiles()[key]["sha256"]
        assert not any(details[x] for x in (*view.lab.school.base.FLAGS, "document_signed"))
        installed = replay(ref, pip[edition])
        if target == "macos-arm64":
            matches[edition] = view.digest(installed) == mac["installed_boms"][edition]
        pages[key] = page
        proofs[key] = dict(original_texts=details["original_text_count"], bom=details["bom_sha256"],
                           installed_replay=view.digest(installed), notices=view.digest(parts["notices"]))
        cases[key] = dict(downloads=parts, installed=installed)
    assert len(set(pages.values())) == len(known) == 6
    assert matches == {"standard": True, "google": True}
    if verify:
        result = json.loads(_read(EVIDENCE / "review.json", 32 << 10))["browser"]
    else:
        from check_disclosure_page import check as browser
        result = browser(pages, cases)
    assert result["passed"] and result["temporary_removed"] and result["client_storage_empty"]
    assert result["profiles"] == 6 and result["downloads"] == 18 and result["external_requests"] == 0
    assert result["layouts"] == 912 and result["rejections"] == result["recoveries"] == 96
    assert result["stale_reads"] == 12 and not result["production_approved"]
    assert result["page_sha256"] == {k: view.digest(v) for k, v in pages.items()}
    assert result["download_sha256"] == {
        key: {name: view.digest(blob) for name, blob in case["downloads"].items()}
        for key, case in cases.items()}
    return dict(browser=result, mac_installed_digest_matches=matches, files=proofs, release=view.VERSION,
                synthetic_installed_reports=6, installations=0, signed=False, orders_created=0,
                production_approved=False, redistribution_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and os.geteuid() == os.getuid() != 0):
        parser.error("Use Python 3.12 -IB.")
    os.umask(0o077)
    print(json.dumps(check(args.media, args.verify), sort_keys=True, indent=2))
