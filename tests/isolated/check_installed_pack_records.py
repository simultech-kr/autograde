"""Verify the release, component baselines and recorded installation observations without starting a server."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT)]
from check_history_supply import check as check_supply
from scripts import build_installed_pack as kit
from scripts.installed_pack import sources
from scripts.qa_files import _cli_path, _read

PROOF = ROOT / "docs/testing/assets/grade194"


def data(name):
    return json.loads(_read(PROOF / (name + ".json"), 128 << 10))


def check(media, *, recompute=False):
    supply = check_supply(media)
    assert supply["passed"] and supply["release"] == kit.site.VERSION and supply["media_checked"]
    manifest = sources.inventory(media)
    package = kit.build(media, media / kit.FOLDER, check=True, recompute=recompute)
    assert data("package") == package
    mac, linux, browser, tests, sample = map(data, ("mac", "linux", "browser", "tests", "sample"))
    assert not any(row["production_approved"] for row in (mac, linux, browser, tests, sample, package))
    assert all(row["temporary_removed"] for row in (mac, browser, tests))
    assert package["entries"][kit.COMMAND] == mac["cli_sha256"] == linux["cli_sha256"]
    assert package["entries"]["START.html"] == browser["page_sha256"]
    raw = _read(PROOF / "sample.json", 128 << 10)
    assert [sha256(raw).hexdigest()] == [mac["sample_sha256"]] == browser["sample_sha256"]
    assert sample["schema"] == "autograde.installed-pack.v1" and sample["release"] == kit.site.VERSION
    assert sample["edition"] == "standard" and sample["code"] == "ok" and sample["target"] == "macos-arm64"
    assert Counter(x["status"] for x in sample["components"]) == {"optional_absent": 32, "present": 79, "tool": 1}
    assert mac["release"] == kit.site.VERSION and mac["target"] == "macos-arm64"
    assert mac["real_packages"] and mac["simulated_installation_state"] and not mac["server_started"]
    assert mac["passed"] and mac["web_builds"] == 1 and mac["semver_rebuilt"]
    assert mac["difference_cdx_withheld"] and mac["repaired"] and mac["unchanged_manifest_payload_change_detected"]
    cdx = mac["cyclonedx"]
    assert cdx["ok"] and cdx["specVersion"] == "1.6" and cdx["document_count"] == 2
    assert set(mac["editions"]) == {"standard", "google"}
    for edition, count in (("standard", 12), ("google", 20)):
        observed = mac["editions"][edition]
        base = manifest["profiles"][edition + "-macos-arm64"]
        assert observed["archive_sha256"] == base["installer_sha256"]
        assert observed["offline_sha256"] == base["bundle_sha256"]
        assert observed["cdx_sha256"] == cdx["document_sha256"][edition + ".cdx.json"]
        assert observed["observed"] == count + 68 and observed["checked_rows"] == count + 100
        assert observed["npm_installed"] == 66 and observed["npm_optional_absent"] == 32
        assert observed["installer_tools"] == observed["own_python"] == 1 and observed["python_dependencies"] == count
        assert observed["files_unchanged"] > 0
        assert observed["missing_direct_notice"] == sorted(
            manifest["packages"][pin]["name"] for pin in base["dependencies"]
            if not any(item["kind"] == "direct" for item in manifest["packages"][pin]["notices"]))
        assert linux["targets"]["amd64"]["profiles"][edition] == manifest["profiles"][edition + "-ubuntu-amd64"]["bom_sha256"]
    assert linux["expectations_met"] and not linux["live_installation"] and not linux["physical_server"]
    assert not linux["host_mounts"] and not linux["network"]
    assert all(t["removed"] and t["nonroot"] and t["cyclonedx_refusal"] for t in linux["targets"].values())
    assert linux["targets"]["amd64"]["cli_help"] and len(linux["targets"]["amd64"]["refused"]) == 5
    assert not linux["targets"]["arm64"]["cli_help"] and linux["targets"]["arm64"]["prerequisite_warning"]
    assert browser["passed"] and browser["offline"] and browser["layouts"] == 160
    assert browser["external_requests"] == 0 and browser["client_storage_empty"]
    assert browser["keyboard"] and browser["pagination"] and browser["filters"] and browser["print_rows_checked"]
    assert browser["invalid_reports"] == 26 and browser["invalid_files"] == 4 and browser["stale_reads"] == 2
    assert tests["passed"] == 250 and tests["skipped"] == 0 and len(tests["tests"]) == 9
    for name, pin in tests["tests"].items():
        assert Path(name).parent == Path("tests/unit") and sha256(_read(ROOT / name, 128 << 10)).hexdigest() == pin
    return dict(records_verified=True, profiles=len(manifest["profiles"]), cli_sha256=mac["cli_sha256"],
                mac_packages={key: row["observed"] for key, row in mac["editions"].items()},
                recomputed=recompute, physical_ubuntu_verified=False, production_approved=False,
                license_review_complete=False, full_sbom=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--recompute", action="store_true")
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated or not sys.flags.no_site or not sys.flags.dont_write_bytecode:
        parser.error("Use python3.12 -ISB")
    print(json.dumps(check(args.media, recompute=args.recompute), sort_keys=True, indent=2))
