"""Cross-check reviewed teaching releases, SBOMs, targets and spreadsheets offline.

Use a development Python with jsonschema. Supply an extracted review bundle
and the three pinned CycloneDX 1.6 schemas. No credentials or registry access.
"""
import argparse
from collections import Counter
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.check_mac_trial_sbom import validate_schema
finally:
    sys.path.pop(0)


def properties(item):
    return {p["name"].removeprefix("autograde:"): p["value"] for p in item["properties"]}


def feedback(root, schemas, report, bom):
    # Compare the pair independently of the inventory builder and the supplied report.
    expected = {
        "R10.49.15": ("e9f18202f0a6ea0c19a6b7f6a181234d1d53f95ac0f0ccd8766d6a39a0b163ad",
                      "e98f58b706138c4d56ad8f2a3d37572fc16d6d757ab5fbc86464075cf37b4573"),
        "R10.49.16": ("e59e5a654a44dc0e0e634b0b50ac98005dff7d93e294b5b9c4b9cb75e76ce3c8",
                      "6dcd92537f6fbd8427849d9e50995ab0c910f1791040f77e78cc9ef20b4c0a59"),
        "R10.49.17": ("f605f28e267cd94a874359b34d2399b7f36ec06d9c45da43aa76de04c249a620",
                      "99da77a19a9dd241ef174596b011587aec7e2e6cc939ca5ab0e9e20d22f6d62b"),
    }
    assert (report["sha256sums"], report["institution_sha256"]) == expected[report["release"]]
    zips = report["delivery"]
    assert Counter(v["kind"] for v in zips.values()) == dict(student=1, teacher=2, demo=1, room=1, server=1)
    if report["release"] == "R10.49.17":
        workshop = "faculty/workshop.html"
        demo = "Autograde-Python-Demo-R10.49.17-Instructor-Only.zip"
        original, = (r for r in report["browser"] if r["path"] == workshop)
        copy, = (r for r in report["browser"] if r["path"] == demo and r["inner"] == workshop)
        assert original["notices"] == copy["notices"] == 14
        assert copy["sha256"] == zips[demo]["sha256"] == "cde7890060757219b7fb5e05b6bc49763d1c8ebe753b0c85d2973a8760ed021e"
        assert original["sha256"] == copy["payload_sha256"] == "46bc9cfef775ab5e262d3d0626608701c8064b6092633969f8712f1c56d92195"
    assert report["babel"]["dependency_archives"] == report["dependency_archives"]
    assert report["babel"]["counts"]["packages"] == 129
    assert report["browser_provenance"]["independent_binary_versions_confirmed"] is False
    for section, file in (("babel", "babel/babel-inputs.json"), ("browser_provenance", "browser/source-review.json")):
        assert sha256((root / file).read_bytes()).hexdigest() == report[section]["review_sha256"]
    receipt = json.loads((root / "browser/source-review.json").read_bytes())
    assert receipt["release"] == report["release"] == report["browser_provenance"]["release"]
    assert len(receipt["files"]) == 5 and len(receipt["notices_sha256"]) == 3
    assert all("notices/" + pin + ".txt" in report["originals"] for pin in receipt["notices_sha256"].values())
    for ed, label in (("standard", "표준판"), ("google", "Google 선택판")):
        for system, platform in (("macos-arm64", "Mac arm64"), ("ubuntu-amd64", "Ubuntu x86-64")):
            directory = root / "targets" / ed / system
            selection = json.loads((directory / "software.cdx.json").read_bytes())
            validate_schema(schemas, selection)
            assert selection["compositions"] == [{"aggregate": "incomplete"}]
            props = properties(selection["metadata"])
            assert (props["edition"], props["platform"]) == (ed, system)
            assert props["transfer-sha256"] == report["dependency_archives"][f"{ed}/{system}.zip"]
            assert props["report-sha256"] == properties(bom["metadata"])["report-sha256"]
            scopes = {label + " · " + platform, "브라우저 실습", "Linux 채점기 · " + system.rsplit("-",1)[1]}
            selected = [(row, item) for row, item in zip(report["components"], bom["components"], strict=True)
                        if scopes.intersection(row["targets"])]
            assert len(selected) == (382 if ed == "google" else 374)
            assert any(r["name"] == "google-auth" for r, _ in selected) == (ed == "google")
            pending = []
            for (row, item), part in zip(selected, selection["components"], strict=True):
                assert part["bom-ref"] == item["bom-ref"] and part["name"] == item["name"]
                wanted = sorted(scopes.intersection(row["targets"]))
                assert properties(part) == dict(properties(item), targets=" | ".join(wanted))
                if row["issues"]:
                    pending.append((row["evidence"], " / ".join(wanted)))
            sheet = csv.DictReader(StringIO((directory / "issues.csv").read_text(encoding="utf-8-sig")))
            assert [(row["근거 SHA-256"], row["적용 환경"]) for row in sheet] == pending
            assert selection["version"] == bom["version"]
            assert len(pending) == (31 if "revision" in report else 32)


