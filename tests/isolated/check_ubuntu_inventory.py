"""Check both Ubuntu editions and the offline review pages, without starting a service."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROOF = ROOT / "docs/testing/assets/grade200"
SCHEMAS = ROOT / "build/notices52"
sys.path[:0] = [str(HERE), str(HERE / "classroom_vm"), str(ROOT)]
from check_package_lesson import arm64, validate_observation, probe, SIGNED, DIGEST
from prepare_installed_ubuntu50 import NODE
from check_ubuntu_package_tree import amd64_observer
from ubuntu_inventory_replay import replay
from scripts import build_offline_disclosure as review
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read

EDITIONS = ("standard", "google")


def digest(raw):
    return sha256(raw).hexdigest()


def read(path):
    return json.loads(_read(path, 128 << 10), object_pairs_hook=_unique)


def records(media, proof):
    # Re-check both guest receipts and the exact helper and offline payloads before reading observations.
    lesson = arm64(media).verify(media, proof / "pair")
    assert lesson["passed"] and lesson["disks_removed"] and not lesson["production_approved"]
    assert lesson["method"] == "offline-installed-packages" and not lesson["real_google_checked"]
    amd = read(proof / "amd64.json")
    trees = amd.pop("observations")
    assert trees.keys() == set(EDITIONS)
    expected = dict(passed=True, release=probe.VERSION, target="ubuntu-amd64", arch="amd64", ubuntu="24.04",
                    node_sha256=NODE["amd64"], cli_sha256=probe.PIN,
                    observer_sha256=digest(amd64_observer()),
                    real_packages=True, simulated_installation_state=True, web_builds=2, scratch_matches_empty_python=True, os_setup_network=True,
                    build_network=False, host_mounts=False, nonroot=True, live_installations=0, service_started=False,
                    physical_server=False, production_approved=False, containers_removed=True, temporary_image_removed=True)
    assert json.dumps(amd, sort_keys=True) == json.dumps(expected, sort_keys=True)
    observed = {}
    for edition in EDITIONS:
        arm = read(proof / "pair" / edition / "summary.json")["receipt"]["guest_result"]
        observed[edition + "-ubuntu-arm64"] = arm["package_checks"]
        observed[edition + "-ubuntu-amd64"] = {"built": trees[edition]}
    return observed


def prepare(media, proof=PROOF):
    observed = records(media, proof)
    data = review.inputs(media)
    raw = _read(SIGNED, 32 << 10)
    assert digest(raw) == DIGEST
    signed = json.loads(raw, object_pairs_hook=_unique)["profiles"]
    folder = media / ("Autograde-Installed-Pack-" + probe.VERSION)
    start = _read(folder / "START.html", 2 << 20)
    assert digest(start) == "0fe55a095d75e4e3f2d70436dd714ba72ebebe5c62a872425aaf7132f8d5177a"
    pages, cases, details = {}, {}, {}
    for key, observations in observed.items():
        edition, target = key.split("-", 1)
        selected = review.files(media, data, edition, target)
        reference = review.installed_reference.reference(media, data["inv"], key)
        pages[key] = review.render(selected, reference)
        assert digest(pages[key]) == signed[key]["html_sha256"]
        checkpoints = {}
        for stage, obs in observations.items():
            validate_observation(obs, edition, target, data["inv"]["profiles"][key]["installer_sha256"])
            pair = replay(media, data["inv"], key, obs)
            assert cases.setdefault(key, pair)["installed"] == pair["installed"]
            checkpoints[stage] = obs["summary_sha256"]
        report = json.loads(cases[key]["summary"])
        rows = report["components"]
        counts = {s: sum(item["status"] == s for item in rows) for s in ("present", "tool", "optional_absent")}
        assert (sum(counts.values()), counts["tool"]) == (len(rows), 1)
        assert counts["present"] == len(json.loads(cases[key]["installed"])["components"])
        details[key] = dict(counts, stages=checkpoints, cdx_sha256=digest(cases[key]["installed"]),
                            missing_direct_notice=obs["missing_direct_notice"], pip=obs["pip"]["version"])
    return pages, cases, start, details


def validate_schema(cases):
    with TemporaryDirectory(prefix="ubuntu-schema-") as temp:
        folder = Path(temp).resolve(strict=True)
        expected = {}
        for key, pair in cases.items():
            name = key + ".cdx.json"
            (folder / name).write_bytes(pair["installed"])
            expected[name] = digest(pair["installed"])
        reply = subprocess.run([SCHEMAS / "schema-venv/bin/python", "-IB", HERE / "check_cyclonedx_schema.py",
                                "--schemas", SCHEMAS / "schemas", "--documents", folder],
                               cwd=folder, stdout=subprocess.PIPE, timeout=60, check=True)
        record = json.loads(reply.stdout)
        assert record["ok"] and record["document_sha256"] == expected and record["document_count"] == len(cases)
    assert not folder.exists()
    return record


def verify(pages, cases, start, details, proof=PROOF):
    result = read(proof / "browser.json")
    assert result["passed"] and result["offline"] and result["client_storage_empty"] and result["temporary_removed"]
    assert result["external_requests"] == 0 and result["production_approved"] is False
    assert result["profiles"] == result["wrong_edition"] == result["wrong_cpu"] == len(cases) == 4
    assert result["wrong_file"] == 8 and result["recoveries"] == result["rejections"] == 16
    assert result["start_sha256"] == digest(start) and result["layouts"] > 0
    assert result["screenshot_sha256"] == digest(_read(proof / "review.png", 2 << 20))
    assert result["matched_counts"] == {k: d["present"] for k, d in details.items()}
    assert result["sha256"] == {k: dict(page=digest(pages[k]), summary=digest(v["summary"]),
                                        installed=digest(v["installed"])) for k, v in cases.items()}
    schema = read(proof / "schema.json")
    assert schema["ok"] and schema["document_count"] == 4 and schema["document_sha256"] == {
        key + ".cdx.json": row["cdx_sha256"] for key, row in details.items()}
    assert schema["schema_sha256"] == read(proof.parent / "grade194/mac.json")["cyclonedx"]["schema_sha256"]
    return dict(passed=True, profiles=details, production_approved=False, classroom_installs_arm64=2,
                builds_amd64=2, classroom_installs_amd64=0, physical_servers=0, real_google_checked=False,
                matched_summaries=sum(len(v["stages"]) for v in details.values()), previous_browser_receipt=True)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    for mode in ("verify", "browser", "schema"):
        group.add_argument("--" + mode, action="store_true")
    parser.add_argument("--screenshot", type=_cli_path)
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode or (args.screenshot and not args.browser):
        parser.error("Use Python -IB. Only --browser can save a screenshot.")
    os.umask(0o077)
    pages, cases, start, details = prepare(args.media)
    if args.browser:
        from check_ubuntu_package_ui import check
        result = check(pages, cases, start, args.screenshot)
    elif args.schema:
        result = validate_schema(cases)
    else:
        result = verify(pages, cases, start, details)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
