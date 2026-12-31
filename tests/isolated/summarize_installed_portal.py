"""Compare six privately generated inspection reports with the build and offline browser run."""
from argparse import ArgumentParser
from base64 import b64decode
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.installed_portal import scan, view


def read(folder, name):
    file = folder / name
    assert file.resolve(strict=True) == file and file.is_file() and file.stat().st_size < 4 << 20
    return file.read_bytes()


def pair(folder, labels):
    raw, page = read(folder, "report.json"), read(folder, "index.html")
    data = json.loads(raw)
    assert data["reference_sha256"] == scan.REFERENCE and data["release"] == scan.RELEASE
    assert data["schema"] == scan.SCHEMA
    assert all(data[k] is False for k in ("redistribution_approved", "license_review_complete", "signed",
                                         "full_sbom", "production_approved", "generated_web_assets_checked"))
    assert raw == view.serialized(data) and page == view.render(data)
    uri, = re.findall(rb'href="data:application/json;base64,([^"]+)"', page)
    assert b64decode(uri, validate=True) == raw
    assert sha256(raw).hexdigest() == labels.get("report_sha256", labels.get("report.json_sha256"))
    if "index.html_sha256" in labels:
        assert sha256(page).hexdigest() == labels["index.html_sha256"]
    return data


def main():
    parser = ArgumentParser(allow_abbrev=False)
    for key in ["tool", "mac", "arm", "x86", "chrome", "output"]:
        parser.add_argument("--" + key, required=True, type=Path)
    args = parser.parse_args()
    assert __debug__
    tool = read(args.tool.parent, args.tool.name)
    pin = sha256(tool).hexdigest()
    with ZipFile(args.tool) as z:
        raw = z.read("reference.json")
        assert sha256(raw).hexdigest() == scan.REFERENCE
        reference = json.loads(raw)
    summaries = {}
    for path, target in [(args.mac, "macos-arm64"), (args.arm, "ubuntu-arm64"), (args.x86, "ubuntu-amd64")]:
        mac = path == args.mac
        meta = json.loads(read(path, "mac.json" if mac else "ubuntu.json"))
        assert pin == meta["checker_sha256"] and meta["production_approved"] is False
        if not mac:
            assert meta["network"] is meta["started"] is meta["docker_probe"] is False
            assert meta["ubuntu"] == "24.04" and meta["architecture"] == ("aarch64" if path == args.arm else "x86_64")
        for edition in ("standard", "google"):
            labels = meta["editions"][edition]
            data = pair(path / edition, labels)
            key = edition + "/" + target
            assert data["passed"] is True and data["edition"] == edition and data["target"] == target
            assert data["server_sha256"] == reference["server_sha256"][edition]
            assert data["evidence_sha256"] == reference["evidence_sha256"]
            assert data["archive_index_sha256"] == reference["index_sha256"]
            assert data["operator_sha256"] == reference["operator_sha256"]
            assert not any(data["unexpected"].values())
            assert set(data["absent_optional"]) == {"@emnapi/runtime", "@img/sharp-wasm32"}
            if not mac:
                assert labels["exit_code"] == 0 and labels["server_sha256"] == data["server_sha256"]
            expected = [reference["components"][k] for k in reference["profiles"][key]]
            actual = data["components"]
            for spec, row in zip((s for s in expected if not s.get("fallback")), actual, strict=True):
                assert all(spec[k] == row[k] for k in ("name", "group", "version", "native", "notices", "origin_sha256"))
                assert len(spec["files"]) == row["files"] and not row["failed"] and not row["issues"]
            assert data["review"] == list(scan._review(reference, key, actual, data["absent_optional"]))
            summaries[key] = dict(components=len(actual), files=sum(r["files"] for r in actual),
                                  review=Counter(r["status"] for r in data["review"]),
                                  report_sha256=sha256(view.serialized(data)).hexdigest(), checked_utc=data["checked_utc"])
    assert summaries.keys() == reference["profiles"].keys()
    chrome = json.loads(read(args.chrome, "summary.json"))
    assert chrome["offline"] and len(chrome["widths"]) == 11
    for state, name in [("pass", "google"), ("fail", "fault")]:
        labels = chrome["results"][state]
        data = pair(args.mac / name, labels)
        assert labels["index_sha256"] == sha256(view.render(data)).hexdigest()
        assert data["passed"] == (state == "pass") and labels["no_script_readable"] and labels["download_match"]
        assert labels["external_requests"] == labels["browser_errors"] == 0
    assert sum(c["failed"] for c in data["components"]) == 5 and sum(data["unexpected"].values()) == 2
    summary = dict(release=scan.RELEASE, checker_sha256=pin, reference_sha256=scan.REFERENCE,
                   macos="Apple Silicon", ubuntu="24.04 Docker ARM64 and emulated x86-64",
                   profiles=summaries, production_approved=False, redistribution_approved=False)
    with args.output.open("x") as stream:
        stream.write(json.dumps(summary, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    main()