def lineage(root, report, bom):
    rev = report["revision"]
    assert rev["schema"] == "autograde.institution-evidence.v2"
    assert bom["version"] == rev["inventory"] == 2
    assert rev["original_manifest"] == {
        "R10.49.16": "5e6c1a59284152586ff763ca9a40f314af80dc81665310c1166b76b699b47faf",
        "R10.49.17": "c690432d1b61a0d60c44293f14ae16ac647f0531ff936e66ac2dbec59cc94ac8",
    }[report["release"]]
    raw = (root / "evidence.json").read_bytes()
    assert sha256(raw).hexdigest() == rev["decisions_sha256"]
    decisions = json.loads(raw)
    assert len(decisions) == 36 and sum(d["pending"] for d in decisions) == 35
    assert {f.relative_to(root).as_posix(): sha256(f.read_bytes()).hexdigest()
            for f in (root / "evidence").rglob("*") if f.is_file()} == rev["files"]
    by_key = {d["evidence"]: d for d in decisions}
    assert len(by_key) == 36
    proof_rows = []
    for row, item in zip(report["components"], bom["components"], strict=True):
        key = row["evidence"]
        if row.get("proof"):
            proof_rows.append(key)
            proof = by_key[key]
            assert (proof["name"], proof["version"], proof["pending"]) == (
                row["name"], row["version"], bool(row["issues"]))
            assert properties(item)["evidence-record"] == "evidence.html#proof-" + key
        else:
            assert "evidence-record" not in properties(item) and not row["issues"]
    assert len(proof_rows) == len(set(proof_rows)) == 36
    changed, = [r for r in decisions if not r["pending"]]
    assert (changed["name"], changed["version"]) == ("undici/lib/milo", "0.9.0")
    assert set(changed["comparison"]["digests"]) == {
        "src/simd/index.js", "src/no-simd/index.js", "binary/simd.wasm", "binary/no-simd.wasm", "LICENSE.md"}
    assert all(not d["version"] for d in decisions if d["name"] == "undici/lib/web/fetch")
    linked, = [d for d in decisions if d["name"] == "string-hash"]
    assert linked["pending"] and {n["file"] for n in linked["notices"]} == {
        "notices/bfc3944b6957df9cd115cbc6db32870d8d88f8e8839fcc49589e20e6d4de1bcd.txt",
        "notices/a2010f343487d3f7618affe54f789f5487602331c0a8d03f49e9a7c547cf0499.txt"}
    with (root / "evidence.csv").open(encoding="utf-8-sig") as sheet:
        projection = list(csv.reader(sheet))[1:]
    assert [r[-1] for r in projection] == [d["evidence"] for d in decisions]
    assert not any(c.lstrip().startswith(("=", "+", "-", "@")) for r in projection for c in r)


def verify(root, schemas):
    raw = (root / "report.json").read_bytes()
    report = json.loads(raw)
    rows = report["components"]
    bom = json.loads((root / "software.cdx.json").read_bytes())
    validate_schema(schemas, bom)
    assert report["release"] == bom["metadata"]["component"]["version"]
    browser_counts = {"R10.49.11": 14, "R10.49.15": 15, "R10.49.16": 15, "R10.49.17": 17}
    assert report["release"] in browser_counts
    current = report["release"] != "R10.49.11"
    revised = "revision" in report
    if revised:
        lineage(root, report, bom)
    if current:
        feedback(root, schemas, report, bom)
    assert all(report[name] is False for name in ("production_approved", "license_review_complete", "publisher_verified"))
    assert properties(bom["metadata"])["report-sha256"] == sha256(raw).hexdigest()
    assert bom["compositions"] == [{"aggregate": "incomplete"}]
    assert len(rows) == report["summary"]["rows"] == len({part["bom-ref"] for part in bom["components"]}) == 495
    assert len(report["browser"]) == browser_counts[report["release"]] and len(report["dependency_archives"]) == 4
    assert report["supplements"] == {file.name: sha256(file.read_bytes()).hexdigest()
                                      for file in (root / "sources").iterdir()}
    assert len(report["supplements"]) == 3
    targets = {"브라우저 실습": {"browser": 13}}
    for arch in ("amd64", "arm64"):
        targets["Linux 채점기 · " + arch] = {"grader-os": 105, "grader-runtime": 1, "grader-python": 2, "grader-vendor": 18}
    for edition, count in (("표준판", 17), ("Google 선택판", 25)):
        for system in ("Ubuntu x86-64", "Mac arm64"):
            targets[edition + " · " + system] = {"server": 1, "npm": 68, "npm-nested": 149, "python": count}
    assert {scope for row in rows for scope in row["targets"]} == targets.keys()
    for scope, expected in targets.items():
        assert Counter(row["group"] for row in rows if scope in row["targets"]) == expected
    for row, part in zip(rows, bom["components"], strict=True):
        attrs = properties(part)
        assert part["name"] == row["name"] and part.get("version", "") == row["version"]
        assert attrs["group"] == row["group"] and attrs["evidence-sha256"] == row["evidence"]
        assert attrs["targets"].split(" | ") == row["targets"]
        assert attrs.get("notice-files", "") == " | ".join(row["notices"])
        assert attrs["review-required"] == str(bool(row["issues"])).lower()
        assert {source["file"] for source in row["notice_sources"]} == set(row["notices"])
    originals = report["originals"]
    assert len(originals) == (296 if revised else 295) and {p for row in rows for p in row["notices"]} == originals.keys()
    with ZipFile(root / "notices.zip") as package:
        for path, fingerprint in originals.items():
            assert path == f"notices/{fingerprint}.txt"
            text = (root / path).read_bytes()
            assert sha256(text).hexdigest() == fingerprint and text == package.read(path)
        for name in ("issues.csv", "report.json", "software.cdx.json"):
            assert package.read(name) == (root / name).read_bytes()
    missing = Counter(row["name"] for row in rows if not row["notices"])
    expected = Counter(["school-autograde", "client-only", "client-only", "@next/font", "server-only", "unistore"])
    if not revised:
        expected["string-hash"] = 1
    assert missing == expected
    pending = [row for row in rows if row["issues"]]
    assert sum(not row["version"] for row in rows) == report["summary"]["missing_version"] == (8 if revised else 9)
    assert sum(missing.values()) == report["summary"]["missing_text"] == (6 if revised else 7)
    sheet = list(csv.DictReader(StringIO((root / "issues.csv").read_text(encoding="utf-8-sig"))))
    assert len(sheet) == len(pending) == report["summary"]["issues"] == (35 if revised else 36)
    for item, row in zip(sheet, pending, strict=True):
        assert item["구성요소"].removeprefix("'") == row["name"] and item["버전"] == row["version"]
        assert item["근거 SHA-256"] == row["evidence"] and item["확인 항목"] == " ".join(row["issues"])
    return dict(components=len(rows), scopes=len(targets), notices=len(originals), pending=len(pending),
                schema=bom["specVersion"], validated_sboms=5 if current else 1, production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("schemas", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("검증 시에는 Python 최적화 옵션을 끄세요.")
    print(json.dumps(verify(args.folder, args.schemas)))
